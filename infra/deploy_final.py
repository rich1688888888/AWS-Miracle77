"""Deploy the reviewed SAM stack using existing LabRole, then verify before scheduling."""
import hashlib
import io
import json
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import boto3

ROOT = Path(__file__).parent
ACCOUNT = '649604032241'
STACK = 'Miracle77FinalProjectV2'
BUCKET = 'miracle77-web'
REGION = 'us-east-1'
AUDIT_KEY = 'assets/final-deployment-status.json'


def save(s3, report):
    s3.put_object(Bucket=BUCKET, Key=AUDIT_KEY, Body=json.dumps(report).encode(),
                  ContentType='application/json', CacheControl='no-cache')


def main():
    session = boto3.Session(region_name=REGION)
    if session.client('sts').get_caller_identity()['Account'] != ACCOUNT:
        raise ValueError('Unexpected account')
    s3, cf = session.client('s3'), session.client('cloudformation')
    report = {'phase':'preparing', 'checked_at':time.time(), 'verified':False}
    save(s3, report)
    try:
        template = json.loads((ROOT/'template.yaml').read_text(encoding='utf-8'))
        code = io.BytesIO()
        with zipfile.ZipFile(code, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.write(ROOT/'runtime/final_project.py', 'final_project.py')
        digest = hashlib.sha256(code.getvalue()).hexdigest()
        key = 'infrastructure/releases/'+digest+'.zip'
        s3.put_object(Bucket=BUCKET, Key=key, Body=code.getvalue(), ContentType='application/zip')
        template['Globals']['Function']['CodeUri'] = {'Bucket':BUCKET, 'Key':key}
        body = json.dumps(template)
        cf.validate_template(TemplateBody=body)
        parameters = [{'ParameterKey':k, 'ParameterValue':v} for k,v in {
            'ExecutionRoleArn':f'arn:aws:iam::{ACCOUNT}:role/LabRole',
            'MonthlyFunctionArn':f'arn:aws:lambda:{REGION}:{ACCOUNT}:function:Miracle77MonthlyUpdate',
            'AlertTopicArn':f'arn:aws:sns:{REGION}:{ACCOUNT}:Miracle77OperationsAlerts',
            'ScheduleEnabled':'DISABLED'}.items()]
        options = dict(StackName=STACK, TemplateBody=body, Parameters=parameters,
                       Capabilities=['CAPABILITY_AUTO_EXPAND'], Tags=[{'Key':'Project','Value':'Miracle77'}])
        try:
            cf.describe_stacks(StackName=STACK)
        except cf.exceptions.ClientError as error:
            if 'does not exist' not in str(error):raise
            cf.create_stack(**options)
            waiter='stack_create_complete'
        else:
            try:
                cf.update_stack(**options)
                waiter='stack_update_complete'
            except cf.exceptions.ClientError as error:
                if 'No updates are to be performed' not in str(error):raise
                waiter=None
        report.update(phase='deploying');save(s3,report)
        if waiter:cf.get_waiter(waiter).wait(StackName=STACK,WaiterConfig={'Delay':10,'MaxAttempts':90})
        outputs={x['OutputKey']:x['OutputValue'] for x in cf.describe_stacks(StackName=STACK)['Stacks'][0]['Outputs']}
        report.update(phase='testing', api=outputs['ApiUrl']);save(s3,report)
        for path in ('/status','/sources'):
            with urllib.request.urlopen(outputs['ApiUrl']+path, timeout=20) as response:
                result=json.load(response)
                if not isinstance(result,dict):raise ValueError('Invalid API result')
        try:
            urllib.request.urlopen(urllib.request.Request(outputs['ApiUrl']+'/updates',data=b'{}',
                headers={'Content-Type':'application/json'}),timeout=20)
        except urllib.error.HTTPError as error:
            if error.code!=403:raise
        else:raise ValueError('Unsigned API write was allowed')
        message=session.client('sqs').send_message(QueueUrl=outputs['QueueUrl'],
            MessageBody=json.dumps({'verification_only':True}))
        name='update-'+hashlib.sha256(message['MessageId'].encode()).hexdigest()[:48]
        execution=outputs['StateMachineArn'].replace(':stateMachine:',':execution:')+':'+name
        states=session.client('stepfunctions')
        for attempt in range(60):
            try:result=states.describe_execution(executionArn=execution)
            except states.exceptions.ExecutionDoesNotExist:
                time.sleep(5);continue
            if result['status']=='SUCCEEDED':break
            if result['status']!='RUNNING':raise ValueError('Verification workflow did not succeed')
            time.sleep(5)
        else:raise TimeoutError('Queue-to-workflow verification timed out')
        # Enable the replacement only after the actual queue, workflow and public data pass.
        for row in parameters:
            if row['ParameterKey']=='ScheduleEnabled':row['ParameterValue']='ENABLED'
        cf.update_stack(StackName=STACK,UsePreviousTemplate=True,Parameters=parameters,
                        Capabilities=['CAPABILITY_AUTO_EXPAND'])
        cf.get_waiter('stack_update_complete').wait(StackName=STACK,WaiterConfig={'Delay':10,'MaxAttempts':60})
        session.client('events').disable_rule(Name='Miracle77MonthlyUpdate')
        report.update(phase='complete',verified=True,checks=['read_only_rest_api','unsigned_write_denied',
            'sqs_to_workflow','publication_checksum','monthly_schedule_replaced'],
            execution_status='SUCCEEDED')
        save(s3,report)
        print(json.dumps(report),flush=True)
    except Exception as error:
        # Public audit includes only safe type/code; detailed diagnostics remain in the terminal.
        code=getattr(error,'response',{}).get('Error',{}).get('Code',type(error).__name__)
        report.update(phase='failed',error_code=code)
        save(s3,report)
        print(type(error).__name__,str(error),flush=True)
        raise


if __name__=='__main__':main()
