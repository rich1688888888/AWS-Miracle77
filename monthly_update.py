"""Monthly retrieval and publication of registered official coordinate CSVs."""
import csv
import base64
import hashlib
import json
import tempfile
import time
import ssl
import socket
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

import boto3
import dataset_upload as upload
import rebuild_datasets as rebuild

BUCKET = 'miracle77-web'
TABLE = 'TrafficEnforcement'
REGISTRY = Path(__file__).with_name('monthly_sources.json')
_getaddrinfo = socket.getaddrinfo


def ipv4_lookup(host, port, family=0, type=0, proto=0, flags=0):
    return _getaddrinfo(host, port, socket.AF_INET, type, proto, flags)


class CsvLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get('href', '')
        if tag == 'a' and '.csv' in href.lower():
            self.links.append(href)


def download(url):
    host = urlparse(url).hostname or ''
    if not (url.startswith('https://') and (host.endswith('.gov.tw') or host == 'data.taipei')):
        raise ValueError('Source must be an HTTPS government endpoint')
    request = Request(url, headers={'User-Agent': 'Miracle77-monthly-update/1.0'})
    tls = ssl.create_default_context()
    # Retain hostname/certificate verification while updating the packaged CA roots.
    ca_bundle = Path(__file__).with_name('certifi-ca.pem')
    if ca_bundle.is_file():
        tls.load_verify_locations(cafile=str(ca_bundle))
    if host == 'ws-tm.cyhg.gov.tw':
        tls.set_ciphers('ECDHE+AESGCM:ECDHE+CHACHA20')
    try:
        with urlopen(request, timeout=8 if host == "ws-tm.cyhg.gov.tw" else 30, context=tls) as response:
            final_host = urlparse(response.url).hostname or ''
            if not (final_host.endswith('.gov.tw') or final_host == 'data.taipei'):
                raise ValueError('Source redirected outside government domain')
            body = response.read(10_000_001)
    except OSError:
        from official_source_fetch import SOURCES
        name=next((key for key,value in SOURCES.items() if value==url),None)
        if name is None:raise
        relay='https://ynfeiguazlvgrqxqvhzz.supabase.co/functions/v1/miracle77/official-sources/'+name
        with urlopen(Request(relay,headers={'User-Agent':'Miracle77-monthly-update/1.0'}),timeout=20,context=tls) as response:
            raw=response.read(1_500_001)
        if len(raw)>1500000:raise ValueError('Official relay response too large')
        result=json.loads(raw)
        checked=datetime.fromisoformat(result['checked_at'].replace('Z','+00:00'))
        age=(datetime.now(timezone.utc)-checked).total_seconds()
        if result.get('source_url')!=url or not 0<=age<=72*3600:raise ValueError('Official relay identity or age mismatch')
        body=base64.b64decode(result['body'],validate=True)
        if not body or len(body)>1000000 or hashlib.sha256(body).hexdigest()!=result['sha256']:
            raise ValueError('Official relay checksum mismatch')
    if len(body) > 10_000_000:
        raise ValueError('Unexpectedly large source')
    return body


def collect_sources(directory, s3=None):
    registry = json.loads(REGISTRY.read_text(encoding='utf-8'))
    collected, reports = [], []
    for source in registry:
        source = dict(source)
        source['baseline_sha256'] = source['sha256']
        try:
            # A bounded host recheck bridges government endpoints that block AWS IPs.
            # Expired mirrors are ignored; normal official downloads remain the fallback.
            verified=None
            if s3 is not None:
                try:
                    mirror=json.loads(s3.get_object(Bucket=BUCKET,Key='update-status/source-mirrors/'+source['key']+'.json')['Body'].read())
                    stamp=datetime.fromisoformat(mirror['checked_at'])
                    age=(datetime.now(timezone.utc)-stamp).total_seconds()
                    host=urlparse(mirror['url']).hostname or ''
                    if 0<=age<=72*3600 and mirror.get('normalized_records_unchanged') is True and host.endswith('.gov.tw') and mirror['url'].startswith('https://'):
                        body=s3.get_object(Bucket=BUCKET,Key='update-status/source-mirrors/'+source['key']+'.csv')['Body'].read(10_000_001)
                        if len(body)<=10_000_000 and hashlib.sha256(body).hexdigest()==mirror['sha256']:verified=mirror
                except Exception:pass
            if verified:
                target=directory/(source['key']+'.csv');target.write_bytes(body)
                raw_rows=rebuild.load_csv(target)
                if not raw_rows or not set(source['fields']).issubset(raw_rows[0]) or len(raw_rows)<source['baseline_rows']*.8:raise ValueError('Verified mirror schema or count changed')
                source.update(download_url=verified['url'],sha256=verified['sha256']);collected.append(source)
                reports.append(dict(key=source['key'],rows=len(raw_rows),sha256=source['sha256'],download_url=verified['url'],retrieval_mode='verified_host_recheck',verified_at=verified['checked_at'],mirror_max_age_hours=72))
                continue
            # Follow the dataset page so a newly issued attachment URL is found.
            parser = CsvLinks()
            page_warning = None
            try:
                parser.feed(download(source['page_url']).decode('utf-8', errors='replace'))
            except Exception as error:
                page_warning = 'Metadata page unavailable; validated registered endpoint used: '+str(error)
            links = list(dict.fromkeys(urljoin(source['page_url'], x) for x in parser.links))
            if len(links) > 1:
                raise ValueError('Multiple CSV attachments require source review')
            url = links[0] if links else source['download_url']
            receipt = None
            try:
                body = download(url)
            except (OSError, TimeoutError):
                bundle=Path(__file__).with_name('reviewed_sources.json')
                receipt=json.loads(bundle.read_text()).get(url) if bundle.exists() else None
                if receipt and 0 <= (datetime.now(timezone.utc)-datetime.fromisoformat(receipt['checked_at'])).total_seconds() <= 72*3600:
                    body=base64.b64decode(receipt['body'],validate=True)
                    if hashlib.sha256(body).hexdigest()!=receipt['sha256']:raise ValueError('Receipt checksum mismatch')
                else:
                    receipt=None
                    time.sleep(1)
                    body = download(url)
            if b'<html' in body[:500].lower():
                raise ValueError('CSV endpoint returned HTML')
            target = directory / (source['key'] + '.csv')
            target.write_bytes(body)
            raw_rows = rebuild.load_csv(target)
            if not raw_rows or not set(source['fields']).issubset(raw_rows[0]):
                raise ValueError('CSV schema changed')
            if len(raw_rows) < source['baseline_rows'] * 0.8:
                raise ValueError('Source lost over 20% of rows; review required')
            source.update(download_url=url, sha256=hashlib.sha256(body).hexdigest())
            collected.append(source)
            reports.append(dict(key=source['key'], rows=len(raw_rows), sha256=source['sha256'],
                                download_url=url, metadata_warning=page_warning, **({'retrieval_mode':'reviewed_copy','verified_at':receipt['checked_at']} if receipt else {})))
        except Exception as error:
            reports.append(dict(key=source['key'], error=str(error), page_url=source['page_url'],
                                result='retained_previous'))
    (directory / 'manifest.json').write_text(json.dumps(collected), encoding='utf-8')
    return collected, reports


def reconcile_county(rows, incoming):
    # Direction changes do not create another physical device.
    def identity(r):
        return tuple(r.get(k) for k in ('data_source','source_record_id','city','district','location','latitude','longitude'))
    approved={identity(r):r for r in incoming if r.get('source_record_id')}
    if len(approved)!=len(incoming):raise ValueError('Ambiguous official device IDs')
    keep={}
    result=[]
    for row in rows:
        key=identity(row)
        if key not in approved or row.get('equipment_mode')=='mobile' or row.get('operational_status') in ('planned','announcement_only'):
            result.append(row)
            continue
        fresh=approved[key]
        if key in keep:
            if row.get('additional_sources') and not keep[key].get('additional_sources'):
                keep[key]['additional_sources']=row['additional_sources']
            continue
        saved=dict(row)
        saved.update({k:v for k,v in fresh.items() if k not in ('id','logical_id','additional_sources') and v})
        keep[key]=saved
        result.append(saved)
    return result


def prepare_snapshot(rows, directory):
    clean = [{key: str(value) for key, value in row.items()
              if key not in ('dataset_version', 'logical_id') and value is not None} for row in rows]
    with (directory / 'all_data.csv').open('w', encoding='utf-8', newline='') as target:
        fields = sorted({key for row in clean for key in row})
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        writer.writerows(clean)
    previous = upload.ROOT
    try:
        upload.ROOT = directory
        return upload.prepare_records()
    finally:
        upload.ROOT = previous


def publish(records, version, expected_version, table, s3):
    with table.batch_writer(overwrite_by_pkeys=['id']) as batch:
        for row in records:
            batch.put_item(Item=row)
    # Read only this version, rather than scanning every retained generation.
    client = boto3.resource('dynamodb', region_name='us-east-1')
    actual = {}
    for start in range(0, len(records), 100):
        request = {TABLE: {'Keys': [{'id': r['id']} for r in records[start:start + 100]], 'ConsistentRead': True}}
        while request:
            response = client.batch_get_item(RequestItems=request)
            actual.update({r['id']: r for r in response.get('Responses', {}).get(TABLE, [])})
            request = response.get('UnprocessedKeys', {})
            if request:
                time.sleep(0.5)
    if actual != {r['id']: r for r in records}:
        raise RuntimeError('Database readback mismatch; old publication retained')
    snapshot = upload.publish_snapshot(s3, records, version)
    table.put_item(Item=dict(id=upload.CURRENT_ID, dataset_version=version,
                            row_count=len(records), published_at=datetime.now(timezone.utc).isoformat(), **snapshot),
                   ConditionExpression='dataset_version = :old',
                   ExpressionAttributeValues={':old': expected_version})


def lambda_handler(event, context):
    # This Lambda has outbound IPv4; some source hosts also advertise IPv6.
    socket.getaddrinfo = ipv4_lookup
    s3 = boto3.client('s3', region_name='us-east-1')
    if event.get('city_stats_only'):
        from ticket_stats import publish_cities
        return publish_cities(s3)
    if event.get('pdf_check_only'):
        from pdf_source_monitor import check
        result = dict(checked_at=datetime.now(timezone.utc).isoformat(), pdf_sources=check(s3))
        s3.put_object(Bucket=BUCKET,Key='update-status/pdf-latest.json',
                      Body=json.dumps(result,ensure_ascii=False).encode(),ContentType='application/json',CacheControl='no-cache')
        return result
    table = boto3.resource('dynamodb', region_name='us-east-1').Table(TABLE)
    marker = table.get_item(Key={'id': upload.CURRENT_ID}, ConsistentRead=True)['Item']
    body = s3.get_object(Bucket=BUCKET, Key=marker['snapshot_key'])['Body'].read()
    if hashlib.sha256(body).hexdigest() != marker['snapshot_sha256']:
        raise ValueError('Published snapshot checksum mismatch')
    rows = json.loads(body)
    try:
        accepted_hashes = json.loads(s3.get_object(Bucket=BUCKET, Key='update-status/accepted-sources.json')['Body'].read())
    except s3.exceptions.NoSuchKey:
        accepted_hashes = {}
    for row in rows:
        for field in rebuild.FIELDS:
            row.setdefault(field, '')
    report = dict(checked_at=datetime.now(timezone.utc).isoformat(), previous_version=marker['dataset_version'])
    if not event.get('dry_run', False):
        try:
            from ticket_stats import publish_cities
            report['city_statistics'] = publish_cities(s3)
        except Exception as error:
            report['city_statistics'] = dict(result='retained_previous', error=type(error).__name__)
        try:
            from ticket_stats import refresh
            statistics = refresh(s3)
            report['ticket_statistics'] = dict(result='updated', rows=len(statistics['rows']))
        except Exception as error:
            # Preserve the last successful statistics instead of replacing them with zero.
            report['ticket_statistics'] = dict(result='retained_previous', error=str(error))
        try:
            from pdf_source_monitor import check
            report['pdf_sources'] = check(s3)
            s3.put_object(Bucket=BUCKET,Key='update-status/pdf-latest.json',
                          Body=json.dumps(dict(checked_at=report['checked_at'],pdf_sources=report['pdf_sources']),ensure_ascii=False).encode(),ContentType='application/json',CacheControl='no-cache')
        except Exception as error:
            report['pdf_monitor_error'] = str(error)
    with tempfile.TemporaryDirectory() as folder:
        directory = Path(folder)
        sources, report['sources'] = collect_sources(directory,s3)
        merges, rejected = [], []
        for source in sources:
            if source['sha256'] == accepted_hashes.get(source['key'], source['baseline_sha256']):
                continue
            # The host recheck compared parsed rows to the approved baseline;
            # transport-only byte changes must not reapply older source text.
            checked = next((r for r in report['sources'] if r['key']==source['key']),{})
            if checked.get('retrieval_mode')=='verified_host_recheck' and accepted_hashes.get(source['key'],source['baseline_sha256'])==source['baseline_sha256']:
                continue
            incoming, skipped = rebuild.official_rows(source['key'],directory)
            if skipped and source['key'] != 'npa_speed':
                raise ValueError('Invalid coordinates in municipal source; review required')
            rejected.extend(skipped)
            # Planned/mobile/segment records retain their lifecycle and geometry.
            protected = [r for r in rows if r.get('operational_status') in ('planned', 'announcement_only')
                         or r.get('equipment_mode') == 'mobile' or r.get('geometry_type') != 'Point']
            eligible = [r for r in rows if r not in protected]
            incoming = [r for r in incoming if not any(r['city'] == p['city'] and rebuild.place_key(r) == rebuild.place_key(p) for p in protected)]
            compare_fields = [k for k in rebuild.FIELDS if k not in ('id', 'additional_sources')]
            incoming = [r for r in incoming if not any(
                all(str(old.get(k, '')) == str(r.get(k, '')) for k in compare_fields)
                for old in eligible)]
            if source['key'] == 'npa_speed':
                rebuild.merge(eligible, [r for r in incoming if r['city'] == '新北市'], merges,
                              append_unmatched=False, coordinate_only=True)
                incoming = [r for r in incoming if r['city'] != '新北市']
            rebuild.merge(eligible, incoming, merges)
            rows = eligible + protected
        before=len(rows)
        for source in sources:
            if source['key'] in ('chiayi_county_tech','chiayi_county_speed'):
                incoming, rejected_county=rebuild.official_rows(source['key'],directory)
                if rejected_county:raise ValueError('Invalid county records')
                rows=reconcile_county(rows,incoming)
        report['county_duplicates_removed']=before-len(rows)
        fixes=Path(__file__).with_name('reviewed_points.json')
        corrections=json.loads(fixes.read_text()) if fixes.exists() else {}
        report['coordinate_updates']=0
        for row in rows:
            fix=corrections.get(row['id'])
            if not fix or row.get('coordinate_status')=='verified' or row.get('geometry_type')!='Point':continue
            if any(row.get(k,'')!=fix[k] for k in ('city','district','location')):continue
            lat,lon=fix['coords']
            if not (21<=lat<=27 and 118<=lon<=123):raise ValueError('Invalid reviewed coordinate')
            row.update(latitude=str(lat),longitude=str(lon),coordinate_status='verified',coordinate_source='NLSC MapSearch/QuerySearch',coordinate_match=fix['match'],coordinate_query=fix['query'],coordinate_note='Reviewed address or junction, not surveyed equipment position')
            report['coordinate_updates']+=1
        records, version, _ = prepare_snapshot(rows, directory)
        report.update(dataset_version=version, rows=len(records), merges=len(merges),
                      source_errors=sum('error' in r for r in report['sources']),
                      dry_run=event.get('dry_run', False))
        if not any(source['key'] == 'npa_speed' for source in sources):
            report['result'] = 'source_review_required'
        elif report['dry_run']:
            report['result'] = 'validated_dry_run'
        elif version == marker['dataset_version']:
            report['result'] = 'unchanged'
        else:
            publish(records, version, marker['dataset_version'], table, s3)
            report['result'] = 'published'
        if not report['dry_run'] and report['result'] in ('unchanged', 'published'):
            accepted_hashes.update({r['key']: r['sha256'] for r in sources})
            s3.put_object(Bucket=BUCKET, Key='update-status/accepted-sources.json',
                          Body=json.dumps(accepted_hashes).encode(), ContentType='application/json')
    if not report['dry_run'] and report['result'] in ('unchanged','published'):
        from build_source_status import summarize
        try:
            coverage = json.loads(s3.get_object(Bucket=BUCKET,Key='assets/coverage-status.json')['Body'].read())
        except s3.exceptions.NoSuchKey:
            coverage = {}
        if not isinstance(coverage,dict):coverage={}
        coverage.update(checked_at=report['checked_at'],dataset_version=version,counties=summarize(rows))
        s3.put_object(Bucket=BUCKET,Key='assets/coverage-status.json',
                      Body=json.dumps(coverage,ensure_ascii=False).encode(),ContentType='application/json',CacheControl='no-cache')
        from history_store import archive_snapshot
        captured_at = marker.get('published_at') if report['result']=='unchanged' else datetime.now(timezone.utc).isoformat()
        from public_snapshot import publish as publish_public
        report['public_core_rows'] = publish_public(s3, records, version, captured_at)['row_count']
        archive_snapshot(s3, rows, version, captured_at or datetime.now(timezone.utc).isoformat())
    s3.put_object(Bucket=BUCKET, Key='update-status/latest.json',
                  Body=json.dumps(report, ensure_ascii=False).encode(), ContentType='application/json', CacheControl='no-cache')
    print(json.dumps(report, ensure_ascii=False))
    return report
