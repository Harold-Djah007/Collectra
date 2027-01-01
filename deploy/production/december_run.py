"""Fixed Safisana batch. Only the explicitly requested gated mode permits live import."""
import base64
import fcntl
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import time
import zipfile

BACKUP = '/srv/collectra-data/backups/safisana-20261231T153315Z/'
ZIP = 'data-dump-safisana-2026-12-31T153319Z.zip'
BLOB = '2026-12-31_15.33-safisana-blobs.tar.gz'
SQL = 'postgres-all.sql.gz'
PIN = 'fde6f2fe8a238b595198d607ca80885a29d637c1e4c201328e777a9cd1b83bdc'
IMPORTER = '6ca13f83876031a9ae5383dbcfaaf523641d8b634244db883f072fe87c4ff55f'
LIVE = 'collectra-web-1'
DOCKER = ['sudo', '-n', 'docker']
PHASE = 'startup'
CREATED = []
LOG = None
TAG = 'safi-test-' + secrets.token_hex(6)


def require(condition):
    if not condition:
        raise RuntimeError(PHASE)


def step(name):
    global PHASE
    PHASE = name
    print(name, flush=True)


def run(*args, data=None, timeout=1800):
    proc = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=LOG, timeout=timeout)
    if proc.returncode:
        LOG.write(proc.stdout)
        raise RuntimeError(PHASE)
    return proc.stdout


def docker(*args, **kwargs):
    return run(*DOCKER, *args, **kwargs).decode().strip()


def image(service):
    return docker('inspect', '--format', '{{.Image}}', 'collectra-' + service + '-1')


def capacity():
    mem = int(re.search(r'MemAvailable:\s+(\d+)', Path('/proc/meminfo').read_text())[1])
    print('Host available MiB', mem // 1024, flush=True)
    # 5856 MiB combined sandbox limits plus 1312 MiB for host overhead.
    require(mem >= 7 * 1024 * 1024)
    path = docker('info', '--format', '{{.DockerRootDir}}')
    require(int(run('sudo', '-n', 'df', '-B1', '--output=avail', path).split()[-1]) > 12 * 1024**3)


def start(service, mb, cpus, env=None, command=(), options=()):
    step('sandbox ' + service)
    net = 'container:' + CREATED[0] if CREATED else 'none'
    args = ['run', '-d', '--pull=never', '--network', net, '--name', TAG + '-' + service,
            '--label', 'safisana.rehearsal=' + TAG, '--log-driver=none', '--no-healthcheck',
            '--security-opt=no-new-privileges', '--memory', str(mb)+'m', '--memory-swap',
            str(mb)+'m', '--cpus', str(cpus), '--pids-limit', '256']
    for k, v in (env or {}).items():
        args.extend(['-e', k+'='+v])
    cid = docker(*args, *options, images[service], *command)
    require(re.fullmatch('[a-f0-9]{64}', cid))
    CREATED.append(cid)
    info = json.loads(docker('inspect', cid))[0]
    require(info['HostConfig']['NetworkMode'] == net and not info['HostConfig']['PortBindings'])
    require(all(m['Type'] == 'volume' and m['Name'] not in production_volumes for m in info['Mounts']))
    return cid


def configure_couch(couch):
    require(couch in CREATED)
    require(docker('inspect', '--format', '{{index .Config.Labels "safisana.rehearsal"}}', couch) == TAG)
    db = docker('exec', LIVE, 'printenv', 'COUCHDB_DATABASE')
    require(db == 'commcarehq')
    step('sandbox CouchDB on-demand view indexing')
    # Only the disposable database. Explicit view queries still build indexes.
    command = """
    url=http://127.0.0.1:5984/_node/_local/_config/ken/$1
    auth="$COUCHDB_USER:$COUCHDB_PASSWORD"
    curl -fsS -u "$auth" -X PUT -H 'Content-Type: application/json' -d '"0"' "$url" >/dev/null
    curl -fsS -u "$auth" "$url"
    """
    for option in ('batch_channels', 'incremental_channels'):
        require(json.loads(docker('exec', couch, 'sh', '-ec', command, 'sh', option)) == '0')


def couch_ready(couch, web):
    require(couch in CREATED and web in CREATED)
    state = docker('inspect', '--format',
                   '{{.State.Running}} {{.State.OOMKilled}} {{.State.ExitCode}}', couch)
    require(re.fullmatch(r'(true|false) (true|false) [0-9]+', state))
    running, oom, code = state.split()
    print('Sandbox CouchDB running=' + running + ' oom=' + oom + ' exit=' + code, flush=True)
    require(state == 'true false 0')
    probe = ("import json,urllib.request; "
             "r=urllib.request.urlopen('http://127.0.0.1:5984/_up',timeout=5); "
             "print(json.load(r).get('status')=='ok')")
    require(docker('exec', '-w', '/vendor', web, 'uv', 'run', '--no-sync', 'python', '-I', '-c', probe, timeout=15) == 'True')


def check_restored_couch(couch, web):
    step('sandbox CouchDB post-restore observation')
    # The first run lost CouchDB 38 seconds after the document load.
    for attempt in range(4):
        if attempt:
            time.sleep(20)
        couch_ready(couch, web)
        usage = docker('stats', '--no-stream', '--format', '{{.MemUsage}}', couch, timeout=20)
        print('Sandbox CouchDB memory', usage, flush=True)


def cleanup():
    while CREATED:
        cid = CREATED[-1]
        require(docker('inspect', '--format', '{{index .Config.Labels "safisana.rehearsal"}}', cid) == TAG)
        docker('rm', '-f', '-v', cid)
        CREATED.pop()


def wait(cid, *cmd):
    for _ in range(60):
        if subprocess.run([*DOCKER, 'exec', cid, *cmd], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=30).returncode == 0:
            return
        time.sleep(2)
    raise RuntimeError(PHASE)


def backup(name):
    return run('sudo', '-n', 'cat', BACKUP+name)


def check_previous_failure(lines):
    matches = re.findall(r'An error occurred \(([A-Za-z0-9.]+)\) when calling the ([A-Za-z]+) operation', lines)
    require(matches)
    error, action = matches[-1]
    print('Previous storage error', action, error, flush=True)
    require(action == 'CreateBucket' and error in ('BucketAlreadyOwnedByYou', 'BucketAlreadyExists'))


INIT_BUCKET = """
import os
import boto3
url = os.environ['MINIO_URL']
if url != 'http://127.0.0.1:9980/' or os.environ['MINIO_ROOT_USER'] != 'rehearsal':
    raise RuntimeError('unexpected sandbox storage')
client = boto3.client('s3', endpoint_url=url, aws_access_key_id='rehearsal',
                      aws_secret_access_key=os.environ['MINIO_ROOT_PASSWORD'])
if client.list_buckets()['Buckets']:
    raise RuntimeError('expected empty sandbox')
client.create_bucket(Bucket='blobdb')
client.head_bucket(Bucket='blobdb')
if client.list_objects_v2(Bucket='blobdb', MaxKeys=1)['KeyCount'] != 0:
    raise RuntimeError('expected empty bucket')
"""


def bootstrap_bucket(web):
    require(web in CREATED and docker('inspect', '--format',
            '{{index .Config.Labels "safisana.rehearsal"}}', web) == TAG)
    require(docker('exec', web, 'sh', '-c', 'ls /sys/class/net') == 'lo')
    step('initialize empty sandbox BlobDB once')
    docker('exec', '-i', '-w', '/vendor', web, 'uv', 'run', '--no-sync', 'python', '-',
           data=INIT_BUCKET.encode(), timeout=90)


def setup():
    global images, production_volumes
    capacity()
    services = 'postgres couch redis minio zookeeper kafka elasticsearch6 web'.split()
    images = {s: image(s) for s in services}
    production_volumes = set(docker('volume', 'ls', '-q').splitlines())
    require(all(re.fullmatch('sha256:[0-9a-f]{64}', i) for i in images.values()))
    step('backup verification')
    result = run('sudo','-n','bash','-ceu','cd "$1"; sha256sum -c --strict SHA256SUMS','sh',BACKUP)
    require(set(result.decode().splitlines()) == {'./'+n+': OK' for n in (SQL, ZIP, BLOB)})
    archive = backup(ZIP)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        require(z.namelist().count('domain.gz') == 1 and not z.testzip())
        require(json.loads(gzip.decompress(z.read('domain.gz')))['name'] == 'safisana')
    pg = start('postgres', 640, .35, options=['--user','postgres','--entrypoint','bash'],
               command=['-ceu', 'export PGDATA=/var/lib/postgresql/data/replay; initdb -D "$PGDATA" -U rehearsal_admin --auth=trust >/dev/null; exec postgres -D "$PGDATA" -k /tmp -h 127.0.0.1 -c shared_buffers=48MB'])
    wait(pg, 'pg_isready','-h','127.0.0.1','-U','rehearsal_admin','-d','postgres')
    step('isolated SQL restore')
    docker('exec','-i',pg,'bash','-o','pipefail','-c',
           'gzip -dc | psql -Xq -v ON_ERROR_STOP=1 -h 127.0.0.1 -U rehearsal_admin -d postgres',
           data=backup(SQL))
    pw = secrets.token_hex(24)
    couch = start('couch', 1024, .25, dict(COUCHDB_USER='collectra', COUCHDB_PASSWORD=pw,
                                         ERL_FLAGS='+S 2:2'), ['--with-haproxy'])
    wait(couch, 'curl','-fsS','http://127.0.0.1:5984/_up')
    configure_couch(couch)
    docker('exec',couch,'sh','-ec',
           'for db in _users _replicator _global_changes commcarehq; do curl -sS -u "$COUCHDB_USER:$COUCHDB_PASSWORD" -X PUT "http://127.0.0.1:5984/$db?q=1&n=1"; done')
    start('redis', 160, .1)
    start('minio', 640, .35, dict(MINIO_ROOT_USER='rehearsal',MINIO_ROOT_PASSWORD=pw),
          ['server','--address',':9980','--console-address',':9981','/data'])
    start('zookeeper', 320, .15, dict(JVMFLAGS='-Xms64m -Xmx128m'))
    kafka = start('kafka', 640, .25, dict(KAFKA_ZOOKEEPER_CONNECT='127.0.0.1:2181',
                  KAFKA_ADVERTISED_LISTENERS='PLAINTEXT://127.0.0.1:9092',
                  KAFKA_LISTENERS='PLAINTEXT://127.0.0.1:9092', KAFKA_BROKER_ID='1',
                  KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR='1', KAFKA_TRANSACTION_STATE_LOG_MIN_ISR='1',
                  KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR='1', KAFKA_HEAP_OPTS='-Xms128m -Xmx256m'))
    start('elasticsearch6', 768, .25, {'ES_JAVA_OPTS':'-Xms320m -Xmx320m','discovery.type':'single-node'})
    wait(kafka,'bash','-c','exec 3<>/dev/tcp/127.0.0.1/9092')
    env = dict(CUSTOMSETTINGS='deployment.production.localsettings', COLLECTRA_HOST='isolated.invalid',
               COLLECTRA_ADMIN_EMAIL='test@isolated.invalid', DJANGO_SECRET_KEY=secrets.token_hex(40),
               POSTGRES_HOST='127.0.0.1', POSTGRES_PASSWORD=pw, COUCHDB_HOST='127.0.0.1:5984',
               COUCHDB_USER='collectra', COUCHDB_PASSWORD=pw, REDIS_URL='redis://127.0.0.1:6379',
               MINIO_URL='http://127.0.0.1:9980/', MINIO_ROOT_USER='rehearsal',MINIO_ROOT_PASSWORD=pw,
               ELASTICSEARCH_HOST='127.0.0.1', KAFKA_BROKER='127.0.0.1:9092', UV_OFFLINE='1',
               FORMPLAYER_AUTH_KEY=pw, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    for key in ('POSTGRES_DB','POSTGRES_USER','COUCHDB_DATABASE'):
        env[key] = docker('exec',LIVE,'printenv',key)
        require(re.fullmatch('[a-zA-Z0-9_-]+', env[key]))
    web = start('web', 1664, .65, env, ['-ec','mkdir -p /sharedfiles/log /sharedfiles/restore /sharedfiles/temp; exec sleep infinity'],
                ['--user','root','--entrypoint','sh'])
    require(docker('exec',web,'sh','-c','ls /sys/class/net') == 'lo')
    bootstrap_bucket(web)
    def manage(*args):
        docker('exec','-w','/vendor',web,'uv','run','--no-sync','python','manage.py',*args, timeout=3600)
    for command in ('sync_couch_views','create_kafka_topics'):
        step('sandbox '+command)
        manage(command)
    step('restore domain and CouchDB documents')
    docker('exec','-i',web,'sh','-c','cat >/tmp/domain.zip',data=archive)
    manage('load_domain_data','/tmp/domain.zip','--loader','domain','--loader','couch','--loader','toggles')
    check_restored_couch(couch, web)
    step('restore isolated BlobDB')
    docker('exec','-i',web,'sh','-c','cat >/tmp/blob.tar.gz',data=backup(BLOB))
    manage('run_blob_import','/tmp/blob.tar.gz')
    couch_ready(couch, web)
    step('verify historical form XML')
    manage('check_forms_have_xml','safisana','/tmp/report.csv')
    require(docker('exec',web,'sh','-c','wc -l </tmp/report.csv') == '1')
    couch_ready(couch, web)
    return web

WORKER = r"""
from corehq.form_processor.models import XFormInstance, CommCareCase
from corehq.apps.users.models import CouchUser
from corehq.sql_db.util import get_db_aliases_for_partitioned_query
from django.conf import settings
from celery.signals import before_task_publish
from django.core import mail
aliases = list(get_db_aliases_for_partitioned_query())
check(len(aliases)==1, 'unexpected database layout')
cases = CommCareCase.objects.db_manager(aliases[0])
forms = XFormInstance.objects.db_manager(aliases[0])
batch = prepare(payload['rows'], payload['data'], payload['pin'])
ids = set(payload['rows'])
cids = {k for entry in batch for k, _, _ in entry[4]}
workers = {ET.fromstring(entry[2]).findtext('./{*}meta/{*}userID') for entry in batch}
check(len(workers)==5 and all(k and CouchUser.get_by_user_id(k, domain=DOMAIN) for k in workers), 'worker')
check(len(cids)==53 and sum(create for e in batch for _,create,_ in e[4])==1 and
      sum(close for e in batch for _,_,close in e[4])==44, 'case count')
if sandbox:
    check(settings.DATABASES['default']['HOST']=='127.0.0.1' and
          settings.EMAIL_BACKEND.endswith('locmem.EmailBackend'), 'sandbox settings')
    mail.get_connection()
effects = []
def watch(sender=None, routing_key=None, **kwargs):
    if any(token in (str(sender)+' '+str(routing_key)).lower()
           for token in ['email', 'sms', 'notify', 'notification', 'forward', 'webhook']):
        effects.append(True)
before_task_publish.connect(watch, weak=False)
def state():
    rows = {c.case_id:[c.domain,c.owner_id,c.location_id,c.closed,c.is_deleted,
                       str(c.modified_on), sorted(c.xform_ids)] for c in cases.filter(case_id__in=cids)}
    return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()
locations = dict(cases.filter(case_id__in=cids).values_list('case_id','location_id'))
before = state()
if expected:
    check(expected == before, 'target changed')
normal = set(XFormInstance.objects.get_form_ids_in_domain(DOMAIN))
if payload['write']:
    check(not normal.intersection(ids), 'unexpected live overlap')
inside(payload)
check(dict(cases.filter(case_id__in=list(locations)).values_list('case_id','location_id')) == locations,
      'location changed')
if payload['write']:
    check(set(XFormInstance.objects.get_form_ids_in_domain(DOMAIN)) == normal | ids, 'inventory')
    for fid, row, xml, stamp, actions in batch:
        f = forms.get(form_id=fid)
        check(f.user_id == ET.fromstring(xml).findtext('./{*}meta/{*}userID'), 'worker mismatch')
check(not effects and (not sandbox or not getattr(mail, 'outbox', [])), 'delivery activity')
print('CHECKED',before,state(),flush=True)
"""


def invoke(target, payload, live, write, expected=None):
    require(target == live or target in CREATED)
    source = Path('december_import.py').read_bytes()
    require(hashlib.sha256(source).hexdigest() == IMPORTER)
    code = source.decode().rsplit('if __name__ ==', 1)[0]
    code += '\npayload=json.loads(%r)\nsandbox=%r\nexpected=%r\n' % (
        json.dumps(dict(payload, write=write)), target != live, expected)
    output = docker('exec','-i','-w','/vendor',target,'uv','run','--no-sync','python',
                    'manage.py','shell','-c','import sys; exec(sys.stdin.read())',
                    data=(code+WORKER).encode())
    LOG.write(output.encode()+b'\n')
    (before, after), = re.findall(r'^CHECKED ([a-f0-9]{64}) ([a-f0-9]{64})$', output, re.M)
    require(('PLAN missing=156 verified_existing=0 cases=53' if write else
             'PLAN missing=0 verified_existing=156 cases=53') in output.splitlines())
    if write:
        require('COMPLETE 156' in output.splitlines())
        require(re.findall(r'^VERIFIED (\d+)$', output, re.M) == [str(i) for i in range(1,157)])
    else:
        require(before == after == expected)
    return before, after


def execute(payload, apply):
    live = docker('inspect','--format','{{.Id}}',LIVE)
    require(re.fullmatch('[a-f0-9]{64}', live))
    try:
        target = setup()
        require(target in CREATED and live not in CREATED)
        step('isolated HQ replay')
        initial, final = invoke(target, payload, live, True)
        step('isolated HQ repeat verification')
        invoke(target, payload, live, False, final)
    except Exception:
        if len(CREATED) == 8:
            try:
                couch_ready(CREATED[1], CREATED[-1])
            except Exception:
                print('Sandbox CouchDB probe failed', flush=True)
        raise
    finally:
        cleanup()
    step('REHEARSAL PASS')
    if not apply:
        return
    require(docker('inspect','--format','{{.Id}}',LIVE) == live and image('web') == images['web'])
    step('LIVE import requested - check private log before retrying if interrupted')
    _, actual = invoke(live, payload, live, True, initial)
    require(actual == final)
    step('LIVE independent readback')
    invoke(live, payload, live, False, actual)
    step('LIVE VERIFIED 156 original XMLs and receipt timestamps, 53 cases')


def main():
    global LOG
    os.umask(0o077)
    require(sys.argv[1:] in ([], ['--apply-after-pass']))
    require(os.uname().nodename == 'collectra-prod-vm' and os.getuid() != 0)
    step('check previous sandbox storage failure')
    check_previous_failure(Path('safi-test-619dd5306003.log').read_text(errors='replace'))
    step('snapshot validation')
    root = Path('snapshot')
    lock = os.open(root, os.O_DIRECTORY | os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    LOG = open(TAG+'.log','xb',buffering=0)
    print('Private diagnostic file',LOG.name,flush=True)
    doc = json.loads((root/'capture.json').read_text())
    rows = doc['records']
    require(len(rows)==156 and not doc['held'] and doc['end']=='2026-12-31T15:23:00Z')
    require(hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()==PIN)
    data = {}
    for key, row in rows.items():
        xml = (root/'comparison-only'/key/'form.xml').read_bytes()
        require(row['sha256']=={'form.xml':hashlib.sha256(xml).hexdigest()})
        data[key] = base64.b64encode(xml).decode()
    require(hashlib.sha256(Path('december_import.py').read_bytes()).hexdigest()==IMPORTER)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    execute(dict(data=data,rows=rows,pin=PIN), bool(sys.argv[1:]))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('STOP', PHASE, type(error).__name__, 'sandbox label', TAG, flush=True)
        sys.exit(1)
