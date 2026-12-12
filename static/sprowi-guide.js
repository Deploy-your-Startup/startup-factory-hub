import {sprowiFigure} from './sprowi-figure.js';

const priority = {waiting:0, interrupted:1, running:2, passed:3, pending:4};
const clamp = (n, low, high) => Math.max(low, Math.min(n, high));
const distance = (a,b) => Math.hypot(b.x-a.x, b.y-a.y);

function greeting(halls, hasIdeas) {
  const first = halls[0];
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

// Project a stop just outside the plot onto the central walkway. Approach the
// back row from the right and the front from the left to keep the hall visible.
function stopAt(link, belt) {
  const corners = link.querySelector('.plate').points;
  const [a,b,c] = [0,1,3].map(i => corners.getItem(i));
  const back = turnAt(a.x,a.y,belt).y > a.y;
  const side = back ? 1.14 : -.14;
  const x = (a.x+c.x)/2 + (b.x-a.x)*side;
  const y = (a.y+c.y)/2 + (b.y-a.y)*side;
  return {x,y,turn:turnAt(x,y,belt),back};
}

function turnAt(x,y,belt) {
  const a = belt.getItem(0), b = belt.getItem(1);
  const slope = (b.y-a.y)/(b.x-a.x);
  const dx = (y-a.y-slope*(x-a.x))/(2*slope);
  return {x:x+dx,y:y-slope*dx};
}

export function createFloorGuide(host, showSector) {
  const stage = document.createElement('div');
  stage.className = 'sprowi-stage';
  host.before(stage);
  stage.append(host);
  const guide = document.createElement('div');
  guide.className = 'sprowi-guide';
  guide.innerHTML = `
    <button class="sprowi-avatar" type="button" aria-controls="sprowi-bubble" aria-label="Mit Sprowi sprechen">
      <svg class="sprowi-character" viewBox="0 0 72 100" aria-hidden="true">${sprowiFigure()}</svg>
    </button>
    <section id="sprowi-bubble" aria-label="Sprowi, Hub-Leiter">
      <div class="sprowi-byline"><strong>Sprowi</strong><small>Hub-Leiter</small>
        <button type="button" aria-label="Sprechblase schließen" class="sprowi-close">×</button>
      </div>
      <p aria-live="polite"></p>
      <div class="sprowi-options">
        <button type="button" class="sprowi-tour"></button>
        <button type="button" class="sprowi-action"></button>
      </div>
    </section>`;
  stage.append(guide);
  const avatar = guide.querySelector('.sprowi-avatar'), figure = guide.querySelector('svg');
  const bubble = guide.querySelector('section'), message = guide.querySelector('p');
  const tour = guide.querySelector('.sprowi-tour'), action = guide.querySelector('.sprowi-action');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let svg, home, current, position, frame, halls = [], hasIdeas, target, link;
  let plots = [], sector = 0, sectorSize, started = false;

  function place(point, follow = false) {
    position = point;
    const box = svg.viewBox.baseVal;
    const scale = svg.clientWidth/box.width;
    const x = (point.x-box.x)*scale;
    if (follow && host.scrollWidth > host.clientWidth) {
      host.scrollLeft = clamp(x-host.clientWidth*.35, 0, host.scrollWidth-host.clientWidth);
    }
    const left = x + Math.max(0,host.clientWidth-svg.clientWidth)/2 - host.scrollLeft;
    guide.style.setProperty('--sx', clamp(left, 36, host.clientWidth-36)+'px');
    guide.style.setProperty('--sy', (point.y-box.y)*scale+'px');
  }

  function arrive() {
    cancelAnimationFrame(frame);
    guide.classList.remove('walking');
    place(current, true);
    figure.dataset.facing = current.back ? 'left' : 'right';
    figure.dataset.pose = 'wave';
  }

  function walk(next, intro = false) {
    cancelAnimationFrame(frame);
    const route = intro ? [{x:home.x+92,y:home.y-53},home]
      : [position,current.turn,next.turn,next];
    current = next;
    if (reduced.matches || !host.clientWidth) return arrive();
    const path = route.filter((p,i) => !i || distance(p,route[i-1]) > 1);
    if (path.length < 2) return arrive();
    const duration = path.slice(1).map((p,i) => distance(p,path[i])*4.8);
    guide.classList.add('walking');
    figure.dataset.pose = 'walking';
    let start = performance.now(), step = 0;
    function tick(now) {
      if (reduced.matches || !host.clientWidth) return arrive();
      while (now-start >= duration[step]) {
        start += duration[step++];
        if (step === duration.length) return arrive();
      }
      const a = path[step], b = path[step+1], t = clamp((now-start)/duration[step],0,1);
      figure.dataset.facing = b.x > a.x ? 'right' : 'left';
      place({x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t}, true);
      frame = requestAnimationFrame(tick);
    }
    tick(start);
  }

  function describe() {
    const index = halls.indexOf(target);
    guide.querySelector('small').textContent = target ? 'Halle '+(index+1)+' / '+halls.length : 'Hub-Leiter';
    guide.classList.toggle('visiting', !!target);
    tour.hidden = !halls.length;
    tour.textContent = !target ? 'Rundgang' : index < halls.length-1 ? 'Weiter →' : 'Zum Eingang';
    if (target) {
      message.textContent = report(target);
      action.textContent = target.runId || target.job ? 'Lauf öffnen' : 'Halle öffnen';
    } else {
      message.textContent = greeting(halls, hasIdeas);
      action.textContent = hasIdeas ? 'Ideen holen' : 'Neue Factory';
    }
    avatar.setAttribute('aria-expanded', String(!bubble.hidden));
  }

  function select(plot) {
    target = plot;
    if (!target) halls.sort((a,b) => priority[a.status]-priority[b.status]);
    const index = plots.indexOf(target);
    if (target && Math.floor(index/sectorSize) !== sector) {
      // Changing sector rebuilds the SVG and its plot objects. The next update
      // resolves this same hall by ID against the newly rendered links.
      showSector(Math.floor(index/sectorSize));
      return;
    }
    link?.removeAttribute('data-sprowi');
    link = target && host.querySelectorAll('.campus-plot')[index%sectorSize];
    link?.setAttribute('data-sprowi','');
    describe();
    const next = link ? stopAt(link, svg.querySelector('.belt-base').points) : home;
    guide.classList.toggle('back-row',!!next.back);
    if (distance(next, current)>1) walk(next);
  }

  function toggle() {
    bubble.hidden = !bubble.hidden;
    avatar.setAttribute('aria-expanded', String(!bubble.hidden));
    if (bubble.hidden && target) select(null);
    if (!bubble.hidden) {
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
  tour.onclick = () => select(halls[halls.indexOf(target)+1]);
  action.onclick = () => {
    if (target) link.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));
    else document.getElementById(hasIdeas ? 'portfolio-ideas' : 'home-new-factory').click();
  };

  function layout() {
    if (!svg || !host.clientWidth) return;
    if (!started) {
      started = true;
      walk(home,true);
    } else place(position,true);
  }
  // Long names or zoom can add lines to the speech bubble. Reserve the
  // extra space above the floor so the activity links remain reachable.
  new ResizeObserver(() => {
    stage.style.setProperty('--extra', Math.max(0, bubble.offsetHeight - 162)+'px');
  }).observe(bubble);
  new ResizeObserver(layout).observe(host);
  host.addEventListener('scroll', () => { if (position) place(position); });
  return {
    update(all, page, size) {
      plots = all;
      sectorSize = size;
      sector = page;
      // While touring, follow the original route across live status changes.
      // Newly connected halls join at the end. At the entrance reprioritize.
      const previous = new Map(halls.map((p,i) => [p.id,i]));
      halls = plots.filter(p => p.id && !p.discovery);
      if (target) halls.sort((a,b) => (previous.get(a.id) ?? previous.size)-(previous.get(b.id) ?? previous.size));
      hasIdeas = plots.some(p => p.discovery && p.ideaCount > 0);
      svg = host.querySelector('.campus-svg');
      const origin = svg.querySelector('.sprowi-floor').transform.baseVal.getItem(0).matrix;
      home = {x:origin.e+16, y:origin.f+9, turn:turnAt(origin.e+16,origin.f+9,svg.querySelector('.belt-base').points)};
      current ||= home;
      const selected = target && halls.find(p => p.id===target.id);
      const visible = selected && Math.floor(plots.indexOf(selected)/size) === page;
      select(visible ? selected : null);
      layout();
    }
  };
}
