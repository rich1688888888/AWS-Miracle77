from bs4 import BeautifulSoup
import csv
import re


def create_csv():
    with open('new_taipei_raw.html', encoding='utf-8') as source:
        soup = BeautifulSoup(source, 'html.parser')

    table = soup.find('table')
    if table is None:
        raise ValueError('Unable to find a data table in new_taipei_raw.html')

    raw_records = []
    for row in table.find_all('tr')[3:]:
        cells = [cell.get_text().strip().replace('\xa0', '').replace('\n', '') for cell in row.find_all(['td', 'th'])]
        if len(cells) >= 2 and cells[-1] != '取締項目':
            location = cells[1] if len(cells) > 2 else cells[0]
            raw_records.append((location, cells[-1]))

    print(f'Extracted {len(raw_records)} raw records from HTML (expected 263).')

    records = []
    for index, (location, rules) in enumerate(raw_records, start=1):
        district_match = re.match(r'^([\u4e00-\u9fa5]{2}區)', location)
        district = district_match.group(1) if district_match else '新北市'
        records.append({
            'id': f'NTP_{index:03d}',
            'city': '新北市',
            'district': district,
            'location': location,
            'type': '固定式照相取締' if '超速' in rules else '科技執法',
            'rules': rules,
            'latitude': '',
            'longitude': '',
            'coordinate_status': 'pending',
            'coordinate_source': '原始官方資料未提供可驗證經緯度'
        })

    fields = [
        'id', 'city', 'district', 'location', 'type', 'rules',
        'latitude', 'longitude', 'coordinate_status', 'coordinate_source'
    ]
    with open('new_taipei_data.csv', 'w', encoding='utf-8-sig', newline='') as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)

    print(f'Created new_taipei_data.csv with {len(records)} records and no unverified coordinates.')


if __name__ == '__main__':
    create_csv()
