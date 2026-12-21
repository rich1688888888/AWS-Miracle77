"""Deploy the monthly updater; test it before enabling its schedule."""
import hashlib
import json
import zipfile
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
import rebuild_datasets as rebuild
import dataset_upload as upload

ROOT = Path(__file__).resolve().parent
NAME = 'Miracle77MonthlyUpdate'


def package():
    if not (ROOT/'deploy/pdf-deps/pypdf/__init__.py').is_file():
        raise ValueError('Missing packaged pypdf dependency; install into deploy/pdf-deps before deployment')
    sources = json.loads((rebuild.REFRESH / 'manifest.json').read_text(encoding='utf-8'))
    # Preserve reviewed endpoint replacements across rebuilds of the package.
    registry = ROOT / 'deploy/monthly_sources.json'
    reviewed = {x['key']: x for x in json.loads(registry.read_text(encoding='utf-8'))} if registry.exists() else {}
    for source in sources:
        if source['key'] in reviewed:
            source['download_url'] = reviewed[source['key']]['download_url']
        rows = rebuild.load_csv(rebuild.REFRESH / (source['key'] + '.csv'))
        source.update(baseline_rows=len(rows), fields=list(rows[0]))
    registry = ROOT / 'deploy/monthly_sources.json'
    registry.parent.mkdir(exist_ok=True)
    registry.write_text(json.dumps(sources, ensure_ascii=False), encoding='utf-8')
    archive = ROOT / 'deploy/monthly-update.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as target:
        for item in ('reviewed_sources.json','reviewed_points.json'):
            if (ROOT/'deploy'/item).exists():target.write(ROOT/'deploy'/item,item)
        target.write(ROOT / 'certifi-ca.pem', 'certifi-ca.pem')
        target.write(ROOT / 'official_source_fetch.py', 'official_source_fetch.py')
        for name in ('monthly_update.py', 'dataset_upload.py', 'rebuild_datasets.py', 'geocode_nlsc.py','history_store.py','ticket_stats.py','pdf_source_monitor.py','build_source_status.py'):
            target.write(ROOT / name, name)
        target.write(registry, 'monthly_sources.json')
        target.write(ROOT / 'public_snapshot.py', 'public_snapshot.py')
        target.write(ROOT / 'auth_common.py', 'auth_common.py')
        target.write(ROOT/'assets/pdf-sources.json', 'pdf_sources.json')
        for path in (ROOT/'deploy/pdf-deps/pypdf').rglob('*.py'):
            target.write(path,path.relative_to(ROOT/'deploy/pdf-deps').as_posix())
        for path in (ROOT/'deploy/pdf-deps').glob('pypdf-*.dist-info/licenses/LICENSE'):
            target.write(path,'pypdf/LICENSE')
    return archive.read_bytes()


def main():
    code = package()
    session = boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account'] != '649604032241':
        raise ValueError('Unexpected AWS account')
    api = session.client('lambda', config=Config(read_timeout=920, retries={'max_attempts': 0}))
    role = api.get_function_configuration(FunctionName='GetTrafficData')['Role']
    try:
        existing = api.get_function(FunctionName=NAME)
    except api.exceptions.ResourceNotFoundException:
        existing = None
    if existing:
        if existing.get('Tags', {}).get('Project') != 'Miracle77MonthlyUpdate':
            raise ValueError('Existing function is not owned by this updater')
        api.update_function_code(FunctionName=NAME, ZipFile=code)
        api.get_waiter('function_updated_v2').wait(FunctionName=NAME)
    else:
        api.create_function(FunctionName=NAME, Runtime='python3.12', Role=role,
                            Handler='monthly_update.lambda_handler', Code={'ZipFile': code},
                            MemorySize=512, Timeout=900, Tags={'Project': 'Miracle77MonthlyUpdate'})
        api.get_waiter('function_active_v2').wait(FunctionName=NAME)
    result = api.invoke(FunctionName=NAME, InvocationType='RequestResponse', Payload=b'{"dry_run":true}')
    report = json.loads(result['Payload'].read())
    (ROOT / 'audit/monthly_update_dry_run.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    if result.get('FunctionError') or report.get('result') != 'validated_dry_run':
        raise RuntimeError('Monthly update test failed; schedule has not been enabled')
    # Publish the independently validated local deduplication fix first.
    import monthly_update
    table = session.resource('dynamodb').Table('TrafficEnforcement')
    ddb = session.client('dynamodb')
    settings = ddb.describe_table(TableName='TrafficEnforcement')['Table']
    if settings.get('BillingModeSummary', {}).get('BillingMode', 'PROVISIONED') != 'PAY_PER_REQUEST':
        ddb.update_table(TableName='TrafficEnforcement', BillingMode='PAY_PER_REQUEST')
        ddb.get_waiter('table_exists').wait(TableName='TrafficEnforcement')
    marker = table.get_item(Key={'id': upload.CURRENT_ID}, ConsistentRead=True)['Item']
    records, version, _ = upload.prepare_records()
    if version != marker['dataset_version']:
        monthly_update.publish(records, version, marker['dataset_version'], table, session.client('s3'))
        print('Validated local dataset published: ' + version, flush=True)
    # Run the updater for real and verify it can publish with its own LabRole.
    result = api.invoke(FunctionName=NAME, InvocationType='RequestResponse', Payload=b'{}')
    applied = json.loads(result['Payload'].read())
    (ROOT / 'audit/monthly_update_apply.json').write_text(json.dumps(applied, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(applied, ensure_ascii=False), flush=True)
    if result.get('FunctionError') or applied.get('result') not in ('published', 'unchanged'):
        raise RuntimeError('Live update failed; schedule has not been enabled')
    events = session.client('events')
    arn = api.get_function_configuration(FunctionName=NAME)['FunctionArn']
    rule = events.put_rule(Name=NAME, ScheduleExpression='cron(0 2 1 * ? *)', State='DISABLED',
                           Description='Monthly official coordinate CSV refresh, 1st day at 10:00 Asia/Taipei')
    try:
        api.add_permission(FunctionName=NAME, StatementId='MonthlyEventBridge', Action='lambda:InvokeFunction',
                           Principal='events.amazonaws.com', SourceArn=rule['RuleArn'])
    except api.exceptions.ResourceConflictException:
        pass
    response = events.put_targets(Rule=NAME, Targets=[{'Id': 'monthly-refresh', 'Arn': arn,
        'Input': '{}', 'RetryPolicy': {'MaximumRetryAttempts': 0, 'MaximumEventAgeInSeconds': 3600}}])
    if response.get('FailedEntryCount'):
        raise RuntimeError('Schedule target failed')
    events.enable_rule(Name=NAME)
    actual = events.describe_rule(Name=NAME)
    if actual['State'] != 'ENABLED':
        raise RuntimeError('Schedule did not enable')
    try:
        session.client('logs').put_retention_policy(logGroupName='/aws/lambda/' + NAME, retentionInDays=7)
    except ClientError as error:
        print('Log retention unavailable: ' + error.response['Error']['Code'])
    print('ENABLED: monthly on day 1 at 10:00 Asia/Taipei', flush=True)


if __name__ == '__main__':
    main()
