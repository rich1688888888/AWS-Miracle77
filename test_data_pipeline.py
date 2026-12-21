import contextlib
import importlib
import io
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import dataset_upload as upload
from rebuild_datasets import coordinate, load_csv, new_taipei_latest_rows, place_key


class FakeTable:
    def __init__(self, mismatch=False):
        self.items={'old':dict(id='old',dataset_version='old')}
        self.mismatch=mismatch
        self.published=False
    def scan(self,**kwargs):
        records=list(self.items.values())
        if self.mismatch and kwargs.get('ConsistentRead'):
            records=[]
        return dict(Items=records)
    def batch_writer(self,**kwargs):
        return self
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def put_item(self,Item):
        self.items[Item['id']]=Item
        if Item['id']==upload.CURRENT_ID:self.published=True


class PipelineTests(unittest.TestCase):
    def test_matching_ignores_speed_note_but_preserves_location_and_direction(self):
        row = dict(city='宜蘭縣', district='宜蘭市', location='宜蘭市台9線78k中山路五段南下,速限60公里')
        official = dict(city='宜蘭縣', district='宜蘭市', location='台9線78k中山路五段南下')
        self.assertEqual(place_key(row), place_key(official))
        official['location'] = '台9線78k中山路五段北上'
        self.assertNotEqual(place_key(row), place_key(official))

    def test_ntpc_all_source_sections_keep_distinct_ids(self):
        rows=new_taipei_latest_rows()
        self.assertEqual(363,len(rows))
        self.assertEqual(len(rows),len({r['id'] for r in rows}))
        planned=[r for r in rows if r['district']=='汐止區' and '中正路' in r['location'] and '禮門街' in r['location']]
        self.assertTrue(planned)
        self.assertTrue(all(r['operational_status']=='planned' for r in planned))
    def test_current_snapshot_is_valid(self):
        records,version,size=upload.prepare_records()
        self.assertGreater(len(records),1946)
        self.assertEqual(len(records),len({r['id'] for r in records}))
        self.assertEqual(22,len({r['city'] for r in records if r['city']!='國道及其他道路'}))
        self.assertLess(size,5_500_000)
        self.assertTrue(all('latitude' not in r and 'longitude' not in r for r in records if r['coordinate_status']!='verified'))
        lienchiang=[r for r in records if r['city']=='連江縣']
        self.assertEqual(4,sum(r['operational_status']=='planned' for r in lienchiang))
        active=[r for r in lienchiang if r['operational_status']=='source_listed']
        self.assertEqual(1,len(active))
        self.assertEqual('LJC_TECH_FUAO_001',active[0]['logical_id'])
        self.assertNotIn('latitude',active[0])

    def test_legacy_wrong_house_number_not_accepted_as_nlsc_verified(self):
        records,_,_=upload.prepare_records()
        by_id={r.get('logical_id',r['id']):r for r in records}
        for ident in ('NTP_010','NTP_050','NTP_091','NTP_158','NTP_186'):
            r=by_id.get(ident)
            if r and r['coordinate_source']=='NLSC MapSearch/QuerySearch':
                self.assertNotEqual('verified',r['coordinate_status'])

    def test_chiayi_rules_are_not_police_branch_names(self):
        rows=load_csv(Path(__file__).parent/'chiayi_county_data.csv')
        self.assertTrue(all('分局' not in r['rules'] for r in rows))

    def test_non_finite_or_swapped_coordinates_rejected(self):
        self.assertIsNone(coordinate('nan','121'))
        self.assertIsNone(coordinate('121','25'))
        self.assertIsNotNone(coordinate('25','121'))

    def test_upload_marker_only_after_exact_readback(self):
        records=[dict(id='a',city='台北市',coordinate_status='pending',dataset_version='new')]
        for mismatch in (False,True):
            table=FakeTable(mismatch)
            stored={}
            def put_snapshot(**kwargs): stored['body']=kwargs['Body']
            s3=types.SimpleNamespace(put_object=put_snapshot,get_object=lambda **k:dict(Body=io.BytesIO(stored['body'])))
            fake=types.SimpleNamespace(resource=lambda *a,**k:types.SimpleNamespace(Table=lambda name:table),client=lambda *a,**k:s3)
            with tempfile.TemporaryDirectory() as directory, patch.object(upload,'ROOT',Path(directory)), patch.object(upload,'prepare_records',return_value=(records,'new',100)), patch.dict(os.environ,dict(AWS_ACCESS_KEY_ID='test',AWS_SECRET_ACCESS_KEY='test',AWS_SESSION_TOKEN='test')), patch.dict('sys.modules',{'boto3':fake}), contextlib.redirect_stdout(io.StringIO()):
                if mismatch:
                    with self.assertRaises(RuntimeError):upload.run_upload(apply=True)
                    self.assertFalse(table.published)
                else:
                    upload.run_upload(apply=True)
                    self.assertTrue(table.published)
                    self.assertIn('old',table.items)  # No deletion of existing cloud data.
                    self.assertEqual('data-snapshots/new.json',table.items[upload.CURRENT_ID]['snapshot_key'])

    def test_snapshot_corruption_stops_publication(self):
        s3=types.SimpleNamespace(put_object=lambda **k:None,get_object=lambda **k:dict(Body=io.BytesIO(b'corrupt')))
        with self.assertRaises(RuntimeError):
            upload.publish_snapshot(s3,[], 'new')

    def test_lambda_snapshot_uses_marker_and_cache_without_scanning(self):
        import hashlib
        import lambda_clean
        body=json.dumps([dict(id='a',dataset_version='new')]).encode()
        marker=dict(dataset_version='new',row_count=1,snapshot_bucket='miracle77-web',snapshot_key='data-snapshots/new.json',snapshot_sha256=hashlib.sha256(body).hexdigest())
        table=types.SimpleNamespace(get_item=lambda **k:dict(Item=marker),scan=lambda **k:self.fail('Snapshot path must not scan DynamoDB'))
        calls=[]
        def get_object(**kwargs):
            calls.append(kwargs)
            return dict(Body=io.BytesIO(body))
        with patch.object(lambda_clean,'_snapshot_cache',None), patch.object(lambda_clean.boto3,'resource',return_value=types.SimpleNamespace(Table=lambda n:table)), patch.object(lambda_clean.boto3,'client',return_value=types.SimpleNamespace(get_object=get_object)):
            self.assertEqual(200,lambda_clean.lambda_handler({},None)['statusCode'])
            self.assertEqual(200,lambda_clean.lambda_handler({},None)['statusCode'])
            self.assertEqual(1,len(calls))
            import gzip, base64
            compressed=lambda_clean.lambda_handler({'headers':{'accept-encoding':'gzip, deflate, br'}},None)
            self.assertTrue(compressed['isBase64Encoded'])
            self.assertEqual(body,gzip.decompress(base64.b64decode(compressed['body'])))
            marker['snapshot_sha256']='bad-checksum'
            self.assertEqual(500,lambda_clean.lambda_handler({},None)['statusCode'])

    def test_lambda_filters_retired_rows_and_follows_pagination(self):
        import lambda_clean
        table=types.SimpleNamespace(get_item=lambda **k:dict(Item=dict(dataset_version='new')))
        pages=iter([dict(Items=[dict(id='old',dataset_version='old'),dict(id='new#a',logical_id='a',dataset_version='new')],LastEvaluatedKey={'id':'new#a'}),dict(Items=[dict(id=upload.CURRENT_ID,dataset_version='new'),dict(id='new#b',logical_id='b',dataset_version='new')])])
        table.scan=lambda **k:next(pages)
        with patch.object(lambda_clean.boto3,'resource',return_value=types.SimpleNamespace(Table=lambda n:table)):
            response=lambda_clean.lambda_handler({},None)
        self.assertEqual(200,response['statusCode'])
        self.assertEqual(['a','b'],[r['id'] for r in json.loads(response['body'])])

    def test_first_upload_does_not_expose_incomplete_generation(self):
        import lambda_clean
        table=types.SimpleNamespace(get_item=lambda **k:{},scan=lambda **k:dict(Items=[dict(id='legacy'),dict(id='new#a',logical_id='a',dataset_version='new')]))
        with patch.object(lambda_clean.boto3,'resource',return_value=types.SimpleNamespace(Table=lambda n:table)):
            response=lambda_clean.lambda_handler({},None)
        self.assertEqual(['legacy'],[r['id'] for r in json.loads(response['body'])])


if __name__=='__main__':unittest.main()
