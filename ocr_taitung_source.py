"""OCR the scanned official Taitung enforcement-location PDF into an audit file."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from rapidocr_onnxruntime import RapidOCR


SOURCE = Path("probe_downloads/台東縣_source.html")
OUTPUT_DIR = Path("tmp/ocr/taitung_pages")
OUTPUT = Path("taitung_ocr_raw.json")


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["pdftoppm", "-png", "-r", "180", str(SOURCE), str(OUTPUT_DIR / "page")],
        check=True,
    )

    engine = RapidOCR()
    pages = []
    for image in sorted(OUTPUT_DIR.glob("page-*.png")):
        result, elapsed = engine(str(image))
        lines = []
        for box, text, confidence in result or []:
            x_values = [point[0] for point in box]
            y_values = [point[1] for point in box]
            lines.append({
                "text": text,
                "confidence": round(float(confidence), 4),
                "x": round(sum(x_values) / len(x_values), 2),
                "y": round(sum(y_values) / len(y_values), 2),
                "box": box,
            })
        pages.append({"image": image.name, "elapsed": elapsed, "lines": lines})
        print(f"{image.name}: {len(lines)} OCR lines")

    OUTPUT.write_text(json.dumps(pages, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {OUTPUT} with {len(pages)} pages")


if __name__ == "__main__":
    main()
