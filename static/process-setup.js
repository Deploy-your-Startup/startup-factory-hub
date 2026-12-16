import {sprowiFigure} from './sprowi-figure.js';

const starting=new Set();
let activity={};

function syncActivity(){
 for(const notice of document.querySelectorAll('[data-process-setup]')){
  const working=starting.has(notice.dataset.factory)||!!(activity.busy&&activity.initializing&&activity.factoryId===notice.dataset.factory);
  const button=notice.querySelector('[data-setup-initialize]');
  if(button)button.disabled=starting.size>0||!!activity.busy;
  if(button)button.textContent=working?'Analyzing …':'Initialize';
  notice.setAttribute('aria-busy',String(working));
  const progress=notice.querySelector('[data-setup-progress]');
  if(progress)progress.hidden=!working;
 }
}
document.addEventListener('factory-coach-updated',event=>{activity=event.detail||{};syncActivity();});

export function updateProcessSetup(activeFactory, initialize, configure, factories=[]) {
 for(const notice of document.querySelectorAll('[data-process-setup]')){
  const factory=notice.dataset.setupOwner?factories.find(f=>f.id===notice.dataset.setupOwner):activeFactory;
  const missing=factory?.process_setup?.missing_files||[];
  notice.hidden=!missing.length;
  const configureButton=notice.querySelector('[data-setup-configure]');
  if(configureButton){configureButton.onclick=()=>configure(factory.id);notice.querySelector('[data-setup-missing]').textContent='Missing in the repository: '+missing.join(', ');continue;}
  notice.querySelector('[data-setup-missing]').textContent='Missing in the repository: '+missing.join(', ');
  if(notice.dataset.factory!==factory?.id){notice.dataset.factory=factory?.id||'';notice.querySelector('[data-setup-error]').textContent='';}
  if(!notice.querySelector('[data-setup-progress]')){
   const progress=document.createElement('div');
   progress.className='process-setup-progress';progress.dataset.setupProgress='';progress.hidden=true;
   progress.setAttribute('role','status');
   progress.innerHTML='<span>Sprowi is analyzing your startup …</span><div class="process-setup-track" aria-hidden="true"><div class="process-setup-walker"><svg class="sprowi-character" data-pose="walking" data-facing="right" viewBox="0 0 72 100">'+sprowiFigure()+'</svg></div></div>';
   notice.querySelector('[data-setup-error]').before(progress);
  }
  const button=notice.querySelector('[data-setup-initialize]');
  button.onclick=async()=>{
   if(button.disabled)return;
   const id=factory.id;
   starting.add(id);notice.querySelector('[data-setup-error]').textContent='';syncActivity();
   try{await initialize(id);}catch(error){if(notice.dataset.factory===id)notice.querySelector('[data-setup-error]').textContent=error.message;}
   finally{starting.delete(id);syncActivity();}
  };
 }
 syncActivity();
}

export function setupNotice(){
 const notice=document.createElement('section');
 notice.className='process-setup';notice.dataset.processSetup='';notice.hidden=true;
 notice.innerHTML='<div><strong>Process files are missing.</strong><p data-setup-missing role="status"></p><p class="hint">The agent analyzes the repository and proposes the missing files. Review and approve them before they are saved in Git.</p><p data-setup-error class="dialog-error" role="alert"></p></div><button type="button" class="primary" data-setup-initialize>Initialize</button>';
 return notice;
}
