export function updateProcessSetup(factory, initialize) {
 const missing=factory?.process_setup?.missing_files||[];
 for(const notice of document.querySelectorAll('[data-process-setup]')){
  notice.hidden=!missing.length;
  notice.querySelector('[data-setup-missing]').textContent='Missing in the repository: '+missing.join(', ');
  if(notice.dataset.factory!==factory?.id){notice.dataset.factory=factory?.id||'';notice.querySelector('[data-setup-error]').textContent='';}
  const button=notice.querySelector('[data-setup-initialize]');
  button.onclick=async()=>{
   button.disabled=true;notice.querySelector('[data-setup-error]').textContent='';
   try{await initialize(factory.id);}catch(error){notice.querySelector('[data-setup-error]').textContent=error.message;}
   finally{button.disabled=false;}
  };
 }
}
