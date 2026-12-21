document.addEventListener('DOMContentLoaded', () => {
    const $ = id => document.getElementById(id);
    if (!$('history-panel')) return;
    let data = null;
    const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    function render() {
        const city = $('history-city').value, metric = $('history-metric').value;
        const versions = new Map();
        for (const row of data.rows) {
            if (city && row.city !== city) continue;
            if (!versions.has(row.version)) versions.set(row.version, { version: row.version, captured_at: row.captured_at, value: 0 });
            versions.get(row.version).value += Number(row[metric] || 0);
        }
        const points = [...versions.values()].sort((a,b) => a.captured_at.localeCompare(b.captured_at));
        const first = points[0], latest = points.at(-1), delta = first && latest ? latest.value-first.value : 0;
        $('history-kpis').innerHTML = `<div class="trip-metrics"><div><b>${points.length}</b><span>已保存版本</span></div><div><b>${latest?.value.toLocaleString('zh-TW') || '—'}</b><span>最近快照 · ${esc($('history-metric').selectedOptions[0].text)}</span></div><div><b>${delta > 0 ? '+' : ''}${delta.toLocaleString('zh-TW')}</b><span>與最早已存版本相比</span></div></div>`;
        const max = Math.max(1, ...points.map(p => p.value));
        $('history-chart').innerHTML = points.length ? points.map(p => `<div class="history-version-row"><time>${esc(new Date(p.captured_at).toLocaleString('zh-TW',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}))}<small>${esc(p.version.slice(0,12))}</small></time><div class="history-track"><i style="width:${p.value/max*100}%"></i></div><b>${p.value.toLocaleString('zh-TW')}</b></div>`).join('') : '<div class="history-empty">尚無這個縣市的版本紀錄。</div>';
        $('history-status').textContent = points.length < 2 ? '目前只有一份可用快照；後續更新累積後即可比較變化。' : `已比較 ${points.length} 份實際快照；時間為快照建立時間，並非設備啟用時間。`;
        $('history-meta').textContent = `${data.engine} · 掃描 ${(data.scanned_bytes/1024).toFixed(1)} KB · 查詢時間 ${new Date(data.generated_at).toLocaleString('zh-TW')} · Query ${data.query_id.slice(0,8)} · 結果快取 10 分鐘`;
    }
    $('history-load').addEventListener('click', async () => {
        $('history-load').disabled = true;
        $('history-status').textContent = '正在從 Athena 讀取歷史統計…';
        try {
            const config = await window.MIRACLE77_TRIP_READY;
            const api = config?.historyApi || config?.api;
            if (!api) throw Error('歷史查詢服務尚未啟用');
            const response = await fetch(api.replace(/\/$/,'')+'/history', { cache: 'no-store', signal: AbortSignal.timeout(65000) });
            const result = await response.json();
            if (!response.ok) throw Error(result.error || '歷史查詢失敗');
            data = result;
            const cities = [...new Set(data.rows.map(row => row.city))].sort((a,b) => a.localeCompare(b,'zh-TW'));
            $('history-city').innerHTML = '<option value="">全部縣市</option>'+cities.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
            $('history-controls').hidden = false;
            $('history-load').textContent = '重新載入';
            render();
        } catch (error) { $('history-status').textContent = error.message; }
        finally { $('history-load').disabled = false; }
    });
    $('history-city').addEventListener('change', render);
    $('history-metric').addEventListener('change', render);
});
