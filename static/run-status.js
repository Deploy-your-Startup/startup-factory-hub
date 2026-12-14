// Shared semantics for the hall, station list and process dialogs.
export const stationLabels={pending:'Noch nicht besucht',previous:'Nur in der vorigen Runde besucht',queued:'In Warteschlange',running:'Arbeitet',waiting:'Mensch benötigt',passed:'Erledigt',findings:'Befund · Nacharbeit nötig',failed:'Fehlgeschlagen',stopped:'Lauf gestoppt'};
export function stoppedAt(detail){
 const run=detail?.run;
 if(run?.state!=='stopped')return null;
 if(!['stop','feedback'].includes(run.stage))return run.stage;
 // Older runs visited a notification job after the actual work.
 const work=detail.steps.filter(step=>!['stop','feedback'].includes(step.stage)).at(-1);
 const decision=run.messages?.filter(m=>(run.configuration?.flow?.stations?.[m.station]?.role||m.station)==='approval'&&m.digest).at(-1);
 if(decision?.text?.startsWith('Plan abgelehnt')&&(!work||decision.time>=work.created))return decision.station;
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
 if(releasePending(run))return ['running','Auslieferungsprüfung läuft'];
 const decision=run.release_decision;
 if(decision?.target==='integration')return ['passed','An Integrationslinie übergeben'];
 if(decision?.target==='stop')return ['interrupted',decision.selection_required?'Manuelle Auswahl erforderlich':'Auslieferung gestoppt'];
 return null;
}
export function runStatus(detail){
 const run=detail?.run;if(!run)return null;
 const steps=detail.steps||[],request=run.human_request;
 const label=stage=>run.configuration.flow.stations[stage]?.label||stage;
 const lastWork=steps.filter(s=>!['stop','feedback'].includes(s.stage)).at(-1);
 const issue=lastWork&&(['revise','failed'].includes(lastWork.result?.status)||lastWork.state==='failed')?lastWork:null;
 const base={tone:'neutral',title:'',message:'',next:'',source:null,reason:'',finding:''};
 if(run.state==='budget_paused')return {...base,tone:'waiting',title:'Budgetpause · '+label(run.stage),message:'Dein Arbeitsstand bleibt erhalten. Erhöhe die erreichten Limits oder beende den Lauf.',source:run.stage};
 if(request)return {...base,tone:'waiting',title:'HUMAN benötigt · '+label(request.station),message:request.kind==='approval'?'Die Umsetzung wartet auf deine Planfreigabe.':request.kind==='decision'?request.summary:'Die Fabrik wartet auf deine Antwort.',next:'Öffne die Entscheidung, um Kontext und Verlauf zu sehen.',source:request.station};
 if(run.state==='stopped'){
  const location=stoppedAt(detail);
  if(run.failure){
   const replay=run.failure.redeliveries?' Windmill hat denselben Job erneut zugestellt.':'';
   return {...base,tone:'stopped',title:'Lauf gestoppt · '+label(location),message:'Dieser Lauf setzt sich nicht automatisch fort.'+replay,reason:run.error,source:location,next:run.failure.next};
  }
  const stop=steps.filter(s=>s.stage==='stop').at(-1);
  return {...base,tone:'stopped',title:'Lauf gestoppt · '+label(location),message:'Dieser Lauf wartet auf keine Chatantwort und setzt sich nicht automatisch fort.',reason:run.error||stop?.result?.summary||run.previous?.summary||'Der Lauf wurde beendet.',finding:issue?.stage===location&&issue.result?.summary!==run.error?issue.result?.summary||'':'',source:location,next:issue?'Mit „Erneut versuchen“ startest du denselben Auftrag ab der Planung. Die Wiederholungszähler beginnen neu. Das automatische Limit gilt auch für diesen Versuch. Bestehende Blocker oder fehlende Schreibrechte solltest du vorher im Fabrik-Chat klären.':'Mit „Erneut versuchen“ startest du denselben Auftrag ab der Planung. Die bisherigen Versuche bleiben erhalten.'};
 }
 if(['queued','running'].includes(run.state))return {...base,tone:'running',title:(run.state==='queued'?'Nächster Schritt in Warteschlange · ':'Fabrik arbeitet · ')+label(run.stage),message:'Aktuell ist keine Antwort von dir nötig.',next:issue?'Die Fabrik bearbeitet den Befund automatisch weiter. Erst „HUMAN benötigt“ verlangt eine Antwort.':'Neue Ergebnisse erscheinen automatisch.',finding:issue?.result?.summary||'',source:run.stage};
 if(run.state==='completed'&&run.release_decision?.target==='integration')return {...base,tone:'waiting',title:'Lauf abgeschlossen · Integration vorgesehen',message:run.release_decision.summary,source:run.stage};
 if(run.state==='completed'&&run.release_decision?.target==='stop')return {...base,tone:'stopped',title:'Lauf abgeschlossen · Auslieferung gestoppt',message:run.release_decision.summary,source:run.stage};
 if(run.state==='completed'&&(run.configuration?.flow?.publish?.mode||'none')==='none')return {...base,tone:'passed',title:'Lauf abgeschlossen',message:'Die Rückmeldung liegt im Lauf bereit.',next:'Für diese Linie ist keine Auslieferung vorgesehen.',source:run.stage};
 if(run.state==='completed'&&releasePending(run))return {...base,tone:'waiting',title:'Auslieferungsprüfung läuft',message:'Die Fabrik prüft den nächsten Schritt vor der Auslieferung.',source:run.stage};
 if(run.state==='completed')return {...base,tone:'passed',title:'Lauf abgeschlossen · Ergebnis bereit',message:'Kein Agent arbeitet mehr. Du kannst die Ergebnisse prüfen.',next:run.publish_error||(run.pr_url?'Den Pull Request kannst du am Ergebnis öffnen.':run.configuration?.flow?.publish?.mode==='local'?'Der Ergebnisbranch bleibt lokal.':run.published?'Der Ergebnisbranch wurde übertragen.':'Der Ergebnisbranch kann nach deiner Prüfung übertragen werden.'),source:run.stage};
 if(run.state==='needs_input')return {...base,tone:'waiting',title:'Lauf wartet · Rückmeldung prüfen',message:'Es wurde keine konkrete Rückfrage gespeichert.',next:'Prüfe die letzte Rückmeldung und die Jobausgabe.',source:run.stage};
 return base;
}

// A process reports its own visit/decision, independently of the overall order.
export function processStatus(stage,detail,stepId=null){
 const run=detail?.run;
 const base={tone:'neutral',title:'Noch nicht besucht',message:'Für diesen Prozess wurde noch kein Besuch aufgezeichnet.',next:'',source:stage,reason:'',finding:''};
 if(run?.state==='budget_paused'&&stage===run.stage)return runStatus(detail);
 if(!run)return {...base,title:'Noch kein Auftrag',message:'Für diesen Prozess gibt es noch keinen Lauf.'};
 const visits=detail.steps.filter(s=>s.stage===stage),visit=stepId?visits.find(s=>s.id===stepId):visits.at(-1),request=run.human_request;
 if(request?.station===stage&&(!stepId||request.kind==='approval'||request.step_id===stepId))return {...base,tone:'waiting',title:(request.kind==='approval'?'Freigabe nötig':'Antwort nötig'),message:request.kind==='approval'?(request.summary||'Dieser Plan wartet auf deine Freigabe.'):(request.questions||[]).map(q=>typeof q==='string'?q:q.question).join('\n')||request.summary,next:'Öffne die Entscheidung über die Statuskarte im Prozessmenü.'};
 if(stage===stoppedAt(detail)&&(!stepId||(run.failure&&visit===visits.at(-1)))){
  const status=runStatus(detail);
  if(run.failure)return {...status,title:"Hier gestoppt"};
  return {...base,tone:'stopped',title:'Hier gestoppt',message:status.reason,finding:status.finding};
 }
 if(!stepId&&(run.configuration?.flow?.stations?.[stage]?.role||stage)==='approval'){
  const decision=run.messages?.filter(m=>m.station===stage&&m.digest).at(-1);
  if(decision){const approved=decision.text==='Plan freigegeben.';return {...base,tone:approved?'passed':'neutral',title:(approved?'Freigegeben':decision.text.startsWith('Plan abgelehnt')?'Abgelehnt':'Überarbeitung angefordert'),message:decision.text};}
  if(run.approved_sha)return {...base,tone:'passed',title:'Freigegeben',message:'Der Plan wurde freigegeben.'};
  return {...base,message:'Für diesen Versuch wurde noch keine Planfreigabe angefordert.'};
 }
 if(!visit){if(run.stage===stage&&['queued','running'].includes(run.state))return {...base,tone:'running',title:(run.state==='queued'?'In Warteschlange':'Arbeitet'),message:run.state==='queued'?'Dieser Prozess wartet auf seinen nächsten Job.':'Dieser Prozess wird ausgeführt.'};return base;}
 if(!stepId&&stationStatus(stage,detail)==='previous')return {...base,title:'Vorige Runde',message:'Für die neue Runde liegt noch kein Ergebnis vor. Die bisherigen Besuche findest du im Verlauf.'};
 const prefix='Besuch '+(visits.indexOf(visit)+1)+(visit.redeliveries?' · Erneut zugestellt':'')+' · ';
 if(visit.state==='cancelled')return {...base,tone:'stopped',title:prefix+'Abgebrochen',message:visit.result?.summary||'Dieser Besuch wurde abgebrochen.'};
 if(['queued','running'].includes(visit.state))return {...base,tone:'running',title:prefix+(visit.state==='queued'?'In Warteschlange':'Arbeitet'),message:visit.state==='queued'?'Dieser Besuch wartet auf die Ausführung.':'Neue Ausgaben erscheinen im Verlauf.'};
 const status=visit.result?.status;
 if(status==='questions'){const answered=run.messages?.some(m=>m.role==='user'&&m.question_id===visit.id);return {...base,title:prefix+(answered?'Rückfrage beantwortet':'Rückfrage dokumentiert'),message:visit.result.summary||'Dieser Besuch hat eine Rückfrage erstellt.',next:'Dieser historische Besuch wartet auf keine neue Antwort.'};}
 const failed=visit.state==='failed'||['failed','reject'].includes(status),findings=status==='revise';
 return {...base,tone:failed?'stopped':findings?'findings':'passed',title:prefix+(failed?'Fehlgeschlagen':findings?'Befunde · Nacharbeit nötig':'Abgeschlossen'),message:visit.result?.summary||'Dieser Besuch ist abgeschlossen.',next:findings?'Die Befunde gehören zu diesem Besuch. Öffne den Verlauf für die Einzelheiten.':''};
}
