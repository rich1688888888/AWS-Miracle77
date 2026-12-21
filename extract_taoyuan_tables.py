import fitz
import json

doc = fitz.open("115年桃園市政府警察局交通警察大隊科技執法等設備設置地點.pdf")

tables_data = []
for page_num, page in enumerate(doc):
    tabs = page.find_tables()
    for t_idx, tab in enumerate(tabs.tables):
        df = tab.extract()
        cleaned_df = []
        for row in df:
            cleaned_row = [c.strip().replace('\n', '') if c else '' for c in row]
            cleaned_df.append(cleaned_row)
        tables_data.append({
            'page': page_num + 1,
            'table': t_idx + 1,
            'rows': cleaned_df
        })

print(f"Total extracted tables: {len(tables_data)}")
total_rows = 0
for t in tables_data:
    print(f"Page {t['page']} Table {t['table']}: {len(t['rows'])} rows, Header: {t['rows'][0]}")
    total_rows += len(t['rows'])

print(f"Total rows across all tables: {total_rows}")
with open('taoyuan_tables.json', 'w', encoding='utf-8') as f:
    json.dump(tables_data, f, ensure_ascii=False, indent=2)
