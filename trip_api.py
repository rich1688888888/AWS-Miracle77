"""Trip assistance API. No device position or route request is persisted."""
import base64
import hashlib
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
import time
from datetime import datetime, timezone
from urllib.request import Request, urlopen
import boto3
from botocore.exceptions import ClientError
import geocode_nlsc
from auth_common import require_vip,Unauthorized

BUCKET = 'miracle77-web'
_cache = (None, [], 0)


def position(value):
    if not isinstance(value, list) or len(value) != 2 or any(isinstance(x, bool) for x in value):
        raise ValueError('請選擇有效的地圖位置')
    lon, lat = map(float, value)
    if not (math.isfinite(lon) and math.isfinite(lat) and 118 <= lon <= 123 and 21 <= lat <= 27):
        raise ValueError('目前僅提供臺灣與離島範圍查詢')
    return [lon, lat]


def distance(a, b):
    lat1, lat2 = math.radians(a[1]), math.radians(b[1])
    dlat, dlon = lat2-lat1, math.radians(b[0]-a[0])
    h = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 6371000 * 2 * math.asin(min(1, math.sqrt(h)))


def distance_to_route(point, line):
    # Local metre projection is adequate for a 100–500 m corridor in Taiwan.
    scale_x = 111195 * math.cos(math.radians(point[1]))
    best, along, progress = float('inf'), 0, 0
    for a, b in zip(line, line[1:]):
        ax, ay = (a[0]-point[0])*scale_x, (a[1]-point[1])*111195
        bx, by = (b[0]-point[0])*scale_x, (b[1]-point[1])*111195
        dx, dy = bx-ax, by-ay
        length = math.hypot(dx, dy)
        t = max(0, min(1, -(ax*dx+ay*dy)/(length*length))) if length else 0
        offset = math.hypot(ax+t*dx, ay+t*dy)
        if offset < best:
            best, along = offset, progress+t*length
        progress += length
    return best, along


def bearing(a, b):
    lat1, lat2 = map(math.radians, (a[1], b[1]))
    lon = math.radians(b[0]-a[0])
    return math.degrees(math.atan2(math.sin(lon)*math.cos(lat2),
        math.cos(lat1)*math.sin(lat2)-math.sin(lat1)*math.cos(lat2)*math.cos(lon))) % 360


def angle(a, b):
    return abs((a-b+180) % 360-180)


def travel_heading(value):
    # Only explicit travel direction; a camera's facing direction is ambiguous.
    match = re.fullmatch(r'(?:由|自)?(北|東北|東|東南|南|西南|西|西北)(?:往|向)(北|東北|東|東南|南|西南|西|西北)',
                         str(value).strip().replace(' ', ''))
    compass = {'北':0,'東北':45,'東':90,'東南':135,'南':180,'西南':225,'西':270,'西北':315}
    if match and angle(compass[match[1]], compass[match[2]]) == 180:
        return compass[match[2]]
    return None


def approach(row, origin, target, heading, accuracy, speed):
    reason = '行進方向或定位精度不足，僅顯示周邊候選'
    eligible = False
    if heading is not None and accuracy is not None and speed is not None and accuracy <= 30 and speed >= 2.5:
        delta = angle(heading, bearing(origin, target))
        lateral = distance(origin, target)*abs(math.sin(math.radians(delta)))
        known = travel_heading(row.get('direction'))
        if delta > 45:
            reason = '位於側方或後方，不發出提醒'
        elif lateral > 25:
            reason = '偏離行進線，可能為平行道路，不發出提醒'
        elif known is None:
            reason = '官方行駛方向不明，僅顯示候選'
        elif angle(known, heading) > 60:
            reason = '與官方行駛方向不符，不發出提醒'
        else:
            eligible = distance(origin, target) <= 250
            reason = '前方且行駛方向符合；仍需依現場道路確認'
    return dict(alert_eligible=eligible, approach_note=reason)


def rows():
    global _cache
    if _cache[2] > time.time()-30:
        return _cache[1], _cache[0]
    marker = boto3.resource('dynamodb').Table('TrafficEnforcement').get_item(
        Key={'id':'__dataset_current__'}, ConsistentRead=True)['Item']
    version = marker['dataset_version']
    if version == _cache[0]:
        _cache = (version, _cache[1], time.time())
        return _cache[1], version
    body = boto3.client('s3').get_object(Bucket=BUCKET, Key=marker['snapshot_key'])['Body'].read()
    if hashlib.sha256(body).hexdigest() != marker['snapshot_sha256']:
        raise RuntimeError('資料版本校驗失敗，請稍後重試')
    data = json.loads(body)
    _cache = (version, data, time.time())
    return data, version


def active_points(data, include_speed):
    for row in data:
        if (row.get('coordinate_status') != 'verified' or row.get('record_role') == 'group'
                or row.get('operational_status') in ('planned', 'announcement_only')
                or row.get('geometry_type', 'Point') != 'Point'):
            continue
        kind = row.get('type', '')
        if not include_speed and '測速' in kind and not any(x in kind for x in ('多功能', '租賃')):
            continue
        try:
            coord = position([row['longitude'], row['latitude']])
        except (ValueError, KeyError, TypeError):
            continue
        yield row, coord


def public_point(row, coord, metres):
    return {**{k:row.get(k,'') for k in ('id','city','district','location','type','rules','equipment_mode','direction')},
            'position':coord, 'distance_m':round(metres)}


def quota(action, limit):
    day = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    try:
        boto3.resource('dynamodb').Table('TrafficEnforcement').update_item(
            Key={'id':f'__trip_quota__#{day}#{action}'}, UpdateExpression='ADD requests :one',
            ConditionExpression='attribute_not_exists(requests) OR requests < :limit',
            ExpressionAttributeValues={':one':1, ':limit':limit})
    except ClientError as error:
        if error.response['Error']['Code'] == 'ConditionalCheckFailedException':
            raise OverflowError('今日示範查詢額度已達上限，請明天再試') from None
        raise


def external_json(url):
    with urlopen(Request(url, headers={'User-Agent':'Miracle77-Academy-Map/1.0'}), timeout=18) as response:
        body = response.read(3_000_001)
    if len(body) > 3_000_000:
        raise ValueError('路線資料過大，請縮短行程')
    return json.loads(body)


def route(payload):
    start, end = position(payload.get('start')), position(payload.get('end'))
    if distance(start, end) < 30:
        raise ValueError('起點與終點過於接近')
    radius = int(payload.get('radius',300))
    if radius not in (100,300,500):
        raise ValueError('請選擇有效的沿線查詢範圍')
    quota('route',40)
    # Public demonstration routing, limited globally to one outbound request/sec.
    second = int(time.time())
    try:
        boto3.resource('dynamodb').Table('TrafficEnforcement').update_item(
            Key={'id':'__trip_route_rate__'}, UpdateExpression='SET last_second = :now',
            ConditionExpression='attribute_not_exists(last_second) OR last_second < :now',
            ExpressionAttributeValues={':now':second})
    except ClientError as error:
        if error.response['Error']['Code']=='ConditionalCheckFailedException':
            raise OverflowError('路線服務忙碌中，請稍候一秒再試') from None
        raise
    data = external_json(f'https://router.project-osrm.org/route/v1/driving/{start[0]},{start[1]};{end[0]},{end[1]}?overview=full&geometries=geojson&steps=false')
    if data.get('code') != 'Ok' or not data.get('routes'):
        raise ValueError('找不到可行駛路線，請改選道路附近的位置')
    if any(p.get('distance',0)>1000 for p in data.get('waypoints',[])):
        raise ValueError('選取位置距離可行駛道路過遠，請重新選點')
    result = data['routes'][0]
    line = result['geometry']['coordinates']
    if len(line) < 2 or len(line) > 25000:
        raise ValueError('路線超出示範查詢範圍')
    dataset, version = rows()
    found = []
    grid, progress = {}, []
    travelled = 0
    for index,(a,b) in enumerate(zip(line,line[1:])):
        progress.append(travelled)
        travelled += distance(a,b)
        for x in range(math.floor(min(a[0],b[0])*100),math.floor(max(a[0],b[0])*100)+1):
            for y in range(math.floor(min(a[1],b[1])*100),math.floor(max(a[1],b[1])*100)+1):
                grid.setdefault((x,y),[]).append(index)
    for row, coord in active_points(dataset, payload.get('include_speed') is True):
        x,y=math.floor(coord[0]*100),math.floor(coord[1]*100)
        candidates={i for dx in (-1,0,1) for dy in (-1,0,1) for i in grid.get((x+dx,y+dy),[])}
        if not candidates:continue
        matches=[(*distance_to_route(coord,line[i:i+2]),i) for i in candidates]
        offset,leg_along,index=min(matches)
        along=progress[index]+leg_along
        if offset <= radius:
            found.append({**public_point(row,coord,offset),'along_m':round(along)})
    found.sort(key=lambda row:row['along_m'])
    return dict(geometry=result['geometry'], distance_m=round(result['distance']),
                duration_s=round(result['duration']), points=found, radius_m=radius,
                dataset_version=version, provider='OSRM / OpenStreetMap')


def places(payload):
    text = str(payload.get('text','')).strip()
    if not 2 <= len(text) <= 80:
        raise ValueError('請輸入 2–80 字的地點或地址')
    quota('places',120)
    import place_search
    matches, businesses, warnings = [], [], []
    with ThreadPoolExecutor(max_workers=2) as executor:
        address_job=executor.submit(geocode_nlsc.nlsc_query,text,{})
        business_job=executor.submit(place_search.search,text)
        try:
            response=address_job.result()
            for item in geocode_nlsc.result_candidates(response):
                point=geocode_nlsc.valid_location(item)
                if point:
                    matches.append(dict(label=item['CONTENT'],position=[point[1],point[0]],source='國土測繪中心'))
        except Exception:
            warnings.append('地址搜尋暫時無法使用')
        try:
            businesses=business_job.result()
        except OverflowError as error:
            warnings.append(str(error))
        except Exception:
            warnings.append('店家搜尋暫時無法使用；可稍後重試或使用地圖選點')
    address_query=bool(re.search(r'\d+.*號|路口',text))
    if not address_query:
        import unicodedata
        normalize=lambda value:unicodedata.normalize('NFKC',value).replace('台','臺').casefold()
        terms=normalize(place_search.query_text(text)).split()
        # NLSC may return every landmark in the district when the shop is absent.
        matches=[item for item in matches if all(term in normalize(item['label']) for term in terms)]
    combined=matches+businesses if address_query else businesses+matches
    return dict(results=combined[:10],provider='國土測繪中心＋OpenStreetMap / Photon',warnings=warnings)


def nearby(payload):
    point = position(payload.get('position'))
    values = {}
    for name, limit in (('heading',360),('accuracy',10000),('speed',150)):
        value = payload.get(name)
        if value is not None and (isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not 0 <= value <= limit):
            raise ValueError('定位方向、精度或速度格式錯誤')
        values[name] = value
    quota('nearby',500)
    data, version = rows()
    found = [{**public_point(row,coord,distance(point,coord)),
              **approach(row,point,coord,**values)}
             for row,coord in active_points(data,payload.get('include_speed') is True)
             if distance(point,coord) <= 1000]
    found.sort(key=lambda row:row['distance_m'])
    return dict(points=found[:20], radius_m=1000, alert_radius_m=250,
                dataset_version=version, provider='AWS Lambda 距離計算')


def lambda_handler(event, context):
    method = event.get('requestContext',{}).get('http',{}).get('method','GET')
    if method == 'OPTIONS':
        return {'statusCode':204,'body':''}
    try:
        path = event.get('rawPath','/').rstrip('/').split('/')[-1]
        if path == 'history' and method == 'GET':
            from history_store import history_dashboard
            result = history_dashboard()
        elif path in ('route','places','nearby') and method == 'POST':
            raw = event.get('body') or '{}'
            if event.get('isBase64Encoded'):
                raw = base64.b64decode(raw).decode()
            if len(raw)>8192:
                raise ValueError('查詢內容過長')
            payload = json.loads(raw)
            if not isinstance(payload,dict):
                raise ValueError('查詢格式錯誤')
            if path in ('route','nearby') and payload.get('include_speed') is True:
                require_vip(event)
            result = {'route':route,'places':places,'nearby':nearby}[path](payload)
        else:
            return {'statusCode':404,'body':json.dumps({'error':'找不到此查詢功能'},ensure_ascii=False)}
        return {'statusCode':200,'headers':{'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store'},
                'body':json.dumps(result,ensure_ascii=False)}
    except Unauthorized as error:
        return {'statusCode':401,'body':json.dumps({'error':str(error)},ensure_ascii=False)}
    except PermissionError as error:
        return {'statusCode':403,'body':json.dumps({'error':str(error)},ensure_ascii=False)}
    except (ValueError,TypeError,KeyError) as error:
        return {'statusCode':400,'body':json.dumps({'error':str(error)},ensure_ascii=False)}
    except OverflowError as error:
        return {'statusCode':429,'body':json.dumps({'error':str(error)},ensure_ascii=False)}
    except Exception as error:
        # Never log the event: it may contain a visitor's precise position.
        print('Trip API failed:',type(error).__name__)
        return {'statusCode':503,'body':json.dumps({'error':'雲端查詢暫時無法使用，請稍後重試'},ensure_ascii=False)}
