const $=id=>document.getElementById(id);
let hooks,target=null,generation=0,saving=false;
const gib=value=>(Number(value)/1024).toLocaleString('de-DE',{maximumFractionDigits:3})+' GiB';
function values(){return {memory_mb:$('resource-memory').valueAsNumber,tmp_mb:$('resource-temporary').valueAsNumber};}
function showValues(value){$('resource-memory').value=value.memory_mb;$('resource-temporary').value=value.tmp_mb;}
function refreshFields(){
 const inherited=$('resource-inherit').checked;
 for(const id of ['resource-memory','resource-temporary'])$(id).disabled=inherited||!target;
 const pair=values();$('resource-memory-size').textContent=Number.isFinite(pair.memory_mb)?gib(pair.memory_mb):'';$('resource-temporary-size').textContent=Number.isFinite(pair.tmp_mb)?gib(pair.tmp_mb):'';
 $('resource-temporary').setCustomValidity(!inherited&&pair.tmp_mb>pair.memory_mb-256?'Neben temporären Dateien müssen mindestens 256 MiB RAM frei bleiben.':'');
}
export function closeResourceEditor(){if(!saving&&$('resource-editor')?.open)$('resource-editor').close();}
export async function openResourceEditor(stage,field){
 if(hooks.pending()){hooks.toast('Bitte den offenen Änderungsvorschlag zuerst übernehmen oder im Chat weiter bearbeiten.');return;}
 const factory=hooks.getContext().factory;if(!factory)return;
 const request=++generation;target=null;$('resource-save').disabled=true;$('resource-inherit').disabled=true;$('resource-error').textContent='';
 $('resource-editor-title').textContent=stage?factory.configuration.stations[stage].label:'Gemeinsame Factory-Vorgabe';
 $('resource-inherit-label').textContent=stage?'Factory-Vorgabe übernehmen':'Instanz-Vorgabe übernehmen';
 $('resource-editor-scope').textContent=stage?'NUR DIESER PROZESS':'STANDARD FÜR DIESE FACTORY';
 $('resource-memory').value='';$('resource-temporary').value='';refreshFields();$('resource-editor').showModal();
 try{
  const config=await hooks.api('/factories/'+encodeURIComponent(factory.id)+'/resources'+(stage?'?stage='+encodeURIComponent(stage):''));
  if(request!==generation||!$('resource-editor').open)return;
  target={factoryId:factory.id,stage,revision:config.revision,inherited:config.inherited,draft:config.effective};
  $('resource-inherit').checked=!config.resources;$('resource-inherit').disabled=false;showValues(config.effective);refreshFields();$('resource-save').disabled=false;
  ($('resource-inherit').checked?$('resource-inherit'):$(field==='tmp_mb'?'resource-temporary':'resource-memory')).focus();
 }catch(error){if(request===generation)$('resource-error').textContent=error.message;}
}
export function initResourceEditor(value){
 hooks=value;const dialog=document.createElement('dialog');dialog.id='resource-editor';dialog.setAttribute('aria-labelledby','resource-editor-title');
 dialog.innerHTML='<div class="dialog-head"><div><span class="eyebrow" id="resource-editor-scope"></span><h2 id="resource-editor-title"></h2></div><button type="button" class="quiet" id="resource-cancel-icon" aria-label="Ressourceneinstellungen schließen">✕</button></div><form id="resource-form"><label class="resource-inherit-row"><input id="resource-inherit" type="checkbox"><span id="resource-inherit-label"></span></label><div class="resource-inputs"><label>RAM (MiB)<input id="resource-memory" type="number" min="256" step="1" required><small id="resource-memory-size"></small></label><label>Temporärer Speicher (MiB)<input id="resource-temporary" type="number" min="64" step="1" required><small id="resource-temporary-size"></small></label></div><p class="hint">Temporärer Speicher ist Teil des RAM. Mindestens 256 MiB bleiben für Prozesse. Änderungen gelten für neue Aufträge und Versuche.</p><p id="resource-error" class="dialog-error" role="alert"></p><div class="resource-editor-actions"><button id="resource-cancel" type="button" class="quiet">Abbrechen</button><button id="resource-save" type="submit" class="primary" disabled>Werte speichern</button></div></form>';
 document.body.append(dialog);
 $('resource-cancel-icon').onclick=$('resource-cancel').onclick=closeResourceEditor;
 dialog.addEventListener('cancel',e=>{if(saving)e.preventDefault();});dialog.addEventListener('close',()=>{generation++;target=null;});
 $('resource-inherit').onchange=()=>{if(!target)return;if($('resource-inherit').checked){target.draft=values();showValues(target.inherited);}else showValues(target.draft);refreshFields();};
 $('resource-memory').oninput=$('resource-temporary').oninput=refreshFields;
 $('resource-form').onsubmit=async e=>{
  e.preventDefault();if(!target||saving)return;
  if(hooks.pending()){$('resource-error').textContent='Es gibt einen offenen Änderungsvorschlag. Bitte zuerst im Factory-Chat klären.';return;}
  const selected=target;if(hooks.getContext().factory?.id!==selected.factoryId)return;
  saving=true;$('resource-save').disabled=true;$('resource-error').textContent='';$('resource-inherit').disabled=true;for(const id of ['resource-memory','resource-temporary'])$(id).disabled=true;
  try{
   await hooks.api('/factories/'+encodeURIComponent(selected.factoryId)+'/resources',{stage:selected.stage,resources:$('resource-inherit').checked?null:values(),revision:selected.revision});
   dialog.close();hooks.toast('Ressourcen gespeichert. Gilt für neue Aufträge und Versuche.');
   await hooks.refresh();
  }catch(error){if(dialog.open)$('resource-error').textContent=error.message;else hooks.toast(error.message);}
  finally{saving=false;$('resource-save').disabled=!target;if(target){$('resource-inherit').disabled=false;refreshFields();}}
 };
}
