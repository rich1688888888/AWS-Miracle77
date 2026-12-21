"""Record coordinate provenance for legacy Taipei and Taichung datasets."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path


FIELDS = [
    "id", "city", "district", "location", "type", "rules", "latitude", "longitude",
    "coordinate_status", "coordinate_source",
]


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def audit_taichung() -> None:
    path = Path("taichung_data.csv")
    with path.open(encoding="utf-8-sig", newline="") as source:
        source_rows = list(csv.DictReader(source))

    rows = []
    for index, row in enumerate(source_rows, start=1):
        rows.append({
            "id": f"TC_{index:03d}",
            "city": row["city"],
            "district": row["district"],
            "location": row["location"],
            "type": row["type"],
            "rules": row["rules"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "coordinate_status": "verified",
            "coordinate_source": "官方 PDF：台中市.pdf（原始表格經緯度欄）",
        })
    write_csv(path, rows)
    print(f"Updated taichung_data.csv: {len(rows)} official-coordinate records")


def reset_taipei() -> None:
    items = json.loads(Path("taipei_extracted.json").read_text(encoding="utf-8"))
    rows = []
    for item in items:
        rows.append({
            "id": item["id"],
            "city": item["city"],
            "district": item.get("district", ""),
            "location": item.get("location", ""),
            "type": item.get("type", "科技執法"),
            "rules": item.get("rules", ""),
            "latitude": "",
            "longitude": "",
            "coordinate_status": "pending",
            "coordinate_source": "官方 PDF：臺北市科技執法設置地點一覽表(以行政區分).pdf",
        })
    write_csv(Path("taipei_data.csv"), rows)
    print(f"Reset taipei_data.csv: {len(rows)} records pending official NLSC verification")


if __name__ == "__main__":
    audit_taichung()
    reset_taipei()
