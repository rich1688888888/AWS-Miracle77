"""Read-only service permission check for the website upgrade."""
import json
from pathlib import Path
import boto3
from botocore.config import Config

session = boto3.Session(region_name='us-east-1')
if session.client('sts').get_caller_identity()['Account'] != '649604032241':
    raise RuntimeError('Unexpected account')
checks = {'location': ('list_route_calculators', {'MaxResults': 1}),
          'cloudfront': ('list_distributions', {'MaxItems': '1'}),
          'athena': ('list_work_groups', {'MaxResults': 1}),
          'glue': ('get_databases', {'MaxResults': 1})}
report = {}
for service, (operation, params) in checks.items():
    try:
        response = getattr(session.client(service, config=Config(connect_timeout=5, read_timeout=15, retries={'max_attempts': 1})), operation)(**params)
        report[service] = {'available': True}
    except Exception as error:
        report[service] = {'available': False, 'error': str(error)}
Path('audit/upgrade_preflight.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report))
