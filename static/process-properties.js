import {skillName} from './station-skills.js';
// A configuration block: real configured routes, no invented visit metrics.
const node=(tag,text='',cls='')=>{const el=document.createElement(tag);el.textContent=text;if(cls)el.className=cls;return el;};
const kinds={agent:'KI-Agent',script:'Skript',human:'Mensch'};
const outcomes={pass:'Erfolgreich',failed:'Fehlgeschlagen',questions:'Rückfrage',revise:'Überarbeiten',approve:'Freigegeben',reject:'Abgelehnt'};
let owner='',active='overview';
function routeCard(title,description,changed=false){
 const card=node('article','','block-route');card.dataset.changed=String(changed);
 card.append(node('strong',title),node('span',description));return card;
}
function blockOverview(host,c,stage,projects,rows,appendRows){
 const station=c.after.stations[stage],old=c.before.stations[stage]||{};
 const layout=node('div','','process-blueprint');layout.setAttribute('aria-label','Eingang, Prozess und Ausgang');
 const input=node('section','','block-input'),output=node('section','','block-output');
 input.append(node('h3','In'),node('p','Eingänge','block-caption'));
 const project=projects.find(p=>p.id===c.newMeta.project_id);
 input.append(routeCard('Repository',project?.name||'Noch nicht verbunden',c.oldMeta.project_id!==c.newMeta.project_id));
 if(c.after.start===stage)input.append(routeCard('Neuer Auftrag','Start der Produktionslinie'));
 const incoming=Object.entries(c.after.stations).flatMap(([id,s])=>Object.entries(s.next||{}).filter(([,target])=>target===stage).map(([outcome])=>({id,s,outcome})));
 if(incoming.length){
  const card=node('article','','block-route');card.append(node('strong','Übergaben von'));
  for(const {id,s,outcome} of incoming){const line=node('span',s.label+' · '+(outcomes[outcome]||outcome));line.dataset.changed=String(c.before.stations[id]?.next?.[outcome]!==stage);card.append(line);}
  input.append(card);
 }
 if(station.kind==='agent'){
  for(const [key,title] of [['skills','Skills'],['available_skills','Pakete bei Bedarf'],['tools','Projektaktionen'],['inputs','Projektdateien'],['before','Skripte davor'],['after','Skripte danach']]){
   const ids=station[key]||[],prior=old[key]||[];
   if(key!=='skills'&&!ids.length&&!prior.length)continue;
   const card=routeCard(title,ids.map(skillName).join(' · ')||'Keine ausgewählt',JSON.stringify(prior)!==JSON.stringify(ids));
   const edit=node('button',c.pending?'Vorschlag ansehen →':title+' auswählen →','skill-link');edit.type='button';
   edit.onclick=()=>document.getElementById('property-tab-skills').click();
   card.append(edit);(key==='after'?output:input).append(card);
  }
 }
 const block=node('section','','station-block');block.dataset.changed=String(JSON.stringify(old)!==JSON.stringify(station));
 const head=node('div','','station-block-head');
 head.append(node('span',String(station.number).padStart(2,'0')+' / '+kinds[station.kind],'block-caption'),node('h3',station.label),node('span',c.pending?'Konfigurationsvorschau':'Gespeicherte Konfiguration','block-state'));
 block.append(head);
 const body=node('div','','station-block-body');
 appendRows(body,rows.slice(0,3).filter(([,before,after])=>before!==after));
 if(station.kind==='agent'){
  const model=rows.find(([title])=>title==='Modell')?.[2];
  body.append(node('small','MODELL','block-caption'),node('strong',model||'Workspace-Standard','block-model'),node('h4','Anweisungen'));
  const instructions=station.instructions||'Stationsauftrag der Fabrik. Keine zusätzlichen Anweisungen hinterlegt.';
  body.append(node('pre',instructions.length>360?instructions.slice(0,360)+' …':instructions,'block-code'));
 }else if(station.kind==='script'){
  const isCheck=!!station.checks?.length||(station.role||stage)==='verify';
  const actions=c.stationCommands?.[stage]||((station.role||stage)==='verify'?c.commands??project?.commands:station.checks)||[];
  body.append(node('h4',isCheck?'Prüfaktionen':'Runner-Schritt'));
  const code=isCheck?(actions.slice(0,3).join('\n')||'Keine Prüfaktionen konfiguriert.'):'Interner Schritt: '+stage;
  body.append(node('pre',code,'block-code'));
  body.append(node('p',isCheck?(actions.length>3?(actions.length-3)+' weitere Aktionen im Reiter Skript.':'Nacheinander im eigenen Repository-Checkout.'):'Ausführung als Windmill-Job.','hint'));
 }else body.append(node('p','Hier entscheidet ein Mensch über den Plan. Freigeben, überarbeiten oder ablehnen — die Entscheidung erfolgt am jeweiligen Auftrag.','hint'));
 const details=node('button',station.kind==='agent'?'Auftrag & Modell ansehen →':station.kind==='script'?'Skript ansehen →':'Entscheidungen ansehen →','block-details');details.type='button';details.onclick=()=>document.getElementById('property-tab-execution').click();body.append(details);block.append(body);
 const bottom=node('div','','station-block-foot');bottom.append(node('span',station.kind==='human'?'Freigabe durch einen Menschen':'Dauerhafter Windmill-Worker'),node('span','Konfiguration · keine Laufdaten'));block.append(bottom);
 output.prepend(node('h3','Out'),node('p','Nächste Stationen','block-caption'));
 for(const [outcome,target] of Object.entries(station.next||{}))output.append(routeCard(outcomes[outcome]||outcome,c.after.stations[target]?.label||target,old.next?.[outcome]!==target));
 if(!Object.keys(station.next||{}).length)output.append(routeCard('Ende der Linie','Keine weitere Station konfiguriert'));
 layout.append(input,block,output);host.append(layout);
}
let resourceInfoId=0;
function inlineResourceInfo(value,source,label){
 const line=node('div','','resource-value-line');value.replaceWith(line);line.append(value);
 const text=source[1]===source[2]?'Herkunft: '+source[2]:'Herkunft · Bisher: '+source[1]+' → Vorschlag: '+source[2];
 const info=node('button','ⓘ','resource-info-button');info.type='button';info.title=text;info.setAttribute('aria-label','Herkunft · '+label);
 const tip=node('div',text,'resource-origin');tip.id='resource-origin-'+(++resourceInfoId);tip.setAttribute('popover','auto');tip.dataset.changed=String(source[1]!==source[2]);
 info.setAttribute('popovertarget',tip.id);info.setAttribute('aria-describedby',tip.id);line.append(info,tip);
 tip.addEventListener('beforetoggle',event=>{if(event.newState!=='open')return;
  const rect=info.getBoundingClientRect();tip.style.left=Math.max(16,Math.min(rect.left,innerWidth-Math.min(300,innerWidth-32)-16))+'px';tip.style.top=(rect.bottom+8)+'px';
  requestAnimationFrame(()=>{if(tip.matches(':popover-open')&&tip.getBoundingClientRect().bottom>innerHeight-16)tip.style.top=Math.max(16,rect.top-tip.offsetHeight-8)+'px';});
 });
}
function resourceGroup(host,title){
 const group=node('section','','resource-group');group.append(node('h3',title),node('p','Die Prozesse teilen sich die Kapazität des dauerhaften Windmill-Workers. RAM und CPU werden an dessen Laufzeitumgebung eingestellt. Pro Auftrag entsteht ein eigener Git-Checkout.','hint'));host.append(group);
}

export function renderProcessProperties({host,c,stage,projects,stationRows,globalRows,appendRows,appendScriptProperties,editResources}){
 const key=c.factory.id+':'+stage;if(owner!==key){owner=key;active='overview';}
 const modelForm=document.getElementById('station-model-form');
 // Keep this form alive: catalog loads and unsaved selections belong to its controller.
 document.getElementById('station-model-parking').append(modelForm);
 for(const tip of host.querySelectorAll('.resource-origin:popover-open'))tip.hidePopover();
 const scroll=host.scrollTop;host.replaceChildren();
 host.onscroll=()=>{for(const tip of host.querySelectorAll('.resource-origin:popover-open'))tip.hidePopover();};
 const tabs=document.getElementById('designer-property-tabs');tabs.replaceChildren();
 const definitions=stage?[['overview','Übersicht'],['execution',c.after.stations[stage].kind==='agent'?'Auftrag & Modell':c.after.stations[stage].kind==='script'?'Skript':'Entscheidung'],...(c.after.stations[stage].kind==='agent'?[['skills','Skills & Eingaben']]:[]),...(c.after.stations[stage].kind!=='human'?[['resources','Ressourcen']]:[]),['contract','Projekt & YAML'],['rules','Fabrik-Regeln']]:[['overview','Übersicht'],['resources','Ressourcen'],['contract','Projekt & YAML'],['rules','Regeln & Zugriff']];
 if(!stage||c.after.stations[stage].kind==='agent')definitions.splice(-2,0,['budget','Budget']);
 const panels=new Map(),buttons=[];
 for(const [id,title] of definitions){
  const panel=node('section','','properties-tab-panel');panel.id='property-panel-'+id;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby','property-tab-'+id);panel.tabIndex=0;panels.set(id,panel);host.append(panel);
  const button=node('button',title);button.type='button';button.id='property-tab-'+id;button.setAttribute('role','tab');button.setAttribute('aria-controls',panel.id);button.dataset.tab=id;tabs.append(button);buttons.push(button);
 }
 const globals=globalRows(c),rows=stage?stationRows(c,stage):[];
 const resources=panels.get('resources'),rules=panels.get('rules'),execution=panels.get('execution');
 if(stage){
  blockOverview(panels.get('overview'),c,stage,projects,rows,appendRows);
  if(c.after.stations[stage].kind==='agent'){
   const skills=panels.get('skills');
   if(c.pending)appendRows(skills,rows.filter(([title])=>['Skills','Projektdateien','Skripte davor','Skripte danach'].includes(title)));
   execution.append(modelForm);appendRows(execution,rows.filter(([title])=>['Modell','Anweisungen'].includes(title)));
   execution.append(node('p','Anweisungen ergänzen den eingebauten Stationsauftrag. Änderungen besprichst du im Fabrik-Chat.','hint'));
  }else if(c.after.stations[stage].kind==='script')appendScriptProperties(execution,c,stage);
  else{execution.append(node('p','Die Freigabe erfolgt am konkreten Auftrag. Hier siehst du die konfigurierten Entscheidungen.','hint'));appendRows(execution,rows.filter(([title])=>title==='Übergänge'));}
  if(resources)resourceGroup(resources,'Dieser Prozess',rows.filter(([title])=>['RAM-Limit pro Job','Temporärer Speicher · Teil des RAM','Ressourcen-Vorgabe'].includes(title)),stage,appendRows,editResources,c.pending);
 }else appendRows(panels.get('overview'),globals.slice(0,3));
 if(resources){
  resourceGroup(resources,'Gemeinsame Fabrik-Vorgabe',globals.slice(7,10),null,appendRows,editResources,c.pending);
  resources.append(node('p','Es gibt keine separaten RAM- oder temporären Speicherlimits pro Job.','hint'));
 }
 rules.append(node('p','Diese Regeln gelten gemeinsam für die Prozesse dieser Fabrik.','hint'));
 appendRows(rules,[...globals.slice(3,7),...globals.slice(10)]);
 if(stage&&c.after.stations[stage].kind!=='human')appendRows(rules,rows.filter(([title])=>title==='Übergänge'));
 function activate(id,focus=false){
  active=id;
  for(const b of buttons){const selected=b.dataset.tab===id;b.setAttribute('aria-selected',String(selected));b.tabIndex=selected?0:-1;panels.get(b.dataset.tab).hidden=!selected;if(selected&&focus)b.focus();}
  if(id==='skills'&&!c.pending)host.dispatchEvent(new CustomEvent('skills-open',{detail:panels.get(id)}));
  if(id==='contract'||id==='budget')host.dispatchEvent(new CustomEvent('contract-open',{detail:panels.get(id)}));
  host.scrollTop=0;
 }
 for(const button of buttons){
  const changed=!!panels.get(button.dataset.tab).querySelector('[data-changed=true]');button.dataset.changed=String(changed);
  if(changed){button.append(node('span',' · Änderung','tab-change'));}
  button.onclick=()=>activate(button.dataset.tab);
  button.onkeydown=e=>{let i=buttons.indexOf(button);if(e.key==='ArrowRight')i=(i+1)%buttons.length;else if(e.key==='ArrowLeft')i=(i-1+buttons.length)%buttons.length;else if(e.key==='Home')i=0;else if(e.key==='End')i=buttons.length-1;else return;e.preventDefault();activate(buttons[i].dataset.tab,true);};
 }
 activate(panels.has(active)?active:'overview');host.scrollTop=scroll;
}
