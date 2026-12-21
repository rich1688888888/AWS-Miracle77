"""Validate a local snapshot; only --apply connects and writes to AWS."""
import argparse
import csv
import getpass
import hashlib
import json
import math
import os
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CURRENT_ID = '__dataset_current__'
SNAPSHOT_BUCKET = 'miracle77-web'


def publish_snapshot(s3, records, version):
    """Publish the verified API representation before advancing its marker."""
    public = [dict(r, id=r.get('logical_id', r['id'])) for r in records]
    body = json.dumps(public, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    digest = hashlib.sha256(body).hexdigest()
    key = f'data-snapshots/{version}.json'
    s3.put_object(Bucket=SNAPSHOT_BUCKET, Key=key, Body=body,
                  ContentType='application/json; charset=utf-8', CacheControl='no-cache')
    readback = s3.get_object(Bucket=SNAPSHOT_BUCKET, Key=key)['Body'].read()
    if hashlib.sha256(readback).hexdigest() != digest:
        raise RuntimeError('S3 snapshot readback differs; marker was not advanced')
    return dict(snapshot_bucket=SNAPSHOT_BUCKET, snapshot_key=key, snapshot_sha256=digest)


def prepare_records(target='all'):
    files = sorted(ROOT.glob('*_data.csv')) if target == 'all' else [ROOT / f'{target}_data.csv']
    if not files or any(not p.is_file() for p in files):
        raise ValueError(f'Dataset not found: {target}')
    records, seen = [], set()
    for path in files:
        with path.open(encoding='utf-8-sig', newline='') as source:
            for row in csv.DictReader(source):
                item = {k:v.strip() for k,v in row.items() if k and v and v.strip()}
                for field in ('id','city','location','type','rules','coordinate_status','coordinate_source','data_source'):
                    if not item.get(field):
                        raise ValueError(f'{path.name}: missing {field} for {item.get("id")}')
                if item['id'] in seen or item['id'] == CURRENT_ID:
                    raise ValueError(f'Duplicate/reserved id: {item["id"]}')
                seen.add(item['id'])
                status = item['coordinate_status']
                if status not in ('verified','review','pending'):
                    raise ValueError(f'Unknown coordinate status: {item["id"]}')
                if status == 'verified':
                    if item.get('operational_status') == 'announcement_only':
                        raise ValueError(f'Unpublishable equipment marked verified: {item["id"]}')
                    lat,lon = float(item.get('latitude','nan')),float(item.get('longitude','nan'))
                    if not (math.isfinite(lat) and math.isfinite(lon) and 21<=lat<=27 and 118<=lon<=123):
                        raise ValueError(f'Invalid verified coordinates: {item["id"]}')
                    if item.get('geometry_type') != 'Point':
                        raise ValueError(f'Non-point geometry needs explicit endpoint publication: {item["id"]}')
                else:
                    item.pop('latitude',None)
                    item.pop('longitude',None)
                records.append(item)
    records.sort(key=lambda r:r['id'])
    version = hashlib.sha256(json.dumps(records,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    for item in records:
        item['dataset_version'] = version
        item['logical_id'] = item['id']
        item['id'] = version + '#' + item['logical_id']
    # Budget for the outer Lambda response too, including conservative Unicode
    # escaping and the JSON-string quoting around body, not only the raw list.
    size = len(json.dumps(dict(statusCode=200,headers={'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store'},body=json.dumps(records,ensure_ascii=False)),ensure_ascii=True).encode())
    if size > 5_500_000:
        raise ValueError(f'API payload exceeds the response budget: {size} bytes')
    return records,version,size


def save_report(name, report):
    (ROOT/'audit').mkdir(exist_ok=True)
    (ROOT/'audit'/name).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


def scan_all(table, **kwargs):
    items=[]
    while True:
        response=table.scan(**kwargs)
        items.extend(response.get('Items',[]))
        if not response.get('LastEvaluatedKey'):
            return items
        kwargs['ExclusiveStartKey']=response['LastEvaluatedKey']


def run_upload(target_city='all', apply=False):
    records,version,size=prepare_records(target_city)
    report=dict(created_at=datetime.now().astimezone().isoformat(),target=target_city,dataset_version=version,
                rows=len(records),response_bytes=size,statuses=dict(Counter(r['coordinate_status'] for r in records)),
                cities=dict(Counter(r['city'] for r in records)),mode='apply' if apply else 'dry-run')
    save_report(f'upload_plan_{target_city}.json',report)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if not apply:
        print('本機檢查完成，尚未連線 AWS。正式上傳：python dataset_upload.py all --apply')
        return report
    if target_city!='all':
        raise ValueError('Publish the complete all snapshot to keep the generation marker consistent')
    import boto3
    credentials={}
    if not all(os.environ.get(k) for k in ('AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN')):
        print('請使用已啟動 Learner Lab 的暫時憑證；輸入不會顯示或寫入檔案。')
        credentials=dict(aws_access_key_id=getpass.getpass('AWS_ACCESS_KEY_ID: '),aws_secret_access_key=getpass.getpass('AWS_SECRET_ACCESS_KEY: '),aws_session_token=getpass.getpass('AWS_SESSION_TOKEN: '))
    table=boto3.resource('dynamodb',region_name='us-east-1',**credentials).Table('TrafficEnforcement')
    remote={r['id']:r for r in scan_all(table) if r['id']!=CURRENT_ID}
    local={r['id']:r for r in records}
    report.update(remote_rows_before=len(remote),new_rows=len(set(local)-set(remote)),
                  unchanged_rows=sum(remote.get(k)==v for k,v in local.items()),excluded_old_ids=sorted(set(remote)-set(local)))
    save_report('cloud_sync_plan.json',report)
    with table.batch_writer(overwrite_by_pkeys=['id']) as batch:
        for record in records:
            batch.put_item(Item=record)
    readback={r['id']:r for r in scan_all(table,ConsistentRead=True) if r.get('dataset_version')==version and r['id']!=CURRENT_ID}
    if readback!=local:
        raise RuntimeError('Readback differs from the snapshot; current marker was not advanced')
    snapshot = publish_snapshot(boto3.client('s3', region_name='us-east-1', **credentials), records, version)
    # Both database and serving snapshot are verified before this final switch.
    table.put_item(Item=dict(id=CURRENT_ID,dataset_version=version,row_count=len(records),published_at=datetime.now().astimezone().isoformat(),**snapshot))
    from public_snapshot import publish as publish_public
    publish_public(boto3.client('s3',region_name='us-east-1',**credentials),records,version,datetime.now().astimezone().isoformat())
    report.update(result='verified_and_published',verified_rows=len(readback))
    save_report('cloud_sync_result.json',report)
    print(f'已逐筆驗證並發布 {len(records)} 筆；舊資料未刪除，API 依版本標記排除。')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target',nargs='?',default='all')
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    run_upload(args.target,args.apply)
