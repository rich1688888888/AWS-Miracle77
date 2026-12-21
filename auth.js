/* Classroom membership: role decisions come from the server account record. */
(()=>{
    let user=null,token=sessionStorage.getItem('miracle77-session')||'',api='';
    const $=id=>document.getElementById(id);
    function assign(value,emit=true){user=value;if(emit)document.dispatchEvent(new CustomEvent('auth-changed'));render();}
    function clear(){token='';sessionStorage.removeItem('miracle77-session');assign(null);}
    async function request(path,payload){
        if(!api)throw Error('會員服務暫時無法連線');
        const headers={'Content-Type':'application/json'};if(token)headers.Authorization='Bearer '+token;
        const response=await fetch(path==='reset-password'?api+'-recovery':api+'/'+path,{method:payload===undefined?'GET':'POST',headers,body:payload===undefined?undefined:JSON.stringify(payload),cache:'no-store',signal:AbortSignal.timeout(30000)});
        const result=await response.json();
        if(response.status===401&&path!=='login')clear();
        if(!response.ok)throw Error(result.error||'會員服務暫時無法使用');
        return result;
    }
    function render(){
        if(!$('auth-login-form'))return;
        if($('recovery-open')) {
            $('recovery-open').hidden=!!user;
            $('recovery-form').hidden=true;
            $('recovery-form').reset();
        }
        $('auth-login-form').hidden=!!user;$('auth-account').hidden=!user;
        $('auth-title').textContent=user?'我的會員帳號':'登入奇蹟77';
        $('auth-account-name').textContent=user?(user.kind==='teacher_demo'?'教師展示帳號':user.username):'';
        $('auth-account-role').textContent=user?.vip?'VIP 會員：可使用全部展示與固定式測速圖資':'一般會員：可使用科技執法免費核心';
        $('auth-password-form').hidden=!user||user.kind==='teacher_demo';
        $('auth-demo-note').hidden=!!user;
    }
    const ready=(async()=>{
        try{const r=await fetch('assets/auth-config.json',{cache:'no-store'});if(!r.ok)throw Error();api=(await r.json()).api.replace(/\/$/,'');
            if(token){try{const me=await request('me');assign(me.user,false);}catch{token='';sessionStorage.removeItem('miracle77-session');}}
        }catch{api='';}
        render();
    })();
    window.MIRACLE77_AUTH={ready,request,refresh:async()=>{assign((await request('me')).user);},expire:clear,headers:()=>token?{Authorization:'Bearer '+token}:{},get user(){return user;},get pointsUrl(){return api+'/points';}};
    document.addEventListener('DOMContentLoaded',()=>{
        render();
        $('auth-login-form')?.addEventListener('submit',async event=>{
            event.preventDefault();const button=$('auth-submit');button.disabled=true;$('auth-message').textContent='登入中…';
            try{await ready;const initial=$('auth-password').value===$('auth-username').value.trim();const result=await request('login',{username:$('auth-username').value.trim(),password:$('auth-password').value});
                token=result.token;sessionStorage.setItem('miracle77-session',token);$('auth-password').value='';assign(result.user);
                if(initial && result.user.kind==='student'){
                    $('auth-message').textContent='你仍在使用學號當密碼，請在這裡改成至少 10 字的專用密碼。';
                    $('auth-old-password').focus();
                }else{$('auth-message').textContent='登入成功';closeVipModal();}
            }catch(error){$('auth-message').textContent=error.message;}finally{button.disabled=false;}
        });
        $('recovery-open')?.addEventListener('click',()=>{
            $('auth-message').textContent='';$('auth-password').value='';
            $('recovery-form').hidden=false;$('recovery-open').hidden=true;$('auth-login-form').hidden=true;
            $('recovery-id').value=$('auth-username').value.trim();$('recovery-id').focus();
        });
        $('recovery-back')?.addEventListener('click',()=>{render();$('auth-message').textContent='';});
        $('recovery-form')?.addEventListener('submit',async e=>{
            e.preventDefault();
            const message=$('auth-message'), password=$('recovery-new').value,username=$('recovery-id').value.trim(),code=$('recovery-code').value.trim();
            if(password!==$('recovery-repeat').value){message.textContent='兩次密碼不一致';return;}
            const button=e.currentTarget.querySelector('[type=submit]');button.disabled=true;
            try{
                await ready;
                const result=await request('reset-password',{username,code,password});
                clear();render();$('auth-username').value=username;message.textContent=result.message;
            }catch(err){message.textContent=err.message;}finally{button.disabled=false;}
        });
        $('auth-logout')?.addEventListener('click',async()=>{
            try{await request('logout',{});}catch{}finally{clear();$('auth-message').textContent='已登出';closeVipModal();}
        });
        $('auth-password-form')?.addEventListener('submit',async event=>{
            event.preventDefault();const button=$('auth-password-submit');button.disabled=true;
            try{const result=await request('password',{old_password:$('auth-old-password').value,new_password:$('auth-new-password').value});
                $('auth-old-password').value='';$('auth-new-password').value='';clear();$('auth-message').textContent=result.message;
            }catch(error){$('auth-message').textContent=error.message;}finally{button.disabled=false;}
        });
        document.addEventListener('keydown',event=>{if(event.key==='Escape'&&typeof closeVipModal==='function')closeVipModal();});
    });
})();
