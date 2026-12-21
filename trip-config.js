window.MIRACLE77_TRIP_CONFIG = { api: '', routingProvider: 'OSRM', cloudFront: null };
window.MIRACLE77_TRIP_READY = fetch('assets/site-config.json', {cache:'no-cache'})
    .then(response => { if(!response.ok) throw Error('尚無行程服務設定'); return response.json(); })
    .then(config => { window.MIRACLE77_TRIP_CONFIG = config; return config; })
    .catch(() => window.MIRACLE77_TRIP_CONFIG);
