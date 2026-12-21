"""Classroom membership API. Never log credentials, tokens or roster records."""
import base64,gzip,hashlib,hmac,json,os,re,secrets,time
import boto3
from botocore.exceptions import ClientError
from auth_common import TABLE,Unauthorized,current_user,safe_user,session_key,token_from,is_speed

ITERATIONS=600000
SESSION_SECONDS=8*3600

def password_hash(password,salt,iterations=ITERATIONS):
    return hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),iterations).hex()

def verify_password(password,user):
    # An unknown account performs the same expensive operation.
    salt=user.get('salt','00'*16)
    actual=password_hash(password,salt,int(user.get('iterations',ITERATIONS)))
    return bool(user) and hmac.compare_digest(actual,user.get('password_hash','0'*64))

def consume(table,key,limit,expires):
    try:
        table.update_item(Key={'pk':key},UpdateExpression='SET expires_at=:expires ADD attempts :one',
            ConditionExpression='attribute_not_exists(attempts) OR attempts < :limit',
            ExpressionAttributeValues={':expires':expires,':one':1,':limit':limit})
    except ClientError as error:
        if error.response['Error']['Code']=='ConditionalCheckFailedException':raise OverflowError('登入嘗試太頻繁，請稍後再試')
        raise

def login(table,payload,event):
    username=str(payload.get('username','')).strip().lower();password=payload.get('password','')
    if not re.fullmatch(r'(?:[0-9]{8,10}|jdwang)',username) or not isinstance(password,str) or not 1<=len(password)<=128:
        raise ValueError('帳號或密碼不正確')
    now=int(time.time());minute=now//60;window=now//900
    consume(table,f'rate#global#{minute}',120,(minute+2)*60)
    ip=event.get('requestContext',{}).get('http',{}).get('sourceIp','unknown')
    iphash=hmac.new(os.environ['AUTH_RATE_SALT'].encode(),ip.encode(),hashlib.sha256).hexdigest()
    consume(table,f'rate#ip#{iphash}#{minute}',90,(minute+2)*60)
    failure_key=f'fail#{username}#{window}'
    failures=table.get_item(Key={'pk':failure_key},ConsistentRead=True).get('Item',{})
    if int(failures.get('attempts',0))>=5:raise OverflowError('此帳號登入失敗過多，請於 15 分鐘後重試')
    user=table.get_item(Key={'pk':'user#'+username},ConsistentRead=True).get('Item',{})
    valid=verify_password(password,user)
    if not valid or not user.get('enabled'):
        consume(table,failure_key,5,(window+2)*900)
        raise ValueError('帳號或密碼不正確')
    table.delete_item(Key={'pk':failure_key})
    token=secrets.token_urlsafe(32);expires=now+SESSION_SECONDS
    table.put_item(Item=dict(pk=session_key(token),username=username,expires_at=expires,credential_version=user.get('credential_version',0)))
    return dict(token=token,expires_at=expires,user=safe_user(user))

def points(user):
    from operations import marker,check_dataset
    session=boto3.Session(region_name='us-east-1');current=marker(session)
    body=session.client('s3').get_object(Bucket='miracle77-web',Key=current['snapshot_key'])['Body'].read()
    check_dataset(body,current)
    rows=json.loads(body)
    return rows if user and user.get('vip') is True else [row for row in rows if not is_speed(row)]

def change_password(table,user,payload,event):
    if user['kind']=='teacher_demo':raise PermissionError('公開教師展示帳號不開放修改密碼')
    old=payload.get('old_password');new=payload.get('new_password')
    if not isinstance(old,str) or len(old)>128 or not isinstance(new,str) or not 10<=len(new)<=128 or new==user['username']:
        raise ValueError('新密碼需為 10–128 字，且不可等於學號')
    now=int(time.time());window=now//900
    consume(table,f'rate#password#{user["username"]}#{window}',5,(window+2)*900)
    if not verify_password(old,user):raise ValueError('原密碼不正確')
    salt=secrets.token_hex(16)
    table.update_item(Key={'pk':user['pk']},UpdateExpression='SET salt=:salt,password_hash=:hash,iterations=:rounds,credential_version=:next',
        ConditionExpression='credential_version=:prior',ExpressionAttributeValues={':salt':salt,':hash':password_hash(new,salt),':rounds':ITERATIONS,':prior':user['credential_version'],':next':int(user['credential_version'])+1})
    table.delete_item(Key={'pk':session_key(token_from(event))})
    return dict(message='密碼已更新，請重新登入')

def response(status,data,event):
    body=json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()
    headers={'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store','Vary':'Authorization, Accept-Encoding'}
    encoding={k.lower():v for k,v in (event.get('headers') or {}).items()}.get('accept-encoding','')
    if status==200 and len(body)>20000 and any(p.strip().split(';')[0]=='gzip' and 'q=0' not in p for p in encoding.split(',')):
        headers['Content-Encoding']='gzip'
        return dict(statusCode=status,headers=headers,body=base64.b64encode(gzip.compress(body)).decode(),isBase64Encoded=True)
    return dict(statusCode=status,headers=headers,body=body.decode())

def lambda_handler(event,context):
    method=event.get('requestContext',{}).get('http',{}).get('method','GET')
    if method=='OPTIONS':return response(204,{},event)
    path=event.get('rawPath','/').strip('/')
    try:
        table=boto3.resource('dynamodb').Table(TABLE)
        raw=event.get('body') or '{}'
        if event.get('isBase64Encoded'):raw=base64.b64decode(raw).decode()
        if len(raw)>2048:raise ValueError('請求過長')
        payload=json.loads(raw)
        if not isinstance(payload,dict):raise ValueError('請求格式錯誤')
        if path=='health' and method=='GET':
            teacher=table.get_item(Key={'pk':'user#jdwang'},ConsistentRead=True).get('Item',{})
            if not teacher.get('enabled') or teacher.get('vip') is not True:raise RuntimeError('Class demo unavailable')
            boto3.resource('dynamodb').Table('Miracle77Insights').get_item(Key={'pk':'health#probe','sk':'probe'})
            result=dict(status='ok')
        elif path=='login' and method=='POST':result=login(table,payload,event)
        else:
            user=current_user(event,table)
            if path in ('activity','feedback','admin/records'):
                from insights_api import handle
                result=handle(path,method,payload,event,user,table)
            elif path=='points' and method=='GET':result=points(user)
            elif path=='me' and method=='GET':
                if not user:raise Unauthorized('請先登入')
                result=dict(user=safe_user(user))
            elif path=='logout' and method=='POST':
                if token_from(event):table.delete_item(Key={'pk':session_key(token_from(event))})
                result=dict(message='已登出')
            elif path=='password' and method=='POST':
                if not user:raise Unauthorized('請先登入')
                result=change_password(table,user,payload,event)
            else:return response(404,dict(error='找不到此功能'),event)
        return response(200,result,event)
    except Unauthorized as error:return response(401,dict(error=str(error)),event)
    except PermissionError as error:return response(403,dict(error=str(error)),event)
    except OverflowError as error:return response(429,dict(error=str(error)),event)
    except (ValueError,TypeError,KeyError):return response(400,dict(error='帳號、密碼或請求格式不正確'),event)
    except Exception as error:
        print('Membership request failed:',type(error).__name__)
        return response(503,dict(error='會員服務暫時無法使用，請稍後重試'),event)
