document.addEventListener('DOMContentLoaded', () => {
    const status=document.getElementById('tickets-status'), period=document.getElementById('tickets-period');
    const unit=document.getElementById('tickets-unit'), body=document.getElementById('tickets-body');
    const coverage=document.getElementById('tickets-coverage');
    const counties=['基隆市','臺北市','新北市','桃園市','新竹市','新竹縣','苗栗縣','臺中市','彰化縣','南投縣','雲林縣','嘉義市','嘉義縣','臺南市','高雄市','屏東縣','宜蘭縣','花蓮縣','臺東縣','澎湖縣','金門縣','連江縣'];
    const countyOf=u=>{const name=u.replace(/台/g,'臺');return counties.find(c=>name.includes(c))||counties.find(c=>name.startsWith(c.slice(0,2)));};
    const escape=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const retry=document.createElement('button');
    retry.type='button';
    retry.className='refresh';
    retry.textContent='重試載入舉發統計';
    retry.hidden=true;
    status.after(retry);
    async function load(){
        if(retry.disabled)return;
        const manual=!retry.hidden;
        retry.disabled=true;
        body.setAttribute('aria-busy','true');
        status.textContent='讀取官方統計中…';
        body.innerHTML='<tr><td colspan="5">正在載入統計資料…</td></tr>';
        period.disabled=unit.disabled=true;
        try {
            const response=await fetch('assets/ticket-stats.json',{cache:'no-store',signal:AbortSignal.timeout(12000)});
            if(!response.ok) throw new Error('官方舉發統計暫時無法載入');
            const data=await response.json();
            if(!Array.isArray(data?.rows)||data.rows.some(r=>!r||
                !/^\d{4}-(0[1-9]|1[0-2])$/.test(r.period)||typeof r.unit!=='string'||
                typeof r.location!=='string'||!Number.isSafeInteger(r.count)||r.count<0)){
                throw Error('統計資料格式異常，暫停顯示以免誤讀。');
            }
            const periods=[...new Set(data.rows.map(r=>r.period))].sort().reverse();
            if(!periods.length)throw Error('目前沒有已公布的統計資料');
            const date=new Date(data.retrieved_at||NaN);
            const checked=Number.isNaN(date.getTime())?'未知':date.toLocaleDateString('zh-TW',{timeZone:'Asia/Taipei'});
            period.disabled=unit.disabled=false;
            period.innerHTML=periods.map(p=>`<option>${escape(p)}</option>`).join('');
            function render(reset=false) {
                const monthly=data.rows.filter(r=>r.period===period.value);
                const units=[...new Set(monthly.map(r=>r.unit))].sort();
                if(reset) unit.innerHTML='<option value="">所有已公布單位</option>'+units.map(u=>`<option>${escape(u)}</option>`).join('');
                const selected=monthly.filter(r=>!unit.value||r.unit===unit.value).sort((a,b)=>b.count-a.count);
                const dates=selected.map(r=>r.date).filter(d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&d.slice(0,7)===period.value).sort();
                const [year,month]=period.value.split('-').map(Number);
                const monthEnd=new Date(Date.UTC(year,month,0)).getUTCDate();
                const last=dates[dates.length-1];
                const range=!last?'未知':dates[0]===last?last:dates[0]+' 至 '+last;
                const warning=dates.length!==selected.length?'部分日期未知，無法判定完整性':Number(last.slice(-2))<monthEnd?'尚未涵蓋月底，請勿當作整月總數':'各地點累計截止日可能不同';
                document.getElementById('ticket-age').textContent=
                    '統計月份 '+period.value+'（非即時）｜所選資料公布日 '+range+'。'+warning+'。';
                body.closest('.table-wrap').scrollTop=0;
                status.textContent=`最新收錄月份 ${periods[0]} ｜ 擷取日 ${checked}。所選 ${selected.length} 筆合計 ${selected.reduce((s,r)=>s+r.count,0).toLocaleString()} 件${selected.length>50?'，表格只列前 50 筆':''}。`;
                const covered=new Set(monthly.map(r=>countyOf(r.unit)).filter(Boolean));
                coverage.textContent=`所選月份有收錄 ${covered.size}／22 縣市；未收錄（不代表 0 件）：${counties.filter(c=>!covered.has(c)).join('、')}。`;
                body.innerHTML=selected.slice(0,50).map((r,i)=>`<tr><td>${i+1}</td><td>${escape(r.unit)}</td><td>${escape(r.location)}</td><td>${r.count.toLocaleString()}</td><td>${escape(r.date)}</td></tr>`).join('');
            }
            render(true);
            period.onchange=()=>render(true);
            unit.onchange=()=>render();
            retry.hidden=true;
            if(manual)period.focus();
        } catch(error) {
            period.disabled=unit.disabled=true;
            status.textContent=error.name==='TimeoutError'?'統計載入逾時，請重試。':
                error.name==='TypeError'?'無法連線，請檢查網路後重試。':
                error.name==='SyntaxError'?'無法解析統計資料，請稍後重試。':error.message;
            body.innerHTML='<tr><td colspan="5">目前無法顯示統計，不代表舉發件數為零。</td></tr>';
            retry.hidden=false;
        } finally {
            body.setAttribute('aria-busy','false');
            retry.disabled=false;
        }
    }
    retry.onclick=load;
    load();
});

document.addEventListener('DOMContentLoaded',()=>{
 const $=id=>document.getElementById(id);
 const period=$('speed-period'),city=$('speed-city'),status=$('speed-status'),retry=$('speed-retry');
 if(!period)return;
 const sources={annual:['警政署年報','https://data.gov.tw/dataset/39362'],ty:['桃園市月報','https://statbas.tycg.gov.tw/SDBTool/StatDBAPIQuery/EffectiveComplexSpecification?cuid=15180&periodNo=M'],kh:['高雄市月報','https://kcpd.kcg.gov.tw/cp.aspx?n=26D8684A20E186A9']};
 const row=(values,tag='td')=>{
  const tr=document.createElement('tr');
  for(const value of values){const cell=document.createElement(tag);cell.textContent=value;tr.append(cell)}
  return tr;
 };
 const fmt=n=>Number.isSafeInteger(n)?n.toLocaleString('zh-TW'):'未收錄';
 async function load(){
  retry.disabled=true;
  try{
   const response=await fetch('assets/speed-city.json',{cache:'no-cache',signal:AbortSignal.timeout(12000)});
   if(!response.ok)throw Error();
   const data=await response.json();
   const records=Object.values(data.sources).flatMap(s=>s.rows||[]);
   const dates=[...new Set(records.map(r=>r.period))].sort().reverse();
   const years=dates.filter(d=>d.length===4),months=dates.filter(d=>d.length===7);
   if(!dates.length||data.cities.length!==22)throw Error();
   const latest=months[0]||years[0];
   const timeline=months.length?Array.from({length:Number(latest.slice(5))},(_,i)=>latest.slice(0,5)+String(Number(latest.slice(5))-i).padStart(2,'0')):[];
   const allMonths=[...new Set([...timeline,...months])];
   period.replaceChildren(...[...years,...allMonths].map(d=>new Option(d.length===4?d+' 全年':d,d)));
   city.replaceChildren(new Option('全部縣市',''),...data.cities.map(c=>new Option(c,c)));
   city.disabled=period.disabled=false;
   function render(){
    const annual=period.value.length===4;
    const list=records.filter(r=>r.period===period.value);
    const selected=city.value;
    const cells=(c,p)=>{
     const r=records.find(x=>x.city===c&&x.period===p);
     return annual?[c,fmt(r?.normal),fmt(r?.severe)]:[selected?p:c,fmt(r?.count)];
    };
    const order=selected&&!annual?[period.value,...allMonths.filter(m=>m!==period.value)]:[];
    const lines=selected?(annual?[cells(selected,period.value)]:order.map(m=>cells(selected,m))):data.cities.map(c=>cells(c,period.value));
    $('speed-head').replaceChildren(row(annual?['縣市','一般超速（件）','嚴重超速（件）']:[selected?'月份':'縣市','違反速限（件）'],'th'));
    $('speed-rows').replaceChildren(...lines.map(v=>row(v)));
    const panel=$('speed-rows').closest('.table-wrap');
    panel.scrollTop=0;
    status.textContent=(selected&&!annual?selected+' 各月明細。':'')+period.value+' 收錄 '+list.length+'／22 縣市。'+(months.length?'最新月報 '+months[0]+'。':'')+'來源檢查日 '+new Date(data.checked_at).toLocaleDateString('zh-TW',{timeZone:'Asia/Taipei'});
   }
   $('speed-links').replaceChildren();
   for(const [key,[label,url]] of Object.entries(sources)){
    const s=data.sources[key],link=document.createElement('a');
    link.href=url;link.textContent=label;link.target='_blank';link.rel='noopener';
    const last=s?.rows?.map(r=>r.period).sort().pop();
    const p=document.createElement('p');
    p.append(link,' · '+(last||'未收錄')+(s?.status==='ok'?'':s?.status==='retained'?'（更新失敗，保留前次）':'（未取得）'));
    $('speed-links').append(p);
   }
   period.onchange=render;
   city.onchange=render;
   render();retry.hidden=true;
  }catch{status.textContent='縣市統計暫時無法載入，下方地點排行仍可獨立查詢。';retry.hidden=false}
  finally{retry.disabled=false}
 }
 retry.onclick=load;load();
});
