/* Explicit, read-only cross-group API demonstration. AWS failure keeps the site usable. */
document.addEventListener('DOMContentLoaded', async () => {
    const button=document.getElementById('final-api-test');
    if(!button)return;
    const status=document.getElementById('final-api-status');
    const result=document.getElementById('final-api-result');
    const pipeline=document.getElementById('final-pipeline-status');
    fetch('assets/pipeline-status.json',{cache:'no-store',signal:AbortSignal.timeout(10000)})
        .then(r=>{if(!r.ok)throw Error();return r.json();})
        .then(data=>{const label={verified:'工作流程驗收通過（驗證既有資料，未重新抓取官方來源）',succeeded:'官方資料更新流程完成',failed:'最近工作流程失敗，需查核執行歷程'}[data.result]||'未知狀態';pipeline.textContent=label+' · '+new Date(data.checked_at).toLocaleString('zh-TW')+(data.source_warnings?' · 部分官方來源保留舊資料':'');})
        .catch(()=>{pipeline.textContent='目前無法讀取工作流程狀態；請稍後重試。';});
    let config;
    try {
        const response=await fetch('assets/final-api-config.json',{cache:'no-store',signal:AbortSignal.timeout(10000)});
        if(!response.ok)throw Error();
        config=await response.json();
        if(!config.verified || !/^https:\/\/[a-z0-9]+\.execute-api\.us-east-1\.amazonaws\.com\/v1$/.test(config.api))throw Error();
        document.getElementById('final-api-url').textContent=config.api;
        button.disabled=false;
        status.textContent='已部署。按下測試即可呼叫 API Gateway；Lab 關閉時此展示介面可能無法回應，地圖與會員服務可繼續使用。';
    } catch {
        status.textContent='期末 API 尚未通過雲端部署驗收。地圖與會員服務維持原有功能。';
        return;
    }
    const save=document.getElementById('save-test'), timings=document.getElementById('timings');
    save.onclick=()=>{
        const link=document.createElement('a');
        link.href=URL.createObjectURL(new Blob([result.textContent],{type:'application/json'}));
        link.download='miracle77-test.json';link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    };
    button.addEventListener('click',async()=>{
        button.disabled=true;status.textContent='正在呼叫 AWS REST API…';
        result.hidden=true;
        save.hidden=true;timings.textContent='';
        const attempts=[];
        async function check(path,backup,parse) {
            for(const [via,url] of [['API Gateway',config.api+path],['S3 快照',backup]]){
                const entry={path,via,utc:new Date().toISOString(),http:null,valid:false};
                attempts.push(entry);
                const start=performance.now();
                try{
                    const r=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(10000)});
                    entry.http=r.status;
                    const trace=r.headers.get('X-Miracle-Trace');
                    if(via==='API Gateway' && trace && /^[a-f0-9-]{36}$/i.test(trace))entry.trace=trace;
                    if(r.status!==200) continue;
                    const data=parse(await r.json());
                    entry.valid=true;
                    return {via,data};
                } catch(e){entry.reason=e.name==='TimeoutError'?'逾時':entry.http?'格式錯誤':'無法連線';}
                finally{entry.ms=Math.round(performance.now()-start);}
            }
            throw Error();
        }
        try {
            const [core,report]=await Promise.allSettled([
                check('/status','assets/traffic-core.json',d=>{
                    if(!Number.isInteger(d.row_count)||d.row_count<1||typeof d.dataset_version!=='string'||!d.dataset_version.trim()) throw Error();
                    return {row_count:d.row_count,published_at:d.published_at,dataset_version:d.dataset_version};
                }),
                check('/sources','update-status/latest.json',d=>{
                    if(!d.checked_at||!Array.isArray(d.sources)||!d.sources.length||d.sources.some(s=>!s?.key)) throw Error();
                    return {checked_at:d.checked_at,sources:d.sources.map(s=>({key:s.key,rows:s.rows,result:s.error?'retained_previous':s.result||'checked'}))};
                })
            ]);
            const a=core.value,b=report.value;
            const old=b?.data.sources.filter(s=>s.result==='retained_previous').map(s=>({chiayi_county_speed:'嘉義縣測速',chiayi_county_tech:'嘉義縣科技執法'}[s.key]||s.key));
            status.textContent=['點位版本（/status）'+(a?.via||'無法讀取'),'來源檢查（/sources）'+(b?.via||'無法讀取'),
                old?.length?'沿用舊資料的來源有 '+old.join('、'):'',
                [a,b].some(x=>x?.via!=='API Gateway')?'AWS API 未全部通過，請確認 Lab 已啟動後重試。':'兩個 AWS API 測試通過。'].filter(Boolean).join(' · ');
            result.textContent=JSON.stringify({api:config.api,attempts,status:a||null,sources:b||null},null,2);
            timings.textContent=attempts.map(t=>'GET '+t.path+' · '+t.via+' · '+(t.http?'HTTP '+t.http:'無回應')+' · '+t.ms+' ms · '+(t.valid?'格式通過':t.reason||'失敗')).join('\n');
            result.hidden=false;save.hidden=false;
        } finally {button.disabled=false;}
    });
});
