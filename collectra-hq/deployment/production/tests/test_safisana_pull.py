import json
import runpy
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

TOOLS = Path(__file__).resolve().parents[4] / 'deploy/production'
pull = runpy.run_path(str(TOOLS / 'safisana_pull.py'))
compare = runpy.run_path(str(TOOLS / 'reconcile-submission-manifests.py'))
END = '2026-12-31T09:35:00Z'


class PullTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name) / 'capture'
        self.items = []
        self.blobs = {}
        for i in range(156):
            files = {}
            for name, data in [('form.xml', f'<f><meta><instanceID>uuid:{i}</instanceID></meta></f>'.encode()),
                               ('test file', b'test')]:
                path = f'/a/safisana/api/form_attachment/v1/{i}/{name.replace(" ", "%20")}'
                self.blobs[path] = data
                files[name] = dict(url='https://www.commcarehq.org' + path, length=len(data))
            self.items.append(dict(id=str(i), domain='safisana', received_on=pull['START'],
                                   archived=False, attachments=files))

    def read(self, path):
        if path in self.blobs:
            return self.blobs[path]
        filters = parse_qs(urlsplit(path).query)
        self.assertEqual(filters['received_on_start'], ['2026-11-30T11:59:59'])
        self.assertEqual(filters['received_on_end'], ['2026-12-31T09:35:00'])
        offset = int(parse_qs(urlsplit(path).query)['offset'][0])
        return json.dumps(dict(objects=self.items[offset:offset+50],
                               meta=dict(offset=offset, total_count=156, next=offset < 150)))

    def test_capture(self):
        self.assertEqual(pull['capture'](self.read, self.dest, END), 0)
        source = compare['read_raw_export'](self.dest / 'comparison-only')
        self.assertEqual(len(source), 156)
        result, blocked = compare['reconcile'](source, {'1': source['1'], '2': 'different'})
        self.assertTrue(blocked)
        self.assertEqual(result['conflicting'], ['2'])
        self.assertEqual(len(result['source_only']), 154)
        with self.assertRaises(FileExistsError):
            pull['capture'](self.read, self.dest, END)

    def test_wrong_host(self):
        self.items[0]['attachments']['form.xml']['url'] = 'https://example.org/'
        with self.assertRaises(ValueError):
            pull['capture'](self.read, self.dest, END)
        self.assertFalse((self.dest / 'capture.json').exists())

    def test_duplicate(self):
        self.items[50] = self.items[0]
        with self.assertRaises(ValueError):
            pull['capture'](self.read, self.dest, END)

    def test_reader(self):
        from unittest.mock import patch
        with patch.dict(pull['reader'].__globals__) as scope:
            from unittest.mock import MagicMock
            opener = scope['build_opener'] = MagicMock()
            read = pull['reader']('sample@example.org', 'dummy')
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'example'
            self.assertEqual(read('/a/safisana/api/test'), b'example')
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.host, 'www.commcarehq.org')
            self.assertNotIn('Authorization', request.headers)
            self.assertIn('Authorization', request.unredirected_hdrs)
            self.assertIsNone(opener.call_args.args[0].redirect_request())
            with self.assertRaises(ValueError):
                read('https://example.org/')
