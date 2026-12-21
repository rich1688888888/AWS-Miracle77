"""Public read-only REST API and serialized, recoverable official-data updates."""
import hashlib
import json
import os
import time
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

REGION = 'us-east-1'
BUCKET = os.environ.get('WEBSITE_BUCKET', 'miracle77-web')
ORIGIN = 'https://miracle77-web.s3.us-east-1.amazonaws.com'


def client(service):
    return boto3.client(service, region_name=REGION)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def read_json(key):
    body = client('s3').get_object(Bucket=BUCKET, Key=key)['Body'].read(10_000_001)
    if len(body) > 10_000_000:
        raise ValueError('Object exceeds validation limit')
    return json.loads(body)


def response(code, data):
    return {'statusCode': code, 'headers': {
        'Content-Type': 'application/json; charset=utf-8',
        'Access-Control-Allow-Origin': ORIGIN,
        'Cache-Control': 'no-store',
    }, 'body': json.dumps(data, ensure_ascii=False)}


def http_handler(event, context):
    started = time.monotonic()
    result = _dispatch(event)
    route = (event.get('httpMethod'), event.get('path', '').rstrip('/'))
    label = {('GET', '/status'): 'status', ('GET', '/sources'): 'sources',
             ('POST', '/updates'): 'updates'}.get(route, 'other')
    request_id = getattr(context, 'aws_request_id', None)
    if request_id:
        result['headers']['X-Miracle-Trace'] = request_id
        result['headers']['Access-Control-Expose-Headers'] = 'X-Miracle-Trace'
    print(json.dumps({'event': 'api_request', 'route': label, 'trace': request_id,
                      'code': result['statusCode'],
                      'elapsed_ms': round((time.monotonic() - started) * 1000, 2)}))
    return result


def _dispatch(event):
    method, path = event.get('httpMethod'), event.get('path', '').rstrip('/')
    try:
        if method == 'GET' and path == '/status':
            snapshot = read_json('assets/traffic-core.json')
            return response(200, {'schema_version': 1, 'service': 'Miracle77 Final Project API',
                'generated_at': stamp(), 'scope': 'free-core',
                'dataset_version': snapshot['dataset_version'], 'row_count': snapshot['row_count'],
                'published_at': snapshot.get('published_at'), 'lab_required': True})
        if method == 'GET' and path == '/sources':
            report = read_json('update-status/latest.json')
            sources = [{'key': s.get('key'), 'rows': s.get('rows'),
                'result': 'retained_previous' if s.get('error') else 'checked'}
                for s in report.get('sources', [])]
            return response(200, {'checked_at': report.get('checked_at'),
                'result': report.get('result'), 'sources': sources})
        if method == 'POST' and path == '/updates':
            # API Gateway must also enforce AWS_IAM. Never trust arbitrary input payloads.
            identity = event.get('requestContext', {}).get('identity', {})
            if not identity.get('userArn'):
                return response(403, {'error': 'AWS IAM authorization required'})
            if len(event.get('body') or '') > 1024:
                return response(400, {'error': 'Request too large'})
            result = client('sqs').send_message(QueueUrl=os.environ['QUEUE_URL'],
                MessageBody=json.dumps({'requested_at': stamp(), 'source': 'iam-api'}))
            return response(202, {'accepted': True, 'request_id': result['MessageId']})
        return response(404, {'error': 'Not found'})
    except Exception:
        # No raw upstream errors, identities or configuration in public API responses.
        return response(503, {'error': 'Service temporarily unavailable'})


def queue_handler(event, context):
    failures = []
    states = client('stepfunctions')
    for record in event.get('Records', []):
        try:
            request_id = record['messageId']
            payload = json.loads(record.get('body', '{}'))
            if not isinstance(payload, dict):
                raise ValueError('Invalid queue payload')
            # Stable names make SQS redelivery idempotent for a Standard workflow.
            name = 'update-' + hashlib.sha256(request_id.encode()).hexdigest()[:48]
            try:
                states.start_execution(stateMachineArn=os.environ['STATE_MACHINE_ARN'],
                    name=name, input=json.dumps({'request_id': request_id,
                        'verification_only': payload.get('verification_only') is True}))
            except ClientError as error:
                if error.response['Error']['Code'] != 'ExecutionAlreadyExists':
                    raise
        except Exception:
            failures.append({'itemIdentifier': record['messageId']})
    return {'batchItemFailures': failures}


def run_table():
    return boto3.resource('dynamodb', region_name=REGION).Table(os.environ['RUNS_TABLE'])


class UpdateBusy(Exception):
    pass


def acquire(owner):
    try:
        run_table().put_item(Item={'id': 'update-lock', 'owner': owner,
            'expires_at': int(time.time()) + 2400},
            ConditionExpression='attribute_not_exists(id) OR expires_at < :now',
            ExpressionAttributeValues={':now': int(time.time())})
    except ClientError as error:
        if error.response['Error']['Code'] == 'ConditionalCheckFailedException':
            raise UpdateBusy('An update is already running') from None
        raise


def release(owner):
    try:
        run_table().delete_item(Key={'id': 'update-lock'},
            ConditionExpression='#owner = :owner',
            ExpressionAttributeNames={'#owner': 'owner'},
            ExpressionAttributeValues={':owner': owner})
    except ClientError as error:
        if error.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise


def validate_publication():
    table = boto3.resource('dynamodb', region_name=REGION).Table('TrafficEnforcement')
    marker = table.get_item(Key={'id': '__dataset_current__'}, ConsistentRead=True)['Item']
    body = client('s3').get_object(Bucket=BUCKET, Key=marker['snapshot_key'])['Body'].read(10_000_001)
    if len(body) > 10_000_000 or hashlib.sha256(body).hexdigest() != marker['snapshot_sha256']:
        raise ValueError('Published data checksum mismatch')
    rows = json.loads(body)
    if len(rows) != int(marker['row_count']):
        raise ValueError('Published row count mismatch')
    core = read_json('assets/traffic-core.json')
    if core['dataset_version'] != marker['dataset_version'] or core['row_count'] != len(core['rows']):
        raise ValueError('Public snapshot is inconsistent')
    if any('測速' in row.get('type', '') and not any(x in row.get('type', '') for x in ('多功能', '租賃'))
           for row in core['rows']):
        raise ValueError('Public snapshot contains speed-only records')
    return {'dataset_version': marker['dataset_version'], 'row_count': len(rows),
            'public_core_rows': len(core['rows'])}


def audit_handler(event, context):
    operation, owner = event['operation'], event['owner']
    if operation == 'acquire':
        acquire(owner)
        return {'locked': True}
    if operation == 'verify':
        return validate_publication()
    if operation != 'finish':
        raise ValueError('Unknown operation')
    result = event['result']
    if result not in ('succeeded', 'failed', 'verified'):
        raise ValueError('Invalid result')
    report = {'schema_version': 1, 'checked_at': stamp(), 'result': result,
        'engine': 'SQS + Step Functions + Lambda',
        'source_warnings': bool(event.get('source_warnings', False))}
    # A failed run does not change data publication. It only updates pipeline health.
    try:
        client('s3').put_object(Bucket=BUCKET, Key='assets/pipeline-status.json',
            Body=json.dumps(report).encode(), ContentType='application/json', CacheControl='no-cache')
    finally:
        release(owner)
    return report
