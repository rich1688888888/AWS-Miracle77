document.addEventListener('DOMContentLoaded',async()=>{
    const status=document.getElementById('billing-status');if(!status)return;
    const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const amount=v=>v===null||v===undefined?'—':'US$ '+Number(v).toLocaleString('en-US',{minimumFractionDigits:6,maximumFractionDigits:10});
    const time=v=>v?new Date(v).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'}):'尚無成功紀錄';
    const types={Usage:'使用費用',Credit:'抵扣',Refund:'退款',Tax:'稅費',Fee:'其他費用'};
    try{
        const response=await fetch('assets/billing-status.json',{cache:'no-store'});
        if(!response.ok)throw Error('帳務同步紀錄暫時無法讀取');
        const data=await response.json();
        const available=Array.isArray(data.rows)&&data.rows.length>0;
        const outdated=!data.last_success_at||!Number.isFinite(Date.parse(data.last_success_at))||Date.now()-Date.parse(data.last_success_at)>26*3600*1000;
        status.textContent=(data.status==='stale'?'最近更新失敗，以下保留上次成功取得的明細。':outdated&&available?'帳務紀錄已超過 26 小時，以下為上次成功明細。':available?'已取得 AWS Cost Explorer 明細。':'目前沒有可用帳務明細，無法判定為 $0。')+
            ` 最近嘗試：${time(data.last_attempt_at)}。`;
        document.getElementById('billing-net').textContent=amount(data.net_cost_usd);
        document.getElementById('billing-positive').textContent=amount(data.positive_cost_usd);
        document.getElementById('billing-adjustments').textContent=amount(data.adjustments_usd);
        document.getElementById('billing-meta').textContent=`來源：${data.source||'AWS'}／${data.metric||'—'}；查詢期間：${data.period_start||'—'} 至 ${data.period_end_exclusive||'—'}（結束日不含）。最近成功讀取：${time(data.last_success_at)}。${data.estimated?'包含 AWS 仍標為估算的期間。':''}${data.sync_mode==='daily'?'每天臺灣時間 10:15 檢查一次。':'自動更新尚未啟用。'}`;
        document.getElementById('billing-rows').innerHTML=available?data.rows.map(r=>`<tr><td>${esc(r.start)}～${esc(r.end)}<small>結束日不含</small></td><td>${esc(r.service)}</td><td>${esc(types[r.record_type]||r.record_type)}</td><td>${esc(amount(r.amount))}</td><td>${r.estimated?'估算中':'AWS 未標估算'}</td></tr>`).join(''):'<tr><td colspan="5">無可用明細；保留未知狀態。</td></tr>';
    }catch(error){status.textContent=error.message+'；金額仍為未知，不以 $0 代替。';}
});
