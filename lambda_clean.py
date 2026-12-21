import json
import boto3
import hashlib
import gzip
import base64
from decimal import Decimal

_snapshot_cache = None


def snapshot_response(cached, event):
    headers = {'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'Vary': 'Accept-Encoding'}
    encoding = (event.get('headers') or {}).get('accept-encoding', '')
    for choice in encoding.lower().split(','):
        parts = [p.strip() for p in choice.split(';')]
        if parts[0] == 'gzip' and all(p != 'q=0' for p in parts[1:]):
            headers['Content-Encoding'] = 'gzip'
            return dict(statusCode=200, headers=headers, body=cached[2], isBase64Encoded=True)
    return dict(statusCode=200, headers=headers, body=cached[1])

class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super(DecimalEncoder, self).default(obj)

def lambda_handler(event, context):
    global _snapshot_cache
    dynamodb = boto3.resource('dynamodb')
    table = dynamodb.Table('TrafficEnforcement')
    
    try:
        current = table.get_item(Key={'id': '__dataset_current__'}, ConsistentRead=True).get('Item', {})
        version = current.get('dataset_version')
        if current.get('snapshot_key'):
            # One small database marker read replaces a full table scan.
            cache_key = (version, current['snapshot_key'], current['snapshot_sha256'])
            if _snapshot_cache is None or _snapshot_cache[0] != cache_key:
                if current.get('snapshot_bucket') != 'miracle77-web' or current['snapshot_key'] != f'data-snapshots/{version}.json':
                    raise ValueError('Unexpected snapshot location')
                body = boto3.client('s3').get_object(Bucket=current['snapshot_bucket'], Key=current['snapshot_key'])['Body'].read()
                if hashlib.sha256(body).hexdigest() != current['snapshot_sha256']:
                    raise ValueError('Snapshot checksum mismatch')
                rows = json.loads(body)
                if not isinstance(rows, list) or len(rows) != int(current['row_count']) or any(r.get('dataset_version') != version for r in rows):
                    raise ValueError('Snapshot manifest mismatch')
                _snapshot_cache = (cache_key, body.decode('utf-8'), base64.b64encode(gzip.compress(body)).decode('ascii'))
            return snapshot_response(_snapshot_cache, event)
        items = []
        scan_kwargs = {'ConsistentRead': True}
        while True:
            response = table.scan(**scan_kwargs)
            items.extend(item for item in response.get('Items', [])
                         if item.get('id') != '__dataset_current__'
                         and (item.get('dataset_version') == version if version else not item.get('dataset_version')))

            last_evaluated_key = response.get('LastEvaluatedKey')
            if not last_evaluated_key:
                break
            scan_kwargs['ExclusiveStartKey'] = last_evaluated_key
        # Snapshot-prefixed storage keys keep the previous generation intact
        # during an interrupted upload. Expose stable logical IDs to clients.
        items = [dict(item, id=item.get('logical_id', item['id'])) for item in items]
        if version and 'row_count' in current and len(items) != int(current['row_count']):
            raise ValueError('Published snapshot count does not match the stored manifest')
        
        return {
            'statusCode': 200,
            'headers': {'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store'},
            'body': json.dumps(items, cls=DecimalEncoder, ensure_ascii=False)
        }
    except Exception as e:
        print(f'Traffic data read failed: {type(e).__name__}: {e}')
        return {
            'statusCode': 500,
            'headers': {'Content-Type': 'application/json; charset=utf-8'},
            'body': json.dumps({'error': '雲端資料暫時無法讀取，請檢查 Learner Lab 狀態與資料庫權限。'}, ensure_ascii=False)
        }
