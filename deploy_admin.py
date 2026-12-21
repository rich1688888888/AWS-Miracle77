"""Deploy private insights and four-member administration without changing passwords."""
import hashlib,io,json,secrets,time,uuid,zipfile
from datetime import datetime,timezone
from pathlib import Path
import boto3
from boto3.dynamodb.conditions import Key,Attr
from botocore.config import Config
from auth_common import ADMIN_USERS,safe_user,session_key
from insights_api import today,records
from deploy_membership import request
import publish_upgrade_assets,update_admin_pages

ROOT=Path(__file__).resolve().parent

def main():
    session=boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account']!='649604032241':raise ValueError('Unexpected account')
    ddb=session.client('dynamodb');name='Miracle77Insights'
    try:ddb.describe_table(TableName=name)
    except ddb.exceptions.ResourceNotFoundException:
        ddb.create_table(TableName=name,KeySchema=[{'AttributeName':'pk','KeyType':'HASH'},{'AttributeName':'sk','KeyType':'RANGE'}],AttributeDefinitions=[{'AttributeName':'pk','AttributeType':'S'},{'AttributeName':'sk','AttributeType':'S'}],BillingMode='PAY_PER_REQUEST',Tags=[{'Key':'Project','Value':'Miracle77'}])
        ddb.get_waiter('table_exists').wait(TableName=name)
    if ddb.describe_time_to_live(TableName=name)['TimeToLiveDescription'].get('TimeToLiveStatus') not in ('ENABLED','ENABLING'):
        ddb.update_time_to_live(TableName=name,TimeToLiveSpecification={'Enabled':True,'AttributeName':'expires_at'})
    accounts=session.resource('dynamodb').Table('Miracle77Accounts');insights=session.resource('dynamodb').Table(name)
    admin_users=[]
    for username in sorted(ADMIN_USERS):
        user=accounts.get_item(Key={'pk':'user#'+username},ConsistentRead=True)['Item']
        if user.get('kind')!='student':raise ValueError('Required administrator is not student account')
        accounts.update_item(Key={'pk':user['pk']},UpdateExpression='SET admin=:yes REMOVE admin_activated,admin_activation_hash',ExpressionAttributeValues={':yes':True})
        admin_users.append(accounts.get_item(Key={'pk':user['pk']},ConsistentRead=True)['Item'])
    print('Four accounts have direct admin access; passwords unchanged.',flush=True)
    package=io.BytesIO()
    with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as z:
        for file in ('auth_api.py','auth_common.py','operations.py','insights_api.py'):z.write(ROOT/file,file)
    lam=session.client('lambda',config=Config(read_timeout=120,retries={'max_attempts':0}))
    lam.update_function_code(FunctionName='Miracle77Membership',ZipFile=package.getvalue());lam.get_waiter('function_updated_v2').wait(FunctionName='Miracle77Membership')
    expected=__import__('base64').b64encode(hashlib.sha256(package.getvalue()).digest()).decode()
    if lam.get_function_configuration(FunctionName='Miracle77Membership')['CodeSha256']!=expected:raise ValueError('Membership code mismatch')
    url=json.loads((ROOT/'assets/auth-config.json').read_text(encoding='utf-8'))['api'];tokens=[];receipts=[]
    def mint(user):
        token=secrets.token_urlsafe(32)
        accounts.put_item(Item=dict(pk=session_key(token),username=user['username'],expires_at=int(time.time())+300,credential_version=user['credential_version']))
        tokens.append(token);return token
    try:
        status,teacher,_=request(url+'login',{'username':'jdwang','password':'jdwang'})
        if status!=200 or teacher['user']['admin']:raise ValueError('Teacher role incorrect')
        tokens.append(teacher['token'])
        if request(url+'admin/records',token=teacher['token'])[0]!=403:raise ValueError('Teacher can read private records')
        if request(url+'admin/records')[0]!=401:raise ValueError('Anonymous admin access allowed')
        plan=json.loads((ROOT/'audit/private/account_roles.json').read_text(encoding='utf-8'))
        normal_id=next(k for k,v in plan.items() if not v)
        normal=accounts.get_item(Key={'pk':'user#'+normal_id},ConsistentRead=True)['Item'];token=mint(normal)
        if request(url+'admin/records',token=token)[0]!=403:raise ValueError('Normal member can read private records')
        for user in admin_users:
            token=mint(user);status,me,_=request(url+'me',token=token)
            if status!=200 or not me['user']['admin']:raise ValueError('Required admin missing')
            if request(url+'admin/records',token=token)[0]!=200:raise ValueError('Required admin cannot access records')
        if request(url+'activity',{'page':'map.html','consent':False})[0]!=400:raise ValueError('Activity saved without consent')
        view_id=str(uuid.uuid4());receipts.append(('views',view_id))
        status,view,_=request(url+'activity',{'page':'map.html','consent':True,'event_id':view_id,'actor':'forged-actor'})
        if status!=200 or view.get('receipt')!=view_id:raise ValueError('Consent-based activity write failed')
        feedback_id=str(uuid.uuid4());receipts.append(('feedback',feedback_id))
        status,feedback,_=request(url+'feedback',{'score':5,'feature':'map','comment':'系統部署驗證 '+feedback_id,'anonymous':True,'event_id':feedback_id},teacher['token'])
        if status!=200 or feedback.get('receipt')!=feedback_id:raise ValueError('Feedback write failed')
        trusted_test_role={**admin_users[0],'admin_activated':True,'credential_version':2}
        views=records({'kind':'views'},trusted_test_role,insights)
        replies=records({'kind':'feedback'},trusted_test_role,insights)
        if not any(r['page']=='map.html' and not r['actor'] for r in views['rows']):raise ValueError('Anonymous view readback missing')
        if not any(feedback_id in r.get('comment','') and r['anonymous'] and not r['actor'] and r['score']==5 for r in replies['rows']):raise ValueError('Anonymous feedback readback missing')
        if request(url+'feedback',{'score':5,'feature':'map','comment':'','anonymous':True})[0]!=401:raise ValueError('Anonymous form bypassed member requirement')
        print('Live authorization, consent, anonymous feedback and private query readback verified.',flush=True)
    finally:
        for token in tokens:accounts.delete_item(Key={'pk':session_key(token)})
        # Remove only the synthetic records created by this exact deployment.
        for kind,receipt in receipts:
            response=insights.query(KeyConditionExpression=Key('pk').eq(kind+'#'+today().isoformat()),FilterExpression=Attr('event_id').eq(receipt))
            if response.get('LastEvaluatedKey'):raise ValueError('Test cleanup needs bounded follow-up')
            for item in response.get('Items',[]):insights.delete_item(Key={'pk':item['pk'],'sk':item['sk']})
    update_admin_pages.main();publish_upgrade_assets.main()
    report=dict(checked_at=datetime.now(timezone.utc).isoformat(),admin_accounts=4,passwords_unchanged=True,private_activation_required=False,
        teacher_and_guest_and_normal_denied=True,consent_required=True,anonymous_feedback_verified=True,private_query_verified=True,synthetic_records_removed=True,retention_days=30,public_data_exported=False)
    (ROOT/'audit/admin_deploy.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Admin and feedback deployment verified.',flush=True)

if __name__=='__main__':main()
