"""Build verified records from Kaohsiung Police's published coordinate table."""

from __future__ import annotations

import csv
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup


SOURCE_URL = "https://kcpd.kcg.gov.tw/cp.aspx?n=693052840FE00C08&s=B0B96DBA196D0171"
FIELDS = [
    "id", "city", "district", "location", "type", "rules", "latitude", "longitude",
    "coordinate_status", "coordinate_source",
]


def district(location: str) -> str:
    match = re.search(r"([\u4e00-\u9fff]{2,3}區)", location)
    return match.group(1) if match else ""


def main() -> None:
    response = requests.get(SOURCE_URL, headers={"User-Agent": "Miracle77TrafficLab/1.0"}, timeout=45)
    response.raise_for_status()
    soup = BeautifulSoup(response.content, "html.parser")

    # The final table is the public road-intersection enforcement table.
    table = soup.find_all("table")[-1]
    records = []
    for cells in table.find_all("tr"):
        values = [cell.get_text(" ", strip=True) for cell in cells.find_all(["th", "td"], recursive=False)]
        if len(values) < 6 or not values[0].isdigit():
            continue
        try:
            latitude = float(values[4])
            longitude = float(values[5])
        except ValueError:
            continue
        if not (21 <= latitude <= 24 and 119 <= longitude <= 122):
            continue
        location = values[1]
        records.append({
            "id": f"KHH_{len(records) + 1:03d}",
            "city": "高雄市",
            "district": district(location),
            "location": location,
            "type": "路口科技執法",
            "rules": values[2],
            "latitude": f"{latitude:.7f}",
            "longitude": f"{longitude:.7f}",
            "coordinate_status": "verified",
            "coordinate_source": "高雄市政府警察局違規照相地點公開表",
        })

    with Path("kaohsiung_data.csv").open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    print(f"Created kaohsiung_data.csv: {len(records)} verified official-coordinate records")


if __name__ == "__main__":
    main()
