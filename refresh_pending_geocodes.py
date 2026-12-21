"""Fetch only new exact-address/road-junction queries, with a resumable cache."""
import csv
import json
import time
import re
from pathlib import Path

import geocode_nlsc as geo


def main():
    cache=geo.load_cache()
    targets=[]
    for path in sorted(Path('.').glob('*_data.csv')):
        with path.open(encoding='utf-8-sig',newline='') as source:
            for row in csv.DictReader(source):
                if row['coordinate_status']=='verified' or row.get('operational_status')=='announcement_only':
                    continue
                if row.get('geometry_type')!='Point' or geo.has_route_milestone(row['location']) or re.search('至|路段|區間',row['location']):
                    continue
                if not (geo.has_house_number(row['location']) or geo.is_intersection(row['location'])):
                    continue
                targets.append(row)
    fetched=0
    print(f'Exact-location records to review: {len(targets)}',flush=True)
    try:
        for i,row in enumerate(targets,1):
            candidates=list(dict.fromkeys([row.get('coordinate_query',''),*geo.query_candidates(row)]))
            if any(status=='verified' for q in candidates for status,_,_ in geo.checked_results(row,cache.get(q))):
                continue
            for query in candidates:
                if not query:continue
                if query in cache:continue
                result=geo.nlsc_query(query,cache)
                fetched+=1
                statuses=[status for status,_,_ in geo.checked_results(row,result)]
                status=max(statuses,key=lambda s:{'pending':0,'review':1,'verified':2}[s]) if statuses else 'pending'
                print(f'[{i}/{len(targets)}] {row["id"]} {status}: {query}',flush=True)
                if fetched%5==0:geo.save_cache(cache)
                time.sleep(geo.REQUEST_DELAY_SECONDS)
                if status=='verified':break
    finally:
        geo.save_cache(cache)
        Path('audit/geocode_refresh.json').write_text(json.dumps(dict(queries=fetched,cache_entries=len(cache)),indent=2),encoding='utf-8')


if __name__=='__main__':
    main()
