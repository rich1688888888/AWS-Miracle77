from bs4 import BeautifulSoup
import json

soup = BeautifulSoup(open('new_taipei_raw.html', encoding='utf-8'), 'html.parser')
table = soup.find('table')
rows = table.find_all('tr')

data_rows = []
for idx, r in enumerate(rows):
    cells = [td.get_text().strip().replace('\n', ' ') for td in r.find_all(['th', 'td'])]
    data_rows.append(cells)

with open('new_taipei_rows.json', 'w', encoding='utf-8') as f:
    json.dump(data_rows, f, ensure_ascii=False, indent=2)

print(f"Total rows in Table 1: {len(data_rows)}")
print("First 5 rows:")
for r in data_rows[:5]:
    print(" ", r)
