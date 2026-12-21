"""Upload only the citation-count fix; back up the live copies first."""
import io
import json
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent
BUCKET = 'miracle77-web'
FILES = {'analytics.html': 'text/html', 'ticket-stats.js': 'text/javascript',
         'assets/ticket-stats.json': 'application/json'}
LAMBDA = 'Miracle77MonthlyUpdate'


def main():
    session = boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account'] != '649604032241':
        raise ValueError('Unexpected AWS account')
    s3, api = session.client('s3'), session.client('lambda')
    backup = ROOT / 'audit/ticket_fix_backup' / datetime.now().strftime('%Y%m%d-%H%M%S')
    backup.mkdir(parents=True)
    for key in FILES:
        (backup / key.replace('/', '__')).write_bytes(s3.get_object(Bucket=BUCKET, Key=key)['Body'].read())
    code = urllib.request.urlopen(api.get_function(FunctionName=LAMBDA)['Code']['Location']).read()
    (backup / 'monthly-update.zip').write_bytes(code)
    print('Backup saved:', backup)

    for key, kind in FILES.items():
        body = (ROOT / key).read_bytes()
        s3.put_object(Bucket=BUCKET, Key=key, Body=body,
                      ContentType=kind + '; charset=utf-8', CacheControl='no-cache')
        if s3.get_object(Bucket=BUCKET, Key=key)['Body'].read() != body:
            raise RuntimeError('Read-back mismatch: ' + key)
        print('Uploaded', key)

    # Keep the deployed package as is and replace only ticket_stats.py.
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(code)) as old, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as new:
        if 'ticket_stats.py' not in old.namelist():
            raise ValueError('Deployed package has no ticket_stats.py')
        for item in old.infolist():
            data = (ROOT / 'ticket_stats.py').read_bytes() if item.filename == 'ticket_stats.py' else old.read(item)
            new.writestr(item, data)
    api.update_function_code(FunctionName=LAMBDA, ZipFile=out.getvalue())
    api.get_waiter('function_updated_v2').wait(FunctionName=LAMBDA)
    print('Updated Lambda', LAMBDA, '(ticket_stats.py only)')
    print(json.dumps({'result': 'done', 'backup': str(backup)}))


if __name__ == '__main__':
    main()
