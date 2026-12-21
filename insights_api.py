"""Private, consent-based page activity and classroom satisfaction responses."""
import base64,json,time,uuid
from datetime import datetime,timedelta,timezone
import boto3
from boto3.dynamodb.conditions import Key,Attr
from auth_common import Unauthorized,require_admin

TABLE='Miracle77Insights'
PAGES={'index.html':'專案首頁','map.html':'科技執法地圖','analytics.html':'罰單熱區分析','architecture.html':'AWS 架構說明','poc.html':'POC 概念驗證','budget.html':'預算經費評估','log.html':'專題工作紀錄','feedback.html':'滿意度表單','admin.html':'管理後台'}
FEATURES={'map','route','nearby','search','overall'}

def today():return datetime.now(timezone(timedelta(hours=8))).date()

def activity(payload,user,accounts,table):
    from auth_api import consume
    page=payload.get('page')
    if payload.get('consent') is not True or page not in PAGES:raise ValueError('Invalid activity consent or page')
    now=int(time.time());minute=now//60
    consume(accounts,f'rate#activity#{minute}',300,(minute+2)*60)
    key=str(uuid.UUID(str(payload.get('event_id',uuid.uuid4()))));stamp=datetime.now(timezone.utc).isoformat()
    table.put_item(Item=dict(pk='views#'+today().isoformat(),sk=stamp+'#'+key,created_at=stamp,
        page=page,actor=user['username'] if user else '',event_id=key,expires_at=now+30*86400))
    return dict(saved=True,receipt=key)

def feedback(payload,user,accounts,table):
    from auth_api import consume
    if not user:raise Unauthorized('請先登入再填寫滿意度表單')
    score=payload.get('score');feature=payload.get('feature');comment=payload.get('comment','');anonymous=payload.get('anonymous',True)
    if type(score) is not int or not 1<=score<=5 or feature not in FEATURES or not isinstance(comment,str) or len(comment)>1000 or type(anonymous) is not bool:
        raise ValueError('Invalid feedback')
    now=int(time.time());day=today().isoformat()
    consume(accounts,f'rate#feedback#{user["username"]}#{day}',3,now+2*86400)
    stamp=datetime.now(timezone.utc).isoformat();key=str(uuid.UUID(str(payload.get('event_id',uuid.uuid4()))))
    table.put_item(Item=dict(pk='feedback#'+day,sk=stamp+'#'+key,created_at=stamp,score=score,
        feature=feature,comment=comment.strip(),anonymous=anonymous,actor='' if anonymous else user['username'],event_id=key,expires_at=now+30*86400))
    return dict(saved=True,receipt=key,message='感謝回饋，已送至管理後台')

def records(params,user,table):
    require_admin(user)
    kind=params.get('kind','views');day=params.get('date',today().isoformat())
    if kind not in ('views','feedback'):raise ValueError('Invalid record kind')
    selected=datetime.strptime(day,'%Y-%m-%d').date()
    if not today()-timedelta(days=29)<=selected<=today():raise ValueError('Date outside retention')
    partition=kind+'#'+selected.isoformat()
    options=dict(KeyConditionExpression=Key('pk').eq(partition),FilterExpression=Attr('expires_at').gt(int(time.time())),Limit=50,ScanIndexForward=False,ConsistentRead=True)
    cursor=params.get('cursor')
    if cursor:
        if len(cursor)>512:raise ValueError('Invalid cursor')
        last=json.loads(base64.urlsafe_b64decode(cursor))
        if set(last)!={'pk','sk'} or last['pk']!=partition or not isinstance(last['sk'],str) or len(last['sk'])>128:raise ValueError('Cursor outside requested date')
        options['ExclusiveStartKey']=last
    result=table.query(**options)
    keys=('created_at','page','actor') if kind=='views' else ('created_at','score','feature','comment','anonymous','actor')
    rows=[{key:(int(row[key]) if key=='score' else row.get(key,'')) for key in keys} for row in result.get('Items',[])]
    next_key=result.get('LastEvaluatedKey')
    token=base64.urlsafe_b64encode(json.dumps(next_key).encode()).decode() if next_key else None
    return dict(rows=rows,cursor=token,date=day,kind=kind,retention_days=30)

def handle(path,method,payload,event,user,accounts):
    if path=='admin/records':
        require_admin(user)
        if method!='GET':raise ValueError('Invalid method')
    table=boto3.resource('dynamodb').Table(TABLE)
    if path=='activity' and method=='POST':return activity(payload,user,accounts,table)
    if path=='feedback' and method=='POST':return feedback(payload,user,accounts,table)
    if path=='admin/records' and method=='GET':return records(event.get('queryStringParameters') or {},user,table)
    raise ValueError('Unknown insights operation')
