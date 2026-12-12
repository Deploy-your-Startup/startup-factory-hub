const $=id=>document.getElementById(id);
let hooks,target=null,generation=0,saving=false;
export function resetStationModel(){
 generation++;target=null;$('station-model-choice').disabled=true;$('station-model-choice').replaceChildren(new Option('Modelle werden geladen …',''));$('station-model-save').disabled=true;$('station-model-message').textContent='';
}
function isCurrent(selection){
 const factory=hooks.getContext().factory;
 return factory?.id===selection.factoryId&&hooks.equal(selection.station,(factory.effective||factory.configuration).stations[selection.stage]);
}
function staleModel(){
 resetStationModel();
 $('station-model-choice').replaceChildren(new Option('Auswahl veraltet',''));
 $('station-model-message').textContent='Der Prozess wurde inzwischen geändert oder entfernt. Aktualisiere die Factory und öffne den Prozess erneut.';
}
export function syncStationModelAvailability(stage,pending){
 const factory=hooks.getContext().factory,station=(factory?.effective||factory?.configuration)?.stations[stage];
 $('station-model-form').hidden=!station||station.kind!=='agent';
 if(target&&target.stage===stage){
  if(!saving&&!isCurrent(target))return staleModel();
  target.pending=pending;$('station-model-save').disabled=pending||saving;
 }
 if(pending&&!$('station-model-form').hidden){$('station-model-save').disabled=true;$('station-model-message').textContent='Es gibt einen offenen Änderungsvorschlag. Übernimm ihn oder beginne ein neues Gespräch, bevor du das Modell separat speicherst.';}
}
export async function openStationModel(stage,pending=false){
 const factory=hooks.getContext().factory,opened=(factory?.effective||factory?.configuration)?.stations[stage];const request=++generation;
 target=null;syncStationModelAvailability(stage,pending);if(opened?.kind!=='agent')return;
 const select=$('station-model-choice');select.disabled=true;select.replaceChildren(new Option('Modelle werden geladen …',''));$('station-model-save').disabled=true;$('station-model-message').textContent='';
 try{
 const providers=hooks.getContext().state.model_providers||[];
 const [config,...catalogs]=await Promise.all([hooks.api('/factory/config?factory_id='+encodeURIComponent(factory.id)),...providers.map(p=>hooks.api('/model-providers/'+p.id+'/models'))]);
 if(request!==generation)return;
 const station=config?.effective?.stations?.[stage];
 if(!config?.revision||station?.kind!=='agent'||!hooks.equal(opened,station))return staleModel();
 target={factoryId:factory.id,stage,station,revision:config.revision,pending};
 if(!isCurrent(target))return staleModel();
 pending=hooks.pending();
 const current=hooks.getContext().state.provider;
 select.replaceChildren(new Option('Standard übernehmen'+(current?' · '+current.model:''),''));
 for(const c of catalogs){const group=document.createElement('optgroup');group.label=c.provider_name+(c.warning?' · Liste eingeschränkt':'');for(const model of c.models)group.append(new Option(model,JSON.stringify([c.provider_id,model])));select.append(group);}
 const selected=station.provider_id?JSON.stringify([station.provider_id,station.model]):'';
 if(selected&&![...select.options].some(o=>o.value===selected))select.append(new Option(station.model+' · gespeicherte Auswahl',selected));
 select.value=selected;select.disabled=false;$('station-model-save').disabled=pending||saving;
 $('station-model-message').textContent=catalogs.some(c=>c.warning)?'Mindestens eine Modellliste ist nicht erreichbar. Gespeicherte Modelle bleiben sichtbar.':'';
 syncStationModelAvailability(stage,pending);
 }catch(e){if(request===generation)$('station-model-message').textContent=e.message;}
}
export function initStationModelUi(value){hooks=value;
 $('station-model-form').onsubmit=async e=>{e.preventDefault();if(!target||target.pending||saving)return;
 if(!isCurrent(target))return staleModel();
 const selected=target;const pair=$('station-model-choice').value?JSON.parse($('station-model-choice').value):[null,null];saving=true;$('station-model-save').disabled=true;
 try{
  const saved=await hooks.api('/factories/'+selected.factoryId+'/stations/'+selected.stage+'/model',{provider_id:pair[0],model:pair[1],revision:selected.revision});
  if(target===selected){
   target.revision=saved.revision;
   const station={...selected.station};
   if(pair[0]){station.provider_id=pair[0];station.model=pair[1];}
   else{delete station.provider_id;delete station.model;}
   target.station=station;
  }
  await hooks.refresh();
  if(target===selected)$('station-model-message').textContent='Modell gespeichert. Neue Aufträge und Versuche verwenden diese Auswahl.';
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
