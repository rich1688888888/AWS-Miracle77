"""Preserve the newly identified official Lienchiang enforcement publication."""
import hashlib
import json
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen

import pymupdf

OUT = Path('probe_downloads/refresh_20261019')
PAGE = 'https://www.traffic.police.ntpc.gov.tw/fp-1084-119584-27.html'
PDF = 'https://www.traffic.police.ntpc.gov.tw/dl-33934-d2578c24-0d05-4b7d-b7f2-9bb9fd832e3e.html'


def main():
    OUT.mkdir(exist_ok=True)
    reports = []
    for name, url in [('lienchiang_announcement.html', PAGE), ('lienchiang_20240821.pdf', PDF)]:
        path = OUT/name
        if not path.exists():
            with urlopen(url, timeout=30) as response:
                body = response.read()
            if name.endswith('.pdf') and not body.startswith(b'%PDF'):
                raise RuntimeError('Official PDF endpoint did not return a PDF')
            path.write_bytes(body)
        reports.append(dict(path=str(path), url=url, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), retrieved_at=datetime.now().astimezone().isoformat(), accepted_for_import=False, rejection_reason='附件實際為屏東移動式測速公告，與頁面連江標示不符；不得作為連江點位來源。'))
    (OUT/'manifest.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2),encoding='utf-8')
    reader = pymupdf.open(OUT/'lienchiang_20240821.pdf')
    for number, page in enumerate(reader, 1):
        print(f'PAGE {number}\n{page.get_text()}', flush=True)
        if not page.get_text().strip():
            page.get_pixmap(matrix=pymupdf.Matrix(1.7,1.7)).save(OUT/f'lienchiang_page_{number}.png')


if __name__ == '__main__':
    main()
