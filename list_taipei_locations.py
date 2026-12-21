import json
import re

with open('taipei_extracted.json', 'r', encoding='utf-8') as f:
    items = json.load(f)

for idx, item in enumerate(items):
    loc = item['location']
    dist = item['district']
    print(f"[{idx+1}] {dist} | {loc}")
