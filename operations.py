"""Bounded health checks and private, checksum-verified public-data backups."""
import gzip,hashlib,io,json,os,time,zipfile
from datetime import datetime,timedelta,timezone
from urllib.request import Request,urlopen
import boto3
from boto3.dynamodb.types import TypeSerializer
from botocore.config import Config

SITE='miracle77-web'
TABLE='TrafficEnforcement'
API='https://l2thp552lo6l5l5smr3gqfhdqe0mohmf.lambda-url.us-east-1.on.aws/'
TRIP='https://cdj3wbura65ka2eyzvcivhiaqe0rprxi.lambda-url.us-east-1.on.aws/'
MAX_BYTES=25*1024*1024

def digest(body):return hashlib.sha256(body).hexdigest()
def encode(value):return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()
def now_utc():return datetime.now(timezone.utc)
def missing(error):return getattr(error,'response',{}).get('Error',{}).get('Code') in ('404','NoSuchKey','NotFound')

def marker(session):
    item=session.resource('dynamodb').Table(TABLE).get_item(Key={'id':'__dataset_current__'},ConsistentRead=True).get('Item',{})
    version=item.get('dataset_version','')
    if len(version)!=64 or any(c not in '0123456789abcdef' for c in version):raise ValueError('Invalid published version')
    if item.get('snapshot_bucket')!=SITE or item.get('snapshot_key')!=f'data-snapshots/{version}.json':raise ValueError('Unexpected snapshot')
    return item

def check_dataset(body,current):
    if digest(body)!=current['snapshot_sha256']:raise ValueError('Dataset checksum mismatch')
    rows=json.loads(body)
    if not isinstance(rows,list) or len(rows)!=int(current['row_count']):raise ValueError('Dataset count mismatch')
    if any(r.get('dataset_version')!=current['dataset_version'] for r in rows):raise ValueError('Dataset version mismatch')
    return len(rows)

def validate_archive(body):
    if len(body)>MAX_BYTES:raise ValueError('Archive too large')
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        names=z.namelist()
        if len(names)!=len(set(names)) or len(names)>105:raise ValueError('Unexpected archive entries')
        if sum(x.file_size for x in z.infolist())>MAX_BYTES:raise ValueError('Unpacked archive too large')
        manifest=json.loads(z.read('manifest.json'))
        if set(names)!=set(manifest['files'])|{'manifest.json'}:raise ValueError('Manifest entries differ')
        for name,meta in manifest['files'].items():
            if name.startswith('/') or '\\' in name or '..' in name.split('/'):raise ValueError('Unsafe archive path')
            content=z.read(name)
            if digest(content)!=meta['sha256'] or len(content)!=meta['bytes']:raise ValueError('Backup checksum mismatch')
        current=manifest['dataset']
        check_dataset(z.read(current['snapshot_key']),current)
        return manifest

def read_json(s3,key):return json.loads(s3.get_object(Bucket=SITE,Key=key)['Body'].read())
def write_json(s3,key,value):s3.put_object(Bucket=SITE,Key=key,Body=encode(value),ContentType='application/json; charset=utf-8',CacheControl='no-cache')

def fetch(url,method='GET'):
    started=time.monotonic()
    request=Request(url,method=method,headers={'User-Agent':'Miracle77Health/1.0','Accept-Encoding':'gzip','Origin':'https://miracle77-web.s3.us-east-1.amazonaws.com'})
    with urlopen(request,timeout=12) as response:
        body=response.read(6*1024*1024+1)
        if len(body)>6*1024*1024:raise ValueError('Response too large')
        if response.headers.get('Content-Encoding')=='gzip':body=gzip.decompress(body)
        if len(body)>6*1024*1024:raise ValueError('Response too large')
        return body,round((time.monotonic()-started)*1000),response.status

def fresh(value,now,hours):
    if not value:return False
    elapsed=(now-datetime.fromisoformat(value)).total_seconds()
    return -300<=elapsed<=hours*3600

def health(session,now):
    s3=session.client('s3');checks=[]
    def run(name,check):
        started=time.monotonic()
        try:detail=check();ok=True
        except Exception as error:detail=type(error).__name__;ok=False
        checks.append(dict(name=name,ok=ok,detail=detail,elapsed_ms=round((time.monotonic()-started)*1000)))
    def website():
        body,ms,status=fetch('https://miracle77-web.s3.us-east-1.amazonaws.com/map.html')
        if status!=200 or b'script.js' not in body or b'trip.js' not in body:raise ValueError('Website content invalid')
        return 'HTTP 200；地圖頁及行程程式引用正常'
    def dataset():
        current=marker(session);body,ms,status=fetch(API)
        if status!=200:raise ValueError('Unexpected API status')
        # A publication during the request is retried once before reporting failure.
        after=marker(session)
        if current['dataset_version']!=after['dataset_version']:
            current=after;body,ms,status=fetch(API)
        count=check_dataset(body,current)
        return f'HTTP 200；{count} 筆；版本及 SHA-256 一致'
    def trip():
        body,ms,status=fetch(TRIP,method='OPTIONS')
        if status not in (200,204):raise ValueError('Trip endpoint unavailable')
        return f'HTTP {status}；連線及預檢正常（不代表外部路線與搜尋供應商正常）'
    def backup_fresh():
        info=read_json(s3,'assets/backup-status.json')
        if info.get('status')!='available' or not fresh(info.get('last_success_at'),now,36):raise ValueError('Backup missing, failed or stale')
        return '最近 36 小時內完成校驗備份'
    def monthly():
        info=read_json(s3,'update-status/latest.json')
        stamp=next((info[k] for k in ('checked_at','finished_at','started_at','updated_at','captured_at') if info.get(k)),None)
        if not fresh(stamp,now,40*24):raise ValueError('Monthly update missing or stale')
        return '最近 40 天內執行過更新；來源成功與否另見來源狀態'
    def membership():
        url=read_json(s3,'assets/auth-config.json')['api'].rstrip('/')+'/health'
        body,ms,status=fetch(url)
        if status!=200 or json.loads(body).get('status')!='ok':raise ValueError('Membership service unavailable')
        return 'HTTP 200；會員 API 與私人帳號資料表可讀取'
    run('網站地圖頁',website);run('點位 API 與資料一致性',dataset);run('行程 API 連線',trip)
    run('每日備份新鮮度',backup_fresh);run('每月更新執行紀錄',monthly)
    if os.environ.get('MEMBERSHIP_ENABLED')=='true':run('會員登入服務',membership)
    healthy=all(x['ok'] for x in checks)
    notifications=dict(state='unknown',confirmed=0,pending=0)
    try:
        subscribers=session.client('sns').list_subscriptions_by_topic(TopicArn=os.environ['ALERT_TOPIC'])['Subscriptions']
        notifications=dict(confirmed=sum(x['SubscriptionArn']!='PendingConfirmation' for x in subscribers),pending=sum(x['SubscriptionArn']=='PendingConfirmation' for x in subscribers))
        notifications['state']='confirmed' if notifications['confirmed'] else 'pending'
    except Exception:pass
    report=dict(checked_at=now.isoformat(),status='healthy' if healthy else 'degraded',checks=checks,interval_minutes=15,notifications=notifications)
    write_json(s3,'assets/health-status.json',report)
    session.client('cloudwatch').put_metric_data(Namespace='Miracle77/Operations',MetricData=[{'MetricName':'AllHealthy','Value':int(healthy),'Unit':'Count','Timestamp':now}])
    return dict(status=report['status'],checks=len(checks))

def backup(session,now):
    s3=session.client('s3');bucket=os.environ['BACKUP_BUCKET']
    key='daily/'+now.astimezone(timezone(timedelta(hours=8))).date().isoformat()+'.zip'
    prior={}
    try:prior=read_json(s3,'assets/backup-status.json')
    except Exception as error:
        if not missing(error):raise
    try:
        try:
            saved=s3.get_object(Bucket=bucket,Key=key)['Body'].read()
            manifest=validate_archive(saved)
        except Exception as error:
            if not missing(error):raise
            current=marker(session)
            try:names=read_json(s3,'assets/backup-files.json')
            except Exception as error:
                if not missing(error):raise
                names=json.loads(open('backup-files.json',encoding='utf-8').read())
            if not isinstance(names,list) or any(not isinstance(n,str) or n.startswith('/') or '\\' in n or '..' in n.split('/') for n in names):raise ValueError('Unsafe backup file list')
            names=sorted(set(names+[current['snapshot_key']]))
            if len(names)>100:raise ValueError('Too many backup files')
            manifest=dict(created_at=now.isoformat(),dataset={k:str(current[k]) for k in ('dataset_version','snapshot_key','snapshot_sha256','row_count')},
                marker={k:TypeSerializer().serialize(v) for k,v in current.items()},files={})
            output=io.BytesIO();size=0
            with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
                for name in names:
                    obj=s3.get_object(Bucket=SITE,Key=name);content=obj['Body'].read(MAX_BYTES+1);size+=len(content)
                    if size>MAX_BYTES:raise ValueError('Backup source too large')
                    manifest['files'][name]=dict(sha256=digest(content),bytes=len(content),content_type=obj.get('ContentType','application/octet-stream'))
                    z.writestr(name,content)
                if marker(session)!=current:raise ValueError('Publication changed during backup')
                z.writestr('manifest.json',encode(manifest))
            saved=output.getvalue();validate_archive(saved)
            s3.put_object(Bucket=bucket,Key=key,Body=saved,ContentType='application/zip',ServerSideEncryption='AES256')
        readback=s3.get_object(Bucket=bucket,Key=key)['Body'].read()
        if digest(readback)!=digest(saved):raise ValueError('Stored backup differs')
        validate_archive(readback)
        report=dict(status='available',last_attempt_at=now.isoformat(),last_success_at=now.isoformat(),
            captured_at=manifest['created_at'],files=len(manifest['files']),bytes=len(saved),dataset_version=manifest['dataset']['dataset_version'],
            retention_days=30,private=True,verified=True)
        write_json(s3,'assets/backup-status.json',report)
        return dict(status='available',files=report['files'],bytes=len(saved))
    except Exception as error:
        prior.update(status='failed',last_attempt_at=now.isoformat(),error_code=type(error).__name__)
        write_json(s3,'assets/backup-status.json',prior)
        raise

def lambda_handler(event,context):
    session=boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account']!='649604032241':raise ValueError('Unexpected account')
    if event.get('kind')=='backup':return backup(session,now_utc())
    if event.get('kind')=='health':
        now=now_utc()
        if os.environ.get('DAILY_CATCHUP_ENABLED')=='true':daily_catchup(session,now)
        return health(session,now)
    raise ValueError('Unknown operation')

def daily_catchup(session,now):
    """Catch up missed morning jobs once per Taiwan calendar day while Lab runs."""
    local=now.astimezone(timezone(timedelta(hours=8)))
    if (local.hour,local.minute)<(10,30):return
    s3=session.client('s3')
    for kind,key in (('billing','assets/billing-status.json'),('backup','assets/backup-status.json')):
        try:
            info=read_json(s3,key);stamp=info.get('last_attempt_at')
            if stamp and datetime.fromisoformat(stamp).astimezone(local.tzinfo).date()>=local.date():continue
            if kind=='backup':backup(session,now)
            else:
                result=session.client('lambda',config=Config(read_timeout=75,retries={'max_attempts':0})).invoke(FunctionName='Miracle77BillingUpdate',Payload=b'{}')
                result['Payload'].read()
                if result.get('FunctionError'):raise ValueError('Billing catch-up failed')
        except Exception as error:print('Daily catch-up:',kind,type(error).__name__)
