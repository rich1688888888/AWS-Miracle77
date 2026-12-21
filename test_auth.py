import io,json,secrets,unittest
from unittest.mock import Mock,patch
import auth_api,auth_common,trip_api
from auth_common import Unauthorized,current_user,session_key,require_vip

class AuthTests(unittest.TestCase):
    def test_password_is_salted_and_verified(self):
        salt1=secrets.token_hex(16);salt2=secrets.token_hex(16)
        one=auth_api.password_hash('student-password',salt1,1000)
        two=auth_api.password_hash('student-password',salt2,1000)
        self.assertNotEqual(one,two)
        user=dict(salt=salt1,password_hash=one,iterations=1000)
        self.assertTrue(auth_api.verify_password('student-password',user))
        self.assertFalse(auth_api.verify_password('wrong',user))
        self.assertEqual(600000,auth_api.ITERATIONS)
    def test_session_expires_and_password_change_revokes_it(self):
        token=secrets.token_urlsafe(32);event={'headers':{'Authorization':'Bearer '+token}}
        table=Mock();session=dict(username='123456789',expires_at=200,credential_version=1)
        user=dict(username='123456789',enabled=True,credential_version=1,vip=False)
        table.get_item.side_effect=[{'Item':session},{'Item':user}]
        self.assertEqual(user,current_user(event,table,now=100))
        self.assertNotIn(token,session_key(token))
        table.get_item.side_effect=[{'Item':session}]
        with self.assertRaises(Unauthorized):current_user(event,table,now=201)
        table.get_item.side_effect=[{'Item':session},{'Item':{**user,'credential_version':2}}]
        with self.assertRaises(Unauthorized):current_user(event,table,now=100)
    def test_unknown_session_and_forged_roles_are_rejected(self):
        table=Mock();table.get_item.return_value={}
        with self.assertRaises(Unauthorized):current_user({'headers':{'authorization':'Bearer '+secrets.token_urlsafe(32)}},table,now=100)
        with patch('auth_common.current_user',return_value={'vip':False}):
            with self.assertRaises(PermissionError):require_vip({'vip':True})
    def test_teacher_cannot_change_public_demo_password(self):
        with self.assertRaises(PermissionError):auth_api.change_password(Mock(),{'kind':'teacher_demo'},{},{})
    def test_login_stores_only_session_digest_and_failure_limit_applies(self):
        salt=secrets.token_hex(16);username='123456789';password=username
        user=dict(pk='user#'+username,username=username,salt=salt,password_hash=auth_api.password_hash(password,salt,1000),iterations=1000,credential_version=1,enabled=True,vip=False,kind='student')
        table=Mock();table.get_item.side_effect=[{},dict(Item=user)]
        with patch.dict('os.environ',{'AUTH_RATE_SALT':'private-test-salt'}):result=auth_api.login(table,dict(username=username,password=password),{})
        stored=table.put_item.call_args.kwargs['Item']
        self.assertEqual(session_key(result['token']),stored['pk'])
        self.assertNotIn('token',stored);self.assertNotIn('password',stored)
        self.assertEqual({'username','kind','vip','admin','needs_password_change','admin_activated'},set(result['user']))
        table=Mock();table.get_item.return_value={'Item':{'attempts':5}}
        with patch.dict('os.environ',{'AUTH_RATE_SALT':'private-test-salt'}):
            with self.assertRaises(OverflowError):auth_api.login(table,dict(username=username,password=password),{})
    def test_student_can_change_password_and_revoke_existing_sessions(self):
        salt=secrets.token_hex(16);old='previous-password'
        user=dict(pk='user#123456789',username='123456789',kind='student',salt=salt,password_hash=auth_api.password_hash(old,salt,1000),iterations=1000,credential_version=1)
        token=secrets.token_urlsafe(32);table=Mock()
        auth_api.change_password(table,user,dict(old_password=old,new_password='new-password-123'),{'headers':{'authorization':'Bearer '+token}})
        values=table.update_item.call_args.kwargs['ExpressionAttributeValues']
        self.assertEqual(2,values[':next'])
        self.assertTrue(auth_api.verify_password('new-password-123',dict(salt=values[':salt'],password_hash=values[':hash'],iterations=values[':rounds'])))
        table.delete_item.assert_called_once_with(Key={'pk':session_key(token)})
    def test_points_are_filtered_by_server_record(self):
        rows=[{'type':'固定式測速照相','dataset_version':'a'*64},{'type':'路口多功能科技執法','dataset_version':'a'*64}]
        raw=json.dumps(rows).encode();session=Mock();session.client.return_value.get_object.side_effect=lambda **_:dict(Body=io.BytesIO(raw))
        from operations import digest
        marker=dict(snapshot_key='data-snapshots/a.json',snapshot_sha256=digest(raw),dataset_version='a'*64,row_count=2)
        with patch('auth_api.boto3.Session',return_value=session),patch('operations.marker',return_value=marker):
            self.assertEqual(1,len(auth_api.points(None)))
            self.assertEqual(1,len(auth_api.points({'vip':False})))
            self.assertEqual(2,len(auth_api.points({'vip':True})))
    def test_trip_vip_bypass_is_rejected_before_work(self):
        event=dict(rawPath='/nearby',requestContext={'http':{'method':'POST'}},body=json.dumps({'position':[120.67,24.14],'include_speed':True}))
        with patch('trip_api.require_vip',side_effect=Unauthorized('Login required')),patch('trip_api.nearby') as nearby:
            self.assertEqual(401,trip_api.lambda_handler(event,None)['statusCode']);nearby.assert_not_called()
        with patch('trip_api.require_vip',side_effect=PermissionError('No VIP')):
            self.assertEqual(403,trip_api.lambda_handler(event,None)['statusCode'])

if __name__=='__main__':unittest.main()
