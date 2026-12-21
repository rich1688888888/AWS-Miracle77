"""Small consistency gate for the shared informational pages."""
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote,urlsplit
from bs4 import BeautifulSoup
import sync_site_info


def main():
    root=Path(__file__).resolve().parent
    names=sync_site_info.PAGES
    before={n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in names}
    sync_site_info.main()
    assert before=={n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in names},'Generated sections were stale'
    data=json.loads((root/'assets/site-info.json').read_text(encoding='utf-8'))
    service_names=[row[1] for row in data['services']]
    assert len(service_names)==len(set(service_names)), 'Duplicate service resources'
    for name in names:
        text=(root/name).read_text(encoding='utf-8')
        assert text.count('<!-- SYNC:banner:START -->')==1,name
        assert data['updated_at'] in text,name
        soup=BeautifulSoup(text,'html.parser')
        ids=[n['id'] for n in soup.select('[id]')]
        assert len(ids)==len(set(ids)),('Duplicate id',name)
        for link in soup.select('a[href]'):
            url=urlsplit(link['href'])
            if url.scheme or url.netloc or not url.fragment:continue
            target=root/(unquote(url.path) if url.path else name)
            if target.suffix!='.html':continue
            assert target.exists(),('Missing page',name,url.path)
            dest=BeautifulSoup(target.read_text(encoding='utf-8'),'html.parser')
            assert dest.find(id=unquote(url.fragment)),('Missing anchor',name,link['href'])
    for name in ('poc.html','budget.html','architecture.html'):
        text=(root/name).read_text(encoding='utf-8')
        for phrase in ('尚未排程自動更新','85ms','50ms','67 筆點位','累積帳單至今僅'):
            assert phrase not in text,(name,phrase)
    ET.parse(root/'assets/cloud-architecture.svg')
    # Complete sections have one owning page; summaries link to that page.
    for name in names:
        soup=BeautifulSoup((root/name).read_text(encoding='utf-8'),'html.parser')
        assert bool(soup.select_one('#team-work'))==(name=='index.html'),('Misplaced team section',name)
        assert bool(soup.select_one('#operations-panel'))==(name=='poc.html'),('Misplaced operations section',name)
        if name!='log.html':
            assert data['week']+'｜功能擴充與資訊同步' not in soup.get_text(),('Repeated weekly log',name)
        headings=[h.get_text(' ',strip=True) for h in soup.select('h1,h2,h3')]
        assert len(headings)==len(set(headings)),('Duplicate heading',name)
    assert 'Miracle77MonthlyUpdate' in (root/'assets/cloud-architecture.svg').read_text(encoding='utf-8')
    assert 'VIP 訂閱會員' not in (root/'map.html').read_text(encoding='utf-8')
    if any('Miracle77Membership' in row[1].split('／') for row in data['services']):
        for name in names:
            text=(root/name).read_text(encoding='utf-8')
            for phrase in ('VIP 體驗切換','VIP 仍為體驗切換','免費模擬開通 VIP','尚未啟用會員登入'):
                assert phrase not in text,(name,phrase)
    print(f'Verified {len(names)} synchronized pages, weekly sections, local anchors, current architecture and billing wording.')

if __name__=='__main__':main()
