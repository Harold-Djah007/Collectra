"""Safisana December snapshot: no live submissions. Only count summaries leave HQ."""
import base64
import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET


def evidence(batch):
    totals = dict(start=0, end=0, gps_hint=0, site_hint=0, worker=0)
    for _, _, xml, _, _ in batch:
        root = ET.fromstring(xml)
        for field, key in [('timeStart', 'start'), ('timeEnd', 'end'), ('userID', 'worker')]:
            totals[key] += bool(root.findtext('./{*}meta/{*}' + field, '').strip())
        names = set()
        for el in root.iter():
            if (el.text or '').strip():
                names.add(el.tag.split('}')[-1].lower())
            names.update(k.split('}')[-1].lower() for k, v in el.attrib.items() if v.strip())
        totals['gps_hint'] += any(re.search(r'gps|geopoint|geoloc|latitude|longitude|coordinates', n) for n in names)
        totals['site_hint'] += any(re.search(r'location|site|facility|district|region|branch|plant_name', n) for n in names)
    return totals


def simulate(batch, replay, cases):
    forms = {}
    updates = closures = creates = 0

    def post(domain, instance, received_on, **kwargs):
        nonlocal updates, closures, creates
        root = ET.fromstring(instance)
        key = root.findtext('./{*}meta/{*}instanceID').removeprefix('uuid:')
        if key in forms:
            raise ValueError('duplicate')
        for node in root.findall('.//{*}case'):
            cid = node.get('case_id')
            if not cid:
                continue
            if node.find('{*}create') is not None:
                if cid in cases:
                    raise ValueError('case collision')
                creates += 1
                cases[cid] = SimpleNamespace(domain=domain, is_deleted=False, closed=False, xform_ids=[])
            case = cases[cid]
            if case.closed or key in case.xform_ids:
                raise ValueError('unexpected case history')
            case.xform_ids.append(key)
            updates += len(node.findall('{*}update'))
            if node.find('{*}close') is not None:
                closures += 1
                case.closed = True
        forms[key] = SimpleNamespace(domain=domain, is_deleted=False, is_normal=True,
                                     initial_processing_complete=True, received_on=received_on,
                                     get_xml=lambda: instance, **kwargs)
        return SimpleNamespace(run=lambda: SimpleNamespace(
            submission_type='normal', response=SimpleNamespace(status_code=201)))

    with contextlib.redirect_stdout(io.StringIO()):
        for _ in range(2):
            replay(batch, forms.get, cases.get, lambda: False, post)
    return len(forms), creates, updates, closures


# Read current state from HQ. No SubmissionPost calls or production model saves.
QUERY = """
from corehq.form_processor.models import CommCareCase, XFormInstance
from corehq.sql_db.util import get_db_aliases_for_partitioned_query
from corehq.motech.repeaters.models import Repeater
import json
aliases = list(get_db_aliases_for_partitioned_query())
if not aliases or Repeater.objects.filter(domain='safisana', is_paused=False).exists():
    raise ValueError()
state = {}
for alias in aliases:
    if XFormInstance.objects.db_manager(alias).filter(form_id__in=ids).exists():
        raise ValueError()
    for c in CommCareCase.objects.db_manager(alias).filter(case_id__in=case_ids):
        if c.case_id in state or c.domain != 'safisana' or c.is_deleted or c.closed:
            raise ValueError()
        state[c.case_id] = [bool(c.location_id), list(set(ids).intersection(c.xform_ids))]
print('STATE ' + json.dumps(state))
"""


def main():
    import december_import as imp
    root = Path('snapshot')
    doc = json.loads((root / 'capture.json').read_text())
    rows = doc['records']
    imp.check(len(rows) == 156 and not doc['held'], 'scope')
    imp.check(hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest() == sys.argv[1], 'pin')
    data = {k: base64.b64encode((root / 'comparison-only' / k / 'form.xml').read_bytes()) for k in rows}
    batch = imp.prepare(rows, data, sys.argv[1])
    print('FIELDS', json.dumps(evidence(batch)), flush=True)
    targets = {cid for entry in batch for cid, _, _ in entry[4]}
    code = 'ids = %r\ncase_ids = %r\n' % (list(rows), list(targets)) + QUERY
    p = subprocess.run(['sudo', '-n', 'docker', 'exec', '-i', '-w', '/vendor', 'collectra-web-1',
                        'uv', 'run', '--no-sync', 'python', 'manage.py', 'shell', '-c',
                        'import sys; exec(sys.stdin.read())'], input=code, capture_output=True, text=True)
    imp.check(p.returncode == 0, 'target changed or lookup failed')
    line, = [s for s in p.stdout.splitlines() if s.startswith('STATE ')]
    state = json.loads(line[6:])
    print('EXISTING_CASES', len(state), 'CURRENT_LOCATION_LINKS', sum(v[0] for v in state.values()))
    cases = {k: SimpleNamespace(domain='safisana', is_deleted=False, closed=False, xform_ids=v[1])
             for k, v in state.items()}
    counts = simulate(batch, imp.replay, cases)
    imp.check(counts == (156, 1, 113, 44) and len(cases) == 53, 'case counts')
    print('SIMULATED forms=%d creates=%d updates=%d closures=%d second_pass_writes=0' % counts)
    print('PRODUCTION_WRITES 0')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        sys.exit('STOP: audit incomplete (' + type(error).__name__ + ')')
