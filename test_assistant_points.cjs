const fs=require('fs'),vm=require('vm'),assert=require('assert');
const rows=JSON.parse(fs.readFileSync('audit/current-points.json'));
const box={querySelector:s=>s==='textarea'?q:s==='form'?form:s==='[role=status]'?out:send,querySelectorAll:()=>[]},q={},out={append(){}},send={scrollIntoView(){}},form={},auth={ready:Promise.resolve(),user:{vip:true},request:async()=>({answer:'model'})};
const ctx=vm.createContext({setInterval,clearInterval,document:{querySelector:()=>box,addEventListener(){},createElement:()=>({style:{}})},window:{MIRACLE77_AUTH:auth,MIRACLE77_TRAFFIC:()=>({rows,scope:'all'})},console});
const src=fs.readFileSync('script.js','utf8');vm.runInContext(src.slice(src.indexOf('function isSpeedCameraItem'),src.indexOf('function escapeHtml')),ctx);
vm.runInContext(fs.readFileSync('map.html','utf8').split('<script>').pop().split('</script>')[0],ctx);
(async()=>{for(const [question,vip,pattern] of [['台中市西屯區有哪些科技執法？',true,/西屯區.*科技執法\n收錄 [1-9]/],['嘉義縣固定測速',false,/VIP/],['嘉義縣固定測速',true,/收錄 [1-9]/],['臺北市不存在路',true,/收錄 0/],['怎麼查沿線點位？',false,/model/]]){
q.value=question;auth.user.vip=vip;await form.onsubmit({preventDefault(){}});console.log(out.textContent.slice(0,55));assert.match(out.textContent,pattern)}})()
