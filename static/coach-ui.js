import {orderLimits,showOrderLimits} from './budgets.js';
import {renderCoachHall} from './coach-hall.js';
import {initCoachModels,updateCoachModels,renderCoachModels,coachModelRequest} from './coach-models.js';
export {updateCoachModels} from './coach-models.js';
const $=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;};
let hooks,target=null,session=null,busy=false,pendingMessage=null;
const drafts=new Map();
let embedded=false,openingSaved=false,initializing=false;
const saveDraft=()=>{if(target)drafts.set(draftKey(),$('coach-input').value);};
export function isCoachBusy(){return busy;}
export function factoryCoachPreview(id){return target?.scope==='factory'&&target.factoryId===id?{preview:session?.preview,proposal:session?.proposal,applied:!!session?.applied_revision}:{};}
function showCoach(){const dialog=$('factory-coach');if(!dialog.open){embedded?dialog.show():dialog.showModal();}}
export function mountFactoryCoach(host){
 const next=!!host;if(next===embedded)return;
 const dialog=$('factory-coach');saveDraft();if(dialog.open)dialog.close();embedded=next;(host||document.body).append(dialog);dialog.classList.toggle('embedded-coach',next);
 dialog.querySelector('[data-close="factory-coach"]').hidden=next;
}

const key=()=>target.scope==='factory'?`factory-coach:factory:${target.factoryId}`:`factory-coach:${target.runId}:${target.stage}`;
const draftKey=()=>session?'factory-coach:draft:'+session.id:key();
const requestTarget=()=>target.scope==='factory'?{factory_id:target.factoryId,run_id:target.runId||null,stage:target.stage||null}:{run_id:target.runId,stage:target.stage};
function renderDiff(value){
 $('coach-diff').replaceChildren(...value.split('\n').map(line=>node('span',line+'\n',line.startsWith('+')?'diff-added':line.startsWith('-')?'diff-removed':line.startsWith('@@')?'diff-location':'')));
}
function render(){
 const messages=$('coach-messages');const scrollHost=embedded&&$('factory-designer').dataset.conversation==='true'?messages.closest('.coach-workbench'):messages;const oldScroll=scrollHost.scrollTop;const signature=JSON.stringify([session?.messages||[],pendingMessage]);const changed=messages.dataset.signature!==signature;messages.dataset.signature=signature;const expandedSources=[...messages.querySelectorAll('.coach-sources')].map(e=>e.open);let sourceIndex=0;messages.replaceChildren();
 for(const m of session?.messages||[]){const e=node('article','','chat-message '+m.role);e.append(node('b',m.role==='user'?'Du':'Fabrik-Agent'+(m.model?' · '+m.model:'')),node('p',m.content));if(m.sources?.length){const details=node('details','','coach-sources');details.open=expandedSources[sourceIndex++]||false;details.append(node('summary','Geprüfte Quellen · '+m.sources.length));for(const source of m.sources){const names={repository_list:'Dateien gesucht',repository_search:'Code durchsucht',repository_read:'Datei gelesen',repository_refresh:'Quellstand aktualisiert',runs_list:'Aufträge und Läufe',run_read:'Laufdetails',run_diff:'Dateiänderungen',step_read:'Prozessverlauf'};details.append(node('p',(names[source.action]||'Recherche')+(source.path?' · '+source.path:'')+(source.run_id?' · Lauf '+source.run_id:'')+(source.step_id?' · Prozess '+source.step_id:'')+(source.sha?' · '+source.sha.slice(0,12):'')+(source.error?' · '+source.error:'')));}e.append(details);}messages.append(e);}
 if(pendingMessage){const e=node('article','','chat-message user');e.append(node('b','Du'),node('p',pendingMessage));messages.append(e);
  const status=node('p','Der Fabrik-Agent prüft deine Anfrage …','hint');status.setAttribute('role','status');messages.append(status);
 }else if(session?.proposal?.error){
  const alert=node('p','Vorschlag abgelehnt · Nichts gespeichert. '+session.proposal.error,'dialog-error');alert.setAttribute('role','alert');messages.append(alert);
 }
 if(!messages.children.length)messages.append(node('p','Was soll deine Fabrik anders machen? Ich zeige dir die Änderungen an Linie und YAML. Du kannst sie für einen Auftrag ausprobieren oder als Standard übernehmen.','coach-welcome'));
 scrollHost.scrollTop=oldScroll;
 if(changed)requestAnimationFrame(()=>{if(messages.dataset.signature===signature)scrollHost.scrollTop=scrollHost.scrollHeight;});
 const proposal=session?.proposal;$('coach-proposal').hidden=!proposal;$('coach-current').hidden=embedded;
 if(!embedded&&target)renderCoachHall($('coach-current'),{factory:hooks.getContext().factory,runnerResources:hooks.getContext().state.runner_resources,session,stage:target.stage});
 if(proposal){
  renderDiff(proposal.diff||'Keine Änderung an factory.yaml.');$('coach-yaml').textContent=proposal.process_change?.files?.['factory.yaml']||proposal.content;
  $('coach-validation').textContent=proposal.error||(proposal.process_change?('Prozessdatei dieses Startups'+' · '+proposal.process_change.source+' · '+proposal.process_change.branch.replace('refs/heads/','')+' · Ausgangsstand '+proposal.process_change.base.slice(0,12)):'Konfiguration geprüft.');$('coach-validation').classList.toggle('dialog-error',!!proposal.error);
  $('coach-paths').textContent=proposal.write_paths.length?'Schreibfreigaben für dieses Projekt: '+proposal.write_paths.join(', '):'Keine zusätzlichen Schreibpfade für dieses Projekt.';
  const changes=$('coach-changes');changes.replaceChildren();
  for(const change of proposal.changes||[]){const card=node('article','','coach-change');card.append(node('h4',change.title));const values=node('div','','coach-change-values');for(const [title,value,cls] of [['Bisher',change.before,'before'],['Vorschlag',change.after,'after']]){const cell=node('div','',cls);cell.append(node('small',title),node('p',value||'Nicht festgelegt'));values.append(cell);}card.append(values);changes.append(card);}
  if(!changes.children.length)changes.append(node('p',proposal.error?'Der Vorschlag ist noch nicht gültig. Beschreibe im Chat, was der Agent korrigieren soll.':'Die genauen Dateiänderungen findest du unten.','hint'));
  $('coach-change-title').textContent=session?.applied_revision?'Übernommene Änderungen':'Vorgeschlagene Änderungen';
 }
 $('coach-download').hidden=!proposal?.content||!!proposal.error;
 $('coach-download').href='data:text/yaml;charset=utf-8,'+encodeURIComponent(proposal?.process_change?.files?.['factory.yaml']||proposal?.content||'');
 $('coach-interface').hidden=!proposal?.interface_yaml;
 $('coach-interface').href='data:text/yaml;charset=utf-8,'+encodeURIComponent(proposal?.interface_yaml||'');
 const once=$('coach-once');
 if(!once.querySelector('#coach-budget')){
  const section=document.createElement('details');
  section.id='coach-budget';
  section.innerHTML='<summary>Budgets für diesen Lauf</summary><div></div>';
  $('coach-start').before(section);
 }
 const flow=session?.preview?.effective_after||hooks.getContext().factory?.effective;
 if(proposal&&flow?.stations)showOrderLimits(proposal.id,flow,$('coach-budget'));
 if(once.dataset.proposal!==(proposal?.id||'')){once.open=false;$('coach-task').value='';once.dataset.proposal=proposal?.id||'';}
 syncProposalControls(!!session?.preview?.stale);
 $('coach-retry').hidden=!session?.applied_revision||target?.scope==='factory';$('coach-retry').disabled=busy;$('coach-retry').textContent=session?.retry_run_id?'Neuen Versuch öffnen →':'Mit dieser Fabrik neu planen →';
 $('coach-saved').hidden=!session?.applied_revision;
 $('coach-saved').textContent=session?.process_commit?'In Git gespeichert · '+session.process_commit.slice(0,12)+'. Neue Aufträge dieses Startups lesen die Prozessdateien.':target?.scope==='factory'?'Übernommen. Neue Aufträge verwenden diese Fabrik. Du kannst im Chat weitere Änderungen besprechen.':'Übernommen. Du kannst separat neu planen oder im Chat weiter nachsteuern. Bestehende Aufträge behalten ihren gespeicherten Stand.';
 renderCoachModels();$('coach-send').disabled=busy||!coachModelRequest();$('coach-input').disabled=busy;$('coach-new').disabled=busy;$('coach-manual').disabled=busy;
 for(const button of document.querySelectorAll('[data-coach-prompt]'))button.disabled=busy;
 $('coach-progress').hidden=!busy;
 $('coach-preview').setAttribute('aria-busy',String(busy));
 document.dispatchEvent(new Event('factory-coach-updated'));
}
function closeOtherDialogs(){for(const id of ['process-menu','process-chat','factory-editor','factory-settings'])if($(id).open)$(id).close();}
function showTarget(next,description,flow){
 $('coach-title').textContent=(next.stage?flow.stations[next.stage]?.label||next.stage:next.factoryName)+' · gemeinsam anpassen';$('coach-context').textContent=description;
}
async function openTarget(next,description,flow,saved=null){
 closeOtherDialogs();
 if(busy){showCoach();hooks.toast('Der Agent arbeitet noch an der geöffneten Fabrik.');return;}
 const keepSession=!saved&&!!session&&target?.scope==='factory'&&next.scope==='factory'&&target.factoryId===next.factoryId;
 saveDraft();target=next;if(!keepSession){session=saved;initializing=!!saved?.initialization&&!saved?.applied_revision;}if(saved)sessionStorage.setItem(key(),saved.id);$('coach-error').textContent='';const remembered=session?.id||sessionStorage.getItem(key());$('coach-input').value=drafts.get(remembered?'factory-coach:draft:'+remembered:draftKey())||'';
 showTarget(next,description,flow);
 render();showCoach();const id=sessionStorage.getItem(key()),models=updateCoachModels();
 if(!saved&&!keepSession&&id!==''){busy=true;render();try{const params=new URLSearchParams(Object.entries(requestTarget()).filter(([,v])=>v));session=await hooks.api(id?'/factory/coach/'+id:'/factory/coach?'+params);if(session){sessionStorage.setItem(key(),session.id);$('coach-input').value=drafts.get(draftKey())||'';}}catch(e){$('coach-error').textContent=e.message;}finally{busy=false;render();}}
 await models;render();if(!embedded)$('coach-input').focus();
}
function factoryDescription(factory,stage,run){
 const flow=factory.effective||factory.configuration;
 return 'Fabrik · '+factory.name+(stage?'\nProzess: '+(flow.stations[stage]?.label||stage):'')+'\nDer Agent kann das Repository durchsuchen und alle Aufträge, Läufe, Ergebnisse und Agentenverläufe dieser Fabrik einsehen.\nÄnderungen gelten für neue Aufträge und Versuche.'+(run?'\nAuftrag als Kontext: '+run.task:'');
}
function syncProposalControls(stale){
 const proposal=session?.proposal,once=$('coach-once');
 once.hidden=!!proposal?.initialization||target?.scope!=='factory'||!proposal?.diff||!!proposal.error||!!session?.applied_revision||stale||!!(session?.preview&&!session.preview.factory_before?.project_id)||!!(session?.preview&&JSON.stringify(session.preview.factory_before)!==JSON.stringify(session.preview.factory_after));
 $('coach-start').disabled=busy;
 $('coach-apply').hidden=!proposal||!!session?.applied_revision;$('coach-apply').disabled=busy||stale||!(proposal?.diff||proposal?.changes?.length)||!!proposal?.error;
 $('coach-change-state').textContent=busy?'Agent arbeitet …':proposal?.error?'Vorschlag abgelehnt · Nichts gespeichert':session?.applied_revision?'Gespeichert':stale?'Vorschlag veraltet · Bitte im Chat aktualisieren':proposal?'Vorschau · noch nicht übernommen':'Aktueller Stand';
}
export function syncFactoryCoachTarget(factory,selected,stale){
 if(!embedded||target?.scope!=='factory'||target.factoryId!==factory.id)return;
 syncProposalControls(stale);
 const flow=factory.effective||factory.configuration;
 if(target.stage&&!flow.stations[target.stage])target.stage=flow.stations[selected]?selected:null;
 target.factoryName=factory.name;
 const run=hooks.getContext().detail?.run;
 showTarget(target,factoryDescription(factory,target.stage,run?.id===target.runId?run:null),flow);
}
export async function openFactoryCoach(stage=null,saved=null){
 const {factory,detail}=hooks.getContext();if(!factory){hooks.toast('Zuerst eine Fabrik anlegen.');return;}
 const run=detail?.run.factory_id===factory.id?detail.run:null;
 const flow=factory.effective||factory.configuration;
 if(stage&&!flow.stations[stage])stage=null;
 await openTarget({scope:'factory',factoryId:factory.id,factoryName:factory.name,runId:run?.id||null,stage},factoryDescription(factory,stage,run),flow,saved);
}
export async function initializeFactoryProcess(){
 if(busy){hooks.toast('Der Agent arbeitet noch. Bitte kurz warten.');return;}
 await openFactoryCoach();
 if(busy)return;
 saveDraft();session=null;initializing=true;sessionStorage.setItem(key(),'');
 target.runId=null;target.stage=null;
 $('coach-input').value='Initialisiere die fehlenden Prozessdateien. Analysiere Repository, Projektaufbau und vorhandene Testbefehle. Schlage nur die fehlenden Dateien vor und frage nach, falls ein Befehl nicht aus dem Projekt hervorgeht.';
 $('coach-error').textContent='';render();showCoach();
 document.dispatchEvent(new CustomEvent('factory-coach-resumed',{detail:{factoryId:target.factoryId}}));
 if(coachModelRequest())$('coach-form').requestSubmit();
 else $('coach-error').textContent='Wähle ein verfügbares Chatmodell und sende die vorbereitete Anfrage, um die Analyse zu starten.';
}
export async function openCoach(stage,saved=null){
 const {detail,factory}=hooks.getContext();if(!detail){await openFactoryCoach(stage);return;}
 const result=detail.steps.filter(s=>s.stage===stage).at(-1)?.result;
 await openTarget({scope:'process',factoryId:factory.id,factoryName:factory.name,runId:detail.run.id,stage},'Prozess: '+detail.run.configuration.flow.stations[stage].label+'\nAuftrag: '+detail.run.task+(result?.summary?'\nBefund: '+result.summary:''),detail.run.configuration.flow,saved);
}
export async function openSavedCoach(entry){
 if(busy||openingSaved){hooks.toast('Bitte kurz warten, bevor du den Chat wechselst.');return;}
 openingSaved=true;try{
  const saved=await hooks.api('/factory/coach/'+encodeURIComponent(entry.id));
  if(saved.id!==entry.id)throw new Error('Der Chat konnte nicht geladen werden.');
  saveDraft();
  if((saved.scope||'process')==='factory'){
   await hooks.selectFactory(entry.factory_id,false,'design');
   await openFactoryCoach(saved.stage||null,saved);
   document.dispatchEvent(new CustomEvent('factory-coach-resumed',{detail:{factoryId:entry.factory_id}}));
  }else{
   await hooks.selectRun(saved.run_id);
   if(hooks.getContext().detail?.run.id!==saved.run_id)throw new Error('Der zugehörige Lauf konnte nicht geladen werden.');
   await openCoach(saved.stage,saved);
  }
 }catch(error){hooks.toast(error.message);}finally{openingSaved=false;}
}
export async function deleteSavedCoach(id){
 if(busy||openingSaved)throw new Error('Der Agent arbeitet noch. Bitte danach löschen.');
 busy=true;render();
 try{
  await hooks.api('/factory/coach/'+encodeURIComponent(id)+'/delete',{});
  for(const name of Object.keys(sessionStorage))if(name.startsWith('factory-coach:')&&sessionStorage.getItem(name)===id)sessionStorage.setItem(name,'');
  drafts.delete('factory-coach:draft:'+id);
  if(session?.id===id){session=null;pendingMessage=null;$('coach-input').value='';$('coach-error').textContent='';if(!embedded)$('factory-coach').close();}
 }finally{busy=false;render();}
 await hooks.refresh();
}
export function initCoachUi(value){
 hooks=value;
 initCoachModels({api:hooks.api,getContext:hooks.getContext,chatKey:()=>target?key():'factory-coach',session:()=>session,isBusy:()=>busy,onChange:render,openProvider:hooks.openProvider});
 $('factory-coach').addEventListener('close',()=>{if(!$('factory-coach').open)saveDraft();});
 $('coach-input').addEventListener('keydown',e=>{
  if(e.key!=='Enter'||e.shiftKey||e.isComposing||e.keyCode===229)return;
  e.preventDefault();if(!e.repeat&&!busy&&$('coach-input').value.trim())$('coach-form').requestSubmit();
 });
 $('coach-form').onsubmit=async e=>{e.preventDefault();const draft=$('coach-input').value,input=draft.trim();if(busy||!target||!input)return;const modelChoice=coachModelRequest();if(!modelChoice){$('coach-error').textContent='Bitte zuerst ein verfügbares Chatmodell auswählen.';return;}busy=true;$('coach-error').textContent='';pendingMessage=input;$('coach-input').value='';drafts.delete(draftKey());if(embedded&&target.scope==='factory')document.dispatchEvent(new CustomEvent('factory-coach-sending',{detail:{factoryId:target.factoryId}}));render();
  try{session=await hooks.api('/factory/coach',{...requestTarget(),...modelChoice,...(initializing?{initialize:true}:{}),message:input,session_id:session?.id||null});sessionStorage.setItem(key(),session.id);initializing=false;}
  catch(error){$('coach-input').value=draft;drafts.set(draftKey(),draft);$('coach-error').textContent=error.message;}finally{busy=false;pendingMessage=null;render();}
 };
 $('coach-start').onclick=async()=>{
  if(busy||$('coach-once').hidden)return;
  const task=$('coach-task').value.trim();
  if(!task){$('coach-task').focus();return;}
  busy=true;$('coach-error').textContent='';render();
  try{
   const budgets=orderLimits($('coach-budget'));
   const run=await hooks.api('/runs',{factory_id:target.factoryId,task,...(Object.keys(budgets).length?{budgets}:{}),coach_session:session.id,proposal_id:session.proposal.id});
   $('coach-task').value='';busy=false;await hooks.selectRun(run.id);$('factory-coach').close();
  }catch(error){$('coach-error').textContent=error.message;}finally{busy=false;render();}
 };
 $('coach-apply').onclick=async()=>{if(busy||!session?.proposal)return;busy=true;$('coach-error').textContent='';render();
  try{session=await hooks.api('/factory/coach/'+session.id+'/apply',{proposal_id:session.proposal.id});await hooks.refresh();}
  catch(error){$('coach-error').textContent=error.message;}finally{busy=false;render();}
 };
 $('coach-retry').onclick=async()=>{if(busy||!session)return;busy=true;$('coach-error').textContent='';render();
  try{const run=await hooks.api('/factory/coach/'+session.id+'/retry',{});session.retry_run_id=run.id;await hooks.selectRun(run.id);$('factory-coach').close();hooks.toast('Neuer Planungsversuch gestartet. Die Umsetzung wartet wieder auf deine Planfreigabe.');}
  catch(error){$('coach-error').textContent=error.message;}finally{busy=false;render();}
 };
 $('coach-new').onclick=()=>{if(busy)return;saveDraft();sessionStorage.setItem(key(),'');session=null;initializing=false;$('coach-input').value=drafts.get(draftKey())||'';$('coach-error').textContent='';render();};
 $('coach-manual').onclick=async()=>{if(busy)return;if(!embedded)$('factory-coach').close();if(hooks.getContext().activeFactoryId!==target.factoryId)await hooks.selectFactory(target.factoryId);hooks.openEditor(target.stage);};
 for(const button of document.querySelectorAll('[data-coach-prompt]'))button.onclick=()=>{$('coach-input').value=button.dataset.coachPrompt;$('coach-input').focus();};
}
