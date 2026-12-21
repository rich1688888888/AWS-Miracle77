import geocode_nlsc as g,json,concurrent.futures,time,pathlib
rows=json.load(open('audit/current-points.json'))
def work(r):
 r.setdefault('district','')
 if r.get('geometry_type')!='Point' or any(k in r.get('coordinate_note','') for k in ['mileage','segment','區間']):return
 for q in g.query_candidates(r)[:2]:
  time.sleep(.35)
  res=g.nlsc_query(q,{})
  if not res or 'error' in res:continue
  hits=[x for status,n,x in g.checked_results(r,res) if status=='verified']
  if hits:return dict(id=r['id'],city=r['city'],location=r['location'],district=r['district'],query=q,match=hits[0]['CONTENT'],coords=g.valid_location(hits[0]))
with concurrent.futures.ThreadPoolExecutor(4) as pool,open('audit/live-matches.jsonl','w',encoding='utf8') as out:
 for f in concurrent.futures.as_completed([pool.submit(work,r) for r in rows if r.get('coordinate_status')!='verified']):
  if f.result():print(json.dumps(f.result(),ensure_ascii=False),file=out,flush=True)
