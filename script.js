// 奇蹟77 API URL (AWS Lambda Function URL)
const API_URL = "https://l2thp552lo6l5l5smr3gqfhdqe0mohmf.lambda-url.us-east-1.on.aws/";

let map;
let markers = [];
let cachedData = null;
let trafficSourceNote = '';
let trafficDataScope = 'core';
let vipFetchState = 'idle';
window.MIRACLE77_TRAFFIC = () => ({rows:cachedData,scope:trafficDataScope});
let trafficRequestTicket = 0;
let isVipUser = false; // 預設為免費版用戶 (只看核心科技執法)
let pointRenderer;
let lastViewCity = null;
let resultRows = [];
let resultPage = 1;
const RESULTS_PAGE_SIZE = 20;
const markerById = new Map();

// 判斷是否為固定式測速照相桿 (VIP 專屬圖資)
function isSpeedCameraItem(item) {
    const t = (item.type || "").trim();
    if (t.includes("多功能") || t.includes("租賃")) return false;
    return t.includes("測速");
}

function hasVerifiedCoordinates(item) {
    const status = (item.coordinate_status || "").trim().toLowerCase();
    if (status !== "verified") return false;
    if (item.operational_status === "announcement_only") return false;
    if (item.geometry_type && item.geometry_type !== "Point") return false;

    const latitude = parseFloat(item.latitude);
    const longitude = parseFloat(item.longitude);
    return Number.isFinite(latitude) && Number.isFinite(longitude) && latitude >= 21 && latitude <= 27 && longitude >= 118 && longitude <= 123;
}

function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

document.addEventListener("DOMContentLoaded", async () => {
    if (document.getElementById("map")) {
        if (typeof L !== 'undefined') {
            try { initMap(); }
            catch { map = null; }
        }
        if (!map) {
            const panel=document.getElementById('map');
            panel.replaceChildren();
            panel.className='map-unavailable';
            panel.style.height='auto';
            panel.setAttribute('role','status');
            panel.append('地圖元件暫時無法載入，沿線與附近查詢已暫停。仍可使用篩選與點位清單。');
            const retry=document.createElement('button');
            retry.type='button';
            retry.className='result-action';
            retry.textContent='重新載入頁面';
            retry.onclick=()=>window.location.reload();
            panel.append(retry);
        }
        setupEventListeners();
        initQueryTools();
        loadTrafficData();
        window.MIRACLE77_AUTH?.ready.then(() => {
            setVipState(window.MIRACLE77_AUTH?.user?.vip === true);
            if (isVipUser) loadTrafficData(true);
        });
        document.addEventListener('auth-changed', () => {
            setVipState(window.MIRACLE77_AUTH?.user?.vip === true);
            cachedData=null;
            loadTrafficData(true);
        });
    }
});

function initMap() {
    map = L.map('map', { preferCanvas: true }).setView([24.1477, 120.6736], 12);
    const legend = L.control({position:'bottomleft'});
    legend.onAdd = () => {
        const node = L.DomUtil.create('details','m77-key');
        node.open = true;
        node.style.cssText='background:#0b192ef5;color:#fff;border-radius:12px;padding:10px 14px;box-shadow:0 3px 14px #0003;font:600 14px/1.75 system-ui';
        node.innerHTML = '<summary style="cursor:pointer;color:#83e5e0">點位圖例</summary>' +
          [['#2563eb','科技執法'],['#d97706','固定式測速'],['#7c3aed','移動式公告路段'],['#dc2626','尚未啟用'],['#fbbf24','道路參考（非設備）']].map(([c,t],j)=>
          '<div style="display:flex;align-items:center;gap:9px"><span style="width:13px;height:13px;box-sizing:border-box;border-radius:50%;background:'+c+';border:2px '+(j===4?'dashed #78350f':'solid white')+'"></span>'+t+'</div>').join('');
        node.insertAdjacentHTML('beforeend','<div style="border-top:1px solid #52667a;margin-top:5px;padding-top:4px;font-weight:400"><span style="color:#d58f55;margin-right:9px">▲</span>山峰（底圖，非執法）</div>');
        L.DomEvent.disableClickPropagation(node);
        L.DomEvent.disableScrollPropagation(node);
        return node;
    };
    legend.addTo(map);
    pointRenderer = L.canvas({ padding: 0.3 });
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© OpenStreetMap contributors',
        maxZoom: 18
    }).addTo(map);
}

function setupEventListeners() {
    const citySelect = document.getElementById("city-select");
    const typeSelect = document.getElementById("type-select");
    const btnSearch = document.getElementById("btn-search");

    if (citySelect) {
        citySelect.addEventListener("change", () => {
            applyFilterAndRender();
        });
    }

    if (typeSelect) {
        typeSelect.addEventListener("change", () => {
            if (["全部展示", "固定式測速照相"].includes(typeSelect.value) && !isVipUser) {
                openVipModal();
                typeSelect.value = "科技執法";
                return;
            }
            applyFilterAndRender();
        });
    }

    if (btnSearch) {
        btnSearch.addEventListener("click", () => {
            loadTrafficData(isVipUser && vipFetchState === "failed");
        });
    }
    const keyword = document.getElementById('keyword-search');
    if (keyword) {
        let timer;
        keyword.addEventListener('input', () => {
            clearTimeout(timer);
            timer = setTimeout(applyFilterAndRender, 200);
        });
    }
    document.getElementById('btn-refresh-data')?.addEventListener('click', () => loadTrafficData(true));
    document.getElementById('results-prev')?.addEventListener('click', () => { resultPage--; renderResultTable(); });
    document.getElementById('results-next')?.addEventListener('click', () => { resultPage++; renderResultTable(); });
    document.getElementById('county-coverage')?.addEventListener('click', event => {
        const button = event.target.closest('button[data-city]');
        if (!button) return;
        citySelect.value = button.dataset.city;
        applyFilterAndRender();
    });
    document.getElementById('results-body')?.addEventListener('click', event => {
        const button = event.target.closest('button[data-point-id]');
        if (!button) return;
        const marker = markerById.get(button.dataset.pointId);
        if (marker) { map.setView(marker.getLatLng(), 16, { animate:false }); marker.openPopup(); }
    });

}

// Membership must remain accessible even when Leaflet fails to load.
document.addEventListener('DOMContentLoaded', () => {
    const modal = document.getElementById('vip-modal');
    if (!modal) return;
    document.getElementById('btn-toggle-vip')?.addEventListener('click', openVipModal);
    document.getElementById('btn-close-modal')?.addEventListener('click', closeVipModal);
    modal.addEventListener('click', e => { if (e.target === modal) closeVipModal(); });
});

function openVipModal() {
    const m = document.getElementById('vip-modal');
    if (!m || m.open) return;
    m.showModal();
    const target = document.getElementById('auth-login-form').hidden ? 'btn-close-modal' : 'auth-username';
    document.getElementById(target).focus();
}

function closeVipModal() {
    document.getElementById('vip-modal')?.close();
}

function setVipState(vipActive) {
    isVipUser = vipActive;
    const badge = document.getElementById("vip-badge");
    const label = document.getElementById("vip-status-label");
    const btnText = document.getElementById("vip-btn-text");

    if (isVipUser) {
        if (sharedType) {document.getElementById('type-select').value=sharedType;sharedType='';}
        if (badge) {
            badge.innerText = "👑 尊榮 VIP 會員";
            badge.style.background = "linear-gradient(135deg, #f59e0b, #d97706)";
        }
        if (label) {
            label.innerText = "固定式測速資料已解鎖";
            label.style.color = "#fbbf24";
        }
        if (btnText) {
            btnText.innerText = "會員帳號 / 登出";
        }
    } else {
        const typeSelect = document.getElementById("type-select");
        if (typeSelect) typeSelect.value = "科技執法";
        if (badge) {
            badge.innerText = window.MIRACLE77_AUTH?.user ? "一般會員" : "訪客";
            badge.style.background = "#2563eb";
        }
        if (label) {
            label.innerText = "科技執法免費版";
            label.style.color = "#94a3b8";
        }
        if (btnText) {
            btnText.innerText = window.MIRACLE77_AUTH?.user ? "查看會員帳號" : "登入會員";
        }
    }

    applyFilterAndRender();
}

async function loadTrafficData(forceReload = false) {
    if (!forceReload && vipFetchState==='loading') return;
    const ticket=++trafficRequestTicket;
    try {
        if (!cachedData || forceReload) {
            vipFetchState=isVipUser?'loading':'idle';
            document.getElementById("status-text").textContent = "正在讀取點位資料快照…";
            const snapshot = await window.MIRACLE77_DATA.loadCore();
            if (ticket !== trafficRequestTicket) return;
            cachedData = snapshot.rows;
            trafficDataScope = 'core';
            vipFetchState=isVipUser?'loading':'idle';
            trafficSourceNote = window.MIRACLE77_DATA.describe(snapshot);
            applyFilterAndRender();
            document.dispatchEvent(new CustomEvent('traffic-data-ready', {detail: cachedData}));
            if (!isVipUser || ticket !== trafficRequestTicket) return;
            try {
                const response = await fetch(window.MIRACLE77_AUTH.pointsUrl, {
                    headers: window.MIRACLE77_AUTH.headers(), cache: 'no-store',
                    signal: AbortSignal.timeout(10000)
                });
                if (ticket !== trafficRequestTicket) return;
                if (response.status === 401) { window.MIRACLE77_AUTH.expire(); return; }
                if (!response.ok) throw new Error(`API HTTP ${response.status}`);
                const data = await response.json();
                if (ticket !== trafficRequestTicket) return;
                if (!Array.isArray(data) || !data.length) throw new Error('會員資料格式錯誤');
                cachedData = data;
                trafficDataScope = 'all';
                vipFetchState='ready';
                trafficSourceNote = '已取得會員雲端資料。';
                document.dispatchEvent(new CustomEvent('traffic-data-ready', {detail: data}));
            } catch (error) {
                if (ticket !== trafficRequestTicket) return;
                vipFetchState='failed';
                trafficSourceNote += ' 會員雲端服務目前無法連線，固定測速資料暫時無法取得。';
            }
        }
        applyFilterAndRender();
    } catch (error) {
        if (ticket!==trafficRequestTicket) return;
        vipFetchState=isVipUser?'failed':'idle';
        console.error("API 呼叫失敗:", error);
        document.getElementById("status-text").textContent = "資料快照暫時無法讀取，請檢查網路並重新整理。";
    }
}

function applyFilterAndRender() {
    if (!cachedData) return;

    if(refGroup){map.removeLayer(refGroup);refGroup=null;}
    markers.forEach(marker => map.removeLayer(marker));
    markers = [];
    markerById.clear();
    resultRows = [];
    resultPage = 1;

    const citySelect = document.getElementById("city-select");
    const typeSelect = document.getElementById("type-select");
    
    const selectedCityRaw = citySelect ? citySelect.value.trim() : "全部顯示";
    const selectedCity = selectedCityRaw.replace('臺', '台');
    const requestedType = typeSelect ? typeSelect.value.trim() : "科技執法";
    const partial = isVipUser && (vipFetchState==='loading'||vipFetchState==='failed');
    const selectedType = partial || !isVipUser ? '科技執法' : requestedType;
    const keyword = (document.getElementById('keyword-search')?.value || '').trim().replaceAll('臺','台').toLowerCase();

    const stateFilter=document.getElementById('point-state')?.value||'';
    let matchingCount = 0;
    let mappedCount = 0;
    let pendingCoordinateCount = 0;
    let announcementCount = 0;
    let mobileCount = 0;
    let plannedCount = 0;
    let mobileRecordCount = 0;
    let plannedRecordCount = 0;
    let vipCount = 0;

    cachedData.forEach(item => {
        if (item.record_role === "group") return;
        // 統一將「臺」替換為「台」比對
        const city = (item.city || "台中市").trim().replace('臺', '台');
        const district = item.district || "";
        const location = item.location || "未知路段";
        const type = item.type || "科技執法";
        const rules = item.rules || "無相關規定";

        const isSpeed = isSpeedCameraItem(item);

        // 會員權限過濾：若非 VIP，則隱藏固定式測速照相
        if (isSpeed && !isVipUser) {
            return;
        }

        const matchCity = (selectedCity === "全部顯示" || city === selectedCity || city.includes(selectedCity));
        
        // All non-speed enforcement types belong to the free core category.
        const matchType = selectedType === "全部展示" || (selectedType === "固定式測速照相" ? isSpeed : !isSpeed);

        const matchKeyword = !keyword || [city,district,location,type,rules].join(' ').replaceAll('臺','台').toLowerCase().includes(keyword);
        if (matchCity && matchType && matchKeyword && matchesState(item,stateFilter)) {
            matchingCount++;
            resultRows.push(item);
            if (item.equipment_mode === 'mobile') mobileRecordCount++;
            if (item.operational_status === 'planned') plannedRecordCount++;
            if (item.operational_status === "announcement_only") {
                announcementCount++;
                return;
            }

            if (hasVerifiedCoordinates(item)) {
                mappedCount++;
                if (item.equipment_mode === 'mobile') mobileCount++;
                if (item.operational_status === 'planned') plannedCount++;
                if (isSpeed) vipCount++;
                if (!map) return;
                const lat = parseFloat(item.latitude);
                const lng = parseFloat(item.longitude);

                // A shared canvas avoids thousands of DOM icons, shadows and
                // transformed emoji elements during map pan/zoom.
                const marker = L.circleMarker([lat, lng], {
                    renderer: pointRenderer,
                    radius: 6,
                    color: '#ffffff',
                    weight: 1.5,
                    fillColor: item.operational_status === 'planned' ? '#dc2626' : item.equipment_mode === 'mobile' ? '#7c3aed' : isSpeed ? '#d97706' : '#2563eb',
                    fillOpacity: 0.95
                }).addTo(map);

                const badgeHtml = item.operational_status === 'planned'
                    ? '<span style="background:#fee2e2;color:#b91c1c;font-size:.72rem;padding:2px 6px;border-radius:4px;font-weight:bold;margin-left:4px;">尚未啟用</span>'
                    : item.equipment_mode === 'mobile'
                    ? '<span style="background:#ede9fe;color:#6d28d9;font-size:.72rem;padding:2px 6px;border-radius:4px;font-weight:bold;margin-left:4px;">移動式測速公告路段</span>'
                    : isSpeed
                    ? '<span style="background: #fef3c7; color: #b45309; font-size: 0.72rem; padding: 2px 6px; border-radius: 4px; font-weight: bold; margin-left: 4px;">👑 VIP 測速照相</span>'
                    : '<span style="background: #e0f2fe; color: #0369a1; font-size: 0.72rem; padding: 2px 6px; border-radius: 4px; font-weight: bold; margin-left: 4px;">科技執法</span>';

                const popupHTML = () => `<b>${escapeHtml(item.city || "台中市")} ${escapeHtml(district)}</b> ${badgeHtml}<br>` +
                                  `地點：${escapeHtml(location)}<br>` +
                                  `取締項目：${escapeHtml(type)}<br>` +
                                  `違規規則：${escapeHtml(rules)}` +
                                  (item.direction ? `<br>拍攝方向：${escapeHtml(item.direction)}` : "") +
                                  (item.speed_limit ? `<br>公告速限：${escapeHtml(item.speed_limit)}` : "") +
                                  (item.equipment_mode === 'mobile' ? '<br><b style="color:#6d28d9">此標記表示公告路段，不代表固定相機。</b>' : '') +
                                  (item.operational_status === 'planned' ? '<br><b style="color:#b91c1c">此點位尚未啟用。</b>' : '');
                marker.bindPopup(popupHTML);
                markers.push(marker);
                markerById.set(String(item.id), marker);
            } else {
                pendingCoordinateCount++;
            }
        }
    });

    const CITY_CENTERS = {
        "台北市": [[25.0478, 121.5318], 12],
        "新北市": [[25.0114, 121.4627], 11],
        "基隆市": [[25.1276, 121.7392], 12],
        "桃園市": [[24.9936, 121.3010], 11],
        "新竹市": [[24.8138, 120.9675], 12],
        "新竹縣": [[24.8387, 121.0177], 11],
        "苗栗縣": [[24.5602, 120.8214], 11],
        "台中市": [[24.1477, 120.6736], 12],
        "彰化縣": [[24.0816, 120.5385], 11],
        "南投縣": [[23.9609, 120.9719], 11],
        "雲林縣": [[23.7092, 120.4313], 11],
        "嘉義市": [[23.4800, 120.4491], 12],
        "嘉義縣": [[23.4518, 120.2555], 11],
        "台南市": [[22.9997, 120.2270], 12],
        "高雄市": [[22.6273, 120.3014], 12],
        "屏東縣": [[22.6761, 120.4885], 11],
        "宜蘭縣": [[24.7570, 121.7530], 11],
        "花蓮縣": [[23.9871, 121.6016], 11],
        "台東縣": [[22.7583, 121.1444], 11],
        "澎湖縣": [[23.5711, 119.5793], 11],
        "金門縣": [[24.4493, 118.3766], 11],
        "連江縣": [[26.1557, 119.9404], 11]
    };

    if (map && selectedCity !== lastViewCity) {
        map.stop();
        if (selectedCity === "全部顯示" || selectedCity === "國道及其他道路") {
            map.setView([24.5000, 121.0000], 8, { animate: false });
        } else if (CITY_CENTERS[selectedCity]) {
            const [center, zoom] = CITY_CENTERS[selectedCity];
            map.setView(center, zoom, { animate: false });
        }
        lastViewCity = selectedCity;
    }

    const typeDesc = `（${selectedType}）`;
    if (isVipUser && !partial) {
        document.getElementById("status-text").innerHTML = 
            `「<strong>${selectedCityRaw}</strong>」${typeDesc}共收錄 <strong>${matchingCount}</strong> 筆；${map?"地圖已標示":"資料中有"} <strong style="color: #d97706; font-size: 1.1rem;">${mappedCount}</strong> 個驗證座標點位（含 ${vipCount} 處 VIP 測速），${pendingCoordinateCount} 筆待補座標 <span style="background: #fef3c7; color: #b45309; padding: 2px 6px; border-radius: 4px; font-size: 0.75rem; font-weight: bold; margin-left: 4px;">👑 VIP 解鎖模式</span>`;
    } else {
        document.getElementById("status-text").innerHTML = 
            `「<strong>${selectedCityRaw}</strong>」${typeDesc}共收錄 <strong>${matchingCount}</strong> 筆核心科技執法；${map?"地圖已標示":"資料中有"} <strong style="color: #2563eb; font-size: 1.1rem;">${mappedCount}</strong> 個驗證座標點位，${pendingCoordinateCount} 筆待補座標 <span style="background: #e0f2fe; color: #0284c7; padding: 2px 6px; border-radius: 4px; font-size: 0.75rem; font-weight: bold; margin-left: 4px;">免費版</span>`;
    }
    if (partial) {
        const note = vipFetchState==='loading' ? '正在取得會員資料' : '會員資料未載入，按「查詢地圖與清單」重試';
        const status=document.getElementById('status-text');
        status.innerHTML='<strong>'+note+'。目前僅顯示免費科技執法。</strong><br>'+status.innerHTML;
    }
    if (announcementCount) {
        document.getElementById("status-text").innerHTML += `<br>${announcementCount} 筆宣導公告不在地圖顯示。`;
    }
    if (mobileRecordCount || plannedRecordCount) document.getElementById("status-text").innerHTML += `<br><span style="color:#6d28d9">● 移動式公告 ${mobileRecordCount} 筆（${mobileCount} 個可定位路段）</span>；<span style="color:#b91c1c">● 尚未啟用 ${plannedRecordCount} 筆（${plannedCount} 個可定位點位）</span>。`;
    if (matchingCount === 0) {
        document.getElementById('status-text').innerHTML += '<br>目前尚無符合條件的收錄紀錄；不代表當地沒有設備。';
    } else if (mappedCount === 0 && pendingCoordinateCount > 0) {
        document.getElementById('status-text').innerHTML += '<br>已收錄的執法地點可在下方清單查詢，座標仍待確認。';
    }
    renderResultTable();
    renderCountyCoverage(selectedType, selectedCity);
    if (trafficSourceNote) document.getElementById('status-text').innerHTML += `<br>${escapeHtml(trafficSourceNote)}`;
}

function resultState(item) {
    if (item.equipment_mode === 'mobile') return '移動式公告';
    if (item.operational_status === 'planned') return '待啟用公告';
    if (item.operational_status === 'announcement_only') return '公告紀錄';
    return hasVerifiedCoordinates(item) ? '可顯示點位' : '待確認座標';
}

function sourceLink(item) {
    const source = [item.data_source,item.source_url].find(value => /^https?:\/\//i.test(value || ''));
    return source ? `<a href="${escapeHtml(source)}" target="_blank" rel="noopener noreferrer">官方來源 ↗</a>` : '<small>來源：'+escapeHtml(item.data_source || '原始官方名冊')+'</small>';
}

function renderResultTable() {
    const body = document.getElementById('results-body');
    if (!body) return;
    const pages = Math.max(1,Math.ceil(resultRows.length/RESULTS_PAGE_SIZE));
    resultPage = Math.min(Math.max(1,resultPage),pages);
    const start = (resultPage-1)*RESULTS_PAGE_SIZE;
    body.innerHTML = resultRows.slice(start,start+RESULTS_PAGE_SIZE).map(item => {
        const verified = hasVerifiedCoordinates(item);
        const action = verified && map ? `<br><button type="button" class="result-action" data-point-id="${escapeHtml(item.id)}">查看點位</button>` : '';
        return `<tr><td><strong>${escapeHtml(item.city)} ${escapeHtml(item.district)}</strong><br>${escapeHtml(item.location)}</td><td>${escapeHtml(item.type)}<small>${escapeHtml(item.rules)}</small></td><td><span class="coordinate-state${verified?'':' pending'}">${resultState(item)}</span>${verified?'':compareRoad(item)}</td><td>${sourceLink(item)}${action}<br><button class="result-action" type="button" data-save="${escapeHtml(item.id)}" aria-pressed="${savedIds.has(item.id)}">${savedIds.has(item.id)?'★ 已收藏':'☆ 收藏'}</button></td></tr>`;
    }).join('') || '<tr><td colspan="4" class="result-empty">沒有符合條件的收錄紀錄，請調整縣市、類型或關鍵字。</td></tr>';
    document.getElementById('results-count').textContent = `共 ${resultRows.length} 筆符合條件，顯示 ${resultRows.length?start+1:0}–${Math.min(start+RESULTS_PAGE_SIZE,resultRows.length)} 筆。`;
    document.getElementById('results-page').textContent = `第 ${resultPage} / ${pages} 頁`;
    document.getElementById('results-prev').disabled = resultPage===1;
    document.getElementById('results-next').disabled = resultPage===pages;
}

function renderCountyCoverage(selectedType, selectedCity) {
    const target = document.getElementById('county-coverage');
    if (!target) return;
    const cities = '台北市 新北市 基隆市 桃園市 新竹市 新竹縣 苗栗縣 台中市 彰化縣 南投縣 雲林縣 嘉義市 嘉義縣 台南市 高雄市 屏東縣 宜蘭縣 花蓮縣 台東縣 澎湖縣 金門縣 連江縣'.split(' ');
    const totals = new Map(cities.map(city=>[city,{rows:0,mapped:0}]));
    for (const item of cachedData || []) {
        if (item.record_role==='group') continue;
        const isSpeed=isSpeedCameraItem(item);
        if (isSpeed&&!isVipUser || (selectedType!=='全部展示' && (selectedType==='固定式測速照相'? !isSpeed:isSpeed))) continue;
        const total=totals.get((item.city||'').replaceAll('臺','台'));
        if (total) { total.rows++; if(hasVerifiedCoordinates(item)) total.mapped++; }
    }
    target.innerHTML=cities.map(city=>{const total=totals.get(city);return `<button type="button" data-city="${city}" aria-pressed="${city===selectedCity}"><strong>${city}</strong><small>收錄 ${total.rows} 筆 · 定位 ${total.mapped} 點</small></button>`;}).join('');
}

let sharedType='';
const savedIds=new Set();
const roadRefs=new WeakMap();
let refGroup;
function roadRef(r){return r.coordinate_status!=='verified' && roadRefs.get(r)}
function showReference(hit){
 if(!hit)return;
 if(refGroup)map.removeLayer(refGroup);
 const points=hit.refs||hit.nodes;
 if(!points||!points.length)return;
 refGroup=L.featureGroup().addTo(map);
 for(const p of points){
  const label=hit.refs?'公路局里程牌 '+Number(p.km)+' km，與公告里程相差 '+Number(p.diff)+' 公尺':'OSM 路口或門牌參考';
  L.circleMarker([p.lat,p.lon],{radius:9,color:'#78350f',fillColor:'#fbbf24',fillOpacity:.9,dashArray:'4 3'}).bindPopup(label+'<br>僅供核對，非設備位置，不計入提醒。').addTo(refGroup);
 }
 map.getContainer().scrollIntoView({block:'center'});
 map.fitBounds(refGroup.getBounds(),{maxZoom:17,padding:[35,35],animate:false});
 refGroup.getLayers()[0]?.openPopup();
}
function compareRoad(r){
 const query=encodeURIComponent([r.city,r.district,r.location].join(''));
 const link=(url,label)=>'<a target="_blank" rel="noopener noreferrer" href="'+url+'">'+label+'</a>';
 const hit=roadRef(r);
 return '<small>'+pendingReason(r)+'</small><small>'+link('https://www.google.com/maps/search/?api=1&amp;query='+query,'Google 地圖搜尋')+' · '+link('https://www.openstreetmap.org/search?query='+query,'OSM 搜尋')+'</small>'+
 (hit&&map?'<button type="button" class="result-action" data-ref="'+escapeHtml(r.id)+'">查看'+(hit.refs?'省道里程牌':'OSM 路口／門牌')+'參考</button><small>非設備定位，可能僅涵蓋部分路段。</small>':'');
}
function pendingReason(r){
 const note=r.coordinate_note||'';
 if(r.geometry_type==='LineString'||/區間|segment|端點/.test(note))return '需核對路段起訖點';
 if(/mileage/.test(note)||/公里|[0-9][kK]/.test(r.location||''))return '需比對官方道路里程';
 if(/outside/.test(note))return '行政區與來源不符';
 if(/intersection|multiple/i.test(note))return '交叉路口尚無唯一匹配';
 if(/address/.test(note))return '門牌細節尚待核對';
 return '尚缺可核對的座標';
}
function matchesState(r,state){
 switch(state){
 case 'reference':return !!roadRef(r);
 case 'saved':return savedIds.has(r.id);
 case 'mapped':return hasVerifiedCoordinates(r);
 case 'pending':return r.coordinate_status!=='verified';
 case 'mobile':return r.equipment_mode==='mobile';
 case 'planned':return r.operational_status==='planned';
 default:return true;
 }
}
function initQueryTools(){
 const el=id=>document.getElementById(id),state=el('point-state');
 if(!state)return;
 const city=el('city-select'),type=el('type-select'),word=el('keyword-search'),note=el('filter-note');
 const source=fetch('assets/road-references.json').then(res=>{if(!res.ok)throw new Error('HTTP '+res.status);return res.json();}).then(data=>new Map(data.rows.map(r=>[r.key,r]))).catch(()=>null);
 document.addEventListener('traffic-data-ready',async()=>{
  const rows=cachedData,lookup=await source;
  if(!lookup||!window.crypto?.subtle){note.textContent='參考位置未載入，請使用 HTTPS 或稍後重試。';return}
  await Promise.all(rows.filter(r=>r.coordinate_status!=='verified').map(async r=>{
   const bytes=new TextEncoder().encode([r.id,r.city,r.district,r.location].join(''));
   const key=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),n=>n.toString(16).padStart(2,'0')).join('');
   if(lookup.has(key))roadRefs.set(r,lookup.get(key));
  }));
  if(rows!==cachedData)return;
  if(state.value==='reference')applyFilterAndRender();else renderResultTable();
 });
 const valid=(select,v)=>Array.from(select.options).some(o=>o.value===v);
 const params=new URLSearchParams(location.hash.slice(1));
 if(valid(city,params.get('city')))city.value=params.get('city');
 if(params.get('state')!=='saved'&&valid(state,params.get('state')))state.value=params.get('state');
 if(valid(type,params.get('type'))&&params.get('type')!=='科技執法'){
   sharedType=params.get('type');note.textContent='分享的類型需 VIP 登入，未登入時顯示免費資料。';
 }
 word.value=(params.get('q')||'').slice(0,120);
 try{for(const id of JSON.parse(localStorage.getItem('m77-saved')||'[]'))savedIds.add(id)}catch{}
 state.onchange=()=>{note.textContent=state.value==='saved'?'收藏僅存於此瀏覽器，仍受縣市與會員權限限制。':'';applyFilterAndRender()};
 el('results-body').addEventListener('click',e=>{
   const ref=e.target.closest('[data-ref]');if(ref){const r=resultRows.find(x=>x.id===ref.dataset.ref);if(r)showReference(roadRef(r));return;}
   const button=e.target.closest('[data-save]');if(!button)return;
   const id=button.dataset.save;
   if(savedIds.has(id))savedIds.delete(id);else savedIds.add(id);
   try{localStorage.setItem('m77-saved',JSON.stringify([...savedIds]))}catch{note.textContent='瀏覽器無法儲存，收藏只保留到重新整理。'}
   if(state.value==='saved'){
     const index=Array.from(el('results-body').querySelectorAll('[data-save]')).indexOf(button);
     const page=resultPage;
     applyFilterAndRender();
     if(page>1){resultPage=page;renderResultTable()}
     const buttons=el('results-body').querySelectorAll('[data-save]');
     (buttons[Math.min(index,buttons.length-1)]||state).focus();
   }else{
     button.setAttribute('aria-pressed',String(savedIds.has(id)));
     button.textContent=savedIds.has(id)?'★ 已收藏':'☆ 收藏';
   }
 });
 el('reset-filter').onclick=()=>{
  if(refGroup){map.removeLayer(refGroup);refGroup=null;}
  sharedType='';city.selectedIndex=0;type.value='科技執法';state.value='';word.value='';note.textContent='';
  history.replaceState(null,'',location.pathname);applyFilterAndRender();
 };
 el('share-filter').onclick=async()=>{
  // Only carry the public release version, never arbitrary inbound query parameters.
  const link=new URL(location.pathname,location.origin);
  const version=new URLSearchParams(location.search).get('v');
  if(/^\d{8}[a-z]?$/i.test(version))link.searchParams.set('v',version);
  link.hash=new URLSearchParams({city:city.value,type:type.value,state:state.value==='saved'?'':state.value,q:word.value.trim().slice(0,120)});
  try{await navigator.clipboard.writeText(link.href);note.textContent='已複製篩選條件，不含收藏與登入資訊。'}catch{window.prompt('複製查詢連結',link.href)}
 };
}
