"""Copy live classroom accounts and the verified dataset to private Supabase tables."""
import hashlib
import json
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/'tmp/supabase-deps'))
import psycopg
from psycopg.types.json import Jsonb


def connect():
    import os
    return psycopg.connect(os.environ['DATABASE_URL'], sslmode='require', connect_timeout=15)



def plain(value):
    return json.loads(json.dumps(value,default=lambda x:int(x) if isinstance(x,Decimal) and x==int(x) else float(x)))


def scan(table):
    rows, options = [], {}
    while True:
        page=table.scan(**options)
        rows.extend(page.get('Items',[]))
        if not page.get('LastEvaluatedKey'): return rows
        options['ExclusiveStartKey']=page['LastEvaluatedKey']


def main():
    import boto3
    session=boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account']!='649604032241':
        raise ValueError('Unexpected AWS source account')
    dynamo=session.resource('dynamodb')
    accounts=plain([row for row in scan(dynamo.Table('Miracle77Accounts')) if row['pk'].startswith('user#')])
    if not accounts or not any(row.get('username')=='jdwang' and row.get('enabled') for row in accounts):
        raise ValueError('Missing classroom accounts')
    for row in accounts:
        if not all(key in row for key in ('username','salt','password_hash','iterations','credential_version','vip','enabled','kind')):
            raise ValueError('Account migration schema mismatch')
    marker=plain(dynamo.Table('TrafficEnforcement').get_item(Key={'id':'__dataset_current__'},ConsistentRead=True)['Item'])
    body=session.client('s3').get_object(Bucket='miracle77-web',Key=marker['snapshot_key'])['Body'].read()
    if hashlib.sha256(body).hexdigest()!=marker['snapshot_sha256']:raise ValueError('Source dataset checksum mismatch')
    rows=json.loads(body)
    if len(rows)!=marker['row_count'] or any(row.get('dataset_version')!=marker['dataset_version'] for row in rows):
        raise ValueError('Source dataset generation mismatch')
    insights=plain([row for row in scan(dynamo.Table('Miracle77Insights'))
        if row.get('expires_at',0)>time.time() and row.get('pk','').startswith(('views#','feedback#'))])
    backup=ROOT/'audit/private/supabase-migration-source.json'
    backup.write_text(json.dumps(dict(accounts=accounts,marker=marker,rows=rows,insights=insights),ensure_ascii=False),encoding='utf-8')
    with connect() as db:
        db.execute((ROOT/'supabase/schema.sql').read_text(encoding='utf-8'))
        for row in accounts:
            db.execute('insert into public.m77_accounts(pk,data) values(%s,%s) on conflict(pk) do nothing',(row['pk'],Jsonb(row)))
            stored=db.execute('select data from public.m77_accounts where pk=%s',(row['pk'],)).fetchone()[0]
            if stored!=row:raise ValueError('Existing destination account differs; import stopped without overwrite')
        existing=db.execute("select version from public.m77_dataset where id='current'").fetchone()
        if existing and existing[0]!=marker['dataset_version']:raise ValueError('Destination dataset already has another generation')
        db.execute("insert into public.m77_dataset(id,version,rows,published_at) values('current',%s,%s,%s) on conflict(id) do nothing",
            (marker['dataset_version'],Jsonb(rows),marker.get('published_at')))
        for row in insights:
            db.execute('insert into public.m77_insights(pk,sk,data) values(%s,%s,%s) on conflict(pk,sk) do nothing',(row['pk'],row['sk'],Jsonb(row)))
        assert db.execute("select rows from public.m77_dataset where id='current'").fetchone()[0]==rows
        for table in ('m77_accounts','m77_dataset','m77_insights','m77_rates'):
            assert not db.execute('select has_table_privilege(%s,%s,%s)',('anon','public.'+table,'SELECT')).fetchone()[0]
        report=dict(accounts=len(accounts),enabled=sum(bool(r['enabled']) for r in accounts),
            vip=sum(bool(r['enabled'] and r['vip']) for r in accounts),
            admins=sum(bool(r.get('admin') and r['enabled']) for r in accounts),
            dataset_rows=len(rows),dataset_version=marker['dataset_version'],insight_rows=len(insights))
    (ROOT/'audit/supabase_migration.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report),flush=True)


if __name__=='__main__':main()
