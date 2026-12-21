"""Rebuild reviewed local datasets from the immutable baseline and official sources.

No AWS writes and no guessed coordinates. Unresolved locations stay off the map.
"""
from __future__ import annotations

import collections
import csv
import hashlib
import io
import json
import math
import re
from decimal import Decimal
from pathlib import Path

import geocode_nlsc as geo

ROOT = Path(__file__).resolve().parent
BASE = ROOT / 'audit/baseline-20261016'
REFRESH = ROOT / 'probe_downloads/refresh_20261016'
FIELDS = ('id city district location type rules latitude longitude coordinate_status coordinate_source '
          'coordinate_query coordinate_match coordinate_note data_source source_url source_record_id '
          'source_date direction speed_limit equipment_mode operational_status geometry_type geometry '
          'additional_sources record_role parent_id activation_date').split()
CITY_FILES = dict(zip('台北市 新北市 桃園市 台中市 台南市 高雄市 基隆市 新竹市 嘉義市 新竹縣 苗栗縣 彰化縣 南投縣 雲林縣 嘉義縣 屏東縣 宜蘭縣 花蓮縣 台東縣 澎湖縣 金門縣 連江縣'.split(),
                     'taipei new_taipei taoyuan taichung tainan kaohsiung keelung hsinchu_city chiayi_city hsinchu_county miaoli changhua nantou yunlin chiayi_county pingtung yilan hualien taitung penghu kinmen lienchiang'.split()))
CITY_FILES['國道及其他道路']='national_road'
LEGACY_SOURCES = {
    'taipei': '官方 PDF：臺北市科技執法設置地點一覽表(以行政區分).pdf',
    'new_taipei': '官方網頁：new_taipei_raw.html',
    'taoyuan': '官方 PDF：115年桃園市政府警察局交通警察大隊科技執法等設備設置地點.pdf',
    'tainan': '官方 CSV：tainan_raw.csv',
    'nantou': '南投縣政府警察局固定式科學儀器執法設備網站',
    'pingtung': '屏東縣政府警察局科技執法設備公告',
}


def load_csv(path):
    raw = Path(path).read_bytes()
    for encoding in ('utf-8-sig', 'cp950'):
        try:
            def field_name(key):
                return re.sub(r'^([A-Za-z_]+)\(.*\)$', r'\1', str(key).strip())
            return [{field_name(k): (v or '').strip() for k, v in r.items() if k is not None} for r in csv.DictReader(io.StringIO(raw.decode(encoding)))]
        except UnicodeDecodeError:
            pass
    raise ValueError(f'Unknown CSV encoding: {path}')


def clean(value):
    return re.sub(r'\s+', '', str(value or ''))


def norm(value):
    return geo.normalize_match_text(clean(value))


def coordinate(lat, lon):
    try:
        a, b = float(lat), float(lon)
        if math.isfinite(a) and math.isfinite(b) and 21 <= a <= 27 and 118 <= b <= 123:
            return str(a), str(b)
    except (TypeError, ValueError):
        pass
    return None


def make_record(**kwargs):
    record = dict.fromkeys(FIELDS, '')
    record.update(equipment_mode='fixed', operational_status='source_listed', geometry_type='Point', record_role='point')
    record.update(kwargs)
    return record


def stable_id(prefix, *parts):
    return prefix + '_' + hashlib.sha256('|'.join(parts).encode()).hexdigest()[:16]


def classify(rules, context=''):
    if '區間' in context:
        return '區間平均速率執法'
    if '移動' in context:
        return '移動式測速執法公告路段'
    if '多功能' in context or '租賃' in context:
        return context
    if '停車' in rules and '測速' not in rules and '超速' not in rules:
        return '違規停車科技執法'
    if '超速' in rules or '測速' in rules:
        return '固定式測速照相'
    return '科技執法'


def reset_geocode(row, cache):
    """Only replay existing responses; never invent a missing service result."""
    results = []
    queries = list(dict.fromkeys([row.get('coordinate_query', ''), *geo.query_candidates(row)]))
    for query in queries:
        for status, note, result in geo.checked_results(row, cache.get(query)):
            results.append(({'verified': 2, 'review': 1, 'pending': 0}[status], status, note, query, result))
    verified_locations = {geo.valid_location(result) for _, status, _, _, result in results if status == 'verified'}
    if geo.locations_conflict(verified_locations):
        results = [(1, 'review', 'Road name omits a section and matches multiple intersections; manual verification required', query, result)
                   if status == 'verified' else (rank, status, note, query, result)
                   for rank, status, note, query, result in results]
    if results:
        _, status, note, query, result = max(results, key=lambda x: x[0])
        row.update(coordinate_status=status, coordinate_note=note, coordinate_query=query, coordinate_match=result['CONTENT'])
        coord = geo.valid_location(result)
        if status == 'verified' and coord:
            row.update(latitude=f'{coord[0]:.6f}', longitude=f'{coord[1]:.6f}')
        else:
            row.update(latitude='', longitude='')
    else:
        row.update(coordinate_status='pending', latitude='', longitude='', coordinate_note='No cached exact official match; further source verification required', coordinate_query='', coordinate_match='')


def legacy_rows():
    import pymupdf
    cache = json.loads((ROOT / 'nlsc_geocode_cache.json').read_text(encoding='utf-8'))
    result = []
    for path in sorted(BASE.glob('*_data.csv')):
        if path.name in ('taoyuan_data.csv','new_taipei_data.csv'):
            continue  # Rebuild from explicit PDF columns, not the inherited guessed districts.
        stem = path.stem.removesuffix('_data')
        for item in load_csv(path):
            row = make_record(**item)
            row['city'] = norm(row['city'])
            row['data_source'] = item.get('data_source') or (LEGACY_SOURCES.get(stem, f'官方 PDF：{row["city"]}.pdf') if item['coordinate_source'] == 'NLSC MapSearch/QuerySearch' else item['coordinate_source'])
            if row['coordinate_source'] == 'NLSC MapSearch/QuerySearch':
                reset_geocode(row, cache)
            if row['coordinate_status'] != 'verified':
                row.update(latitude='', longitude='')
            if '區間' in row['type']:
                row['geometry_type'] = 'LineString'
            result.append(row)
    # Restore the exact original Taipei location wording; don't geocode rewritten bus stops.
    original = json.loads((ROOT / 'pdf_parsed_records.json').read_text(encoding='utf-8'))
    taipei = [r for r in result if r['city'] == '台北市']
    if len(taipei) == len(original):
        for row, source in zip(taipei, original):
            if norm(row['location']) != norm(source['cells'][1]):
                row['location'] = clean(source['cells'][1])
                reset_geocode(row, cache)
    # Fix Chiayi County rules by the actual PDF column layout.
    by_location = {}
    for page in pymupdf.open(ROOT / 'probe_downloads/嘉義縣.pdf'):
        for table in page.find_tables().tables:
            for cells in table.extract():
                if len(cells) >= 7 and str(cells[0] or '').strip().isdigit():
                    by_location[norm(cells[1])] = clean(cells[6])
    for row in result:
        if row['city'] == '嘉義縣' and norm(row['location']) in by_location:
            row['rules'] = by_location[norm(row['location'])]
            row['type'] = classify(row['rules'])
        # Malformed Pingtung paragraph must not be shown as a verified exact point.
        if row['id'] == 'PTG_031':
            row.update(coordinate_status='review', latitude='', longitude='', coordinate_note='Original webpage joins location and rule fragments; official source recheck required')
    return result


def taoyuan_pdf_rows():
    tables = json.loads((ROOT / 'taoyuan_tables.json').read_text(encoding='utf-8'))
    mode, context = '', ''
    result = []
    cache = geo.load_cache()
    for table in tables:
        page = table['page']
        for index, cells in enumerate(table['rows']):
            values = [clean(c) for c in cells]
            if not values:
                continue
            first = values[0]
            if not first.isdigit():
                if '租賃式' in first:
                    mode, context = 'rental', first
                elif '路口多功能' in first:
                    mode, context = 'intersection', first
                elif '測速暨' in first:
                    mode, context = 'fixed', first
                elif '區間平均' in first:
                    mode, context = 'range', first
                elif '移動式' in first:
                    mode, context = 'mobile', first
                continue
            if len(values) < 3 or not values[1]:
                continue
            location = values[1]
            district_match = re.match(r'(桃園區|中壢區|八德區|平鎮區|楊梅區|大溪區|蘆竹區|龜山區|龍潭區|大園區|觀音區|新屋區|復興區)', location)
            district = district_match.group(1) if district_match else ''
            if mode == 'mobile' and len(values) >= 6:
                district = values[4]  # The district is explicitly supplied in this column.
            rules = values[2] if len(values) == 3 else values[4] if mode == 'range' else values[-1]
            record = make_record(id=f'TY_P{page:02d}T{table["table"]}R{index:03d}', city='桃園市', district=district,
                                 location=location, rules=rules, type=classify(rules, context),
                                 direction=values[2] if len(values) >= 6 else '', speed_limit=values[3] if len(values) >= 6 else '',
                                 coordinate_status='pending', coordinate_source='官方原表未提供座標',
                                 data_source=LEGACY_SOURCES['taoyuan'], source_record_id=first,
                                 coordinate_note='Requires exact official coordinate or source verification')
            if mode == 'mobile':
                record.update(equipment_mode='mobile', coordinate_status='review', coordinate_note='移動式執法公告路段，不代表常駐設備')
            if mode == 'range':
                record.update(geometry_type='LineString', coordinate_status='review', coordinate_note='區間須以可驗證起訖端點表示')
            if '宣導期間' in context:
                record['operational_status'] = 'announcement_only'
            if mode != 'range' and record.get('operational_status') != 'announcement_only':
                record['coordinate_source'] = 'NLSC MapSearch/QuerySearch'
                reset_geocode(record, cache)
            result.append(record)
    return result


def new_taipei_latest_rows():
    import pymupdf
    manifests=json.loads((REFRESH/'new_taipei_latest_manifest.json').read_text(encoding='utf-8'))
    for source in manifests:
        if hashlib.sha256((ROOT/source['file']).read_bytes()).hexdigest()!=source['sha256']:
            raise ValueError('NTPC source PDF differs from its recorded download hash')
    cache=geo.load_cache()
    rows=[]
    extracted=REFRESH/'new_taipei_latest_tables.json'
    if extracted.exists():
        tables=json.loads(extracted.read_text(encoding='utf-8'))
        if any(t['source']['sha256'] not in {s['sha256'] for s in manifests} for t in tables):
            raise ValueError('NTPC extraction cache does not match the source manifest')
    else:
        tables=[]
        for source in manifests:
            if source['title']=='公告.pdf':continue
            for page_index,page in enumerate(pymupdf.open(ROOT/source['file']),1):
                for table in page.find_tables().tables:
                    tables.append(dict(source=source,page=page_index,rows=table.extract()))
        extracted.write_text(json.dumps(tables,ensure_ascii=False,indent=2),encoding='utf-8')
    districts='板橋 三重 中和 永和 新莊 新店 土城 蘆洲 樹林 鶯歌 三峽 淡水 汐止 瑞芳 五股 泰山 林口 深坑 石碇 坪林 三芝 石門 八里 平溪 雙溪 貢寮 金山 萬里 烏來'.split()
    for table in tables:
        title=table['source']['title']
        section=clean(table['rows'][0][0])
        for cells in table['rows']:
            values=[clean(c) for c in cells]
            if not re.fullmatch(r'\d+\.?',values[0] or ''):continue
            serial=values[0].rstrip('.')
            notes=values[-1]
            district=''
            if title.startswith('固定式'):
                prefix='NTP_FIXED';district,location,rules=values[1:4]
                kind='固定式測速照相' if '超速' in rules else '固定式闖紅燈照相'
            elif title.startswith('區間'):
                prefix='NTP_RANGE';location,rules=values[1],values[3]
                kind='區間平均速率執法'
            else:
                prefix='NTP_TECH'
                if len(values)==11:
                    district=values[2];location=district+values[3]+f'（{values[4]}）'
                    rules=f'{values[9]}；適用車位：{values[6]}；管制時間：{values[7]}；管制方式：{values[8]}'
                elif len(values)==5:
                    location,rules=values[2:4]
                elif len(values)==4:
                    location,rules=values[1:3]
                else:
                    raise ValueError(f'Unexpected NTPC source columns: {title} page {table["page"]}')
                kind='智慧停車格科技執法' if len(values)==11 else classify(rules,'路口多功能科技執法' if '路口安全' in section else '')
            if not district:
                district=next((d+'區' for d in districts if location.startswith(d)), '')
            row=make_record(id=stable_id(prefix,section,str(len(values)),serial),city='新北市',district=district,location=location,type=kind,rules=rules,
                            coordinate_status='pending',coordinate_source='NLSC MapSearch/QuerySearch',
                            data_source=table['source']['page_url'],source_url=table['source']['url'],source_record_id=section+':'+serial,
                            source_date='2026-10-08' if prefix=='NTP_TECH' else '2026-09-04' if prefix=='NTP_FIXED' else '2025-12-11')
            if prefix=='NTP_RANGE':
                row.update(geometry_type='LineString',coordinate_status='review',speed_limit=values[2],coordinate_note='區間須補可驗證起訖端點，不能以單一座標替代')
            else:
                reset_geocode(row,cache)
            if district=='汐止區' and '中正路' in location and '禮門街' in location:
                row.update(operational_status='planned',activation_date='2026-12-01',
                           coordinate_note=(row.get('coordinate_note','')+'；115-10-15官方另行公告延至2026-12-01啟用；本次盤點日尚未啟用').strip('；'),
                           additional_sources=json.dumps([{'source_url':'https://www.sanchong.police.ntpc.gov.tw/cp-287-143901-17.html','source_date':'2026-10-15'}],ensure_ascii=False))
            rows.append(row)
    if len(rows)!=363:
        raise ValueError(f'NTPC source layout changed: expected 363 rows, got {len(rows)}')
    return rows


def official_rows(key, refresh=None):
    refresh = Path(refresh) if refresh is not None else REFRESH
    manifest = json.loads((refresh / 'manifest.json').read_text(encoding='utf-8'))
    source = next(r for r in manifest if r['key'] == key and not r.get('error'))
    if hashlib.sha256((refresh/(key+'.csv')).read_bytes()).hexdigest()!=source['sha256']:
        raise ValueError(f'Official CSV differs from its download hash: {key}')
    records = []
    rejected = []
    for index, raw in enumerate(load_csv(refresh / (key + '.csv')), 1):
        def get(*names):
            return next((raw[n] for n in names if raw.get(n)), '')
        city = norm(get('縣市', 'CityName'))
        road_category=key=='npa_speed' and (city.startswith('國道') or city=='台2已線')
        if road_category:
            city='國道及其他道路'
        if key.startswith('yunlin'):
            city = '雲林縣'
        elif key.startswith('chiayi_county'):
            city = '嘉義縣'
        elif key == 'nantou_truck':
            city = '南投縣'
        if city not in CITY_FILES:
            rejected.append(dict(source=key, row=index, reason='not a named county/city (includes national highways and repeated headers)', record=raw))
            continue
        location = get('設置地點_路口或路段', '設置地點（路口或路段）', '設置地點(路口或路段)', '設置地點', 'Address', 'location')
        district = get('行政區', 'RegionName')
        if not district:
            match = re.match(r'(?:雲林縣)?([\u4e00-\u9fff]{2,3}[鄉鎮市區])', location)
            district = match.group(1) if match else ''
        lat, lon = get('座標緯度', 'Latitude', '緯度'), get('座標經度', 'Longitude', '經度')
        note = 'Coordinates published by the responsible government agency'
        # Both August Yunlin files publish reversed English coordinate headers.
        if key.startswith('yunlin'):
            lat, lon = get('Longitude'), get('Latitude')
            note += '; source English latitude/longitude column headers are reversed'
        coord = coordinate(lat, lon)
        if not coord:
            rejected.append(dict(source=key, row=index, reason='missing or invalid coordinate', record=raw))
            continue
        rules = get('取締項目', '取締項目(以"、"分隔)', 'ban') or ('超速' if key == 'npa_speed' else '原始資料未提供獨立取締項目')
        kind = get('科技執法種類') or ('路口多功能科技執法' if key in {'yunlin_tech','pingtung_tech'} else classify(rules))
        record = make_record(id=stable_id('OFF_'+key.upper(), json.dumps(raw, ensure_ascii=False, sort_keys=True)),
                             city=city, district=district, location=location, type=kind, rules=rules,
                             latitude=coord[0], longitude=coord[1], coordinate_status='verified', coordinate_source=source['page_url'],
                             coordinate_note=note, data_source=source['page_url'], source_url=source['download_url'],
                             source_record_id=get('設備編號', '編號', 'project') or str(index),
                             direction=get('拍攝方向', 'direct', 'direction'), speed_limit=get('速限', 'limit', 'speed'),
                             source_date='2026-08-17' if key.startswith('yunlin') else '')
        if not location:
            raise ValueError(f'Empty location in {key} row {index}')
        if key=='nantou_truck' and district=='集集鎮' and location.startswith('名間鄉'):
            record.update(coordinate_status='review',latitude='',longitude='',coordinate_note='官方原表的行政區與地點文字互相矛盾，待來源機關查核')
        records.append(record)
    return records, rejected


def place_key(row):
    location = norm(row['location'])
    location = geo.drop_city_district(location, row['city'], row['district'])
    # Some municipal lists append speed-limit notes to the same location text
    # that NPA publishes separately. Keep the full location and direction.
    location = re.sub(r'[,，、]速限.*$', '', location)
    location = re.sub(r'\((?:往|雙向|東向|西向|南向|北向)[^)]*\)', '', location)
    location = re.sub(r'(\d+(?:\.\d+)?)公里',r'\1K',location)
    location = location.replace('k','K')
    location = re.sub(r'(\d+(?:\.\d+)?)K\+(\d+(?:\.\d+)?)[mM]?',lambda m:format(Decimal(m[1])+Decimal(m[2])/1000,'f')+'K',location)
    location = re.sub(r'(\d+(?:\.\d+)?)K',lambda m:format(Decimal(m[1]).normalize(),'f')+'K',location)
    location = re.sub(r'(\d+(?:\.\d+)?K)處',r'\1',location)
    return re.sub(r'(?:交叉)?路?口$', '', location)


def category(row):
    if row.get('equipment_mode') == 'mobile':
        return 'mobile'
    if row.get('geometry_type') == 'LineString':
        return 'range'
    if '多功能' in row['type'] or '租賃' in row['type']:
        return 'core'
    if row['rules'] == '科技執法' and row['type'] == '科技執法':
        return 'unspecified'
    return 'speed' if '固定式' in row['type'] or '測速' in row['type'] else 'core'


def merge(rows, incoming, merge_log, append_unmatched=True, coordinate_only=False):
    place_counts=collections.Counter((r['city'],place_key(r)) for r in incoming)
    for new in incoming:
        def same_coordinates(old):
            return coordinate(old.get('latitude'), old.get('longitude')) is not None and coordinate(new.get('latitude'),new.get('longitude')) is not None and round(float(old['latitude']), 6) == round(float(new['latitude']), 6) and round(float(old['longitude']), 6) == round(float(new['longitude']), 6)
        matches = [old for old in rows if old['city'] == new['city'] and category(old) in (category(new), 'unspecified')
                   and (((norm(old['district']) == norm(new['district']) or (not old['district'] and place_counts[(new['city'],place_key(new))]==1)) and place_key(old) == place_key(new)) or same_coordinates(old))
                   and (not old.get('direction') or norm(old['direction']) == norm(new.get('direction', '')))]
        # Stable official IDs disambiguate co-located devices and prevent a
        # repeated source refresh from appending the same ID a second time.
        exact = [old for old in rows if old['id'] == new['id']]
        if exact:
            if len(exact) != 1 or exact[0]['city'] != new['city']:
                raise ValueError('Conflicting official record identity: '+new['id'])
            matches = exact
        if len(matches) == 1:
            old = matches[0]
            additional = json.loads(old.get('additional_sources') or '[]')
            if coordinate_only:
                additional.append({k:new[k] for k in ('data_source','source_url','source_record_id','source_date','location','direction')})
                old.update({k:new[k] for k in ('latitude','longitude','coordinate_status','coordinate_source','coordinate_note')})
                old.update(coordinate_query='',coordinate_match='',additional_sources=json.dumps(additional,ensure_ascii=False))
                merge_log.append(dict(id=old['id'],official_id=new['id'],method='exact coordinate enrichment; municipal source membership preserved'))
                continue
            additional.append(dict(source=old.get('data_source'), id=old['id'], location=old['location'], rules=old['rules']))
            old_id = old['id']
            # Official source replaces text and coordinates only after exact place identity.
            old.update(new, id=old_id, additional_sources=json.dumps(additional, ensure_ascii=False))
            merge_log.append(dict(id=old_id, official_id=new['id'], method='exact place or identical published coordinates, compatible equipment and direction'))
        else:
            if append_unmatched:
                rows.append(new)


def lienchiang_rows():
    source = 'https://www.beigan.gov.tw/Chhtml/Detail/2219?mcid=113358'
    locations = [('南竿鄉', '介壽村中隴路段（原址更新設備）'), ('南竿鄉', '福澳村中華電信及郵局前路段'), ('北竿鄉', '坂里村遊客中心前路段'), ('北竿鄉', '塘岐村中山路陳玉發議員服務處前路段')]
    planned = [make_record(id=f'LJC_PLAN_{i:03d}', city='連江縣', district=district, location=location,
                        type='固定式測速照相（建置公告）', rules='雙向超速取締（尚待正式啟用公告）',
                        coordinate_status='pending', coordinate_source='公告未公布精確座標', data_source=source, source_url=source,
                        source_date='2026-09-09', direction='雙向', operational_status='planned',
                        coordinate_note='官方消息：預計2027年3、4月執法，確切時間待公告；不能作為已啟用點位') for i, (district, location) in enumerate(locations, 1)]
    active_source = 'https://www.nankan.gov.tw/chhtml/Detail/2221?mcid=97689'
    active = make_record(id='LJC_TECH_FUAO_001', city='連江縣', district='南竿鄉', location='福澳港旅運大樓前路段',
                         type='違規停車及未停讓行人科技執法', rules='違規停車、車不停讓行人',
                         coordinate_status='review', coordinate_source='官方啟用消息未提供精確取締範圍與座標',
                         data_source=active_source, source_url=active_source, source_date='2024-12-12',
                         operational_status='source_listed', activation_date='2024-12-01', geometry_type='LineString',
                         coordinate_note='南竿鄉公所刊載已正式取締；前方路段範圍待確認，不以港區或行政區中心假作設備座標')
    return planned + [active]


def published_multi_points(rows):
    import pymupdf
    """Keep actual published endpoints, without inventing a road geometry."""
    additions=[]
    by_location={norm(r['location']):r for r in rows if r['city']=='台東縣' and r['id'].startswith('TTT_')}
    for page in pymupdf.open(ROOT/'probe_downloads/台東縣_115.pdf'):
        for table in page.find_tables().tables:
            for cells in table.extract():
                if len(cells)<4 or not str(cells[0] or '').strip().isdigit():continue
                points=re.findall(r'(1[12]\d\.\d+)\s*[,，]\s*(2[1-6]\.\d+)',cells[2] or '')
                row=by_location.get(norm(cells[1]))
                if len(points)<2 or row is None:continue
                is_range='區間' in (cells[3] or '')
                kind='區間測速官方端點' if is_range else '多點科技執法（官方點位）'
                row.update(record_role='group',geometry_type='MultiPoint',geometry=json.dumps(dict(type='MultiPoint',coordinates=[[float(lon),float(lat)] for lon,lat in points]),ensure_ascii=False),
                           type='區間平均速率執法' if is_range else '多點科技執法',coordinate_status='review',latitude='',longitude='',
                           coordinate_note='原公告各座標已另列為官方點位；不推估端點間道路形狀')
                for index,(lon,lat) in enumerate(points,1):
                    if not coordinate(lat,lon):raise ValueError('Invalid source endpoint')
                    child=dict(row,id=f'{row["id"]}_P{index:02d}',parent_id=row['id'],record_role='point',geometry_type='Point',geometry='',
                               latitude=lat,longitude=lon,type=kind,location=f'{row["location"]}（官方點位{index}）',coordinate_status='verified',
                               coordinate_note='官方原表列出的個別座標；點位編號不推定行駛方向或起終點次序')
                    additions.append(child)
    rows.extend(additions)


def main():
    rows = legacy_rows() + taoyuan_pdf_rows() + new_taipei_latest_rows()
    rejected, merges = [], []
    # Supersede the old 2023 Yunlin fixed-camera list, retain its explicitly labelled interval record.
    rows = [r for r in rows if r['city'] != '雲林縣' or r['geometry_type'] == 'LineString']
    for key in ('taoyuan_tech','taipei_tech','chiayi_county_tech','chiayi_county_speed','yunlin_tech','yunlin_speed','pingtung_tech','nantou_truck','npa_speed'):
        incoming, skipped = official_rows(key)
        if key=='npa_speed':
            # The current municipal publication controls NTPC device membership.
            # Use NPA only to attach exactly matching published coordinates there.
            ntpc=[r for r in incoming if r['city']=='新北市']
            merge(rows,ntpc,merges,append_unmatched=False,coordinate_only=True)
            incoming=[r for r in incoming if r['city']!='新北市']
        merge(rows, incoming, merges)
        rejected.extend(skipped)
    rows += lienchiang_rows()
    published_multi_points(rows)
    for row in rows:
        if not row['rules']:
            row['rules'] = '原始公告未提供獨立取締項目'
        if row['geometry_type'] == 'LineString' and not row['geometry']:
            row.update(coordinate_status='review',latitude='',longitude='',coordinate_note='區間須補可驗證起訖端點，不能以單一座標替代')
    ids = collections.Counter(r['id'] for r in rows)
    if any(v != 1 for v in ids.values()):
        raise ValueError('Duplicate IDs generated')
    # Refresh inherited report files to the rebuilt exact CSV content.
    for city, stem in CITY_FILES.items():
        city_rows = [r for r in rows if r['city'] == city]
        path = ROOT / f'{stem}_data.csv'
        with path.open('w', encoding='utf-8-sig', newline='') as target:
            writer = csv.DictWriter(target, fieldnames=FIELDS, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(city_rows)
        report = [dict(id=r['id'], source_location=r['location'], status=r['coordinate_status'], query=r['coordinate_query'],
                       matched_location=r['coordinate_match'], note=r['coordinate_note'], latitude=r['latitude'], longitude=r['longitude']) for r in city_rows]
        (ROOT / f'{stem}_geocode_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    # Preserve the original split file as a provenance artifact outside the upload discovery path.
    split = ROOT / 'chiayi_city_pending_data.csv'
    if split.exists():
        split.rename(ROOT / 'audit/chiayi_city_pending_legacy.csv')
    split_report = ROOT / 'chiayi_city_pending_geocode_report.json'
    if split_report.exists():
        split_report.rename(ROOT / 'audit/chiayi_city_pending_legacy_geocode_report.json')
    current_ids = set(ids)
    baseline_ids = {r['id'] for p in BASE.glob('*_data.csv') for r in load_csv(p)}
    summary = dict(total=len(rows), cities=len(CITY_FILES)-1, road_categories=1, statuses=dict(collections.Counter(r['coordinate_status'] for r in rows)),
                   modes=dict(collections.Counter(r['equipment_mode'] for r in rows)),
                   by_city={c: dict(total=len(rr := [r for r in rows if r['city']==c]), statuses=dict(collections.Counter(r['coordinate_status'] for r in rr))) for c in CITY_FILES},
                   merged=merges, rejected_official_rows=rejected, retired_local_ids=sorted(baseline_ids-current_ids),
                   new_local_ids=sorted(current_ids-baseline_ids))
    (ROOT / 'audit/rebuild_summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    pending = [{k:r[k] for k in ('id','city','district','location','type','coordinate_status','coordinate_note','data_source','source_url','operational_status')} for r in rows if r['coordinate_status'] != 'verified' and r['record_role']!='group']
    with (ROOT / 'audit/pending_locations.csv').open('w', encoding='utf-8-sig', newline='') as target:
        writer = csv.DictWriter(target, fieldnames=list(pending[0]))
        writer.writeheader()
        writer.writerows(pending)
    print(json.dumps({k:summary[k] for k in ('total','cities','statuses','modes','by_city')}, ensure_ascii=False, indent=2))
    print('Exact identity merges:', len(merges), 'Retired local IDs:',len(summary['retired_local_ids']))


if __name__ == '__main__':
    main()
