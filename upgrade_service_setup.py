"""Create only the named project services; record course-policy rejections."""
import json
from pathlib import Path
import boto3
from botocore.exceptions import ClientError

def main():
    session = boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account'] != '649604032241':
        raise ValueError('Unexpected account')
    result = {}
    location = session.client('location')
    for name, method, params in (
        ('routing', 'create_route_calculator', dict(CalculatorName='Miracle77Routes', DataSource='Here', Tags={'Project':'Miracle77'})),
        ('geofences', 'create_geofence_collection', dict(CollectionName='Miracle77Enforcement', Tags={'Project':'Miracle77'}))):
        try:
            result[name] = {'available':True, 'resource':getattr(location,method)(**params)}
        except ClientError as error:
            result[name] = {'available':error.response['Error']['Code']=='ConflictException', 'error':error.response['Error']['Code']}
    config = dict(CallerReference='miracle77-public-site-20261028', Comment='Miracle77 static website', Enabled=True,
        DefaultRootObject='index.html', PriceClass='PriceClass_200', HttpVersion='http2', IsIPV6Enabled=True,
        Origins={'Quantity':1,'Items':[{'Id':'website','DomainName':'miracle77-web.s3.us-east-1.amazonaws.com',
                                      'S3OriginConfig':{'OriginAccessIdentity':''}}]},
        DefaultCacheBehavior={'TargetOriginId':'website','ViewerProtocolPolicy':'redirect-to-https',
            'TrustedSigners':{'Enabled':False,'Quantity':0},'Compress':True,
            'ForwardedValues':{'QueryString':False,'Cookies':{'Forward':'none'}},
            'MinTTL':0,'DefaultTTL':300,'MaxTTL':3600},
        ViewerCertificate={'CloudFrontDefaultCertificate':True})
    try:
        distribution = session.client('cloudfront').create_distribution(DistributionConfig=config)['Distribution']
        result['cdn'] = {'available':True,'id':distribution['Id'],'domain':distribution['DomainName'],'status':distribution['Status']}
    except ClientError as error:
        result['cdn'] = {'available':False,'error':error.response['Error']['Code']}
    Path('audit/upgrade_services.json').write_text(json.dumps(result,default=str,indent=2),encoding='utf-8')
    print(json.dumps(result,default=str))

if __name__ == '__main__': main()
