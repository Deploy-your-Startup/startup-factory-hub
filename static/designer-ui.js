import {initResourceEditor,openResourceEditor,closeResourceEditor} from './resource-editor.js';
import {renderProcessProperties} from './process-properties.js';
import {resourceRows} from './resource-properties.js';
import {initStationModelUi,openStationModel,resetStationModel,syncStationModelAvailability} from './station-model-ui.js';
import {renderConfigurationHall} from './factory-view.js';
import {mountFactoryCoach,isCoachBusy,factoryCoachPreview} from './coach-ui.js';
const $=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;};
let hooks,factoryId='',selected=null,signature='',zoom=100,propertiesStage=null,conversation=false,layoutTransition=null,propertiesSignature='';
const canonical=value=>JSON.stringify(value,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.entries(v).sort(([a],[b])=>a.localeCompare(b))):v);
const equal=(a,b)=>canonical(a)===canonical(b);
const limitNames={plan_revisions:'Planüberarbeitungen',rework:'Nacharbeitsschleifen',agent_turns:'Agentenschritte pro Job',step_seconds:'Zeitlimit pro Job (Sekunden)'};
function setZoom(value){zoom=Math.max(70,Math.min(180,value));$('designer-hall').style.width=zoom+'%';$('designer-zoom-reset').textContent=zoom+' %';$('designer-zoom-out').disabled=zoom===70;$('designer-zoom-in').disabled=zoom===180;}
function comparison(){
 const factory=hooks.getContext().factory,coach=factoryCoachPreview(factory.id),preview=coach.preview;
 const meta={name:factory.name,project_id:factory.project_id};
 const stale=!!preview&&(preview.stale||!equal(preview.before,factory.configuration)||!equal(preview.factory_before,meta));
 const pending=!!preview&&!stale&&!coach.applied&&!coach.proposal?.error;
 return {factory,coach,stale,pending,before:pending?preview.before:factory.configuration,after:pending?preview.after:factory.configuration,oldMeta:meta,newMeta:pending?preview.factory_after:meta};
}
function globalRows(c){
 const project=id=>id?(hooks.getContext().state.projects.find(p=>p.id===id)?.name||'Repository')+' · '+id:'Nicht verbunden';
 return [
  ['Name der Factory',c.oldMeta.name,c.newMeta.name],['Repository',project(c.oldMeta.project_id),project(c.newMeta.project_id)],
  ['Name des Ablaufs',c.before.name,c.after.name],
  ...Object.entries(limitNames).map(([key,title])=>[title,c.before.limits[key],c.after.limits[key]]),
  ...resourceRows(c.before,c.after,hooks.getContext().state.runner_resources),
  ['Zusätzliche Schreibfreigaben',c.before.project_access||{},c.after.project_access||{}],
 ];
}
function stationRows(c,stage){
 const old=c.before.stations[stage],next=c.after.stations[stage];
 const kind={agent:'KI-Agent',script:'Skript',human:'Mensch'};
 const model=s=>s.model?s.model+' · '+(hooks.getContext().state.model_providers?.find(p=>p.id===s.provider_id)?.name||'Gespeicherter Zugang'):'Workspace-Standard';
 const transitions=s=>Object.fromEntries(Object.entries(s.next||{}).map(([outcome,to])=>[outcome,c.after.stations[to]?.label||to]));
 return [['Bezeichnung',old.label,next.label],['Position',old.number,next.number],['Ausführung',kind[old.kind]||old.kind,kind[next.kind]||next.kind],...(next.kind==='agent'?[['Modell',model(old),model(next)],['Anweisungen',old.instructions||'',next.instructions||'']]:[]),...(next.kind!=='human'?resourceRows(c.before,c.after,hooks.getContext().state.runner_resources,stage):[]),['Übergänge',transitions(old),transitions(next)]];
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
 const section=node('section','','station-script');section.setAttribute('aria-label','Skriptausführung');section.append(node('h3',stage==='verify'?'Ausgeführte Prüfkommandos':'Ausgeführtes Skript'));
 const parameters=node('div','','script-parameters');
 if(stage==='verify'){
  section.append(node('p','Aus der Repository-Konfiguration. Jeder Eintrag läuft nacheinander in einer eigenen Shell in /repo. Auch nach einem Fehler werden die übrigen Kommandos geprüft.','hint'));
  const before=old?.checks||[],after=next?.checks||[];
  if(!before.length&&!after.length)section.append(node('p',next?'Keine Prüfkommandos konfiguriert. Dieser Schritt prüft derzeit keine Tests.':'Noch kein Repository verbunden. Es sind keine Prüfkommandos verfügbar.','script-empty'));
  else if(equal(before,after))appendCommandBlock(section,after,'Prüfskript',false);
  else{appendCommandBlock(section,before,'Bisher',false);appendCommandBlock(section,after,'Vorschlag',true);}
  appendRows(parameters,[['Zeitlimit je Kommando (Sekunden)',Math.min(600,c.before.limits.step_seconds),Math.min(600,c.after.limits.step_seconds)]]);
 }else section.append(node('p','Interner Runner-Schritt „'+stage+'“. Er erzeugt eine Statusrückmeldung; hier sind keine eigenen Shell-Kommandos hinterlegt. Artefakte und Git-Übergaben verarbeitet anschließend die Factory.','hint'));
 appendRows(parameters,[['Arbeitsverzeichnis','Eigener Git-Checkout','Eigener Git-Checkout'],['Ausführung','Windmill-Worker','Windmill-Worker']]);
 section.append(parameters);
 const button=node('button','Runner-Skript ansehen ↗','quiet');button.type='button';button.classList.add('station-script-source');
 button.onclick=async()=>{button.disabled=true;const owner=factoryId;try{const source=await hooks.api('/factory/runner-script',undefined,true);if(factoryId===owner&&propertiesStage===stage&&$('designer-properties').open)await hooks.showReader('Aktuelles Windmill-Worker-Skript',source);}catch(error){hooks.toast(error.message);}finally{button.disabled=false;}};
 section.append(button,node('p','Aktuell eingebunden unter /opt/factory/step.py · Nur ansehen. Die Kommandos oben stammen aus dem ausgewählten Repository, nicht aus factory.yaml.','hint'));host.append(section);
}
function renderProperties(){
 const c=comparison(),stage=propertiesStage,station=stage?c.after.stations[stage]:null;
 $('designer-properties-title').textContent=station?station.label:'Factory-Eigenschaften';
 $('designer-properties-state').textContent=c.pending?'VORSCHAU · NOCH NICHT ÜBERNOMMEN':c.stale?'VORSCHLAG VERALTET · AKTUELLER STAND':'AKTUELLER STAND';
 $('designer-properties-note').textContent=c.pending?'Grün markierte Eigenschaften sind vorgeschlagene Änderungen. Sie werden erst über „Änderungen übernehmen“ gespeichert.':c.stale?'Die Factory wurde inzwischen verändert. Bitte im Chat einen aktualisierten Vorschlag anfordern. Hier siehst du die aktuellen Eigenschaften.':'Hier siehst du die gespeicherten Eigenschaften. Beschreibe im Chat, was du verändern möchtest.';
 syncStationModelAvailability(stage,c.pending);
 const next=canonical([factoryId,stage,c.before,c.after,c.oldMeta,c.newMeta,c.pending,hooks.getContext().state.projects,hooks.getContext().state.runner_resources,hooks.getContext().state.model_providers]);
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
 const c=comparison(),changed=new Set(Object.keys(c.before.stations).filter(id=>!equal(c.before.stations[id],c.after.stations[id]))),globals=globalRows(c).filter(([,a,b])=>!equal(a,b)).length;
 $('designer-title').textContent=factory.name;
 $('designer-selection').textContent=selected?c.after.stations[selected].label:'Gesamte Factory';
 $('designer-rules').dataset.changed=String(globals>0);$('designer-rules').textContent='⚙ Factory-Eigenschaften'+(globals?' · '+globals+' Änderungen':'');
 $('designer-preview-status').textContent=c.stale?'Vorschlag veraltet · Bitte im Chat aktualisieren. Die Grafik zeigt den aktuellen Stand.':c.coach.proposal?.error?'Vorschlag noch ungültig · Die Grafik zeigt den aktuellen Stand.':c.pending?'Vorschau · '+changed.size+(changed.size===1?' geänderter Prozess':' geänderte Prozesse')+(globals?' · '+globals+' gemeinsame Eigenschaften':'')+' · Grün anklicken für Details · Noch nicht übernommen':c.coach.applied?'Änderungen übernommen · Die Grafik zeigt die gespeicherte Factory.':'Aktuelle Factory · kein offener Vorschlag';
 $('designer-preview-status').dataset.pending=String(c.pending);
 $('designer-hall-hint').textContent=c.pending?(globals?'Grüne Fabrik: gemeinsame Eigenschaften geändert · Fabrik oder Factory-Eigenschaften anklicken.':'Vorgeschlagene Factory · Grüne Prozesse öffnen die genauen Änderungen.'):'Prozess anklicken für Eigenschaften und Modellauswahl.';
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
 if(!active){closeResourceEditor();resetStationModel();mountFactoryCoach(null);factoryId='';if($('designer-properties').open)$('designer-properties').close();return;}
 const factory=hooks.getContext().factory;if(!factory)return;
 mountFactoryCoach($('designer-chat-host'));const changed=factoryId!==factory.id;
 if(changed){layoutTransition?.skipTransition();factoryId=factory.id;selected=null;signature='';conversation=sessionStorage.getItem('factory-conversation:'+factoryId)==='true';syncLayout();setZoom(100);}
 render();if(changed)await hooks.openCoach();
}
function syncLayout(){
 $('factory-designer').dataset.conversation=String(conversation);$('designer-overview').hidden=!conversation;$('designer-open-conversation').hidden=conversation;
}
function setConversation(value){
 if(conversation===value)return;layoutTransition?.skipTransition();const id=factoryId,reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
 const apply=()=>{if(factoryId!==id)return;conversation=value;sessionStorage.setItem('factory-conversation:'+id,String(value));syncLayout();signature='';setZoom(100);render();};
 const finish=()=>{if(factoryId===id&&!$('factory-designer').hidden){if(value){const thread=$('factory-coach').querySelector('.coach-workbench');thread.scrollTop=thread.scrollHeight;}document.querySelector('.designer-layout').scrollIntoView({block:'start',behavior:reduced?'instant':'smooth'});if(!isCoachBusy())$('coach-input').focus({preventScroll:true});}};
 if(document.startViewTransition&&!reduced){layoutTransition=document.startViewTransition(apply);layoutTransition.finished.then(finish).catch(()=>{});}else{apply();finish();}
}
function focusChat(){$('coach-input').scrollIntoView({block:'center',behavior:'smooth'});$('coach-input').focus();}
export function initDesignerUi(value){
 hooks=value;initStationModelUi(value);initResourceEditor({...value,pending:()=>comparison().pending});$('designer-zoom-in').onclick=()=>setZoom(zoom+20);$('designer-zoom-out').onclick=()=>setZoom(zoom-20);$('designer-zoom-reset').onclick=()=>setZoom(100);$('designer-overview').onclick=()=>setConversation(false);$('designer-open-conversation').onclick=()=>setConversation(true);
 $('designer-rules').onclick=()=>selectStation(null);
 $('designer-properties-chat').onclick=()=>{$('designer-properties').close();setConversation(true);focusChat();};
 document.addEventListener('factory-coach-resumed',e=>{if(e.detail.factoryId===factoryId)setConversation(true);});
 document.addEventListener('factory-coach-sending',e=>{if(e.detail.factoryId===factoryId)setConversation(true);});
 document.addEventListener('factory-coach-updated',()=>{if(factoryId)render();});
}
