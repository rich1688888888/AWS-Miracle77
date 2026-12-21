"""Deploy private daily billing summary and publish verified website assets."""
import io,json,zipfile
from pathlib import Path
import boto3
from billing_update import public_snapshot,ACCOUNT,BUCKET,KEY
import publish_upgrade_assets
ROOT=Path(__file__).resolve().parent

def main():
    session=boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account']!=ACCOUNT:raise ValueError('Unexpected account')
    s3=session.client('s3');lam=session.client('lambda');events=session.client('events')
    seed=public_snapshot(json.loads((ROOT/'audit/billing_inspection.json').read_text(encoding='utf-8')))
    try:s3.head_object(Bucket=BUCKET,Key=KEY)
    except s3.exceptions.ClientError as error:
        if error.response['Error']['Code'] not in ('404','NoSuchKey'):raise
        s3.put_object(Bucket=BUCKET,Key=KEY,Body=json.dumps(seed).encode(),ContentType='application/json',CacheControl='no-cache')
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:z.write(ROOT/'billing_update.py','billing_update.py')
    name='Miracle77BillingUpdate'
    try:lam.get_function(FunctionName=name)
    except lam.exceptions.ResourceNotFoundException:
        lam.create_function(FunctionName=name,Runtime='python3.12',Role=f'arn:aws:iam::{ACCOUNT}:role/LabRole',Handler='billing_update.lambda_handler',Code={'ZipFile':archive.getvalue()},Timeout=180,MemorySize=128)
        lam.get_waiter('function_active_v2').wait(FunctionName=name)
    else:
        lam.update_function_code(FunctionName=name,ZipFile=archive.getvalue())
        lam.get_waiter('function_updated_v2').wait(FunctionName=name)
    reply=lam.invoke(FunctionName=name,Payload=b'{"force":true}')
    result=json.loads(reply['Payload'].read())
    if reply.get('FunctionError'):raise RuntimeError('Billing Lambda execution failed')
    daily=result.get('status')=='available'
    if daily:
        rule='Miracle77DailyBillingUpdate'
        arn=events.put_rule(Name=rule,ScheduleExpression='cron(15 2 * * ? *)',State='ENABLED',Description='Daily account-filtered cost summary at Taiwan 10:15')['RuleArn']
        try:lam.add_permission(FunctionName=name,StatementId='DailyBillingSchedule',Action='lambda:InvokeFunction',Principal='events.amazonaws.com',SourceArn=arn)
        except lam.exceptions.ResourceConflictException:pass
        targets=events.put_targets(Rule=rule,Targets=[{'Id':'BillingSummary','Arn':f'arn:aws:lambda:us-east-1:{ACCOUNT}:function:{name}'}])
        if targets['FailedEntryCount']:raise RuntimeError('Schedule target failed')
        if events.describe_rule(Name=rule)['State']!='ENABLED':raise RuntimeError('Schedule not enabled')
    try:session.client('logs').put_retention_policy(logGroupName='/aws/lambda/'+name,retentionInDays=7)
    except session.client('logs').exceptions.ResourceNotFoundException:pass
    snapshot=s3.get_object(Bucket=BUCKET,Key=KEY)['Body'].read()
    (ROOT/KEY).write_bytes(snapshot)
    info=json.loads((ROOT/'assets/site-info.json').read_text(encoding='utf-8'))
    info['billing_verified']=True
    desc='已讀取本 Lab 帳戶的 AWS Cost Explorer 服務費用與抵扣；當期仍為估算，不等於網站專屬費用或 Lab 額度餘額。'+('每日臺灣時間 10:15 自動更新，頁面讀取 S3 摘要。' if daily else '自動更新權限受限，頁面保留最近成功明細。')
    info['weekly_budget']=desc+' 累計預算目標約 $20，沒有自動停費保證。'
    info['completed'].append(['帳務明細同步',desc])
    info['services'].insert(-1,['EventBridge＋Lambda＋Cost Explorer',name,desc,'Cost Explorer API 每頁 $0.01；限制每日執行一次，失敗保留上次資料。'])
    info['verification'][-1]=['帳務與受限服務',desc+' CloudFront／Amazon Location 仍因 Lab 權限未啟用。','帳務已讀取／部分受限']
    (ROOT/'assets/site-info.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
    page=ROOT/'budget.html';html=page.read_text(encoding='utf-8')
    html=html.replace('帳務狀態：尚未取得可核對的 Billing 明細。','帳務狀態：已取得 AWS Cost Explorer 明細，見下方實際費用表。').replace('可能有更新延遲，不將此數字冒充實際結算，也不沿用缺乏帳單佐證的舊版金額。','顯示值可能經過四捨五入或延遲；Cost Explorer 淨額另列，不當成課程額度結算。')
    page.write_text(html,encoding='utf-8')
    publish_upgrade_assets.main()
    (ROOT/'audit/billing_deploy.json').write_text(json.dumps(dict(daily_enabled=daily,invocation=result),indent=2),encoding='utf-8')
    print('Billing summary published; daily enabled:',daily,flush=True)

if __name__=='__main__':main()
