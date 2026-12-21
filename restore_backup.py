"""Validate an operations backup; --apply explicitly restores public files and publication marker."""
import argparse,io,json,zipfile
import boto3
from boto3.dynamodb.types import TypeDeserializer
from operations import validate_archive,digest,SITE,TABLE

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('key',help='Private backup object, e.g. daily/YYYY-MM-DD.zip')
    p.add_argument('--apply',action='store_true')
    args=p.parse_args()
    s=boto3.Session(region_name='us-east-1')
    if s.client('sts').get_caller_identity()['Account']!='649604032241':raise ValueError('Unexpected account')
    s3=s.client('s3');body=s3.get_object(Bucket='miracle77-backups-649604032241',Key=args.key)['Body'].read()
    manifest=validate_archive(body)
    print('Verified backup:',len(manifest['files']),'files; version',manifest['dataset']['dataset_version'])
    if not args.apply:
        print('Validation only; no live files or publication marker changed.');return
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        for name,meta in manifest['files'].items():
            content=z.read(name)
            s3.put_object(Bucket=SITE,Key=name,Body=content,ContentType=meta['content_type'],CacheControl='no-cache')
            if digest(s3.get_object(Bucket=SITE,Key=name)['Body'].read())!=meta['sha256']:raise ValueError('Restore readback failed')
    current={k:TypeDeserializer().deserialize(v) for k,v in manifest['marker'].items()}
    s.resource('dynamodb').Table(TABLE).put_item(Item=current)
    if s.resource('dynamodb').Table(TABLE).get_item(Key={'id':'__dataset_current__'},ConsistentRead=True)['Item']!=current:raise ValueError('Marker restore mismatch')
    print('Public files and publication marker restored. Runtime caches, source CSVs and full DynamoDB table are not included.')

if __name__=='__main__':main()
