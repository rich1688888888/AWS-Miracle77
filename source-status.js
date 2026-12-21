document.addEventListener('DOMContentLoaded',async()=>{
    const target=document.getElementById('coverage-status');
    const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    try{
        const [coverageResponse,updateResponse,pdfResponse]=await Promise.all([fetch('assets/coverage-status.json',{cache:'no-store'}),fetch('update-status/latest.json',{cache:'no-store'}),fetch('update-status/pdf-latest.json',{cache:'no-store'})]);
        if(!coverageResponse.ok)throw Error('縣市檢核報告無法載入');
        const coverage=await coverageResponse.json();
        const update=updateResponse.ok?await updateResponse.json():null;
        const failed=update?.sources?.filter(s=>s.error)||[];
        const pdf=pdfResponse.ok?await pdfResponse.json():null;
        target.innerHTML=`<p>點位檢核日期：${esc(coverage.checked_at.slice(0,10))}。涵蓋 22 縣市的已收錄資料；完整率指「收錄資料的座標率」，不是全縣設備普查率。</p><p>最近雲端更新檢查：${esc(update?.checked_at?.slice(0,10)||'尚無紀錄')}。${!update ? '目前無法確認來源狀態。' : failed.length ? `${failed.length} 份來源連線失敗，保留舊資料：${failed.map(s=>esc(s.key)).join('、')}。` : '已檢查來源無連線失敗。'}</p><p>嘉義縣兩份及屏東一份 CSV 已於 ${esc(coverage.local_source_checked_at)} 從本機重新下載，正規化內容與已收錄來源相同；這項本機檢核不代表 AWS 後續連線已修復。</p><p>PDF 自動檢查：${pdf ? `${pdf.pdf_sources.length} 份已登錄公告；${pdf.pdf_sources.filter(r=>r.result==='changed_requires_validation').length} 份內容變更待核對、${pdf.pdf_sources.filter(r=>r.result==='source_unavailable').length} 份無法讀取。文字型 PDF 變更會擷取全文，掃描圖片仍需 OCR，未核對內容不會直接產生圖釘。` : '尚未取得檢查紀錄。'}</p><div class="table-wrap"><table><thead><tr><th>縣市</th><th>核心收錄</th><th>核心可定位</th><th>測速收錄</th><th>待補或需複核座標</th></tr></thead><tbody>${coverage.counties.map(r=>`<tr><td>${esc(r.city)}</td><td>${r.core}</td><td>${r.core_mapped}</td><td>${r.speed}</td><td>${r.unresolved}</td></tr>`).join('')}</tbody></table></div>`;
    }catch(error){target.textContent=error.message;}
});
