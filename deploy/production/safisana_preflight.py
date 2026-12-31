"""Check a verified XML snapshot against HQ. No submission or case writes."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree

QUERY = """
from collections import Counter, defaultdict
from corehq.form_processor.models import CommCareCase, XFormInstance
from corehq.sql_db.util import get_db_aliases_for_partitioned_query
from corehq.motech.repeaters.models import Repeater
import json, hashlib
def lookup(model, field, keys):
    result = defaultdict(list)
    aliases = list(get_db_aliases_for_partitioned_query())
    if not aliases:
        raise ValueError()
    for alias in aliases:
        for obj in model.objects.db_manager(alias).filter(**{field+'__in': list(keys)}):
            result[getattr(obj, field)].append(obj)
    return result

forms = lookup(XFormInstance, 'form_id', hashes)
cases = lookup(CommCareCase, 'case_id', deps)
counts = Counter(missing=0, identical_xml=0, conflict=0, case_review=0)
for key, digest in hashes.items():
    hits = forms[key]
    if not hits:
        counts['missing'] += 1
    elif (len(hits)==1 and hits[0].domain=='safisana' and hits[0].is_normal
          and not hits[0].is_deleted and hashlib.sha256(hits[0].get_xml()).hexdigest()==digest):
        counts['identical_xml'] += 1
    else:
        counts['conflict'] += 1
for key, creator in deps.items():
    hits = cases[key]
    if creator and not forms[creator]:
        counts['case_review'] += int(bool(hits))
    elif len(hits)!=1 or hits[0].domain!='safisana' or hits[0].is_deleted or hits[0].closed:
        counts['case_review'] += 1
counts['active_forwarders'] = Repeater.objects.filter(domain='safisana', is_paused=False).count()
print('PREFLIGHT '+json.dumps(dict(counts)))
"""


def snapshot(root, digest):
    doc = json.loads((root / 'capture.json').read_text())
    rows = doc['records']
    files = {i: r['sha256'] for i, r in rows.items()}
    if (doc['held'] or not files or
            hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest() != digest):
        raise ValueError()
    hashes, deps = {}, {}
    for key, expected in files.items():
        if set(expected) != {'form.xml'} or Path(key).name != key or key in ('.', '..', ''):
            raise ValueError()
        data = (root / 'comparison-only' / key / 'form.xml').read_bytes()
        hashes[key] = hashlib.sha256(data).hexdigest()
        if hashes[key] != expected['form.xml']:
            raise ValueError()
        xml = ElementTree.fromstring(data)
        ids = xml.findall('./{*}meta/{*}instanceID')
        if len(ids) != 1 or ids[0].text.removeprefix('uuid:') != key:
            raise ValueError()
        for case in xml.findall('.//{*}case'):
            cid = case.get('case_id')
            if cid:
                deps.setdefault(cid, None)
                if case.find('{*}create') is not None:
                    if deps[cid]:
                        raise ValueError()
                    deps[cid] = key
    return hashes, deps


if __name__ == '__main__':
    try:
        hashes, deps = snapshot(Path(sys.argv[1]), sys.argv[2])
        print('Verified XML:', len(hashes), 'Case references:', len(deps), flush=True)
        code = 'hashes = %r\ndeps = %r\n' % (hashes, deps) + QUERY
        result = subprocess.run(['sudo', '-n', 'docker', 'exec', '-i', '-w', '/vendor',
                                 'collectra-web-1', 'uv', 'run', '--no-sync', 'python',
                                 'manage.py', 'shell', '-c', 'import sys; exec(sys.stdin.read())'],
                                input=code, capture_output=True, text=True, check=True)
        line, = [x for x in result.stdout.splitlines() if x.startswith('PREFLIGHT ')]
        print(line)
    except Exception as error:
        sys.exit('STOP: preflight incomplete (' + type(error).__name__ + ')')
