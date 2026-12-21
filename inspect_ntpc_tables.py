from bs4 import BeautifulSoup
import json

soup = BeautifulSoup(open('new_taipei_raw.html', encoding='utf-8'), 'html.parser')

tables = soup.find_all('table')
print(f"Total tables: {len(tables)}")

for t_idx, t in enumerate(tables):
    rows = t.find_all('tr')
    print(f"Table {t_idx+1}: {len(rows)} rows")
    records = []
    for r in rows:
        tds = [td.get_text().strip().replace('\xa0', '').replace('\n', '') for td in r.find_all(['td', 'th'])]
        if len(tds) >= 2 and any(k in tds[-1] for k in ['超速', '闖紅燈', '違規', '取締', '執法']):
            records.append(tds)
    print(f"  Records matching enforcement: {len(records)}")

