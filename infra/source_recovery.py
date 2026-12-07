"""Fetch only three registered public government CSVs; retain old mirrors on errors."""
import hashlib,json,ssl,time,socket
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,urlopen
SOURCES={
 'chiayi_county_speed':'https://ws-tm.cyhg.gov.tw/001/Upload/1330/relfile/13620/248277/939333b3-dff4-4b72-b18a-d14f5983455f.csv',
 'chiayi_county_tech':'https://ws-tm.cyhg.gov.tw/001/Upload/1330/relfile/13620/256051/72fa2fcd-f665-4191-b429-7950274c54d2.csv',
 'pingtung_tech':'https://www-ws.pthg.gov.tw/Upload/2015pthg/0/relfile/0/0/6a3e921a-ff5f-4de3-90ab-1d2094ad1170.csv'}
def main():
 import base64
 original=socket.getaddrinfo
 socket.getaddrinfo=lambda host,port,family=0,type=0,proto=0,flags=0: original(host,port,socket.AF_INET,type,proto,flags)
 root=Path('source-mirrors');root.mkdir(exist_ok=True)
 report=[]
 for name,url in SOURCES.items():
  try:
   context=ssl.create_default_context()
   if name.startswith('chiayi_'):context.set_ciphers('DEFAULT:@SECLEVEL=1')
   with urlopen(Request(url,headers={'User-Agent':'Miracle77-official-source-check/1.0'}),context=context,timeout=30) as response:
    if response.url!=url:raise ValueError('Official endpoint redirected')
    body=response.read(1000001)
   if not body or len(body)>1000000 or b'<html' in body[:500].lower():raise ValueError('Invalid CSV')
   data={'source_url':url,'checked_at':datetime.now(timezone.utc).isoformat(),'sha256':hashlib.sha256(body).hexdigest(),'body':base64.b64encode(body).decode()}
   (root/(name+'.json')).write_text(json.dumps(data),encoding='utf-8')
   report.append({'key':name,'result':'downloaded','bytes':len(body),'sha256':data['sha256']})
  except Exception as error:report.append({'key':name,'result':'retained_previous','error_type':type(error).__name__,'error':str(error)[:200]})
 print(json.dumps(report))
 (root/'status.json').write_text(json.dumps({'checked_at':datetime.now(timezone.utc).isoformat(),'sources':report}),encoding='utf-8')
 if any(r['result']!='downloaded' for r in report):raise SystemExit(1)
if __name__=='__main__':main()
