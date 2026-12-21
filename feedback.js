document.addEventListener('DOMContentLoaded',async()=>{
    const auth=window.MIRACLE77_AUTH,$=id=>document.getElementById(id);await auth.ready;
    function state(){const logged=!!auth.user;$('feedback-fields').disabled=!logged;$('feedback-login-note').hidden=logged;}
    state();document.addEventListener('auth-changed',state);
    $('feedback-form').addEventListener('submit',async event=>{
        event.preventDefault();$('feedback-submit').disabled=true;$('feedback-message').textContent='送出中…';
        try{const result=await auth.request('feedback',{score:Number(new FormData(event.target).get('score')),feature:$('feedback-feature').value,comment:$('feedback-comment').value,anonymous:$('feedback-anonymous').checked});
            $('feedback-message').textContent=result.message;event.target.reset();
        }catch(error){$('feedback-message').textContent=error.message;}finally{$('feedback-submit').disabled=false;}
    });
});
