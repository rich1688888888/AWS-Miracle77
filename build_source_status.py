"""Publish counts of reviewed records, never a claim of nationwide completeness."""
import collections
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import rebuild_datasets as rebuild
import dataset_upload


def summarize(records):
    counties = collections.defaultdict(lambda:dict(core=0,core_mapped=0,speed=0,unresolved=0))
    for r in records:
        if r['city']=='國道及其他道路' or r.get('record_role')=='group':continue
        counts=counties[r['city']]
        speed='測速' in r['type'] and not any(t in r['type'] for t in ('多功能','租賃'))
        counts['speed' if speed else 'core']+=1
        counts['core_mapped']+=int(not speed and r['coordinate_status']=='verified' and
                                   r.get('geometry_type','Point')=='Point' and r.get('operational_status')!='announcement_only')
        counts['unresolved']+=int(r['coordinate_status']!='verified')
    return [dict(city=city,**counts) for city,counts in sorted(counties.items())]


def main():
    records, version, _ = dataset_upload.prepare_records()
    counties=summarize(records)
    checks=[]
    for key in ('chiayi_county_speed','chiayi_county_tech','pingtung_tech'):
        current=Path('audit/current-sources')/(key+'.csv')
        if rebuild.load_csv(current)!=rebuild.load_csv(rebuild.REFRESH/current.name):
            raise ValueError('Local source changed; import review required: '+key)
        checks.append(dict(key=key,sha256=hashlib.sha256(current.read_bytes()).hexdigest(),normalized_records_unchanged=True))
    report=dict(checked_at=datetime.now(timezone.utc).isoformat(),dataset_version=version,
                local_source_checked_at=datetime.now(timezone.utc).date().isoformat(),local_source_checks=checks,
                counties=counties)
    Path('assets/coverage-status.json').write_text(json.dumps(report,ensure_ascii=False),encoding='utf-8')
    print('Coverage report:',len(counties),'counties; three official sources downloaded and normalized records unchanged.')

if __name__=='__main__':main()
