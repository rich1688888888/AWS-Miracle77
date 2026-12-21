"""Recheck missing core-enforcement coordinates against all official candidates.

Retains existing source membership and the strict coordinate matching rules.
"""
import argparse
import csv
import json
import shutil
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import geocode_nlsc as geo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cities', nargs='+', default=['tainan', 'chiayi_city'])
    args = parser.parse_args()
    backup = Path('audit/coverage-20261019')
    backup.mkdir(exist_ok=True)
    for source in Path('.').glob('*_data.csv'):
        if not (backup/source.name).exists():
            shutil.copy2(source, backup/source.name)
    cache = geo.load_cache()
    targets = []
    for city in args.cities:
        with Path(f'{city}_data.csv').open(encoding='utf-8-sig', newline='') as source:
            for row in csv.DictReader(source):
                kind = row.get('type', '')
                speed = not any(t in kind for t in ('多功能', '租賃')) and any(t in kind for t in ('固定式', '測速'))
                if speed or row['coordinate_status'] == 'verified' or row.get('geometry_type') != 'Point':
                    continue
                if row.get('equipment_mode') == 'mobile' or row.get('operational_status') in ('planned', 'announcement_only'):
                    continue
                if geo.has_route_milestone(row['location']) or not (geo.is_intersection(row['location']) or geo.has_house_number(row['location'])):
                    continue
                targets.append(row)

    def refresh(row):
        fetched = {}
        outcome = 'pending'
        for query in geo.query_candidates(row):
            result = cache.get(query)
            if any(status == 'verified' for status, _, _ in geo.checked_results(row, result)):
                return row['id'], 'verified', fetched
            if not result or result.get('error') or 'alternatives' not in result:
                temporary = {}
                result = geo.nlsc_query(query, temporary)
                if result and not result.get('error'):
                    fetched[query] = result
                time.sleep(geo.REQUEST_DELAY_SECONDS)
            statuses = [status for status, _, _ in geo.checked_results(row, result)]
            if 'verified' in statuses:
                return row['id'], 'verified', fetched
            if 'review' in statuses:
                outcome = 'review'
        return row['id'], outcome, fetched

    outcomes = Counter()
    queries = 0
    print(f'Checking {len(targets)} unresolved core records; strict road/district validation unchanged.', flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(refresh, row) for row in targets]
        for index, future in enumerate(as_completed(futures), 1):
            ident, status, fetched = future.result()
            cache.update(fetched)
            queries += len(fetched)
            outcomes[status] += 1
            print(f'[{index}/{len(targets)}] {ident}: {status}; official queries refreshed: {len(fetched)}', flush=True)
            if index % 5 == 0:
                geo.save_cache(cache)
    geo.save_cache(cache)
    report = dict(cities=args.cities, records_checked=len(targets), refreshed_queries=queries, outcomes=dict(outcomes))
    (backup/'geocode_refresh.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
