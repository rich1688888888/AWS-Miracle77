"""Deploy and verify route assistance plus real Athena snapshot analysis."""
import hashlib
import json
import re
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen
import boto3
from botocore.exceptions import ClientError
import history_store
import prepare_deploy
import deploy_monthly_update

ROOT=Path(__file__).resolve().parent
BUCKET='miracle77-web'
NAME='Miracle77TripApi'


def api_request(url, data=None):
    request=Request(url, data=json.dumps(data).encode() if data is not None else None,
                    headers={'Content-Type':'application/json'})
    with urlopen(request,timeout=100) as response:
        return json.loads(response.read())


def main():
    session=boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account']!='649604032241':
        raise RuntimeError('Unexpected account')
    s3,glue,athena=session.client('s3'),session.client('glue'),session.client('athena')
    try:glue.get_database(Name=history_store.DATABASE)
    except glue.exceptions.EntityNotFoundException:
        glue.create_database(DatabaseInput={'Name':history_store.DATABASE,'Description':'Miracle77 public dataset snapshot statistics'})
    location=f's3://{BUCKET}/history/county-versions/'
    table=dict(Name='county_versions',TableType='EXTERNAL_TABLE',Parameters={'EXTERNAL':'TRUE','classification':'json'},
        StorageDescriptor={'Columns':[{'Name':name,'Type':kind} for name,kind in
            [('version','string'),('captured_at','string'),('city','string'),('records','bigint'),('mapped','bigint'),('core','bigint'),('speed','bigint')]],
            'Location':location,'InputFormat':'org.apache.hadoop.mapred.TextInputFormat',
            'OutputFormat':'org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat',
            'SerdeInfo':{'SerializationLibrary':'org.openx.data.jsonserde.JsonSerDe'}})
    try:
        existing=glue.get_table(DatabaseName=history_store.DATABASE,Name=table['Name'])['Table']
        if existing['StorageDescriptor']['Location']!=location:raise RuntimeError('Unexpected existing history table')
        glue.update_table(DatabaseName=history_store.DATABASE,TableInput=table)
    except glue.exceptions.EntityNotFoundException:
        glue.create_table(DatabaseName=history_store.DATABASE,TableInput=table)
    try:athena.get_work_group(WorkGroup=history_store.WORKGROUP)
    except athena.exceptions.InvalidRequestException:
        athena.create_work_group(Name=history_store.WORKGROUP,Description='Miracle77 limited snapshot analysis',Configuration={
            'EnforceWorkGroupConfiguration':True,'BytesScannedCutoffPerQuery':20_000_000,
            'PublishCloudWatchMetricsEnabled':False,
            'ResultConfiguration':{'OutputLocation':f's3://{BUCKET}/history/query-results/'}})
    print('Athena and Glue configured with a 20 MB query scan limit.',flush=True)
    snapshots=[]
    for page in s3.get_paginator('list_objects_v2').paginate(Bucket=BUCKET,Prefix='data-snapshots/'):
        snapshots.extend(p for p in page.get('Contents',[]) if re.fullmatch(r'data-snapshots/[a-f0-9]{64}\.json',p['Key']))
    archived=0
    for obj in sorted(snapshots,key=lambda p:p['LastModified'],reverse=True)[:60]:
        version=obj['Key'].split('/')[-1][:-5]
        rows=json.loads(s3.get_object(Bucket=BUCKET,Key=obj['Key'])['Body'].read())
        if not isinstance(rows,list) or not rows or any(row.get('dataset_version')!=version for row in rows):
            continue
        history_store.archive_snapshot(s3,rows,version,obj['LastModified'].isoformat())
        archived+=1
    if not archived:raise RuntimeError('No valid archived snapshots')
    history=history_store.history_dashboard()
    print(f'Athena verified: {archived} snapshots, {len(history["rows"])} county-version rows.',flush=True)
    api=session.client('lambda')
    archive=ROOT/'deploy/trip-api.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as package:
        for name in ('trip_api.py','history_store.py','geocode_nlsc.py','place_search.py','place_admin_names.json','auth_common.py'):
            package.write(ROOT/name,name)
    code=archive.read_bytes()
    role=api.get_function_configuration(FunctionName='GetTrafficData')['Role']
    try:existing=api.get_function(FunctionName=NAME)
    except api.exceptions.ResourceNotFoundException:existing=None
    if existing:
        if existing.get('Tags',{}).get('Project')!='Miracle77WebsiteUpgrade':raise RuntimeError('Unexpected existing trip function')
        api.update_function_code(FunctionName=NAME,ZipFile=code)
        api.get_waiter('function_updated_v2').wait(FunctionName=NAME)
    else:
        api.create_function(FunctionName=NAME,Runtime='python3.12',Role=role,Handler='trip_api.lambda_handler',
                            Code={'ZipFile':code},MemorySize=512,Timeout=90,Tags={'Project':'Miracle77WebsiteUpgrade'})
        api.get_waiter('function_active_v2').wait(FunctionName=NAME)
    cors={'AllowOrigins':['https://miracle77-web.s3.us-east-1.amazonaws.com'],
          'AllowMethods':['GET','POST'],'AllowHeaders':['content-type','authorization'],'MaxAge':300}
    try:url=api.get_function_url_config(FunctionName=NAME)['FunctionUrl']
    except api.exceptions.ResourceNotFoundException:
        url=api.create_function_url_config(FunctionName=NAME,AuthType='NONE',Cors=cors)['FunctionUrl']
    api.update_function_url_config(FunctionName=NAME,AuthType='NONE',Cors=cors)
    for statement,action,extra in [('PublicTripURL','lambda:InvokeFunctionUrl',{'FunctionUrlAuthType':'NONE'}),
                                    ('PublicTripInvoke','lambda:InvokeFunction',{'InvokedViaFunctionUrl':True})]:
        try:api.add_permission(FunctionName=NAME,StatementId=statement,Action=action,Principal='*',**extra)
        except api.exceptions.ResourceConflictException:pass
    # Requests below use public example destinations, never the user's location.
    nearby=api_request(url+'nearby',{'position':[120.6736,24.1477],'include_speed':False})
    route=api_request(url+'route',{'start':[120.686,24.1373],'end':[120.6474,24.1618],'radius':300,'include_speed':False})
    remote_history=api_request(url+'history')
    if len(route.get('geometry',{}).get('coordinates',[]))<3 or remote_history.get('engine')!='Amazon Athena':
        raise RuntimeError('Live feature verification failed')
    print(f'Live route: {route["distance_m"]} m, {len(route["points"])} corridor points; nearby: {len(nearby["points"])}.',flush=True)
    # Persist monthly summary archiving in the existing scheduled updater.
    api.update_function_code(FunctionName='Miracle77MonthlyUpdate',ZipFile=deploy_monthly_update.package())
    api.get_waiter('function_updated_v2').wait(FunctionName='Miracle77MonthlyUpdate')
    config=dict(api=url,routingProvider='OSRM',nearbyProvider='AWS Lambda',cloudFront=None,
                limitations=['Amazon Location and CloudFront denied by Learner Lab'])
    (ROOT/'assets/site-config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
    prepare_deploy.main()
    manifest=json.loads((ROOT/'deploy/manifest.json').read_text())
    import mimetypes
    for name,expected in manifest['site_files'].items():
        body=(ROOT/'deploy/site'/name).read_bytes()
        s3.put_object(Bucket=BUCKET,Key=name,Body=body,ContentType=(mimetypes.guess_type(name)[0] or 'application/octet-stream')+'; charset=utf-8',CacheControl='no-cache')
        if hashlib.sha256(s3.get_object(Bucket=BUCKET,Key=name)['Body'].read()).hexdigest()!=expected:
            raise RuntimeError('Website readback mismatch: '+name)
    try:session.client('logs').put_retention_policy(logGroupName='/aws/lambda/'+NAME,retentionInDays=7)
    except ClientError:pass
    report=dict(result='verified',api=url,archived_snapshots=archived,history_query_id=history['query_id'],
                route_distance_m=route['distance_m'],route_points=len(route['points']),nearby_points=len(nearby['points']),
                website_files=len(manifest['site_files']),limitations=config['limitations'])
    (ROOT/'audit/website_upgrade_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
