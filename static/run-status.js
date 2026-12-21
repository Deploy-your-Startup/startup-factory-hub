// Shared semantics for the hall, station list and process dialogs.
export const stationLabels={pending:'Not visited yet',previous:'Visited in the previous round only',queued:'Queued',running:'Working',waiting:'Human needed',passed:'Done',findings:'Finding · Rework needed',failed:'Failed',stopped:'Run stopped'};
export function stoppedAt(detail){
 const run=detail?.run;
 if(run?.state!=='stopped')return null;
 if(!['stop','feedback'].includes(run.stage))return run.stage;
 // Older runs visited a notification job after the actual work.
 const work=detail.steps.filter(step=>!['stop','feedback'].includes(step.stage)).at(-1);
 const decision=run.messages?.filter(m=>(run.configuration?.flow?.stations?.[m.station]?.role||m.station)==='approval'&&m.digest).at(-1);
 if(decision?.text?.startsWith('Plan rejected')&&(!work||decision.time>=work.created))return decision.station;
 return work?.stage||run.stage;
}
export function stationStatus(key,detail){
 const run=detail?.run,latest=detail?.steps.filter(s=>s.stage===key).at(-1);
 if(run?.state==='budget_paused'&&run.stage===key)return 'waiting';
 if(run?.human_request?.station===key)return 'waiting';
 if(key===stoppedAt(detail))return 'stopped';
 if(run?.stage===key&&['queued','running'].includes(run.state))return run.state;
 const graph=run?.configuration?.flow,stations=graph?.stations;
 const role=id=>stations?.[id]?.role||id;
 if(role(key)==='approval'&&run?.approved_sha&&!latest)return 'passed';
 // Only current-round evidence can light up the workpiece after a repair.
 const buildEvidence=graph?.engine?stations?.[key]?.requires_approval:
  ['implement','frontend','verify','review','second_review','check'].includes(role(key));
 if(latest&&buildEvidence&&
    detail.steps.lastIndexOf(latest)<detail.steps.findLastIndex(step=>role(step.stage)==='rework'))return 'previous';
 if(latest?.state==='failed'||latest?.result?.status==='failed')return 'failed';
 if(latest?.result?.status==='revise')return 'findings';
 if(latest?.result?.status==='reject')return 'stopped';
 if(latest?.state==='completed')return 'passed';
 return latest?.state==='running'?'running':'pending';
}
export function releasePending(run) {
 const flow=run?.configuration?.flow;
 return !run?.release_decision && Boolean(flow?.routing || flow?.release_check || run?.workflow_route);
}
// A source handed to another line has finished its work. Keep it in the
// history, without suggesting its result is available for publication.
export function releaseStatus(run) {
 if(run.state!=='completed')return null;
 if(releasePending(run))return ['running','Delivery check running'];
 const decision=run.release_decision;
 if(decision?.target==='integration')return ['passed','Handed over to the integration line'];
 if(decision?.target==='stop')return ['interrupted',decision.selection_required?'Manual selection required':'Delivery stopped'];
 return null;
}
export function runStatus(detail){
 const run=detail?.run;if(!run)return null;
 const steps=detail.steps||[],request=run.human_request;
 const label=stage=>run.configuration.flow.stations[stage]?.label||stage;
 const lastWork=steps.filter(s=>!['stop','feedback'].includes(s.stage)).at(-1);
 const issue=lastWork&&(['revise','failed'].includes(lastWork.result?.status)||lastWork.state==='failed')?lastWork:null;
 const base={tone:'neutral',title:'',message:'',next:'',source:null,reason:'',finding:''};
 if(run.state==='budget_paused')return {...base,tone:'waiting',title:'Budget pause · '+label(run.stage),message:'Your work is kept. Raise the limits that were reached or end the run.',source:run.stage};
 if(request)return {...base,tone:'waiting',title:'HUMAN needed · '+label(request.station),message:request.kind==='approval'?'Implementation is waiting for your plan approval.':request.kind==='decision'?request.summary:'The factory is waiting for your answer.',next:'Open the decision to see context and history.',source:request.station};
 if(run.state==='stopped'){
  const location=stoppedAt(detail);
  if(run.failure){
   const replay=run.failure.redeliveries?' Windmill delivered the same job again.':'';
   return {...base,tone:'stopped',title:'Run stopped · '+label(location),message:'This run does not continue automatically.'+replay,reason:run.error,source:location,next:run.failure.next};
  }
  const stop=steps.filter(s=>s.stage==='stop').at(-1);
  return {...base,tone:'stopped',title:'Run stopped · '+label(location),message:'This run is not waiting for a chat answer and does not continue automatically.',reason:run.error||stop?.result?.summary||run.previous?.summary||'The run was ended.',finding:issue?.stage===location&&issue.result?.summary!==run.error?issue.result?.summary||'':'',source:location,next:issue?'“Try again” starts the same order from planning. The retry counters start over. The automatic limit applies to this attempt too. Resolve existing blockers or missing write permissions in the factory chat first.':'“Try again” starts the same order from planning. Earlier attempts are kept.'};
 }
 if(run.state==='running'&&run.activity){
  const {phase,model,until,resumed,reason}=run.activity;
  const retry=phase==='retry',queued=retry&&until<=Date.now()/1000;
  const title=queued?'Continuation queued':retry?(reason==='capacity'?'Model at capacity':'Model response timed out'):phase==='model'?'Waiting for model':'Factory working';
  const message=retry?'Progress saved. Windmill will continue with '+model+'.':model+(resumed?' · Continuing from saved progress.':'');
  return {...base,tone:'running',title:title+' · '+label(run.stage),message,until:queued?null:until,countdown:retry?'Retry in':'Response limit in',source:run.stage,next:'No answer from you is needed.'};
 }
 if(['queued','running'].includes(run.state))return {...base,tone:'running',title:(run.state==='queued'?'Next step queued · ':'Factory working · ')+label(run.stage),message:'No answer from you is needed right now.',next:issue?'The factory continues working on the finding automatically. Only “HUMAN needed” requires an answer.':'New results appear automatically.',finding:issue?.result?.summary||'',source:run.stage};
 if(run.state==='completed'&&run.release_decision?.target==='integration')return {...base,tone:'waiting',title:'Run completed · Integration planned',message:run.release_decision.summary,source:run.stage};
 if(run.state==='completed'&&run.release_decision?.target==='stop')return {...base,tone:'stopped',title:'Run completed · Delivery stopped',message:run.release_decision.summary,source:run.stage};
 if(run.state==='completed'&&(run.configuration?.flow?.publish?.mode||'none')==='none')return {...base,tone:'passed',title:'Run completed',message:'The feedback is available in the run.',next:'No delivery is planned for this line.',source:run.stage};
 if(run.state==='completed'&&releasePending(run))return {...base,tone:'waiting',title:'Delivery check running',message:'The factory is checking the next step before delivery.',source:run.stage};
 if(run.state==='completed'&&run.configuration?.flow?.publish?.ci){
  if(run.publish_error)return {...base,tone:'failed',title:'Publication needs attention',message:run.publish_error,source:run.stage};
  if(!run.github_ci?.finished)return {...base,tone:'waiting',title:'Waiting for GitHub CI',message:'Checking the published revision.',source:run.stage};
 }
 if(run.state==='completed')return {...base,tone:'passed',title:'Run completed · Result ready',message:'No agent is working anymore. You can review the results.',next:run.publish_error||(run.pr_url?'You can open the pull request from the result.':run.configuration?.flow?.publish?.mode==='local'?'The result branch stays local.':run.published?'The result branch was pushed.':'The result branch can be pushed after your review.'),source:run.stage};
 if(run.state==='needs_input')return {...base,tone:'waiting',title:'Run waiting · Review feedback',message:'No specific question was saved.',next:'Check the latest feedback and the job output.',source:run.stage};
 return base;
}

// A process reports its own visit/decision, independently of the overall order.
export function processStatus(stage,detail,stepId=null){
 const run=detail?.run;
 const base={tone:'neutral',title:'Not visited yet',message:'No visit has been recorded for this process yet.',next:'',source:stage,reason:'',finding:''};
 if(run?.activity&&stage===run.stage&&(!stepId||run.step===stepId))return runStatus(detail);
 if(run?.state==='budget_paused'&&stage===run.stage)return runStatus(detail);
 if(!run)return {...base,title:'No order yet',message:'There is no run for this process yet.'};
 const visits=detail.steps.filter(s=>s.stage===stage),visit=stepId?visits.find(s=>s.id===stepId):visits.at(-1),request=run.human_request;
 if(request?.station===stage&&(!stepId||request.kind==='approval'||request.step_id===stepId))return {...base,tone:'waiting',title:(request.kind==='approval'?'Approval needed':'Answer needed'),message:request.kind==='approval'?(request.summary||'This plan is waiting for your approval.'):(request.questions||[]).map(q=>typeof q==='string'?q:q.question).join('\n')||request.summary,next:'Open the decision from the status card in the process menu.'};
 if(stage===stoppedAt(detail)&&(!stepId||(run.failure&&visit===visits.at(-1)))){
  const status=runStatus(detail);
  if(run.failure)return {...status,title:"Stopped here"};
  return {...base,tone:'stopped',title:'Stopped here',message:status.reason,finding:status.finding};
 }
 if(!stepId&&(run.configuration?.flow?.stations?.[stage]?.role||stage)==='approval'){
  const decision=run.messages?.filter(m=>m.station===stage&&m.digest).at(-1);
  if(decision){const approved=decision.text==='Plan approved.';return {...base,tone:approved?'passed':'neutral',title:(approved?'Approved':decision.text.startsWith('Plan rejected')?'Rejected':'Revision requested'),message:decision.text};}
  if(run.approved_sha)return {...base,tone:'passed',title:'Approved',message:'The plan was approved.'};
  return {...base,message:'No plan approval has been requested for this attempt yet.'};
 }
 if(!visit){if(run.stage===stage&&['queued','running'].includes(run.state))return {...base,tone:'running',title:(run.state==='queued'?'Queued':'Working'),message:run.state==='queued'?'This process is waiting for its next job.':'This process is running.'};return base;}
 if(!stepId&&stationStatus(stage,detail)==='previous')return {...base,title:'Previous round',message:'There is no result for the new round yet. Earlier visits are in the history.'};
 const prefix='Visit '+(visits.indexOf(visit)+1)+(visit.redeliveries?' · Delivered again':'')+' · ';
 if(visit.state==='cancelled')return {...base,tone:'stopped',title:prefix+'Cancelled',message:visit.result?.summary||'This visit was cancelled.'};
 if(['queued','running'].includes(visit.state))return {...base,tone:'running',title:prefix+(visit.state==='queued'?'Queued':'Working'),message:visit.state==='queued'?'This visit is waiting to run.':'New output appears in the history.'};
 const status=visit.result?.status;
 if(status==='questions'){const answered=run.messages?.some(m=>m.role==='user'&&m.question_id===visit.id);return {...base,title:prefix+(answered?'Question answered':'Question documented'),message:visit.result.summary||'This visit created a question.',next:'This historical visit is not waiting for a new answer.'};}
 const failed=visit.state==='failed'||['failed','reject'].includes(status),findings=status==='revise';
 return {...base,tone:failed?'stopped':findings?'findings':'passed',title:prefix+(failed?'Failed':findings?'Findings · Rework needed':'Completed'),message:visit.result?.summary||'This visit is completed.',next:findings?'The findings belong to this visit. Open the history for details.':''};
}
