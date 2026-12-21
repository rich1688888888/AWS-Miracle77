import re
import csv

with open('raw_ocr.txt', 'r', encoding='utf-8') as f:
    lines = f.readlines()

data = []
for line in lines:
    line = line.strip()
    if not line: continue
    
    parts = line.split()
    if len(parts) >= 8:
        id_str = "TC" + str(parts[0]).zfill(3)
        district = parts[1]
        type_str = parts[2]
        
        lat, lon = None, None
        lat_idx, lon_idx = -1, -1
        for i, p in enumerate(parts):
            if re.match(r'^24\.\d+$', p):
                lat = p
                lat_idx = i
            elif re.match(r'^120\.\d+$', p):
                lon = p
                lon_idx = i
                
        if lat and lon and lat_idx > 3:
            rules = " ".join(parts[3:lat_idx-1])
            location = parts[lat_idx-1]
            data.append({
                'id': id_str,
                'city': '臺中市',
                'district': district,
                'location': location,
                'type': type_str,
                'rules': rules,
                'latitude': lat,
                'longitude': lon
            })

with open('taichung_data.csv', 'w', encoding='utf-8-sig', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=['id', 'city', 'district', 'location', 'type', 'rules', 'latitude', 'longitude'])
    writer.writeheader()
    writer.writerows(data)
