"""Archive per-version county statistics and query them through Athena."""
import json
import time
from collections import defaultdict
from datetime import datetime, timezone
import boto3

BUCKET='miracle77-web'
DATABASE='miracle77_history'
WORKGROUP='Miracle77History'


def archive_snapshot(s3, rows, version, captured_at):
    if len(version)!=64 or any(c not in '0123456789abcdef' for c in version):
        raise ValueError('Invalid dataset version')
    key=f'history/county-versions/{version}.jsonl'
    try:
        s3.head_object(Bucket=BUCKET,Key=key)
        return False
    except Exception as error:
        if getattr(error,'response',{}).get('Error',{}).get('Code') not in ('404','NoSuchKey','NotFound'):
            raise
    counties=defaultdict(lambda:dict(records=0,mapped=0,core=0,speed=0))
    for row in rows:
        if row.get('record_role')=='group':
            continue
        stats=counties[row['city']]
        stats['records']+=1
        stats['mapped']+=int(row.get('coordinate_status')=='verified' and row.get('geometry_type','Point')=='Point'
                             and row.get('operational_status')!='announcement_only')
        kind=row.get('type','')
        speed='測速' in kind and not any(word in kind for word in ('多功能','租賃'))
        stats['speed' if speed else 'core']+=1
    records=[dict(version=version,captured_at=captured_at,city=city,**stats) for city,stats in sorted(counties.items())]
    body='\n'.join(json.dumps(row,ensure_ascii=False) for row in records)+'\n'
    s3.put_object(Bucket=BUCKET,Key=key,Body=body.encode(),ContentType='application/x-ndjson')
    return True


def history_dashboard():
    s3=boto3.client('s3')
    try:
        cached=s3.get_object(Bucket=BUCKET,Key='history/dashboard.json')
        if cached['LastModified'].timestamp()>time.time()-600:
            return json.loads(cached['Body'].read())
    except s3.exceptions.NoSuchKey:
        pass
    from trip_api import quota
    quota('history',12)
    athena=boto3.client('athena')
    response=athena.start_query_execution(
        QueryString=f'SELECT version,captured_at,city,records,mapped,core,speed FROM {DATABASE}.county_versions ORDER BY captured_at,city',
        QueryExecutionContext={'Database':DATABASE},WorkGroup=WORKGROUP,
        ResultReuseConfiguration={'ResultReuseByAgeConfiguration':{'Enabled':False}})
    query_id=response['QueryExecutionId']
    for _ in range(35):
        execution=athena.get_query_execution(QueryExecutionId=query_id)['QueryExecution']
        state=execution['Status']['State']
        if state=='SUCCEEDED':break
        if state in ('FAILED','CANCELLED'):
            raise RuntimeError('Athena history query failed: '+execution['Status'].get('StateChangeReason',state))
        time.sleep(1)
    else:
        athena.stop_query_execution(QueryExecutionId=query_id)
        raise RuntimeError('Athena query timed out')
    result=[]
    token=None
    first=True
    while True:
        options=dict(QueryExecutionId=query_id,MaxResults=1000)
        if token:options['NextToken']=token
        page=athena.get_query_results(**options)
        rows=page['ResultSet']['Rows']
        if first:
            rows=rows[1:]
            first=False
        for row in rows:
            values=[item.get('VarCharValue','') for item in row['Data']]
            entry=dict(zip(('version','captured_at','city','records','mapped','core','speed'),values))
            for key in ('records','mapped','core','speed'):entry[key]=int(entry[key])
            result.append(entry)
        token=page.get('NextToken')
        if not token:break
    response=dict(engine='Amazon Athena',generated_at=datetime.now(timezone.utc).isoformat(),
                  scanned_bytes=execution.get('Statistics',{}).get('DataScannedInBytes',0),
                  rows=result,query_id=query_id)
    s3.put_object(Bucket=BUCKET,Key='history/dashboard.json',Body=json.dumps(response,ensure_ascii=False).encode(),
                  ContentType='application/json',CacheControl='max-age=60')
    return response
