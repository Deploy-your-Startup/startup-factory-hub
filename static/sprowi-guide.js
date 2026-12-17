import {priorityRun,runAction} from './run-actions.js';
import {sprowiFigure} from './sprowi-figure.js';
import {createDesk,byPriority} from './sprowi-desk.js';
import {createAlerts} from './sprowi-alerts.js';

const clamp = (n, low, high) => Math.max(low, Math.min(n, high));
const distance = (a,b) => Math.hypot(b.x-a.x, b.y-a.y);

function greeting(halls, hasIdeas, announcement) {
  const first = halls[0]?.plot;
  if (!first) return 'There is still room here for your first factory. What would you like to build?';
  if (announcement === first.id) {
    const urgent = halls.filter(({plot})=>['waiting','interrupted'].includes(plot.status)).length;
    if (urgent > 1) return urgent+' factories need you. I will show you where to start.';
    return 'There is news. Shall I take you straight to the factory?';
  }
  if (first.status === 'waiting') return first.label + (first.statusLabel === 'Answer needed'
    ? ' has a question for you. I will show you where.' : ' is waiting for your approval. Shall we go there?');
  if (first.status === 'interrupted') return 'At ' + first.label + ', a run has stopped. Shall we take a look?';
  if (hasIdeas) return 'I have ideas for you. Shall we try one in your factory?';
  if (first.status === 'running') return first.label + ' is working right now. Join me on a tour!';
  return 'Shall we check together what is going on in the factories?';
}

function report({label, status, statusLabel}) {
  if (status === 'waiting') return statusLabel === 'Answer needed'
    ? 'At ' + label + ', a question is open. Would you like to answer it?'
    : 'Here at ' + label + ', you can review the plan now.';
  if (status === 'running') return label + ' is working right now. Would you like to see the run?';
  if (status === 'interrupted') return 'The run at ' + label + ' has stopped. Shall we look at the report?';
  if (status === 'passed') return 'The result for ' + label + ' is ready. Shall we look at it?';
  if (statusLabel === 'Connect repository') return 'At ' + label + ', the repository connection is still missing.';
  if (statusLabel === 'Ready') return label + ' is ready for a new order.';
  return label + ' · ' + statusLabel;
}

// The controls stay outside the camera, so the tour never intercepts board
// gestures. Only the figure moves, using the current on-screen plot position.
export function createFloorGuide({host, reveal, open, showAll, campus}) {
  const guide = document.createElement('div');
  guide.className = 'sprowi-guide';
  guide.innerHTML = `
    <div class="sprowi-dock">
      <button class="sprowi-avatar" type="button" aria-controls="sprowi-bubble" aria-label="Talk to Sprowi">
        <svg class="sprowi-character" viewBox="0 0 72 100" aria-hidden="true">${sprowiFigure()}</svg>
      </button>
    </div>
    <section id="sprowi-bubble" aria-label="Sprowi, Hub lead">
      <div class="sprowi-byline"><strong>Sprowi</strong><small>Hub lead</small></div>
      <p aria-live="polite"></p>
      <div class="sprowi-options">
        <button type="button" class="sprowi-ask" aria-label="Ask Sprowi" aria-haspopup="dialog">Ask Sprowi <kbd aria-hidden="true">/</kbd></button>
        <button type="button" class="sprowi-tour"></button>
        <button type="button" class="sprowi-action"></button>
      </div>
      <button type="button" aria-label="Close speech bubble" class="sprowi-close">×</button>
    </section>`;
  host.closest('.board-stage').after(guide);
  const dock = guide.querySelector('.sprowi-dock');
  const avatar = guide.querySelector('.sprowi-avatar'), figure = guide.querySelector('svg');
  const bubble = guide.querySelector('section'), message = guide.querySelector('p');
  const tour = guide.querySelector('.sprowi-tour'), action = guide.querySelector('.sprowi-action');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const home = {x:0, y:0, scale:1};
  let halls = [], target, link, hasIdeas = false, noResults = false;
  let position = home, destination, frame;
  let board = new Map(), route, timer, recap;
  const ask = guide.querySelector('.sprowi-ask');
  const desk = createDesk({
    guide, visit(id,direct) {
      const plot=board.get(id)?.plot;
      if (!direct || !plot?.entries?.length) return visit(id);
      alerts.acknowledge(id);
      open(priorityRun(plot) || plot);
    }, inspect, hasIdeas:()=>hasIdeas,
    ideas:()=>document.getElementById('portfolio-ideas').click()
  });
  const alerts = createAlerts(guide, visit, describe);
  const callout = document.createElement('span');
  callout.className = 'sprowi-caption';
  callout.setAttribute('aria-hidden','true');
  callout.hidden = true;
  host.append(callout);
  ask.onclick = () => {
    cancelInspection();
    desk.show();
  };
  document.addEventListener('keydown', event => {
    if (event.key !== '/' || event.metaKey || event.ctrlKey || event.altKey || event.isComposing ||
        !guide.clientWidth || document.querySelector('dialog[open]') ||
        event.target.closest('input,textarea,select,[contenteditable]')) return;
    event.preventDefault();
    ask.click();
  });

  function visit(id, automatic = false) {
    if (!automatic) cancelInspection();
    const item = board.get(id);
    if (!item) return;
    if (!halls.includes(item)) showAll();
    bubble.hidden = false;
    if (!automatic) alerts.acknowledge(id);
    reveal(item);
    select(item,true);
    if (!automatic) action.focus({preventScroll:true});
  }

  // A requested inspection is bounded. Look at up to three priority halls,
  // then come back with the current status. Never advance during another task.
  function inspect() {
    if (!board.size) return;
    if (halls.length !== board.size) showAll();
    route = [...board.values()].sort(byPriority).slice(0,3).map(item=>item.plot.id);
    inspectStop(0);
    tour.focus({preventScroll:true});
  }

  function inspectStop(index) {
    if (!route || !guide.clientWidth || document.hidden || document.querySelector('dialog[open]')) {
      cancelInspection();
      return;
    }
    if (index >= route.length) {
      route = null;
      recap = true;
      select(null,true);
      return;
    }
    const id = route[index];
    if (!board.has(id)) return cancelInspection();
    visit(id,true);
    timer = setTimeout(()=>inspectStop(index+1),reduced.matches ? 3600 : 4400);
  }

  function cancelInspection() {
    clearTimeout(timer);
    if (route) {
      route = null;
      describe();
    }
  }
  document.addEventListener('visibilitychange', () => { if (document.hidden) cancelInspection(); });
  host.closest('.home-ground').addEventListener('pointerdown', event=>{
    if (!guide.contains(event.target)) cancelInspection();
  });

  function stop() {
    if (campus.active) return campus.stop(link, dock);
    if (!target || host.hidden) return home;
    const plate = link.querySelector('.plate').getBoundingClientRect();
    const board = host.getBoundingClientRect(), origin = dock.getBoundingClientRect();
    // The board also changes the factory SVG's aspect fit at detail levels.
    // Sprowi is 100 drawing units tall, independent of the dock's CSS size.
    const scale = link.querySelector('.mf-factory').getScreenCTM().a * 100 / origin.height;
    const height = origin.height * scale, margin = origin.width * scale / 2;
    // Keep the same side when the plate crosses the viewport edge.
    return {
      x:clamp(plate.left, board.left+margin, board.right-margin) - origin.left - origin.width/2,
      y:clamp(plate.bottom - plate.height*.24, board.top+height, board.bottom) - origin.bottom,
      facing:'right', scale
    };
  }

  function place(point) {
    position = point;
    avatar.style.transform = 'translate('+point.x+'px,'+point.y+'px) scale('+point.scale+')';
    if (campus.active) campus.place(point,guide);
  }

  function arrive() {
    cancelAnimationFrame(frame);
    guide.classList.remove('walking');
    place(destination);
    figure.dataset.facing = destination.facing || 'right';
    figure.dataset.pose = 'wave';
  }

  function walk(next) {
    cancelAnimationFrame(frame);
    const start = performance.now(), from = position;
    const path = from.turn && next.turn && distance(from.turn,next.turn)>28 ?
      [from,from.turn,next.turn,next] : [from,next];
    const lengths = path.slice(1).map((end,i)=>distance(path[i],end));
    const length = lengths.reduce((a,b)=>a+b);
    const duration = clamp(length*2.1, 360, path.length>2 ? 1850 : 1500);
    guide.classList.add('walking');
    figure.dataset.pose = 'walking';
    function tick(now) {
      if (reduced.matches || !dock.clientWidth || now >= start+duration) return arrive();
      let travelled = length*Math.max(0, (now-start)/duration), i = 0;
      while (i<lengths.length-1 && travelled>=lengths[i]) travelled -= lengths[i++];
      const a = path[i], b = path[i+1], t = travelled/(lengths[i] || 1);
      figure.dataset.facing = b.x < a.x ? 'left' : 'right';
      const mix = key => a[key] + (b[key]-a[key])*t;
      place({x:mix('x'), y:mix('y'), scale:mix('scale')});
      frame = requestAnimationFrame(tick);
    }
    tick(start);
  }

  function layout(animate = false) {
    const next = target && (campus.active ? campus.find(target.plot.id) : host.hidden ? target.row : target.link);
    if (link !== next) {
      guide.classList.toggle('visiting', !!next && (!host.hidden || campus.active));
      link?.removeAttribute('data-sprowi');
      link = next;
      link?.setAttribute('data-sprowi','');
    }
    if (!dock.clientWidth || (campus.active && !campus.ready())) return;
    const point = stop();
    callout.hidden = !target || host.hidden;
    if (!callout.hidden) {
      const {plot} = target;
      const stage = plot.labels?.[plot.stations.indexOf('running')];
      const caption = plot.status === 'running' && stage ? stage : plot.statusLabel;
      const box = host.getBoundingClientRect(), origin = dock.getBoundingClientRect();
      const x = point.x + origin.left + origin.width/2 - box.left;
      const y = point.y + origin.bottom - box.top - origin.height*point.scale - 10;
      callout.hidden = !caption || y < 36 || x < 76 || x > box.width - 76;
      callout.textContent = caption;
      callout.dataset.state = plot.status;
      callout.style.left = x+'px';
      callout.style.top = y+'px';
    }
    if (!destination) {
      animate = true;
      position = {x:point.x+88, y:point.y-40, scale:point.scale};
    } else if (distance(point,destination) < .1 && point.scale === destination.scale) return;
    destination = point;
    if (animate && !reduced.matches && distance(position,point) > 1) walk(point);
    else arrive();
  }

  function describe() {
    const index = halls.indexOf(target);
    guide.classList.toggle('inspecting',!!route);
    guide.querySelector('small').textContent = route ? 'Inspection round '+(route.indexOf(target?.plot.id)+1)+' / '+route.length :
      target ? 'Factory '+(index+1)+' / '+halls.length : 'Hub lead';
    tour.hidden = !halls.length;
    tour.textContent = route ? 'Pause' : !target ? 'Tour' : index < halls.length-1 ? 'Next →' : 'To the entrance';
    if (target) {
      const plot = target.plot;
      const multiple = plot.entries.length > 1;
      message.textContent = multiple ? plot.label+' has '+plot.entries.length+' runs. '+
        (plot.openCount === 1 ? 'One is still open.' : plot.openCount ? plot.openCount+' are still open.' : 'All have ended.') : report(plot);
      const entry=priorityRun(plot);
      action.textContent = entry ? runAction(entry) : multiple ? 'View runs' : plot.overview ? 'View production lines' : plot.runId || plot.job ? 'Open run' : 'Open factory';
    } else {
      if (recap && halls.length) {
        const urgent = halls.filter(({plot})=>['waiting','interrupted'].includes(plot.status));
        message.textContent = urgent.length ? 'Inspection round finished. '+(urgent.length===1 ? 'One factory needs you.' : urgent.length+' factories need you.')+
          ' Start with '+urgent[0].plot.label+'.' : 'Inspection round finished. No factory needs your decision right now.';
      } else message.textContent = noResults ? 'No factory matches the current filter.' : greeting(halls, hasIdeas,alerts.currentId);
      action.textContent = hasIdeas ? 'Get ideas' : 'New factory';
    }
    avatar.setAttribute('aria-expanded', String(!bubble.hidden));
  }

  function select(item, animate = false) {
    target = item;
    if (target) recap = false;
    if (!target) halls.sort(byPriority);
    describe();
    layout(animate);
  }

  function toggle() {
    cancelInspection();
    bubble.hidden = !bubble.hidden;
    if (bubble.hidden) select(null);
    else {
      describe();
      figure.dataset.pose = 'idle';
      requestAnimationFrame(() => { if (!guide.classList.contains('walking')) figure.dataset.pose = 'wave'; });
    }
    avatar.focus({preventScroll:true});
  }
  avatar.onclick = toggle;
  guide.querySelector('.sprowi-close').onclick = toggle;
  guide.onkeydown = event => {
    if (event.key === 'Escape' && !event.target.closest('dialog') && !bubble.hidden) toggle();
  };
  tour.onclick = () => {
    if (route) return cancelInspection();
    const next = halls[halls.indexOf(target)+1];
    if (next) {
      alerts.acknowledge(next.plot.id);
      reveal(next);
    }
    select(next,true);
  };
  action.onclick = () => {
    cancelInspection();
    if (target) {
      alerts.acknowledge(target.plot.id);
      open(priorityRun(target.plot) || target.plot);
    }
    else document.getElementById(hasIdeas ? 'portfolio-ideas' : 'home-new-factory').click();
  };
  const resize = new ResizeObserver(() => layout());
  resize.observe(dock);
  resize.observe(guide);
  return {
    layout,
    resetStop() { cancelInspection(); select(null); },
    setIdeas(value) {
      if (hasIdeas === value) return;
      hasIdeas = value;
      describe();
    },
    update(visible, items) {
      if (items !== board) recap = false;
      board = items;
      alerts.update(items);
      desk.update(items.values());
      // Keep the order while touring, even when a run changes status. New
      // halls join at the end. At the entrance reprioritize the visible set.
      const previous = new Map(halls.map((item,i) => [item.plot.id,i]));
      // The guide orders its itinerary by urgency, independently of plot order.
      halls = [...visible];
      noResults = items.size > 0 && !halls.length;
      const selected = target && halls.find(item => item.plot.id === target.plot.id);
      if (!selected && route) cancelInspection();
      if (selected) halls.sort((a,b) => (previous.get(a.plot.id) ?? previous.size)-(previous.get(b.plot.id) ?? previous.size));
      select(selected);
    }
  };
}
