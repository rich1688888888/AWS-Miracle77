"""Read only this Lab account's cost data; keep raw errors local."""
import json
from datetime import datetime,timedelta,timezone
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

ACCOUNT='649604032241'


def inspect():
    session=boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account']!=ACCOUNT:raise ValueError('Unexpected AWS account')
    now=datetime.now(timezone.utc)
    today=now.astimezone(timezone(timedelta(hours=8))).date()
    report=dict(checked_at=now.isoformat(),period_start='2026-09-21',period_end_exclusive=(today+timedelta(days=1)).isoformat(),
                source='AWS Cost Explorer',status='unavailable',currency='USD',rows=[],errors=[])
    ce=session.client('ce',config=Config(read_timeout=30,retries={'max_attempts':0}))
    request=dict(TimePeriod={'Start':report['period_start'],'End':report['period_end_exclusive']},Granularity='MONTHLY',
                 Metrics=['UnblendedCost'],GroupBy=[{'Type':'DIMENSION','Key':'SERVICE'},{'Type':'DIMENSION','Key':'RECORD_TYPE'}],
                 Filter={'Dimensions':{'Key':'LINKED_ACCOUNT','Values':[ACCOUNT]}})
    try:
        for _ in range(5):
            response=ce.get_cost_and_usage(**request)
            for period in response.get('ResultsByTime',[]):
                for group in period.get('Groups',[]):
                    metric=group['Metrics']['UnblendedCost']
                    report['rows'].append(dict(start=period['TimePeriod']['Start'],end=period['TimePeriod']['End'],
                        service=group['Keys'][0],record_type=group['Keys'][1],amount=metric['Amount'],unit=metric['Unit'],
                        estimated=bool(period.get('Estimated'))))
            token=response.get('NextPageToken')
            if not token:break
            request['NextPageToken']=token
        else:raise RuntimeError('Billing response exceeded bounded pagination')
        report['status']='available' if report['rows'] else 'no_data'
    except ClientError as error:
        report['errors'].append(dict(service='Cost Explorer',code=error.response['Error']['Code'],message=error.response['Error']['Message']))
    if report['status']!='available':
        try:
            response=session.client('cloudwatch',config=Config(read_timeout=20,retries={'max_attempts':0})).get_metric_statistics(
                Namespace='AWS/Billing',MetricName='EstimatedCharges',Dimensions=[{'Name':'Currency','Value':'USD'}],
                StartTime=now-timedelta(days=2),EndTime=now,Period=21600,Statistics=['Maximum'])
            points=sorted(response.get('Datapoints',[]),key=lambda p:p['Timestamp'])
            report['cloudwatch']=dict(status='available' if points else 'no_data')
            if points:
                p=points[-1]
                report['cloudwatch'].update(amount=str(p['Maximum']),timestamp=p['Timestamp'].isoformat(),currency='USD')
        except ClientError as error:
            report['errors'].append(dict(service='CloudWatch Billing',code=error.response['Error']['Code'],message=error.response['Error']['Message']))
    Path('audit/billing_inspection.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False),flush=True)
    return report

if __name__=='__main__':inspect()
