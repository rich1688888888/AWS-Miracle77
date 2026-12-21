"""Convert official enforcement datasets that already contain WGS84 coordinates.

Only coordinates published in the original county or city dataset are emitted
from this script. No location is geocoded or estimated here.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import fitz


FIELDS = [
    "id", "city", "district", "location", "type", "rules", "latitude", "longitude",
    "coordinate_status", "coordinate_source",
]

LOCATION_PATTERN = re.compile(r"(嘉義市|嘉義縣|金門縣)?([\u4e00-\u9fff]{2,3}(?:市|鎮|鄉|區))")
COORDINATE_PATTERN = re.compile(r"(1(?:1[8-9]|2[0-2])\.\d+)\s*[,，\n ]+\s*(2[1-7]\.\d+)")
REVERSED_COORDINATE_PATTERN = re.compile(r"(2[1-7]\.\d+)\s*[,，\n ]+\s*(1(?:1[8-9]|2[0-2])\.\d+)")


def clean(value: object) -> str:
    return " ".join(str(value or "").replace("\n", " ").split())


def coordinates(value: str) -> tuple[str, str] | None:
    normalized = clean(value)
    match = COORDINATE_PATTERN.search(normalized)
    if match:
        return match.group(2), match.group(1)
    match = REVERSED_COORDINATE_PATTERN.search(normalized)
    if match:
        return match.group(1), match.group(2)
    return None


def district_from_location(city: str, location: str) -> str:
    normalized_city = city.replace("臺", "台")
    normalized_location = location.replace("臺", "台")
    if normalized_location.startswith(normalized_city):
        normalized_location = normalized_location[len(normalized_city):]
    match = LOCATION_PATTERN.match(normalized_location)
    if match:
        return match.group(2)
    return ""


def equipment_type(text: str) -> str:
    if "停車" in text:
        return "違規停車科技執法"
    if "區間" in text:
        return "區間平均速率執法"
    if "超速" in text or "測速" in text or "照相" in text:
        return "固定式測速照相"
    return "科技執法"


def write_rows(filename: str, rows: list[dict[str, str]]) -> None:
    with Path(filename).open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Created {filename}: {len(rows)} verified official-coordinate records")


def pdf_rows(pdf_name: str, city: str, prefix: str) -> list[dict[str, str]]:
    document = fitz.open(Path("probe_downloads") / pdf_name)
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    for page in document:
        for table in page.find_tables().tables:
            for cells in table.extract():
                values = [clean(cell) for cell in cells]
                combined = " ".join(values)
                parsed = None
                for value in values:
                    parsed = coordinates(value)
                    if parsed:
                        break
                if not parsed or not values or not re.fullmatch(r"[A-Za-z]?\d+", values[0]):
                    continue

                location = values[1] if len(values) > 1 else ""
                if not location or location in {"設置地點", "設置位置"}:
                    continue

                latitude, longitude = parsed
                key = (location, latitude, longitude)
                if key in seen:
                    continue
                seen.add(key)

                # Chiayi County's third column is the police branch, not rules.
                rules = values[6] if city == '嘉義縣' and len(values) > 6 else (values[2] if len(values) > 2 else "")
                rows.append({
                    "id": f"{prefix}_{len(rows) + 1:03d}",
                    "city": city,
                    "district": district_from_location(city, location),
                    "location": location,
                    "type": equipment_type(f"{combined} {rules}"),
                    "rules": rules,
                    "latitude": latitude,
                    "longitude": longitude,
                    "coordinate_status": "verified",
                    "coordinate_source": f"官方 PDF：{pdf_name}",
                })
    return rows


def changhua_rows() -> list[dict[str, str]]:
    path = Path("probe_downloads") / "彰化縣.csv"
    with path.open(encoding="utf-8-sig", newline="") as source:
        source_rows = list(csv.DictReader(source))

    rows: list[dict[str, str]] = []
    for index, source_row in enumerate(source_rows, start=1):
        latitude = source_row.get("座標緯度", "").strip()
        longitude = source_row.get("座標經度", "").strip()
        if not latitude or not longitude:
            continue
        rows.append({
            "id": f"CHA_{index:03d}",
            "city": source_row.get("縣市", "彰化縣").strip(),
            "district": source_row.get("行政區", "").strip(),
            "location": source_row.get("設置地點", "").strip(),
            "type": source_row.get("科技執法種類", "科技執法").strip(),
            "rules": source_row.get("取締項目", "").strip(),
            "latitude": latitude,
            "longitude": longitude,
            "coordinate_status": "verified",
            "coordinate_source": "官方 CSV：彰化縣科技執法資料集",
        })
    return rows


def hsinchu_city_rows() -> list[dict[str, str]]:
    path = Path("probe_downloads") / "新竹市.csv"
    with path.open(encoding="utf-8-sig", newline="") as source:
        source_rows = list(csv.DictReader(source))

    rows: list[dict[str, str]] = []
    for index, source_row in enumerate(source_rows, start=1):
        location = source_row.get("地點", "").strip()
        latitude = source_row.get("緯度", "").strip()
        longitude = source_row.get("經度", "").strip()
        if not location or not latitude or not longitude:
            continue
        rows.append({
            "id": f"HCI_{index:03d}",
            "city": "新竹市",
            "district": district_from_location("新竹市", location),
            "location": location,
            "type": source_row.get("備註", "科技執法").strip() or "科技執法",
            "rules": source_row.get("違規取締項目", "").strip(),
            "latitude": latitude,
            "longitude": longitude,
            "coordinate_status": "verified",
            "coordinate_source": "官方 CSV：新竹市科技執法點位資訊",
        })
    return rows


def penghu_rows() -> list[dict[str, str]]:
    path = Path("probe_downloads") / "澎湖縣.csv"
    with path.open(encoding="utf-8-sig", newline="") as source:
        source_rows = list(csv.DictReader(source))

    rows: list[dict[str, str]] = []
    for index, source_row in enumerate(source_rows, start=1):
        latitude = source_row.get("座標緯度", "").strip()
        longitude = source_row.get("座標經度", "").strip()
        if not latitude or not longitude:
            continue
        rows.append({
            "id": f"PEN_{index:03d}",
            "city": source_row.get("縣市", "澎湖縣").strip(),
            "district": source_row.get("行政區", "").strip(),
            "location": source_row.get("設置地點", "").strip(),
            "type": source_row.get("科技執法種類", "科技執法").strip(),
            "rules": source_row.get("取締項目", "").strip(),
            "latitude": latitude,
            "longitude": longitude,
            "coordinate_status": "verified",
            "coordinate_source": "官方 CSV：澎湖縣科技執法地點",
        })
    return rows


def yunlin_rows() -> list[dict[str, str]]:
    source_name = "官方 PDF：雲林縣_source.html"
    document = fitz.open(Path("probe_downloads") / "雲林縣_source.html")
    rows: list[dict[str, str]] = []

    for page in document:
        for table in page.find_tables().tables:
            extracted = table.extract()
            if not extracted:
                continue
            header = " ".join(clean(cell) for cell in extracted[0])
            for cells in extracted:
                values = [clean(cell) for cell in cells]
                code = values[0] if values else ""
                if re.fullmatch(r"A\d+", code):
                    coordinate = coordinates(values[4] if len(values) > 4 else "")
                    if coordinate is None:
                        continue
                    latitude, longitude = coordinate
                    location = values[1]
                    rows.append({
                        "id": f"YUN_{len(rows) + 1:03d}",
                        "city": "雲林縣",
                        "district": district_from_location("雲林縣", location),
                        "location": location,
                        "type": "固定式測速照相",
                        "rules": f"固定式違規照相；拍攝方向：{values[2]}；速限：{values[3]}",
                        "latitude": latitude,
                        "longitude": longitude,
                        "coordinate_status": "verified",
                        "coordinate_source": source_name,
                    })
                elif re.fullmatch(r"C\d+", code):
                    coordinate = coordinates(values[5] if len(values) > 5 else "")
                    if coordinate is None:
                        continue
                    latitude, longitude = coordinate
                    location = values[1]
                    rows.append({
                        "id": f"YUN_{len(rows) + 1:03d}",
                        "city": "雲林縣",
                        "district": district_from_location("雲林縣", location),
                        "location": location,
                        "type": "路口多功能科技執法",
                        "rules": values[4],
                        "latitude": latitude,
                        "longitude": longitude,
                        "coordinate_status": "verified",
                        "coordinate_source": source_name,
                    })

            if "區間平均速率" in header and len(extracted) > 2:
                values = [clean(cell) for cell in extracted[2]]
                coordinate = coordinates(values[5] if len(values) > 5 else "")
                if coordinate is not None:
                    latitude, longitude = coordinate
                    rows.append({
                        "id": f"YUN_{len(rows) + 1:03d}",
                        "city": "雲林縣",
                        "district": "",
                        "location": values[0],
                        "type": "區間平均速率執法",
                        "rules": values[3],
                        "latitude": latitude,
                        "longitude": longitude,
                        "coordinate_status": "verified",
                        "coordinate_source": source_name,
                    })
    return rows


def taitung_rows() -> list[dict[str, str]]:
    source_name = "官方 PDF：台東縣_115.pdf"
    document = fitz.open(Path("probe_downloads") / "台東縣_115.pdf")
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for page in document:
        for table in page.find_tables().tables:
            for cells in table.extract():
                values = [clean(cell) for cell in cells]
                if not values or not re.fullmatch(r"\d+", values[0]):
                    continue
                if len(values) < 4:
                    continue
                location, coordinate_text, rules = values[1], values[2], values[3]
                all_coordinates = COORDINATE_PATTERN.findall(coordinate_text)
                if not location or not all_coordinates:
                    continue
                key = (location, coordinate_text)
                if key in seen:
                    continue
                seen.add(key)
                longitude, latitude = all_coordinates[0]
                is_range = len(all_coordinates) > 1
                rows.append({
                    "id": f"TTT_{len(rows) + 1:03d}",
                    "city": "台東縣",
                    "district": district_from_location("台東縣", location),
                    "location": location,
                    "type": "區間平均速率執法" if is_range or "區間" in rules else equipment_type(rules),
                    "rules": rules,
                    # A range needs a line geometry, not a misleading single pin.
                    "latitude": "" if is_range else latitude,
                    "longitude": "" if is_range else longitude,
                    "coordinate_status": "review" if is_range else "verified",
                    "coordinate_source": source_name,
                })
    return rows


def main() -> None:
    write_rows("chiayi_city_data.csv", pdf_rows("嘉義市.pdf", "嘉義市", "CYI"))
    write_rows("chiayi_county_data.csv", pdf_rows("嘉義縣.pdf", "嘉義縣", "CYC"))
    write_rows("kinmen_data.csv", pdf_rows("金門縣.pdf", "金門縣", "KIN"))
    write_rows("changhua_data.csv", changhua_rows())
    write_rows("hsinchu_city_data.csv", hsinchu_city_rows())
    write_rows("penghu_data.csv", penghu_rows())
    write_rows("yunlin_data.csv", yunlin_rows())
    write_rows("taitung_data.csv", taitung_rows())


if __name__ == "__main__":
    main()
