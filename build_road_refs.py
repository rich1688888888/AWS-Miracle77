import csv,json,re,collections,hashlib,math
from pathlib import Path
def norm(s):return re.sub(r'\s','',s or '').replace('臺','台')
markers=collections.defaultdict(list)
for a in csv.reader(open('audit/thb.csv',encoding='cp950',errors='replace')):
 if len(a)<13 or not (m:=re.fullmatch(r'(\d+)K\+(\d{3})',a[10])):continue
 try:x,y=float(a[8]),float(a[9])
 except ValueError:continue
 if 119<x<123 and 21<y<26:markers[norm(a[0]),norm(a[2])].append((int(m[1])*1000+int(m[2]),norm(a[11]),y,x))
points=json.load(open('audit/current-points.json',encoding='utf8'))
rows=[];audit={}
osmfile=Path('audit/osm-crosscheck.json')
osm=json.loads(osmfile.read_text(encoding='utf8')) if osmfile.exists() else {}
for r in points:
 if r.get('coordinate_status')=='verified':continue
 loc=norm(r['location']);d=norm(r.get('district'));city=norm(r['city'])
 key=hashlib.sha256(''.join(str(r.get(k) or '') for k in ['id','city','district','location']).encode()).hexdigest()
 def add(hit):
  rows.append(dict(key=key,**hit));audit[r['id']]=[loc,hit]
 if r['id'] in osm:
  h=osm[r['id']]
  if re.search('附近|至|路段|以北|以南|海方厝|與信東|對面',loc) or '、' in loc.split('號')[0]:continue
  if max(math.hypot((a[2]-b[2])*111320,(a[3]-b[3])*103000) for a in h for b in h)<=80:
   add(dict(nodes=[dict(lat=a[2],lon=a[3],node=a[-1]) for a in h]))
  continue
 routes=re.findall(r'台\d+[甲乙丙丁戊己庚辛]?',loc)
 if len(set(routes))!=1:continue
 kms=re.findall(r'(\d+(?:\.\d+)?)(?:公里|K)(?:\+(\d{1,3}))?',loc.upper())
 if not kms:continue
 refs=[]
 for km,plus in dict.fromkeys(kms):
  value=round(float(km)*1000)+int(plus or 0)
  opts=sorted((abs(n-value),n,y,x) for n,t,y,x in markers[routes[0],city] if abs(n-value)<=50 and (not d or d==t))
  if not opts:continue
  dist,n,y,x=opts[0]
  if any(abs(yy-y)+abs(xx-x)>.001 for delta,nn,yy,xx in opts if delta==dist):continue
  refs.append(dict(lat=y,lon=x,km=n/1000,diff=dist))
 if refs:add(dict(refs=refs))
print(len(osm),len(rows),sum('refs' in r for r in rows))
Path('audit/road-review.json').write_text(json.dumps(audit,ensure_ascii=False),encoding='utf8')
if osmfile.exists():Path('assets/road-references.json').write_text(json.dumps(dict(source='THB 7040 / © OpenStreetMap contributors ODbL 2026-12-18',rows=rows),ensure_ascii=False),encoding='utf8')
