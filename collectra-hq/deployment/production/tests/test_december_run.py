import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock

root = Path(__file__).resolve().parents[4] / 'deploy/production'


class TestRun(unittest.TestCase):
    def setUp(self):
        self.execute = runpy.run_path(str(root / 'december_run.py'))['execute']
        self.ctx = self.execute.__globals__
        self.live = 'a'*64
        self.calls = []
        self.ctx.update(docker=Mock(return_value=self.live), setup=lambda: 'test',
                        CREATED=['test'], cleanup=Mock(), image=lambda _: 'web',
                        images={'web':'web'}, invoke=self.invoke, step=lambda _: None)

    def invoke(self, target, payload, live, write, expected=None):
        self.calls.append((target, write, expected))
        return ('old', 'new') if write else ('new', 'new')

    def test_sequence(self):
        self.execute({}, True)
        self.assertEqual(self.calls, [('test', True, None), ('test', False, 'new'),
                                      (self.live, True, 'old'), (self.live, False, 'new')])

    def test_sandbox_only(self):
        self.execute({}, False)
        self.assertEqual(len(self.calls), 2)

    def test_failure(self):
        self.ctx['invoke'] = Mock(side_effect=[('old','new'), RuntimeError()])
        with self.assertRaises(RuntimeError):
            self.execute({}, True)
        self.assertEqual(self.ctx['invoke'].call_count, 2)
        self.ctx['cleanup'].assert_called_once()

    def test_scope(self):
        self.ctx['setup'] = lambda: self.live
        with self.assertRaises(RuntimeError):
            self.execute({}, True)
        self.assertFalse(self.calls)

    def test_worker(self):
        src = (root/'december_import.py').read_text().rsplit('if __name__ ==',1)[0]
        compile(src+'\npayload={}\n'+self.ctx['WORKER'], 'sandbox', 'exec')

    def test_cleanup_failure_blocks_live(self):
        self.ctx['cleanup'].side_effect = RuntimeError()
        with self.assertRaises(RuntimeError):
            self.execute({}, True)
        self.assertEqual(len(self.calls), 2)

    def test_changed_container_blocks_live(self):
        self.ctx['docker'].side_effect = [self.live, 'b'*64]
        with self.assertRaises(RuntimeError):
            self.execute({}, True)
        self.assertEqual(len(self.calls), 2)

    def test_couch_probe(self):
        self.ctx['CREATED'].append('web')
        for state, result in [('false true 137', 'True'), ('true false 0', 'False')]:
            self.ctx['docker'] = Mock(side_effect=[state, result])
            with self.assertRaises(RuntimeError):
                self.ctx['couch_ready']('test', 'web')
        self.ctx['docker'] = Mock(side_effect=['true false 0', 'True'])
        self.ctx['couch_ready']('test', 'web')
        self.assertIn('127.0.0.1:5984/_up', self.ctx['docker'].call_args.args[-1])

    def test_delayed_couch_loss_stops_before_blob(self):
        self.ctx['time'] = Mock()
        self.ctx['couch_ready'] = Mock(side_effect=[None, None, RuntimeError()])
        with self.assertRaises(RuntimeError):
            self.ctx['check_restored_couch']('db', 'web')
        self.assertEqual(self.ctx['time'].sleep.call_count, 2)

    def test_capacity_guard(self):
        self.ctx['Path'] = Mock()
        read = self.ctx['Path'].return_value.read_text
        read.return_value = 'MemAvailable: 7340031 kB'
        with self.assertRaises(RuntimeError):
            self.ctx['capacity']()
        self.ctx['docker'].assert_not_called()
        read.return_value = 'MemAvailable: 7340032 kB'
        self.ctx['run'] = Mock(return_value=b'14000000000')
        self.ctx['capacity']()

    def test_sandbox_view_configuration(self):
        tag = self.ctx['TAG']
        for replies in (['other'], [tag, 'other'], [tag, 'commcarehq', '"false"']):
            self.ctx['docker'] = Mock(side_effect=replies)
            with self.assertRaises(RuntimeError):
                self.ctx['configure_couch']('test')
        self.ctx['docker'] = Mock(side_effect=[tag, 'commcarehq', '"0"', '"0"'])
        self.ctx['configure_couch']('test')
        args = self.ctx['docker'].call_args.args
        self.assertEqual(args[:4], ('exec', 'test', 'sh', '-ec'))
        self.assertIn('127.0.0.1:5984/_node/_local/_config/ken/$1', args[4])
        self.assertEqual([c.args[-1] for c in self.ctx['docker'].call_args_list[-2:]],
                         ['batch_channels', 'incremental_channels'])
        with self.assertRaises(RuntimeError):
            self.ctx['configure_couch'](self.live)

    def test_prior_error_gate(self):
        msg = 'An error occurred ({}) when calling the {} operation: private'
        check = self.ctx['check_previous_failure']
        for code in ['BucketAlreadyOwnedByYou', 'BucketAlreadyExists']:
            check(msg.format('404', 'HeadBucket') + msg.format(code, 'CreateBucket'))
        for log in ['', msg.format('AccessDenied', 'CreateBucket'), msg.format('404', 'HeadBucket')]:
            with self.assertRaises(RuntimeError):
                check(log)

    def test_private_minio(self):
        from unittest.mock import patch, call
        import sys
        boto = Mock()
        client = boto.client.return_value
        client.list_buckets.return_value = {'Buckets': []}
        client.list_objects_v2.return_value = {'KeyCount': 0}
        env = dict(MINIO_ROOT_USER='rehearsal', MINIO_ROOT_PASSWORD='dummy')
        with patch.dict(sys.modules, boto3=boto):
            for url in ['http://minio:9980/', 'http://127.0.0.1:9980/']:
                with patch.dict('os.environ', dict(env, MINIO_URL=url)):
                    if 'minio' in url:
                        with self.assertRaises(RuntimeError):
                            exec(self.ctx['INIT_BUCKET'], {})
                        boto.client.assert_not_called()
                    else:
                        exec(self.ctx['INIT_BUCKET'], {})
                        client.list_buckets.return_value = {'Buckets': ['existing']}
                        with self.assertRaises(RuntimeError):
                            exec(self.ctx['INIT_BUCKET'], {})
        self.assertEqual(client.method_calls[1:3], [call.create_bucket(Bucket='blobdb'),
                                                  call.head_bucket(Bucket='blobdb')])
        client.create_bucket.assert_called_once()
        with self.assertRaises(RuntimeError):
            self.ctx['bootstrap_bucket'](self.live)
