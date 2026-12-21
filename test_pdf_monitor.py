import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from botocore.exceptions import ClientError

sys.path.insert(0,str(Path(__file__).resolve().parent/'deploy/pdf-deps'))
import pdf_source_monitor as monitor
import monthly_update


class PdfMonitorTests(unittest.TestCase):
    def run_check(self,body,checksum):
        registry=[dict(city='花蓮縣',url='https://ws.hl.gov.tw/example.pdf',reviewed_sha256=checksum)]
        s3=Mock()
        s3.head_object.side_effect=ClientError({'Error':{'Code':'404'}},'HeadObject')
        with patch.object(monitor,'Path') as path,patch.object(monthly_update,'download',return_value=body):
            path.return_value.with_name.return_value.read_text.return_value=json.dumps(registry)
            result=monitor.check(s3)
        return result,s3

    def test_changed_pdf_text_is_preserved_without_publishing_points(self):
        body=Path('probe_downloads/花蓮縣.pdf').read_bytes()
        result,s3=self.run_check(body,'old')
        self.assertEqual('changed_requires_validation',result[0]['result'])
        writes=s3.put_object.call_args_list
        self.assertEqual(2,len(writes))
        review=json.loads(writes[1].kwargs['Body'])
        self.assertFalse(review['auto_published'])
        self.assertIn('花蓮',review['text'])
        self.assertTrue(all(c.kwargs['Key'].startswith('source-review/pdf/') for c in writes))

    def test_reviewed_unchanged_pdf_is_not_imported_twice(self):
        body=Path('probe_downloads/花蓮縣.pdf').read_bytes()
        result,s3=self.run_check(body,hashlib.sha256(body).hexdigest())
        self.assertEqual('unchanged_reviewed',result[0]['result'])
        s3.put_object.assert_not_called()

    def test_html_error_page_is_not_treated_as_pdf(self):
        result,s3=self.run_check(b'<html>unavailable</html>','old')
        self.assertEqual('source_unavailable',result[0]['result'])
        s3.put_object.assert_not_called()
