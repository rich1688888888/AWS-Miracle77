import base64,hashlib,io,json,unittest
from datetime import datetime,timezone
from unittest.mock import MagicMock,patch
import monthly_update as m
from official_source_fetch import SOURCES
class RelayTests(unittest.TestCase):
 def run_relay(self,**changes):
  body=b'location,latitude\nRoad,23\n';r={'source_url':SOURCES['chiayi_county_tech'],'checked_at':datetime.now(timezone.utc).isoformat(),'sha256':hashlib.sha256(body).hexdigest(),'body':base64.b64encode(body).decode()};r.update(changes);response=MagicMock();response.__enter__.return_value=response;response.read.return_value=json.dumps(r).encode()
  with patch.object(m,'urlopen',side_effect=[OSError('blocked'),response]):return m.download(SOURCES['chiayi_county_tech'])
 def test_registered_fallback_verifies_body(self):self.assertTrue(self.run_relay().startswith(b'location'))
 def test_bad_checksum_rejected(self):
  with self.assertRaises(ValueError):self.run_relay(sha256='wrong')
 def test_wrong_source_rejected(self):
  with self.assertRaises(ValueError):self.run_relay(source_url='https://example.gov.tw/other.csv')
 def test_stale_rejected(self):
  with self.assertRaises(ValueError):self.run_relay(checked_at='2020-01-01T00:00:00+00:00')
 def test_unregistered_url_has_no_relay(self):
  with patch.object(m,'urlopen',side_effect=OSError('offline')) as download:
   with self.assertRaises(OSError):m.download('https://example.gov.tw/data.csv')
   self.assertEqual(download.call_count,1)
if __name__=='__main__':unittest.main()
