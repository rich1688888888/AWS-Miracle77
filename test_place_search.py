import json
import unittest
from unittest.mock import Mock,patch
from botocore.exceptions import ClientError
import place_search as search
import trip_api as api


def feature(name='麥當勞',country='TW',coords=None):
    return dict(properties=dict(name=name,countrycode=country,city='臺中市',district='神岡區',street='中山路',osm_id=4602128441),
                geometry=dict(type='Point',coordinates=coords or [120.6858229,24.2465116]))


class PlaceSearchTests(unittest.TestCase):
    def test_unrelated_district_landmarks_are_not_offered_as_the_requested_shop(self):
        with patch.object(api,'quota'),patch.object(search,'search',return_value=[dict(label='麥當勞｜臺中市神岡區中山路',position=[120.68,24.24])]),\
             patch.object(api.geocode_nlsc,'nlsc_query',return_value={}),\
             patch.object(api.geocode_nlsc,'result_candidates',return_value=[{'CONTENT':'全家神岡大漢店'}]),\
             patch.object(api.geocode_nlsc,'valid_location',return_value=(24.25,120.69)):
            result=api.places(dict(text='神岡麥當勞'))
            self.assertEqual(1,len(result['results']))
            self.assertIn('麥當勞',result['results'][0]['label'])

    def test_compact_district_and_business_names_are_separated(self):
        self.assertEqual('神岡 麥當勞',search.query_text('神岡麥當勞'))
        self.assertEqual('臺中市 神岡區 麥當勞',search.query_text('台中市神岡區麥當勞'))
        self.assertEqual('中山路1號',search.query_text('中山路1號'))

    def test_results_have_branch_address_and_exclude_foreign_invalid_points(self):
        rows=search.parse_features(dict(features=[feature(),feature(country='US'),feature(coords=[120,float('nan')]),feature()]))
        self.assertEqual(1,len(rows))
        self.assertEqual('麥當勞｜臺中市神岡區中山路',rows[0]['label'])
        self.assertEqual([120.6858229,24.2465116],rows[0]['position'])

    def test_repeated_search_uses_persistent_cache_without_outbound_request(self):
        table=Mock();table.get_item.return_value=dict(Item=dict(expires_at=9999999999,results_json=json.dumps([dict(label='cached',position=[121,24])])))
        with patch.object(search.boto3,'resource') as resource,patch.object(search,'urlopen') as external:
            resource.return_value.Table.return_value=table
            self.assertEqual('cached',search.search('神岡麥當勞')[0]['label'])
            external.assert_not_called();table.update_item.assert_not_called()

    def test_global_rate_lock_prevents_second_outbound_search(self):
        table=Mock();table.get_item.return_value={}
        table.update_item.side_effect=ClientError({'Error':{'Code':'ConditionalCheckFailedException'}},'UpdateItem')
        with patch.object(search.boto3,'resource') as resource,patch.object(search,'urlopen') as external:
            resource.return_value.Table.return_value=table
            with self.assertRaises(OverflowError):search.search('神岡麥當勞')
            external.assert_not_called()

    def test_business_service_failure_preserves_address_results_and_warning(self):
        with patch.object(api,'quota'),patch.object(search,'search',side_effect=OSError('offline')),\
             patch.object(api.geocode_nlsc,'nlsc_query',return_value={}),\
             patch.object(api.geocode_nlsc,'result_candidates',return_value=[{'CONTENT':'臺中市中山路1號'}]),\
             patch.object(api.geocode_nlsc,'valid_location',return_value=(24,121)):
            result=api.places(dict(text='臺中市中山路1號'))
            self.assertEqual('國土測繪中心',result['results'][0]['source'])
            self.assertTrue(result['warnings'])
