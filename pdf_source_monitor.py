"""Detect changes and extract official PDF text without publishing guessed locations."""
import hashlib
import io
import json
from pathlib import Path
from pypdf import PdfReader
from botocore.exceptions import ClientError


def check(s3):
    from monthly_update import download
    registry=json.loads(Path(__file__).with_name('pdf_sources.json').read_text(encoding='utf-8'))
    reports=[]
    for source in registry:
        report=dict(city=source['city'],url=source['url'])
        try:
            body=download(source['url'])
            if not body.startswith(b'%PDF'):raise ValueError('Official attachment no longer returns PDF')
            checksum=hashlib.sha256(body).hexdigest()
            key=f'source-review/pdf/{checksum}'
            changed=checksum!=source['reviewed_sha256']
            if changed:
                try:
                    s3.head_object(Bucket='miracle77-web',Key=key+'.json')
                except ClientError as error:
                    if error.response['Error']['Code'] not in ('404','NoSuchKey','NotFound'):raise
                    reader=PdfReader(io.BytesIO(body))
                    if len(reader.pages)>40:raise ValueError('PDF exceeds reviewed page limit')
                    text='\n'.join(page.extract_text() or '' for page in reader.pages)
                    review=dict(**source,sha256=checksum,pages=len(reader.pages),text=text,
                                status='text_extracted_requires_validation' if text.strip() else 'scanned_pdf_requires_ocr',
                                auto_published=False)
                    s3.put_object(Bucket='miracle77-web',Key=key+'.pdf',Body=body,ContentType='application/pdf')
                    s3.put_object(Bucket='miracle77-web',Key=key+'.json',Body=json.dumps(review,ensure_ascii=False).encode(),ContentType='application/json')
            report.update(sha256=checksum,result='changed_requires_validation' if changed else 'unchanged_reviewed')
        except Exception as error:
            report.update(result='source_unavailable',error=str(error))
        reports.append(report)
    return reports
