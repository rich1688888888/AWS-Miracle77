import io
import json
import unittest
from unittest.mock import Mock

import dataset_upload
import public_snapshot


class PublicSnapshotTests(unittest.TestCase):
    def test_core_preserves_all_free_records_and_excludes_vip(self):
        records, version, _ = dataset_upload.prepare_records()
        snapshot = public_snapshot.build(records, version)
        expected = [r for r in records if not public_snapshot.is_speed(r)]
        self.assertEqual(len(expected), snapshot['row_count'])
        self.assertEqual({r['logical_id'] for r in expected}, {r['id'] for r in snapshot['rows']})
        self.assertEqual(22, len({r['city'] for r in snapshot['rows'] if r['city'] != '國道及其他道路'}))
        self.assertTrue(all(not public_snapshot.is_speed(r) for r in snapshot['rows']))
        with self.assertRaises(ValueError):
            public_snapshot.build(records, 'wrong-version')

    def test_publication_verifies_readback_and_omits_private_fields(self):
        row = dict(id='v#a', logical_id='a', dataset_version='v', type='科技執法', password='private')
        s3 = Mock()
        stored = {}
        s3.put_object.side_effect = lambda **kw: stored.update(body=kw['Body'])
        s3.get_object.side_effect = lambda **kw: dict(Body=io.BytesIO(stored['body']))
        result = public_snapshot.publish(s3, [row], 'v')
        self.assertNotIn('password', result['rows'][0])
        self.assertEqual(result, json.loads(stored['body']))
        s3.get_object.side_effect = lambda **kw: dict(Body=io.BytesIO(b'wrong'))
        with self.assertRaises(RuntimeError):
            public_snapshot.publish(s3, [row], 'v')


if __name__ == '__main__':
    unittest.main()
