"""Validate county query coverage and preserve an auditable local preview."""
import csv
import json
from collections import defaultdict
from pathlib import Path
from dataset_upload import prepare_records

ROOT = Path(__file__).resolve().parent

def main():
    records, version, size = prepare_records()
    public = [dict(row, id=row['logical_id']) for row in records]
    (ROOT/'audit/local_preview_data.json').write_text(json.dumps(public, ensure_ascii=False), encoding='utf-8')
    counties = defaultdict(lambda: dict(core_records=0, core_mapped=0, speed_records=0))
    for row in public:
        if row['city'] == '國道及其他道路' or row.get('record_role') == 'group':
            continue
        kind = row['type']
        speed = not any(t in kind for t in ('多功能', '租賃')) and '測速' in kind
        stats = counties[row['city']]
        if speed:
            stats['speed_records'] += 1
        else:
            stats['core_records'] += 1
            stats['core_mapped'] += int(row['coordinate_status'] == 'verified')
    assert len(counties) == 22, counties
    assert all(c['core_records'] > 0 for c in counties.values()), counties
    old_verified = set()
    for path in (ROOT/'audit/coverage-20261019').glob('*_data.csv'):
        with path.open(encoding='utf-8-sig', newline='') as source:
            old_verified.update(r['id'] for r in csv.DictReader(source) if r['coordinate_status'] == 'verified')
    verified = {r['id'] for r in public if r['coordinate_status'] == 'verified'}
    # Stricter match rules may intentionally downgrade an inherited false
    # positive. Preserve that fact in the audit instead of forcing it back on
    # the map merely to keep the old count unchanged.
    downgraded_verified = sorted(old_verified - verified)
    report = dict(dataset_version=version, total=len(public), verified=len(verified),
                  newly_verified=len(verified-old_verified), downgraded_verified=downgraded_verified, payload_bytes=size,
                  counties=dict(counties), deployment='not_yet_published',
                  limitation='收錄來源不等於全台設備完整普查；未取得精確座標的公告僅供清單查詢。')
    (ROOT/'audit/coverage-20261019/coverage.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
