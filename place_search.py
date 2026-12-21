"""Small, cached, user-triggered Photon / OpenStreetMap place searches."""
import hashlib
import json
import math
import os
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import boto3
from botocore.exceptions import ClientError

SOURCE='OpenStreetMap / Photon'
USER_AGENT='Miracle77-Academy-Map/1.0 (+https://miracle77-web.s3.us-east-1.amazonaws.com/)'


def query_text(text):
    text=re.sub(r'\s+',' ',text.strip()).replace('台','臺')
    names=json.loads(Path(__file__).with_name('place_admin_names.json').read_text(encoding='utf-8'))
    names=sorted(names,key=len,reverse=True)
    for _ in range(3):
        parts=[]
        for part in text.split():
            for name in names:
                if part.startswith(name) and len(part)>len(name):
                    part=name+' '+part[len(name):]
                    break
                stem=name[:-1]
                if len(stem)>=2 and part.startswith(stem) and len(part)>len(stem) and part[len(stem)] not in '路街道段巷弄區鄉鎮市縣 ':
                    part=stem+' '+part[len(stem):]
                    break
            parts.append(part)
        updated=' '.join(parts)
        if updated==text:break
        text=updated
    return text


def parse_features(data):
    if not isinstance(data,dict) or not isinstance(data.get('features'),list):
        raise ValueError('店家搜尋來源回應格式錯誤')
    results=[]
    for feature in data['features']:
        props=feature.get('properties',{})
        geometry=feature.get('geometry',{})
        coords=geometry.get('coordinates',[])
        if str(props.get('countrycode','')).upper()!='TW' or geometry.get('type')!='Point' or len(coords)!=2:
            continue
        try:
            lon,lat=map(float,coords)
            if not(math.isfinite(lon) and math.isfinite(lat) and 118<=lon<=123 and 21<=lat<=27):continue
        except (ValueError,TypeError):continue
        name=str(props.get('name','')).strip()
        if not name:continue
        address=''.join(str(props.get(k,'') or '') for k in ('city','district','street','housenumber'))
        label=name+('｜'+address if address and address!=name else '')
        result=dict(label=label,position=[lon,lat],source=SOURCE,
                    attribution='© OpenStreetMap contributors',osm_id=str(props.get('osm_id','')))
        if not any(r['label']==label and r['position']==result['position'] for r in results):results.append(result)
    return results[:8]


def search(text):
    query=query_text(text)
    table=boto3.resource('dynamodb').Table('TrafficEnforcement')
    now=int(time.time())
    key='__trip_places_cache__#'+hashlib.sha256(query.casefold().encode()).hexdigest()
    cached=table.get_item(Key={'id':key},ConsistentRead=True).get('Item',{})
    if int(cached.get('expires_at',0))>now:
        return json.loads(cached['results_json'])
    millis=int(time.time()*1000)
    try:
        table.update_item(Key={'id':'__trip_places_rate__'},
            UpdateExpression='SET next_request = :next',
            ConditionExpression='attribute_not_exists(next_request) OR next_request <= :now',
            ExpressionAttributeValues={':next':millis+1100,':now':millis})
    except ClientError as error:
        if error.response['Error']['Code']=='ConditionalCheckFailedException':
            raise OverflowError('店家搜尋忙碌中，請稍候兩秒再搜尋') from None
        raise
    endpoint=os.environ.get('PHOTON_SEARCH_URL','https://photon.komoot.io/api/')
    if not endpoint.startswith('https://'):raise ValueError('店家搜尋需使用 HTTPS 來源')
    url=endpoint+'?'+urlencode(dict(q=query,limit=8,bbox='118,21,123,27'))
    with urlopen(Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/json'}),timeout=15) as response:
        body=response.read(500001)
    if len(body)>500000:raise ValueError('店家搜尋回應過大')
    results=parse_features(json.loads(body))
    table.put_item(Item=dict(id=key,expires_at=now+86400,results_json=json.dumps(results,ensure_ascii=False)))
    return results
