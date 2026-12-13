import {fillModels} from './station-model-ui.js';

const $=id=>document.getElementById(id);
let editor=null;
export function runModel(run,stage){
 const config=run?.configuration;
 if(config?.flow?.stations?.[stage]?.kind!=='agent')return null;
 return config.station_models?.[stage]||config.provider;
}
export function modelLabel(settings){
 return settings.model+' · Thinking '+(settings.effort||'Modellstandard');
}
export function resetRunModel(){
 editor=null;
 $('run-model-form').hidden=true;
 $('run-model-edit').textContent='Ändern';
 $('run-model-message').textContent='';
}
export function renderRunModel(hooks,stage){
 const {detail,state}=hooks.getContext(),run=detail?.run;
 const settings=runModel(run,stage);
 $('run-model').hidden=!settings;
 if(!settings)return;
 const last=detail.steps.filter(step=>step.stage===stage).at(-1)?.model_settings;
 $('run-model-current').textContent=modelLabel(last||settings);
 const legacy=run.model_revision==null;
 const active=!legacy&&settings.id&&!run.stopped&&!['completed','stopped','failed','cancelled'].includes(run.state);
 const next=$('run-model-next');
 next.textContent=legacy?'Dieser Lauf nutzt eine ältere Version. Seine Einstellungen bleiben erhalten.':
  active&&last&&modelLabel(last)!==modelLabel(settings)?'Nächster Besuch · '+modelLabel(settings):'';
 next.hidden=!next.textContent;
 const button=$('run-model-edit');
 const factory=state.factories?.find(f=>f.id===run.factory_id);
 const defaults=(factory?.effective||factory?.configuration)?.stations?.[stage];
 button.hidden=!active&&defaults?.kind!=='agent';
 if(editor&&(editor.active!==active||editor.run!==run.id||editor.stage!==stage))resetRunModel();
 if(!editor)button.textContent=active?'Ändern':'Vorgabe ändern';
 button.onclick=async()=>{
  if(editor){resetRunModel();renderRunModel(hooks,stage);return;}
  const target={run:run.id,stage,active};
  editor=target;
  const message=$('run-model-message'),save=$('run-model-save'),form=$('run-model-form');
  const select=$('run-model-choice'),effort=$('run-effort');
  button.textContent='Abbrechen';
  message.textContent='Modelle werden geladen …';
  try{
   const [config,...catalogs]=await Promise.all([
    active?null:hooks.api('/factory/config?factory_id='+encodeURIComponent(run.factory_id)),
    ...(state.model_providers||[]).map(p=>hooks.api('/model-providers/'+p.id+'/models'))
   ]);
   if(editor!==target)return;
   const station=active?{...settings,provider_id:settings.id}:config?.effective?.stations?.[stage];
   if(!active&&(!config?.revision||station?.kind!=='agent'))throw new Error('Diese Station ist in der aktuellen Fabrik nicht verfügbar.');
   fillModels(select,effort,catalogs,station,active?undefined:state.provider||null);
   $('run-model-scope').textContent=active?
    'Nur für diesen Lauf, ab dem nächsten Start dieser Station. Laufende Besuche bleiben unverändert.':
    'Vorgabe für neue Aufträge und Versuche dieser Fabrik. Dieser Lauf bleibt unverändert.';
   save.textContent=active?'Für diesen Lauf speichern':'Als Vorgabe speichern';
   form.hidden=false;
   save.disabled=false;
   message.textContent=catalogs.some(c=>c.warning)?'Modellliste eingeschränkt. Gespeicherte Modelle bleiben verfügbar.':'';
   form.onsubmit=async event=>{
    event.preventDefault();
    if(editor!==target||save.disabled)return;
    const [provider_id,model]=select.value?JSON.parse(select.value):[null,null];
    const scope=active?{run_id:run.id,revision:run.model_revision}:{revision:config.revision};
    save.disabled=true;
    button.disabled=true;
    try{
     await hooks.api('/factories/'+run.factory_id+'/stations/'+stage+'/model',{...scope,provider_id,model,effort:effort.value||null});
     if(editor===target)resetRunModel();
     await hooks.refresh();
     hooks.toast(active?'Modell und Thinking für den nächsten Besuch gespeichert.':'Vorgabe für neue Aufträge und Versuche gespeichert.');
    }catch(error){
     if(editor===target){
      message.textContent=error.message;
      save.disabled=error.status===409;
     }
    }finally{button.disabled=false;}
   };
  }catch(error){if(editor===target)message.textContent=error.message;}
 };
}
