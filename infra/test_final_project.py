import importlib.util
import io
import hashlib
import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import yaml
from botocore.exceptions import ClientError

ROOT = Path(__file__).parent
spec = importlib.util.spec_from_file_location('final_project', ROOT/'runtime/final_project.py')
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def aws_error(code):
    return ClientError({'Error': {'Code': code, 'Message': 'internal configuration'}}, 'Test')


class FinalProjectTests(unittest.TestCase):
    def test_private_fields_not_in_transaction(self):
        with patch.object(app,'read_json',side_effect=ValueError('private')), patch('builtins.print') as log:
            result=app.http_handler({'httpMethod':'GET','path':'/status','body':'private',
                                     'headers':{'Authorization':'private'}},Mock(aws_request_id='test-trace'))
        record=json.loads(log.call_args.args[0])
        self.assertEqual(set(record),{'event','route','code','trace','elapsed_ms'})
        self.assertEqual(record['code'],503)
        self.assertEqual(record['trace'],result['headers']['X-Miracle-Trace'])
        self.assertNotIn('private',str(record))

    def test_monitor_scope(self):
        resources=json.loads((ROOT/'template.yaml').read_text())['Resources']
        alarm=resources['ApiServerErrorAlarm']['Properties']
        self.assertEqual((alarm['Period'],alarm['Threshold'],alarm['MetricName']),(300,3,'5XXError'))
        self.assertEqual(alarm['AlarmActions'],[{'Ref':'AlertTopicArn'}])
        widgets=json.loads(resources['ApiDashboard']['Properties']['DashboardBody'])['widgets']
        self.assertIn('api_request',widgets[-1]['properties']['query'])

    def test_public_status_contains_metadata_only(self):
        snapshot = {'dataset_version':'v1','row_count':1,'rows':[{'private':'never return'}]}
        with patch.object(app, 'read_json', return_value=snapshot):
            result = app.http_handler({'httpMethod':'GET','path':'/status'}, None)
        self.assertEqual(result['statusCode'], 200)
        self.assertNotIn('rows', json.loads(result['body']))
        self.assertNotIn('private', result['body'])

    def test_source_status_does_not_leak_upstream_errors(self):
        report={'sources':[{'key':'official','error':'secret configuration'}]}
        with patch.object(app,'read_json',return_value=report):
            result=app.http_handler({'httpMethod':'GET','path':'/sources'},None)
        self.assertNotIn('secret',result['body'])
        self.assertIn('retained_previous',result['body'])

    def test_unsigned_update_cannot_enqueue(self):
        with patch.object(app,'client') as cloud:
            result=app.http_handler({'httpMethod':'POST','path':'/updates'},None)
        self.assertEqual(result['statusCode'],403)
        cloud.assert_not_called()

    def test_error_response_is_redacted(self):
        with patch.object(app,'read_json',side_effect=RuntimeError('secret config')):
            result=app.http_handler({'httpMethod':'GET','path':'/status'},None)
        self.assertEqual(result['statusCode'],503)
        self.assertNotIn('secret',result['body'])

    def test_queue_retries_keep_stable_execution_and_partial_failure(self):
        states=Mock()
        states.start_execution.side_effect=[{},aws_error('ExecutionAlreadyExists'),aws_error('AccessDenied')]
        with patch.dict(app.os.environ,{'STATE_MACHINE_ARN':'machine'}),patch.object(app,'client',return_value=states):
            first=app.queue_handler({'Records':[{'messageId':'same'}]},None)
            second=app.queue_handler({'Records':[{'messageId':'same'},{'messageId':'failed'}]},None)
        self.assertEqual(first,{'batchItemFailures':[]})
        self.assertEqual(second,{'batchItemFailures':[{'itemIdentifier':'failed'}]})
        self.assertEqual(states.start_execution.call_args_list[0].kwargs['name'],states.start_execution.call_args_list[1].kwargs['name'])

    def test_concurrent_update_is_rejected(self):
        table=Mock();table.put_item.side_effect=aws_error('ConditionalCheckFailedException')
        with patch.object(app,'run_table',return_value=table):
            with self.assertRaises(app.UpdateBusy):app.acquire('new-owner')

    def test_old_owner_cannot_unlock_new_owner(self):
        table=Mock();table.delete_item.side_effect=aws_error('ConditionalCheckFailedException')
        with patch.object(app,'run_table',return_value=table):app.release('old-owner')
        self.assertIn('ConditionExpression',table.delete_item.call_args.kwargs)

    def test_status_upload_failure_still_releases_lock(self):
        s3=Mock();s3.put_object.side_effect=RuntimeError('offline')
        with patch.object(app,'client',return_value=s3),patch.object(app,'release') as release:
            with self.assertRaises(RuntimeError):app.audit_handler({'operation':'finish','owner':'owner','result':'failed'},None)
        release.assert_called_once_with('owner')

    def test_checksum_failure_stops_publication_verification(self):
        table=Mock();table.get_item.return_value={'Item':{'snapshot_key':'snapshot','snapshot_sha256':'wrong','row_count':0}}
        s3=Mock();s3.get_object.return_value={'Body':io.BytesIO(b'[]')}
        resource=Mock();resource.Table.return_value=table
        with patch.object(app.boto3,'resource',return_value=resource),patch.object(app,'client',return_value=s3):
            with self.assertRaisesRegex(ValueError,'checksum'):app.validate_publication()

    def test_public_version_mismatch_is_rejected(self):
        table=Mock();table.get_item.return_value={'Item':{'snapshot_key':'snapshot','snapshot_sha256':hashlib.sha256(b'[]').hexdigest(),'row_count':0,'dataset_version':'current'}}
        s3=Mock();s3.get_object.return_value={'Body':io.BytesIO(b'[]')}
        resource=Mock();resource.Table.return_value=table
        with patch.object(app.boto3,'resource',return_value=resource),patch.object(app,'client',return_value=s3),patch.object(app,'read_json',return_value={'dataset_version':'old','row_count':0,'rows':[]}):
            with self.assertRaisesRegex(ValueError,'inconsistent'):app.validate_publication()

    def test_template_requires_iam_for_writes_and_has_recovery(self):
        template=yaml.safe_load((ROOT/'template.yaml').read_text(encoding='utf-8'))
        resources=template['Resources']
        events=resources['ApiFunction']['Properties']['Events']
        self.assertEqual(events['RequestUpdate']['Properties']['Auth']['Authorizer'],'AWS_IAM')
        self.assertEqual(events['Status']['Properties']['Auth']['Authorizer'],'NONE')
        self.assertEqual(template['Parameters']['ScheduleEnabled']['Default'],'DISABLED')
        self.assertEqual(resources['UpdateQueue']['Properties']['RedrivePolicy']['maxReceiveCount'],3)
        states=resources['UpdateWorkflow']['Properties']['Definition']['States']
        self.assertEqual(states['AcquireLock']['Catch'][0]['Next'],'AlreadyRunning')
        self.assertEqual(states['VerifyPublication']['Catch'][0]['Next'],'FinishFailed')
        self.assertTrue(all(r['Type']!='AWS::IAM::Role' for r in resources.values()))
        self.assertNotIn('Role',template['Globals']['Function'])
        def no_null(value):
            self.assertIsNotNone(value,'CloudFormation rejects nested nulls')
            if isinstance(value,dict):
                for item in value.values():no_null(item)
            elif isinstance(value,list):
                for item in value:no_null(item)
        no_null(template)


if __name__=='__main__':unittest.main()
