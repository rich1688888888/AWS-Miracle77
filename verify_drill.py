import boto3,time,json,io,zipfile,tempfile,requests,os
from pathlib import Path
from operations import validate_archive,digest
s=boto3.Session(region_name='us-east-1')
assert s.client('sts').get_caller_identity()['Account']=='649604032241'
b=s.client('s3')
bucket='miracle77-backups-649604032241'
logs=s.client('logs')
start=int(time.time()-90)*1000
rows={}
for name in ['status','sources']:
 t=time.perf_counter()
 r=requests.get('https://p8y3im70wd.execute-api.us-east-1.amazonaws.com/v1/'+name,timeout=25)
 r.raise_for_status()
 rows[name]=dict(trace=r.headers['X-Miracle-Trace'],ms=round((time.perf_counter()-t)*1000),code=r.status_code)
print(rows)
key=max(x['Key'] for x in b.list_objects_v2(Bucket=bucket,Prefix='daily/')['Contents'] if x['Key'].endswith('.zip'))
t=time.perf_counter()
body=b.get_object(Bucket=bucket,Key=key)['Body'].read()
m=validate_archive(body)
with tempfile.TemporaryDirectory() as root,zipfile.ZipFile(io.BytesIO(body)) as z:
 for name,meta in m['files'].items():
  p=Path(root,name).resolve()
  assert p.is_relative_to(Path(root).resolve())
  p.parent.mkdir(parents=True,exist_ok=True)
  p.write_bytes(z.read(name))
  assert digest(p.read_bytes())==meta['sha256']
  if name.endswith('.json'):json.loads(p.read_bytes())
 sec=round(time.perf_counter()-t,2)
 print(key,len(m['files']),sec)
for _ in range(10):
 for e in logs.filter_log_events(logGroupName='/aws/lambda/Miracle77FinalApi',startTime=start,filterPattern='{ $.event = "api_request" }')['events']:
  x=json.loads(e['message'])
  a=rows.get(x['route'])
  if a and a['trace']==x['trace'] and a['code']==x['code']:a['lambda_ms']=x['elapsed_ms']
 if all('lambda_ms' in a for a in rows.values()):break
 time.sleep(4)
else:raise RuntimeError('CloudWatch match missing')
result=dict(at=time.strftime('%Y-%m-%d %H:%M'),rows=rows,key=key,count=len(m['files']),seconds=sec,version=m['dataset']['dataset_version'])
print(result)
Path('tmp/drill.json').write_text(json.dumps(result))
