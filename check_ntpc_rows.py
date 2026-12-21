from bs4 import BeautifulSoup
import json

soup = BeautifulSoup(open('new_taipei_raw.html', encoding='utf-8'), 'html.parser')
tables = soup.find_all('table')

out_lines = []
for t_idx in range(len(tables)):
    t = tables[t_idx]
    rows = t.find_all('tr')
    out_lines.append(f"\n--- Table {t_idx+1} (Total {len(rows)} rows) ---")
    for r_idx in range(len(rows)):
        tds = [td.get_text().strip().replace('\xa0', '').replace('\n', '') for td in rows[r_idx].find_all(['th', 'td'])]
        out_lines.append(f"  Row {r_idx+1}: {tds}")

with open('ntpc_check.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(out_lines))

print("Written to ntpc_check.txt")
