import {lifecycleButtons} from './factory-lifecycle.js';
import {designLimits} from './budgets.js';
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
let hooks,factoryId='',selected=null,signature='',propertiesStage=null,conversation=false,layoutTransition=null,propertiesSignature='';
const canonical=value=>JSON.stringify(value,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.entries(v).sort(([a],[b])=>a.localeCompare(b))):v);
const equal=(a,b)=>canonical(a)===canonical(b);
const limitNames={plan_revisions:'Planüberarbeitungen',rework:'Nacharbeitsschleifen',agent_turns:'Agentenschritte pro Job',step_seconds:'Zeitlimit pro Job (Sekunden)'};
let setZoom,syncLineEditor,closeLinkedLines;
function comparison(){
 const factory=hooks.getContext().factory,coach=factoryCoachPreview(factory.id),preview=coach.preview;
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
 const project=id=>id?(hooks.getContext().state.projects.find(p=>p.id===id)?.name||'Repository')+' · '+id:'Nicht verbunden';
 return [
  ['Name der Fabrik',c.oldMeta.name,c.newMeta.name],['Repository',project(c.oldMeta.project_id),project(c.newMeta.project_id)],
  ['Name der Produktionslinie',c.before.name,c.after.name],
  ...Object.entries(limitNames).map(([key,title])=>[title,c.before.limits[key],c.after.limits[key]]),
  ...resourceRows(c.before,c.after,hooks.getContext().state.runner_resources),
  ['Laufbudget',c.before.limits.budget,c.after.limits.budget],
  ['Zusätzliche Schreibfreigaben',c.before.project_access||{},c.after.project_access||{}],
 ];
}
function stationRows(c,stage){
 const old=c.before.stations[stage]||{},next=c.after.stations[stage];
 const kind={agent:'KI-Agent',script:'Skript',human:'Mensch'};
 const model=s=>(s.model?s.model+' · '+(hooks.getContext().state.model_providers?.find(p=>p.id===s.provider_id)?.name||'Gespeicherter Zugang'):'Workspace-Standard')+' · Thinking '+(s.effort===undefined?'medium':s.effort||'Modellstandard');
 const transitions=s=>Object.fromEntries(Object.entries(s.next||{}).map(([outcome,to])=>[outcome,c.after.stations[to]?.label||to]));
 return [['Bezeichnung',old.label,next.label],['Position',old.number,next.number],['Ausführung',old.crew==='pair'?'Mensch + KI':kind[old.kind]||old.kind,next.crew==='pair'?'Mensch + KI':kind[next.kind]||next.kind],...(next.kind==='agent'?[['Stationsbudget',old.budget,next.budget],['Modell',model(old),model(next)],['Skills',(old.skills||[]).map(skillName),(next.skills||[]).map(skillName)],['Pakete bei Bedarf',old.available_skills||[],next.available_skills||[]],['Projektaktionen',old.tools??'Standard',next.tools??'Standard'],['Projektdateien',old.inputs||[],next.inputs||[]],['Skripte davor',old.before||[],next.before||[]],['Skripte danach',old.after||[],next.after||[]],['Anweisungen',old.instructions||'',next.instructions||'']]:[]),...(next.kind!=='human'?resourceRows(c.before,c.after,hooks.getContext().state.runner_resources,stage):[]),['Übergänge',transitions(old),transitions(next)]];
}
function display(value){if(value===null||value===undefined||value==='')return 'Nicht festgelegt';if(typeof value==='object')return Object.keys(value).length?JSON.stringify(value,null,2):'Keine zusätzlichen Einträge';return String(value);}
function appendRows(host,rows){
 for(const [title,before,after] of rows){const changed=!equal(before,after),card=node('article','','property-card');card.dataset.changed=String(changed);card.append(node('h3',title+(changed?' · Änderung':'')));
  const values=node('div','','property-values');
  for(const [label,value] of changed?[['Bisher',before],['Vorschlag',after]]:[['Aktuell',before]]){const cell=node('div');cell.append(node('small',label),node('pre',display(value)));values.append(cell);}
  card.append(values);host.append(card);
 }
}
function appendCommandBlock(host,commands,label,changed){
 const block=node('section','','script-commands');block.dataset.changed=String(changed);block.setAttribute('aria-label',label);
 const heading=node('div','','script-commands-heading');heading.append(node('span',label),node('small',commands.length+' Kommandos · /repo'));block.append(heading);
 if(!commands.length)block.append(node('p','Keine Prüfkommandos konfiguriert.','script-empty'));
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
 const section=node('section','','station-script');section.setAttribute('aria-label','Skriptausführung');section.append(node('h3',isCheck?'Prüfaktionen':'Ausgeführtes Skript'));
 const parameters=node('div','','script-parameters');
 if(isCheck){
  section.append(node('p','Die ausgewählten Aktionen laufen im eigenen Checkout. Schlägt die Einrichtung fehl, stoppen die Prüfungen.','hint'));
  const before=c.oldStationCommands?.[stage]??((c.after.stations[stage].role||stage)==='verify'?c.oldCommands??old?.commands:undefined)??[];
  const after=c.stationCommands?.[stage]??((c.after.stations[stage].role||stage)==='verify'?c.commands??next?.commands:undefined)??[];
  if(!before.length&&!after.length)section.append(node('p',next?'Öffne „Projekt & YAML“, um die Schnittstelle zu prüfen.':'Noch kein Repository verbunden. Es sind keine Prüfkommandos verfügbar.','script-empty'));
  else if(equal(before,after))appendCommandBlock(section,after,'Prüfskript',false);
  else{appendCommandBlock(section,before,'Bisher',false);appendCommandBlock(section,after,'Vorschlag',true);}

 }else section.append(node('p','Interner Runner-Schritt „'+stage+'“. Er erzeugt eine Statusrückmeldung; hier sind keine eigenen Shell-Kommandos hinterlegt. Artefakte und Git-Übergaben verarbeitet anschließend die Fabrik.','hint'));
 appendRows(parameters,[['Arbeitsverzeichnis','Eigener Git-Checkout','Eigener Git-Checkout'],['Ausführung','Windmill-Worker','Windmill-Worker']]);
 section.append(parameters);
 const button=node('button','Runner-Skript ansehen ↗','quiet');button.type='button';button.classList.add('station-script-source');
 button.onclick=async()=>{button.disabled=true;const owner=factoryId;try{const source=await hooks.api('/factory/runner-script',undefined,true);if(factoryId===owner&&propertiesStage===stage&&$('designer-properties').open)await hooks.showReader('Aktuelles Windmill-Worker-Skript',source);}catch(error){hooks.toast(error.message);}finally{button.disabled=false;}};
 section.append(button,node('p','Die Befehle stammen aus startup-interface.yaml. Die Auswahl steht in factory.yaml.','hint'));host.append(section);
}
async function openContract(panel){
 if(panel.childElementCount)return;
 const owner=factoryId,stage=propertiesStage,url='/factory/config?factory_id='+encodeURIComponent(owner);
 const status=node('p','Lade Projektvertrag …','hint');panel.append(status);
 try{
  const config=await hooks.api(url+(stage?'&stage='+encodeURIComponent(stage):''));
  if(!panel.isConnected||owner!==factoryId)return;
  const {harness,effective}=config;
  if(panel.id==='property-panel-budget'){
   panel.replaceChildren();
   designLimits(panel,stage,config,comparison().pending,async budget=>{
    await hooks.api(url,{revision:config.revision,stage,budget});
    await hooks.refresh();
    if(panel.isConnected){panel.replaceChildren();await openContract(panel);}
    hooks.toast('Budget für neue Läufe gespeichert.');
   });
   return;
  }
  if(harness){
   status.textContent='startup-interface.yaml · '+harness.sha.slice(0,12)+(harness.sha!==harness.base_sha?' · Vorschau':'');
   const station=effective.stations[stage];
   const rows=[['Abnahme',(station?.acceptance||effective.acceptance)==='local'?'Lokal für den Ergebnisbranch':'Gemäß freigegebenem Plan']];
   const policy=effective.publish;
   if(policy){
    const target={none:'Keine Auslieferung',local:'Nur lokaler Branch',branch:'Branch übertragen',pull_request:(policy.draft?'Draft-PR':'Pull Request')+' → '+policy.target}[policy.mode];
    const trigger=['branch','pull_request'].includes(policy.mode)?(policy.automatic?' · automatisch':' · manuell'):'';
    rows.push(['Auslieferung',target+trigger]);
    if(policy.mode!=='none')rows.push(['Planungsdokumente',policy.planning_documents==='include'?'Im Branch':'Intern']);
   }
   if(station){
    rows.push(['Zeitlimit (Sekunden)',station.step_seconds??effective.limits.step_seconds]);
    if(station.crew==='pair')rows.push(['Zusammenarbeit','Mensch + KI'],['Refinement',station.refinement],['Entwurf',station.draft_action||'Automatisch']);
    if(station.kind==='human')rows.push(['Freigabefrist (Sekunden)',station.wait_seconds??2592000]);
    if(station.kind==='agent')rows.push(['Modellaufrufe',station.agent_turns??effective.limits.agent_turns],['Auftrag',station.instructions||'Standard']);
   }
   for(const [id,action] of Object.entries(harness.actions||{})){
    const users=Object.values(effective.stations).filter(s=>[s.setup,s.checks,s.before,s.after,s.tools].some(ids=>ids?.includes(id))).map(s=>s.label);
    if(!users.length&&harness.selected?.includes(id)){
     const verify=Object.entries(effective.stations).find(([key,s])=>(s.role||key)==='verify');
     if(verify)users.push(verify[1].label);
    }
    rows.push([id+' · '+(users.join(', ')||'ungenutzt'),{argv:action.argv,...(action.report?{report:action.report}:{})}]);
   }
   for(const [id,resource] of Object.entries(harness.resources||{})){
    const users=Object.values(effective.stations).filter(s=>s.inputs?.includes(id)).map(s=>s.label);
    if(policy?.notes_resource===id)users.push('PR-Hinweise');
    rows.push([id+' · '+(users.join(', ')||'ungenutzt'),resource.path]);
   }
   appendRows(panel,rows.map(([k,v])=>[k,v,v]));
  }else status.textContent=config.contract_error||'Noch kein Repository verbunden.';
  const editor=node('textarea','');editor.rows=14;editor.style.width='100%';editor.value=config.station_content??config.content;
  const label=node('label',stage?'Station in factory.yaml · '+stage:'factory.yaml im Factory Hub');label.append(editor);
  const save=node('button','Fabrik-Einstellungen speichern','quiet');save.type='button';
  const notice=node('p','Vor dem Speichern prüfst und genehmigst du die Änderung an der factory.yaml dieses Startups. Sie gilt für neue Versuche.','hint');
  save.disabled=comparison().pending;
  save.onclick=async()=>{
   save.disabled=true;
   try{
    await hooks.api(url,{revision:config.revision,content:editor.value,stage});
    await hooks.refresh();
    if(panel.isConnected){panel.replaceChildren();await openContract(panel);}
    hooks.toast('Fabrik-Einstellungen gespeichert.');
   }catch(error){notice.textContent=error.message;save.disabled=false;}
  };
  panel.append(label,notice,save);
 }catch(error){status.textContent=error.message;}
}
function renderProperties(){
 const c=comparison(),stage=propertiesStage,station=stage?c.after.stations[stage]:null;
 $('factory-actions').hidden=!!station;
 if(!station)lifecycleButtons($('factory-actions'),c.factory);
 $('designer-properties-title').textContent=station?station.label:'Fabrik-Eigenschaften';
 $('designer-properties-state').textContent=c.pending?'VORSCHAU · NOCH NICHT ÜBERNOMMEN':c.stale?'VORSCHLAG VERALTET · AKTUELLER STAND':'AKTUELLER STAND';
 $('designer-properties-note').textContent=c.pending?'Grün markierte Eigenschaften sind vorgeschlagene Änderungen. Sie werden erst über „Änderungen übernehmen“ gespeichert.':c.stale?'Die Fabrik wurde inzwischen verändert. Bitte im Chat einen aktualisierten Vorschlag anfordern. Hier siehst du die aktuellen Eigenschaften.':'Bearbeite die Einstellungen direkt oder besprich Änderungen im Chat.';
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
 syncLineEditor(factory,c.pending?'Übernimm zuerst den offenen Vorschlag oder beginne ein neues Gespräch.':isCoachBusy()?'Die Fabrik wird noch bearbeitet.':'',equal);
 if(selected&&!c.after.stations[selected])selected=null;
 syncFactoryCoachTarget(factory,selected,c.stale);
 if(propertiesStage&&!c.after.stations[propertiesStage]){
  propertiesStage=null;resetStationModel();$('designer-properties').close();
 }
 $('designer-title').textContent=factory.name;
 $('designer-selection').textContent=selected?c.after.stations[selected].label:'Gesamte Standardlinie';
 $('designer-rules').dataset.changed=String(globals>0);$('designer-rules').textContent='⚙ Fabrik-Eigenschaften'+(globals?' · '+globals+' Änderungen':'');
 $('designer-preview-status').textContent=c.stale?'Vorschlag veraltet · Bitte im Chat aktualisieren. Die Grafik zeigt den aktuellen Stand.':c.coach.proposal?.error?'Vorschlag noch ungültig · Die Grafik zeigt den aktuellen Stand.':c.pending?'Vorschau · '+changed.size+(changed.size===1?' geänderter Prozess':' geänderte Prozesse')+(globals?' · '+globals+' gemeinsame Eigenschaften':'')+' · Grün anklicken für Details · Noch nicht übernommen':c.coach.applied?'Änderungen übernommen · Die Grafik zeigt die gespeicherte Standardlinie.':'Aktuelle Standardlinie · kein offener Vorschlag';
 $('designer-preview-status').dataset.pending=String(c.pending);
 $('designer-hall-hint').textContent=c.pending?(globals?'Klicke auf die grün markierte Halle, um die Änderungen an den gemeinsamen Eigenschaften zu sehen.':'Wähle eine grüne Station, um die vorgeschlagenen Änderungen zu sehen.'):'Wähle eine Station, um ihre Eigenschaften und ihr Modell zu sehen.';
 const next=canonical([conversation,factory,c.after,c.newMeta,selected,[...changed],globals]);
 if(next!==signature){signature=next;
  const focused=$('designer-hall').contains(document.activeElement)?document.activeElement?.getAttribute('href'):null;
  renderConfigurationHall($('designer-hall'),c.after,c.newMeta.name,selected,selectStation,conversation,globals>0);
  for(const a of $('designer-hall').querySelectorAll('a')){const id=a.getAttribute('href').replace('#configure-','');a.dataset.changed=String(changed.has(id));if(changed.has(id))a.setAttribute('aria-label',c.after.stations[id].label+' bearbeiten · Änderung vorgeschlagen');}

  if(focused)[...$('designer-hall').querySelectorAll('a')].find(a=>a.getAttribute('href')===focused)?.focus();
 }
 if($('designer-properties').open)renderProperties();
}
export async function updateDesignerUi(active){
 if(!active){syncLineEditor(null);closeLinkedLines();closeResourceEditor();resetStationModel();mountFactoryCoach(null);factoryId='';if($('designer-properties').open)$('designer-properties').close();return;}
 const factory=hooks.getContext().factory;if(!factory)return;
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
 closeLinkedLines=initLinkedLines(value);
 hooks=value;syncLineEditor=initLineEditor(value);initStationModelUi({...value,equal,pending:()=>comparison().pending});initResourceEditor({...value,pending:()=>comparison().pending});setZoom=bindHallZoom('designer',value=>{$('designer-hall').style.width=value+'%';});$('designer-overview').onclick=()=>setConversation(false);$('designer-open-conversation').onclick=()=>setConversation(true);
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
