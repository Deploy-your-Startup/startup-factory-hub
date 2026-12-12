import {sprowiFigure} from './sprowi-figure.js';

const priority = {waiting:0, interrupted:1, running:2, passed:3, pending:4};
const clamp = (n, low, high) => Math.max(low, Math.min(n, high));
const distance = (a,b) => Math.hypot(b.x-a.x, b.y-a.y);

function greeting(halls, hasIdeas) {
  const first = halls[0]?.plot;
  if (!first) return 'Hier ist noch Platz für deine erste Factory. Was möchtest du bauen?';
  if (first.status === 'waiting') return first.label + (first.statusLabel === 'Antwort nötig'
    ? ' hat eine Frage an dich. Ich zeige dir, wo.' : ' wartet auf deine Freigabe. Gehen wir hin?');
  if (first.status === 'interrupted') return 'Bei ' + first.label + ' hat ein Lauf angehalten. Schauen wir nach?';
  if (hasIdeas) return 'Ich habe Ideen für dich. Wollen wir eine davon in eine Factory bringen?';
  if (first.status === 'running') return first.label + ' arbeitet gerade. Komm mit auf einen Rundgang!';
  return 'Wollen wir zusammen nachsehen, was in den Hallen los ist?';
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
export function createFloorGuide({host, reveal, open}) {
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

  function stop() {
    if (!target || host.hidden) return home;
    const plate = link.querySelector('.plate').getBoundingClientRect();
    const board = host.getBoundingClientRect(), origin = dock.getBoundingClientRect();
    const scale = clamp(plate.width / 185, .42, .94);
    const height = origin.height * scale, margin = origin.width * scale / 2;
    const left = plate.left - board.left > margin || plate.right > board.right - margin;
    return {
      x:clamp(left ? plate.left : plate.right, board.left+margin, board.right-margin) - origin.left - origin.width/2,
      y:clamp(plate.bottom - plate.height*.24, board.top+height, board.bottom) - origin.bottom,
      facing:left ? 'right' : 'left', scale
    };
  }

  function place(point) {
    position = point;
    avatar.style.transform = 'translate('+point.x+'px,'+point.y+'px) scale('+point.scale+')';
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
    const duration = clamp(distance(from,next)*2.1, 360, 1500);
    guide.classList.add('walking');
    figure.dataset.pose = 'walking';
    figure.dataset.facing = next.x < from.x ? 'left' : 'right';
    function tick(now) {
      if (reduced.matches || !dock.clientWidth || now >= start+duration) return arrive();
      const t = Math.max(0, (now-start)/duration);
      const mix = key => from[key] + (next[key]-from[key])*t;
      place({x:mix('x'), y:mix('y'), scale:mix('scale')});
      frame = requestAnimationFrame(tick);
    }
    tick(start);
  }

  function layout(animate = false) {
    const next = target && (host.hidden ? target.row : target.link);
    if (link !== next) {
      guide.classList.toggle('visiting', !!target && !host.hidden);
      link?.removeAttribute('data-sprowi');
      link = next;
      link?.setAttribute('data-sprowi','');
    }
    if (!dock.clientWidth) return;
    const point = stop();
    if (!destination) {
      animate = true;
      position = {x:88, y:-40, scale:1};
    } else if (distance(point,destination) < .1 && point.scale === destination.scale) return;
    destination = point;
    if (animate && !reduced.matches && distance(position,point) > 1) walk(point);
    else arrive();
  }

  function describe() {
    const index = halls.indexOf(target);
    guide.querySelector('small').textContent = target ? 'Halle '+(index+1)+' / '+halls.length : 'Hub-Leiter';
    tour.hidden = !halls.length;
    tour.textContent = !target ? 'Rundgang' : index < halls.length-1 ? 'Weiter →' : 'Zum Eingang';
    if (target) {
      const plot = target.plot;
      const multiple = plot.entries.length > 1;
      message.textContent = multiple ? plot.label+' hat '+plot.entries.length+' Läufe. '+
        (plot.openCount === 1 ? 'Einer ist noch offen.' : plot.openCount ? plot.openCount+' sind noch offen.' : 'Alle sind beendet.') : report(plot);
      action.textContent = multiple ? 'Läufe ansehen' : plot.runId || plot.job ? 'Lauf öffnen' : 'Halle öffnen';
    } else {
      message.textContent = noResults ? 'Keine Halle passt zum aktuellen Filter.' : greeting(halls, hasIdeas);
      action.textContent = hasIdeas ? 'Ideen holen' : 'Neue Factory';
    }
    avatar.setAttribute('aria-expanded', String(!bubble.hidden));
  }

  function select(item, animate = false) {
    target = item;
    if (!target) halls.sort((a,b) => priority[a.plot.status]-priority[b.plot.status]);
    describe();
    layout(animate);
  }

  function toggle() {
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
    if (event.key === 'Escape' && !bubble.hidden) toggle();
  };
  tour.onclick = () => {
    const next = halls[halls.indexOf(target)+1];
    if (next) reveal(next);
    select(next,true);
  };
  action.onclick = () => {
    if (target) open(target.plot);
    else document.getElementById(hasIdeas ? 'portfolio-ideas' : 'home-new-factory').click();
  };
  new ResizeObserver(() => layout()).observe(dock);
  return {
    layout,
    setIdeas(value) {
      if (hasIdeas === value) return;
      hasIdeas = value;
      describe();
    },
    update(visible, total) {
      // Keep the order while touring, even when a run changes status. New
      // halls join at the end. At the entrance reprioritize the visible set.
      const previous = new Map(halls.map((item,i) => [item.plot.id,i]));
      halls = visible;
      noResults = total > 0 && !halls.length;
      const selected = target && halls.find(item => item.plot.id === target.plot.id);
      if (selected) halls.sort((a,b) => (previous.get(a.plot.id) ?? previous.size)-(previous.get(b.plot.id) ?? previous.size));
      select(selected);
    }
  };
}
