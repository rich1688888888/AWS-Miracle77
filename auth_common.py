"""Server-side opaque-session validation shared by member and trip APIs."""
import hashlib,re,time
import boto3

TABLE='Miracle77Accounts'
import os
ADMIN_USERS=frozenset(filter(None,os.getenv('ADMIN_IDS','').split(',')))

class Unauthorized(Exception):pass

def token_from(event):
    headers={k.lower():v for k,v in (event.get('headers') or {}).items()}
    auth=headers.get('authorization','')
    if not auth:return None
    if not auth.startswith('Bearer ') or not re.fullmatch(r'[A-Za-z0-9_-]{43}',auth[7:]):raise Unauthorized('登入狀態無效，請重新登入')
    return auth[7:]

def session_key(token):return 'session#'+hashlib.sha256(token.encode()).hexdigest()

def current_user(event,table=None,now=None):
    token=token_from(event)
    if not token:return None
    table=table if table is not None else boto3.resource('dynamodb').Table(TABLE)
    now=int(time.time()) if now is None else now
    session=table.get_item(Key={'pk':session_key(token)},ConsistentRead=True).get('Item',{})
    if int(session.get('expires_at',0))<=now:raise Unauthorized('登入已到期，請重新登入')
    user=table.get_item(Key={'pk':'user#'+session['username']},ConsistentRead=True).get('Item',{})
    if not user.get('enabled') or int(user.get('credential_version',0))!=int(session.get('credential_version',0)):
        raise Unauthorized('登入已失效，請重新登入')
    return user

def require_vip(event):
    user=current_user(event)
    if not user:raise Unauthorized('請先登入 VIP 帳號')
    if user.get('vip') is not True:raise PermissionError('此帳號為一般會員，尚未獲得 VIP 資格')
    return user

def is_admin(user):return bool(user and user.get('admin') is True and user.get('username') in ADMIN_USERS and user.get('kind')=='student')

def require_admin(user):
    if not user:raise Unauthorized('請先登入管理員帳號')
    if not is_admin(user):raise PermissionError('此帳號沒有後台權限')

def safe_user(user):
    result={key:user[key] for key in ('username','vip','kind')}
    result.update(admin=is_admin(user),needs_password_change=False,admin_activated=is_admin(user))
    return result

def is_speed(row):
    kind=row.get('type','')
    return '測速' in kind and not any(x in kind for x in ('多功能','租賃'))
