import {withRestartApproval} from './budgets.js';
import {configHref} from './factory-lines.js';
import {renderOverview,resetOverview,pinnedVisit} from './visit-overview.js';
import {toolDecision,toolHistory} from './tool-access.js';
import {renderVerification} from './verification-details.js';
import {skillName} from './station-skills.js';
import {renderRunModel,resetRunModel,runModel} from './run-model.js';
import {openCoach} from './coach-ui.js';
import {attachmentPicker} from './attachments.js';
import {runStatus,processStatus,releasePending} from './run-status.js';
import {reviewDraftKey,readReviewDraft,reviewEntries,reviewFeedback,clearReviewDraft} from './review-drafts.js';
const $=id=>document.getElementById(id);
const node=(tag,value,cls)=>{const e=document.createElement(tag);e.textContent=value;if(cls)e.className=cls;return e;};
export const humanIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="7" r="3"/><path d="M5 21v-4a7 7 0 0 1 14 0v4M9 15v6m6-6v6"/></svg>';
let hooks,menuStage='',chat=null,draft=null,chatSignature='',polling=false,processBusy=false,chatSequence=0;
const answerFiles=attachmentPicker($('chat-attachments'),$('chat-answer'),$('chat-answer-form')),revisionFiles=attachmentPicker($('revision-attachments'),$('chat-feedback'),$('chat-revision-comment'));
const answerDrafts=new Map(),configDrafts=new Map();
let editorConfig='',editorGeneration=0;
const answerKey=target=>target?.runId+':'+target?.stepId;
const context=()=>hooks.getContext();
const label=stage=>context().detail?.run.configuration.flow.stations[stage]?.label||(context().viewMode==='experiment'?context().state?.experiment_line?.stations:context().state?.stations)?.[stage]?.label||stage;
const pending=()=>context().detail?.run.human_request;
const currentApproval=target=>target?.human && target.runId===context().detail?.run.id &&
 target.stage===pending()?.station && pending()?.kind==='approval' && target.approvalDigest===context().detail?.run.approval_digest;
const outcomes={queued:'Waiting',running:'Working',completed:'Completed',failed:'Failed',pass:'Passed',revise:'Findings',questions:'Question',cancelled:'Cancelled'};
const selectedVisit=()=>context().detail?.steps.find(s=>s.id===chat?.stepId);
const verificationVisit=(run,visit)=>run?.configuration?.flow?.stations?.[visit?.stage]?.kind==='script'
 && (visit.verification===true||(!run.configuration.flow.engine&&visit.stage==='verify')
 ||(run.configuration.flow.storage!=='records'&&['check','verify'].includes(run.configuration.flow.stations[visit.stage].role)));
function verificationNext(run,visit,fallback){
 const transition=run?.transitions?.find(item=>item.visit_id===visit?.id);
 if(!transition)return fallback;
 if(transition.target==='stop')return 'The run stopped at this check. Fix the check and run it again on the new revision.';
 const target=run.configuration.flow.stations[transition.target];
 return target?'The run then went to “'+target.label+'”.':fallback;
}
const questionText=request=>request?.questions?.map(q=>q.question).join('\n')||request?.summary||'Please review the plan.';
const reviewTarget=target=>({runId:target.runId,digest:target.approvalDigest,sha:target.sha});
const sameChat=target=>chat?.openId===target.openId;
function renderReviewDrafts(){
 if(!chat)return;
 const entries=reviewEntries(readReviewDraft(reviewDraftKey(reviewTarget(chat)))),counts=new Map();
 for(const {path} of entries)counts.set(path,(counts.get(path)||0)+1);
 for(const button of document.querySelectorAll('#chat-plan-links button,#chat-files-list button')){
  const count=counts.get(button.dataset.path)||0;
  button.classList.toggle('has-comments',count>0);button.title=count?count+' saved '+(count===1?'annotation':'annotations'):'';
 }
 const notice=$('chat-comment-notice');notice.hidden=!entries.length;
 const canRevise=currentApproval(chat);
 notice.textContent=entries.length+' '+(entries.length===1?'annotation saved in one file.':`annotations saved in ${counts.size} ${counts.size===1?'file':'files'}.`)+(canRevise?' Not sent yet · Send with “Revise”.':' Not sent yet.');
 $('chat-approve').disabled=processBusy||entries.length>0;
 $('chat-approve').title=entries.length?'Please send the annotations for revision or delete them in the files.':'';
}
function showRevisionComment(){
 $('chat-revise-menu').hidden=true;$('chat-revise-options').setAttribute('aria-expanded','false');
 $('chat-revision-comment').hidden=false;$('chat-feedback').focus();
}
function updateCountdown(target){
 const seconds=Math.max(0,Math.ceil(Number(target.dataset.until)-Date.now()/1000));
 target.textContent=(target.closest('summary')?' · ':'')+(seconds?target.dataset.label+' '+seconds+' s':'Checking for progress…');
}
function renderStatus(id,status,stage){
 const box=$(id);box.hidden=!status;if(!status){box.replaceChildren();delete box.dataset.signature;return;}
 const textTag=box.tagName==='BUTTON'?'span':'p';
 const title=stage?label(stage)+' · '+status.title:status.title;
 const signature=JSON.stringify([status,title]);if(box.dataset.signature===signature)return;box.dataset.signature=signature;box.dataset.tone=status.tone;
 if(id==='run-notice-copy'){
  $('run-summary-title').textContent=title;
  box.replaceChildren(node(textTag,status.message));
 }else box.replaceChildren(node('strong',title),node(textTag,status.message));
 if(status.until){
  const timer=node(id==='run-notice-copy'?'span':textTag,'');
  timer.dataset.until=status.until;timer.dataset.label=status.countdown;
  timer.setAttribute('role','timer');(id==='run-notice-copy'?$('run-summary-title'):box).append(timer);updateCountdown(timer);
 }
 if(status.reason)box.append(node(textTag,'Reason for stopping: '+status.reason));
 if(status.finding)box.append(node(textTag,'Latest finding: '+status.finding));
 if(status.next)box.append(node(textTag,status.next,'status-next'));
}
function retryTarget(){
 const {detail,state}=context(),run=detail?.run;if(!run||run.configuration?.flow?.storage==='records')return null;
 const attempts=state.runs.filter(r=>r.factory_id===run.factory_id&&(r.order_id||r.id)===(run.order_id||run.id));
 const latest=attempts.sort((a,b)=>a.created-b.created||a.id.localeCompare(b.id)).at(-1)||run;
 const newer=latest.id!==run.id;
 return {visible:newer||['stopped','completed'].includes(run.state),newer};
}
async function retryOrder(){
 const run=context().detail?.run;if(processBusy||!run)return;
 processBusy=true;updateProcessUi();
 try{const next=await withRestartApproval(hooks.api,run.id,()=>hooks.api('/runs/'+run.id+'/retry',{}));if($('process-menu').open)$('process-menu').close();await hooks.selectRun(next.id);hooks.toast(run.run_inputs?.length?'Opened a new integration attempt with the same results.':next.resume_verify?'Approval carried over. The unchanged revision is being checked again.':next.resume_implementation?'Approval carried over. Implementation continues.':'Attempt opened. The new plan needs your approval.');}
 catch(e){hooks.toast(e.message);$('process-action-error').textContent=e.message;}
 finally{processBusy=false;updateProcessUi();}
}
export function updateProcessUi(){
 const retry=retryTarget();for(const id of ['retry-order','process-retry']){$(id).hidden=!retry?.visible;$(id).disabled=processBusy;$(id).textContent=retry?.newer?'Open current attempt →':'↻ Try again';}
 const run=context().detail?.run;
 $('retry-hint').hidden=!retry?.visible;$('retry-hint').textContent=retry?.newer?'A newer attempt already belongs to this order.':run?.run_inputs?.length?'A new attempt plans the integration of the same checked results.':run?.approved_sha?'The factory checks whether it can reuse the approved revision. Otherwise planning starts again.':'The same order and your answers. Starts again from planning with the current factory and a new approval. Earlier results stay in the previous attempt.';

 const status=runStatus(context().detail);if(status&&context().detail?.experiment&&status.tone==='stopped')status.next='';$('run-notice').hidden=!status||!!pending();$('run-notice').dataset.tone=status?.tone||'';renderStatus('run-notice-copy',status);
 if($('process-menu').open){
  const {detail,viewMode}=context(),run=detail?.run,request=pending(),visit=renderOverview(detail,menuStage,label);
  const historical=!!pinnedVisit() && visit!==detail.steps.filter(s=>s.stage===menuStage).at(-1);
  const needs=!historical&&request?.station===menuStage,status=processStatus(menuStage,detail,historical?visit.id:null);
  if (historical && !retry?.newer) $('process-retry').textContent='Start a new order attempt';
  renderStatus('process-status',needs?null:status);
  renderStatus('process-human',needs?{...status,next:request.kind==='tool'?'Review tool →':request.kind==='approval'?'Review plan →':request.kind==='decision'?'Open decision →':'Answer question →'}:null,menuStage);
  renderRunModel(hooks,menuStage);
  const station=run?.configuration?.flow?.stations?.[menuStage];
  $('process-skills').hidden=station?.kind!=='agent';
  const required=(station?.skills||[]).map(skillName);
  const optional=(station?.available_skills||[]).map(id=>skillName(id)+' (on demand)');
  $('process-skills').textContent='Skills in this attempt · '+([...required,...optional].join(', ')||'None');
  $('process-coach').hidden=run?.configuration?.flow?.storage==='records'||viewMode==='experiment';
  $('process-stop').hidden=!run||['stopped','completed'].includes(run.state);$('process-stop').disabled=processBusy;
  const result=run?.state==='completed'&&(station?.role||menuStage)==='result';$('process-branch').hidden=!result;
  const mode=run?.configuration?.flow?.publish?.mode||'pull_request',button=$('process-publish');
  const withheld=releasePending(run)||(run?.release_decision&&run.release_decision.target!=='complete');
  $('process-product').hidden=!result||withheld||!run?.delivery?.sha;
  button.hidden=!result||(withheld&&!run?.retry_publication)||mode==='local'||mode==='none';
  button.disabled=(withheld&&!run?.retry_publication)||processBusy||(mode==='branch'&&!!run?.published);
  button.textContent=run?.retry_publication?'Recheck and open draft PR':run?.pr_url?'Open pull request ↗':mode==='pull_request'?'Create pull request ↗':run?.published?'Branch was pushed ✓':'Push branch to the repository ↗';
  button.onclick=()=>run?.pr_url?window.open(run.pr_url,'_blank','noopener,noreferrer'):processAction('publish');
  $('process-branch').textContent=run?.branch||'';
 }
 if(chat&&$('process-chat').open)renderVisit();
 const request=pending();$('human-attention').hidden=!request||!!context().detail?.experiment;
 if(request){$('attention-title').textContent='HUMAN needed · '+label(request.station);$('attention-question').textContent=questionText(request);$('attention-open').textContent=request.kind==='tool'?'Review tool →':request.kind==='approval'?'Review plan →':'Answer question →';}
 if(chat&&$('process-chat').open){const same=context().detail?.run.id===chat.runId;chat.checkTool?.(same?run.tool_request:null);const canReply=same&&chat.human&&request?.kind==='questions'&&request.step_id===chat.stepId;$('chat-answer-form').hidden=!canReply;$('chat-approval').hidden=!currentApproval(chat);
 if(same&&chat.human&&request?.kind==='approval'&&chat.stage===request.station&&!currentApproval(chat)){
  $('chat-error').textContent='The plan has changed. Close this dialog and open the current approval.';
 }
 for(const id of ['chat-approve','chat-revise','chat-revise-options','chat-revise-send','chat-revise-with-comment','chat-revise-now','chat-revise-cancel','chat-feedback'])$(id).disabled=processBusy;renderReviewDrafts();}
}
export async function openProcessMenu(stage){
 resetOverview(updateProcessUi);resetRunModel();menuStage=stage;$('process-action-error').textContent='';await hooks.selectStation(stage);$('process-title').textContent=label(stage);updateProcessUi();$('process-menu').showModal();updateProcessUi();
}
async function sendAnswer(decision){
 const target=chat;
 if(!target||$('chat-reply').disabled||$('chat-answer-form').hidden)return;
 let files;
 try{
  if(decision.action!=='reply'&&answerFiles.any())throw new Error('Send your files with a requested change, or remove them first.');
  files=answerFiles.fields();
 }catch(error){$('chat-error').textContent=error.message;return;}
 const controls=[$('chat-reply'),...$('chat-request').querySelectorAll('button')];
 controls.forEach(button=>button.disabled=true);
 $('chat-error').textContent='';
 try{
  await hooks.api('/runs/'+target.runId+'/decision',{...decision,...files,question_id:target.stepId});
  if(chat===target){$('chat-answer').value='';$('process-chat').close();}
  answerDrafts.delete(answerKey(target));answerFiles.clear(answerKey(target));
  await hooks.refresh();
  hooks.toast(decision.action==='request_draft'?'Specification requested.':'Answer accepted. Planning continues.');
 }catch(error){if(chat===target)$('chat-error').textContent=error.message;}
 finally{controls.forEach(button=>button.disabled=false);}
}
function renderQuestions(request,editable){
 $('chat-reply').textContent=request?.draft_offer?'Request changes →':'Send answer →';
 $('chat-answer').placeholder=request?.draft_offer?'Describe a change to the proposed scope.':'Describe your decision, or what is still unclear.';

 const box=$('chat-request');box.replaceChildren();box.hidden=!request;if(!request)return;
 if(request.kind==='tool'){
  const target=chat,tool=context().detail.run.tool_request;
  if(!tool){box.append(node('p','Waiting for tool details. Reopen this decision.'));return;}
  target.checkTool=toolDecision(box,tool,editable,async decision=>{
   await hooks.api('/runs/'+target.runId+'/decision',decision);
   if(chat===target)$('process-chat').close();
   await hooks.refresh();
   hooks.toast('Tool decision saved.');
  });
  return;
 }
 if(request.kind!=='approval')box.append(node('strong','HUMAN needed · Your decision'));
 for(const q of request.questions||[]){
  box.append(node('h3',q.question));
  if(q.context)box.append(node('p',q.context));
  if(!editable)continue;
  if(request.draft_offer){
   const accept=node('button','Accept','primary');
   accept.type='button';
   accept.onclick=()=>sendAnswer({action:'request_draft'});
   box.append(accept,node('p','Accept creates the specification. You review the plan before implementation.','hint'));
  }else if(q.options?.length){
   const options=node('div','','answer-options');
   for(const option of new Set(q.options)){
    const b=node('button',option);b.type='button';
    b.onclick=()=>{
     if(request.questions.length===1)return sendAnswer({action:'reply',feedback:option});
     $('chat-answer').value=($('chat-answer').value+'\n'+q.question+' '+option).trim();
     $('chat-answer').focus();
    };
    options.append(b);
   }
   box.append(options);
  }
 }
 if(request.plan_context){const details=node('details','','plan-context');details.open=true;details.append(node('summary','Context from the plan'),node('p',request.plan_context));box.append(details);}
 if(request.findings?.length){const details=node('details','');details.append(node('summary','Important context'));const list=node('ul','');for(const finding of request.findings)if(typeof finding==='string')list.append(node('li',finding));details.append(list);box.append(details);}
 box.hidden=!box.children.length;
}
function readable(text){try{const data=JSON.parse(text);if(data.summary)return data.summary+(data.questions?.length?'\n\n'+data.questions.map(q=>typeof q==='string'?q:q.question).join('\n'):'');if(data.command)return data.command;if(data.output!==undefined)return 'Exit code: '+data.exit_code+'\n'+data.output;}catch{}return text;}
function renderVisit(){
 if(!chat)return;const {detail}=context();const visits=detail?.steps.filter(s=>s.stage===chat.stage)||[];
 if(!chat.human&&chat.followLatest&&visits.at(-1)?.id!==chat.stepId){chat={...chat,stepId:visits.at(-1)?.id};chatSignature='';}
 const select=$('chat-visit-select');const signature=JSON.stringify(visits.map(s=>[s.id,s.state,s.result?.status]));
 if(select.dataset.signature!==signature){select.dataset.signature=signature;select.replaceChildren(...visits.map((s,i)=>new Option('Visit '+(i+1)+' · '+(outcomes[s.result?.status]||outcomes[s.state]||s.state),s.id)));}
 select.value=chat.stepId||'';$('chat-visits').hidden=chat.human||visits.length<2;
 const visit=selectedVisit(),status=processStatus(chat.stage,detail,visit?.id);
 renderStatus('chat-status',chat.human&&status.tone==='waiting'?{...status,next:''}:status,chat.stage);$('chat-evidence').hidden=!visit;
 const verification=verificationVisit(detail?.run,visit);
 renderVerification($('chat-verification'),verification?visit:null,verificationNext(detail?.run,visit,status.next));
 $('chat-events').hidden=!visit||verification;
 $('chat-log').hidden=!visit||verification;$('chat-result').hidden=!visit?.result||verification;$('chat-coach').hidden=!detail;$('chat-files').hidden=!detail;$('chat-diff').hidden=!detail;
 if(!visit)return;
 $('chat-result-title').textContent=outcomes[visit.result?.status]||outcomes[visit.state]||visit.state;
 $('chat-result-summary').textContent=visit.result?.summary||'The result is still pending.';
 const duration=visit.started?Math.max(0,(visit.finished||Date.now()/1000)-visit.started):null;
 const model=visit.model_settings||runModel(detail.run,chat.stage);
 const record=detail.run.configuration?.flow?.storage==='records';
 const facts=[['Visit',(visits.indexOf(visit)+1)+' of '+visits.length],[record?'Input revision':'Input commit',visit.input_sha?.slice(0,12)||'—'],[record?'Output revision':'Output commit',visit.output_sha?.slice(0,12)||'Not created yet'],['Duration',duration===null?'Not recorded':Math.round(duration)+' s'],['Model',model?.model||'No model call'],...(model?[['Thinking',model.effort||'Model default']]:[])];
 const run=detail.run;
 if(run.metrics_version===1){
  const now=run.finished||Date.now()/1000;
  const waiting=(run.human_wait_seconds||0)+(run.human_wait_started?Math.max(0,now-run.human_wait_started):0);
  const worked=detail.steps.filter(s=>s.started&&run.configuration.flow.stations[s.stage]?.kind!=='human')
   .reduce((sum,s)=>sum+Math.max(0,(s.finished||now)-s.started),0);
  const elapsed=seconds=>Math.floor(seconds/3600)+'h '+Math.floor(seconds%3600/60)+'m '+Math.floor(seconds%60)+'s';
  const calls=detail.usage?.calls||[];
  const modelTime=calls.reduce((sum,c)=>sum+(c.seconds??(c.state==='pending'&&c.started?Math.max(0,now-c.started):0)),0);
  const retryTime=detail.steps.reduce((sum,s)=>sum+(s.recovery?.queued?Math.max(0,(s.recovery.started||now)-s.recovery.queued):0),0);
  const first=detail.steps.find(s=>s.started);
  const queue=Math.max(0,(first?.started||now)-run.created);
  if(visit.recovery)facts.push(['Recovery model',visit.recovery.model],['Reason',visit.recovery.reason==='capacity'?'Model at capacity':'Response timeout']);
  facts.push(['Run · initial queue',elapsed(queue)],['Run · model calls',elapsed(modelTime)],['Run · retry wait',elapsed(retryTime)],['Run · station time (including waits)',elapsed(worked)],['Run · human wait',elapsed(waiting)],['Run · decisions',String(run.human_events?.length||0)]);
 }
 const resources=visit.resources||detail.run.configuration.station_resources?.[chat.stage];if(resources&&detail.run.execution!=='windmill')facts.push(['Historical RAM limit',resources.memory_mb+' MiB'],['Temporary storage (part of RAM)',resources.tmp_mb+' MiB']);
 for(const event of visit.result?.harness_events||[]){
  const label={activate_skill:'Package activated',read_skill_file:'Package file',run_action:'Project action',read_project_input:'Project file'}[event.tool]||event.tool;
  facts.push([label,[event.id,event.path,event.tree?.slice(0,10),event.ok?'✓':'failed'].filter(Boolean).join(' · ')]);
 }
 const box=$('chat-visit-facts');box.replaceChildren();for(const [key,value] of facts){const row=node('div','');row.append(node('dt',key),node('dd',value));box.append(row);}
}
async function readArtifact(title,url){try{hooks.showReader(title,await hooks.api(url,undefined,true));}catch(e){$('chat-error').textContent=e.message;}}
async function openReviewFile(target,path,title,source=null){
 const content=await hooks.api('/runs/'+target.runId+'/artifact?path='+encodeURIComponent(path),undefined,true);
 if(!sameChat(target)||(source&&!$(source).open))return;
 const canRevise=currentApproval(target)&&context().detail.run.state==='awaiting_approval';
 await hooks.showReader(title,content,{...reviewTarget(target),path,onSubmit:canRevise?async feedback=>{
  if(!currentApproval(target))throw new Error('The plan has changed. Open the current approval.');
  await hooks.api('/runs/'+target.runId+'/decision',{action:'revise',digest:target.approvalDigest,feedback:[feedback,$('chat-feedback').value.trim()].filter(Boolean).join('\n\n')});
  if($('run-files').open)$('run-files').close();$('process-chat').close();await hooks.refresh();
 }:null});
}
async function loadFiles(){
 const target=chat;if(!target?.runId)return;const box=$('chat-files-list');
 $('run-files-error').textContent='';if(!$('run-files').open)$('run-files').showModal();
 box.replaceChildren(node('p','Loading files …','hint'));
 try{const data=await hooks.api('/runs/'+target.runId+'/files');if(!sameChat(target)||!$('run-files').open)return;box.replaceChildren();
  if(!data.files.length)box.append(node('p','No artifacts created yet.','hint'));
  for(const path of data.files){const button=node('button',path,'file');button.type='button';button.dataset.path=path;button.onclick=async()=>{try{if(/\.md$/i.test(path))await openReviewFile(target,path,path,'run-files');else{const content=await hooks.api('/runs/'+target.runId+'/artifact?path='+encodeURIComponent(path),undefined,true);if(sameChat(target)&&$('run-files').open)await hooks.showReader(path,content);}}catch(e){if(sameChat(target))$('run-files-error').textContent=e.message;}};box.append(button);}
  renderReviewDrafts();
 }catch(e){if(sameChat(target))$('run-files-error').textContent=e.message;}
}
async function approvePlan(action){
 const target=chat;if(processBusy||!currentApproval(target))return;
 const inlineFeedback=reviewFeedback(reviewTarget(target)),extra=$('chat-feedback').value.trim();
 if(action==='approve'&&inlineFeedback){$('chat-error').textContent='Please send the saved annotations for revision or delete them in the files.';return;}
 if(action==='approve'&&extra){showRevisionComment();$('chat-error').textContent='Your requested change has not been sent yet. Please send it for revision or clear the text.';return;}
 if(action==='approve'&&revisionFiles.any()){showRevisionComment();$('chat-error').textContent='Your files have not been sent yet. Send them for revision or remove them.';return;}
 let files={};
 if(action==='revise')try{files=revisionFiles.fields();}catch(error){$('chat-error').textContent=error.message;return;}
 const feedback=[inlineFeedback,extra].filter(Boolean).join('\n\n');
 if(action==='revise'&&!feedback){showRevisionComment();return;}
 $('chat-revise-menu').hidden=true;$('chat-revise-options').setAttribute('aria-expanded','false');
 processBusy=true;updateProcessUi();$('chat-error').textContent='';
 try{await hooks.api('/runs/'+target.runId+'/decision',{action,digest:target.approvalDigest,feedback,...files});revisionFiles.clear(answerKey(target));clearReviewDraft(reviewTarget(target));$('process-chat').close();await hooks.refresh();}
 catch(e){$('chat-error').textContent=e.message;}finally{processBusy=false;updateProcessUi();}
}
async function processAction(action){
 const run=context().detail?.run;if(processBusy||!run)return;processBusy=true;updateProcessUi();$('process-action-error').textContent='';
 try{await hooks.api('/runs/'+run.id+(action==='publish'?'/publish':'/decision'),action==='publish'?{}:{action:'stop'});await hooks.refresh();}
 catch(e){$('process-action-error').textContent=e.message;}finally{processBusy=false;updateProcessUi();}
}
async function loadSession(){
 if(!chat||!chat.stepId||!$('process-chat').open||polling)return;polling=true;const target=chat;
 try{
  if(verificationVisit(context().detail?.run,selectedVisit()))return;
  const data=target.stepId?await hooks.api('/steps/'+target.stepId+'/session'):null;
  if(chat!==target||!$('process-chat').open)return;
  const signature=JSON.stringify(data);if(signature===chatSignature)return;chatSignature=signature;
  const events=$('chat-events'),atBottom=events.scrollHeight-events.scrollTop-events.clientHeight<60;const oldScroll=events.scrollTop;events.replaceChildren();
  if(!data){events.append(node('p',target.runId?'This station has no automatic agent visit. Messages and approval are in the run history.':'No run at this station yet.','hint'));}
  else if(!data.recorded){events.append(node('p','No complete agent chat was recorded for this older visit. You see the saved results; the job output remains available.','hint'));if(data.step.result)events.append(node('article',readable(JSON.stringify(data.step.result)),'chat-message'));const b=node('button','Open saved job output');b.type='button';b.onclick=async()=>{try{hooks.showReader('Job output · '+label(target.stage),await hooks.api('/steps/'+target.stepId+'/log',undefined,true));}catch(e){$('chat-error').textContent=e.message;}};events.append(b);}
  else for(const event of data.events){if(event.role==='tool_call'||event.role==='tool'){const d=node('details','','chat-tool');d.append(node('summary',event.title),node('pre',readable(event.text)));events.append(d);}else{const a=node('article','','chat-message '+event.role);a.append(node('b',event.title),node('p',readable(event.text)));events.append(a);}}
  if(data?.step.state==='running')events.append(node('p','The agent is working. New messages appear automatically.','hint'));
  events.scrollTop=atBottom?events.scrollHeight:oldScroll;
 }catch(e){if(chat===target)$('chat-error').textContent=e.message;}finally{polling=false;}
}
export function focusRun(id) {
 const {detail,viewMode}=context();
 if (viewMode!=='order' || detail?.run.id!==id) return;
 const request=pending();
 if (request && detail.experiment) return hooks.focusExperimentGate();
 if (request) return openProcessChat(request.station,true);
 $('run-details').open=['completed','stopped'].includes(detail.run.state);
}

export async function openProcessChat(stage,human=false,visitId=null){
 if($('process-menu').open)$('process-menu').close();
 const {detail}=context(),request=detail?.run.human_request;
 const steps=detail?.steps.filter(s=>s.stage===stage)||[];
 const step=human&&request?.step_id?detail.steps.find(s=>s.id===request.step_id):steps.find(s=>s.id===visitId)||steps.at(-1);
 chat={openId:++chatSequence,runId:detail?.run.id,stage,stepId:step?.id,human,approvalDigest:detail?.run.approval_digest,sha:detail?.run.sha,followLatest:!visitId};$('chat-files-list').replaceChildren();$('chat-feedback').value='';$('chat-revision-comment').hidden=true;$('chat-revise-menu').hidden=true;$('chat-revise-options').setAttribute('aria-expanded','false');$('visit-technical').open=false;$('chat-evidence').open=!!step&&!human;chatSignature='';
 $('chat-title').textContent=label(stage);$('chat-mode').textContent=human?'HUMAN NEEDED · CLARIFY TOGETHER':'VIEW PROCESS · READ ONLY';$('chat-error').textContent='';$('chat-answer').value=answerDrafts.get(answerKey(chat))||'';
 answerFiles.show(answerKey(chat));revisionFiles.show(answerKey(chat));
 renderQuestions(request?.station===stage?request:null,human);
 $('process-chat').querySelector('.tool-history')?.remove();
 toolHistory($('chat-request').parentElement,detail?.run.tool_events,stage);
 const historyBox=$('process-chat').querySelector('.tool-history');
 if(historyBox)$('chat-request').after(historyBox);
 $('process-chat').toggleAttribute('data-records',detail?.run.configuration?.flow?.storage==='records');
 $('chat-context').textContent=detail?'Your order: '+detail.run.task:'Connect your project and start a run.';
 const history=$('chat-history');history.replaceChildren();
 for(const m of detail?.run.messages.filter(m=>m.station===stage||m.role==='user')||[]){const e=node('article','','chat-message');e.append(node('b',m.role==='user'?'You':label(m.station)),node('p',m.text));history.append(e);}
 if(detail?.run.feedback&&!detail.run.messages.some(m=>m.role==='user'&&m.text===detail.run.feedback)){const e=node('article','','chat-message user');e.append(node('b','Latest saved feedback'),node('p',detail.run.feedback));history.append(e);}
 $('chat-earlier').hidden=!history.children.length;
 const links=$('chat-plan-links');links.replaceChildren();if(detail?.run.spec_path&&!request?.draft_offer)for(const [file,title] of (detail.run.artifact_store?(detail.run.plan_snapshot?.files||[]).map(file=>[file,file]):[['proposal.md','Open plan'],['tasks.md','Open tasks'],['specs/feature/spec.md','Open scenarios']])){const b=node('button',title,'quiet');b.type='button';b.dataset.path=detail.run.spec_path+'/'+file;b.onclick=async()=>{try{await openReviewFile(chat,b.dataset.path,title);}catch(e){$('chat-error').textContent=e.message;}};links.append(b);}
 $('chat-events').replaceChildren(node('p','Loading history …','hint'));$('process-chat').showModal();updateProcessUi();
 if (human && request?.kind==='questions' && !$('chat-answer-form').hidden) $('chat-answer').focus();
 await loadSession();
}
async function loadConfig(){
 const id=editorConfig,generation=++editorGeneration;
 $('factory-edit-content').disabled=true;$('factory-save').disabled=true;
 try{const data=await hooks.api(id);if(generation!==editorGeneration)return;draft=data;configDrafts.set(id,{saved:data,content:data.content});$('factory-edit-content').value=data.content;$('factory-edit-result').textContent=data.legacy_content?'Git process loaded. Earlier Hub settings are available as a draft and no longer apply automatically.':'Process file loaded from Git.';$('factory-legacy').hidden=!data.legacy_content;}
 finally{if(generation===editorGeneration){$('factory-edit-content').disabled=!draft;$('factory-save').disabled=!draft;}}
}
export async function openFactoryEditor(stage){
 const factory=context().factory;if(!factory)return;
 editorGeneration++;editorConfig=configHref(factory);const cached=configDrafts.get(editorConfig);draft=cached?.saved||null;$('factory-legacy').hidden=!draft?.legacy_content;
 $('factory-edit-content').value=cached?.content||'';$('factory-edit-result').textContent='';$('factory-reload').dataset.confirm='';
 $('factory-edit-content').disabled=!draft;$('factory-save').disabled=!draft;
 if($('process-menu').open)$('process-menu').close();$('factory-edit-title').textContent=factory.name+' · '+label(stage);$('factory-edit-error').textContent='';$('factory-editor').showModal();
 try{if(!draft)await loadConfig();const area=$('factory-edit-content');const start=area.value.indexOf('\n  '+stage+':');if(start>=0){area.focus();area.setSelectionRange(start+1,start+stage.length+4);area.scrollTop=area.value.slice(0,start).split('\n').length*20-60;}}catch(e){$('factory-edit-error').textContent=e.message;}
}
export function initProcessUi(value){
 hooks=value;
 $('factory-legacy').onclick=()=>{if(!draft?.legacy_content)return;$('factory-edit-content').value=draft.legacy_content;$('factory-edit-result').textContent='Earlier Hub settings loaded as a draft. Review and approve the Git file change before applying it.';};
 $('chat-coach').onclick=()=>{if(chat)openCoach(chat.stage);};
 $('retry-order').onclick=retryOrder;$('process-retry').onclick=retryOrder;
 $('run-notice-open').onclick=()=>{const status=runStatus(context().detail);if(status?.source)openProcessChat(status.source,false);};
 document.querySelector('#human-attention .human-symbol').innerHTML=humanIcon;
 $('attention-open').onclick=()=>openProcessChat(pending().station,true);
 $('process-human').onclick=()=>{
  if(!context().detail?.experiment)return openProcessChat(menuStage,true);
  $('process-menu').close();
  hooks.focusExperimentGate();
 };
 $('process-view').onclick=()=>openProcessChat(menuStage,false,pinnedVisit());$('process-coach').onclick=()=>openCoach(menuStage);
 $('chat-approve').onclick=()=>approvePlan('approve');$('chat-revise').onclick=()=>approvePlan('revise');
 window.addEventListener('review-draft-change',renderReviewDrafts);
 $('chat-revise-options').onclick=()=>{const menu=$('chat-revise-menu');menu.hidden=!menu.hidden;$('chat-revise-options').setAttribute('aria-expanded',String(!menu.hidden));};
 $('chat-revise-now').onclick=()=>approvePlan('revise');$('chat-revise-with-comment').onclick=showRevisionComment;
 $('chat-revise-send').onclick=()=>approvePlan('revise');$('chat-revise-cancel').onclick=()=>{$('chat-revision-comment').hidden=true;$('chat-revise').focus();};
 document.addEventListener('click',e=>{if(!e.target.closest('.revision-control')){$('chat-revise-menu').hidden=true;$('chat-revise-options').setAttribute('aria-expanded','false');}});
 $('process-chat').addEventListener('cancel',e=>{if(!$('chat-revise-menu').hidden){e.preventDefault();$('chat-revise-menu').hidden=true;$('chat-revise-options').setAttribute('aria-expanded','false');$('chat-revise-options').focus();}});
 $('process-chat').addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('chat-revise-menu').hidden){e.preventDefault();e.stopPropagation();$('chat-revise-menu').hidden=true;$('chat-revise-options').setAttribute('aria-expanded','false');$('chat-revise-options').focus();}});
 $('process-stop').onclick=()=>processAction('stop');
 $('chat-visit-select').onchange=async e=>{if(!chat)return;chat={...chat,stepId:e.target.value,followLatest:false};chatSignature='';$('chat-events').replaceChildren(node('p','Loading history …','hint'));renderVisit();await loadSession();};
 $('chat-result').onclick=()=>{const visit=selectedVisit();if(visit?.result)hooks.showReader('Station output · '+label(chat.stage),JSON.stringify(visit.result,null,2));};
 $('chat-log').onclick=()=>readArtifact('Job output','/steps/'+chat.stepId+'/log');
 $('chat-diff').onclick=()=>readArtifact('Changes of the entire run','/runs/'+chat.runId+'/diff');
 $('chat-files').onclick=loadFiles;
 $('process-chat').addEventListener('close',()=>{if(chat?.human)answerDrafts.set(answerKey(chat),$('chat-answer').value);chat=null;});
 $('factory-edit-content').addEventListener('input',()=>{$('factory-reload').dataset.confirm='';if(draft)configDrafts.set(editorConfig,{saved:draft,content:$('factory-edit-content').value});});
 $('chat-answer-form').onsubmit=e=>{e.preventDefault();return sendAnswer({action:'reply',feedback:$('chat-answer').value});};
 $('factory-edit-form').onsubmit=async e=>{e.preventDefault();const id=editorConfig,generation=editorGeneration;$('factory-save').disabled=true;$('factory-edit-error').textContent='';try{if(!draft)throw new Error('Load the saved configuration first.');const content=$('factory-edit-content').value;const saved=await hooks.api(id,{content,revision:draft.revision});configDrafts.set(id,{saved,content:generation===editorGeneration?$('factory-edit-content').value:content});if(generation===editorGeneration){draft=saved;$('factory-edit-result').textContent='Saved for new attempts in this factory. Existing orders stay unchanged.';}await hooks.refresh();}catch(error){if(generation===editorGeneration)$('factory-edit-error').textContent=error.message;}finally{if(generation===editorGeneration)$('factory-save').disabled=false;}};
 $('factory-reload').onclick=async()=>{if(draft&&$('factory-edit-content').value!==draft.content){$('factory-edit-error').textContent='Your draft contains changes. Copy it first if you want to keep it. Click once more to load the saved version.';if($('factory-reload').dataset.confirm!=='true'){$('factory-reload').dataset.confirm='true';return;}}try{await loadConfig();$('factory-edit-error').textContent='';$('factory-reload').dataset.confirm='';}catch(e){$('factory-edit-error').textContent=e.message;}};
 setInterval(()=>document.querySelectorAll('[role="timer"][data-until]').forEach(updateCountdown),1000);
 setInterval(loadSession,2500);
}
