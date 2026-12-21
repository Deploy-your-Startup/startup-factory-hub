import {configHref} from './factory-lines.js';
const $=id=>document.getElementById(id);
let hooks,target=null,generation=0,saving=false;
export function resetStationModel(){
 generation++;target=null;$('station-effort').disabled=true;$('station-effort').replaceChildren();$('station-model-choice').disabled=true;$('station-model-choice').replaceChildren(new Option('Loading models …',''));$('station-model-save').disabled=true;$('station-model-message').textContent='';
}
function isCurrent(selection){
 const factory=hooks.getContext().factory;
 return factory?.id===selection.factoryId&&factory.workflow===selection.workflow&&hooks.equal(selection.station,(factory.effective||factory.configuration).stations[selection.stage]);
}
function staleModel(){
 resetStationModel();
 $('station-model-choice').replaceChildren(new Option('Selection outdated',''));
 $('station-model-message').textContent='The process was changed or removed in the meantime. Refresh the factory and open the process again.';
}
export function syncStationModelAvailability(stage,pending){
 const factory=hooks.getContext().factory,station=(factory?.effective||factory?.configuration)?.stations[stage];
 $('station-model-form').hidden=!station||station.kind!=='agent';
 if(target&&target.stage===stage){
  if(!saving&&!isCurrent(target))return staleModel();
  target.pending=pending;$('station-model-save').disabled=pending||saving;
 }
 if(pending&&!$('station-model-form').hidden){$('station-model-save').disabled=true;$('station-model-message').textContent='There is an open change proposal. Apply it or start a new conversation before saving the model separately.';}
}
export async function openStationModel(stage,pending=false){
 const factory=hooks.getContext().factory,opened=(factory?.effective||factory?.configuration)?.stations[stage];const request=++generation;
 target=null;syncStationModelAvailability(stage,pending);if(opened?.kind!=='agent')return;
 const select=$('station-model-choice');$('station-effort').disabled=true;select.disabled=true;select.replaceChildren(new Option('Loading models …',''));$('station-model-save').disabled=true;$('station-model-message').textContent='';
 try{
 const providers=hooks.getContext().state.model_providers||[];
 const [config,...catalogs]=await Promise.all([hooks.api(configHref(factory)),...providers.map(p=>hooks.api('/model-providers/'+p.id+'/models'))]);
 if(request!==generation)return;
 const station=config?.effective?.stations?.[stage];
 if(!config?.revision||station?.kind!=='agent'||!hooks.equal(opened,station))return staleModel();
 target={factoryId:factory.id,workflow:factory.workflow,stage,station,revision:config.revision,pending};
 if(!isCurrent(target))return staleModel();
 pending=hooks.pending();
 const current=hooks.getContext().state.provider;
 fillModels(select,$('station-effort'),catalogs,station,current||null);
 select.disabled=false;$('station-model-save').disabled=pending||saving;
 $('station-model-message').textContent=catalogs.some(c=>c.warning)?'At least one model list is unreachable. Saved models stay visible.':'';
 syncStationModelAvailability(stage,pending);
 }catch(e){if(request===generation)$('station-model-message').textContent=e.message;}
}
export function initStationModelUi(value){hooks=value;
 $('station-model-form').onsubmit=async e=>{e.preventDefault();if(!target||target.pending||saving)return;
 if(!isCurrent(target))return staleModel();
 const selected=target;const effort=$('station-effort').value||null;const pair=$('station-model-choice').value?JSON.parse($('station-model-choice').value):[null,null];saving=true;$('station-model-save').disabled=true;
 try{
  const saved=await hooks.api('/factories/'+selected.factoryId+'/stations/'+selected.stage+'/model',{provider_id:pair[0],model:pair[1],effort,revision:selected.revision,...(selected.workflow?{workflow:selected.workflow}:{})});
  if(target===selected){
   target.revision=saved.revision;
   const station={...selected.station};
   if(pair[0])station.provider_id=pair[0];else delete station.provider_id;
   if(pair[1])station.model=pair[1];else delete station.model;
   station.effort=effort;
   target.station=station;
  }
  await hooks.refresh();
  if(target===selected)$('station-model-message').textContent='Model saved. New orders and attempts use this choice.';
 }catch(error){
  if(target===selected){
   if(error.status===409)staleModel();
   else $('station-model-message').textContent=error.message;
  }
 }finally{
  saving=false;
  if(target&&!isCurrent(target))staleModel();
  $('station-model-save').disabled=!target||target.pending;
 }
 };
}

// Both editors use the same provider catalog. Empty effort leaves the provider default intact.
export function fillModels(select,effort,catalogs,station,standard){
 select.replaceChildren();
 if(standard!==undefined)select.append(new Option('Use default'+(standard?' · '+standard.model:''),''));
 for(const catalog of catalogs){
  const group=document.createElement('optgroup');
  group.label=catalog.provider_name+(catalog.warning?' · List limited':'');
  for(const model of catalog.models)group.append(new Option(model,JSON.stringify([catalog.provider_id,model])));
  select.append(group);
 }
 const selected=station.model?JSON.stringify([station.provider_id??null,station.model]):'';
 if(selected&&!station.provider_id)select.append(new Option(station.model+' · Default provider',selected));
 if(selected&&![...select.options].some(o=>o.value===selected))select.append(new Option(station.model+' · saved choice',selected));
 select.value=selected;
 function update(value){
  const [id,model]=select.value?JSON.parse(select.value):[standard?.id,standard?.model];
  const supported=catalogs.find(c=>c.provider_id===(id??standard?.id))?.efforts?.[model];
  const levels=['none','minimal','low','medium','high','xhigh'].filter(level=>supported?supported.includes(level):!['none','minimal'].includes(level));
  effort.replaceChildren(new Option('Model default',''),...levels.map(level=>new Option(level,level)));
  if(value&&levels.includes(value))effort.value=value;
  effort.disabled=false;
 }
 select.onchange=()=>update(effort.value);
 update(station.effort===undefined?'medium':station.effort);
}
