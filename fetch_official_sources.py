"""Download public official datasets with a hash and retrieval audit trail."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import requests
import ssl
from requests.adapters import HTTPAdapter
from bs4 import BeautifulSoup

OUT = Path('probe_downloads/refresh_20261016')
SOURCES = {
    'npa_speed': ('https://data.gov.tw/dataset/7320', 'https://opdadm.moi.gov.tw/api/v1/no-auth/resource/api/dataset/EA5E6FCD-B82D-43B7-A5CF-E9893253187E/resource/94222B51-1E8E-415F-9DC7-6D7081B74DF5/download'),
    'chiayi_county_speed': ('https://data.gov.tw/dataset/178143', 'https://ws-tm.cyhg.gov.tw/001/Upload/1330/relfile/13620/248277/939333b3-dff4-4b72-b18a-d14f5983455f.csv'),
    'chiayi_county_tech': ('https://data.gov.tw/dataset/178140', None),
    'taoyuan_tech': ('https://data.gov.tw/dataset/178168', None),
    'yunlin_speed': ('https://data.gov.tw/dataset/178358', None),
    'yunlin_tech': ('https://data.gov.tw/dataset/178357', None),
    'taipei_tech': ('https://data.gov.tw/dataset/135957', None),
    'pingtung_tech': ('https://data.gov.tw/dataset/159972', None),
    'nantou_truck': ('https://data.gov.tw/dataset/176021', None),
}


class LegacyDHAdapter(HTTPAdapter):
    """Keep certificate verification while allowing this official legacy TLS host."""
    def init_poolmanager(self, *args, **kwargs):
        context = ssl.create_default_context()
        context.set_ciphers('DEFAULT:@SECLEVEL=1')
        kwargs['ssl_context'] = context
        return super().init_poolmanager(*args, **kwargs)


def fetch(entry):
    key, (page_url, download_url) = entry
    record = dict(key=key, page_url=page_url, retrieved_at=datetime.now().astimezone().isoformat())
    try:
        existing = OUT / (key + '.csv')
        previous = json.loads((OUT / 'manifest.json').read_text(encoding='utf-8')) if (OUT / 'manifest.json').exists() else []
        cached = next((r for r in previous if r['key'] == key and not r.get('error')), None)
        if existing.exists() and cached and hashlib.sha256(existing.read_bytes()).hexdigest() == cached['sha256']:
            return cached
        session = requests.Session()
        session.mount('https://ws-tm.cyhg.gov.tw/', LegacyDHAdapter())
        if not download_url:
            page = session.get(page_url, timeout=25)
            page.raise_for_status()
            soup = BeautifulSoup(page.content, 'html.parser')
            links = [urljoin(page_url, a['href']) for a in soup.select('a[href]') if '.csv' in a['href'].lower() or a.get_text(strip=True).strip() == 'CSV']
            if not links:
                raise ValueError('No CSV link found in official dataset page')
            download_url = links[0]
        response = session.get(download_url, timeout=30)
        response.raise_for_status()
        if b'<html' in response.content[:300].lower():
            raise ValueError('CSV download returned HTML')
        path = OUT / (key + '.csv')
        path.write_bytes(response.content)
        record.update(download_url=download_url, final_url=response.url, path=str(path), bytes=len(response.content), sha256=hashlib.sha256(response.content).hexdigest())
    except Exception as exc:
        record['error'] = f'{type(exc).__name__}: {exc}'
    return record


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    records = list(ThreadPoolExecutor(max_workers=3).map(fetch, SOURCES.items()))
    (OUT / 'manifest.json').write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
    for record in records:
        print(record['key'], record.get('error', f"downloaded {record.get('bytes')} bytes"))
