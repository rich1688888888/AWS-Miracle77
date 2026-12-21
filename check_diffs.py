import json
import csv

with open('pdf_parsed_records.json', 'r', encoding='utf-8') as f:
    pdf_records = json.load(f)

csv_records = []
with open('taipei_data.csv', 'r', encoding='utf-8-sig') as f:
    reader = csv.DictReader(f)
    for row in reader:
        csv_records.append(row)

output_lines = []
for i in range(106):
    p = pdf_records[i]
    c = csv_records[i]
    p_cells = p['cells']
    p_loc = p_cells[1] if len(p_cells) > 1 else ''
    p_rules = p_cells[2] if len(p_cells) > 2 else ''
    p_type = p_cells[3] if len(p_cells) > 3 else ''
    
    output_lines.append(f"[{i+1}] {c['district']} | PDF: {p_loc} | CSV: {c['location']} | PDF_rules: {p_rules} | CSV_rules: {c['rules']}")

with open('comparison_detailed.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(output_lines))

print("Detailed comparison written to comparison_detailed.txt")
