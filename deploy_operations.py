"""Install useful operations resources in the existing Lab, then verify live behavior."""
import io,json,os,uuid,zipfile
from datetime import datetime,timezone
from pathlib import Path
import boto3
from botocore.config import Config
import prepare_deploy,publish_upgrade_assets,update_operations_pages
from operations import validate_archive,digest

ROOT=Path(__file__).resolve().parent
ACCOUNT='649604032241';REGION='us-east-1';BUCKET='miracle77-backups-'+ACCOUNT
NAME='Miracle77Operations';TOPIC='Miracle77OperationsAlerts';ALARM='Miracle77ServiceHealth'

def main():
    s=boto3.Session(region_name=REGION)
    if s.client('sts').get_caller_identity()['Account']!=ACCOUNT:raise ValueError('Unexpected account')
    s3=s.client('s3');lam=s.client('lambda',config=Config(read_timeout=200,retries={'max_attempts':0}));events=s.client('events');sns=s.client('sns');cw=s.client('cloudwatch')
    print('Account checked; preparing private backup storage.',flush=True)
    try:s3.head_bucket(Bucket=BUCKET,ExpectedBucketOwner=ACCOUNT)
    except Exception as error:
        if getattr(error,'response',{}).get('Error',{}).get('Code')!='404':raise
        s3.create_bucket(Bucket=BUCKET)
    s3.put_public_access_block(Bucket=BUCKET,PublicAccessBlockConfiguration=dict(BlockPublicAcls=True,IgnorePublicAcls=True,BlockPublicPolicy=True,RestrictPublicBuckets=True))
    s3.put_bucket_encryption(Bucket=BUCKET,ServerSideEncryptionConfiguration={'Rules':[{'ApplyServerSideEncryptionByDefault':{'SSEAlgorithm':'AES256'}}]})
    try:rules=s3.get_bucket_lifecycle_configuration(Bucket=BUCKET)['Rules']
    except Exception as error:
        if getattr(error,'response',{}).get('Error',{}).get('Code')!='NoSuchLifecycleConfiguration':raise
        rules=[]
    rules=[r for r in rules if r['ID'] not in ('Miracle77DailyRetention','Miracle77RestoreCheckRetention')]
    rules.extend([dict(ID='Miracle77DailyRetention',Filter={'Prefix':'daily/'},Status='Enabled',Expiration={'Days':30}),dict(ID='Miracle77RestoreCheckRetention',Filter={'Prefix':'restore-check/'},Status='Enabled',Expiration={'Days':7})])
    s3.put_bucket_lifecycle_configuration(Bucket=BUCKET,LifecycleConfiguration={'Rules':rules})
    topic=sns.create_topic(Name=TOPIC)['TopicArn']
    attrs=sns.get_topic_attributes(TopicArn=topic)['Attributes']
    policy=json.loads(attrs['Policy']);sid='Miracle77HealthAlarmPublish'
    policy['Statement']=[x for x in policy['Statement'] if x.get('Sid')!=sid]
    policy['Statement'].append(dict(Sid=sid,Effect='Allow',Principal={'Service':'cloudwatch.amazonaws.com'},Action='SNS:Publish',Resource=topic,Condition={'StringEquals':{'aws:SourceAccount':ACCOUNT},'ArnEquals':{'aws:SourceArn':f'arn:aws:cloudwatch:{REGION}:{ACCOUNT}:alarm:{ALARM}'}}))
    sns.set_topic_attributes(TopicArn=topic,AttributeName='Policy',AttributeValue=json.dumps(policy))
    email=os.environ.get('OPS_NOTIFICATION_EMAIL')
    subscriptions=sns.list_subscriptions_by_topic(TopicArn=topic)['Subscriptions']
    if email and not any(x.get('Endpoint')==email and x.get('Protocol')=='email' for x in subscriptions):
        sns.subscribe(TopicArn=topic,Protocol='email',Endpoint=email)
    print('Private bucket and SNS topic configured; subscription confirmation requested if needed.',flush=True)
    update_operations_pages.main();prepare_deploy.main()
    files=list(json.loads((ROOT/'deploy/manifest.json').read_text(encoding='utf-8'))['site_files'])
    files=[x for x in files if x not in ('assets/health-status.json','assets/backup-status.json')]
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        z.write(ROOT/'operations.py','operations.py');z.writestr('backup-files.json',json.dumps(files))
    try:lam.get_function(FunctionName=NAME)
    except lam.exceptions.ResourceNotFoundException:
        lam.create_function(FunctionName=NAME,Runtime='python3.12',Role=f'arn:aws:iam::{ACCOUNT}:role/LabRole',Handler='operations.lambda_handler',Code={'ZipFile':archive.getvalue()},Timeout=180,MemorySize=256,Environment={'Variables':{'BACKUP_BUCKET':BUCKET,'ALERT_TOPIC':topic}})
        lam.get_waiter('function_active_v2').wait(FunctionName=NAME)
    else:
        lam.update_function_code(FunctionName=NAME,ZipFile=archive.getvalue());lam.get_waiter('function_updated_v2').wait(FunctionName=NAME)
        lam.update_function_configuration(FunctionName=NAME,Timeout=180,MemorySize=256,Environment={'Variables':{'BACKUP_BUCKET':BUCKET,'ALERT_TOPIC':topic}});lam.get_waiter('function_updated_v2').wait(FunctionName=NAME)
    schedules=[('Miracle77HealthCheck','rate(15 minutes)','health'),('Miracle77DailyBackup','cron(30 2 * * ? *)','backup')]
    for name,expression,kind in schedules:
        arn=events.put_rule(Name=name,ScheduleExpression=expression,State='DISABLED',Description='Miracle77 '+kind)['RuleArn']
        try:lam.add_permission(FunctionName=NAME,StatementId=name,Action='lambda:InvokeFunction',Principal='events.amazonaws.com',SourceArn=arn)
        except lam.exceptions.ResourceConflictException:pass
        response=events.put_targets(Rule=name,Targets=[{'Id':kind,'Arn':f'arn:aws:lambda:{REGION}:{ACCOUNT}:function:{NAME}','Input':json.dumps({'kind':kind}),'RetryPolicy':{'MaximumRetryAttempts':1,'MaximumEventAgeInSeconds':3600}}])
        if response['FailedEntryCount']:raise ValueError('Failed to register schedule')
    cw.put_metric_alarm(AlarmName=ALARM,AlarmDescription='Two consecutive unhealthy or missing 15-minute checks. Lab shutdown can cause missing reports.',Namespace='Miracle77/Operations',MetricName='AllHealthy',Statistic='Minimum',Period=900,EvaluationPeriods=2,DatapointsToAlarm=2,Threshold=1,ComparisonOperator='LessThanThreshold',TreatMissingData='breaching',ActionsEnabled=True,AlarmActions=[topic],OKActions=[topic],Unit='Count')
    print('Lambda and schedules configured; publishing website before snapshot.',flush=True)
    publish_upgrade_assets.main()
    results={}
    for kind in ('backup','health'):
        response=lam.invoke(FunctionName=NAME,Payload=json.dumps({'kind':kind}).encode())
        result=json.loads(response['Payload'].read())
        if response.get('FunctionError'):
            (ROOT/'audit/operations_lambda_error.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
            raise RuntimeError('Operations '+kind+' invocation failed; inspect local diagnostic')
        results[kind]=result;print('Live '+kind+': '+json.dumps(result),flush=True)
    s.client('logs').put_retention_policy(logGroupName='/aws/lambda/'+NAME,retentionInDays=7)
    for key in ('health-status.json','backup-status.json'):
        (ROOT/'assets'/key).write_bytes(s3.get_object(Bucket='miracle77-web',Key='assets/'+key)['Body'].read())
    health=json.loads((ROOT/'assets/health-status.json').read_text(encoding='utf-8'))
    if results['health']['status']!='healthy':
        print('Health failures: '+json.dumps([x for x in health['checks'] if not x['ok']],ensure_ascii=False),flush=True)
        raise RuntimeError('Health check did not pass')
    backup_key='daily/'+datetime.now(timezone.utc).astimezone(__import__('datetime').timezone(__import__('datetime').timedelta(hours=8))).date().isoformat()+'.zip'
    body=s3.get_object(Bucket=BUCKET,Key=backup_key)['Body'].read();manifest=validate_archive(body)
    prefix='restore-check/'+uuid.uuid4().hex+'/'
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        for name,meta in manifest['files'].items():
            target=prefix+name;s3.put_object(Bucket=BUCKET,Key=target,Body=z.read(name),ContentType=meta['content_type'])
            if digest(s3.get_object(Bucket=BUCKET,Key=target)['Body'].read())!=meta['sha256']:raise ValueError('Isolated restore mismatch')
    block=s3.get_public_access_block(Bucket=BUCKET)['PublicAccessBlockConfiguration']
    if not all(block.values()):raise ValueError('Backup storage not private')
    from urllib.request import urlopen
    from urllib.error import HTTPError
    try:
        with urlopen(f'https://{BUCKET}.s3.us-east-1.amazonaws.com/{backup_key}',timeout=15):raise ValueError('Anonymous backup read unexpectedly allowed')
    except HTTPError as error:
        if error.code!=403:raise
    print('Isolated restore verified; anonymous backup read denied.',flush=True)
    for name,expression,kind in schedules:
        events.enable_rule(Name=name)
        if events.describe_rule(Name=name)['State']!='ENABLED':raise ValueError('Schedule not enabled')
    alarm=cw.describe_alarms(AlarmNames=[ALARM])['MetricAlarms'][0]
    if alarm['AlarmActions']!=[topic] or alarm['TreatMissingData']!='breaching':raise ValueError('Alarm configuration differs')
    subscriptions=sns.list_subscriptions_by_topic(TopicArn=topic)['Subscriptions']
    report=dict(checked_at=datetime.now(timezone.utc).isoformat(),schedules_enabled=True,live=results,
        isolated_restore_files=len(manifest['files']),anonymous_read_denied=True,public_access_block=block,
        email_confirmed=sum(x['SubscriptionArn']!='PendingConfirmation' for x in subscriptions),email_pending=sum(x['SubscriptionArn']=='PendingConfirmation' for x in subscriptions))
    (ROOT/'audit/operations_deploy.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    publish_upgrade_assets.main()
    print('Operations deployment verified.',flush=True)

if __name__=='__main__':main()
