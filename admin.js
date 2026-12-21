document.addEventListener('DOMContentLoaded',async()=>{
    const auth=window.MIRACLE77_AUTH,$=id=>document.getElementById(id);
    const state={views:{rows:[],cursor:null},feedback:{rows:[],cursor:null}};
    let accessVersion=0;
    const localDate=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Taipei'}).format(new Date());
    const time=value=>new Date(value).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'});
    const pages={'index.html':'專案首頁','map.html':'科技執法地圖','analytics.html':'罰單熱區分析','architecture.html':'AWS 架構說明','poc.html':'POC 概念驗證','budget.html':'預算經費評估','log.html':'專題工作紀錄','feedback.html':'滿意度表單','admin.html':'管理後台'};
    const features={map:'地圖點位',route:'沿線查詢',nearby:'附近提醒',search:'店家與地址搜尋',overall:'整體網站'};
    $('admin-date').value=localDate();$('admin-date').max=localDate();
    $('admin-date').min=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Taipei'}).format(new Date(Date.now()-29*86400000));
    const panel=document.createElement('section');
    panel.className='card';
    panel.innerHTML='<h2>雲端服務狀態</h2><p id="ops-health" role="status"></p><p id="ops-backup"></p><p>以上為最近一次快照，與查詢日期無關。備份成功不代表已完成還原演練。</p><a href="poc.html#final-api-panel">測試 API</a> · <a href="https://us-east-1.console.aws.amazon.com/cloudwatch/home?region=us-east-1#logsV2:log-groups/log-group/$252Faws$252Flambda$252FMiracle77FinalApi" target="_blank" rel="noopener">查看 Lambda 日誌（需 AWS 權限）</a><h2>所選日期的頁面瀏覽排行</h2><ol id="ops-ranking"></ol>';
    $('admin-dashboard').firstElementChild.after(panel);
    let generation=0;
    async function monitor(){
        const key=++generation;
        await Promise.all(['health','backup'].map(async kind=>{
            const target=$('ops-'+kind), label=kind==='health'?'健康檢查':'每日備份';
            target.textContent=label+'讀取中…';
            try{
                const response=await fetch('assets/'+kind+'-status.json',{cache:'no-store',signal:AbortSignal.timeout(10000)});
                if(!response.ok)throw Error();
                const d=await response.json();
                if(key!==generation||!auth.user?.admin)return;
                const at=kind==='health'?d.checked_at:d.last_success_at;
                if(!at||!Number.isFinite(Date.parse(at)))throw Error();
                const stale=Date.now()-Date.parse(at)>(kind==='health'?3600000:129600000);
                let summary;
                if(kind==='health'){
                    if(!Array.isArray(d.checks)||!d.checks.length)throw Error();
                    const failed=d.checks.filter(c=>c.ok!==true);
                    summary=failed.length?'異常項目 '+failed.map(c=>c.name).join('、'):d.status==='healthy'?d.checks.length+' 項通過':'狀態待確認';
                }else summary=d.status==='available'&&d.files>0?'上次成功備份 '+d.files+' 個檔案':'最近備份異常，上次成功時間';
                target.textContent=label+' · '+summary+' · '+time(at)+(stale?'（快照較舊，請核對）':'');
            }catch{if(key===generation)target.textContent=label+'暫時無法讀取。';}
        }));
    }
    function render(kind){
        if(kind==='views'){
            const counts=new Map(),list=$('ops-ranking');
            list.replaceChildren();
            for(const row of state.views.rows){
                const name=Object.hasOwn(pages,row.page)?pages[row.page]:'其他頁面';
                counts.set(name,(counts.get(name)||0)+1);
            }
            for(const [name,n] of [...counts].sort((a,b)=>b[1]-a[1])){
                const li=document.createElement('li');
                li.textContent=name+' · '+n+' 次（'+(100*n/state.views.rows.length).toFixed(1)+'%）';list.append(li);
            }
            if(!counts.size)list.textContent='尚無已載入的瀏覽紀錄。';
        }
        const section=state[kind],body=$('admin-'+kind+'-rows');body.replaceChildren();
        for(const row of section.rows){const tr=document.createElement('tr');
            const actor=kind==='feedback'&&row.anonymous?'匿名回覆':row.actor==='jdwang'?'教師展示帳號':row.actor||'訪客';
            const values=kind==='views'?[time(row.created_at),pages[row.page]||row.page,actor]:[time(row.created_at),row.score+' / 5',features[row.feature]||row.feature,actor,row.comment||'（未填意見）'];
            for(const value of values){const td=document.createElement('td');td.textContent=value;tr.appendChild(td);}body.appendChild(tr);
        }
        if(!section.rows.length){const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=kind==='views'?3:5;td.textContent='所選日期尚無紀錄。';tr.appendChild(td);body.appendChild(tr);}
        $('admin-'+kind+'-count').textContent=section.rows.length+(section.cursor?'＋':'');
        $('admin-'+kind+'-more').hidden=!section.cursor;
        const scores=state.feedback.rows.map(r=>r.score);$('admin-average').textContent=scores.length?(scores.reduce((a,b)=>a+b,0)/scores.length).toFixed(1)+' / 5':'—';
    }
    async function load(kind,more=false){
        const version=accessVersion;
        const button=$('admin-'+kind+'-more');button.disabled=true;
        if(!more){state[kind]={rows:[],cursor:null};render(kind);}
        try{const date=$('admin-date').value;const previous=more?state[kind].cursor:null;
            const result=await auth.request('admin/records?kind='+kind+'&date='+encodeURIComponent(date)+(previous?'&cursor='+encodeURIComponent(previous):''));
            if(date!==$('admin-date').value||version!==accessVersion||!auth.user?.admin)return;
            state[kind]={rows:more?state[kind].rows.concat(result.rows):result.rows,cursor:result.cursor};render(kind);
        }catch(error){$('admin-message').textContent=error.message;}finally{button.disabled=false;}
    }
    async function access(){
        accessVersion++;generation++;
        $('admin-dashboard').hidden=true;
        $('ops-health').textContent=$('ops-backup').textContent='';
        await auth.ready;const user=auth.user;
        for(const kind of ['views','feedback']){state[kind]={rows:[],cursor:null};render(kind);}
        $('admin-dashboard').hidden=true;
        if(!user){$('admin-message').textContent='請先到地圖頁登入，再從同一分頁進入後台。';return;}
        if(!user.admin){$('admin-message').textContent='此帳號沒有後台權限。只有四位專題組員可查看。';return;}
        $('admin-message').textContent='僅顯示同意記錄的站內瀏覽及已送出的表單；每批 50 筆，統計以目前載入紀錄為準。';
        $('admin-dashboard').hidden=false;monitor();await Promise.all([load('views'),load('feedback')]);
    }
    $('admin-refresh').addEventListener('click',()=>{if(auth.user?.admin)monitor();});
    $('admin-refresh').addEventListener('click',()=>Promise.all([load('views'),load('feedback')]));
    $('admin-date').addEventListener('change',()=>Promise.all([load('views'),load('feedback')]));
    for(const kind of ['views','feedback'])$('admin-'+kind+'-more').addEventListener('click',()=>load(kind,true));
    document.addEventListener('auth-changed',access);access();
});
