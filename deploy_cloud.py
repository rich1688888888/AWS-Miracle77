"""Apply the validated project to its existing Learner Lab resources.

Credentials are read only from the child process environment, never saved.
"""
import hashlib
import json
import mimetypes
from pathlib import Path

import boto3

from dataset_upload import run_upload, save_report

ROOT = Path(__file__).resolve().parent


def main():
    identity = boto3.client('sts', region_name='us-east-1').get_caller_identity()
    if identity['Account'] != '649604032241':
        raise RuntimeError('Unexpected AWS account; deployment stopped')
    result = run_upload('all', apply=True)
    s3 = boto3.client('s3', region_name='us-east-1')
    manifest = json.loads((ROOT/'deploy/manifest.json').read_text(encoding='utf-8'))
    verified = []
    for name, expected in manifest['site_files'].items():
        body = (ROOT/'deploy/site'/name).read_bytes()
        if hashlib.sha256(body).hexdigest() != expected:
            raise RuntimeError(f'Local asset differs from manifest: {name}')
        content_type = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        s3.put_object(Bucket='miracle77-web', Key=name, Body=body,
                      ContentType=content_type+'; charset=utf-8', CacheControl='no-cache')
        downloaded = s3.get_object(Bucket='miracle77-web', Key=name)['Body'].read()
        if hashlib.sha256(downloaded).hexdigest() != expected:
            raise RuntimeError(f'S3 readback differs: {name}')
        verified.append(name)
        print(f'S3 verified: {name}', flush=True)
    save_report('cloud_site_upload.json', dict(result='verified', files=verified))
    print(f'DEPLOY COMPLETE: {result["verified_rows"]} rows, {len(verified)} website assets', flush=True)


if __name__ == '__main__':
    main()
