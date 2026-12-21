import hashlib
import io
import json
import unittest
import tempfile
from pathlib import Path
from datetime import datetime,timezone,timedelta
from unittest.mock import Mock, patch

import monthly_update as update
import rebuild_datasets as rebuild


class MonthlyUpdateTests(unittest.TestCase):
    def test_repeated_official_identity_does_not_append_duplicate_at_shared_location(self):
        first=rebuild.make_record(id='official-a',city='屏東縣',district='屏東市',location='中山路口',type='科技執法',rules='科技執法',latitude='22.67',longitude='120.49',coordinate_status='verified',coordinate_source='official',data_source='official')
        second=dict(first,id='official-b')
        rows=[first,second];log=[]
        rebuild.merge(rows,[dict(first,rules='闖紅燈')],log)
        self.assertEqual(len(rows),2)
        self.assertEqual(first['rules'],'闖紅燈')
        self.assertEqual(second['rules'],'科技執法')

    def test_only_fresh_checksum_verified_mirror_bypasses_official_download(self):
        body=b'location,latitude\nRoad,23\n'
        source=dict(key='example',sha256='baseline',baseline_rows=1,fields=['location','latitude'],page_url='https://example.gov.tw/data',download_url='https://example.gov.tw/data.csv')
        s3=Mock()
        for age,checksum,accepted in [(1,hashlib.sha256(body).hexdigest(),True),(73,hashlib.sha256(body).hexdigest(),False),(1,'wrong',False)]:
            mirror=dict(checked_at=(datetime.now(timezone.utc)-timedelta(hours=age)).isoformat(),url=source['download_url'],sha256=checksum,normalized_records_unchanged=True)
            def get(**kw):return {'Body':io.BytesIO(json.dumps(mirror).encode() if kw['Key'].endswith('.json') else body)}
            s3.get_object.side_effect=get
            with tempfile.TemporaryDirectory() as folder:
                registry=Path(folder)/'registry.json';registry.write_text(json.dumps([source]))
                with patch.object(update,'REGISTRY',registry),patch.object(update,'download',side_effect=ValueError('offline')) as download:
                    collected,reports=update.collect_sources(Path(folder),s3)
                    self.assertEqual(bool(collected),accepted)
                    if accepted:download.assert_not_called();self.assertEqual(reports[0]['retrieval_mode'],'verified_host_recheck')
                    else:self.assertIn('error',reports[0]);download.assert_called()

    def run_update(self, sources, reports, incoming):
        original = rebuild.make_record(id='old', city='台東縣', district='台東市',
            location='中山路1號', type='固定式測速照相', rules='超速',
            latitude='22.75', longitude='121.15', coordinate_status='verified',
            coordinate_source='official', data_source='official')
        body = json.dumps([original]).encode()
        marker = dict(dataset_version='previous', snapshot_key='previous.json',
                      snapshot_sha256=hashlib.sha256(body).hexdigest())
        s3, table = Mock(), Mock()
        s3.exceptions.NoSuchKey = KeyError
        def get_object(**kwargs):
            if kwargs['Key'] == 'update-status/accepted-sources.json':
                raise KeyError('not yet created')
            return {'Body': io.BytesIO(body)}
        s3.get_object.side_effect = get_object
        table.get_item.return_value = {'Item': marker}
        resource = Mock()
        resource.Table.return_value = table
        with patch.object(update.boto3, 'client', return_value=s3), \
             patch.object(update.boto3, 'resource', return_value=resource), \
             patch.object(update, 'collect_sources', return_value=(sources, reports)), \
             patch.object(rebuild, 'official_rows', return_value=(incoming, [])), \
             patch.object(update, 'publish') as publish, \
             patch('ticket_stats.refresh', return_value={'rows': []}), \
             patch.dict('sys.modules', {'pdf_source_monitor': Mock(check=Mock(return_value=[]))}), \
             patch.object(update.socket, 'getaddrinfo'), \
             patch('public_snapshot.publish', return_value={'row_count': 0}):
            report = update.lambda_handler({}, None)
            return report, publish

    def test_changed_source_adds_verified_point_and_publishes(self):
        source = dict(key='npa_speed', sha256='new', baseline_sha256='old')
        row = rebuild.make_record(id='new', city='台東縣', district='台東市',
            location='中山路2號', type='固定式測速照相', rules='超速',
            latitude='22.76', longitude='121.16', coordinate_status='verified',
            coordinate_source='official', data_source='official')
        report, publish = self.run_update([source], [dict(key='npa_speed', sha256='new')], [row])
        self.assertEqual('published', report['result'])
        self.assertEqual(2, len(publish.call_args.args[0]))

    def test_national_source_failure_does_not_publish(self):
        report, publish = self.run_update([], [dict(key='npa_speed', error='network error')], [])
        self.assertEqual('source_review_required', report['result'])
        publish.assert_not_called()


if __name__ == '__main__':
    unittest.main()
