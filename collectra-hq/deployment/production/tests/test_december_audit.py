import runpy
from pathlib import Path
from datetime import datetime, timezone
import unittest

base = Path(__file__).resolve().parents[4] / 'deploy/production'
audit = runpy.run_path(str(base / 'december_audit.py'))
replay = runpy.run_path(str(base / 'december_import.py'))['replay']


class AuditTest(unittest.TestCase):
    def test_legacy_and_retry(self):
        batch = []
        for i in range(156):
            action = '<create/>' if i == 0 else '<update/>'
            if i == 155:
                action += '<close/>'
            xml = (f'<f xmlns="urn:test"><meta><instanceID>uuid:{i}</instanceID><userID>test</userID>'
                   f'</meta><site>example</site><gps>example</gps><case case_id="x">{action}</case></f>').encode()
            batch.append((str(i), dict(app_id='a', build_id='b'), xml,
                          datetime.fromtimestamp(i, timezone.utc), [('x', i == 0, i == 155)]))
        self.assertEqual(audit['evidence'](batch), dict(start=0, end=0, gps_hint=156, site_hint=156, worker=156))
        self.assertEqual(audit['simulate'](batch, replay, {}), (156, 1, 155, 1))
        with self.assertRaises(ValueError):
            audit['simulate'](batch, replay, {'x': None})
