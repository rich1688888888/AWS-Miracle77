"""Use request-based billing for the low-frequency monthly refresh."""
import boto3
session = boto3.Session(region_name='us-east-1')
if session.client('sts').get_caller_identity()['Account'] != '649604032241':
    raise RuntimeError('Unexpected AWS account')
client = session.client('dynamodb')
table = client.describe_table(TableName='TrafficEnforcement')['Table']
mode = table.get('BillingModeSummary', {}).get('BillingMode', 'PROVISIONED')
if mode != 'PAY_PER_REQUEST':
    client.update_table(TableName='TrafficEnforcement', BillingMode='PAY_PER_REQUEST')
    client.get_waiter('table_exists').wait(TableName='TrafficEnforcement')
mode = client.describe_table(TableName='TrafficEnforcement')['Table'].get('BillingModeSummary', {}).get('BillingMode')
print('DynamoDB billing mode:', mode)
if mode != 'PAY_PER_REQUEST':
    raise RuntimeError('On-demand billing not confirmed')
