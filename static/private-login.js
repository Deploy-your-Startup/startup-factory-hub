// The single-owner pilot can verify an account without enabling provider writes.
export async function privateLogin(token, enabled) {
 const dialog=document.createElement('dialog');
 dialog.className='connection-dialog';
 dialog.id='private-login';
 dialog.setAttribute('aria-labelledby','private-title');
 dialog.innerHTML=`<div class="dialog-head"><div><span class="eyebrow">02 / MODEL &amp; AGENT</span>
 <h2 id="private-title">Server access</h2></div>
 <button class="quiet" aria-label="Close model access">✕</button></div>
 <p class="muted">The server manages credentials for orders. Provider discovery and manual keys are disabled.</p>
 <section hidden><h3>ChatGPT sign-in check</h3>
 <p class="hint">Verify your personal account on this server. This check won't change the model for orders or send a prompt.</p>
 <p role="status" aria-live="polite"></p>
 <div hidden><p><strong style="letter-spacing:.1em;user-select:all"></strong> <button class="quiet">Copy code</button></p>
 <p>Enter this code only on OpenAI’s device page. Never share it.</p>
 <p><a href="https://auth.openai.com/codex/device" target="_blank" rel="noopener noreferrer">Continue to OpenAI ↗</a></p></div>
 <button class="primary" disabled>Continue with ChatGPT</button></section>`;
 document.body.append(dialog);
 const find=s=>dialog.querySelector(s);
 const button=find('.primary'), status=find('[role=status]'), box=find('section div'), copy=find('section .quiet');
 let timer, action='start';
 find('.quiet').onclick=()=>dialog.close();
 dialog.onclose=()=>{clearTimeout(timer);dialog.remove();};
 dialog.showModal();
 if(!enabled)return;
 find('section').hidden=false;
 copy.onclick=async()=>{
  try{await navigator.clipboard.writeText(find('strong').textContent);copy.textContent='Copied';}
  catch{copy.textContent='Select the code to copy';}
 };
 button.onclick=()=>refresh(action);
 async function refresh(command){
  clearTimeout(timer);
  if(command!=='status'){button.disabled=true;status.textContent=command==='start'?'Requesting a code…':'Disconnecting…';}
  try{
   const response=await fetch('/private/device/'+command,{method:'POST',headers:{Authorization:'Bearer '+token},cache:'no-store'});
   if(!response.ok)throw Error();
   const data=await response.json();
   if(!dialog.open)return;
   const waiting=data.status==='waiting', verified=data.status==='verified';
   if(data.status==='failed')throw Error();
   box.hidden=!waiting;
   find('strong').textContent=waiting?data.code:'';
   action=waiting||verified?'disconnect':'start';
   button.textContent=waiting?'Cancel sign-in':verified?'Disconnect':'Continue with ChatGPT';
   button.disabled=false;
   status.textContent=waiting?'Waiting for OpenAI confirmation…':verified?'ChatGPT verified. Temporary access is removed within five minutes.':command==='disconnect'?'Disconnected.':'';
   if(waiting||verified)timer=setTimeout(()=>refresh('status'),waiting?2000:5000);
   else copy.textContent='Copy code';
  }catch{
   box.hidden=true;find('strong').textContent='';
   status.textContent='Could not confirm the session. Check server availability and try again.';
   action='status';button.textContent='Check again';button.disabled=false;
  }
 }
 await refresh('status');
}
