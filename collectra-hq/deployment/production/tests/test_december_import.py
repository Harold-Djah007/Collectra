import contextlib
import io
import runpy
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as Obj

mod = runpy.run_path(str(Path(__file__).resolve().parents[4] / 'deploy/production/december_import.py'))


class DecemberTest(unittest.TestCase):
    def setUp(self):
        self.forms, self.cases = {}, {}
        self.batch = [(str(i), dict(app_id='a', build_id='b'), str(i).encode(),
                       datetime.fromtimestamp(i, timezone.utc), [('case', i == 0, i == 155)])
                      for i in range(156)]

    def post(self, domain, instance, received_on, **kwargs):
        key = instance.decode()
        self.assertNotIn(key, self.forms)
        self.forms[key] = Obj(domain=domain, get_xml=lambda: instance, is_normal=True,
                              initial_processing_complete=True, received_on=received_on,
                              is_deleted=False, **kwargs)
        self.cases['case'] = Obj(domain=domain, is_deleted=False, closed=key == '155',
                                 xform_ids=list(self.forms))
        return Obj(run=lambda: Obj(response=Obj(status_code=201), submission_type='normal'))

    def replay(self, post=None, active=False):
        with contextlib.redirect_stdout(io.StringIO()):
            mod['replay'](self.batch, self.forms.get, self.cases.get, lambda: active, post)

    def test_resume_and_repeat(self):
        self.replay()
        self.assertFalse(self.forms)

        def interrupt(**kwargs):
            if len(self.forms) == 10:
                raise RuntimeError()
            return self.post(**kwargs)

        with self.assertRaises(RuntimeError):
            self.replay(interrupt)
        self.assertEqual(len(self.forms), 10)
        self.replay(self.post)
        self.replay(self.post)
        self.assertEqual(len(self.forms), 156)
        self.assertTrue(self.cases['case'].closed)

    def test_blocks(self):
        with self.assertRaises(ValueError):
            self.replay(self.post, True)
        self.assertFalse(self.forms)
        self.replay(self.post)
        self.forms['10'].is_deleted = True
        with self.assertRaises(ValueError):
            self.replay(self.post)
        del self.forms['10']
        with self.assertRaises(ValueError):
            self.replay(self.post)
