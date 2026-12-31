"""Safisana fixed snapshot importer. Default is a read-only plan."""
import argparse
import base64
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree as ET

DOMAIN = 'safisana'


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def utc(dt):
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def prepare(rows, data, pin):
    check(hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest() == pin, 'metadata')
    result, closed, seen, times = [], set(), set(), set()
    for fid, row in sorted(rows.items(), key=lambda pair: datetime.fromisoformat(
            pair[1]['received_on'].replace('Z', '+00:00'))):
        stamp = datetime.fromisoformat(row['received_on'].replace('Z', '+00:00'))
        check(stamp.tzinfo and stamp not in times and row['archived'] is False and
              not row['edited_on'] and row['app_id'] and row['build_id'], 'source status')
        times.add(stamp)
        xml = base64.b64decode(data[fid], validate=True)
        check(row['sha256'] == {'form.xml': hashlib.sha256(xml).hexdigest()}, 'xml hash')
        root = ET.fromstring(xml)
        ids = root.findall('./{*}meta/{*}instanceID')
        check(len(ids) == 1 and ids[0].text in (fid, 'uuid:' + fid), 'xml id')
        actions = []
        for node in root.findall('.//{*}case'):
            cid = node.get('case_id')
            if not cid:
                continue
            ops = [c.tag.split('}')[-1] for c in node]
            check(cid not in closed and set(ops) <= {'update', 'close', 'create'}, 'case order')
            check('create' not in ops or cid not in seen, 'late create')
            seen.add(cid)
            if 'close' in ops:
                closed.add(cid)
            actions.append((cid, 'create' in ops, 'close' in ops))
        result.append((fid, row, xml, utc(stamp), actions))
    return result


def replay(batch, get_form, get_case, forwarders, post=None):
    def present(entry):
        fid, row, xml, stamp, actions = entry
        form = get_form(fid)
        if form is None:
            return False
        check(form.domain == DOMAIN and form.is_normal and not form.is_deleted and
              form.initial_processing_complete and form.app_id == row['app_id'] and
              form.build_id == row['build_id'] and utc(form.received_on) == stamp and
              form.get_xml() == xml, 'existing form mismatch')
        return True

    def verify_cases(state):
        for cid, (exists, closed, links) in state.items():
            case = get_case(cid)
            if not exists:
                check(case is None, 'create collision')
            else:
                check(case is not None and case.domain == DOMAIN and not case.is_deleted and
                      case.closed == closed and links.issubset(set(case.xform_ids)), 'case mismatch')

    check(not forwarders(), 'active forwarding')
    state, pending = {}, []
    for entry in batch:
        exists = present(entry)
        check(not (exists and pending), 'non-prefix history')
        if not exists:
            pending.append(entry)
        for cid, create, close in entry[4]:
            state.setdefault(cid, (not create, False, set()))
            if exists:
                state[cid] = (True, close, state[cid][2] | {entry[0]})
    verify_cases(state)
    print('PLAN missing=%d verified_existing=%d cases=%d' %
          (len(pending), len(batch)-len(pending), len(state)), flush=True)
    if post is None:
        return
    for index, entry in enumerate(pending, 1):
        fid, row, xml, stamp, actions = entry
        verify_cases({cid: state[cid] for cid, _, _ in actions})
        check(not forwarders() and not present(entry), 'target changed')
        print('BEGIN', index, flush=True)
        result = post(domain=DOMAIN, instance=xml, received_on=stamp.replace(tzinfo=None),
                      app_id=row['app_id'], build_id=row['build_id']).run()
        check(result.submission_type == 'normal' and 200 <= result.response.status_code < 300
              and present(entry), 'post verification')
        for cid, _, close in actions:
            state[cid] = (True, close, state[cid][2] | {fid})
        verify_cases({cid: state[cid] for cid, _, _ in actions})
        print('VERIFIED', index, flush=True)
    verify_cases(state)
    check(all(present(entry) for entry in batch), 'final verification')
    print('COMPLETE', len(batch), flush=True)


def inside(payload):
    from corehq.form_processor.models import CommCareCase, XFormInstance
    from corehq.form_processor.submission_post import SubmissionPost
    from corehq.sql_db.util import get_db_aliases_for_partitioned_query
    from corehq.motech.repeaters.models import Repeater
    aliases = list(get_db_aliases_for_partitioned_query())
    check(aliases, 'no partitions')

    def find(model, **filters):
        hits = [item for alias in aliases for item in model.objects.db_manager(alias).filter(**filters)]
        check(len(hits) <= 1, 'ambiguous id')
        return hits[0] if hits else None

    batch = prepare(payload['rows'], payload['data'], payload['pin'])
    check(len(batch) == 156, 'count')
    replay(batch, lambda fid: find(XFormInstance, form_id=fid),
           lambda cid: find(CommCareCase, case_id=cid),
           lambda: Repeater.objects.filter(domain=DOMAIN, is_paused=False).exists(),
           SubmissionPost if payload['write'] else None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('pin')
    parser.add_argument('--container', default='collectra-web-1')
    parser.add_argument('--write-reviewed-batch', action='store_true')
    args = parser.parse_args()
    check(args.container and args.container[0].isalnum(), 'target name')
    os.umask(0o077)
    root = Path('snapshot')
    lock = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    doc = json.loads((root / 'capture.json').read_text())
    rows = doc['records']
    check(not doc['held'] and len(rows) == 156 and doc['end'] == '2026-12-31T15:23:00Z'
          and all(Path(k).name == k and k not in ('', '.', '..') for k in rows), 'snapshot')
    data = {k: base64.b64encode((root / 'comparison-only' / k / 'form.xml').read_bytes()).decode()
            for k in rows}
    prepare(rows, data, args.pin)
    payload = dict(rows=rows, data=data, pin=args.pin, write=args.write_reviewed_batch)
    source = Path(__file__).read_text().rsplit("if __name__ ==", 1)[0]
    code = source + '\ninside(json.loads(' + repr(json.dumps(payload)) + '))'
    cmd = ['sudo', '-n', 'docker', 'exec', '-i', '-w', '/vendor', args.container,
           'uv', 'run', '--no-sync', 'python', 'manage.py', 'shell', '-c',
           'import sys; exec(sys.stdin.read())']
    with open('december-' + str(os.getpid()) + '.log', 'x') as log:
        print('Private log:', log.name, flush=True)
        result = subprocess.run(cmd, input=code, text=True, stdout=log, stderr=log)
    import re
    for line in Path(log.name).read_text(errors='replace').splitlines():
        if re.fullmatch(r'PLAN missing=[0-9]+ verified_existing=[0-9]+ cases=[0-9]+|COMPLETE [0-9]+', line):
            print(line)
    check(result.returncode == 0, 'review private log before any retry')
    print('Process finished. Check PLAN or COMPLETE in private log.')


if __name__ == '__main__':
    main()
