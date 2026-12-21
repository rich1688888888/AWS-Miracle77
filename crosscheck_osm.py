import osmium as o,json,re,collections,sys
from pathlib import Path
import geocode_nlsc as g
from shapely.geometry import shape,Point
from shapely.strtree import STRtree
root=Path('audit')
roads=collections.defaultdict(set); targets={};addresses={}
def norm(s):return g.normalize_match_text(s).replace('臺','台')
def variants(s):return {s,re.sub(r'\d+段','',s)}
for r in json.loads((root/'current-points.json').read_text()):
 if r.get('coordinate_status')=='verified' or r.get('geometry_type')!='Point':continue
 loc=r['location'];city=r['city'];district=r.get('district','')
 if re.search(r'公里|[0-9][kK]|區間|至|路段|多岔|匝道|燈桿',loc):continue
 ts=g.road_tokens(loc,city,district)
 if len(ts)==2:
  targets[r['id']]=(r,ts)
  for t in ts:roads[t].add(r['id'])
 elif len(ts)==1 and (m:=re.search(r'([0-9]+(?:-[0-9]+)?)號',norm(loc))):
  addresses.setdefault((ts[0],m[1]),[]).append(r)
print('queries',len(targets),len(addresses),flush=True)
data=json.load(open(root/'tw-towns.json',encoding='utf8'))['features']
tree=STRtree([shape(f['geometry']) for f in data])
def inside(r,x,y):
 for i in tree.query(Point(x,y),predicate='within'):
  t=data[i]['properties'];c=t['COUNTYNAME'];d=t['TOWNNAME']
  if c=='桃園縣':c='桃園市';d=d[:-1]+'區'
  if norm(c)==norm(r['city']) and (not r.get('district') or norm(d)==norm(r['district'])):return d
hits=collections.defaultdict(list)
class Extract(o.SimpleHandler):
 def __init__(self):
  super().__init__();self.nodes={}
 def node(self,n):
  if 'addr:housenumber' not in n.tags:return
  s=norm(n.tags.get('addr:street',''));num=norm(n.tags['addr:housenumber']).rstrip('號')
  for r in addresses.get((s,num),[]):
   x,y=n.location.lon,n.location.lat
   if inside(r,x,y):hits[r['id']].append([r['location'],s+num+'號',y,x,n.id])
 def way(self,w):
  if w.tags.get('highway') in (None,'footway','cycleway','path','steps','construction','proposed'):return
  name=w.tags.get('name:zh') or w.tags.get('name')
  if not name:return
  names=variants(norm(name))&roads.keys()
  if not names:return
  for n in w.nodes:
   if not n.location.valid():continue
   prev=self.nodes.setdefault(n.ref,set())
   for a in names:
    for b in prev-names:
     for k in roads[a]&roads[b]:
      r,ts=targets[k]
      x,y=n.location.lon,n.location.lat
      if inside(r,x,y):hits[k].append([r['location'],a+' / '+b,y,x,n.ref])
   prev.update(names)
Extract().apply_file(str(root/'tw-dec18.osm.pbf'),locations=True,idx='sparse_mem_array')
out={k:list({h[-1]:h for h in hs}.values()) for k,hs in hits.items()}
(root/'osm-crosscheck.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
print(len(out))
