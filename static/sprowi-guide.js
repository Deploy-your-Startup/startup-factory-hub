import {sprowiFigure} from './sprowi-figure.js';
import {createDesk,byPriority} from './sprowi-desk.js';
import {createAlerts} from './sprowi-alerts.js';

const clamp = (n, low, high) => Math.max(low, Math.min(n, high));
const distance = (a,b) => Math.hypot(b.x-a.x, b.y-a.y);

function greeting(halls, hasIdeas, announcement) {
  const first = halls[0]?.plot;
  if (!first) return 'Hier ist noch Platz für deine erste Fabrik. Was möchtest du bauen?';
  if (announcement === first.id) {
    const urgent = halls.filter(({plot})=>['waiting','interrupted'].includes(plot.status)).length;
    if (urgent > 1) return urgent+' Fabriken brauchen dich. Ich zeige dir, wo du anfangen kannst.';
    return 'Es gibt Neuigkeiten. Soll ich dich direkt zur Fabrik bringen?';
  }
  if (first.status === 'waiting') return first.label + (first.statusLabel === 'Antwort nötig'
    ? ' hat eine Frage an dich. Ich zeige dir, wo.' : ' wartet auf deine Freigabe. Gehen wir hin?');
  if (first.status === 'interrupted') return 'Bei ' + first.label + ' hat ein Lauf angehalten. Schauen wir nach?';
  if (hasIdeas) return 'Ich habe Ideen für dich. Wollen wir eine davon in deiner Fabrik ausprobieren?';
  if (first.status === 'running') return first.label + ' arbeitet gerade. Komm mit auf einen Rundgang!';
  return 'Wollen wir zusammen nachsehen, was in den Fabriken los ist?';
}

function report({label, status, statusLabel}) {
  if (status === 'waiting') return statusLabel === 'Antwort nötig'
    ? 'Bei ' + label + ' ist eine Frage offen. Magst du sie beantworten?'
    : 'Hier bei ' + label + ' kannst du jetzt den Plan prüfen.';
  if (status === 'running') return label + ' arbeitet gerade. Möchtest du den Lauf sehen?';
  if (status === 'interrupted') return 'Der Lauf bei ' + label + ' hat angehalten. Schauen wir in den Bericht?';
  if (status === 'passed') return 'Das Ergebnis für ' + label + ' ist da. Wollen wir es ansehen?';
  if (statusLabel === 'Repository verbinden') return 'Bei ' + label + ' fehlt noch die Verbindung zum Repository.';
  if (statusLabel === 'Bereit') return label + ' ist bereit für einen neuen Auftrag.';
  return label + ' · ' + statusLabel;
}

// The controls stay outside the camera, so the tour never intercepts board
// gestures. Only the figure moves, using the current on-screen plot position.
export function createFloorGuide({host, reveal, open, showAll, campus}) {
  const guide = document.createElement('div');
  guide.className = 'sprowi-guide';
  guide.innerHTML = `
    <div class="sprowi-dock">
      <button class="sprowi-avatar" type="button" aria-controls="sprowi-bubble" aria-label="Mit Sprowi sprechen">
        <svg class="sprowi-character" viewBox="0 0 72 100" aria-hidden="true">${sprowiFigure()}</svg>
      </button>
    </div>
    <section id="sprowi-bubble" aria-label="Sprowi, Hub-Leiter">
      <div class="sprowi-byline"><strong>Sprowi</strong><small>Hub-Leiter</small></div>
      <p aria-live="polite"></p>
      <div class="sprowi-options">
        <button type="button" class="sprowi-ask" aria-label="Sprowi fragen" aria-haspopup="dialog">Sprowi fragen <kbd aria-hidden="true">/</kbd></button>
        <button type="button" class="sprowi-tour"></button>
        <button type="button" class="sprowi-action"></button>
      </div>
      <button type="button" aria-label="Sprechblase schließen" class="sprowi-close">×</button>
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
    guide, visit, inspect, hasIdeas:()=>hasIdeas,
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
    guide.querySelector('small').textContent = route ? 'Kontrollgang '+(route.indexOf(target?.plot.id)+1)+' / '+route.length :
      target ? 'Fabrik '+(index+1)+' / '+halls.length : 'Hub-Leiter';
    tour.hidden = !halls.length;
    tour.textContent = route ? 'Anhalten' : !target ? 'Rundgang' : index < halls.length-1 ? 'Weiter →' : 'Zum Eingang';
    if (target) {
      const plot = target.plot;
      const multiple = plot.entries.length > 1;
      message.textContent = multiple ? plot.label+' hat '+plot.entries.length+' Läufe. '+
        (plot.openCount === 1 ? 'Einer ist noch offen.' : plot.openCount ? plot.openCount+' sind noch offen.' : 'Alle sind beendet.') : report(plot);
      action.textContent = multiple ? 'Läufe ansehen' : plot.overview ? 'Produktionslinien ansehen' : plot.runId || plot.job ? 'Lauf öffnen' : 'Fabrik öffnen';
    } else {
      if (recap && halls.length) {
        const urgent = halls.filter(({plot})=>['waiting','interrupted'].includes(plot.status));
        message.textContent = urgent.length ? 'Kontrollgang beendet. '+(urgent.length===1 ? 'Eine Fabrik braucht dich.' : urgent.length+' Fabriken brauchen dich.')+
          ' Fang bei '+urgent[0].plot.label+' an.' : 'Kontrollgang beendet. Momentan braucht keine Fabrik deine Entscheidung.';
      } else message.textContent = noResults ? 'Keine Fabrik passt zum aktuellen Filter.' : greeting(halls, hasIdeas,alerts.currentId);
      action.textContent = hasIdeas ? 'Ideen holen' : 'Neue Fabrik';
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
      open(target.plot);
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
