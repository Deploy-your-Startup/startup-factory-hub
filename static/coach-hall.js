import {resourceRows} from './resource-properties.js';
import {renderConfigurationHall} from './factory-view.js';
const states=new WeakMap();
const canonical=value=>JSON.stringify(value,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.entries(v).sort(([a],[b])=>a.localeCompare(b))):v);
const equal=(a,b)=>canonical(a)===canonical(b);
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
const display=value=>value===undefined||value===null||value===''?'Nicht festgelegt':typeof value==='object'?JSON.stringify(value,null,2):String(value);
export function renderCoachHall(host,context){
 const {factory,session,stage,runnerResources}=context;if(!factory)return;
 const meta={name:factory.name,project_id:factory.project_id},preview=session?.preview;
 const pending=!!preview&&!preview.stale&&!session.applied_revision&&!session.proposal?.error&&equal(preview.before,factory.configuration)&&equal(preview.factory_before,meta);
 const before=pending?preview.effective_before||preview.before:factory.effective||factory.configuration;
 const after=pending?preview.effective_after||preview.after:before,afterMeta=pending?preview.factory_after:meta;
 const globals=[['Name der Fabrik',meta.name,afterMeta.name],['Repository',meta.project_id,afterMeta.project_id],['Name der Produktionslinie',before.name,after.name],['Limits',before.limits,after.limits],...resourceRows(before,after,runnerResources),['Zusätzliche Schreibfreigaben',before.project_access||{},after.project_access||{}]];
 const key=factory.id+':'+stage;let state=states.get(host);if(!state||state.key!==key){state={key,selected:stage,open:false};states.set(host,state);}
 const signature=canonical([before,after,meta,afterMeta,pending,state.selected,state.open,runnerResources]);if(state.signature===signature)return;state.signature=signature;
 host.replaceChildren();host.append(node('h3',pending?'Vorschau der Standardlinie':'Aktuelle Standardlinie'));
 host.append(node('p',pending?'Grün markiert die vorgeschlagenen Änderungen. Klicke eine Station oder die grün markierte Halle für Details.':'Klicke eine Station, um ihre Eigenschaften anzusehen.','hint'));
 const viewport=node('div',undefined,'coach-hall-viewport'),hall=node('div',undefined,'hall-canvas new-hall');hall.id='coach-hall';viewport.append(hall);host.append(viewport);
 const select=id=>{state.selected=id;state.open=true;state.signature=null;renderCoachHall(host,context);host.querySelector('.coach-hall-properties').scrollIntoView({block:'nearest'});};
 renderConfigurationHall(hall,after,afterMeta.name,state.selected,select,true,globals.some(([,a,b])=>!equal(a,b)));
 for(const a of hall.querySelectorAll('a')){const id=a.getAttribute('href').replace('#configure-',''),changed=!equal(before.stations[id],after.stations[id]);a.dataset.changed=String(changed);a.setAttribute('aria-label',after.stations[id].label+' · Eigenschaften'+(changed?' · Änderung vorgeschlagen':''));}
 const details=node('details',undefined,'coach-hall-properties');details.open=state.open;
 const selected=state.selected&&after.stations[state.selected];details.append(node('summary',selected?selected.label+' · Eigenschaften':'Fabrik-Eigenschaften'));details.ontoggle=()=>{state.open=details.open;};
 let rows=globals;
 if(selected){const old=before.stations[state.selected]||{},kind={agent:'KI-Agent',script:'Skript',human:'Mensch'};rows=[['Bezeichnung',old.label,selected.label],['Ausführung',kind[old.kind]||old.kind,kind[selected.kind]||selected.kind],...(selected.kind==='agent'?[['Modell',old.model||'Workspace-Standard',selected.model||'Workspace-Standard'],['Anweisungen',old.instructions,selected.instructions]]:[]),...(selected.kind!=='human'?resourceRows(before,after,runnerResources,state.selected):[]),['Übergänge',old.next,selected.next],...globals.slice(3)];}
 for(const [label,old,value] of rows){const changed=!equal(old,value),card=node('article',undefined,'property-card');card.dataset.changed=String(changed);card.append(node('h3',label+(changed?' · Änderung':'')));const values=node('div',undefined,'property-values');for(const [title,text] of changed?[['Bisher',old],['Vorschlag',value]]:[['Aktuell',value]]){const cell=node('div');cell.append(node('small',title),node('pre',display(text)));values.append(cell);}card.append(values);details.append(card);}
 host.append(details);
}
