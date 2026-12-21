/* Route and proximity tools share the existing Leaflet map. */
document.addEventListener('DOMContentLoaded', () => {
    if (!document.getElementById('trip-tools')) return;
    const $ = id => document.getElementById(id);
    if (!map) {
        $('trip-tools').hidden=true;
        return;
    }
    const esc = escapeHtml;
    const endpoints = { start: null, end: null };
    const suggestions = { start: [], end: [] };
    map.createPane('tripRouteLine');
    map.getPane('tripRouteLine').style.zIndex = '420';
    map.createPane('tripRoutePoints');
    map.getPane('tripRoutePoints').style.zIndex = '450';
    const routeLayer = L.featureGroup().addTo(map);
    const locationLayer = L.featureGroup().addTo(map);
    let picking = null, watch = null, lastQuery = null, queryTime = 0, nearbyBusy = false;
    let alerted = new Set(), routeTicket = 0, nearbyTicket = 0;

    async function request(path, payload) {
        if (path === 'route' || path === 'nearby') return window.MIRACLE77_LOCAL_TRIP[path](payload);
        const config = await window.MIRACLE77_TRIP_READY;
        const api = (config?.api || '').replace(/\/$/, '');
        if (!api) throw Error('行程服務尚未啟用');
        const response = await fetch(api + '/' + path, {
            method: payload === undefined ? 'GET' : 'POST',
            headers: { ...(payload === undefined ? {} : { 'Content-Type': 'application/json' }),...(window.MIRACLE77_AUTH?.headers()||{}) },
            body: payload === undefined ? undefined : JSON.stringify(payload),
            cache: 'no-store', signal: AbortSignal.timeout(65000)
        });
        const result = await response.json();
        if (!response.ok) throw Error(result.error || '查詢失敗，請稍後重試');
        return result;
    }
    function message(text, error = false) {
        $('trip-message').textContent = text;
        $('trip-message').classList.toggle('error', error);
    }
    function setEndpoint(side, result) {
        endpoints[side] = result;
        $('trip-' + side).value = result.label;
        $('trip-' + side + '-results').replaceChildren();
        message(`${side === 'start' ? '起點' : '終點'}已選擇：${result.label}`);
    }
    function focusPoint(point) {
        const latlng = [point.position[1], point.position[0]];
        map.setView(latlng, 16, { animate: false });
        L.popup().setLatLng(latlng).setContent(`<strong>${esc(point.location)}</strong><br>${esc(point.city)} ${esc(point.district)}<br>${esc(point.rules)}${point.equipment_mode === 'mobile' ? '<br>移動式公告位置，不代表當下有設備。' : ''}`).openOn(map);
        $('map').scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    function pointCard(point, nearby = false) {
        const isNear = nearby && point.alert_eligible;
        return `<button type="button" class="trip-point${isNear ? ' nearby-alert' : ''}" data-trip-point="${esc(point.id)}"><strong>${esc(point.location)}</strong><small>${esc(point.city)} ${esc(point.district)} · ${nearby ? '距離' : '離路線'} ${point.distance_m} m ${point.equipment_mode === 'mobile' ? '<span class="trip-tag mobile">移動式公告</span>' : ''}</small><small>${esc(point.rules)}</small>${point.route_note ? `<small>${esc(point.route_note)}</small>` : ''}${nearby ? `<small>${esc(point.approach_note || '周邊候選，尚未比對行駛方向')}</small>` : ''}</button>`;
    }
    function bindPoints(container, points) {
        const byId = new Map(points.map(p => [p.id, p]));
        container.onclick = event => {
            const button = event.target.closest('[data-trip-point]');
            if (button && byId.has(button.dataset.tripPoint)) focusPoint(byId.get(button.dataset.tripPoint));
        };
    }
    document.addEventListener('traffic-data-ready', event => {
        $('trip-total').textContent = event.detail.length.toLocaleString('zh-TW');
        $('trip-version').textContent = '資料版本 ' + String(event.detail[0]?.dataset_version || '').slice(0, 10);
    });
    document.addEventListener('auth-changed',()=>{
        routeTicket++;
        routeLayer.clearLayers();
        $('trip-summary').hidden=true;
        $('trip-points').replaceChildren();
        stopNearby();
        message('會員狀態已更新，請重新查詢行程。');
    });
    for (const side of ['start', 'end']) {
        $('trip-' + side).addEventListener('input', () => { endpoints[side] = null; });
        $('trip-' + side).addEventListener('keydown', event => {
            if (event.key === 'Enter') { event.preventDefault(); document.querySelector(`[data-search="${side}"]`).click(); }
        });
        document.querySelector(`[data-search="${side}"]`).addEventListener('click', async event => {
            const button = event.currentTarget;
            button.disabled = true;
            message('正在搜尋地點…');
            try {
                const value = $('trip-' + side).value.trim();
                const data = await request('places', { text: value });
                if ($('trip-' + side).value.trim() !== value) return;
                suggestions[side] = data.results;
                $('trip-' + side + '-results').innerHTML = data.results.map((r, i) => `<button type="button" data-choice="${i}">${esc(r.label)}${r.source ? `<small class="trip-place-source">${esc(r.source)}</small>` : ''}</button>`).join('');
                message((data.results.length ? '請核對店家分店、縣市與地址，再選擇位置。' : '沒有找到此地點；請補上縣市、行政區或分店名稱，也可使用地圖選點。')+(data.warnings?.length ? ' '+data.warnings.join('；') : ''));
            } catch (error) { message(error.message, true); }
            finally { button.disabled = false; }
        });
        $('trip-' + side + '-results').addEventListener('click', event => {
            const button = event.target.closest('[data-choice]');
            const result = suggestions[side][Number(button?.dataset.choice)];
            if (button && result) setEndpoint(side, result);
        });
        document.querySelector(`[data-pick="${side}"]`).addEventListener('click', () => {
            picking = side;
            map.getContainer().classList.add('trip-pick-active');
            message(`請在下方地圖點一下，選擇${side === 'start' ? '起點' : '終點'}。按 Escape 可取消。`);
            $('map').scrollIntoView({ behavior: 'smooth', block: 'center' });
        });
    }
    map.on('click', event => {
        if (!picking) return;
        const side = picking;
        picking = null;
        map.getContainer().classList.remove('trip-pick-active');
        setEndpoint(side, { label: `地圖選點 ${event.latlng.lat.toFixed(5)}, ${event.latlng.lng.toFixed(5)}`, position: [event.latlng.lng, event.latlng.lat] });
        $('trip-tools').scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape') { picking = null; map.getContainer().classList.remove('trip-pick-active'); }
    });
    $('trip-route').addEventListener('click', async () => {
        if (!endpoints.start || !endpoints.end) return message('請先搜尋並選擇起終點，或在地圖上選點。', true);
        const ticket = ++routeTicket;
        const selectedEndpoints = [endpoints.start, endpoints.end];
        $('trip-route').disabled = true;
        message('正在計算可行駛路線與沿線執法點位…');
        try {
            const result = await request('route', { start: endpoints.start.position, end: endpoints.end.position,
                radius: Number($('trip-radius').value), include_speed: isVipUser });
            if (ticket !== routeTicket) return;
            result.points = result.points.map((point,index) => ({...point,route_order:index+1}));
            routeLayer.clearLayers();
            const latlngs = result.geometry.coordinates.map(p => [p[1], p[0]]);
            L.polyline(latlngs, { pane: 'tripRouteLine', color: '#fff', weight: 9, opacity: .95, interactive: false }).addTo(routeLayer);
            L.polyline(latlngs, { pane: 'tripRouteLine', color: '#087faf', weight: 5, opacity: .95, interactive: false }).addTo(routeLayer);
            for (const [index, endpoint] of selectedEndpoints.entries()) {
                L.marker([endpoint.position[1], endpoint.position[0]], { icon: L.divIcon({ className: '', html: `<div style="width:27px;height:27px;background:${index ? '#f59e0b' : '#0b3858'};color:#fff;border:2px solid white;border-radius:50%;text-align:center;font-weight:700;box-shadow:0 2px 8px #0004">${index ? '終' : '起'}</div>`, iconSize: [27,27], iconAnchor: [13,13] }) }).bindTooltip(esc(endpoint.label)).addTo(routeLayer);
            }
            result.points.forEach(point => L.marker([point.position[1],point.position[0]], {
                pane: 'tripRoutePoints', title: `沿線 ${point.route_order}：${point.location}`,
                icon: L.divIcon({className:'trip-route-point',
                    html:`<span class="trip-route-badge${point.equipment_mode === 'mobile' ? ' mobile' : ''}">${point.route_order}</span>`,
                    iconSize:[30,30],iconAnchor:[15,15],popupAnchor:[0,-17]}) })
                .bindTooltip(`沿線 ${point.route_order} · ${esc(point.location)}`)
                .bindPopup(`<strong>沿線 ${point.route_order} · ${esc(point.location)}</strong><br>${esc(point.rules)}<br>距路線約 ${point.distance_m} 公尺<br>${esc(point.route_note || '方向未確認')}`).addTo(routeLayer));
            map.fitBounds(routeLayer.getBounds(), { padding: [35,35], maxZoom: 16, animate: false });
            $('trip-summary').hidden = false;
            $('trip-summary').innerHTML = `<div class="trip-metrics"><div><b>${(result.distance_m/1000).toFixed(1)} <small>km</small></b><span>行程距離</span></div><div><b>${Math.max(1,Math.round(result.duration_s/60))} <small>分鐘</small></b><span>估計車程 · 非即時路況</span></div><div><b>${result.points.length} <small>處</small></b><span>沿線 ${result.radius_m} m 候選點位</span></div></div>`;
            $('trip-points').innerHTML = `<div class="trip-point-list">${result.points.slice(0,30).map(p => pointCard(p)).join('')}</div>`;
            bindPoints($('trip-points'), result.points);
            message(`路線完成。金色編號為沿線候選點位，紫色為移動式公告；圖示置於路線上層並保留實際座標。${isVipUser ? '包含 VIP 測速圖資' : '目前顯示免費核心；登入 VIP 帳號可納入測速資料'}。${result.points.length > 30 ? '清單顯示前 30 處，地圖顯示全部沿線點位。' : ''}`);
        } catch (error) { if (ticket === routeTicket) message(error.message, true); }
        finally { $('trip-route').disabled = false; }
    });
    $('trip-clear').addEventListener('click', () => {
        routeTicket++;
        routeLayer.clearLayers();
        endpoints.start = endpoints.end = null;
        for (const side of ['start','end']) { $('trip-'+side).value = ''; $('trip-'+side+'-results').replaceChildren(); }
        $('trip-summary').hidden = true;
        $('trip-points').replaceChildren();
        message('行程已清除。');
    });
    function selectTab(nearby) {
        $('route-tab').setAttribute('aria-selected', String(!nearby));
        $('nearby-tab').setAttribute('aria-selected', String(nearby));
        $('route-panel').hidden = nearby;
        $('nearby-panel').hidden = !nearby;
    }
    $('route-tab').addEventListener('click', () => selectTab(false));
    $('nearby-tab').addEventListener('click', () => selectTab(true));
    function beep() {
        if (!$('nearby-sound').checked) return;
        try {
            const context = new (window.AudioContext || window.webkitAudioContext)();
            const oscillator = context.createOscillator(), gain = context.createGain();
            oscillator.frequency.value = 660;
            gain.gain.value = .08;
            oscillator.connect(gain); gain.connect(context.destination);
            oscillator.start(); oscillator.stop(context.currentTime+.2);
            oscillator.onended = () => context.close();
        } catch (_) { /* Visual reminders remain available without audio. */ }
    }
    async function updateNearby(point, preview = false, motion = {}) {
        if (nearbyBusy) return;
        nearbyBusy = true;
        const ticket = ++nearbyTicket;
        queryTime = Date.now();
        lastQuery = point;
        $('nearby-status').textContent = '正在查詢周邊已驗證點位…';
        try {
            const result = await request('nearby', { position: point, include_speed: isVipUser, ...motion });
            if (ticket !== nearbyTicket) return;
            const close = result.points.filter(p => p.alert_eligible);
            if (!preview && close.some(p => !alerted.has(p.id))) beep();
            alerted = new Set(close.map(p => p.id));
            locationLayer.clearLayers();
            L.circle([point[1],point[0]], { radius: 250, color: '#0891b2', fillOpacity: .08, weight: 1 }).addTo(locationLayer);
            L.circleMarker([point[1],point[0]], { radius: 7, fillColor: '#06b6d4', fillOpacity: 1, color: '#fff', weight: 3 }).addTo(locationLayer);
            $('nearby-status').textContent = `${preview ? '地圖中心預覽' : '定位提醒中'}：1 公里內 ${result.points.length}${result.points.length===20 ? '+' : ''} 處候選，前方 250 公尺內符合方向與精度條件 ${close.length} 處。方向不明、後方及偏離行進線的點位不發聲。${new Date().toLocaleTimeString('zh-TW')}`;
            $('nearby-results').innerHTML = result.points.length ? `<div class="trip-point-list">${result.points.slice(0,8).map(p => pointCard(p,true)).join('')}</div>` : '<div class="history-empty">周邊暫無已驗證點位；不代表道路上沒有執法設備。</div>';
            bindPoints($('nearby-results'), result.points);
        } catch (error) { if(ticket === nearbyTicket) $('nearby-status').textContent = error.message; }
        finally { nearbyBusy = false; }
    }
    function stopNearby() {
        nearbyTicket++;
        if (watch !== null) navigator.geolocation.clearWatch(watch);
        watch = null; lastQuery = null; alerted.clear();
        locationLayer.clearLayers();
        $('nearby-start').disabled = false;
        $('nearby-stop').disabled = true;
        $('nearby-preview').disabled = false;
        $('nearby-status').textContent = '定位提醒已停止。';
        $('nearby-results').replaceChildren();
    }
    $('nearby-start').addEventListener('click', () => {
        if (!navigator.geolocation || !window.isSecureContext) {
            $('nearby-status').textContent = '定位需要 HTTPS 網站與瀏覽器定位支援。'; return;
        }
        $('nearby-start').disabled = true;
        $('nearby-stop').disabled = false;
        $('nearby-preview').disabled = true;
        $('nearby-status').textContent = '請在瀏覽器允許定位；本頁在裝置上計算附近距離。';
        watch = navigator.geolocation.watchPosition(location => {
            if (document.hidden || watch === null) return;
            const point = [location.coords.longitude,location.coords.latitude];
            const moved = !lastQuery || map.distance([point[1],point[0]], [lastQuery[1],lastQuery[0]]) >= 50;
            if (!lastQuery || (Date.now()-queryTime >= 30000 && moved)) updateNearby(point,false,{
                heading:location.coords.heading, accuracy:location.coords.accuracy, speed:location.coords.speed
            });
        }, error => { stopNearby(); $('nearby-status').textContent = error.code === 1 ? '定位未獲允許；可改用地圖中心預覽。' : '目前無法取得位置，請稍後重試。'; },
        { enableHighAccuracy: true, maximumAge: 10000, timeout: 15000 });
    });
    $('nearby-stop').addEventListener('click',stopNearby);
    $('nearby-preview').addEventListener('click', () => { const center=map.getCenter(); updateNearby([center.lng,center.lat],true); });
    window.addEventListener('pagehide', stopNearby);
    document.addEventListener('visibilitychange', () => { if (document.hidden && watch !== null) stopNearby(); });
});
