/* Page names only, recorded after an explicit visitor choice. */
document.addEventListener('DOMContentLoaded',async()=>{
    const auth=window.MIRACLE77_AUTH;if(!auth)return;
    const page=location.pathname.split('/').pop()||'index.html';
    const pages=['index.html','map.html','analytics.html','architecture.html','poc.html','budget.html','log.html','feedback.html','admin.html'];
    if(!pages.includes(page))return;
    const get=()=>{try{return localStorage.getItem('miracle77-activity-consent');}catch{return null;}};
    const store=value=>{try{localStorage.setItem('miracle77-activity-consent',value);}catch{}};
    let recordedFor=null;
    const footer=document.createElement('div');footer.className='insights-tools';
    const feedback=document.createElement('a');feedback.href='feedback.html';feedback.textContent='填寫滿意度回饋';
    const admin=document.createElement('a');admin.href='admin.html';admin.textContent='管理後台';admin.hidden=true;
    const privacy=document.createElement('button');privacy.type='button';privacy.textContent='瀏覽紀錄設定';
    footer.append(feedback,privacy);document.querySelector('.main-content')?.appendChild(footer);
    const navFeedback=feedback.cloneNode(true);if(page==='feedback.html')navFeedback.classList.add('active');if(page==='admin.html')admin.classList.add('active');
    document.querySelector('.sidebar')?.append(navFeedback,admin);
    const notice=document.createElement('aside');notice.className='activity-notice';notice.hidden=true;
    const text=document.createElement('p');text.textContent='是否允許記錄本站的頁面瀏覽？只記錄頁面名稱、時間與登入帳號，供四位專題管理員查看，保留 30 天；不記錄站外瀏覽、搜尋內容或定位。不同意仍可使用網站。';
    const allow=document.createElement('button');allow.type='button';allow.textContent='允許記錄';
    const deny=document.createElement('button');deny.type='button';deny.textContent='不同意';
    notice.append(text,allow,deny);document.body.appendChild(notice);
    async function record(){
        if(get()!=='yes')return;
        const actor=auth.user?.username||'guest';if(recordedFor===actor)return;
        recordedFor=actor;
        try{await auth.request('activity',{page,consent:true});}catch{recordedFor=null;}
    }
    function membership(){admin.hidden=!auth.user?.admin;record();}
    privacy.addEventListener('click',()=>{notice.hidden=false;});
    allow.addEventListener('click',()=>{store('yes');notice.hidden=true;record();});
    deny.addEventListener('click',()=>{store('no');notice.hidden=true;});
    await auth.ready;membership();notice.hidden=get()!==null;
    document.addEventListener('auth-changed',membership);
});

document.addEventListener('DOMContentLoaded',()=>{
 const side=document.querySelector('.sidebar');
 if(!side||!window.HTMLDialogElement)return;
 const trigger=document.createElement('button');
 trigger.type='button';trigger.className='site-find';trigger.textContent='搜尋功能　Ctrl K';
 side.querySelector('.logo')?.after(trigger);
 if(!trigger.isConnected)side.prepend(trigger);
 const dialog=document.createElement('dialog');dialog.id='site-jump';dialog.setAttribute('aria-label','搜尋網站功能');
 dialog.innerHTML='<header><strong>快速前往</strong><button type="button">關閉</button></header><input type="search" placeholder="搜尋頁面、功能或本頁標題" aria-label="搜尋功能"><small role="status"></small><nav aria-label="搜尋結果"></nav>';
 document.body.append(dialog);
 const input=dialog.querySelector('input'),nav=dialog.querySelector('nav');
 const status=dialog.querySelector('[role=status]');
 const normalize=s=>s.normalize('NFKC').replaceAll('臺','台').trim().toLowerCase();
 function render(){
  const entries=[...Array.from(side.querySelectorAll('a[href]:not([hidden])'),a=>[a.textContent.trim(),a.getAttribute('href')]),
   ['沿線查詢與附近提醒','map.html#trip-tools'],['點位清單與收藏','map.html#results-heading'],['歷史資料版本','analytics.html#history-panel'],['期末功能比較','index.html#final-progress'],['AI 語音問答','map.html#m77help'],['會員登入','map.html#vip-modal'],['測試 AWS API（跨組測試）','poc.html#final-api-panel'],['本週工作紀錄','log.html#week-current']];
  document.querySelectorAll('.main-content h2').forEach((h,i)=>{if(!h.closest('[hidden],dialog,.modal')&&h.getClientRects().length){if(!h.id)h.id='section-'+i;entries.push([h.textContent.trim(),'#'+h.id])}});
  const query=normalize(input.value);
  nav.replaceChildren();
  for(const [label,url] of entries){
   if(!normalize(label).includes(query))continue;
   const a=document.createElement('a');a.textContent=label;a.href=url;a.onclick=()=>dialog.close();nav.append(a);
  }
  status.textContent=nav.childElementCount
   ? '找到 '+nav.childElementCount+' 項。可用上下鍵選取，Enter 前往。'
   : '查無功能，請試試「地圖」或「沿線」。';
 }
 trigger.onclick=()=>{input.value='';render();dialog.showModal();input.focus()};
 dialog.querySelector('button').onclick=()=>dialog.close();input.oninput=render;
 dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close()});
 dialog.addEventListener('keydown',e=>{
  if(e.isComposing||e.keyCode===229||e.altKey||e.ctrlKey||e.metaKey)return;
  if(e.key==='Escape'){e.preventDefault();dialog.close();return}
  if(e.target===input&&e.key==='Enter'){
   e.preventDefault();nav.querySelector('a')?.click();return;
  }
  if(e.key!=='ArrowDown'&&e.key!=='ArrowUp')return;
  if(e.target!==input&&!nav.contains(e.target))return;
  e.preventDefault();
  const down=e.key==='ArrowDown';
  const next=e.target===input
   ? (down?nav.firstElementChild:nav.lastElementChild)
   : (down?e.target.nextElementSibling:e.target.previousElementSibling);
  (next||input).focus();
 });
 document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!document.querySelector('dialog[open]')){e.preventDefault();trigger.click()}});
});

document.addEventListener('DOMContentLoaded',()=>{
    const progress=document.createElement('div');
    progress.className='read-progress';
    progress.setAttribute('aria-hidden','true');
    document.body.append(progress);
    let frame;
    function update(){
        if(frame)return;
        frame=requestAnimationFrame(()=>{
            const height=document.documentElement.scrollHeight-innerHeight;
            progress.style.transform='scaleX('+(height>0?Math.min(1,Math.max(0,scrollY/height)):0)+')';
            frame=null;
        });
    }
    addEventListener('scroll',update,{passive:true});
    addEventListener('resize',update);
    if(window.ResizeObserver)new ResizeObserver(update).observe(document.body);
    update();
    const reduced=matchMedia('(prefers-reduced-motion: reduce)');
    for(const el of document.querySelectorAll('#status-text,#trip-message,#tickets-status,#speed-status,#final-api-status,#filter-note,#admin-message')){
        let flash;
        function refresh(){
            const busy=/^(?:⏳\s*)?正在|載入中|查詢中|處理中/.test(el.textContent.trim());
            el.setAttribute('aria-busy',String(busy));
            flash?.cancel();
            if(!busy&&!reduced.matches&&el.textContent.trim()&&el.animate){
                flash=el.animate([{backgroundColor:'rgba(74,190,255,.19)'},{backgroundColor:'transparent'}],{duration:420});
            }
        }
        new MutationObserver(refresh).observe(el,{subtree:true,characterData:true,childList:true});
    }
    const check=document.querySelector('.coverage-check');
    if(!check)return;
    const region=document.getElementById('coverage-detail');
    const stat=document.querySelector('.trip-hero-stat strong');
    check.onclick=async()=>{
        if(check.getAttribute('aria-expanded')==='true'){
            check.setAttribute('aria-expanded','false');region.hidden=true;
            check.textContent='查看各縣市筆數';return;
        }
        region.hidden=false;check.disabled=true;
        region.textContent='正在核對免費點位快照…';region.setAttribute('aria-busy','true');
        try{
            const data=await window.MIRACLE77_DATA.loadCore();
            const counts=new Map();
            for(const row of data.rows){
                const name=String(row.city||'').trim().replaceAll('台','臺');
                if(!name)throw Error();
                counts.set(name,(counts.get(name)||0)+1);
            }
            const date=data.published_at&&Number.isFinite(Date.parse(data.published_at))
                ?new Date(data.published_at).toLocaleDateString('zh-TW',{timeZone:'Asia/Taipei'}):'未提供';
            stat.textContent=counts.size;
            const list=document.createElement('ul');
            for(const [city,n] of [...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],'zh-TW'))){
                const li=document.createElement('li'),num=document.createElement('b');
                num.textContent=n.toLocaleString('zh-TW');li.append(city,num);list.append(li);
            }
            region.replaceChildren('免費科技執法快照 · 發布日期 '+date+'（臺灣時間） · 共 '+data.rows.length.toLocaleString('zh-TW')+' 筆',list,'統計包含尚未核實座標的紀錄。收錄筆數不等於地圖圖釘數、現役設備數或開單件數。');
            check.setAttribute('aria-expanded','true');check.textContent='收合縣市筆數';
        }catch{
            stat.textContent='—';region.textContent='暫時無法驗證快照，請稍後再試。';check.textContent='重新查驗';
        }finally{check.disabled=false;region.setAttribute('aria-busy','false');}
    };
});

// Keep deep links in view while asynchronous tables above them expand.
document.addEventListener('DOMContentLoaded',()=>{
 let cancel=()=>{};
 function align(){
  cancel();
  const id=location.hash.slice(1);
  if(!id || id==='m77help')return;
  const target=document.getElementById(id);
  if(!target)return;
  if(id==='vip-modal'){
   target.addEventListener('close',()=>{if(location.hash==='#vip-modal')history.replaceState(null,'',location.pathname+location.search)},{once:true});
   document.getElementById('btn-toggle-vip')?.click();
   return;
  }
  if(target.matches('dialog,[hidden]'))return;
  const controller=new AbortController();
  const place=()=>target.scrollIntoView({block:'start',behavior:'instant'});
  const ob=new ResizeObserver(place);
  const timer=setTimeout(()=>cancel(),15000);
  cancel=()=>{clearTimeout(timer);ob.disconnect();controller.abort()};
  for(const type of ['wheel','touchstart','pointerdown','keydown','pagehide'])window.addEventListener(type,cancel,{signal:controller.signal,passive:true});
  ob.observe(document.querySelector('.main-content')||document.body);
  place();
 }
 window.addEventListener('hashchange',align);
 align();
});
