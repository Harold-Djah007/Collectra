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
