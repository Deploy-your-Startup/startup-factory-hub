import {releaseStatus} from './run-status.js';
import {navigateMonitoring,navigatePlot,navigateHome} from './board-navigation.js';
import {activeDestination} from './home-ui.js';
import {checkIdea, prepareIdeaOrder} from './idea-handoff.js';
const $=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;};
let hooks,navSignature='',scopeSignature='',editing=null,initial=false,monitoring=false,monitorBusy=false,lastReport=0,reportGeneration=0;
let deletingChat=null,deleteBusy=false;
const states={budget_paused:'Budgetfreigabe nötig',queued:'Wartet',running:'Arbeitet',needs_input:'Antwort nötig',awaiting_approval:'Freigabe nötig',completed:'Ergebnis bereit',stopped:'Gestoppt'};
const stateLabel=run=>releaseStatus(run)?.[1]||states[run.state]||run.state;
const wide=()=>matchMedia('(min-width:1400px)').matches;
function drawer(open){const d=$('workspace-drawer');if(open&&!d.open){wide()?d.show():d.showModal();document.body.classList.add('drawer-open');}else if(!open){if(d.open)d.close();document.body.classList.remove('drawer-open');}$('drawer-toggle').setAttribute('aria-expanded',String(d.open));}
function closeMobile(){if(!wide())drawer(false);}
function factoryView(mode='order'){$('factory-runs').hidden=mode!=='runs';$('portfolio-line').hidden=mode!=='portfolio';for(const id of ['configuration-back','monitor-back'])$(id).textContent=mode==='home'?'← Factory Hub':'Zur Fabrik →';$('home-page').hidden=mode!=='home';$('drawer-home').setAttribute('aria-current',mode==='home'?'page':'false');if(mode==='home')drawer(false);$('configuration-page').hidden=true;monitoring=false;$('drawer-monitoring').removeAttribute('aria-current');reportGeneration++;$('monitoring-page').hidden=true;$('factory-page').hidden=!['order','experiment'].includes(mode);$('factory-designer').hidden=mode!=='design';}
export function showFactoryView(mode){factoryView(mode);}
export function showConfigurationView(){$('portfolio-line').hidden=true;$('home-page').hidden=true;$('factory-runs').hidden=true;$('drawer-home').removeAttribute('aria-current');monitoring=false;reportGeneration++;$('drawer-monitoring').removeAttribute('aria-current');$('monitoring-page').hidden=true;$('factory-page').hidden=true;$('factory-designer').hidden=true;$('configuration-page').hidden=false;drawer(false);}
function rememberDisclosure(details,key,initial=false){details.dataset.collapseKey=key;details.open=sessionStorage.getItem('factory-drawer:'+key)===null?initial:sessionStorage.getItem('factory-drawer:'+key)==='true';details.addEventListener('click',event=>{if(event.target.closest('summary')?.parentElement!==details)return;event.preventDefault();details.open=!details.open;sessionStorage.setItem('factory-drawer:'+key,String(details.open));});details.ontoggle=()=>{if(details.isConnected)sessionStorage.setItem('factory-drawer:'+key,String(details.open));};}
function actionButton(label,fn,cls){const b=node('button',label,cls);b.type='button';b.onclick=fn;return b;}
export function updateWorkspace(){
 const {state,activeFactoryId,activeId}=hooks.getContext();if(!state)return;
 if(!initial){initial=true;if(wide()&&hooks.getContext().viewMode==='order')drawer(true);}
 const factory=state.factories.find(f=>f.id===activeFactoryId);
 $('factory-heading').textContent=factory?.name||'Deine nächste Fabrik.';
 $('current-factory').textContent=factory?.name||'Keine Fabrik ausgewählt';
 const signature=JSON.stringify([state.factories.map(f=>[f.id,f.name,f.project_id,activeDestination(f.id)]),state.runs.map(r=>[r.id,r.factory_id,r.order_id,r.task,r.state,stateLabel(r),r.created]),state.chats||[],activeFactoryId,activeId,hooks.getContext().viewMode]);
 if(signature!==navSignature){navSignature=signature;const list=$('factory-list'),scroll=$('workspace-drawer').scrollTop;for(const d of list.querySelectorAll('details[data-collapse-key]'))sessionStorage.setItem('factory-drawer:'+d.dataset.collapseKey,String(d.open));list.replaceChildren();
  if(!state.factories.length)list.append(node('p','Lege deine erste Fabrik an.','hint'));
  for(const f of state.factories){
   const group=node('section','','drawer-factory'), target=activeDestination(f.id);
   const edit=async()=>{drawer(false);await hooks.openDesigner(f.id);};
   const row=node('div','','drawer-factory-links');
   const button=target?.href?node('a',f.name,'factory-link'):actionButton(f.name,target?async()=>{drawer(false);await hooks.selectRun(target.run);}:edit,'factory-link');
   if(target?.href){button.href=target.href;button.onclick=()=>drawer(false);if(target.overview)button.dataset.runsLink='';}
   button.setAttribute('aria-label',f.name+(target?.empty?' · Produktionslinien ansehen':target?.overview?' · Läufe ansehen':target?' · Aktuellen Lauf öffnen':' · Fabrik bearbeiten'));
   button.dataset.factoryId=f.id;
   const current=target?.run===activeId || hooks.getContext().viewMode==='design' || (target?.overview && hooks.getContext().viewMode==='runs');
   button.setAttribute('aria-current',f.id===activeFactoryId&&current?'page':'false');
   row.append(button);
   if(target){const gear=actionButton('⚙',edit,'drawer-edit-factory');gear.setAttribute('aria-label',f.name+' · Fabrik bearbeiten');row.append(gear);}
   else button.append(node('span','⚙','factory-gear'));
   group.append(row);
   if(f.id===activeFactoryId){const runs=state.runs.filter(r=>r.factory_id===f.id).sort((a,b)=>a.created-b.created);const orders=new Map();for(const run of runs){const id=run.order_id||run.id;if(!orders.has(id))orders.set(id,[]);orders.get(id).push(run);}
    const orderList=node('details','','drawer-orders');rememberDisclosure(orderList,'orders:'+f.id,true);orderList.append(node('summary',orders.size+' Aufträge','drawer-caption'));group.append(orderList);
    for(const [id,attempts] of [...orders].reverse()){const latest=attempts.at(-1);const order=node('div','','drawer-order');const title=actionButton('',async()=>{await hooks.selectRun(latest.id);closeMobile();},'order-link');title.dataset.orderId=id;title.dataset.runId=latest.id;title.title=latest.task;title.append(node('span',latest.task),node('small',stateLabel(latest)));title.classList.toggle('selected',attempts.some(r=>r.id===activeId));order.append(title);
     if(attempts.length>1){const history=node('details','','drawer-attempts');rememberDisclosure(history,'attempts:'+f.id+':'+id);history.append(node('summary',attempts.length+' Versuche'));for(let i=attempts.length-1;i>=0;i--){const run=attempts[i];const b=actionButton('Versuch '+(i+1)+' · '+stateLabel(run),async()=>{await hooks.selectRun(run.id);});b.dataset.runId=run.id;b.classList.toggle('selected',run.id===activeId);history.append(b);}order.append(history);}
     orderList.append(order);
    }
    const chats=(state.chats||[]).filter(c=>c.factory_id===f.id),history=node('details','','drawer-chats');rememberDisclosure(history,'chats:'+f.id,true);history.append(node('summary','Chats · '+chats.length,'drawer-caption'));
    for(const chat of chats){const b=actionButton('',async()=>{drawer(false);await hooks.openSavedCoach(chat);},'drawer-chat');b.dataset.chatId=chat.id;b.title=chat.title;const status={applied:'Übernommen',proposal:'Vorschlag bereit',invalid:'Vorschlag prüfen',answered:'Antwort bereit'}[chat.status]||'Gespeichert';const process=chat.scope==='factory'?'Fabrik':f.configuration.stations[chat.stage]?.label||chat.stage||'Prozess';b.append(node('span',chat.title),node('small',process+' · '+status),node('time',new Date(chat.updated*1000).toLocaleString('de-DE',{dateStyle:'short',timeStyle:'short'})));const row=node('div','','drawer-chat-row');const remove=actionButton('',()=>{deletingChat=chat;$('delete-chat-title').textContent=chat.title;$('delete-chat-error').textContent='';$('delete-chat-dialog').showModal();},'drawer-chat-delete');remove.title='Chat löschen';remove.setAttribute('aria-label','Chat löschen: '+chat.title);remove.dataset.deleteChatId=chat.id;remove.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7m4-7v7"/></svg>';row.append(b,remove);history.append(row);}
    if(!chats.length)history.append(node('p','Deine Gespräche mit dem Fabrik-Agenten erscheinen hier.','drawer-chat-empty'));group.append(history);
    group.append(actionButton('+ Neuer Auftrag',async()=>{await hooks.selectFactory(f.id,true);closeMobile();$('task').focus();},'drawer-new-order'));
   }list.append(group);
  }
 $('workspace-drawer').scrollTop=scroll;
 }
 const scopes=JSON.stringify(state.factories.map(f=>[f.id,f.name]));if(scopes!==scopeSignature){scopeSignature=scopes;const old=$('monitor-scope').value;$('monitor-scope').replaceChildren(new Option('Alle Fabriken',''),...state.factories.map(f=>new Option(f.name,f.id)));if(state.factories.some(f=>f.id===old))$('monitor-scope').value=old;
 else if(old){clearMonitoring();if(monitoring)loadMonitoring();}}
 if(monitoring&&Date.now()-lastReport>5000&&!monitorBusy)loadMonitoring();
}
function duration(value){if(value===null)return '—';if(value<60)return Math.round(value)+' s';if(value<3600)return (value/60).toLocaleString('de-DE',{maximumFractionDigits:1})+' min';return (value/3600).toLocaleString('de-DE',{maximumFractionDigits:1})+' h';}
function average(m,format=duration){return m.mean===null?'Keine Messung':format(m.mean);}
function card(title,value,note){const e=node('article','','metric-card');e.append(node('span',title),node('strong',value),node('small',note));return e;}
function compareAttempts(pairs){
 const body=$('monitor-attempts');
 const signature=JSON.stringify(pairs);
 if(body.dataset.signature===signature)return;
 body.dataset.signature=signature;
 $('attempt-comparisons').hidden=!pairs.length;
 function link(attempt){
  const cell=node('td',''), a=node('a',attempt.id+' · '+(states[attempt.state]||attempt.state));
  a.href='?run='+encodeURIComponent(attempt.id);
  const entry={start:'Ab Planung',implementation:'Ab Umsetzung',verification:'Ab Prüfung'};
  cell.append(a,node('small',entry[attempt.entry]||'Einstieg unbekannt'));
  return cell;
 }
 const rows=pairs.map(({before,after,same_base})=>{
  const tr=node('tr','');
  function change(key,format=String){
   function value(r){
    if(!['completed','stopped'].includes(r.state))return 'noch offen';
    return r[key]==null?'—':format(r[key]);
   }
   return node('td',value(before)+' → '+value(after));
  }
  tr.append(link(before),link(after),node('td',same_base?'Identisch':'Abweichend oder unbekannt'),
   change('rework'),change('duration',duration),change('interventions'));
  return tr;
 });
 body.replaceChildren(...rows);
}
export function showMonitoring(scope){
 factoryView('monitoring');
 $('monitor-scope').value=scope;
 $('monitor-back').textContent=scope?'Zur Fabrik →':'← Factory Hub';
 clearMonitoring();
 $('drawer-home').removeAttribute('aria-current');
 monitoring=true;
 $('drawer-monitoring').setAttribute('aria-current','page');
 $('monitoring-page').hidden=false;
 closeMobile();
 return loadMonitoring();
}
function clearMonitoring(){
 $('attempt-comparisons').hidden=true;
 delete $('monitor-attempts').dataset.signature;
 for(const id of ['monitor-cards','monitor-attempts','monitor-processes','monitor-factories','monitor-definitions']){
  $(id).replaceChildren();
 }
}
async function loadMonitoring(){
 const generation=++reportGeneration;monitorBusy=true;$('monitor-error').textContent='';$('monitoring-page').setAttribute('aria-busy','true');
 try{const scope=$('monitor-scope').value;const data=await hooks.api('/monitoring'+(scope?'?factory_id='+encodeURIComponent(scope):''));if(generation!==reportGeneration||!monitoring)return;lastReport=Date.now();const s=data.summary;
  $('monitor-cards').replaceChildren(card('Aufträge',s.orders,s.attempts+' Versuche insgesamt'),card('Ergebnisse',s.completed,s.stopped+' gestoppt · '+s.working+' aktiv · '+s.waiting+' warten auf Menschen'),card('Ø bis zum Ergebnis',average(s.lead_time),'Erfolgreiche Versuche · n = '+s.lead_time.samples),card('Ø menschliche Eingriffe',average(s.human_interventions,v=>v.toLocaleString('de-DE',{maximumFractionDigits:1})),'Pro erfolgreichem Versuch · n = '+s.human_interventions.samples),card('Erfolgsquote',s.success_rate===null?'—':Math.round(s.success_rate*100)+' %','Erfolgreich / abgeschlossene Versuche'),card('Ø Warten auf Menschen',average(s.human_wait),'Erfolgreiche Versuche · n = '+s.human_wait.samples));
  compareAttempts(data.comparisons||[]);
  const body=$('monitor-processes');body.replaceChildren();const max=Math.max(1,...s.processes.map(p=>p.duration.mean||0));
  for(const p of s.processes){const tr=document.createElement('tr');tr.append(node('th',p.label));const cell=node('td','');cell.append(node('span',average(p.duration)));const bar=node('i','','duration-bar');bar.style.width=(100*(p.duration.mean||0)/max)+'%';cell.append(bar);tr.append(cell,node('td',String(p.duration.samples)),node('td',String(p.visits)),node('td',String(p.failures)),node('td',String(p.revisions)),node('td',average(p.queue)));body.append(tr);}
  const comparisons=$('monitor-factories');comparisons.replaceChildren();for(const f of data.factories){const tr=document.createElement('tr');tr.append(node('th',f.name),node('td',String(f.orders)),node('td',String(f.completed)),node('td',String(f.stopped)),node('td',average(f.lead_time)),node('td',average(f.human_interventions,v=>v.toLocaleString('de-DE',{maximumFractionDigits:1}))));comparisons.append(tr);}
  $('monitor-definitions').replaceChildren(...Object.values(data.definitions).map(text=>node('p',text)));
 }catch(e){if(generation===reportGeneration)$('monitor-error').textContent=e.message;}finally{if(generation===reportGeneration){monitorBusy=false;$('monitoring-page').setAttribute('aria-busy','false');}}
}
function openFactorySettings(isNew,idea){
 const {state,activeFactoryId}=hooks.getContext();editing=isNew?null:state.factories.find(f=>f.id===activeFactoryId);$('factory-settings-title').textContent=isNew?'Neue Fabrik':'Fabrik anpassen';$('factory-settings-name').value=editing?.name||'';
 if(idea)$('factory-settings-title').textContent='Neue Fabrik für „'+idea.title+'“';
 $('factory-settings-form').onsubmit=event=>saveFactorySettings(event,idea);
 $('factory-settings-project').replaceChildren(new Option('Repository später verbinden',''),...state.projects.map(p=>new Option(p.name,p.id)));$('factory-settings-project').value=editing?.project_id||'';
 const cli=$('startup-cli'), input=$('factory-settings-name');
 cli.open=false;
 const copy=cli.querySelector('button'), code=cli.querySelector('code');
 input.oninput=()=>{
   const slug=input.value.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
   code.textContent='startup bootstrap --output-dir projects/startups'+(slug?' --project-name '+slug:'');
   copy.textContent='Befehl kopieren';
 };
 input.oninput();
 copy.onclick=async()=>{try{await navigator.clipboard.writeText(code.textContent);copy.textContent='Kopiert';}catch{copy.textContent='Bitte Befehl markieren und kopieren';}};
 $('new-source').value=$('new-token').value='';
 $('factory-settings').onclose=()=>{$('new-token').value='';};
 $('registration-hint').textContent=(state.portfolio || state.project_registry?.connected ?
   'Mit Repository wird das Startup in projects.yaml eingetragen. Ohne Repository bleibt die Fabrik bis zur Verbindung ein Entwurf im Hub.' :
   'Kein Projektverzeichnis verbunden. Diese Fabrik wird nur im Hub gespeichert.');
 $('factory-settings-project').onchange=()=>{cli.hidden=!!$('factory-settings-project').value;$('new-repo').hidden=cli.hidden||!isNew;};
 $('factory-settings-project').onchange();
 $('factory-settings-error').textContent='';$('factory-yaml-edit').hidden=isNew;$('factory-settings-save').textContent=isNew?'Fabrik anlegen →':'Änderungen speichern';closeMobile();$('factory-settings').showModal();
}
export function openNewFactory({idea}={}){openFactorySettings(true,idea);}
async function saveFactorySettings(event,idea){
 event.preventDefault();
 const submit=$('factory-settings-save'), dialog=$('factory-settings');
 const close=dialog.querySelector('[data-close]');
 if(submit.disabled)return;
 submit.disabled=close.disabled=true;
 dialog.oncancel=e=>e.preventDefault();
 $('factory-settings-error').textContent='';
 try{
  if(idea)checkIdea(idea);
  const source=$('new-source').value.trim(),name=$('factory-settings-name').value.trim();
  const connect=!$('new-repo').hidden && source;
  if(connect && !name)throw new Error('Bitte einen Namen angeben.');
  const result=connect ? await hooks.api('/projects',{source,name,git_token:$('new-token').value}) : await hooks.api(editing?'/factories/'+editing.id:'/factories',{
   name:$('factory-settings-name').value,project_id:$('factory-settings-project').value||null
  });
  const f=connect?{id:result.factory_id,name}:result;
  dialog.close();
  if(idea){
   await prepareIdeaOrder(f,idea,'',true).catch(error=>hooks.toast('Fabrik angelegt. '+error.message));
   return;
  }
  await hooks.selectFactory(f.id,!editing,!editing&&hooks.getContext().viewMode==='home'?'design':'order');
  hooks.toast(editing?'Fabrik gespeichert.':!connect&&!f.project_id?'Entwurf angelegt. Noch kein Eintrag in projects.yaml.':'Fabrik angelegt.');
 }catch(error){$('factory-settings-error').textContent=error.message;}
 finally{submit.disabled=close.disabled=false;dialog.oncancel=null;}
}
export function initWorkspaceUi(value){
 hooks=value;
 $('delete-chat-dialog').addEventListener('cancel',e=>{if(deleteBusy)e.preventDefault();});
 $('delete-chat-confirm').onclick=async()=>{if(deleteBusy||!deletingChat)return;deleteBusy=true;$('delete-chat-confirm').disabled=true;$('delete-chat-cancel').disabled=true;
  try{await hooks.deleteSavedCoach(deletingChat.id);$('delete-chat-dialog').close();hooks.toast('Chat gelöscht.');}
  catch(error){$('delete-chat-error').textContent=error.message;}
  finally{deleteBusy=false;$('delete-chat-confirm').disabled=false;$('delete-chat-cancel').disabled=false;}
 };
 $('drawer-home').onclick=hooks.openHome;$('drawer-toggle').onclick=()=>drawer(!$('workspace-drawer').open);$('drawer-close').onclick=()=>drawer(false);$('workspace-drawer').addEventListener('cancel',e=>{e.preventDefault();drawer(false);});$('workspace-drawer').addEventListener('close',()=>{if($('workspace-drawer').open)return;document.body.classList.remove('drawer-open');$('drawer-toggle').setAttribute('aria-expanded','false');});
 let wasWide=wide();addEventListener('resize',()=>{if(wide()!==wasWide){wasWide=wide();if($('workspace-drawer').open){const otherModal=[...document.querySelectorAll('dialog[open]')].some(d=>d.id!=='workspace-drawer');$('workspace-drawer').close();if(!otherModal)drawer(true);}}});
 $('new-factory').onclick=()=>openFactorySettings(true);
 $('drawer-monitoring').onclick=$('monitor-scope').onchange=()=>navigateMonitoring($('monitor-scope').value);
 $('monitor-refresh').onclick=loadMonitoring;
 $('monitor-back').onclick=()=>{
  const id=$('monitor-scope').value;
  return id?navigatePlot({overview:true,factoryId:id}):navigateHome();
 };
 $('factory-yaml-edit').onclick=()=>{$('factory-settings').close();hooks.openEditor();};
}
