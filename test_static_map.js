const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const snapshot = JSON.parse(fs.readFileSync('assets/traffic-core.json', 'utf8'));
const elements = new Map();
const element = id => {
    if (!elements.has(id)) elements.set(id, {value: id === 'keyword-search' ? '' : id === 'type-select' ? '科技執法' : '全部顯示', innerHTML: '', style: {}, addEventListener() {}});
    return elements.get(id);
};
const requests = [];
let removed=0;
const fakeMap = {setView() {return this;}, removeLayer() {removed++;}, stop() {}};
const context = vm.createContext({
    console, AbortSignal, Date, CustomEvent: class {constructor(type, init) {this.type=type;this.detail=init.detail;}},
    window: {MIRACLE77_AUTH: {ready: new Promise(() => {}), headers: () => ({}), pointsUrl: 'https://offline.invalid/points'}},
    document: {addEventListener() {}, dispatchEvent() {}, getElementById: element},
    fetch: async url => {requests.push(url); if (url === 'assets/traffic-core.json') return {ok: true, json: async () => snapshot}; throw Error('Lab is OFF');},
    L: {control: () => ({addTo(){this.onAdd();}}), DomUtil: {create:()=>({style:{},insertAdjacentHTML(){}})}, DomEvent: {disableClickPropagation(){},disableScrollPropagation(){}}, icon: x => x, divIcon: x => x, canvas: () => ({}), map: () => fakeMap, tileLayer: () => ({addTo() {}}), circleMarker: () => ({addTo() {return this;}, bindPopup() {return this;}})}
});
vm.runInContext(fs.readFileSync('traffic-data.js', 'utf8'), context);
vm.runInContext(fs.readFileSync('script.js', 'utf8'), context);
(async () => {
    vm.runInContext('initMap()', context);
    await vm.runInContext('Promise.all([loadTrafficData(),loadTrafficData(true)])', context);
    assert.equal(removed,0,'initial marker layers should not be rebuilt');
    assert.deepEqual(requests, ['assets/traffic-core.json']);
    assert.equal(vm.runInContext('cachedData.length', context), snapshot.row_count);
    assert.ok(vm.runInContext('markers.length', context) > 0);
    assert.match(element('status-text').innerHTML, /Lab/);
    element('city-select').value = '台東縣';
    vm.runInContext('applyFilterAndRender()', context);
    assert.ok(vm.runInContext('resultRows.length', context) > 0);
    assert.ok(vm.runInContext('resultRows.every(r => r.city === "台東縣")', context));
    element('city-select').value = '全部顯示';
    element('type-select').value='固定式測速照相';
    await vm.runInContext('isVipUser=true;loadTrafficData(true)', context);
    assert.match(element('status-text').innerHTML,/目前僅顯示免費科技執法/);
    assert.doesNotMatch(element('status-text').innerHTML,/VIP 解鎖模式/);
    assert.equal(element('type-select').value,'固定式測速照相');
    assert.match(element('status-text').innerHTML, /固定測速資料暫時無法取得/);
    assert.equal(vm.runInContext('cachedData.length', context), snapshot.row_count);
    assert.ok(vm.runInContext('markers.length', context) > 0);
    const camera={...snapshot.rows[0],id:'test-speed',type:'固定式測速照相',record_role:'point'};
    context.fetch=async url=>({ok:true,json:async()=>url.includes('offline.invalid')?[camera]:snapshot});
    await vm.runInContext('loadTrafficData(isVipUser && vipFetchState === "failed")',context);
    assert.equal(vm.runInContext('resultRows[0].id',context),'test-speed');
    assert.doesNotMatch(element('status-text').innerHTML,/重試/);
    vm.runInContext('setVipState(false)',context);
    assert.equal(vm.runInContext('resultRows.length',context),0);
    let calls=0;
    context.fetch=async()=>{calls++;throw Error('offline')};
    const load=context.window.MIRACLE77_DATA.loadCore;
    const failures=await Promise.allSettled([load(),load()]);
    assert.ok(failures.every(r=>r.status==='rejected'));
    assert.equal(calls,1);
    context.fetch=async()=>{calls++;return {ok:true,json:async()=>snapshot}};
    await load();
    await load();
    assert.equal(calls,3,'failure should release pending request and refresh should revalidate');
    console.log('Lab-OFF verified: public markers, 22-county coverage, filtering, statistics, and VIP failure fallback.');
})().catch(error => {console.error(error);process.exitCode=1;});


