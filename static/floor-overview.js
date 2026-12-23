import {isOpen,runAction} from './run-actions.js';
import {renderFloor} from './factory-floor.js';
import {outcomeLabel} from './release-routes.js';
import {navigatePlot} from './board-navigation.js';
import {standardScene} from './factory-view.js';
import {labelOf,portfolioScene} from './portfolio-ui.js';

const $ = id => document.getElementById(id);
const labels = new Map(Object.entries({
  pass:'Passed', approve:'Approved', reject:'Rejected', revise:'Revise',
  questions:'Question', failed:'Failed', completed:'Completed'
}));
const outcome = key => labels.get(key) || outcomeLabel(key);
const terminal = new Map([['stop','Stop'],['complete','Completion']]);

function stations(graph, entries, portfolio) {
  const scene=portfolio ? portfolioScene(graph) : standardScene(graph);
  const values=[...scene.spine,...[...scene.stations.values()].filter(s=>!scene.spine.includes(s))];
  const ordered=values.map(s=>[s.id,s]);
  return Array.from(ordered, ([id,s]) => ({
    id, label:labelOf(s) || id, short:s.display?.short || labelOf(s) || id,
    icon:s.display?.icon, kind:s.kind || s.crew, crew:s.crew, uses:s.uses, role:s.role,
    advance:s.advance || Object.keys(s.on || {}).find(k=>!['failed','revise','reject','questions','ci_failed'].includes(k)),
    status:entries.find(e=>isOpen(e) && e.stageId===id)?.status,
    next:s.next || Object.fromEntries(Object.entries(s.on || {}).map(([k,v])=>[k,v.to])),
    active:entries.some(e=>isOpen(e) && e.stageId===id)
  }));
}

// The plan comes exclusively from the effective contract. Historical orders
// supply activity and receipts, never additional configured connections.
export function floorModel({flow, lines:own = [], integration, experiment, extra, entries, runs, ideas, research, manual}) {
  const lines = [], edges = [];
  function add(id,label,items,stationList,link) {
    const line = {id,label,start:stationList[0]?.id,active:items.filter(isOpen).length,stations:stationList,items,link};
    lines.push(line);
    return line;
  }
  function edge(from,to,label) {
    if (!edges.some(e=>e.from===from && e.to===to && e.label===label)) edges.push({from,to,label});
  }
  const orders = entries.filter(e=>e.runId && !e.experiment && !e.linked);
  // Lines may share a delivery workflow. Draw it once and connect every caller.
  const seen = new Set();
  function production(flow, id, label, main) {
    const feature = add(id,label,main,stations(flow,main),'runs-designer');
    const graph = flow.routing;
    if (graph?.stations) {
      const byId = new Map(runs.map(run=>[run.id,run]));
      function connect(line, block, at) {
        const queue = new Set([block.start]);
        const key = name => 'route:'+name;
        const first=block.stations[block.start];
        const direct=at && first?.uses==='workflow' && Object.keys(block.stations).length===1;
        if (direct) {
          at.destination='workflow:'+first.workflow;
          at.next={...at.next,pass:at.destination};
        } else if (at) at.next = {...at.next,pass:key(block.start)};
        else line.start=key(block.start);
        for (const name of queue) {
          const s = block.stations[name];
          if (!s) continue;
          const next = Object.fromEntries(Object.entries(s.next).map(([k,v])=>
            [k,Object.hasOwn(block.stations,v) ? key(v) : v]));
          const called = s.uses==='workflow';
          const child = called && graph.workflows?.[s.workflow];
          const target = child ? 'workflow:'+s.workflow : 'integration';
          const caption = called ? child?.label || (child ? s.workflow : 'Integration') :
            s.uses==='action' ? s.action : s.uses==='git_merge' ? 'Git check' : 'File paths';
          if (!direct) line.stations.push({id:key(name),label:caption+' · '+name,short:caption,
            kind:'script',crew:'machine',role:'station',icon:called?'launch':'scan',next,paths:s.paths,
            advance:called?'completed':s.uses==='action'?'pass':s.uses==='git_merge'?'clean':'matched',
            destination:called ? target : null,active:false});
          for (const v of Object.values(s.next)) if (Object.hasOwn(block.stations,v)) queue.add(v);
          if (!called) continue;
          const incoming = [];
          if (block.start===name) incoming.push(at?'Checked':'Call');
          for (const node of Object.values(block.stations)) {
            for (const [result,v] of Object.entries(node.next)) if (v===name) incoming.push(outcome(result));
          }
          edge(line.id,target,incoming.join(' / '));
          if (!child || seen.has(target)) continue;
          seen.add(target);
          const visits = orders.filter(entry=>byId.get(entry.runId)?.release_decision?.steps?.some(
            step=>step.line===s.workflow || step.workflow===s.workflow));
          connect(add(target,child.label || s.workflow,visits,[],'runs-designer'),child);
        }
      }
      connect(feature,graph,feature.stations.find(s=>s.role==='handoff'));
    } else if (flow.release_check?.next?.conflict==='integration') {
      edge(id,'integration','Conflict detected');
    } else if (integration && !flow.release_check && manual) {
      edge(id,'integration',manual==='production_line.completed'?'Two results':'Manual selection');
    }
  }
  if (flow?.stations) production(flow,'feature','Standard line',orders.filter(e=>!e.workflow || e.workflow==='feature'));
  for (const line of own) {
    if (Object.keys(line.flow?.stations || {}).length) production(line.flow,line.id,line.label,orders.filter(e=>e.workflow===line.workflow));
  }
  if (integration) {
    const items = entries.filter(e=>e.linked);
    add('integration',integration.line_label || 'Integration line',items,stations(integration,items),'runs-integration');
  }
  if (experiment) {
    const items = entries.filter(e=>e.experiment);
    add('experiment',experiment.line_label,items,stations(experiment,items),'runs-experiment');
    if (flow?.experiment_handoff?.workflow==='feature') edge('experiment','feature','Goal reached + confirmed');
  }
  if (extra?.stations) {
    const items = research ? ideas.map(r=>({job:r.job,title:r.title || 'Idea',stageId:r.station,status:r.outcome,statusLabel:r.outcome})) :
      entries.filter(e=>e.job);
    add('ideas',research?'Idea development':'Portfolio line',items,stations(extra,items,true),'runs-hall');
  }
  return {lines,edges};
}

function el(tag,text,cls) {
  const n = document.createElement(tag);
  n.textContent = text;
  if (cls) n.className=cls;
  return n;
}
function action(text,fn) {
  const n=el('button',text,'quiet');
  n.type='button';
  n.onclick=fn;
  return n;
}

let previous, selected;
export function showFloor(model, identity, targets) {
  const host=$('floor-scene'), panel=$('floor-detail'), wrapper=$('floor-wrap');
  const lookup = new Map(model.lines.map(line=>[line.id,line]));
  model.identity=identity;
  const changed=previous!==identity;
  if (changed) {
    previous=identity;
    selected=null;
    panel.hidden=true;
  }
  wrapper.hidden=!model.lines.length;
  if (wrapper.hidden) return;
  function mark(id,key) {
    for (const button of host.querySelectorAll('[data-line][aria-pressed], [data-line][role=button]')) {
      button.setAttribute('aria-pressed',String(button.dataset.line===id && button.dataset.station===key));
    }
  }
  function select(id,key,focus=true) {
    const line=lookup.get(id);
    const station=line?.stations.find(item=>item.id===key);
    if (!line || (key && !station)) {panel.hidden=true;selected=null;return;}
    selected=[id,key];
    mark(id,key);
    const close=action('×',()=>{
      panel.hidden=true;selected=null;
      host.querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
      mark();
    });
    close.setAttribute('aria-label','Close details');
    const header=el('div','','floor-detail-head');
    header.append(el('span',station?line.label:'Production line','eyebrow'),close);
    const title=el('h3',station?.label || line.label);
    panel.replaceChildren(header,title);
    const current=line.items.filter(item=>item.stageId===key && isOpen(item));
    const active=current.length ? current : line.items.filter(isOpen);
    const recent=active.length ? active : line.items.slice(0,3);
    if (recent.length) panel.append(el('h4',current.length?'At this station':active.length?'Open runs on this line':'Recent runs on this line'));
    for (const item of recent) {
      if (!item.runId && !item.job) continue;
      const button=action('',()=>navigatePlot(item));
      button.classList.add('floor-order');
      button.dataset.state=item.status;
      button.append(el('small',item.statusLabel),el('strong',item.title || 'Order'));
      if (item.question && isOpen(item)) button.append(el('span',item.question));
      button.append(el('b',runAction(item)+' →'));
      panel.append(button);
    }
    const routing=el('details','');
    routing.open=!recent.length;
    routing.append(el('summary',station?'Routing & transitions':'Stations'));
    if (line.id.startsWith('workflow:') && !station) {
      routing.append(el('code',line.id.slice(9)));
    }
    if (station?.paths) routing.append(el('code',station.paths.join(', ')));
    if (station?.destination && lookup.has(station.destination) && !Object.values(station.next).includes(station.destination)) {
      routing.append(action('→ '+lookup.get(station.destination).label,()=>select(station.destination)));
    }
    const list=el('div','','floor-detail-list');
    const steps = station ? Object.entries(station.next).map(([result,to])=>[outcome(result),to]) :
      line.stations.map((s,i)=>[String(i+1).padStart(2,'0'),s.id]);
    for (const [label,to] of steps) {
      const target=line.stations.find(s=>s.id===to);
      const row=el('div','');
      const dest=lookup.get(to);
      const control=target ? action(target.short,()=>select(id,to)) :
        dest ? action(dest.label,()=>select(to)) : el('strong',terminal.get(to)||to);
      row.append(el('span',label),control);
      list.append(row);
    }
    routing.append(list);
    panel.append(routing);
    const target=targets[id] || targets.feature;
    const label=id==='ideas'?'Open workshop':id==='experiment'?'Open experiment':'Edit line';
    if (target) panel.append(action(label,target.open));
    panel.hidden=false;
    if (focus) { panel.scrollTop=0; close.focus({preventScroll:true}); }
  }
  panel.onkeydown=e=>{if(e.key==='Escape') panel.querySelector('button')?.click();};
  renderFloor(host,model,(id,key)=>{
    const matches=lookup.get(id).items.filter(item=>isOpen(item) && (!key || item.stageId===key));
    if (matches.length===1) {
      selected=[id,key];
      panel.hidden=true;
      return navigatePlot(matches[0]);
    }
    select(id,key);
  });
  if (selected) select(...selected,false);
  else mark();
  const toggle=$('floor-toggle');
  function toggleFloor(open) {
    $('floor-map').hidden=!open;
    toggle.textContent=open?'Hide map':'Show map';
    toggle.setAttribute('aria-expanded',String(open));
  }
  toggle.onclick=()=>toggleFloor($('floor-map').hidden);
  if (changed) toggleFloor(true);
  $('floor-history').onclick=()=>{
    const destination=$('runs-content').querySelector('.run-link') ? $('runs-content') : $('runs-attention').querySelector('.run-link');
    destination?.focus();
    destination?.scrollIntoView({block:'start'});
  };
  return id=>{
    toggleFloor(true);
    select(id);
    host.querySelector('.ff-line[aria-pressed=true]')?.scrollIntoView({block:'center',inline:'center'});
    panel.scrollIntoView({block:'nearest'});
  };
}
