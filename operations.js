document.addEventListener('DOMContentLoaded',async()=>{
    const panel=document.getElementById('operations-panel');if(!panel)return;
    const time=value=>value?new Date(value).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'}):'尚無成功紀錄';
    const load=async name=>{const r=await fetch('assets/'+name,{cache:'no-store'});if(!r.ok)throw Error('狀態暫時無法讀取');return r.json();};
    const results=await Promise.allSettled([load('health-status.json'),load('backup-status.json')]);
    const health=results[0].status==='fulfilled'?results[0].value:null;
    const backup=results[1].status==='fulfilled'?results[1].value:null;
    const stale=!health||Date.now()-Date.parse(health.checked_at)>35*60*1000;
    document.getElementById('operations-health').textContent=!health?'尚無可用檢查紀錄':stale?'檢查紀錄已過期，無法確認目前正常':health.status==='healthy'?'最近檢查正常':'最近檢查發現異常';
    document.getElementById('operations-time').textContent='每 15 分鐘檢查；最近紀錄：'+time(health?.checked_at)+'。Lab 停用或排程失敗時不會持續更新。';
    const list=document.getElementById('operations-checks');list.replaceChildren();
    for(const item of health?.checks||[]){const li=document.createElement('li');li.textContent=(item.ok?'✓ ':'✕ ')+item.name+'：'+item.detail+`（${item.elapsed_ms} ms）`;list.appendChild(li);}
    const backupStale=!backup?.captured_at||!Number.isFinite(Date.parse(backup.captured_at))||Date.now()-Date.parse(backup.captured_at)>36*3600*1000;
    document.getElementById('operations-backup').textContent=backup?`${backup.status!=='available'?'最近備份失敗，保留先前成功紀錄':backupStale?'備份資料已超過 36 小時，需檢查排程':'最近備份已校驗'}；最近成功：${time(backup.last_success_at)}；資料擷取：${time(backup.captured_at)}；${backup.files??'—'} 個檔案，${backup.bytes?Math.round(backup.bytes/1024)+' KB':'大小未知'}。`:'尚無可用備份紀錄。';
    const state=health?.notifications?.state;
    document.getElementById('operations-notifications').textContent=state==='confirmed'?'故障郵件訂閱已確認；連續兩次檢查異常或缺少回報時，由 CloudWatch／SNS 通知，恢復時也會通知。':state==='pending'?'故障郵件待確認：請至信箱點 AWS SNS 信件中的 Confirm subscription；尚未確認前不會收到故障郵件。':'無法確認郵件訂閱狀態，請檢查 AWS SNS。';
});
