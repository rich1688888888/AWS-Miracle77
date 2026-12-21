import urllib.request, ssl, json, re
from bs4 import BeautifulSoup

ctx = ssl._create_unverified_context()

targets = {
    "台南市": "https://data.tainan.gov.tw/Resource/1c7e82f0-d6b2-4b20-aeff-5c768100f82c",
    "高雄市": "https://kcpd.kcg.gov.tw/cp.aspx?n=693052840FE00C08&s=B0B96DBA196D0171",
    "南投縣": "https://www.ncpd.gov.tw/sub/table/index.aspx?Parser=5,30,1147,737",
    "雲林縣": "https://ylhpb.yunlin.gov.tw/Traffic/News_Content.aspx?n=31207&sms=22409&s=589315",
    "宜蘭縣": "https://www.ilcpb.gov.tw/News_Content.aspx?n=16373&s=402063",
    "花蓮縣": "https://data.gov.tw/dataset/177297",
    "澎湖縣": "https://data.gov.tw/dataset/172940",
    "新竹市": "https://data.gov.tw/dataset/178144"
}

summary = {}
for name, url in targets.items():
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
        with urllib.request.urlopen(req, context=ctx, timeout=12) as resp:
            content = resp.read().decode('utf-8', errors='ignore')
            soup = BeautifulSoup(content, 'html.parser')
            title = soup.title.string.strip() if soup.title and soup.title.string else 'No Title'
            
            # Check for download links
            dlinks = []
            for a in soup.find_all('a'):
                href = a.get('href', '')
                t = a.get_text().strip()
                if any(x in href.lower() for x in ['.csv', '.pdf', '.xlsx', '.json', 'download', 'resource']):
                    dlinks.append((t, href))
            
            # Check tables
            tables = soup.find_all('table')
            table_info = [len(t.find_all('tr')) for t in tables]
            
            summary[name] = {
                'title': title,
                'table_counts': table_info,
                'download_links': dlinks[:5]
            }
    except Exception as e:
        summary[name] = {'error': str(e)}

with open('web_targets_summary.json', 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, indent=2)

print("Fetched web targets summary!")
