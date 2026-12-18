import {config} from './windmill-api.js';
const $=id=>document.getElementById(id);
let hooks,catalog=null,signature='',loading=false,generation=0,error='';
const providerSignature=()=>JSON.stringify([hooks.getContext().state?.provider||null,hooks.getContext().state?.model_providers||[]]);
// Local UI only. Never share a catalog between signed-in Windmill users.
const catalogKey=workspace=>'factory-local-models-v1:'+workspace;
function cachedModels(key,signature){
 try{
  const saved=JSON.parse(sessionStorage.getItem(key));
  if(saved?.signature===signature&&Date.now()<saved.expires)return saved.catalog;
 }catch{} // Storage may be disabled.
}
const storageKey=()=>hooks.chatKey()+':model-choice';
const catalogs=()=>catalog?.providers|| (catalog?.models?[catalog]:[]);
const choices=()=>catalogs().flatMap(c=>c.models.map(model=>({model,provider:c,value:c.connection_id?JSON.stringify([c.connection_id,model]):model})));
function chosen(){
 const available=choices(),saved=sessionStorage.getItem(storageKey()),session=hooks.session();
 const prior=available.find(v=>v.model===session?.model&&v.provider.provider_id===session?.provider_id)?.value;
 const fallback=available.find(v=>v.model===catalog?.model&&v.provider.provider_id===catalog?.provider_id)?.value;
 return [saved,prior,fallback,available[0]?.value].find(value=>available.some(v=>v.value===value))||'';
}
export function coachModelRequest(){
 const selected=choices().find(v=>v.value===$('coach-model').value);
 return !loading&&selected?{model:selected.model,provider_id:selected.provider.provider_id,...(selected.provider.connection_id?{connection_id:selected.provider.connection_id}:{})}:null;
}
export function renderCoachModels(){
 const select=$('coach-model'),selected=chosen(),available=choices(),options=JSON.stringify([available,selected,loading]);
 if(select.dataset.options!==options){select.dataset.options=options;select.replaceChildren();
 if(!available.length)select.append(new Option(loading?'Loading models …':'No model available',''));
 for(const c of catalogs()){const group=document.createElement('optgroup');group.label=c.provider_name;for(const choice of available.filter(v=>v.provider===c))group.append(new Option(choice.model+(choice.model===catalog?.model&&c.provider_id===catalog?.provider_id?' · Standard':''),choice.value));select.append(group);}select.value=selected;}
 select.disabled=loading||hooks.isBusy()||!available.length;$('coach-model-reload').disabled=loading||hooks.isBusy();
 $('coach-model-connect').hidden=!!hooks.getContext().state?.provider;$('coach-model-connect').disabled=hooks.isBusy();
 const current=available.find(v=>v.value===selected)?.provider;
 $('coach-model-status').textContent=error||(loading?'Loading available models through your access …':current?.warning||(current?.provider_name?current.provider_name+' · Selection applies to this chat only.':'Connect a model provider to chat with the factory agent.'));
}
export async function updateCoachModels(force=false){
 if(!$('factory-coach').open&&!force)return;const next=providerSignature();if(!force&&next===signature){renderCoachModels();return;}
 signature=next;const request=++generation;loading=true;catalog=null;error='';renderCoachModels();hooks.onChange();
 try{
  const settings=await config(),key=catalogKey(settings.workspace);
  const cached=settings.localAccess&&!force&&cachedModels(key,next);
  const data=cached||await hooks.api('/factory/coach-models');
  if(request!==generation)return;
  catalog=data;
  if(settings.localAccess&&!cached){
   try{
    sessionStorage.removeItem(key);
    if(choices().length&&!catalog.warning)sessionStorage.setItem(key,JSON.stringify({signature:next,catalog,expires:Date.now()+300000}));
   }catch{} // Keep the in-memory catalog when browser storage is full.
  }
 }
 catch(e){if(request!==generation)return;error='The model list could not be loaded. Please refresh.';}
 finally{if(request===generation){loading=false;renderCoachModels();hooks.onChange();}}
}
export function initCoachModels(value){hooks=value;$('coach-model').onchange=()=>{sessionStorage.setItem(storageKey(),$('coach-model').value);renderCoachModels();hooks.onChange();};$('coach-model-reload').onclick=()=>updateCoachModels(true);$('coach-model-connect').onclick=()=>hooks.openProvider();}
