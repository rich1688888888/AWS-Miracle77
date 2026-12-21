"""Try an allowed second Lab region without granting public access."""
import io
import json
import zipfile
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


def main():
    if boto3.client('sts').get_caller_identity()['Account']!='649604032241':raise ValueError('Unexpected account')
    client=boto3.client('lambda',region_name='us-west-2',config=Config(read_timeout=120,retries={'max_attempts':0}))
    name='Miracle77OfficialSourceFetch'
    role=boto3.client('lambda',region_name='us-east-1').get_function_configuration(FunctionName='GetTrafficData')['Role']
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as package:package.write('official_source_fetch.py')
    try:
        config=client.get_function_configuration(FunctionName=name)
        if config['Handler']!='official_source_fetch.lambda_handler':raise ValueError('Unexpected function owner')
        client.update_function_code(FunctionName=name,ZipFile=output.getvalue())
        client.get_waiter('function_updated_v2').wait(FunctionName=name)
    except client.exceptions.ResourceNotFoundException:
        client.create_function(FunctionName=name,Runtime='python3.12',Role=role,Handler='official_source_fetch.lambda_handler',Code={'ZipFile':output.getvalue()},MemorySize=128,Timeout=90,Tags={'Project':'Miracle77WebsiteUpgrade'})
        client.get_waiter('function_active_v2').wait(FunctionName=name)
    report={}
    for key in ('chiayi_county_speed','chiayi_county_tech','pingtung_tech'):
        response=client.invoke(FunctionName=name,Payload=json.dumps({'key':key}).encode())
        result=json.loads(response['Payload'].read())
        report[key]=dict(success=not response.get('FunctionError'),bytes_base64=len(result.get('body','')),error=result.get('errorMessage'))
        print(key,report[key],flush=True)
    Path('audit/secondary_region_sources.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
