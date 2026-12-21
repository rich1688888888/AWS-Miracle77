"""Read-only validation of the published API and website assets."""
import hashlib
import gzip
import json
import time
from collections import Counter
from datetime import datetime
from urllib.request import Request, urlopen

from dataset_upload import ROOT, prepare_records, save_report

API = 'https://l2thp552lo6l5l5smr3gqfhdqe0mohmf.lambda-url.us-east-1.on.aws/'
SITE = 'https://miracle77-web.s3.us-east-1.amazonaws.com/'
RUNTIME_STAMPS={'assets/health-status.json':'checked_at','assets/backup-status.json':'last_attempt_at'}


def verify_runtime(name,body,packaged):
    current=json.loads(body);prior=json.loads(packaged)
    stamp=RUNTIME_STAMPS[name]
    if datetime.fromisoformat(current[stamp])<datetime.fromisoformat(prior[stamp]):
        raise ValueError('Runtime status moved backwards: '+name)
    if name.endswith('health-status.json'):
        if current.get('status') not in ('healthy','degraded') or not current.get('checks'):
            raise ValueError('Invalid health summary')
        if not all(isinstance(x.get('ok'),bool) for x in current['checks']):raise ValueError('Invalid health check')
    elif current.get('status') not in ('available','failed'):
        raise ValueError('Invalid backup status')
    elif current['status']=='available' and not (current.get('private') is True and current.get('verified') is True and current.get('files',0)>0):
        raise ValueError('Backup verification fields missing')


def main():
    records, version, _ = prepare_records()
    expected = {r['logical_id']: dict(r, id=r['logical_id']) for r in records}
    started = time.monotonic()
    with urlopen(Request(API, headers={'Origin': SITE.rstrip('/'), 'Accept-Encoding': 'gzip'}), timeout=180) as response:
        wire_bytes = response.read()
        encoding = response.headers.get('Content-Encoding')
        api_bytes = gzip.decompress(wire_bytes) if encoding == 'gzip' else wire_bytes
        cors = response.headers.get('Access-Control-Allow-Origin')
    actual_rows = json.loads(api_bytes)
    actual = {r['id']: r for r in actual_rows}
    if len(actual_rows) != len(actual) or actual != expected:
        raise RuntimeError('Public API differs from the validated local snapshot')
    if cors not in ('*', SITE.rstrip('/')):
        raise RuntimeError(f'Unexpected API CORS header: {cors!r}')
    api_seconds = round(time.monotonic()-started, 2)
    manifest = json.loads((ROOT/'deploy/manifest.json').read_text(encoding='utf-8'))
    for name, expected_hash in manifest['site_files'].items():
        with urlopen(SITE+name, timeout=30) as response:
            public_bytes = response.read()
        if name in RUNTIME_STAMPS:
            verify_runtime(name,public_bytes,(ROOT/'deploy/site'/name).read_bytes())
        elif hashlib.sha256(public_bytes).hexdigest() != expected_hash:
            raise RuntimeError(f'Public website asset differs: {name}')
    report = dict(result='verified', dataset_version=version, rows=len(actual),
                  statuses=dict(Counter(r['coordinate_status'] for r in actual_rows)),
                  api_seconds=api_seconds, api_bytes=len(api_bytes), cors=cors,
                  wire_bytes=len(wire_bytes), content_encoding=encoding,
                  website_files_verified=list(manifest['site_files']),runtime_status_schema_and_time_verified=[n for n in RUNTIME_STAMPS if n in manifest['site_files']], website_url=SITE+'map.html')
    save_report('cloud_verification.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
