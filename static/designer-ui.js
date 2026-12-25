import {initDesignerPanels,updateDesignerPanels} from './designer-panels.js';
import {sandboxForm} from './station-sandbox.js';
import {lifecycleButtons} from './factory-lifecycle.js';
import {FEATURE,configHref,lineName} from './factory-lines.js';
import {designLimits} from './budgets.js';
import {deliveryForm} from './delivery-settings.js';
import {openSkills,skillName} from './station-skills.js';
import {initLineEditor} from './line-editor.js';
import {initLinkedLines} from './linked-lines.js';
import {initResourceEditor,openResourceEditor,closeResourceEditor} from './resource-editor.js';
import {renderProcessProperties} from './process-properties.js';
import {resourceRows} from './resource-properties.js';
import {initStationModelUi,openStationModel,resetStationModel,syncStationModelAvailability} from './station-model-ui.js';
import {renderConfigurationHall,bindHallZoom} from './factory-view.js';
import {mountFactoryCoach,isCoachBusy,factoryCoachPreview,syncFactoryCoachTarget} from './coach-ui.js';
const $=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;};
let hooks,factoryId='',lineId='',selected=null,signature='',propertiesStage=null,conversation=false,layoutTransition=null,propertiesSignature='';
const canonical=value=>JSON.stringify(value,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.entries(v).sort(([a],[b])=>a.localeCompare(b))):v);
const equal=(a,b)=>canonical(a)===canonical(b);
const limitNames={plan_revisions:'Plan revisions',rework:'Rework loops',agent_turns:'Agent steps per job',step_seconds:'Time limit per job (seconds)'};
let setZoom,syncLineEditor,closeLinkedLines;
function comparison(){
 const factory=hooks.getContext().factory,coach=factoryCoachPreview(factory),preview=coach.preview;
 const meta={name:factory.name,project_id:factory.project_id};
 const revisionChanged=factory.process_revision&&coach.proposal?.revision&&factory.process_revision!==coach.proposal.revision;
 const stale=!!preview&&(preview.stale||revisionChanged||!equal(preview.before,factory.configuration)||!equal(preview.factory_before,meta));
 const pending=!!preview&&!stale&&!coach.applied&&!coach.proposal?.error;
 const active=factory.effective||factory.configuration;
 return {factory,coach,stale,pending,
  before:pending?preview.effective_before||preview.before:active,
  after:pending?preview.effective_after||preview.after:active,
  oldCommands:pending?preview.commands_before:factory.commands,
  commands:pending?preview.commands_after:factory.commands,
  oldStationCommands:pending?preview.station_commands_before:factory.station_commands,
  stationCommands:pending?preview.station_commands_after:factory.station_commands,
  oldMeta:meta,newMeta:pending?preview.factory_after:meta};
}
function globalRows(c){
 const project=id=>id?(hooks.getContext().state.projects.find(p=>p.id===id)?.name||'Repository')+' · '+id:'Not connected';
 return [
  ['Factory name',c.oldMeta.name,c.newMeta.name],['Repository',project(c.oldMeta.project_id),project(c.newMeta.project_id)],
  ['Production line name',c.before.name,c.after.name],
  ['Language for the owner',c.before.language||'English',c.after.language||'English'],
  ...Object.entries(limitNames).map(([key,title])=>[title,c.before.limits[key],c.after.limits[key]]),
  ...resourceRows(c.before,c.after,hooks.getContext().state.runner_resources),
  ['Run budget',c.before.limits.budget,c.after.limits.budget],
  ['Order budget',c.before.limits.order_budget??'Factory default',c.after.limits.order_budget??'Factory default'],
  ['Daily project budget',c.before.limits.daily_budget??'Factory default',c.after.limits.daily_budget??'Factory default'],
  ['Additional write permissions',c.before.project_access||{},c.after.project_access||{}],
 ];
}
function stationRows(c,stage){
 const old=c.before.stations[stage]||{},next=c.after.stations[stage];
 const kind={agent:'KI-Agent',script:'Script',human:'Human'};
 const model=s=>(s.model?s.model+' · '+(hooks.getContext().state.model_providers?.find(p=>p.id===s.provider_id)?.name||'Saved access'):'Workspace default')+' · Thinking '+(s.effort===undefined?'medium':s.effort||'Model default');
 const session=s=>s.harness?({'claude-code':'Claude Code','codex':'Codex'}[s.harness.type]||'Claude Code or Codex, matching the model')+' · full tools in its own container · '+(s.runner?.memory_mb||4096)+' MB':'Factory tools only';
 const transitions=s=>Object.fromEntries(Object.entries(s.next||{}).map(([outcome,to])=>[outcome,c.after.stations[to]?.label||to]));
 return [['Label',old.label,next.label],['Position',old.number,next.number],['Execution',old.crew==='pair'?'Human + AI':kind[old.kind]||old.kind,next.crew==='pair'?'Human + AI':kind[next.kind]||next.kind],...(next.kind==='agent'?[['Station budget',old.budget,next.budget],['Model',model(old),model(next)],...(old.harness||next.harness?[['Agent session',session(old),session(next)]]:[]),['Skills',(old.skills||[]).map(skillName),(next.skills||[]).map(skillName)],['Packages on demand',old.available_skills||[],next.available_skills||[]],['Project actions',old.tools??'Standard',next.tools??'Standard'],['Tool permissions',old.tool_policy||{},next.tool_policy||{}],['Project files',old.inputs||[],next.inputs||[]],['Scripts before',old.before||[],next.before||[]],['Scripts after',old.after||[],next.after||[]],['Instructions',old.instructions||'',next.instructions||'']]:[]),...(next.kind!=='human'?resourceRows(c.before,c.after,hooks.getContext().state.runner_resources,stage):[]),['Transitions',transitions(old),transitions(next)]];
}
function display(value){if(value===null||value===undefined||value==='')return 'Not set';if(typeof value==='object')return Object.keys(value).length?JSON.stringify(value,null,2):'No additional entries';return String(value);}
function appendRows(host,rows){
 for(const [title,before,after] of rows){const changed=!equal(before,after),card=node('article','','property-card');card.dataset.changed=String(changed);card.append(node('h3',title+(changed?' · Change':'')));
  const values=node('div','','property-values');
  for(const [label,value] of changed?[['Before',before],['Proposal',after]]:[['Current',before]]){const cell=node('div');cell.append(node('small',label),node('pre',display(value)));values.append(cell);}
  card.append(values);host.append(card);
 }
}
function appendCommandBlock(host,commands,label,changed){
 const block=node('section','','script-commands');block.dataset.changed=String(changed);block.setAttribute('aria-label',label);
 const heading=node('div','','script-commands-heading');heading.append(node('span',label),node('small',commands.length+' commands · /repo'));block.append(heading);
 if(!commands.length)block.append(node('p','No check commands configured.','script-empty'));
 for(const [index,command] of commands.entries()){
  const line=node('div','','script-command-line'),number=node('span',String(index+1).padStart(2,'0'),'script-line-number');number.setAttribute('aria-hidden','true');
  const pre=node('pre'),code=node('code',command);pre.append(code);line.append(number,pre);block.append(line);
 }
 host.append(block);
}
function appendScriptProperties(host,c,stage){
 if(c.after.stations[stage].kind!=='script')return;
 const projects=hooks.getContext().state.projects,old=projects.find(p=>p.id===c.oldMeta.project_id),next=projects.find(p=>p.id===c.newMeta.project_id);
 const isCheck=!!c.after.stations[stage].checks?.length||(c.after.stations[stage].role||stage)==='verify';
 const section=node('section','','station-script');section.setAttribute('aria-label','Script execution');section.append(node('h3',isCheck?'Check actions':'Executed script'));
 const parameters=node('div','','script-parameters');
 if(isCheck){
  section.append(node('p','The selected actions run in their own checkout. If setup fails, the checks stop.','hint'));
  const before=c.oldStationCommands?.[stage]??((c.after.stations[stage].role||stage)==='verify'?c.oldCommands??old?.commands:undefined)??[];
  const after=c.stationCommands?.[stage]??((c.after.stations[stage].role||stage)==='verify'?c.commands??next?.commands:undefined)??[];
  if(!before.length&&!after.length)section.append(node('p',next?'Open “Project & YAML” to review the interface.':'No repository connected yet. No check commands are available.','script-empty'));
  else if(equal(before,after))appendCommandBlock(section,after,'Check script',false);
  else{appendCommandBlock(section,before,'Before',false);appendCommandBlock(section,after,'Proposal',true);}

 }else section.append(node('p','Internal runner step “'+stage+'”. It produces a status response; no shell commands of its own are configured here. The factory then processes artifacts and Git handoffs.','hint'));
 appendRows(parameters,[['Working directory','Own Git checkout','Own Git checkout'],['Execution','Windmill-Worker','Windmill-Worker']]);
 section.append(parameters);
 const button=node('button','View runner script ↗','quiet');button.type='button';button.classList.add('station-script-source');
 button.onclick=async()=>{button.disabled=true;const owner=factoryId;try{const source=await hooks.api('/factory/runner-script',undefined,true);if(factoryId===owner&&propertiesStage===stage&&$('designer-properties').open)await hooks.showReader('Current Windmill worker script',source);}catch(error){hooks.toast(error.message);}finally{button.disabled=false;}};
 section.append(button,node('p','The commands come from factory-interface.yaml. The selection is in factory.yaml.','hint'));host.append(section);
}
async function openContract(panel){
 if(panel.childElementCount)return;
 const owner=factoryId,stage=propertiesStage,url=configHref(hooks.getContext().factory);
 const status=node('p','Loading project contract …','hint');panel.append(status);
 try{
  const config=await hooks.api(url+(stage?'&stage='+encodeURIComponent(stage):''));
  if(!panel.isConnected||owner!==factoryId)return;
  const {harness,effective}=config;
  const saveForm=async(value,done)=>{
   await hooks.api(url,{revision:config.revision,...value});
   await hooks.refresh();
   if(panel.isConnected){panel.replaceChildren();await openContract(panel);}
   hooks.toast(done);
  };
  if(panel.id==='property-panel-budget'){
   panel.replaceChildren();
   designLimits(panel,stage,config,comparison().pending,budget=>saveForm({stage,budget},'Budget for new runs saved.'));
   return;
  }
  if(panel.id==='property-panel-delivery'){
   panel.replaceChildren();
   deliveryForm(panel,config.delivery,comparison().pending,delivery=>saveForm({delivery},'Delivery for new orders saved.'));
   return;
  }
  if(harness){
   status.textContent='factory-interface.yaml · '+harness.sha.slice(0,12)+(harness.sha!==harness.base_sha?' · Preview':'');
   const station=effective.stations[stage];
   const rows=[['Acceptance',(station?.acceptance||effective.acceptance)==='local'?'Local for the result branch':'According to the approved plan']];
   const policy=effective.publish;
   if(policy){
    const target={none:'No delivery',local:'Local branch only',branch:'Push branch',pull_request:(policy.draft?'Draft PR':'Pull request')+' → '+policy.target}[policy.mode];
    const trigger=['branch','pull_request'].includes(policy.mode)?(policy.automatic?' · automatic':' · manual'):'';
    rows.push(['Delivery',target+trigger]);
    if(policy.mode!=='none')rows.push(['Planning documents',policy.planning_documents==='include'?'In the branch':'Internal']);
   }
   if(station){
    rows.push(['Time limit (seconds)',station.step_seconds??effective.limits.step_seconds]);
    if(station.crew==='pair')rows.push(['Collaboration','Human + AI'],['Refinement',station.refinement],['Draft',station.draft_action||'Automatic']);
    if(station.kind==='human')rows.push(['Approval deadline (seconds)',station.wait_seconds??2592000]);
    if(station.kind==='agent')rows.push(['Model calls',station.agent_turns??effective.limits.agent_turns],['Order',station.instructions||'Default']);
   }
   for(const [id,action] of Object.entries(harness.actions||{})){
    const users=Object.values(effective.stations).filter(s=>[s.setup,s.checks,s.before,s.after,s.tools].some(ids=>ids?.includes(id))).map(s=>s.label);
    if(!users.length&&harness.selected?.includes(id)){
     const verify=Object.entries(effective.stations).find(([key,s])=>(s.role||key)==='verify');
     if(verify)users.push(verify[1].label);
    }
    rows.push([id+' · '+(users.join(', ')||'unused'),{argv:action.argv,...(action.report?{report:action.report}:{})}]);
   }
   for(const [id,resource] of Object.entries(harness.resources||{})){
    const users=Object.values(effective.stations).filter(s=>s.inputs?.includes(id)).map(s=>s.label);
    if(policy?.notes_resource===id)users.push('PR notes');
    rows.push([id+' · '+(users.join(', ')||'unused'),resource.path]);
   }
   appendRows(panel,rows.map(([k,v])=>[k,v,v]));
  }else status.textContent=config.contract_error||'No repository connected yet.';
  const editor=node('textarea','');editor.rows=14;editor.style.width='100%';editor.value=config.station_content??config.content;
  const label=node('label',stage?'Station in factory.yaml · '+stage:'factory.yaml in the Factory Hub');label.append(editor);
  const save=node('button','Save factory settings','quiet');save.type='button';
  const notice=node('p','Before saving, you review and approve the change to this startup’s factory.yaml. It applies to new attempts.','hint');
  save.disabled=comparison().pending;
  save.onclick=async()=>{
   save.disabled=true;
   try{
    await hooks.api(url,{revision:config.revision,content:editor.value,stage});
    await hooks.refresh();
    if(panel.isConnected){panel.replaceChildren();await openContract(panel);}
    hooks.toast('Factory settings saved.');
   }catch(error){notice.textContent=error.message;save.disabled=false;}
  };
  panel.append(label,notice,save);
 }catch(error){status.textContent=error.message;}
}
function renderProperties(){
 const c=comparison(),stage=propertiesStage,station=stage?c.after.stations[stage]:null;
 $('factory-actions').hidden=!!station;
 if(!station)lifecycleButtons($('factory-actions'),c.factory);
 $('designer-properties-title').textContent=station?station.label:'Factory properties';
 $('designer-properties-state').textContent=c.pending?'PREVIEW · NOT APPLIED YET':c.stale?'PROPOSAL OUTDATED · CURRENT STATE':'CURRENT STATE';
 $('designer-properties-note').textContent=c.pending?'Properties marked green are proposed changes. They are saved only when you choose “Apply changes”.':c.stale?'The factory has changed in the meantime. Please request an updated proposal in the chat. You are seeing the current properties.':'Edit the settings directly or discuss changes in the chat.';
 syncStationModelAvailability(stage,c.pending);
 const next=canonical([factoryId,stage,c.before,c.after,c.oldCommands,c.commands,c.oldStationCommands,c.stationCommands,c.oldMeta,c.newMeta,c.pending,hooks.getContext().state.projects,hooks.getContext().state.runner_resources,hooks.getContext().state.model_providers]);
 if(next===propertiesSignature)return;propertiesSignature=next;
 renderProcessProperties({host:$('designer-properties-values'),c,stage,projects:hooks.getContext().state.projects,stationRows,globalRows,appendRows,appendScriptProperties,editResources:openResourceEditor});
}
async function selectStation(stage){
 if(isCoachBusy()){await hooks.openCoach(stage);return;}
 resetStationModel();const selectedFactory=factoryId;selected=stage;propertiesStage=stage;render();renderProperties();if(!$('designer-properties').open)$('designer-properties').showModal();
 await hooks.openCoach(stage);if(propertiesStage===stage&&factoryId===selectedFactory)await openStationModel(stage,comparison().pending);
}
function render(){
 const factory=hooks.getContext().factory;if(!factory||factory.id!==factoryId)return;
 const c=comparison(),changed=new Set(Object.keys(c.after.stations).filter(id=>!equal(c.before.stations[id],c.after.stations[id]))),globals=globalRows(c).filter(([,a,b])=>!equal(a,b)).length;
 syncLineEditor(factory,c.pending?'Apply the open proposal first or start a new conversation.':isCoachBusy()?'The factory is still being edited.':'',equal);
 if(selected&&!c.after.stations[selected])selected=null;
 syncFactoryCoachTarget(factory,selected,c.stale);
 if(propertiesStage&&!c.after.stations[propertiesStage]){
  propertiesStage=null;resetStationModel();$('designer-properties').close();
 }
 updateDesignerPanels(factory.id,c.coach);
 $('designer-title').textContent=factory.name;
 $('designer-selection').textContent=selected?c.after.stations[selected].label:factory.workflow&&factory.workflow!==FEATURE?'Entire line · '+lineName(factory):'Entire standard line';
 $('designer-rules').dataset.changed=String(globals>0);$('designer-rules').textContent='⚙ Factory properties'+(globals?' · '+globals+' changes':'');
 $('designer-preview-status').textContent=c.stale?'Proposal outdated · Please update it in the chat. The graphic shows the current state.':c.coach.proposal?.error?'Proposal not valid yet · The graphic shows the current state.':c.pending?'Preview · '+changed.size+(changed.size===1?' changed process':' changed processes')+(globals?' · '+globals+' shared properties':'')+' · Click green for details · Not applied yet':c.coach.applied?'Changes applied · The graphic shows the saved line.':'Current '+(factory.workflow&&factory.workflow!==FEATURE?'line · '+lineName(factory):'standard line')+' · no open proposal';
 $('designer-preview-status').dataset.pending=String(c.pending);
 $('designer-hall-hint').textContent=c.pending?(globals?'Click the green hall to see the changes to the shared properties.':'Choose a green station to see the proposed changes.'):'Choose a station to see its properties and model.';
 const next=canonical([conversation,factory,c.after,c.newMeta,selected,[...changed],globals]);
 if(next!==signature){signature=next;
  const focused=$('designer-hall').contains(document.activeElement)?document.activeElement?.dataset.station:null;
  renderConfigurationHall($('designer-hall'),c.after,c.newMeta.name,selected,selectStation,conversation,globals>0);
  for(const a of $('designer-hall').querySelectorAll('[data-station]')){const id=a.dataset.station;a.dataset.changed=String(changed.has(id));if(changed.has(id))a.setAttribute('aria-label',c.after.stations[id].label+' · Edit · Change proposed');}

  if(focused)[...$('designer-hall').querySelectorAll('[data-station]')].find(a=>a.dataset.station===focused)?.focus();
 }
 if($('designer-properties').open)renderProperties();
}
export async function updateDesignerUi(active){
 if(!active){syncLineEditor(null);closeLinkedLines();closeResourceEditor();resetStationModel();mountFactoryCoach(null);factoryId='';if($('designer-properties').open)$('designer-properties').close();return;}
 const factory=hooks.getContext().factory;if(!factory)return;
 // Selection, open editors and the conversation belong to exactly one line.
 if(factoryId===factory.id&&lineId!==(factory.workflow||''))updateDesignerUi(false);
 lineId=factory.workflow||'';
 mountFactoryCoach($('designer-chat-host'));const changed=factoryId!==factory.id;
 if(changed){closeLinkedLines();layoutTransition?.skipTransition();factoryId=factory.id;selected=null;signature='';conversation=sessionStorage.getItem('factory-conversation:'+factoryId)==='true';syncLayout();setZoom(100);}
 render();if(changed)await hooks.openCoach();
}
function syncLayout(){
 $('factory-designer').dataset.conversation=String(conversation);$('designer-overview').hidden=!conversation;$('designer-open-conversation').hidden=conversation;
}
function setConversation(value){
 if(conversation===value)return;layoutTransition?.skipTransition();const id=factoryId,reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
 const apply=()=>{if(factoryId!==id)return;conversation=value;sessionStorage.setItem('factory-conversation:'+id,String(value));syncLayout();signature='';setZoom(100);render();};
 const finish=()=>{if(factoryId===id&&!$('factory-designer').hidden){if(value){const thread=$('factory-coach').querySelector('.coach-workbench');thread.scrollTop=thread.scrollHeight;}$('factory-designer').querySelector('.designer-layout').scrollIntoView({block:'start',behavior:reduced?'instant':'smooth'});if(!isCoachBusy())$('coach-input').focus({preventScroll:true});}};
 if(document.startViewTransition&&!reduced){layoutTransition=document.startViewTransition(apply);layoutTransition.ready.catch(()=>{});layoutTransition.finished.then(finish).catch(()=>{});}else{apply();finish();}
}
function focusChat(){$('coach-input').scrollIntoView({block:'center',behavior:'smooth'});$('coach-input').focus();}
export function initDesignerUi(value){
 initDesignerPanels(()=>setConversation(true));
 closeLinkedLines=initLinkedLines(value);
 hooks=value;syncLineEditor=initLineEditor(value);initStationModelUi({...value,equal,pending:()=>comparison().pending});initResourceEditor({...value,pending:()=>comparison().pending});setZoom=bindHallZoom('designer',value=>{$('designer-hall').style.width=value+'%';});$('designer-overview').onclick=()=>{$('designer-factory-tab').click();setConversation(false);};$('designer-open-conversation').onclick=()=>setConversation(true);
 $('designer-properties-values').addEventListener('sandbox-open',event=>sandboxForm(event.detail,comparison(),propertiesStage,hooks));
 $('designer-properties-values').addEventListener('skills-open',event=>{
  const stage=propertiesStage,owner=factoryId;
  openSkills(event.detail,comparison(),stage,{...hooks,refresh:async()=>{
   await hooks.refresh();
   if(owner===factoryId&&stage===propertiesStage&&$('designer-properties').open)await openStationModel(stage,comparison().pending);
  }},equal);
 });
 $('designer-properties-values').addEventListener('contract-open',event=>openContract(event.detail));
 $('designer-rules').onclick=()=>selectStation(null);
 $('designer-properties-chat').onclick=()=>{$('designer-properties').close();setConversation(true);focusChat();};
 document.addEventListener('factory-coach-resumed',e=>{if(e.detail.factoryId===factoryId)setConversation(true);});
 document.addEventListener('factory-coach-sending',e=>{if(e.detail.factoryId===factoryId)setConversation(true);});
 document.addEventListener('factory-coach-updated',()=>{if(factoryId)render();});
}
