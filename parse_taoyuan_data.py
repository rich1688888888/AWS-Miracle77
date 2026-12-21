import json
import re

with open('taoyuan_tables.json', 'r', encoding='utf-8') as f:
    tables_data = json.load(f)

TY_DISTRICTS = ['桃園區', '中壢區', '八德區', '平鎮區', '楊梅區', '大溪區', '蘆竹區', '龜山區', '龍潭區', '大園區', '觀音區', '新屋區', '復興區']

def extract_district(text):
    for d in TY_DISTRICTS:
        if d in text:
            return d
        # also without '區'
        if d[:-1] in text:
            return d
    return "桃園區"

records = []
seen_locations = set()

current_section = "科技執法"

for t in tables_data:
    page = t['page']
    rows = t['rows']
    
    for r_idx, row in enumerate(rows):
        # clean row
        cells = [c.strip() for c in row if c and c.strip()]
        if not cells:
            continue
            
        first = cells[0]
        # Check section titles
        if any(k in first for k in ['租賃', '科技執法', '測速', '區間', '設備設置', '功能', '地點', '編號']):
            current_section = first
            continue
            
        # Check if first cell is a number or if row has location
        # A valid row usually has a number or a location
        loc = None
        rules = "科技執法"
        eq_type = "科技執法"
        
        # Try to find location and rules in cells
        # Let's inspect length of cells
        if len(cells) >= 2:
            # Check which cell contains road keywords (路, 街, 道, 橋, 線, 巷, 號, 口)
            cand_locs = [c for c in cells if any(k in c for k in ['路', '街', '道', '橋', '線', '巷', '號', '口', '前', '站', '端'])]
            if cand_locs:
                loc = cand_locs[0]
                # rules is often the last cell or cells containing violations
                rule_cands = [c for c in cells if any(k in c for k in ['超速', '紅燈', '轉彎', '停讓', '違規', '車道', '限速', '未依', '公車'])]
                if rule_cands:
                    rules = "、".join(rule_cands)
                elif len(cells) >= 3:
                    rules = cells[-1]
                else:
                    rules = "超速/闖紅燈違規取締"
                    
                if '超速' in rules or '限速' in rules:
                    eq_type = "固定式測速照相"
                elif '停讓' in rules or '轉彎' in rules or '紅燈' in rules:
                    eq_type = "路口多功能科技執法"
                elif '停' in rules:
                    eq_type = "違規停車科技執法"
                else:
                    eq_type = "科技執法"
                    
        if loc and len(loc) >= 3:
            # Clean loc
            loc = re.sub(r'^\d+\s*', '', loc).strip()
            loc_key = loc[:15]
            if loc_key not in seen_locations:
                seen_locations.add(loc_key)
                dist = extract_district(loc)
                records.append({
                    'city': '桃園市',
                    'district': dist,
                    'location': loc,
                    'type': eq_type,
                    'rules': rules,
                    'page': page
                })

print(f"Extracted {len(records)} unique Taoyuan enforcement locations from PDF!")
with open('taoyuan_extracted_records.json', 'w', encoding='utf-8') as f:
    json.dump(records, f, ensure_ascii=False, indent=2)
