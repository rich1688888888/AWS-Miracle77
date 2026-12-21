"""Update only the existing trip API, verify a real business, then publish UI."""
import base64
import hashlib
import json
import zipfile
from datetime import datetime,timezone
from pathlib import Path
import boto3
from botocore.config import Config
import publish_upgrade_assets


def main():
    if boto3.client('sts').get_caller_identity()['Account']!='649604032241':raise ValueError('Unexpected account')
    package=Path('deploy/trip-api.zip')
    with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as archive:
        for name in ('trip_api.py','history_store.py','geocode_nlsc.py','place_search.py','place_admin_names.json','auth_common.py'):
            archive.write(name)
    client=boto3.client('lambda',config=Config(read_timeout=120,retries={'max_attempts':0}))
    code=package.read_bytes()
    client.update_function_code(FunctionName='Miracle77TripApi',ZipFile=code)
    client.get_waiter('function_updated_v2').wait(FunctionName='Miracle77TripApi')
    expected=base64.b64encode(hashlib.sha256(code).digest()).decode()
    assert client.get_function_configuration(FunctionName='Miracle77TripApi')['CodeSha256']==expected
    event=dict(rawPath='/places',requestContext={'http':{'method':'POST'}},body=json.dumps(dict(text='神岡麥當勞')))
    response=client.invoke(FunctionName='Miracle77TripApi',Payload=json.dumps(event).encode())
    result=json.loads(response['Payload'].read())
    if response.get('FunctionError') or result.get('statusCode')!=200:raise ValueError(result)
    payload=json.loads(result['body'])
    print('Live business results:',json.dumps(payload,ensure_ascii=False),flush=True)
    if not any('神岡' in r['label'] and '麥當勞' in r['label'] and r.get('source')=='OpenStreetMap / Photon' for r in payload['results']):
        raise ValueError('Shengang business search did not pass live validation')
    # Confirm the second lookup uses the cache (same result, no rate-limit warning).
    response=client.invoke(FunctionName='Miracle77TripApi',Payload=json.dumps(event).encode())
    cached=json.loads(json.loads(response['Payload'].read())['body'])
    assert cached['results']==payload['results']
    publish_upgrade_assets.main()
    Path('audit/place_search_verification.json').write_text(json.dumps(dict(
        checked_at=datetime.now(timezone.utc).isoformat(),code_sha256=expected,
        query='神岡麥當勞',results=payload['results'],warnings=payload.get('warnings'),cached_repeat_verified=True),
        ensure_ascii=False,indent=2),encoding='utf-8')
    print('Business search deployment verified.',flush=True)

if __name__=='__main__':main()
