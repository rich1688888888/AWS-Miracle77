"""Read-only inventory for the monthly official-data update deployment."""
import json
import boto3

def main():
    session = boto3.Session(region_name='us-east-1')
    account = session.client('sts').get_caller_identity()['Account']
    if account != '649604032241':
        raise RuntimeError('Unexpected AWS account')
    result = {'account': account, 'region': 'us-east-1'}
    checks = {
        'api': lambda: session.client('lambda').get_function_configuration(FunctionName='GetTrafficData'),
        'rules': lambda: session.client('events').list_rules(NamePrefix='Miracle77'),
        'schedules': lambda: session.client('scheduler').list_schedules(NamePrefix='Miracle77'),
    }
    for name, call in checks.items():
        try:
            value = call()
            if name == 'api':
                value = {key: value.get(key) for key in ('FunctionName', 'Runtime', 'Role', 'Timeout', 'MemorySize')}
            result[name] = value
        except Exception as error:
            result[name] = {'error': str(error)}
    print(json.dumps(result, default=str, indent=2))

if __name__ == '__main__':
    main()
