"""Normalize official source datasets that do not publish coordinates.

The generated records deliberately have no latitude or longitude. They become
map pins only after ``geocode_nlsc.py`` finds an auditable official match.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import fitz
import requests
from bs4 import BeautifulSoup


FIELDS = [
    "id", "city", "district", "location", "type", "rules", "latitude", "longitude",
    "coordinate_status", "coordinate_source",
]
DISTRICT_PATTERN = re.compile(r"([\u4e00-\u9fff]{2,3}(?:市|鎮|鄉|區))")


def clean(value: object) -> str:
    return " ".join(str(value or "").replace("\n", " ").split())


def district_from_location(location: str) -> str:
    normalized = location.replace("臺", "台")
    normalized = re.sub(r"^[\u4e00-\u9fff]{2,3}縣", "", normalized)
    match = DISTRICT_PATTERN.match(normalized)
    return match.group(1) if match else ""


def kind(rules: str, context: str = "") -> str:
    text = f"{rules} {context}"
    if "區間" in text:
        return "區間平均速率執法"
    if "超速" in text or "測速" in text:
        return "固定式測速照相"
    if "停車" in text:
        return "違規停車科技執法"
    return "科技執法"


def pending_record(
    prefix: str,
    number: int,
    city: str,
    district: str,
    location: str,
    rules: str,
    source: str,
    context: str = "",
) -> dict[str, str]:
    return {
        "id": f"{prefix}_{number:03d}",
        "city": city,
        "district": district,
        "location": location,
        "type": kind(rules, context),
        "rules": rules,
        "latitude": "",
        "longitude": "",
        "coordinate_status": "pending",
        "coordinate_source": source,
    }


def write_csv(filename: str, rows: list[dict[str, str]]) -> None:
    with Path(filename).open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Created {filename}: {len(rows)} pending official-source records")


def hsinchu_county_rows() -> list[dict[str, str]]:
    source_name = "官方 PDF：新竹縣.pdf"
    document = fitz.open(Path("probe_downloads") / "新竹縣.pdf")
    rows: list[dict[str, str]] = []
    context = ""
    for page in document:
        for table in page.find_tables().tables:
            for cells in table.extract():
                values = [clean(cell) for cell in cells]
                heading = values[0] if values else ""
                if "區間平均" in heading or "違規停車" in heading:
                    context = heading
                    continue
                if not values or not re.fullmatch(r"\d+", values[0]):
                    continue
                location = values[1] if len(values) > 1 else ""
                rules = values[3] if len(values) > 3 else ""
                if location:
                    rows.append(pending_record("HSC", len(rows) + 1, "新竹縣", district_from_location(location), location, rules, source_name, context))
    return rows


def miaoli_rows() -> list[dict[str, str]]:
    source_name = "官方 PDF：苗栗縣.pdf"
    document = fitz.open(Path("probe_downloads") / "苗栗縣.pdf")
    rows: list[dict[str, str]] = []
    context = ""
    for page in document:
        for table in page.find_tables().tables:
            for cells in table.extract():
                values = [clean(cell) for cell in cells]
                heading = values[0] if values else ""
                if any(label in heading for label in ("區間平均", "路口多功能", "違規停車")):
                    context = heading
                    continue
                if not values or not re.fullmatch(r"\d+", values[0]):
                    continue
                location = values[1] if len(values) > 1 else ""
                rules = values[2] if len(values) > 2 else ""
                if location:
                    rows.append(pending_record("MIA", len(rows) + 1, "苗栗縣", district_from_location(location), location, rules, source_name, context))
    return rows


def keelung_rows() -> list[dict[str, str]]:
    source_name = "官方 PDF：基隆市.pdf"
    document = fitz.open(Path("probe_downloads") / "基隆市.pdf")
    rows: list[dict[str, str]] = []
    for table in document[0].find_tables().tables:
        for cells in table.extract():
            values = [clean(cell) for cell in cells]
            if len(values) < 3 or not values[0].endswith("區") or values[0] == "行政區":
                continue
            rows.append(pending_record("KEE", len(rows) + 1, "基隆市", values[0], values[1], values[2], source_name))
    return rows


def tainan_rows() -> list[dict[str, str]]:
    source_name = "官方 CSV：臺南市智慧管理科技執法設備設置地點"
    with Path("tainan_raw.csv").open(encoding="utf-8-sig", newline="") as source:
        source_rows = list(csv.DictReader(source))

    rows: list[dict[str, str]] = []
    for row in source_rows:
        location = row.get("設置位置", "").strip()
        district = row.get("行政區", "").strip()
        if not location:
            continue
        rows.append(pending_record("TNN", len(rows) + 1, "台南市", district, location, "科技執法", source_name))
    return rows


def yilan_rows() -> list[dict[str, str]]:
    source_name = "官方 PDF：宜蘭縣_科技執法.pdf"
    document = fitz.open(Path("probe_downloads") / "宜蘭縣_科技執法.pdf")
    rows: list[dict[str, str]] = []
    context = ""
    for page in document:
        for table in page.find_tables().tables:
            for cells in table.extract():
                values = [clean(cell) for cell in cells]
                heading = values[0] if values else ""
                if any(label in heading for label in ("路口科技", "禁行普通重機", "固定式科學")):
                    context = heading
                    continue
                if not values or not re.fullmatch(r"\d+", values[0]):
                    continue
                location = values[1] if len(values) > 1 else ""
                rules = values[2] if len(values) > 2 else ""
                if location:
                    rows.append(pending_record("YIL", len(rows) + 1, "宜蘭縣", district_from_location(location), location, rules, source_name, context))
    return rows


def hualien_rows() -> list[dict[str, str]]:
    source_name = "官方 PDF：花蓮縣.pdf"
    document = fitz.open(Path("probe_downloads") / "花蓮縣.pdf")
    rows: list[dict[str, str]] = []
    context = ""
    for page in document:
        for table in page.find_tables().tables:
            for cells in table.extract():
                values = [clean(cell) for cell in cells]
                heading = values[0] if values else ""
                if any(label in heading for label in ("固定桿", "區間平均", "路口多功能")):
                    context = heading
                    continue
                if not values or not re.fullmatch(r"\d+", values[0]):
                    continue
                location = values[1] if len(values) > 1 else ""
                rules = values[2] if len(values) > 2 else ""
                if location:
                    rows.append(pending_record("HUA", len(rows) + 1, "花蓮縣", district_from_location(location), location, rules, source_name, context))
    return rows


def chiayi_city_pending_rows() -> list[dict[str, str]]:
    source_name = "官方 PDF：嘉義市.pdf"
    document = fitz.open(Path("probe_downloads") / "嘉義市.pdf")
    rows: list[dict[str, str]] = []
    for page_index, page in enumerate(document):
        # Page one is handled by the coordinate-bearing extractor.
        if page_index == 0:
            continue
        for table in page.find_tables().tables:
            for cells in table.extract():
                values = [clean(cell) for cell in cells]
                if not values or not re.fullmatch(r"\d+", values[0]):
                    continue
                location = values[1] if len(values) > 1 else ""
                rules = values[2] if len(values) > 2 else ""
                if location:
                    rows.append(pending_record("CYIP", len(rows) + 1, "嘉義市", "", location, rules, source_name, "科技執法"))
    return rows


def nantou_rows() -> list[dict[str, str]]:
    source_name = "南投縣政府警察局固定式科學儀器執法設備網站"
    base_url = "https://www.ncpd.gov.tw/sub/table/index.aspx?Parser=5,30,1147,737,,,,,,,{}"
    records: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for page in range(4):
        response = requests.get(base_url.format(page), headers={"User-Agent": "Miracle77TrafficLab/1.0"}, timeout=45)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")
        for item in soup.select("#div_content ul.list.text_le > li"):
            if "list_head" in item.get("class", []):
                continue
            cells = [clean(cell.get_text(" ", strip=True)) for cell in item.find_all("span", recursive=False)]
            if len(cells) < 3:
                continue
            location, police_unit, notes = cells[:3]
            key = (location, notes)
            if not location or key in seen:
                continue
            seen.add(key)
            records.append(pending_record("NTO", len(records) + 1, "南投縣", district_from_location(location), location, notes, source_name, police_unit))
    return records


def main() -> None:
    write_csv("hsinchu_county_data.csv", hsinchu_county_rows())
    write_csv("miaoli_data.csv", miaoli_rows())
    write_csv("keelung_data.csv", keelung_rows())
    write_csv("tainan_data.csv", tainan_rows())
    write_csv("yilan_data.csv", yilan_rows())
    write_csv("hualien_data.csv", hualien_rows())
    write_csv("chiayi_city_pending_data.csv", chiayi_city_pending_rows())
    write_csv("nantou_data.csv", nantou_rows())


if __name__ == "__main__":
    main()
