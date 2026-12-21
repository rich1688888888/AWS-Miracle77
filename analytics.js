(() => {
    const $=id=>document.getElementById(id);
    const text=value=>String(value??'').trim();
    const esc=value=>text(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    let all=[];
    let sourceNote='';
    const speed=row=>/測速/.test(row.type||'')&&!/多功能|租賃/.test(row.type||'');
    const eligible=row=>row.record_role!=='group'&&row.equipment_mode!=='mobile'&&!['planned','announcement_only'].includes(row.operational_status);
    const mapped=row=>row.coordinate_status==='verified'&&(row.geometry_type||'Point')==='Point'&&
        Number(row.latitude)>=21&&Number(row.latitude)<=27&&Number(row.longitude)>=118&&Number(row.longitude)<=123;
    function count(rows,key){const result=new Map();for(const row of rows){const value=text(key(row))||'未註明';result.set(value,(result.get(value)||0)+1);}return [...result].sort((a,b)=>b[1]-a[1]);}
    function bars(element,items){const shown=items.slice(0,10),max=shown[0]?.[1]||1;element.innerHTML=shown.length?shown.map(([name,n])=>`<div class="bar-row"><div class="bar-label" title="${esc(name)}">${esc(name)}</div><div class="track"><div class="fill" style="width:${n/max*100}%"></div></div><div class="bar-value">${n.toLocaleString()}</div></div>`).join(''):'<div class="state">沒有符合條件的資料</div>';}
    function rules(row){const value=[row.type,row.rules].map(text).join(' ');const matches=[[/超速|測速|速限/,'超速／測速'],[/紅燈/,'闖紅燈'],[/停車|違停/,'違規停車'],[/行人|停讓/,'行人停讓'],[/標誌|標線|車道/,'標誌標線／車道'],[/轉彎|方向燈|左轉|右轉/,'轉彎／方向燈']].filter(([pattern])=>pattern.test(value)).map(([,label])=>({label}));return matches.length?matches:[{label:'其他科技執法'}];}
    function render(){let rows=all.filter(eligible);const city=$('analytics-city').value,type=$('analytics-type').value;if(city)rows=rows.filter(r=>r.city===city);if(type!=='all')rows=rows.filter(r=>speed(r)===(type==='speed'));const districts=count(rows,r=>`${text(r.city)}｜${text(r.district)||'未註明'}`);$('kpi-records').textContent=rows.length.toLocaleString();$('kpi-mapped').textContent=rows.filter(mapped).length.toLocaleString();$('kpi-cities').textContent=new Set(rows.map(r=>r.city).filter(c=>c&&c!=='國道及其他道路')).size;$('kpi-district').textContent=districts[0]?.[0].split('｜')[1]||'—';bars($('city-chart'),count(rows,r=>r.city));bars($('rule-chart'),count(rows.flatMap(rules),r=>r.label));$('district-table').innerHTML=districts.slice(0,20).map(([name,n],i)=>{const [c,d]=name.split('｜'),subset=rows.filter(r=>text(r.city)===c&&(text(r.district)||'未註明')===d),m=subset.filter(mapped).length;return`<tr><td>${i+1}</td><td>${esc(c)}</td><td>${esc(d)}</td><td>${n}</td><td>${m}</td><td>${Math.round(m/n*100)}%</td></tr>`;}).join('');$('analytics-meta').textContent=sourceNote+` 符合條件 ${rows.length.toLocaleString()} 筆；不含移動公告、尚未啟用與群組列。版本 ${text(all[0]?.dataset_version).slice(0,10)}`;}
    function showData(coreOnly) {
        const type=$('analytics-type');
        for (const option of type.options) option.disabled=coreOnly&&option.value!=='tech';
        if(coreOnly)type.value='tech';
        const selected=$('analytics-city').value;
        const cities=[...new Set(all.map(r=>text(r.city)).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'zh-TW'));
        $('analytics-city').innerHTML='<option value="">全部縣市</option>'+cities.map(c=>`<option value="${esc(c)}">${esc(c)}</option>`).join('');
        if(cities.includes(selected))$('analytics-city').value=selected;
        render();
        $('dashboard').hidden=false;
    }
    let requestId=0;
    async function load() {
        const ticket=++requestId;
        const requestedType=$('analytics-type').value;
        $('loading').hidden=false;
        $('error').hidden=true;
        try {
            const snapshot=await window.MIRACLE77_DATA.loadCore();
            if(ticket!==requestId)return;
            all=snapshot.rows;
            sourceNote="點位快照（非即時） · "+window.MIRACLE77_DATA.describe(snapshot)+' 目前統計範圍為免費核心。';
            showData(true);
            $('loading').hidden=true;
            try {
                const auth=window.MIRACLE77_AUTH;
                await auth?.ready;
                if(ticket!==requestId||!auth?.user?.vip)return;
                const response=await fetch(auth.pointsUrl,{
                    headers:auth.headers(),cache:'no-store',signal:AbortSignal.timeout(8000)
                });
                if(ticket!==requestId||!auth.user?.vip)return;
                if(response.status===401){auth.expire();return;}
                if(!response.ok)throw Error('HTTP '+response.status);
                const rows=await response.json();
                if(ticket!==requestId)return;
                if(!auth.user?.vip)return;
                if(!Array.isArray(rows)||!rows.length)throw Error('資料格式錯誤');
                all=rows;
                sourceNote='完整點位統計（非即時） · '+(all[0]?.published_at?'發布日 '+String(all[0].published_at).slice(0,10):'此版本未提供發布日期');
                $('analytics-type').value=requestedType;
                showData(false);
            } catch(error) {
                if(ticket!==requestId)return;
                sourceNote+=' 會員點位暫時無法讀取，可按重新整理重試。';
                render();
            }
        } catch(error) {
            if(ticket!==requestId)return;
            $('error').textContent=`資料快照無法讀取（${error.message}），請檢查網路並重試。`;
            $('error').hidden=false;
        } finally {
            if(ticket===requestId)$('loading').hidden=true;
        }
    }
    document.addEventListener('auth-changed',()=>{
        all=[];
        sourceNote='';
        showData(true);
        $('dashboard').hidden=true;
        $('analytics-meta').textContent='';
        load();
    });
    $('analytics-city').addEventListener('change',render);$('analytics-type').addEventListener('change',render);$('analytics-refresh').addEventListener('click',load);load();
})();
