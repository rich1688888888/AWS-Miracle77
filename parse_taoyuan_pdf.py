import fitz
import os
import json

pdf_name = "115年桃園市政府警察局交通警察大隊科技執法等設備設置地點.pdf"
doc = fitz.open(pdf_name)
print(f"Total pages in Taoyuan PDF: {len(doc)}")

pages_info = []
for page_num in range(len(doc)):
    page = doc[page_num]
    text = page.get_text()
    tabs = page.find_tables()
    table_count = len(tabs.tables) if hasattr(tabs, 'tables') else 0
    pages_info.append({
        'page': page_num + 1,
        'table_count': table_count,
        'first_lines': text.split('\n')[:8]
    })

print("Pages summary:")
for p in pages_info:
    print(f"Page {p['page']}: {p['table_count']} tables | {p['first_lines'][:3]}")

# Dump raw text
full_text = []
for page_num in range(len(doc)):
    full_text.append(f"=== PAGE {page_num+1} ===\n" + doc[page_num].get_text())

with open('taoyuan_raw_text.txt', 'w', encoding='utf-8') as f:
    f.write('\n\n'.join(full_text))

print("Dumped full text to taoyuan_raw_text.txt")
