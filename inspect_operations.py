import json
from pathlib import Path
import boto3

s=boto3.Session(region_name='us-east-1')
assert s.client('sts').get_caller_identity()['Account']=='649604032241'
report={}
for kind,call in {
    'functions':lambda:[x['FunctionName'] for x in s.client('lambda').list_functions()['Functions']],
    'rules':lambda:[{'name':x['Name'],'state':x['State']} for x in s.client('events').list_rules(NamePrefix='Miracle77')['Rules']],
    'alarms':lambda:[x['AlarmName'] for x in s.client('cloudwatch').describe_alarms(AlarmNamePrefix='Miracle77')['MetricAlarms']],
    'topics':lambda:[x['TopicArn'].split(':')[-1] for x in s.client('sns').list_topics()['Topics']],
    'buckets':lambda:[x['Name'] for x in s.client('s3').list_buckets()['Buckets'] if x['Name'].startswith('miracle77')],
}.items():
    try:report[kind]=call()
    except Exception as e:report[kind]={'error':getattr(e,'response',{}).get('Error',{}).get('Code',type(e).__name__)}
Path('audit/operations_inspection.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print('Operations inspection saved.',flush=True)
