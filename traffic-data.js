/* Portable public data. VIP records continue to require the membership API. */
(() => {
    // Share only the in-flight public request. A later refresh must revalidate.
    let pendingCore;
    function loadCore() {
        if (!pendingCore) {
            pendingCore = fetchCore().finally(() => { pendingCore = null; });
        }
        return pendingCore;
    }
    async function fetchCore() {
        const response = await fetch('assets/traffic-core.json', {
            cache: 'no-cache', signal: AbortSignal.timeout(12000)
        });
        if (!response.ok) throw new Error(`資料快照 HTTP ${response.status}`);
        const snapshot = await response.json();
        if (snapshot.schema_version !== 1 || snapshot.scope !== 'free-core' ||
            !Array.isArray(snapshot.rows) || !snapshot.rows.length ||
            snapshot.rows.length !== snapshot.row_count || !snapshot.dataset_version ||
            snapshot.rows.some(row => !row || !row.id || row.dataset_version !== snapshot.dataset_version ||
                (/測速/.test(row.type || '') && !/多功能|租賃/.test(row.type || ''))) ||
            new Set(snapshot.rows.map(row => row.id)).size !== snapshot.rows.length) {
            throw new Error('資料快照格式或版本不符');
        }
        return snapshot;
    }
    function describe(snapshot) {
        const date = Number.isFinite(Date.parse(snapshot.published_at))
            ? `；資料發布 ${new Date(snapshot.published_at).toLocaleDateString('zh-TW',{timeZone:'Asia/Taipei'})}` : '';
        const built = Number.isFinite(Date.parse(snapshot.generated_at))
            ? `；快照建立 ${new Date(snapshot.generated_at).toLocaleDateString('zh-TW',{timeZone:'Asia/Taipei'})}` : '';
        return `公開科技執法快照；版本 ${snapshot.dataset_version.slice(0, 10)}${date}${built}。來源檢查失敗時保留舊資料，詳見來源狀態。基本查詢可在 Lab 關閉時使用。`;
    }
    window.MIRACLE77_DATA = { loadCore, describe };
})();
