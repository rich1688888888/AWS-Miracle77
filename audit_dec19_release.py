from pathlib import Path
import requests,json,runpy,collections
from migrate_supabase import connect
from psycopg.types.json import Jsonb
b='https://miracle77-web.s3.us-east-1.amazonaws.com/'
r=json.load(open('audit/final-dec19.json'))
q=json.load(open('audit/dataset-quality-audit.json'))
assert r['result']=='published' and r['source_errors']==0 and q['dataset_version']==r['dataset_version'] and q['records']==3523
rows=requests.get(b+'data-snapshots/'+r['dataset_version']+'.json',timeout=25).json()
assert len(rows)==3523 and sum(x.get('coordinate_status')!='verified' for x in rows)==534
county=[x for x in rows if x.get('data_source','').endswith(('178140','178143'))]
assert len(county)==len(set((x['data_source'],x['source_record_id']) for x in county))==29
with connect() as c:
 v=c.execute("select version from m77_dataset where id='current'").fetchone()[0]
 if v!=r['dataset_version']:
  assert v==r['previous_version']
  assert c.execute('select public.m77_publish_dataset(%s,%s,%s,%s)',(v,r['dataset_version'],Jsonb(rows),q['published_at'])).fetchone()[0]
u='https://ynfeiguazlvgrqxqvhzz.supabase.co/functions/v1/miracle77/'
assert requests.get(u+'dataset-status',timeout=20).json()['dataset_version']==r['dataset_version']
print(q['records'],q['mapped'],q['core_rows'])
Path('audit/current-points.json').write_text(json.dumps(rows))
Path('assets/data-quality.json').write_text(json.dumps(q,ensure_ascii=False,indent=2))
p=Path('assets/site-info.json');d=json.loads(p.read_text());d['updated_at']='2026-12-19'
d['limitations'][-2]=d['limitations'][-2].split('；嘉義縣')[0]+'。嘉義縣兩份 CSV 與屏東 CSV 本次使用已核對的官方備援檔，期限 72 小時。雲端直連仍可能逾時，失敗時保留舊資料。'
d['limitations'][-1]='全站 3,523 筆，2,989 筆具可定位座標，534 筆尚待核對。路口和門牌定位不代表設備實測位置或車道。'
for x in d['verification']:
 if x[0]=='資料發布與點位顯示':x[1]='2026/12/19 已比對 S3 與 Supabase 版本，檢查唯一編號、座標範圍與免費資料一致性。'
 if x[0]=='每月來源與 PDF':x[1]='2026/12/19 九份 CSV 均取得資料，其中三份使用近期核對的官方備援檔。四份 PDF 與已核對版本相同。'
d['work_log_updates'].append(dict(date='2026-12-19',title='點位問答與官方資料更新',items=[['地圖問答','可輸入縣市、行政區或道路及取締類型，依登入權限查詢，列出前八筆並可定位。點位查詢由瀏覽器比對，操作說明由 NVIDIA 回答。'],['來源修復','嘉義縣改用 ECDHE 取得 16 筆測速和 13 筆科技執法。AWS 透過核對的備援檔匯入嘉義與屏東，九份 CSV 零錯誤。依官方來源、設備編號及位置合併 26 筆新舊方向重複紀錄。'],['座標核對','重新查核 546 筆待定位資料，依國土測繪中心門牌及路口補入 12 筆，剩餘 534 筆包含區間、里程與有歧義的地點，仍保留清單。']]))
p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
for f in ['sync_site_info.py','verify_site_info.py']:runpy.run_path(f,run_name='__main__')
