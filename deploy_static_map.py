"""Deploy the Lab-independent map against the currently published dataset."""
import hashlib
import io
import json
import zipfile
from pathlib import Path
from urllib.request import urlopen

import boto3
import public_snapshot

ROOT = Path(__file__).resolve().parent
FILES = ('traffic-data.js', 'script.js', 'analytics.js', 'map.html', 'analytics.html')
MODULES = ('monthly_update.py', 'dataset_upload.py', 'public_snapshot.py', 'auth_common.py', 'certifi-ca.pem')


def main():
    session = boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account'] != '649604032241':
        raise RuntimeError('Unexpected AWS account')
    s3 = session.client('s3')
    table = session.resource('dynamodb').Table('TrafficEnforcement')
    marker = table.get_item(Key={'id': '__dataset_current__'}, ConsistentRead=True)['Item']
    body = s3.get_object(Bucket='miracle77-web', Key=marker['snapshot_key'])['Body'].read()
    if hashlib.sha256(body).hexdigest() != marker['snapshot_sha256']:
        raise ValueError('Live dataset checksum mismatch')
    rows = json.loads(body)
    if len(rows) != int(marker['row_count']):
        raise ValueError('Live dataset count mismatch')
    snapshot = public_snapshot.publish(s3, rows, marker['dataset_version'], marker.get('published_at'))
    (ROOT/public_snapshot.KEY).write_text(json.dumps(snapshot, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')

    # Preserve the deployed dependencies and replace only the changed modules.
    api = session.client('lambda')
    function = api.get_function(FunctionName='Miracle77MonthlyUpdate')
    with urlopen(function['Code']['Location'], timeout=30) as response:
        original = response.read()
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(original)) as source, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            if item.filename not in MODULES:
                target.writestr(item, source.read(item.filename))
        for name in MODULES:
            content = (ROOT/name).read_bytes()
            if name.endswith('.py'):
                compile(content, name, 'exec')
            target.writestr(name, content)
    result = api.update_function_code(FunctionName='Miracle77MonthlyUpdate', ZipFile=output.getvalue(),
                                      RevisionId=function['Configuration']['RevisionId'])
    api.get_waiter('function_updated_v2').wait(FunctionName='Miracle77MonthlyUpdate')
    config = api.get_function_configuration(FunctionName='Miracle77MonthlyUpdate')
    if config['CodeSha256'] != result['CodeSha256']:
        raise RuntimeError('Updater code changed during deployment')

    for name in FILES:
        content = (ROOT/name).read_bytes()
        content_type = 'text/html' if name.endswith('.html') else 'text/javascript'
        s3.put_object(Bucket='miracle77-web', Key=name, Body=content,
                      ContentType=content_type+'; charset=utf-8', CacheControl='no-cache')
        if s3.get_object(Bucket='miracle77-web', Key=name)['Body'].read() != content:
            raise RuntimeError(f'Website readback mismatch: {name}')
        print(f'Verified {name}', flush=True)
    report = dict(dataset_version=marker['dataset_version'], public_core_rows=snapshot['row_count'],
                  files=list(FILES)+[public_snapshot.KEY], updater_code_sha256=config['CodeSha256'])
    (ROOT/'audit/static_map_deployment.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
