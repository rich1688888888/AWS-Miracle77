import hashlib,json,time,unittest
from datetime import timedelta
from unittest.mock import Mock,patch
import insights_api as api
from auth_common import ADMIN_USERS,Unauthorized,require_admin,safe_user

class InsightsTests(unittest.TestCase):
    def test_only_four_accounts_can_read_without_activation(self):
        for username in ADMIN_USERS:
            user=dict(username=username,kind='student',admin=True,credential_version=1)
            require_admin(user)
            self.assertTrue(safe_user({**user,'vip':True})['admin'])
        with self.assertRaises(Unauthorized):require_admin(None)
        with self.assertRaises(PermissionError):require_admin(dict(username='jdwang',kind='teacher_demo',admin=True,credential_version=3))
        with self.assertRaises(PermissionError):require_admin(dict(username='999999999',kind='student',admin=True,credential_version=2))
    def test_activity_requires_consent_and_drops_unapproved_fields(self):
        table=Mock();accounts=Mock()
        with self.assertRaises(ValueError):api.activity({'page':'map.html','consent':False},None,accounts,table)
        table.put_item.assert_not_called()
        with self.assertRaises(ValueError):api.activity({'page':'https://elsewhere.invalid','consent':True},None,accounts,table)
        with patch('auth_api.consume'):
            api.activity(dict(page='map.html',consent=True,password='secret',search='private',position=[1,2]),{'username':'123456789'},accounts,table)
        item=table.put_item.call_args.kwargs['Item']
        self.assertEqual('123456789',item['actor'])
        self.assertFalse({'password','search','position'}&set(item))
        self.assertAlmostEqual(time.time()+30*86400,item['expires_at'],delta=5)
    def test_feedback_anonymity_and_validation(self):
        table=Mock();accounts=Mock();user={'username':'123456789'}
        payload=dict(score=5,feature='map',comment='<script>test</script>',anonymous=True,actor='forged')
        with self.assertRaises(Unauthorized):api.feedback(payload,None,accounts,table)
        with patch('auth_api.consume'):
            api.feedback(payload,user,accounts,table)
        item=table.put_item.call_args.kwargs['Item']
        self.assertEqual('',item['actor']);self.assertTrue(item['anonymous'])
        self.assertEqual('<script>test</script>',item['comment'])
        with self.assertRaises(ValueError):api.feedback({**payload,'score':True},user,accounts,table)
        with self.assertRaises(ValueError):api.feedback({**payload,'comment':'x'*1001},user,accounts,table)
    def test_admin_listing_is_bounded_and_excludes_private_storage_fields(self):
        table=Mock();table.query.return_value={'Items':[dict(created_at='now',actor='student',page='map.html',pk='private',sk='private',expires_at=9999999999)]}
        user=dict(username=next(iter(ADMIN_USERS)),kind='student',admin=True,credential_version=2,admin_activated=True)
        result=api.records({},user,table)
        self.assertEqual({'created_at','actor','page'},set(result['rows'][0]))
        self.assertEqual(50,table.query.call_args.kwargs['Limit'])
        self.assertIn('FilterExpression',table.query.call_args.kwargs)
        old=(api.today()-timedelta(days=31)).isoformat()
        with self.assertRaises(ValueError):api.records({'date':old},user,table)
    def test_non_admin_rejected_before_table_access(self):
        with patch('insights_api.boto3.resource') as resource:
            with self.assertRaises(PermissionError):api.handle('admin/records','GET',{}, {},dict(username='jdwang',kind='teacher_demo'),Mock())
            resource.assert_not_called()

if __name__=='__main__':unittest.main()
