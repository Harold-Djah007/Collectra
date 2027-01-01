"""Read-only Safisana comparison capture. Never feed this directly to an importer."""
import argparse
import getpass
import hashlib
import json
import os
import re
import sys
import warnings
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit, unquote
from xml.etree import ElementTree

HOST = 'www.commcarehq.org'
BASE = '/a/safisana/api/'
START = '2026-11-30T12:00:00Z'


def require(condition):
    if not condition:
        raise ValueError('validation')


def utc(value):
    dt = datetime.fromisoformat(value.removesuffix('Z') + ('+00:00' if value.endswith('Z') else ''))
    require(dt.utcoffset() is not None)
    return dt.astimezone(timezone.utc)


def reader(email, secret):
    require(re.fullmatch(r'[^:\s]+@[^:\s]+', email) and secret and not re.search(r'\s', secret))

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = build_opener(NoRedirect())

    def read(path):
        require(path.startswith(BASE) and not path.startswith('//'))
        request = Request('https://' + HOST + path)
        request.add_unredirected_header('Authorization', f'ApiKey {email}:{secret}')
        try:
            with opener.open(request, timeout=60) as response:
                require(response.status == 200)
                data = response.read(67108865)
                require(0 < len(data) <= 67108864)
                return data
        except HTTPError as exc:
            exc.close()
            raise RuntimeError(f'HTTP {exc.code}') from None
    return read


def inventory(read, end):
    results = {}
    total = None
    while True:
        query = urlencode(dict(received_on_start='2026-11-30T11:59:59', received_on_end=utc(end).replace(tzinfo=None).isoformat(),
                               limit=50, offset=len(results), format='json'))
        page = json.loads(read(BASE + 'v0.5/form/?' + query))
        meta = page['meta']
        if total is None:
            total = meta['total_count']
        require(meta['offset'] == len(results) and total == meta['total_count'])
        for item in page['objects']:
            key = item['id']
            require(item['domain'] == 'safisana' and re.fullmatch('[a-zA-Z0-9_-]+', key)
                    and key not in results and utc(item['received_on']) <= utc(end))
            results[key] = item
        if not meta['next']:
            require(len(results) == total and total > 0)
            return results
        require(page['objects'] and len(results) < total)


def capture(read, dest, end):
    require(utc(START) < utc(end))
    dest.mkdir(mode=0o700)
    raw = dest / 'comparison-only'
    raw.mkdir(mode=0o700)
    items = inventory(read, end)
    manifest = {}
    held = 0
    for key, item in items.items():
        if utc(item['received_on']) < utc(START):
            continue
        entry = manifest[key] = {k: item.get(k) for k in
                                 ('received_on', 'app_id', 'build_id', 'archived', 'type', 'edited_on')}
        if (item['archived'] not in (False, 'False', 'false') or item.get('problem')
                or item.get('edited_on') or item.get('initial_processing_complete') is False):
            held += 1
            continue
        files = item['attachments']
        require('form.xml' in files)
        folder = raw / key
        folder.mkdir(mode=0o700)
        hashes = entry['sha256'] = {}
        for name, info in files.items():
            require(name not in ('', '.', '..', 'metadata.json') and not re.search(r'[/\\:\x00-\x1f]', name))
            url = urlsplit(info['url'])
            path = BASE + 'form_attachment/v1/' + key + '/' + name
            require(url.scheme == 'https' and url.netloc == HOST and not url.query
                    and not url.fragment and unquote(url.path) == path)
            data = read(quote(path))
            require(len(data) == info['length'])
            if name == 'form.xml':
                require(b'<!DOCTYPE' not in data.upper() and b'\x00' not in data)
                root = ElementTree.fromstring(data)
                ids = root.findall('./{*}meta/{*}instanceID')
                require(len(ids) == 1 and ids[0].text in (key, 'uuid:' + key))
            with (folder / name).open('xb') as out:
                out.write(data)
            hashes[name] = hashlib.sha256(data).hexdigest()
        with (folder / 'metadata.json').open('x') as out:
            json.dump({'attachments': sorted(set(files) - {'form.xml'})}, out)
    require(items == inventory(read, end))
    with (dest / 'capture.json').open('x') as out:
        json.dump(dict(start=START, end=end, records=manifest, held=held), out)
    print('Window:', len(manifest), 'Captured:', len(manifest) - held, 'Held:', held)
    return held


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--end', default=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
    args = parser.parse_args()
    os.umask(0o077)
    warnings.simplefilter('error', getpass.GetPassWarning)
    try:
        require(utc(args.end) <= datetime.now(timezone.utc))
        require(sys.stdin.isatty() and args.output.is_absolute())
        for parent in args.output.resolve().parents:
            require(not (parent / '.git').exists())
        read = reader(input('CommCare email: ').strip(), getpass.getpass('Temporary API key: '))
        sys.exit(2 if capture(read, args.output, args.end) else 0)
    except Exception as exc:
        print('STOP. Do not use incomplete output.', str(exc) if type(exc) is RuntimeError else type(exc).__name__)
        sys.exit(1)
