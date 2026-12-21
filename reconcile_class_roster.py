"""Synchronize the approved second roster without deleting account history."""
import json, secrets, random
from datetime import datetime, timezone
from pathlib import Path
import boto3
import auth_api
from auth_common import ADMIN_USERS

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / 'audit/private'

def main():
    roster = json.loads((PRIVATE/'team_membership.json').read_text(encoding='utf-8'))
    ids = {sid for members in roster['groups'].values() for sid in members}
    assert len(ids) == 54 and len(roster['groups']) == 13 and not roster['ungrouped']
    assert set(ADMIN_USERS) <= ids
    session = boto3.Session(region_name='us-east-1')
    assert session.client('sts').get_caller_identity()['Account'] == '649604032241'
    table = session.resource('dynamodb').Table('Miracle77Accounts')
    old_ids = set(json.loads((PRIVATE/'class_ids.json').read_text(encoding='utf-8')))
    users = {sid: table.get_item(Key={'pk':'user#'+sid}, ConsistentRead=True).get('Item')
             for sid in ids | old_ids | {'jdwang'}}
    # Preserve every current student's VIP; new accounts start ordinary.
    plan = {sid: bool(users[sid] and users[sid].get('vip')) for sid in ids}
    for sid in ADMIN_USERS: plan[sid] = True
    for members in roster['groups'].values():
        if not any(plan[sid] for sid in members): plan[sorted(members)[0]] = True
    # Keep the original half-of-the-other-50 assignment, promoting only.
    remaining = sorted(sid for sid in ids if not plan[sid])
    needed = max(0, 29-sum(plan.values()))
    for sid in random.SystemRandom().sample(remaining, needed): plan[sid] = True
    plan['jdwang'] = True
    created = disabled = 0
    for sid, vip in plan.items():
        if not users[sid]:
            salt = secrets.token_hex(16)
            table.put_item(Item=dict(pk='user#'+sid, username=sid, vip=vip,
                kind='teacher_demo' if sid=='jdwang' else 'student', enabled=True,
                salt=salt, password_hash=auth_api.password_hash(sid,salt),
                iterations=auth_api.ITERATIONS, credential_version=1,
                admin=sid in ADMIN_USERS), ConditionExpression='attribute_not_exists(pk)')
            created += 1
        else:
            if users[sid].get('enabled') and users[sid].get('vip')==vip and bool(users[sid].get('admin'))==(sid in ADMIN_USERS):
                continue
            table.update_item(Key={'pk':'user#'+sid},
                UpdateExpression='SET enabled=:yes, vip=:vip, #a=:admin',
                ExpressionAttributeNames={'#a':'admin'},
                ExpressionAttributeValues={':yes':True, ':vip':vip, ':admin':sid in ADMIN_USERS})
    for sid in old_ids-ids:
        if users[sid] and users[sid].get('enabled'):
            table.update_item(Key={'pk':'user#'+sid},
                UpdateExpression='SET enabled=:no, credential_version=:version',
                ExpressionAttributeValues={':no':False, ':version':int(users[sid].get('credential_version',0))+1})
            disabled += 1
    actual = {sid:table.get_item(Key={'pk':'user#'+sid},ConsistentRead=True)['Item']
              for sid in ids | old_ids | {'jdwang'}}
    assert all(actual[sid]['enabled'] and actual[sid]['vip']==vip for sid,vip in plan.items())
    assert all(not actual[sid]['enabled'] for sid in old_ids-ids)
    assert all(actual[sid].get('admin') for sid in ADMIN_USERS)
    assert all(any(actual[sid]['vip'] for sid in members) for members in roster['groups'].values())
    (PRIVATE/'class_ids.json').write_text(json.dumps(sorted(ids),indent=2),encoding='utf-8')
    (PRIVATE/'account_roles.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
    report=dict(checked_at=datetime.now(timezone.utc).isoformat(),source_sha256=roster['source_sha256'],
        students=len(ids),groups=len(roster['groups']),groups_with_vip=len(roster['groups']),
        created=created,disabled=disabled,vip_accounts=sum(plan.values()),admin_accounts=4,
        existing_passwords_unchanged=True,old_sessions_revoked=True)
    (ROOT/'audit/group_vip_sync.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report),flush=True)

if __name__ == '__main__': main()
