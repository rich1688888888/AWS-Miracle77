from migrate_supabase import connect,ROOT
import secrets,hashlib,sys,re
def issue(db,uid):
 assert re.fullmatch('[0-9]{8,10}',uid)
 code=secrets.token_hex(16)
 row=db.execute("""insert into public.m77_recovery(pk,digest,version,expires)
 select pk,%s,(data->>'credential_version')::int,now()+interval '15 minutes'
 from public.m77_accounts where pk=%s and data->>'kind'='student' and data->>'enabled'='true'
 on conflict(pk) do update set digest=excluded.digest,version=excluded.version,expires=excluded.expires returning pk""",(hashlib.sha256(code.encode()).hexdigest(),'user#'+uid)).fetchone()
 if not row: raise ValueError('無可用帳號')
 return code
def redeem(db,uid,code,password):
 if not 10<=len(password)<=128 or password==uid:raise ValueError('請設定 10 至 128 字的新密碼')
 salt=secrets.token_bytes(16)
 value=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,600000).hex()
 return db.execute('select public.m77_redeem(%s,%s,%s,%s)',('user#'+uid,hashlib.sha256(code.encode()).hexdigest(),salt.hex(),value)).fetchone()[0]
if __name__=='__main__':
 if len(sys.argv)==2:
  with connect() as db:code=issue(db,sys.argv[1])
  print(code)
 else: raise SystemExit('python recovery_admin.py USER_ID')
