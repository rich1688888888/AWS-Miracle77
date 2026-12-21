"""Publish account-filtered AWS cost summaries; never expose identities or invoices."""
import json
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

ACCOUNT='649604032241'
BUCKET='miracle77-web'
KEY='assets/billing-status.json'
START='2026-09-21'


def summarize(rows):
    if any(row['unit']!='USD' for row in rows):raise ValueError('Unexpected billing currency')
    amounts=[Decimal(row['amount']) for row in rows]
    if not all(a.is_finite() for a in amounts):raise ValueError('Invalid billing amount')
    return dict(positive_cost_usd=str(sum((a for a in amounts if a>0),Decimal(0))),
                adjustments_usd=str(sum((a for a in amounts if a<0),Decimal(0))),
                net_cost_usd=str(sum(amounts,Decimal(0))))


def public_snapshot(report):
    rows=[{key:row[key] for key in ('start','end','service','record_type','amount','unit','estimated')}
          for row in report.get('rows',[])]
    snapshot=dict(source='AWS Cost Explorer',metric='UnblendedCost',currency='USD',
        status=report['status'],period_start=report['period_start'],period_end_exclusive=report['period_end_exclusive'],
        last_attempt_at=report['checked_at'],last_success_at=report['checked_at'] if rows else None,
        estimated=any(r['estimated'] for r in rows),rows=rows,sync_mode='manual')
    snapshot.update(summarize(rows) if rows else dict(positive_cost_usd=None,adjustments_usd=None,net_cost_usd=None))
    return snapshot


def collect(session,now):
    today=now.astimezone(timezone(timedelta(hours=8))).date()
    report=dict(checked_at=now.isoformat(),period_start=START,period_end_exclusive=(today+timedelta(days=1)).isoformat(),
                status='no_data',rows=[])
    client=session.client('ce',region_name='us-east-1',config=Config(read_timeout=30,retries={'max_attempts':0}))
    request=dict(TimePeriod={'Start':START,'End':report['period_end_exclusive']},Granularity='MONTHLY',Metrics=['UnblendedCost'],
        GroupBy=[{'Type':'DIMENSION','Key':'SERVICE'},{'Type':'DIMENSION','Key':'RECORD_TYPE'}],
        Filter={'Dimensions':{'Key':'LINKED_ACCOUNT','Values':[ACCOUNT]}})
    for _ in range(5):
        response=client.get_cost_and_usage(**request)
        for period in response.get('ResultsByTime',[]):
            for group in period.get('Groups',[]):
                metric=group['Metrics']['UnblendedCost']
                report['rows'].append(dict(start=period['TimePeriod']['Start'],end=period['TimePeriod']['End'],
                    service=group['Keys'][0],record_type=group['Keys'][1],amount=metric['Amount'],unit=metric['Unit'],
                    estimated=bool(period.get('Estimated'))))
        token=response.get('NextPageToken')
        if not token:break
        request['NextPageToken']=token
    else:raise ValueError('Billing pagination limit exceeded')
    if report['rows']:report['status']='available'
    return public_snapshot(report)


def retain_on_failure(previous,now,code):
    snapshot=dict(previous or {})
    snapshot.update(source='AWS Cost Explorer',status='stale' if snapshot.get('rows') else 'unavailable',
                    last_attempt_at=now.isoformat(),error_code=code)
    if not snapshot.get('rows'):
        snapshot.update(rows=[],last_success_at=None,positive_cost_usd=None,adjustments_usd=None,net_cost_usd=None)
    return snapshot


def lambda_handler(event,context):
    session=boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account']!=ACCOUNT:raise ValueError('Unexpected AWS account')
    s3=session.client('s3')
    try:previous=json.loads(s3.get_object(Bucket=BUCKET,Key=KEY)['Body'].read())
    except s3.exceptions.NoSuchKey:previous={}
    now=datetime.now(timezone.utc)
    last=previous.get('last_attempt_at')
    if last and not event.get('force') and datetime.fromisoformat(last).astimezone(timezone(timedelta(hours=8))).date()>=now.astimezone(timezone(timedelta(hours=8))).date():
        return dict(status=previous['status'],cached=True)
    try:
        snapshot=collect(session,now)
        if snapshot['status']=='no_data' and previous.get('rows'):
            snapshot=retain_on_failure(previous,now,'NoDataReturned')
        snapshot['sync_mode']='daily'
    except Exception as error:
        code=error.response['Error']['Code'] if isinstance(error,ClientError) else type(error).__name__
        snapshot=retain_on_failure(previous,now,code)
    s3.put_object(Bucket=BUCKET,Key=KEY,Body=json.dumps(snapshot,ensure_ascii=False).encode(),
                  ContentType='application/json; charset=utf-8',CacheControl='no-cache')
    # Do not log raw financial results, payer identities or API error messages.
    return dict(status=snapshot['status'],rows=len(snapshot['rows']),error_code=snapshot.get('error_code'))
