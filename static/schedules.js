import {scheduleLine} from './portfolio-ui.js';

const $ = id => document.getElementById(id);
const days = ['Mo','Di','Mi','Do','Fr','Sa','So'];
const states = {starting:'Start läuft',started:'Auftrag gestartet',completed:'Recherche abgeschlossen',
  busy:'Übersprungen · Vorgänger offen',failed:'Start fehlgeschlagen'};
const lines = {standard:'Standardlinie',portfolio:'Auftragsprüfung',discovery:'Ideenentwicklung'};
const node = (tag,text,cls='') => {
  const item=document.createElement(tag);
  item.textContent=text;
  item.className=cls;
  return item;
};
const rhythm = p => (p.days.length===7 ? 'Täglich' : p.days.map(i=>days[i]).join(', '))+' · '+p.time+' · '+p.timezone;
const stamp = (value,zone) => new Date(value).toLocaleString('de-DE',{dateStyle:'short',timeStyle:'short',timeZone:zone});

export function initSchedules(api,getContext) {
  const dialog=$('timers'), form=$('timer-form'), fields=form.elements;
  const overview=$('timer-overview'), list=$('timer-items'), message=$('timer-message');
  const field = name => fields.namedItem(name);
  let context, rows=[], editing=null, busy=false;
  const zones=Intl.supportedValuesOf?.('timeZone') || ['Europe/Berlin'];
  $('timer-zones').replaceChildren(...['UTC',...zones].map(zone=>new Option(zone,zone)));
  days.forEach((day,i)=>{
    const label=node('label',''),input=node('input','');
    input.type='checkbox';input.name='weekday';input.value=i;
    label.append(input,node('span',day));$('timer-days').append(label);
  });
  const selectedDays=()=>Array.from(fields.weekday).filter(d=>d.checked).map(d=>Number(d.value));
  function preview(){
    const p={time:field('time').value,timezone:field('timezone').value,days:selectedDays()};
    $('timer-preview').textContent=!p.days.length?'Bitte mindestens einen Wochentag auswählen.':
      (field('enabled').checked?'Aktiv ab dem Speichern · ':'Pausiert · ')+rhythm(p);
  }
  form.oninput=preview;
  function button(label,click) {
    const b=node('button',label,'quiet');
    b.type='button'; b.onclick=click; return b;
  }
  function show() {
    editing=null;
    form.hidden=true; overview.hidden=false;
    list.replaceChildren();
    $('timer-heading').textContent='Zeitpläne';
    for (const row of rows) {
      const p=row.plan;
      if(p.line!==context.line || (context.target && p.target!==context.target))continue;
      const item=node('article',''), head=node('header','');
      head.append(node('strong',p.name),node('b',p.enabled?'Aktiv':'Pausiert'));
      const label=p.line==='discovery' ? (p.target || 'Neue Startups')+' · ' : '';
      item.append(head,node('span',label+rhythm(p)));
      if(row.next)item.append(node('p','Nächster Start · '+stamp(row.next,p.timezone),'hint'));
      if(row.last) {
        const last=node('p','Zuletzt · '+stamp(row.last.started,p.timezone)+' · '+states[row.last.status],'hint');
        last.title='Windmill · '+row.last.job;
        item.append(last);
      }
      const actions=node('div','');
      const ref={id:row.id,revision:row.revision};
      actions.append(button('Bearbeiten',()=>edit(row)),
        button(p.enabled?'Pausieren':'Aktivieren',()=>request({op:'save',...ref,plan:{...p,enabled:!p.enabled}})),
        button('Löschen',()=>{if(confirm('Zeitplan „'+p.name+'“ löschen? Laufende Aufträge bleiben erhalten.'))request({op:'delete',...ref});}));
      item.append(actions);list.append(item);
    }
    if(!list.children.length)list.append(node('p','Für diese Linie gibt es noch keinen Zeitplan.','hint'));
  }
  async function request(change){
    if(busy)return;
    busy=true;
    message.textContent=change.op==='list'?'Zeitpläne werden geladen …':'Wird gespeichert …';
    form.inert=overview.inert=true;
    try{
      rows=await api('/schedules',change);
      show();
      message.textContent=change.op==='list'?'':change.op==='delete'?'Zeitplan gelöscht.':'Zeitplan gespeichert.';
      dialog.scrollTop=0;
    } catch(e){message.textContent=e.message;message.scrollIntoView({block:'nearest'});}
    finally{busy=false;form.inert=overview.inert=false;}
  }
  function edit(row){
    const {state}=getContext();
    const discovery=context.line==='discovery',standard=context.line==='standard';
    const options=state.portfolio?.halls || [];
    const p=row?.plan || {name:'',days:[0,1,2,3,4,5,6],time:'08:00',timezone:Intl.DateTimeFormat().resolvedOptions().timeZone,
      enabled:false,target:context.target,provider:'',model:'',brief:'',title:'',budget:{}};
    editing=row;
    form.reset();overview.hidden=true;form.hidden=false;message.textContent='';
    $('timer-heading').textContent=row?'Zeitplan bearbeiten':'Neuer Zeitplan';
    $('timer-focus').hidden=!discovery;
    const target=field('target');
    target.replaceChildren(...(state.portfolio?.research?.enabled===false?[]:[new Option('Neue Startups','')]),
      ...options.filter(h=>h.research?.enabled!==false).map(h=>new Option(h.name,h.name)));
    target.disabled=!!context.target;
    target.value=p.target;
    if(discovery && target.selectedIndex<0 && !row && !context.target)target.selectedIndex=0;
    let previous='';
    target.onchange=()=>{
      const focus=(options.find(h=>h.name===target.value) || state.portfolio)?.research?.focus || '';
      if (!field('brief').value || field('brief').value===previous)field('brief').value=focus;
      previous=focus;
    };
    $('timer-title').hidden=context.line!=='portfolio';
    field('title').required=context.line==='portfolio';
    field('brief').required=!discovery;
    field('brief').maxLength=discovery?2000:standard?16000:8000;
    $('timer-prompt').textContent=discovery?'Recherchewunsch (optional)':'Auftrag';
    const providers=state.model_providers || [];
    field('provider').replaceChildren(new Option('Wie in der Linie',''),...(standard?
      providers.map(a=>new Option(a.name+' · '+a.model,a.id)):
      ['codex','claude','opencode','copilot'].map(a=>new Option(a,a))));
    $('timer-models').replaceChildren(...providers.map(a=>new Option(a.name,a.model)));
    if (p.provider && ![...field('provider').options].some(o=>o.value===p.provider)){
      field('provider').add(new Option('Nicht verfügbar',p.provider));
    }
    for (const key of ['name','time','timezone','title','brief','provider','model'])field(key).value=p[key];
    if(discovery && !row)target.onchange();
    field('enabled').checked=p.enabled;
    field('tokens').value=p.budget.max_tokens ?? '';
    field('cost').value=p.budget.max_cost ?? '';
    for (const day of fields.weekday)day.checked=p.days.includes(Number(day.value));
    $('timer-limits').textContent=standard?
      'Eine Modellwahl gilt für alle KI-Stationen dieses Laufs. Ohne Auswahl gelten die Stationsvorgaben. Nach einem Modellaufruf pausiert der Lauf bei erreichtem Limit. Ein einzelner Aufruf kann das Limit überschreiten.':
      'Die lokale Sprowi-Engine muss eingerichtet sein. Das Budget wird nach jedem Modellaufruf geprüft. Bei erreichtem Limit oder fehlender Messung stoppt der Lauf. Ein einzelner Aufruf kann das Limit überschreiten.';
    preview();field('name').focus();dialog.scrollTop=0;
  }
  form.onsubmit=e=>{
    e.preventDefault();
    const p={...context,days:selectedDays(),enabled:field('enabled').checked,budget:{}};
    if(!p.days.length){message.textContent='Bitte mindestens einen Tag auswählen.';return;}
    if(p.line==='discovery'){
      if(field('target').selectedIndex<0){message.textContent='Projektfokus fehlt.';return;}
      p.target=field('target').value;
    }
    for (const key of ['name','time','timezone','title','brief','provider','model'])p[key]=field(key).value.trim();
    if(field('tokens').value)p.budget.max_tokens=field('tokens').valueAsNumber;
    if(field('cost').value)p.budget.max_cost=field('cost').valueAsNumber;
    request({op:'save',plan:p,...(editing?{id:editing.id,revision:editing.revision}:{})});
  };
  function open(line,target,name){
    if(busy)return;
    context={line,target};
    $('timer-owner').textContent=[name,lines[line]].filter(Boolean).join(' · ');
    list.replaceChildren();form.hidden=true;overview.hidden=false;
    $('timer-heading').textContent='Zeitpläne';
    dialog.showModal();
    request({op:'list'});
  }
  $('timer-back').onclick=()=>{message.textContent='';show();};
  $('timer-add').onclick=()=>edit(null);
  $('designer-timers').onclick=()=>{
    const {activeFactoryId,factory}=getContext();
    open('standard',activeFactoryId,factory?.name);
  };
  $('portfolio-timers').onclick=()=>{
    const {line,target}=scheduleLine();
    open(line,target,target || 'Ideenwerkstatt');
  };
}
