import {skillName} from './station-skills.js';
// A configuration block: real configured routes, no invented visit metrics.
const node=(tag,text='',cls='')=>{const el=document.createElement(tag);el.textContent=text;if(cls)el.className=cls;return el;};
const kinds={agent:'KI-Agent',script:'Script',human:'Human'};
export const outcomes={pass:'Successful',failed:'Failed',questions:'Question',revise:'Revise',approve:'Approved',reject:'Rejected',ci_failed:'GitHub CI failed'};
let owner='',active='overview';
export function routeCard(title,description,changed=false){
 const card=node('article','','block-route');card.dataset.changed=String(changed);
 card.append(node('strong',title),node('span',description));return card;
}
function blockOverview(host,c,stage,projects,rows,appendRows){
 const station=c.after.stations[stage],old=c.before.stations[stage]||{};
 const layout=node('div','','process-blueprint');layout.setAttribute('aria-label','Input, process and output');
 const input=node('section','','block-input'),output=node('section','','block-output');
 input.append(node('h3','In'),node('p','Inputs','block-caption'));
 const project=projects.find(p=>p.id===c.newMeta.project_id);
 input.append(routeCard('Repository',project?.name||'Not connected yet',c.oldMeta.project_id!==c.newMeta.project_id));
 if(c.after.start===stage)input.append(routeCard('New order','Start of the production line'));
 const incoming=Object.entries(c.after.stations).flatMap(([id,s])=>Object.entries(s.next||{}).filter(([,target])=>target===stage).map(([outcome])=>({id,s,outcome})));
 if(incoming.length){
  const card=node('article','','block-route');card.append(node('strong','Handoffs from'));
  for(const {id,s,outcome} of incoming){const line=node('span',s.label+' · '+(outcomes[outcome]||outcome));line.dataset.changed=String(c.before.stations[id]?.next?.[outcome]!==stage);card.append(line);}
  input.append(card);
 }
 if(station.kind==='agent'){
  for(const [key,title] of [['skills','Skills'],['available_skills','Packages on demand'],['tools','Project actions'],['inputs','Project files'],['before','Scripts before'],['after','Scripts after']]){
   const ids=station[key]||[],prior=old[key]||[];
   if(key!=='skills'&&!ids.length&&!prior.length)continue;
   const card=routeCard(title,ids.map(skillName).join(' · ')||'None selected',JSON.stringify(prior)!==JSON.stringify(ids));
   const edit=node('button',c.pending?'View proposal →':'Choose '+title[0].toLowerCase()+title.slice(1)+' →','skill-link');edit.type='button';
   edit.onclick=()=>document.getElementById('property-tab-skills').click();
   card.append(edit);(key==='after'?output:input).append(card);
  }
 }
 const block=node('section','','station-block');block.dataset.changed=String(JSON.stringify(old)!==JSON.stringify(station));
 const head=node('div','','station-block-head');
 head.append(node('span',String(station.number).padStart(2,'0')+' / '+kinds[station.kind],'block-caption'),node('h3',station.label),node('span',c.pending?'Configuration preview':'Saved configuration','block-state'));
 block.append(head);
 const body=node('div','','station-block-body');
 appendRows(body,rows.slice(0,3).filter(([,before,after])=>before!==after));
 if(station.kind==='agent'){
  const model=rows.find(([title])=>title==='Model')?.[2];
  body.append(node('small','MODEL','block-caption'),node('strong',model||'Workspace default','block-model'),node('h4','Instructions'));
  const instructions=station.instructions||'The factory’s station task. No additional instructions configured.';
  body.append(node('pre',instructions.length>360?instructions.slice(0,360)+' …':instructions,'block-code'));
 }else if(station.kind==='script'){
  const isCheck=!!station.checks?.length||(station.role||stage)==='verify';
  const actions=c.stationCommands?.[stage]||((station.role||stage)==='verify'?c.commands??project?.commands:station.checks)||[];
  body.append(node('h4',isCheck?'Check actions':'Runner step'));
  const code=isCheck?(actions.slice(0,3).join('\n')||'No check actions configured.'):'Internal step: '+stage;
  body.append(node('pre',code,'block-code'));
  body.append(node('p',isCheck?(actions.length>3?(actions.length-3)+' more actions in the Script tab.':'One after another in their own repository checkout.'):'Runs as a Windmill job.','hint'));
 }else body.append(node('p','A human decides on the plan here. Approve, revise or reject: the decision is made on each order.','hint'));
 const details=node('button',station.kind==='agent'?'View task & model →':station.kind==='script'?'View script →':'View decisions →','block-details');details.type='button';details.onclick=()=>document.getElementById('property-tab-execution').click();body.append(details);block.append(body);
 const bottom=node('div','','station-block-foot');bottom.append(node('span',station.kind==='human'?'Approval by a human':'Persistent Windmill worker'),node('span','Configuration · no run data'));block.append(bottom);
 output.prepend(node('h3','Out'),node('p','Next stations','block-caption'));
 for(const [outcome,target] of Object.entries(station.next||{}))output.append(routeCard(outcomes[outcome]||outcome,c.after.stations[target]?.label||target,old.next?.[outcome]!==target));
 if(station.crew==='pair'&&station.draft_action){
  output.append(routeCard('Accept','Create the specification and keep plan approval separate.'),
   routeCard('Request changes','Refine the brief with your feedback.'));
 }
 if(!Object.keys(station.next||{}).length)output.append(routeCard('End of the line','No further station configured'));
 layout.append(input,block,output);host.append(layout);
}
let resourceInfoId=0;
function inlineResourceInfo(value,source,label){
 const line=node('div','','resource-value-line');value.replaceWith(line);line.append(value);
 const text=source[1]===source[2]?'Origin: '+source[2]:'Origin · Before: '+source[1]+' → Proposal: '+source[2];
 const info=node('button','ⓘ','resource-info-button');info.type='button';info.title=text;info.setAttribute('aria-label','Origin · '+label);
 const tip=node('div',text,'resource-origin');tip.id='resource-origin-'+(++resourceInfoId);tip.setAttribute('popover','auto');tip.dataset.changed=String(source[1]!==source[2]);
 info.setAttribute('popovertarget',tip.id);info.setAttribute('aria-describedby',tip.id);line.append(info,tip);
 tip.addEventListener('beforetoggle',event=>{if(event.newState!=='open')return;
  const rect=info.getBoundingClientRect();tip.style.left=Math.max(16,Math.min(rect.left,innerWidth-Math.min(300,innerWidth-32)-16))+'px';tip.style.top=(rect.bottom+8)+'px';
  requestAnimationFrame(()=>{if(tip.matches(':popover-open')&&tip.getBoundingClientRect().bottom>innerHeight-16)tip.style.top=Math.max(16,rect.top-tip.offsetHeight-8)+'px';});
 });
}
function resourceGroup(host,title){
 const group=node('section','','resource-group');group.append(node('h3',title),node('p','The processes share the capacity of the persistent Windmill worker. RAM and CPU are set in its runtime environment. Each order gets its own Git checkout.','hint'));host.append(group);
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
 const definitions=stage?[['overview','Overview'],['execution',c.after.stations[stage].kind==='agent'?'Task & model':c.after.stations[stage].kind==='script'?'Script':'Decision'],...(c.after.stations[stage].kind==='agent'?[['skills','Skills & inputs']]:[]),...(c.after.stations[stage].kind!=='human'?[['resources','Resources']]:[]),['contract','Project & YAML'],['rules','Factory rules']]:[['overview','Overview'],['resources','Resources'],['contract','Project & YAML'],['rules','Rules & access']];
 if(stage&&c.after.stations[stage].kind!=='human')definitions.splice(-2,0,['sandbox','Sandbox']);
 if(!stage||c.after.stations[stage].kind==='agent')definitions.splice(-2,0,['budget','Budget']);
 if(!stage||(c.after.stations[stage].role||stage)==='result')definitions.splice(-2,0,['delivery','Delivery']);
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
   if(c.pending)appendRows(skills,rows.filter(([title])=>['Skills','Project actions','Tool permissions','Project files','Scripts before','Scripts after'].includes(title)));
   execution.append(modelForm);appendRows(execution,rows.filter(([title])=>['Model','Agent session','Instructions'].includes(title)));
   execution.append(node('p','Instructions extend the built-in station task. You discuss changes in the factory chat.','hint'));
  }else if(c.after.stations[stage].kind==='script')appendScriptProperties(execution,c,stage);
  else{execution.append(node('p','Approval happens on the individual order. Here you see the configured decisions.','hint'));appendRows(execution,rows.filter(([title])=>title==='Transitions'));}
  if(resources)resourceGroup(resources,'This process',rows.filter(([title])=>['RAM-Limit pro Job','Temporary storage · part of RAM','Resource default'].includes(title)),stage,appendRows,editResources,c.pending);
 }else appendRows(panels.get('overview'),globals.slice(0,3));
 if(resources){
  resourceGroup(resources,'Shared factory default',globals.slice(7,10),null,appendRows,editResources,c.pending);
  resources.append(node('p','There are no separate RAM or temporary storage limits per job.','hint'));
 }
 rules.append(node('p','These rules apply to all processes of this factory.','hint'));
 appendRows(rules,[...globals.slice(3,7),...globals.slice(10)]);
 if(stage&&c.after.stations[stage].kind!=='human')appendRows(rules,rows.filter(([title])=>title==='Transitions'));
 function activate(id,focus=false){
  active=id;
  for(const b of buttons){const selected=b.dataset.tab===id;b.setAttribute('aria-selected',String(selected));b.tabIndex=selected?0:-1;panels.get(b.dataset.tab).hidden=!selected;if(selected&&focus)b.focus();}
  if(id==='sandbox'&&!panels.get(id).childElementCount)host.dispatchEvent(new CustomEvent('sandbox-open',{detail:panels.get(id)}));
  if(id==='skills'&&!c.pending)host.dispatchEvent(new CustomEvent('skills-open',{detail:panels.get(id)}));
  if(['contract','budget','delivery'].includes(id))host.dispatchEvent(new CustomEvent('contract-open',{detail:panels.get(id)}));
  host.scrollTop=0;
 }
 for(const button of buttons){
  const changed=!!panels.get(button.dataset.tab).querySelector('[data-changed=true]');button.dataset.changed=String(changed);
  if(changed){button.append(node('span',' · Change','tab-change'));}
  button.onclick=()=>activate(button.dataset.tab);
  button.onkeydown=e=>{let i=buttons.indexOf(button);if(e.key==='ArrowRight')i=(i+1)%buttons.length;else if(e.key==='ArrowLeft')i=(i-1+buttons.length)%buttons.length;else if(e.key==='Home')i=0;else if(e.key==='End')i=buttons.length-1;else return;e.preventDefault();activate(buttons[i].dataset.tab,true);};
 }
 activate(panels.has(active)?active:'overview');host.scrollTop=scroll;
}
