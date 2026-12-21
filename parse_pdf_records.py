import json
import re

with open('pdf_tables_raw.json', 'r', encoding='utf-8') as f:
    raw_rows = json.load(f)

current_district = ""
records = []

for item in raw_rows:
    row = item['raw']
    # Check if this row is a district header row, e.g. ['中正區', '', ''] or ['大同區', None]
    first_cell = row[0] if len(row) > 0 else ''
    
    # Check if header matches district
    if any(k in first_cell for k in ['區', '跨區']):
        # e.g. 中正區, 大同區, 中正區、大同區
        current_district = first_cell
        continue
    if first_cell in ['編號', '序號', '']:
        continue
        
    # If first_cell is a digit
    if re.match(r'^\d+$', first_cell):
        # We have a record!
        # Let's inspect the remaining columns
        records.append({
            'page': item['page'],
            'district': current_district,
            'no': first_cell,
            'cells': row
        })

print(f"Total numbered records parsed from PDF: {len(records)}")
with open('pdf_parsed_records.json', 'w', encoding='utf-8') as f:
    json.dump(records, f, ensure_ascii=False, indent=2)
