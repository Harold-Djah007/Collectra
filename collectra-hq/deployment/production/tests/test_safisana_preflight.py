import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

script = Path(__file__).resolve().parents[4] / 'deploy/production/safisana_preflight.py'
query = runpy.run_path(str(script))['QUERY']


class PreflightTest(unittest.TestCase):
    def test_missing_existing_and_held(self):
        import hashlib
        forms, cases, forward = MagicMock(), MagicMock(), MagicMock()
        form = SimpleNamespace(form_id='a', domain='safisana', is_normal=True,
                               is_deleted=False, get_xml=lambda: b'xml')
        archived = SimpleNamespace(form_id='b', domain='safisana', is_normal=False)
        forms.objects.db_manager.return_value.filter.return_value = [form, archived]
        cases.objects.db_manager.return_value.filter.return_value = []
        forward.objects.filter.return_value.count.return_value = 1
        modules = {'corehq.form_processor.models': SimpleNamespace(
            XFormInstance=forms, CommCareCase=cases),
            'corehq.sql_db.util': SimpleNamespace(get_db_aliases_for_partitioned_query=lambda: ['test']),
            'corehq.motech.repeaters.models': SimpleNamespace(Repeater=forward)}
        ctx = dict(hashes=dict.fromkeys('abc', hashlib.sha256(b'xml').hexdigest()),
                   deps={'new': 'c', 'prior': None})
        with patch.dict('sys.modules', modules):
            exec(query, ctx)
        self.assertEqual(dict(ctx['counts']), dict(missing=1, identical_xml=1, conflict=1,
                                                  case_review=1, active_forwarders=1))
