import csv
import json


with open('taoyuan_extracted_records.json', 'r', encoding='utf-8') as source:
    records = json.load(source)

csv_rows = []
for index, record in enumerate(records, start=1):
    csv_rows.append({
        'id': f'TY_{index:03d}',
        'city': '桃園市',
        'district': record['district'],
        'location': record['location'],
        'type': record['type'],
        'rules': record['rules'],
        'latitude': '',
        'longitude': '',
        'coordinate_status': 'pending',
        'coordinate_source': '原始官方資料未提供可驗證經緯度'
    })

fields = [
    'id', 'city', 'district', 'location', 'type', 'rules',
    'latitude', 'longitude', 'coordinate_status', 'coordinate_source'
]
with open('taoyuan_data.csv', 'w', encoding='utf-8-sig', newline='') as target:
    writer = csv.DictWriter(target, fieldnames=fields)
    writer.writeheader()
    writer.writerows(csv_rows)

print(f'Created taoyuan_data.csv with {len(csv_rows)} records and no unverified coordinates.')
