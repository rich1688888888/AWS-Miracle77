/* Lab-independent classroom membership. Never log passwords, sessions or records. */
const encoder = new TextEncoder();
const ADMINS = new Set((Deno.env.get('ADMIN_IDS') || '').split(',').filter(Boolean));
const PAGES = new Set(['index.html','map.html','analytics.html','architecture.html','poc.html','budget.html','log.html','feedback.html','admin.html']);
const FEATURES = new Set(['map','route','nearby','search','overall']);
const ORIGINS = new Set(['https://miracle77-web.s3.us-east-1.amazonaws.com']);
class HttpError extends Error {
    constructor(status, message) { super(message); this.status = status; }
}
const now = () => Math.floor(Date.now() / 1000);
const day = () => new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Taipei'}).format(new Date());
const hex = bytes => [...new Uint8Array(bytes)].map(x => x.toString(16).padStart(2, '0')).join('');
const randomHex = () => hex(crypto.getRandomValues(new Uint8Array(16)));
const base64url = text => btoa(text).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const randomToken = () => base64url(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32))));
const speed = row => /測速/.test(row.type || '') && !/多功能|租賃/.test(row.type || '');
const isAdmin = user => !!user && user.admin === true && user.kind === 'student' && ADMINS.has(user.username);
const safeUser = user => ({username:user.username, vip:user.vip === true, kind:user.kind,
    admin:isAdmin(user), needs_password_change:false, admin_activated:isAdmin(user)});

async function hash(text) { return hex(await crypto.subtle.digest('SHA-256', encoder.encode(text))); }
async function passwordHash(password, salt, iterations = 600000) {
    if (!/^[a-f0-9]{32}$/i.test(salt) || !Number.isInteger(iterations) || iterations < 100000 || iterations > 1000000) throw new Error('Invalid stored hash');
    const bytes = Uint8Array.from(salt.match(/../g), x => parseInt(x,16));
    const key = await crypto.subtle.importKey('raw', encoder.encode(password), 'PBKDF2', false, ['deriveBits']);
    return hex(await crypto.subtle.deriveBits({name:'PBKDF2', salt:bytes, iterations, hash:'SHA-256'}, key, 256));
}
function equal(a, b) {
    let difference = a.length ^ b.length;
    for (let i = 0; i < Math.max(a.length, b.length); i++) difference |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
    return difference === 0;
}
async function verify(password, user) {
    const value = await passwordHash(password, user?.salt || '00'.repeat(16), user?.iterations || 600000);
    return !!user && equal(value, user.password_hash || '0'.repeat(64));
}

async function rest(resource, query = {}, method = 'GET', body) {
    const endpoint = Deno.env.get('SUPABASE_URL');
    const key = Deno.env.get('SUPABASE_SERVICE_ROLE_KEY');
    if (!endpoint || !key) throw new Error('Missing server configuration');
    const response = await fetch(`${endpoint}/rest/v1/${resource}?${new URLSearchParams(query)}`, {
        method, headers:{apikey:key, Authorization:`Bearer ${key}`, 'Content-Type':'application/json',
            Prefer:'resolution=merge-duplicates,return=minimal'},
        body: body === undefined ? undefined : JSON.stringify(body), signal:AbortSignal.timeout(15000)
    });
    if (!response.ok) throw new Error('Database operation failed');
    const text = await response.text();
    return text ? JSON.parse(text) : null;
}
async function account(pk) {
    return (await rest('m77_accounts', {pk:`eq.${pk}`, select:'data', limit:'1'}))[0]?.data || null;
}
async function putAccount(pk, data) { await rest('m77_accounts', {}, 'POST', {pk, data}); }
async function consume(key, limit, expires) {
    const accepted = await rest('rpc/m77_consume', {}, 'POST', {p_key:key, p_limit:limit, p_expires:expires});
    if (!accepted) throw new HttpError(429, '查詢或登入嘗試太頻繁，請稍後重試');
}
function tokenFrom(request) {
    const header = request.headers.get('Authorization');
    if (!header) return null;
    const match = /^Bearer ([A-Za-z0-9_-]{43})$/.exec(header);
    if (!match) throw new HttpError(401, '登入狀態無效，請重新登入');
    return match[1];
}
async function currentUser(request) {
    const token = tokenFrom(request);
    if (!token) return null;
    const session = await account('session#' + await hash(token));
    if (!session || session.expires_at <= now()) throw new HttpError(401, '登入已到期，請重新登入');
    const user = await account('user#' + session.username);
    if (!user?.enabled || user.credential_version !== session.credential_version) throw new HttpError(401, '登入已失效，請重新登入');
    return user;
}
async function login(payload, request) {
    const username = String(payload.username || '').trim().toLowerCase();
    const password = payload.password;
    if (!/^(?:[0-9]{8,10}|jdwang)$/.test(username) || typeof password !== 'string' || !password.length || password.length > 128) throw new HttpError(400, '帳號或密碼不正確');
    const minute = Math.floor(now()/60), window = Math.floor(now()/900);
    await consume(`login-global#${minute}`,120,(minute+2)*60);
    // The gateway supplies this header; it never appears in stored public records.
    const ip = request.headers.get('x-forwarded-for')?.split(',')[0].trim() || 'unknown';
    const salt = Deno.env.get('SUPABASE_SERVICE_ROLE_KEY');
    await consume(`login-ip#${await hash(salt + ip)}#${minute}`,90,(minute+2)*60);
    const failureKey = `login-failure#${username}#${window}`;
    const failures = (await rest('m77_rates', {key:`eq.${failureKey}`,select:'attempts'}))[0];
    if (failures?.attempts >= 5) throw new HttpError(429, '此帳號登入失敗過多，請於 15 分鐘後重試');
    const user = await account('user#' + username);
    if (!await verify(password, user) || !user.enabled) {
        await consume(failureKey,5,(window+2)*900);
        throw new HttpError(400, '帳號或密碼不正確');
    }
    await rest('m77_rates', {key:`eq.${failureKey}`}, 'DELETE');
    const token = randomToken(), expires = now()+8*3600;
    await putAccount('session#' + await hash(token), {username, expires_at:expires, credential_version:user.credential_version || 0});
    await rest('rpc/m77_cleanup', {}, 'POST', {});
    return {token, expires_at:expires, user:safeUser(user)};
}
async function changePassword(payload, user, request) {
    if (user.kind === 'teacher_demo') throw new HttpError(403, '公開教師展示帳號不開放修改密碼');
    const {old_password:old, new_password:next} = payload;
    if (typeof old !== 'string' || old.length>128 || typeof next !== 'string' || next.length<10 || next.length>128 || next === user.username) throw new HttpError(400, '新密碼需為 10–128 字，且不可等於學號');
    const window = Math.floor(now()/900);
    await consume(`password#${user.username}#${window}`,5,(window+2)*900);
    if (!await verify(old,user)) throw new HttpError(400,'原密碼不正確');
    const salt = randomHex(), value = await passwordHash(next,salt);
    const changed = await rest('rpc/m77_change_password', {}, 'POST', {p_pk:'user#'+user.username,
        p_version:user.credential_version || 0, p_salt:salt, p_hash:value});
    if (!changed) throw new HttpError(409,'密碼已變更，請重新登入');
    await rest('m77_accounts',{pk:'eq.session#'+await hash(tokenFrom(request))},'DELETE');
    return {message:'密碼已更新，請重新登入'};
}
function validateDataset(rows, core, previousCount) {
    if (!Array.isArray(rows) || rows.length < Math.max(1,previousCount*0.8) || rows.length>20000 ||
        !Array.isArray(core.rows) || core.row_count!==core.rows.length || !/^[a-f0-9]{64}$/.test(core.dataset_version))throw Error('Invalid dataset generation');
    const ids=new Set();
    for(const row of rows) {
        if(!row || typeof row.id!=='string' || !row.id || ids.has(row.id) || row.dataset_version!==core.dataset_version)throw Error('Invalid dataset identity');
        ids.add(row.id);
        if(row.coordinate_status==='verified' && (!row.geometry_type || row.geometry_type==='Point')) {
            const lat=Number(row.latitude),lon=Number(row.longitude);
            if(!String(row.latitude??'').trim() || !String(row.longitude??'').trim() || !Number.isFinite(lat)||!Number.isFinite(lon)||lat<21||lat>27||lon<118||lon>123)throw Error('Invalid verified coordinate');
        }
    }
    const free=rows.filter(row=>!speed(row));
    if(free.length!==core.rows.length)throw Error('Core snapshot count mismatch');
    const byId=new Map(free.map(row=>[row.id,row]));
    for(const row of core.rows) {
        const original=byId.get(row.id);
        if(!original || speed(row) || row.dataset_version!==core.dataset_version)throw Error('Core snapshot identity mismatch');
        for(const key of ['city','district','location','type','rules','latitude','longitude','coordinate_status','operational_status','direction']) {
            // Earlier schema-1 core snapshots omitted direction; absence means unknown, never inferred.
            if(key==='direction' && !Object.hasOwn(row,key))continue;
            if(String(row[key]??'')!==String(original[key]??''))throw Error('Core snapshot content mismatch');
        }
    }
    return rows;
}
async function refreshDataset(dataset) {
    // Access-triggered check, once per hour across instances. A rejected update keeps the last good copy.
    const epoch=now(),key='dataset-sync#'+Math.floor(epoch/3600);
    const signal=AbortSignal.timeout(6000),base='https://miracle77-web.s3.us-east-1.amazonaws.com/';
    async function record(result) {
        await rest('m77_cache',{},'POST',{key:'dataset-sync-status',data:{checked_at:new Date().toISOString(),result},expires_at:now()+7*86400});
    }
    try {
        const accepted=await rest('rpc/m77_consume',{},'POST',{p_key:key,p_limit:1,p_expires:epoch+7200});
        if(!accepted)return dataset;
        async function get(path) {
            const response=await fetch(base+path,{signal,cache:'no-store'});
            if(!response.ok)throw Error('Source unavailable');
            const body=await response.text();
            if(body.length>10000000)throw Error('Source too large');
            return JSON.parse(body);
        }
        const core=await get('assets/traffic-core.json');
        if(core.dataset_version===dataset.version){await record('unchanged');return dataset;}
        if(!/^[a-f0-9]{64}$/.test(core.dataset_version))throw Error('Invalid version');
        const rows=validateDataset(await get('data-snapshots/'+core.dataset_version+'.json'),core,dataset.rows.length);
        const changed=await rest('rpc/m77_publish_dataset',{},'POST',{p_expected:dataset.version,p_version:core.dataset_version,p_rows:rows,p_published_at:core.published_at});
        await record(changed?'updated':'retained_previous');
        return changed?{...dataset,version:core.dataset_version,rows,published_at:core.published_at}:dataset;
    } catch {
        try{await record('retained_previous');}catch{}
        return dataset;
    }
}
async function points(user) {
    const dataset = (await rest('m77_dataset',{id:'eq.current',select:'rows,version'}))[0];
    if (!dataset || !Array.isArray(dataset.rows)) throw new Error('Missing dataset');
    const latest=await refreshDataset(dataset);
    return user?.vip ? latest.rows : latest.rows.filter(row => !speed(row));
}
async function saveInsight(kind, payload, user) {
    if (kind === 'views' && (payload.consent !== true || !PAGES.has(payload.page))) throw new HttpError(400,'請確認瀏覽紀錄同意設定');
    if (kind === 'feedback' && (!Number.isInteger(payload.score) || payload.score<1 || payload.score>5 || !FEATURES.has(payload.feature) || typeof payload.comment !== 'string' || payload.comment.length>1000 || typeof payload.anonymous !== 'boolean')) throw new HttpError(400,'滿意度表單格式錯誤');
    await consume(kind === 'views' ? `views#${Math.floor(now()/60)}` : `feedback#${user.username}#${day()}`, kind === 'views'?300:3, now()+(kind==='views'?120:172800));
    const id = payload.event_id || crypto.randomUUID();
    if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id)) throw new HttpError(400,'紀錄識別碼無效');
    const timestamp = new Date().toISOString();
    const data = {created_at:timestamp,event_id:id,expires_at:now()+30*86400,
        actor:kind==='feedback'&&payload.anonymous?'':user?.username || ''};
    if (kind==='views') data.page=payload.page;
    else Object.assign(data,{score:payload.score, feature:payload.feature, comment:payload.comment.trim(), anonymous:payload.anonymous});
    await rest('m77_insights',{},'POST',{pk:kind+'#'+day(),sk:timestamp+'#'+id,data});
    return {saved:true,receipt:id,message:'感謝回饋，已送至管理後台'};
}
async function records(url, user) {
    if (!isAdmin(user)) throw new HttpError(403,'此帳號沒有後台權限');
    const kind=url.searchParams.get('kind') || 'views', date=url.searchParams.get('date') || day();
    const oldest=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Taipei'}).format(new Date(Date.now()-29*86400000));
    if (!['views','feedback'].includes(kind) || !/^\d{4}-\d{2}-\d{2}$/.test(date) || date<oldest || date>day()) throw new HttpError(400,'查詢日期超出保留範圍');
    const pk=kind+'#'+date;
    const query={pk:'eq.'+pk,select:'sk,data',order:'sk.desc',limit:'51','data->>expires_at':'gt.'+now()};
    const cursor=url.searchParams.get('cursor');
    if (cursor) {
        if(cursor.length>512)throw new HttpError(400,'分頁游標無效');
        let value;
        try {value=JSON.parse(atob(cursor.replace(/-/g,'+').replace(/_/g,'/')));}catch{throw new HttpError(400,'分頁游標無效');}
        if(value.pk!==pk || typeof value.sk!=='string' || !/^[0-9T:.Z+\-]+#[a-f0-9-]{36}$/i.test(value.sk))throw new HttpError(400,'分頁游標無效');
        query.sk='lt.'+value.sk;
    }
    const rows=await rest('m77_insights',query), more=rows.length>50, shown=rows.slice(0,50);
    const keys=kind==='views'?['created_at','page','actor']:['created_at','score','feature','comment','anonymous','actor'];
    return {rows:shown.map(row=>Object.fromEntries(keys.map(key=>[key,row.data[key] ?? '']))),
        cursor:more?base64url(JSON.stringify({pk,sk:shown.at(-1).sk})):null};
}
const ADMIN_NAMES = ["西區南屯區","三地門鄉","名間鄉鎮","太麻里鄉","斗六市鎮","線新園鄉","線車城鄉","七堵區","七股區","三峽區","三星鄉","三民區","三灣鄉","三義鄉","三芝區","三重區","下營區","中和區","中埔鄉","中壢區","中寮鄉","中山區","中正區","中西區","九如鄉","二崙鄉","二林鎮","二水鄉","五結鄉","五股區","仁德區","仁愛區","仁愛鄉","仁武區","伸港鄉","佳冬鄉","佳里區","信義區","信義鄉","元長鄉","光復鄉","內埔鄉","內湖區","內門區","八德區","八里區","公館鄉","六甲區","六腳鄉","六龜區","冬山鄉","前金區","前鎮區","北屯區","北投區","北斗鎮","北港鎮","北竿鄉","北門區","卑南鄉","卓蘭鎮","南化區","南屯區","南州鄉","南庄鄉","南投市","南投縣","南港區","南澳鄉","南澳鎮","南竿鄉","口湖鄉","古坑鄉","吉安鄉","名間鄉","后里區","和美鎮","員山鄉","員林市","善化區","嘉義市","嘉義縣","四湖鄉","國姓鄉","土城區","土庫鎮","坪林區","埔心鄉","埔里鎮","埔鹽鄉","埤頭鄉","基隆市","士林區","壯圍鄉","壽豐鄉","外埔區","大內區","大同區","大園區","大城鄉","大埤鄉","大安區","大寮區","大村鄉","大林鎮","大樹區","大武鄉","大湖鄉","大溪區","大甲區","大社區","大里區","大雅區","太保市","太平區","學甲區","安南區","安定區","安平區","安樂區","官田區","宜蘭市","宜蘭縣","富里鄉","寶山鄉","小港區","屏東市","屏東縣","岡山區","峨眉鄉","崁頂鄉","崙背鄉","左營區","左鎮區","平溪區","平鎮區","彌陀區","彰化市","彰化縣","後壁區","後龍鎮","復興區","恆春鎮","成功鎮","文山區","斗六市","斗南鎮","新化區","新北市","新園鄉","新城鄉","新埔鎮","新埤鄉","新屋區","新市區","新店區","新港鄉","新營區","新竹市","新竹縣","新莊區","新豐鄉","旗山區","旗津區","暖暖區","朴子市","杉林區","東勢區","東勢鄉","東山區","東港鎮","東石鄉","松山區","板橋區","枋寮鄉","枋山鄉","林內鄉","林口區","林園區","林邊鄉","柳營區","桃園區","桃園市","梅山鄉","梧棲區","楊梅區","楠梓區","楠西區","樹林區","橋頭區","橫山鄉","歸仁區","民雄鄉","水上鄉","水林鄉","水里鄉","永和區","永安區","永康區","永靖鄉","汐止區","沙鹿區","泰山區","淡水區","深坑區","清水區","湖內區","湖口鄉","湖西鄉","溪州鄉","溪湖鎮","滿州鄉","潭子區","潮州鎮","澎湖縣","烈嶼鄉","烏日區","燕巢區","獅子鄉","獅潭鄉","玉井區","玉里鎮","瑞穗鄉","瑞芳區","瑪家鄉","田中鎮","田寮區","田尾鄉","番路鄉","白沙鄉","白河區","石岡區","石碇區","石門區","礁溪鄉","社頭鄉","神岡區","福興鄉","秀林鄉","秀水鄉","竹北市","竹南鎮","竹塘鄉","竹山鎮","竹東鎮","竹田鄉","線西鄉","羅東鎮","美濃區","臺中市","臺北市","臺南市","臺東市","臺東縣","臺西鄉","芎林鄉","芬園鄉","花壇鄉","花蓮市","花蓮縣","芳苑鄉","苑裡鎮","苓雅區","苗栗市","苗栗縣","茄萣區","草埔鄉","草屯鎮","莿桐鄉","萬丹鄉","萬巒鄉","萬華區","萬里區","蘆洲區","蘆竹區","蘇澳鎮","虎尾鎮","褒忠鄉","西屯區","西嶼鄉","西港區","西螺鎮","觀音區","豐原區","豐濱鄉","貢寮區","路竹區","車城鄉","通霄鎮","造橋鄉","連江縣","達仁鄉","里港鄉","金城鎮","金寧鄉","金山區","金沙鎮","金湖鎮","金門縣","銅鑼鄉","長治鄉","長濱鄉","關山鎮","關廟區","關西鎮","阿蓮區","集集鎮","雙溪區","雲林縣","霧峰區","頭份市","頭城鎮","頭屋鄉","香山區","馬公市","高樹鄉","高雄市","魚池鄉","鳥松區","鳳山區","鳳林鎮","鶯歌區","鹽埔鄉","鹽水區","鹿港鎮","鹿草鄉","鹿谷鄉","鹿野鄉","麥寮鄉","麻豆區","鼓山區","龍井區","龍崎區","龍潭區","龜山區","中區","北區","南區","東區","西區"];
function placeQuery(text) {
    let value=text.trim().replaceAll('台','臺').replace(/\s+/g,' ');
    for(let pass=0;pass<3;pass++) {
        const updated=value.split(' ').map(part=>{
            for(const name of ADMIN_NAMES) {
                if(part.startsWith(name)&&part.length>name.length)return name+' '+part.slice(name.length);
                const stem=name.slice(0,-1);
                if(stem.length>=2&&part.startsWith(stem)&&part.length>stem.length&&!/[路街道段巷弄區鄉鎮市縣 ]/.test(part[stem.length]))return stem+' '+part.slice(stem.length);
            }
            return part;
        }).join(' ');
        if(updated===value)break;
        value=updated;
    }
    return value;
}
function xmlText(value) {
    return value.replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g,'$1').replace(/&(?:amp|lt|gt|quot|apos|#\d+|#x[a-f0-9]+);/gi,entity=>{
        const known={'&amp;':'&','&lt;':'<','&gt;':'>','&quot;':'"','&apos;':"'"};
        if(known[entity])return known[entity];
        const number=entity.startsWith('&#x')?parseInt(entity.slice(3,-1),16):parseInt(entity.slice(2,-1),10);
        return number>0&&number<=0x10ffff?String.fromCodePoint(number):'';
    }).trim();
}
async function addresses(text) {
    const response=await fetch('https://api.nlsc.gov.tw/MapSearch/QuerySearch',{
        method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded','Referer':'https://maps.nlsc.gov.tw/T09/mapshow.action','Origin':'https://maps.nlsc.gov.tw'},
        body:new URLSearchParams({word:encodeURI(text),feedback:'XML',center:'120.959121,23.682531'}),signal:AbortSignal.timeout(12000)
    });
    if(!response.ok)throw Error('Address service unavailable');
    const xml=await response.text();
    if(xml.length>500000)throw Error('Address response too large');
    const results=[];
    for(const match of xml.matchAll(/<ITEM\b[^>]*>([\s\S]*?)<\/ITEM>/gi)) {
        const content=match[1].match(/<CONTENT(?:\s[^>]*)?>([\s\S]*?)<\/CONTENT>/i);
        const location=match[1].match(/<LOCATION(?:\s[^>]*)?>([\s\S]*?)<\/LOCATION>/i);
        if(!content||!location)continue;
        const position=xmlText(location[1]).split(',').map(Number);
        if(position.length===2&&position.every(Number.isFinite)&&position[0]>=118&&position[0]<=123&&position[1]>=21&&position[1]<=27)results.push({label:xmlText(content[1]),position,source:'國土測繪中心'});
    }
    return results;
}
async function businesses(text) {
    const url='https://photon.komoot.io/api/?'+new URLSearchParams({q:placeQuery(text),limit:'8',bbox:'118,21,123,27'});
    const response=await fetch(url,{headers:{'User-Agent':'Miracle77/1.0','Accept':'application/json'},signal:AbortSignal.timeout(12000)});
    if(!response.ok)throw Error('Business search unavailable');
    const data=await response.json();
    return (data.features || []).filter(f=>f.geometry?.type==='Point'&&f.geometry.coordinates[0]>=118&&f.geometry.coordinates[0]<=123&&f.geometry.coordinates[1]>=21&&f.geometry.coordinates[1]<=27).map(f=>{
        const p=f.properties || {};
        return {label:[p.name,p.state,p.city,p.district,p.street,p.housenumber].filter(Boolean).filter((v,i,a)=>a.indexOf(v)===i).join(' '),position:f.geometry.coordinates,source:'OpenStreetMap / Photon'};
    });
}
async function places(payload) {
    const text=String(payload.text || '').trim();
    if(text.length<2||text.length>80)throw new HttpError(400,'請輸入 2–80 字的地點或地址');
    const key='places#'+await hash(placeQuery(text));
    const cached=(await rest('m77_cache',{key:'eq.'+key,select:'data,expires_at'}))[0];
    if(cached&&cached.expires_at>now())return cached.data;
    await consume('places-day#'+day(),120,now()+86400);
    await consume('places-second#'+Math.floor(now()),1,now()+2);
    const [addressResult,businessResult]=await Promise.allSettled([addresses(text),businesses(text)]);
    const warnings=[];
    let addressRows=addressResult.status==='fulfilled'?addressResult.value:[];
    const businessRows=businessResult.status==='fulfilled'?businessResult.value:[];
    if(addressResult.status==='rejected')warnings.push('地址搜尋暫時無法使用');
    if(businessResult.status==='rejected')warnings.push('店家搜尋暫時無法使用；可使用地圖選點');
    const isAddress=/\d+.*號|路口/.test(text);
    if(!isAddress) {
        const terms=placeQuery(text).normalize('NFKC').toLowerCase().split(' ');
        addressRows=addressRows.filter(row=>terms.every(term=>row.label.normalize('NFKC').replaceAll('台','臺').toLowerCase().includes(term)));
    }
    const results=(isAddress?[...addressRows,...businessRows]:[...businessRows,...addressRows]).slice(0,10);
    const result={results,provider:'國土測繪中心＋OpenStreetMap / Photon',warnings};
    if(results.length&&!warnings.length)await rest('m77_cache',{},'POST',{key,data:result,expires_at:now()+86400});
    return result;
}

async function handle(request) {
    const url=new URL(request.url), path=url.pathname.replace(/^.*\/miracle77\/?/,'').replace(/\/$/,''), method=request.method;
    if (path==='health' && method==='GET') {
        const teacher=await account('user#jdwang');
        if(!teacher?.enabled || !teacher.vip)throw new Error('Class demo unavailable');
        return {status:'ok',provider:'Supabase'};
    }
    if(method==='GET' && path.startsWith('official-sources/'))return officialSource(path.slice('official-sources/'.length));
    if(method==='GET' && path==='dataset-status') {
        const dataset=(await rest('m77_dataset',{id:'eq.current',select:'version,published_at'}))[0];
        const sync=(await rest('m77_cache',{key:'eq.dataset-sync-status',select:'data'}))[0]?.data;
        return {dataset_version:dataset?.version,published_at:dataset?.published_at,synchronization:sync||null,check_policy:'access-triggered, at most once per hour'};
    }
    let payload={};
    if (method==='POST') {
        const text=await request.text();
        if(text.length>8192)throw new HttpError(400,'請求過長');
        try{payload=JSON.parse(text || '{}');}catch{throw new HttpError(400,'請求格式錯誤');}
        if(!payload || Array.isArray(payload) || typeof payload!=='object')throw new HttpError(400,'請求格式錯誤');
    }
    if(path==='reset-password' && method==='POST'){
        const {username,code,password}=payload;
        if(typeof username!=='string'||!/^[0-9]{8,10}$/.test(username)||typeof code!=='string'||!/^[a-f0-9]{32}$/.test(code))
            throw new HttpError(400,'請確認學號和重設碼');
        if(typeof password!=='string'||password.length<10||password.length>128||password===username)
            throw new HttpError(400,'請設定 10 至 128 字的新密碼，不能與學號相同');
        const w=Math.floor(now()/900);
        await consume('recovery-global#'+w,120,(w+2)*900);
        await consume('recovery#'+username+'#'+w,8,(w+2)*900);
        const salt=randomHex();
        const ok=await rest('rpc/m77_redeem',{},'POST',{p_pk:'user#'+username,p_digest:await hash(code),p_hash:await passwordHash(password,salt),p_salt:salt});
        if(!ok)throw new HttpError(400,'重設碼無效或已過期，請重新申請');
        return {message:'密碼已更新，請使用新密碼登入'};
    }
    if(path==='login' && method==='POST')return login(payload,request);
    if(path==='places' && method==='POST')return places(payload);
    const user=await currentUser(request);
    if(path==='points' && method==='GET')return points(user);
    if(path==='activity' && method==='POST')return saveInsight('views',payload,user);
    if(!user)throw new HttpError(401,'請先登入');
    if(path==='assistant' && method==='POST'){
        const q=typeof payload.question==='string'?payload.question.trim():'';
        if(!q||q.length>300||/\d{8,}|@|密碼是|[0-9]{2,3}\.\d{4,}/.test(q))throw new HttpError(400,'請輸入 300 字內的問題，勿提供帳密、座標或個資。');
        await consume('ai-user#'+user.username+'#'+day(),12,now()+172800);
        await consume('ai-total#'+day(),120,now()+172800);
        const key=await rest('rpc/m77_ai_key',{},'POST',{});
        const r=await fetch('https://integrate.api.nvidia.com/v1/chat/completions',{
            method:'POST',signal:AbortSignal.timeout(30000),headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},
            body:JSON.stringify({model:'nvidia/nemotron-3.5-lightning-30b-a3b',max_tokens:1024,temperature:0.2,
            messages:[{role:'system',content:'你是奇蹟77網站操作助理，只用繁體中文簡短回答網站相關問題。免費可查科技執法與縣市，VIP 可查固定測速及全部展示。起終點可搜尋或地圖選點。沿線提供100、300、500公尺候選，標示方向與偏離，不代表必經。附近提醒需前景定位。未核實座標不放圖釘。移動式為公告路段。你無法查即時設備、個資、帳號權限或現場狀況，不猜測，不提供規避執法建議，資料以官方及路標為準。'}, {role:'user',content:q}]})});
        if(!r.ok)throw new HttpError(503,'模型忙碌，請稍後重試');
        const answer=(await r.json()).choices?.[0]?.message?.content?.trim();
        if(!answer)throw new HttpError(503,'未取得完整回答，請換個問法');
        return {answer};
    }
    if(path==='me' && method==='GET')return {user:safeUser(user)};
    if(path==='logout' && method==='POST') {
        await rest('m77_accounts',{pk:'eq.session#'+await hash(tokenFrom(request))},'DELETE');
        return {message:'已登出'};
    }
    if(path==='password' && method==='POST')return changePassword(payload,user,request);
    if(path==='feedback' && method==='POST')return saveInsight('feedback',payload,user);
    if(path==='admin/records' && method==='GET')return records(url,user);
    throw new HttpError(404,'找不到此功能');
}
async function serve(request) {
    const origin=request.headers.get('Origin');
    const headers={'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store',Vary:'Origin, Authorization',
        'Access-Control-Allow-Headers':'authorization, content-type, apikey, x-client-info',
        'Access-Control-Allow-Methods':'GET, POST, OPTIONS'};
    if(origin && !ORIGINS.has(origin))return new Response(JSON.stringify({error:'不允許此網站來源'}),{status:403,headers});
    if(origin)headers['Access-Control-Allow-Origin']=origin;
    if(request.method==='OPTIONS')return new Response(null,{status:204,headers});
    try{return new Response(JSON.stringify(await handle(request)),{status:200,headers});}
    catch(error){
        return new Response(JSON.stringify({error:error instanceof HttpError?error.message:'服務暫時無法使用，請稍後重試'}),{status:error instanceof HttpError?error.status:503,headers});
    }
}
if (typeof Deno!=='undefined' && import.meta.main) Deno.serve(serve);
export {passwordHash, verify, safeUser, speed, serve, validateDataset};

const OFFICIAL_CSV = {
    chiayi_county_speed:'https://ws-tm.cyhg.gov.tw/001/Upload/1330/relfile/13620/248277/fbeb26a9-8a31-4162-96f5-22ab1b99c32a.csv',
    chiayi_county_tech:'https://ws-tm.cyhg.gov.tw/001/Upload/1330/relfile/13620/256051/b66743e4-ca79-4ae3-a14f-6a2a42b1b103.csv',
    pingtung_tech:'https://www-ws.pthg.gov.tw/Upload/2015pthg/0/relfile/0/0/6a3e921a-ff5f-4de3-90ab-1d2094ad1170.csv'
};
async function officialSource(name) {
    const source=OFFICIAL_CSV[name];
    if(!source)throw new HttpError(404,'Unregistered official source');
    const key='official-source#'+name;
    const cached=(await rest('m77_cache',{key:'eq.'+key,select:'data,expires_at'}))[0];
    if(cached && cached.expires_at>now())return cached.data;
    await consume('official-source#'+name+'#'+day(),24,now()+172800);
    try {
    const response=await fetch(source,{redirect:'error',signal:AbortSignal.timeout(12000)});
    if(!response.ok)throw new HttpError(503,'Official source unavailable');
    const reader=response.body.getReader();let size=0,chunks=[];
    while(true){const next=await reader.read();if(next.done)break;size+=next.value.length;if(size>1000000){await reader.cancel();throw new HttpError(503,'Invalid source size');}chunks.push(next.value);}
    if(!size)throw new HttpError(503,'Empty official source');
    const bytes=new Uint8Array(size);let offset=0;
    for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length;}
    const prefix=new TextDecoder().decode(bytes.slice(0,500)).toLowerCase();
    if(prefix.includes('<html') || prefix.includes('<!doctype html'))throw new HttpError(503,'Invalid official source');
    const sha256=hex(await crypto.subtle.digest('SHA-256',bytes));
    let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
    const data={source_url:source,checked_at:new Date().toISOString(),sha256,body:btoa(binary)};
    await rest('m77_cache',{},'POST',{key,data,expires_at:now()+3600});
    return data;
    } catch {
        const receiptUrl='https://raw.githubusercontent.com/rich1688888888/AWS-Miracle77/refs/heads/codex/source-recovery/source-mirrors/'+name+'.json';
        const response=await fetch(receiptUrl,{signal:AbortSignal.timeout(8000)});
        if(!response.ok)throw new HttpError(503,'Official source unavailable');
        const text=await response.text();
        if(text.length>1500000)throw new HttpError(503,'Invalid receipt size');
        const receipt=JSON.parse(text),age=(Date.now()-Date.parse(receipt.checked_at))/1000;
        if(receipt.source_url!==source || !Number.isFinite(age) || age<0 || age>72*3600 || !/^[a-f0-9]{64}$/.test(receipt.sha256))throw new HttpError(503,'Unverified official receipt');
        const bytes=Uint8Array.from(atob(receipt.body),c=>c.charCodeAt(0));
        if(!bytes.length || bytes.length>1000000 || hex(await crypto.subtle.digest('SHA-256',bytes))!==receipt.sha256)throw new HttpError(503,'Official receipt checksum mismatch');
        const data={...receipt,retrieval_mode:'github_verified_official_receipt'};
        await rest('m77_cache',{},'POST',{key,data,expires_at:now()+Math.min(3600,Math.floor(72*3600-age))});
        return data;
    }
}
