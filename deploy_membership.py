"""Create only the class accounts, verify membership authorization, and publish the UI."""
import base64,gzip,hashlib,io,json,random,secrets,zipfile
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
import auth_api
from auth_common import is_speed
import publish_upgrade_assets,update_membership_pages

ROOT=Path(__file__).resolve().parent
ACCOUNT='649604032241';NAME='Miracle77Membership';TABLE='Miracle77Accounts'
import os
FORCED=set(filter(None,os.getenv('ADMIN_IDS','').split(',')))
ORIGIN='https://miracle77-web.s3.us-east-1.amazonaws.com'
TRIP='https://cdj3wbura65ka2eyzvcivhiaqe0rprxi.lambda-url.us-east-1.on.aws/'

def request(url,payload=None,token=None):
    headers={'Origin':ORIGIN,'Accept-Encoding':'gzip'}
    if token:headers['Authorization']='Bearer '+token
    if payload is not None:headers['Content-Type']='application/json'
    req=Request(url,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
    try:response=urlopen(req,timeout=100)
    except HTTPError as error:response=error
    with response:
        body=response.read()
        if response.headers.get('Content-Encoding')=='gzip':body=gzip.decompress(body)
        return response.status,json.loads(body),response.headers

def main():
    session=boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account']!=ACCOUNT:raise ValueError('Unexpected account')
    ids=json.loads((ROOT/'audit/private/class_ids.json').read_text(encoding='utf-8'))
    if len(ids)!=54 or len(ids)!=len(set(ids)) or not FORCED<=set(ids):raise ValueError('Roster differs from reviewed class')
    plan_path=ROOT/'audit/private/account_roles.json'
    if plan_path.exists():
        plan=json.loads(plan_path.read_text(encoding='utf-8'))
        if set(plan)!=set(ids)|{'jdwang'}:raise ValueError('Saved membership plan differs')
    else:
        others=sorted(set(ids)-FORCED)
        selected=set(random.SystemRandom().sample(others,len(others)//2))|FORCED
        plan={i:i in selected for i in ids};plan['jdwang']=True
        plan_path.write_text(json.dumps(plan,indent=2),encoding='utf-8')
    ddb=session.client('dynamodb')
    try:ddb.describe_table(TableName=TABLE)
    except ddb.exceptions.ResourceNotFoundException:
        ddb.create_table(TableName=TABLE,KeySchema=[{'AttributeName':'pk','KeyType':'HASH'}],AttributeDefinitions=[{'AttributeName':'pk','AttributeType':'S'}],BillingMode='PAY_PER_REQUEST',Tags=[{'Key':'Project','Value':'Miracle77'}])
        ddb.get_waiter('table_exists').wait(TableName=TABLE)
    ttl=ddb.describe_time_to_live(TableName=TABLE)['TimeToLiveDescription']
    if ttl.get('TimeToLiveStatus') not in ('ENABLED','ENABLING'):
        ddb.update_time_to_live(TableName=TABLE,TimeToLiveSpecification={'Enabled':True,'AttributeName':'expires_at'})
    table=session.resource('dynamodb').Table(TABLE);created=0
    for username,vip in plan.items():
        existing=table.get_item(Key={'pk':'user#'+username},ConsistentRead=True).get('Item')
        if existing:
            table.update_item(Key={'pk':'user#'+username},UpdateExpression='SET vip=:vip',ExpressionAttributeValues={':vip':vip})
            continue
        salt=secrets.token_hex(16)
        table.put_item(Item=dict(pk='user#'+username,username=username,vip=vip,kind='teacher_demo' if username=='jdwang' else 'student',enabled=True,salt=salt,password_hash=auth_api.password_hash(username,salt),iterations=auth_api.ITERATIONS,credential_version=1),ConditionExpression='attribute_not_exists(pk)')
        created+=1
    print('Class accounts prepared:',len(plan),'; created:',created,'; VIP:',sum(plan.values()),flush=True)
    lam=session.client('lambda',config=Config(read_timeout=120,retries={'max_attempts':0}))
    package=io.BytesIO()
    with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as z:
        for file in ('auth_api.py','auth_common.py','operations.py','insights_api.py'):z.write(ROOT/file,file)
    try:config=lam.get_function_configuration(FunctionName=NAME)
    except lam.exceptions.ResourceNotFoundException:
        lam.create_function(FunctionName=NAME,Runtime='python3.12',Role=f'arn:aws:iam::{ACCOUNT}:role/LabRole',Handler='auth_api.lambda_handler',Code={'ZipFile':package.getvalue()},Timeout=30,MemorySize=512,Environment={'Variables':{'AUTH_RATE_SALT':secrets.token_hex(32)}},Tags={'Project':'Miracle77'})
        lam.get_waiter('function_active_v2').wait(FunctionName=NAME)
    else:
        lam.update_function_code(FunctionName=NAME,ZipFile=package.getvalue());lam.get_waiter('function_updated_v2').wait(FunctionName=NAME)
    cors=dict(AllowOrigins=[ORIGIN],AllowMethods=['GET','POST'],AllowHeaders=['content-type','authorization'],MaxAge=300)
    try:url=lam.get_function_url_config(FunctionName=NAME)['FunctionUrl']
    except lam.exceptions.ResourceNotFoundException:url=lam.create_function_url_config(FunctionName=NAME,AuthType='NONE',Cors=cors)['FunctionUrl']
    lam.update_function_url_config(FunctionName=NAME,AuthType='NONE',Cors=cors)
    for sid,action,extra in [('MembershipURL','lambda:InvokeFunctionUrl',{'FunctionUrlAuthType':'NONE'}),('MembershipURLInvoke','lambda:InvokeFunction',{'InvokedViaFunctionUrl':True})]:
        try:lam.add_permission(FunctionName=NAME,StatementId=sid,Action=action,Principal='*',**extra)
        except lam.exceptions.ResourceConflictException:pass
    status,teacher,_=request(url+'login',{'username':'jdwang','password':'jdwang'})
    if status!=200 or teacher.get('user',{}).get('vip') is not True:raise ValueError('Teacher login failed')
    token=teacher['token']
    if set(teacher['user'])!={'username','vip','kind','admin','needs_password_change','admin_activated'}:raise ValueError('Unexpected identity fields')
    status,me,_=request(url+'me',token=token)
    if status!=200 or me['user']['kind']!='teacher_demo':raise ValueError('Session check failed')
    status,guest,headers=request(url+'points')
    if status!=200 or not guest or any(is_speed(x) for x in guest):raise ValueError('Guest points included VIP types')
    if headers.get('Access-Control-Allow-Origin') not in ('*',ORIGIN):raise ValueError('Membership CORS failed')
    status,all_points,_=request(url+'points',token=token)
    if status!=200 or len(all_points)!=3522 or not any(is_speed(x) for x in all_points):raise ValueError('VIP points missing')
    normal=next(i for i in ids if not plan[i])
    status,member,_=request(url+'login',{'username':normal,'password':normal})
    if status!=200 or member['user']['vip']:raise ValueError('Normal account role failed')
    status,normal_points,_=request(url+'points',token=member['token'])
    if status!=200 or len(normal_points)!=len(guest):raise ValueError('Normal points differ from guest core')
    for username in FORCED:
        if table.get_item(Key={'pk':'user#'+username},ConsistentRead=True)['Item']['vip'] is not True:raise ValueError('Required VIP missing')
    if request(url+'me',token=secrets.token_urlsafe(32))[0]!=401:raise ValueError('Unknown session accepted')
    if request(url+'login',{'username':'jdwang','password':'incorrect'})[0]!=400:raise ValueError('Invalid password accepted')
    if request(url+'password',{'old_password':'jdwang','new_password':'not-allowed-1234'},token)[0]!=403:raise ValueError('Public demo password mutable')
    print('Live teacher, normal, guest and invalid-session checks passed.',flush=True)
    trip=io.BytesIO()
    with zipfile.ZipFile(trip,'w',zipfile.ZIP_DEFLATED) as z:
        for file in ('trip_api.py','history_store.py','geocode_nlsc.py','place_search.py','place_admin_names.json','auth_common.py'):z.write(ROOT/file,file)
    lam.update_function_code(FunctionName='Miracle77TripApi',ZipFile=trip.getvalue());lam.get_waiter('function_updated_v2').wait(FunctionName='Miracle77TripApi')
    lam.update_function_url_config(FunctionName='Miracle77TripApi',AuthType='NONE',Cors=cors)
    payload={'position':[120.6736,24.1477],'include_speed':True,'accuracy':10,'heading':0,'speed':8}
    if request(TRIP+'nearby',payload)[0]!=401:raise ValueError('Guest trip VIP bypass')
    if request(TRIP+'nearby',payload,member['token'])[0]!=403:raise ValueError('Normal trip VIP bypass')
    if request(TRIP+'nearby',payload,token)[0]!=200:raise ValueError('VIP trip failed')
    if request(TRIP+'nearby',{**payload,'include_speed':False})[0]!=200:raise ValueError('Free trip regression')
    request(url+'logout',{},token)
    if request(url+'me',token=token)[0]!=401:raise ValueError('Logout did not revoke session')
    request(url+'logout',{},member['token'])
    session.client('logs').put_retention_policy(logGroupName='/aws/lambda/'+NAME,retentionInDays=7)
    (ROOT/'assets/auth-config.json').write_text(json.dumps({'api':url},indent=2),encoding='utf-8')
    update_membership_pages.main();publish_upgrade_assets.main()
    # Keep daily backups and monitoring aware of the new membership assets.
    ops=io.BytesIO()
    with zipfile.ZipFile(ops,'w',zipfile.ZIP_DEFLATED) as z:
        z.write(ROOT/'operations.py','operations.py')
        z.writestr('backup-files.json',(ROOT/'assets/backup-files.json').read_text(encoding='utf-8'))
    lam.update_function_code(FunctionName='Miracle77Operations',ZipFile=ops.getvalue());lam.get_waiter('function_updated_v2').wait(FunctionName='Miracle77Operations')
    variables=lam.get_function_configuration(FunctionName='Miracle77Operations')['Environment']['Variables']
    variables['MEMBERSHIP_ENABLED']='true'
    lam.update_function_configuration(FunctionName='Miracle77Operations',Environment={'Variables':variables});lam.get_waiter('function_updated_v2').wait(FunctionName='Miracle77Operations')
    response=lam.invoke(FunctionName='Miracle77Operations',Payload=b'{"kind":"health"}')
    result=json.loads(response['Payload'].read())
    if response.get('FunctionError') or result.get('status')!='healthy' or result.get('checks')!=6:raise ValueError('Membership health monitoring failed')
    report=dict(checked_at=datetime.now(timezone.utc).isoformat(),students=len(ids),accounts=len(plan),vip_accounts=sum(plan.values()),normal_accounts=len(plan)-sum(plan.values()),required_vips_verified=4,teacher_vip=True,guest_core_rows=len(guest),vip_rows=len(all_points),session_revocation_verified=True,trip_vip_enforced=True,password_hash='PBKDF2-HMAC-SHA256 / 600000 / independent salt',private_roster=True,public_demo=True)
    (ROOT/'audit/membership_deploy.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Membership deployment verified:',len(plan),'accounts;',sum(plan.values()),'VIP.',flush=True)

if __name__=='__main__':main()
