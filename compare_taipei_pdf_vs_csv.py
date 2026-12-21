import json
import csv

with open('pdf_parsed_records.json', 'r', encoding='utf-8') as f:
    pdf_records = json.load(f)

csv_records = []
with open('taipei_data.csv', 'r', encoding='utf-8-sig') as f:
    reader = csv.DictReader(f)
    for row in reader:
        csv_records.append(row)

print(f"PDF record count: {len(pdf_records)}")
print(f"CSV record count: {len(csv_records)}")

mismatches = []
for i in range(max(len(pdf_records), len(csv_records))):
    pdf_item = pdf_records[i] if i < len(pdf_records) else None
    csv_item = csv_records[i] if i < len(csv_records) else None
    
    if not pdf_item or not csv_item:
        mismatches.append(f"Index {i}: count mismatch")
        continue
        
    # PDF cells: typically [no, location, rules, type]
    cells = pdf_item['cells']
    pdf_loc = cells[1] if len(cells) > 1 else ''
    pdf_rules = cells[2] if len(cells) > 2 else ''
    pdf_type = cells[3] if len(cells) > 3 else ''
    
    csv_loc = csv_item['location']
    csv_dist = csv_item['district']
    pdf_dist = pdf_item['district']
    
    # Check location similarity
    clean_p_loc = pdf_loc.replace(' ', '').replace('　', '')
    clean_c_loc = csv_loc.replace(' ', '').replace('　', '')
    
    if clean_p_loc != clean_c_loc:
        mismatches.append({
            'idx': i + 1,
            'pdf_dist': pdf_dist,
            'csv_dist': csv_dist,
            'pdf_loc': pdf_loc,
            'csv_loc': csv_loc,
            'pdf_cells': cells
        })

print(f"Total location mismatches: {len(mismatches)}")
if mismatches:
    for m in mismatches[:10]:
        print(m)
else:
    print("ALL 106 LOCATIONS MATCH 100% PERFECTLY!")
