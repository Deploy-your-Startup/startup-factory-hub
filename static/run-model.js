import {FEATURE,lineOf,lineQuery,runLine} from './factory-lines.js';
import {fillModels} from './station-model-ui.js';

const $=id=>document.getElementById(id);
let editor=null;
export function runModel(run,stage){
 const config=run?.configuration;
 if(config?.flow?.stations?.[stage]?.kind!=='agent')return null;
 return config.station_models?.[stage]||config.provider;
}
export function modelLabel(settings){
 return settings.model+' · Thinking '+(settings.effort||'Model default');
}
export function resetRunModel(){
 editor=null;
 $('run-model-form').hidden=true;
 $('run-model-edit').textContent='Change';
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
 next.textContent=legacy?'This run uses an older version. Its settings are kept.':
  active&&last&&modelLabel(last)!==modelLabel(settings)?'Next visit · '+modelLabel(settings):'';
 next.hidden=!next.textContent;
 const button=$('run-model-edit');
 const factory=lineOf(state.factories?.find(f=>f.id===run.factory_id),runLine(run));
 const defaults=(factory?.effective||factory?.configuration)?.stations?.[stage];
 button.hidden=!active&&defaults?.kind!=='agent';
 if(editor&&(editor.active!==active||editor.run!==run.id||editor.stage!==stage))resetRunModel();
 if(!editor)button.textContent=active?'Change':'Change default';
 button.onclick=async()=>{
  if(editor){resetRunModel();renderRunModel(hooks,stage);return;}
  const target={run:run.id,stage,active};
  editor=target;
  const message=$('run-model-message'),save=$('run-model-save'),form=$('run-model-form');
  const select=$('run-model-choice'),effort=$('run-effort');
  button.textContent='Cancel';
  message.textContent='Loading models …';
  try{
   const [config,...catalogs]=await Promise.all([
    active?null:hooks.api('/factory/config?factory_id='+encodeURIComponent(run.factory_id)+lineQuery(runLine(run))),
    ...(state.model_providers||[]).map(p=>hooks.api('/model-providers/'+p.id+'/models'))
   ]);
   if(editor!==target)return;
   const station=active?{...settings,provider_id:settings.id}:config?.effective?.stations?.[stage];
   if(!active&&(!config?.revision||station?.kind!=='agent'))throw new Error('This station is not available in the current factory.');
   fillModels(select,effort,catalogs,station,active?undefined:state.provider||null);
   $('run-model-scope').textContent=active?
    'For this run only, from the next start of this station. Visits in progress stay unchanged.':
    'Default for new orders and attempts in this factory. This run stays unchanged.';
   save.textContent=active?'Save for this run':'Save as default';
   form.hidden=false;
   save.disabled=false;
   message.textContent=catalogs.some(c=>c.warning)?'Model list limited. Saved models remain available.':'';
   form.onsubmit=async event=>{
    event.preventDefault();
    if(editor!==target||save.disabled)return;
    const [provider_id,model]=select.value?JSON.parse(select.value):[null,null];
    const scope=active?{run_id:run.id,revision:run.model_revision}:{revision:config.revision,...(runLine(run)!==FEATURE?{workflow:runLine(run)}:{})};
    save.disabled=true;
    button.disabled=true;
    try{
     await hooks.api('/factories/'+run.factory_id+'/stations/'+stage+'/model',{...scope,provider_id,model,effort:effort.value||null});
     if(editor===target)resetRunModel();
     await hooks.refresh();
     hooks.toast(active?'Model and thinking saved for the next visit.':'Default saved for new orders and attempts.');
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
