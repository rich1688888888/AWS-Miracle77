"""Official monthly citation counts; cumulative snapshots are never added twice."""
import csv
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser

PAGE = 'https://data.gov.tw/dataset/13908'


def parse(body, source_url):
    try:
        text = body.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = body.decode('cp950')
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if not {'日期', '轄區單位', '設置位置', '當月累計件數'}.issubset(reader.fieldnames or []):
        raise ValueError('舉發統計欄位已變更')
    snapshots = {}
    for row in reader:
        date = row['日期'].strip()
        if not re.fullmatch(r'\d{7}', date):
            raise ValueError('舉發統計日期格式錯誤')
        stamp = datetime(int(date[:3])+1911, int(date[3:5]), int(date[5:]))
        unit, place = row['轄區單位'].strip(), row['設置位置'].strip()
        count = row['當月累計件數'].strip().replace(',', '')
        if not unit or not place or not re.fullmatch(r'\d+', count):
            raise ValueError('舉發統計缺少地點或有效件數')
        key = (stamp.strftime('%Y-%m'), unit, place)
        item = dict(period=key[0], unit=unit, location=place,
                    date=stamp.strftime('%Y-%m-%d'), count=int(count))
        old = snapshots.get(key)
        if old and old['date'] == item['date'] and old['count'] != item['count']:
            raise ValueError('同日同地點出現衝突件數，需核對')
        if not old or old['date'] <= item['date']:
            snapshots[key] = item
    if not snapshots:
        raise ValueError('舉發統計為空')
    return dict(source_page=PAGE, source_url=source_url,
                retrieved_at=datetime.now(timezone.utc).isoformat(),
                sha256=hashlib.sha256(body).hexdigest(),
                metric='當月累計件數（每單位、地點、月份採最後公布日期）',
                rows=sorted(snapshots.values(), key=lambda r:(r['period'],r['unit'],r['location'])))


YEARS = 2


def combine(parts):
    """Merge annual results; months never overlap across years, so rows are simply joined."""
    latest = parts[-1]
    rows = sorted((r for part in parts for r in part['rows']),
                  key=lambda r:(r['period'],r['unit'],r['location']))
    keys = [(r['period'],r['unit'],r['location']) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError('不同年度檔出現重複月份地點，需核對')
    return dict(latest, rows=rows,
                sources=[dict(url=p['source_url'], sha256=p['sha256']) for p in parts])


def refresh(s3=None):
    from monthly_update import download
    page = download(PAGE).decode('utf-8')
    # The labelled annual resource is authoritative; never guess a resource UUID.
    class AnnualLinks(HTMLParser):
        def __init__(self):
            super().__init__()
            self.url = None
            self.candidates = []
        def handle_starttag(self, tag, attrs):
            href = dict(attrs).get('href', '')
            if tag == 'a' and href.startswith('https://opdadm.moi.gov.tw/'):
                self.url = href
        def handle_data(self, text):
            year = re.fullmatch(r'(\d{3})_NPA_TD\.csv', text.strip(), re.I)
            if year and self.url:
                self.candidates.append((int(year[1]), self.url))
                self.url = None
    parser = AnnualLinks()
    parser.feed(page)
    candidates = parser.candidates
    if not candidates:
        raise ValueError('找不到官方年度舉發統計下載連結')
    # The newest annual file alone covers only a few months and units, so keep the previous year too.
    result = combine([parse(download(url), url) for _, url in sorted(set(candidates))[-YEARS:]])
    encoded = json.dumps(result, ensure_ascii=False).encode()
    if s3:
        s3.put_object(Bucket='miracle77-web', Key='assets/ticket-stats.json', Body=encoded,
                      ContentType='application/json; charset=utf-8', CacheControl='no-cache')
    return result

# Municipality statistics have a different unit of observation from camera locations.
import zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
from collections import defaultdict
CITIES='基隆市 臺北市 新北市 桃園市 新竹市 新竹縣 苗栗縣 臺中市 彰化縣 南投縣 雲林縣 嘉義市 嘉義縣 臺南市 高雄市 屏東縣 宜蘭縣 花蓮縣 臺東縣 澎湖縣 金門縣 連江縣'.split()
YEAR_PAGE='https://data.gov.tw/dataset/39362'
TY_PAGE='https://statbas.tycg.gov.tw/SDBTool/StatDBAPIQuery/EffectiveComplexSpecification?cuid=15180&periodNo=M'
KH_PAGE='https://kcpd.kcg.gov.tw/cp.aspx?n=26D8684A20E186A9'
CITY_KEY='assets/speed-city.json'

def member(blob, key):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        info=z.getinfo(key)
        if info.file_size>25000000: raise ValueError('oversized official archive')
        return z.read(info)

def sheets(blob):
    xml=member(blob,'content.xml')
    if b'<!DOCTYPE' in xml: raise ValueError('invalid ODS')
    tree=ET.fromstring(xml)
    for sheet in tree.findall('.//{*}table'):
        rows=[]
        for tr in sheet.findall('{*}table-row')[:90]:
            cells=[]
            for c in tr:
                repeat=int(next((v for k,v in c.attrib.items() if k.endswith('}number-columns-repeated')),1))
                cells.extend([''.join(c.itertext()).strip()]*min(80,repeat))
                if len(cells)>=80:break
            rows.append(cells)
        if len(rows)>4:yield rows

def number(raw):
    v=raw.strip().replace(',','')
    if not re.fullmatch('[0-9]+',v): raise ValueError('non-numeric count')
    return int(v)

def national(blob):
    ods=member(blob,'舉發違反道路交通管理事件成果.ods')
    result={}
    for rows in sheets(ods):
        for col,label in enumerate(rows[3]):
            if not label.startswith('行車速度超速40公里'):continue
            kind='normal' if '以下' in label else 'severe' if '以上' in label else None
            if not kind:continue
            year=re.search(r'(20\d{2})',rows[8][0])[1]
            for r in rows[9:]:
                city=r[0].replace('台','臺')
                if city not in CITIES:continue
                row=result.setdefault(city,dict(city=city,period=year))
                if kind in row or row['period']!=year:raise ValueError('ambiguous year')
                row[kind]=None if r[col] in ('－','-','…','') else number(r[col])
    if len(result)!=22 or any(len(r)!=4 for r in result.values()):raise ValueError('incomplete annual table')
    return list(result.values())

def kaohsiung(blob):
    totals={}
    for r in sheets(blob):
        if '高雄市' not in ''.join(r[0]) or '第40條' not in r[3]:continue
        col=r[3].index('第40條')
        if '違反速限' not in r[2][col] or '合計' not in r[4][0]:continue
        date=re.search(r'(\d{3})年(\d{1,2})月',''.join(''.join(r[1]).split()))
        if not date or not 1<=int(date[2])<=12:continue
        period=f'{int(date[1])+1911}-{int(date[2]):02}'
        if period in totals:raise ValueError('duplicate month')
        totals[period]=number(r[4][col])
    return [dict(city='高雄市',period=k,count=v) for k,v in totals.items()]

def taoyuan(blob):
    totals=defaultdict(dict)
    expected={(a,b) for a in ['汽車','逾250cc大型重型機車','250cc以下機車'] for b in ['逕舉','攔停']}
    expected.update([('車輛別-其他','舉發方式-不詳'),('動力機械','舉發方式-不詳')])
    for r in csv.reader(io.StringIO(blob.decode('utf-8-sig'))):
        if len(r)!=6 or r[1]!='桃園市' or r[4]!='違反速限(第40條)':continue
        month=datetime.strptime(r[0][:10],'%Y-%m-%d').strftime('%Y-%m')
        key=tuple(r[2:4])
        if key in totals[month] or key not in expected:raise ValueError('unexpected subtotal')
        totals[month][key]=number(r[5])
    return [dict(city='桃園市',period=m,count=sum(v.values())) for m,v in totals.items() if set(v)==expected]

class CityLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]
        self.href=''
    def handle_starttag(self,tag,attrs):
        if tag=='a':self.href=dict(attrs).get('href','') or ''
    def handle_data(self,text):
        if self.href:self.links.append((self.href,text.strip()))
    def handle_endtag(self,tag):
        if tag=='a':self.href=''

def city_source(key,download,year):
    page,parse_data={'annual':(YEAR_PAGE,national),'kh':(KH_PAGE,kaohsiung),'ty':(TY_PAGE,taoyuan)}[key]
    if key=='ty':
        url=f'https://statbas.tycg.gov.tw/SDBTool/RestfulAPI/StatDB/EffectiveComplex/StatData/15180?periodNo=M&begin=20260101&end={year}1231&type=CSV'
    else:
        parser=CityLinks()
        parser.feed(download(page).decode('utf-8-sig'))
        if key=='annual':
            url=next(u for u,t in parser.links if u.startswith('https://opdadm.moi.gov.tw/') and '/resource/' in u and t.upper()=='ZIP')
        else:
            url=next(u for u,t in parser.links if u.startswith('https://orgws.kcg.gov.tw/') and u.endswith('.ods') and '移公路主管機關裁罰' in t)
    blob=download(url)
    rows=parse_data(blob)
    if not rows:raise ValueError('no accepted data')
    return dict(page=page,url=url,sha256=hashlib.sha256(blob).hexdigest(),rows=rows)

def refresh_cities(download,previous=None):
    now=datetime.now(timezone.utc)
    stamp=now.isoformat()
    result={'checked_at':stamp,'cities':CITIES,'sources':{}}
    def run(key):
        old=(previous or {}).get('sources',{}).get(key,{})
        try:
            part=city_source(key,download,now.year)
            if any(r['period']>now.strftime('%Y-%m') for r in part['rows']):raise ValueError('future period')
            rows={(r['period'],r['city']):r for r in old.get('rows',[])}
            for r in part['rows']:rows[(r['period'],r['city'])]=r
            return key,dict(part,rows=[rows[k] for k in sorted(rows)],last_success=stamp,status='ok')
        except Exception as e:
            return key,dict(old,status='retained' if old.get('rows') else 'unavailable',error=type(e).__name__)
    with ThreadPoolExecutor(3) as pool:result['sources']=dict(pool.map(run,['annual','ty','kh']))
    return result

def publish_cities(s3):
    from monthly_update import download
    args=dict(Bucket='miracle77-web',Key=CITY_KEY)
    try:old=json.loads(s3.get_object(**args)['Body'].read())
    except s3.exceptions.NoSuchKey:old=None
    data=refresh_cities(download,old)
    if any(p['status']=='ok' for p in data['sources'].values()):
        s3.put_object(**args,Body=json.dumps(data,ensure_ascii=False).encode(),ContentType='application/json; charset=utf-8',CacheControl='no-cache')
    return {k:[p['status'],len(p.get('rows',[])),p.get('error')] for k,p in data['sources'].items()}
