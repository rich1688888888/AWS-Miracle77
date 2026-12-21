"""Normalize the Pingtung Police public enforcement-location announcement."""

from __future__ import annotations

import csv
import re

import requests
from bs4 import BeautifulSoup


URL = "https://www.pthg.gov.tw/policetraffic/cp.aspx?n=AF7270DA750D43DC&s=6B28FED0B0336030"
FIELDS = [
    "id", "city", "district", "location", "type", "rules", "latitude", "longitude",
    "coordinate_status", "coordinate_source",
]
DISTRICT_PATTERN = re.compile(r"([\u4e00-\u9fff]{2,3}(?:市|鎮|鄉|區))")
START_PATTERN = re.compile(r"^(\d{2})\s+(.+)$")
RULE_PATTERN = re.compile(r"\s+(違規停車|闖紅燈|超速|未依|車不停|一、)")


def clean(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def split_location_and_rules(value: str) -> tuple[str, str]:
    match = RULE_PATTERN.search(value)
    if match is None:
        return value, ""
    return value[:match.start()].strip(), value[match.start():].strip()


def main() -> None:
    response = requests.get(URL, headers={"User-Agent": "Miracle77TrafficLab/1.0"}, timeout=45)
    response.raise_for_status()
    soup = BeautifulSoup(response.content, "html.parser")
    needle = soup.find(string=lambda text: text and "屏東市火車站入口" in text)
    if needle is None:
        raise RuntimeError("Pingtung source list was not found")
    container = needle.find_parent("div")
    raw_lines = [clean(paragraph.get_text(" ", strip=True)) for paragraph in container.find_all("p", recursive=False)]

    entries: list[str] = []
    current = ""
    for line in raw_lines:
        if not line or line.startswith("編號"):
            continue
        if START_PATTERN.match(line):
            if current:
                entries.append(current)
            current = line
        elif current:
            current += " " + line
    if current:
        entries.append(current)

    records = []
    for entry in entries:
        match = START_PATTERN.match(entry)
        if match is None:
            continue
        source_id, payload = match.groups()
        location, rules = split_location_and_rules(payload)
        district_match = DISTRICT_PATTERN.search(location)
        records.append({
            "id": f"PTG_{int(source_id):03d}",
            "city": "屏東縣",
            "district": district_match.group(1) if district_match else "",
            "location": location,
            "type": "違規停車科技執法" if "違規停車" in rules else "科技執法",
            "rules": rules or "原始公告未提供獨立取締項目欄",
            "latitude": "",
            "longitude": "",
            "coordinate_status": "pending",
            "coordinate_source": "屏東縣政府警察局科技執法設備公告",
        })

    with open("pingtung_data.csv", "w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    print(f"Created pingtung_data.csv: {len(records)} pending official-source records")


if __name__ == "__main__":
    main()
