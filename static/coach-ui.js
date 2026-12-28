import {FEATURE,chooseLine,runLine} from './factory-lines.js';
import {orderLimits,showOrderLimits,withRestartApproval} from './budgets.js';
import {renderFindings} from './conversation-findings.js';
import {renderDiagnosis} from './engineer-cause.js';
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
const sameLine=(a,b)=>a.factoryId===b.factoryId&&(a.workflow||FEATURE)===(b.workflow||FEATURE);
const targetOf=factory=>({factoryId:factory.id,workflow:factory.workflow});
export function factoryCoachPreview(factory){return target?.scope==='factory'&&sameLine(target,targetOf(factory))?{factoryId:target.factoryId,preview:session?.preview,proposal:session?.proposal,applied:!!session?.applied_revision}:{};}
function showCoach(){const dialog=$('factory-coach');if(!dialog.open){embedded?dialog.show():dialog.showModal();}}
export function mountFactoryCoach(host){
 const next=!!host;if(next===embedded)return;
 const dialog=$('factory-coach');saveDraft();if(dialog.open)dialog.close();embedded=next;(host||document.body).append(dialog);dialog.classList.toggle('embedded-coach',next);
 dialog.querySelector('[data-close="factory-coach"]').hidden=next;
 (next?$('designer-changes'):dialog.querySelector('.coach-workbench')).append($('coach-preview'));
 $('coach-preview').hidden=false;
}

const key=()=>target.improve?'factory-coach:engineer:'+target.runId:target.scope==='factory'?`factory-coach:factory:${target.factoryId}`+(target.workflow&&target.workflow!==FEATURE?':'+target.workflow:''):`factory-coach:${target.runId}:${target.stage}`;
const draftKey=()=>session?'factory-coach:draft:'+session.id:key();
const requestTarget=()=>target.scope==='factory'?{...(target.improve||session?.improve?{improve:true}:{}),...(target.review&&!session?{conversation_review:true}:{}),factory_id:target.factoryId,...(target.workflow?{workflow:target.workflow}:{}),run_id:session?.improve?session.run_id:target.runId||null,stage:target.stage||null}:{run_id:target.runId,stage:target.stage};
function renderDiff(value){
 $('coach-diff').replaceChildren(...value.split('\n').map(line=>node('span',line+'\n',line.startsWith('+')?'diff-added':line.startsWith('-')?'diff-removed':line.startsWith('@@')?'diff-location':'')));
}
function render(){
 const messages=$('coach-messages');const scrollHost=embedded&&$('factory-designer').dataset.conversation==='true'?messages.closest('.coach-workbench'):messages;const oldScroll=scrollHost.scrollTop;const signature=JSON.stringify([session?.messages||[],pendingMessage]);const changed=messages.dataset.signature!==signature;messages.dataset.signature=signature;const expandedSources=[...messages.querySelectorAll('.coach-sources')].map(e=>e.open);let sourceIndex=0;messages.replaceChildren();
 for(const m of session?.messages||[]){const e=node('article','','chat-message '+m.role);e.append(node('b',m.role==='user'?'You':'Factory agent'+(m.model?' · '+m.model:'')),node('p',m.content));if(m.diagnosis)e.append(renderDiagnosis(m.diagnosis,hooks.getContext().detail?.run.configuration?.flow?.stations));if(m.findings)e.append(renderFindings(m.findings,hooks.getContext().detail?.run.configuration?.flow?.stations));if(m.sources?.length){const details=node('details','','coach-sources');details.open=expandedSources[sourceIndex++]||false;details.append(node('summary','Sources checked · '+m.sources.length));for(const source of m.sources){const names={repository_list:'Searched files',repository_search:'Searched code',repository_read:'Read file',repository_refresh:'Updated source revision',runs_list:'Orders and runs',run_read:'Run details',run_diff:'File changes',step_read:'Process history',hub_list:'Hub files',hub_read:'Read Hub file',hub_search:'Searched the Hub'};details.append(node('p',(names[source.action]||'Recherche')+(source.path?' · '+source.path:'')+(source.run_id?' · Run '+source.run_id:'')+(source.step_id?' · Process '+source.step_id:'')+(source.sha?' · '+source.sha.slice(0,12):'')+(source.error?' · '+source.error:'')));}e.append(details);}messages.append(e);}
 if(pendingMessage){const e=node('article','','chat-message user');e.append(node('b','You'),node('p',pendingMessage));messages.append(e);
  const status=node('p','The factory agent is checking your request …','hint');status.setAttribute('role','status');messages.append(status);
 }else if(session?.proposal?.error){
  const alert=node('p','Proposal rejected · Nothing saved. '+session.proposal.error,'dialog-error');alert.setAttribute('role','alert');messages.append(alert);
 }
 if(!messages.children.length)messages.append(node('p','What should your factory do differently? I will show you the changes to the line and YAML. You can try them for one order or adopt them as the default.','coach-welcome'));
 scrollHost.scrollTop=oldScroll;
 if(changed)requestAnimationFrame(()=>{if(messages.dataset.signature===signature)scrollHost.scrollTop=scrollHost.scrollHeight;});
 const proposal=session?.proposal;$('coach-proposal').hidden=!proposal;$('coach-current').hidden=embedded;
 if(!embedded&&target)renderCoachHall($('coach-current'),{factory:hooks.getContext().factory,runnerResources:hooks.getContext().state.runner_resources,session,stage:target.stage});
 if(proposal){
  renderDiff(proposal.diff||'No change to factory.yaml.');$('coach-yaml').textContent=proposal.process_change?.files?.['factory.yaml']||proposal.content;
  $('coach-validation').textContent=proposal.error||(proposal.process_change?('Process file of this startup'+' · '+proposal.process_change.source+' · '+proposal.process_change.branch.replace('refs/heads/','')+' · Base revision '+proposal.process_change.base.slice(0,12)):'Configuration checked.');$('coach-validation').classList.toggle('dialog-error',!!proposal.error);
  $('coach-paths').textContent=proposal.write_paths.length?'Write permissions for this project: '+proposal.write_paths.join(', '):'No additional write paths for this project.';
  const changes=$('coach-changes');changes.replaceChildren();
  for(const change of proposal.changes||[]){const card=node('article','','coach-change');card.append(node('h4',change.title));const values=node('div','','coach-change-values');for(const [title,value,cls] of [['Before',change.before,'before'],['Proposal',change.after,'after']]){const cell=node('div','',cls);cell.append(node('small',title),node('p',value||'Not set'));values.append(cell);}card.append(values);changes.append(card);}
  if(!changes.children.length)changes.append(node('p',proposal.error?'The proposal is not valid yet. Describe in the chat what the agent should correct.':'The exact file changes are shown below.','hint'));
  $('coach-change-title').textContent=session?.applied_revision?'Applied changes':'Proposed changes';
 }
 $('coach-download').hidden=!proposal?.content||!!proposal.error;
 $('coach-download').href='data:text/yaml;charset=utf-8,'+encodeURIComponent(proposal?.process_change?.files?.['factory.yaml']||proposal?.content||'');
 $('coach-interface').hidden=!proposal?.interface_yaml;
 $('coach-interface').href='data:text/yaml;charset=utf-8,'+encodeURIComponent(proposal?.interface_yaml||'');
 const once=$('coach-once');
 if(!once.querySelector('#coach-budget')){
  const section=document.createElement('details');
  section.id='coach-budget';
  section.innerHTML='<summary>Budgets for this run</summary><div></div>';
  $('coach-start').before(section);
 }
 const flow=session?.preview?.effective_after||hooks.getContext().factory?.effective;
 if(proposal&&flow?.stations)showOrderLimits(proposal.id,flow,$('coach-budget'));
 if(once.dataset.proposal!==(proposal?.id||'')){once.open=false;$('coach-task').value=session?.trial_task||'';once.dataset.proposal=proposal?.id||'';}
 syncProposalControls(!!session?.preview?.stale);
 $('coach-retry').hidden=!session?.applied_revision||target?.scope==='factory';$('coach-retry').disabled=busy;$('coach-retry').textContent=session?.retry_run_id?'Open new attempt →':'Plan again with this factory →';
 $('coach-saved').hidden=!session?.applied_revision;
 $('coach-saved').textContent=session?.process_commit?'Saved in Git · '+session.process_commit.slice(0,12)+'. New orders for this startup read the process files.':target?.scope==='factory'?'Applied. New orders use this factory. You can discuss further changes in the chat.':'Applied. You can plan again separately or keep adjusting in the chat. Existing orders keep their saved state.';
 renderCoachModels();$('coach-send').disabled=busy||!coachModelRequest();$('coach-input').disabled=busy;$('coach-new').disabled=busy;$('coach-manual').disabled=busy;
 for(const button of document.querySelectorAll('[data-coach-prompt]'))button.disabled=busy;
 $('coach-progress').hidden=!busy;
 $('coach-preview').setAttribute('aria-busy',String(busy));
 document.dispatchEvent(new CustomEvent('factory-coach-updated',{detail:{busy,factoryId:target?.factoryId,initializing:!!pendingMessage&&(initializing||!!session?.initialization)}}));
}
function closeOtherDialogs(){for(const id of ['process-menu','process-chat','factory-editor','factory-settings'])if($(id).open)$(id).close();}
function showTarget(next,description,flow){
 $('coach-title').textContent=(next.stage?flow.stations[next.stage]?.label||next.stage:next.factoryName)+' · adjust together';$('coach-context').textContent=description;
}
async function openTarget(next,description,flow,saved=null){
 closeOtherDialogs();
 if(busy){showCoach();hooks.toast('The agent is still working on the open factory.');return;}
 const keepSession=!target?.improve&&!session?.improve&&!saved&&!!session&&target?.scope==='factory'&&next.scope==='factory'&&sameLine(target,next);
 saveDraft();target=next;if(!keepSession){session=saved;initializing=!!saved?.initialization&&!saved?.applied_revision;}if(saved)sessionStorage.setItem(key(),saved.id);$('coach-error').textContent='';const remembered=session?.id||sessionStorage.getItem(key());$('coach-input').value=drafts.get(remembered?'factory-coach:draft:'+remembered:draftKey())||'';
 showTarget(next,description,flow);
 render();showCoach();const id=sessionStorage.getItem(key()),models=updateCoachModels();
 if(!saved&&!keepSession&&id!==''){busy=true;render();try{const params=new URLSearchParams(Object.entries(requestTarget()).filter(([,v])=>v));session=await hooks.api(id?'/factory/coach/'+id:'/factory/coach?'+params);if(session){sessionStorage.setItem(key(),session.id);$('coach-input').value=drafts.get(draftKey())||'';}}catch(e){$('coach-error').textContent=e.message;}finally{busy=false;render();}}
 await models;render();if(!embedded)$('coach-input').focus();
}
function factoryDescription(factory,stage,run){
 const flow=factory.effective||factory.configuration;
 return 'Factory · '+factory.name+(stage?'\nProcess: '+(flow.stations[stage]?.label||stage):'')+'\nThe agent can search the repository and view all orders, runs, results and agent transcripts of this factory.\nChanges apply to new orders and attempts.'+(run?'\nOrder as context: '+run.task:'');
}
function syncProposalControls(stale){
 const proposal=session?.proposal,once=$('coach-once');
 once.hidden=!!proposal?.initialization||target?.scope!=='factory'||!proposal?.diff||!!proposal.error||!!session?.applied_revision||stale||!!(session?.preview&&!session.preview.factory_before?.project_id)||!!(session?.preview&&JSON.stringify(session.preview.factory_before)!==JSON.stringify(session.preview.factory_after));
 $('coach-start').disabled=busy;
 $('coach-task').readOnly=!!session?.improve;
 $('coach-start').textContent=session?.improve?'Start local trial · New approval required':'Start with proposal';
 $('coach-apply').hidden=!proposal||!!session?.applied_revision;$('coach-apply').disabled=busy||stale||!(proposal?.diff||proposal?.changes?.length)||!!proposal?.error;
 $('coach-change-state').textContent=busy?'Agent is working …':proposal?.error?'Proposal rejected · Nothing saved':session?.applied_revision?'Saved':stale?'Proposal outdated · Please update it in the chat':proposal?'Preview · not applied yet':'Current state';
}
export function syncFactoryCoachTarget(factory,selected,stale){
 if(!embedded||target?.scope!=='factory'||!sameLine(target,targetOf(factory)))return;
 syncProposalControls(stale);
 const flow=factory.effective||factory.configuration;
 if(target.stage&&!flow.stations[target.stage])target.stage=flow.stations[selected]?selected:null;
 target.factoryName=factory.name;
 const run=hooks.getContext().detail?.run;
 showTarget(target,factoryDescription(factory,target.stage,run?.id===target.runId?run:null),flow);
}
export async function openFactoryCoach(stage=null,saved=null){
 const {factory,detail}=hooks.getContext();if(!factory){hooks.toast('Create a factory first.');return;}
 const run=detail?.run.factory_id===factory.id&&runLine(detail.run)===(factory.workflow||FEATURE)?detail.run:null;
 const flow=factory.effective||factory.configuration;
 if(stage&&!flow.stations[stage])stage=null;
 await openTarget({scope:'factory',...targetOf(factory),factoryName:factory.name,runId:run?.id||null,stage},factoryDescription(factory,stage,run),flow,saved);
}
export async function initializeFactoryProcess(){
 if(busy){hooks.toast('The agent is still working. Please wait a moment.');return;}
 await openFactoryCoach();
 if(busy)return;
 saveDraft();session=null;initializing=true;sessionStorage.setItem(key(),'');
 target.runId=null;target.stage=null;
 $('coach-input').value='Initialize the missing process files. Analyze the repository, project structure and existing test commands. Propose only the missing files and ask if a command cannot be determined from the project.';
 $('coach-error').textContent='';render();showCoach();
 document.dispatchEvent(new CustomEvent('factory-coach-resumed',{detail:{factoryId:target.factoryId}}));
 if(coachModelRequest())$('coach-form').requestSubmit();
 else $('coach-error').textContent='Choose an available chat model and send the prepared request to start the analysis.';
}
export async function openCoach(stage,saved=null){
 const {detail,factory}=hooks.getContext();if(!detail){await openFactoryCoach(stage);return;}
 const result=detail.steps.filter(s=>s.stage===stage).at(-1)?.result;
 await openTarget({scope:'process',factoryId:factory.id,factoryName:factory.name,runId:detail.run.id,stage},'Process: '+detail.run.configuration.flow.stations[stage].label+'\nOrder: '+detail.run.task+(result?.summary?'\nFinding: '+result.summary:''),detail.run.configuration.flow,saved);
}
export async function openSavedCoach(entry){
 if(busy||openingSaved){hooks.toast('Please wait a moment before switching chats.');return;}
 openingSaved=true;try{
  const saved=await hooks.api('/factory/coach/'+encodeURIComponent(entry.id));
  if(saved.id!==entry.id)throw new Error('The chat could not be loaded.');
  saveDraft();
  if((saved.scope||'process')==='factory'){
   chooseLine(entry.factory_id,saved.workflow);
   await hooks.selectFactory(entry.factory_id,false,'design');
   await openFactoryCoach(saved.stage||null,saved);
   document.dispatchEvent(new CustomEvent('factory-coach-resumed',{detail:{factoryId:entry.factory_id}}));
  }else{
   await hooks.selectRun(saved.run_id);
   if(hooks.getContext().detail?.run.id!==saved.run_id)throw new Error('The related run could not be loaded.');
   await openCoach(saved.stage,saved);
  }
 }catch(error){hooks.toast(error.message);}finally{openingSaved=false;}
}
export async function deleteSavedCoach(id){
 if(busy||openingSaved)throw new Error('The agent is still working. Please delete it afterwards.');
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
 $('coach-form').onsubmit=async e=>{e.preventDefault();const draft=$('coach-input').value,input=draft.trim();if(busy||!target||!input)return;const modelChoice=coachModelRequest();if(!modelChoice){$('coach-error').textContent='Please choose an available chat model first.';return;}busy=true;$('coach-error').textContent='';pendingMessage=input;$('coach-input').value='';drafts.delete(draftKey());if(embedded&&target.scope==='factory')document.dispatchEvent(new CustomEvent('factory-coach-sending',{detail:{factoryId:target.factoryId}}));render();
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
  try{const run=await withRestartApproval(hooks.api,session.run_id,()=>hooks.api('/factory/coach/'+session.id+'/retry',{}));session.retry_run_id=run.id;await hooks.selectRun(run.id);$('factory-coach').close();hooks.toast('New planning attempt started. Implementation waits for your plan approval again.');}
  catch(error){$('coach-error').textContent=error.message;}finally{busy=false;render();}
 };
 $('coach-new').onclick=()=>{if(busy)return;saveDraft();sessionStorage.setItem(key(),'');session=null;target.review=false;initializing=false;$('coach-input').value=drafts.get(draftKey())||'';$('coach-error').textContent='';render();};
 $('coach-manual').onclick=async()=>{if(busy)return;if(!embedded)$('factory-coach').close();if(hooks.getContext().activeFactoryId!==target.factoryId)await hooks.selectFactory(target.factoryId);hooks.openEditor(target.stage);};
 for(const button of document.querySelectorAll('[data-coach-prompt]'))button.onclick=()=>{$('coach-input').value=button.dataset.coachPrompt;$('coach-input').focus();};
}

export async function openLineReview(run, saved) {
 const {factory, detail} = hooks.getContext();
 if (factory?.id !== run.factory_id || detail?.run.id !== run.id || saved.run_id !== run.id) {
  hooks.toast('Return to the selected run to review the saved proposal.');
  return;
 }
 await openTarget({scope:'factory',...targetOf(factory),factoryName:factory.name,runId:run.id,stage:null,improve:true},
  'Factory Engineer · Local analysis. Review the diff before starting a trial or applying it.',
  factory.effective || factory.configuration, saved);
}

export const openConversationReview=run=>openEngineer(run,[],true);

export async function openEngineer(run, findings, review=false) {
 const {factory,detail}=hooks.getContext();
 if(busy||openingSaved||!factory||factory.id!==run.factory_id||detail?.run.id!==run.id){
  hooks.toast('Return to the selected run when the agent is available.');
  return;
 }
 saveDraft();
 target={scope:'factory',...targetOf(factory),factoryName:factory.name,runId:run.id,stage:null,improve:true,review};
 session=null;
 initializing=false;
 $('coach-title').textContent='Factory Engineer · '+factory.name;
 $('coach-context').textContent='Run '+run.id+' · Review the request and model before sending. Changes require approval.';
 $('coach-error').textContent='';
 $('coach-input').value=review?'Review the recorded conversation of this run: questions, answers and agent sessions. Show the exact passage for every problem. If the line itself causes one, propose the smallest change.':[
  'Inspect the evidence for this run and the current project interface.',
  ...findings,
  'Name the cause first: this line, the Factory Hub, the product code or an outage. Prepare a report for a Hub defect instead of a new instruction.',
  'For a gap in the line, propose the smallest justified patch to factory.yaml and, if needed, new named actions in factory-interface.yaml using existing project commands.',
  'Append checks, enable a second review or refine station instructions. Preserve permissions, budgets, approvals and delivery. Explain missing evidence and how to compare the change.'
 ].join(' ');
 render();
 showCoach();
 await updateCoachModels();
 render();
 $('coach-input').focus();
}
