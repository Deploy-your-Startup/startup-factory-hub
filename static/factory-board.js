import {createFloorGuide} from './sprowi-guide.js';
import {createCampus} from './campus.js';
import {miniFactory} from './vendor/dys/hall.mjs';
import {bindBoardGestures} from './board-gestures.js';

const $ = id => document.getElementById(id);
const layoutKey = 'factory-board:layout:v1';
const stepX = 246, stepY = 194;
const valid = n => Number.isFinite(n) && Math.abs(n) < 1e6;
const clamp = (n, low, high) => Math.min(high, Math.max(low,n));

function readLayout() {
  try {
    const saved = new Map(JSON.parse(localStorage.getItem(layoutKey)));
    return new Map([...saved].filter(([,p]) => valid(p?.x) && valid(p?.y)));
  } catch {
    return new Map();
  }
}

// Balanced rows on wide and narrow screens. Freeze the whole layout at the
// first manual move, so a new factory or a status update can't move its peers.
function arrange(ids, width, height, saved) {
  const result = new Map(ids.filter(id => saved.has(id)).map(id => [id, saved.get(id)]));
  const cols = clamp(Math.round(Math.sqrt(ids.length * width/height * stepY/stepX)), 1, ids.length);
  const rows = Math.ceil(ids.length/cols);
  for (let row=0; row<rows; row++) {
    const start = Math.round(row*ids.length/rows);
    const count = Math.round((row+1)*ids.length/rows)-start;
    for (let col=0; col<count; col++) {
      const id = ids[start+col];
      if (result.has(id)) continue;
      // Stagger the rows slightly while leaving room for every hit target.
      const offset = rows>1 && count>1 ? (row%2 ? 1 : -1)*stepX*.14 : 0;
      const x = (col-(count-1)/2)*stepX + offset;
      let y = (row-(rows-1)/2)*stepY;
      while (saved.size && [...result.values()].some(p => Math.abs(x-p.x)<205 && Math.abs(y-p.y)<170)) y+=stepY;
      result.set(id, {x,y});
    }
  }
  return result;
}

function bounds(points) {
  const xs = points.map(p => p.x), ys = points.map(p => p.y);
  const left = Math.min(...xs)-stepX/2, top = Math.min(...ys)-stepY/2;
  const width = Math.max(...xs)+stepX/2-left, height = Math.max(...ys)+stepY/2-top;
  return {left, top, width, height, x:left+width/2, y:top+height/2};
}

// A hall has one primary lamp, but different orders can be active at once.
function matchesStatus(plot, status) {
  if (status === 'all' || status === plot.status) return true;
  return (status === 'waiting' || status === 'running') &&
    plot.entries.some(entry => !entry.previous && entry.status === status);
}

function renderPlot(plot, href) {
  const link = document.createElement('a');
  link.href = href;
  link.dataset.id = plot.id;
  link.dataset.state = plot.status;
  const label = plot.label+' · '+plot.statusLabel+(plot.openCount > 1 ? ' · '+plot.openCount+' offen' : '');
  const multiple = plot.entries.length > 1;
  const count = multiple ? plot.entries.length + ' Läufe' : '';
  link.setAttribute('aria-label', label + (multiple ? ' · '+count+' ansehen' : plot.overview ? ' · Produktionslinien ansehen' : plot.portfolio ? '' : plot.runId ? ' · Aktuellen Lauf öffnen' : ' · Fabrik konfigurieren'));
  link.title = [label, plot.title].filter(Boolean).join(' · ');
  link.innerHTML = '<strong></strong><span class="board-status"></span>';
  link.querySelector('strong').textContent = plot.label;
  link.querySelector('span').textContent = plot.statusLabel;
  if (multiple) {
    const badge = document.createElement('span');
    badge.className = 'run-count';
    badge.textContent = plot.openCount > 1 ? plot.openCount+' offen' : count;
    link.append(badge);
  }
  const row = link.cloneNode(true);
  if (plot.labels.length) {
    const stages = document.createElement('span');
    stages.className = 'board-stages';
    const current = plot.stations.findIndex(state => state !== 'pending');
    const start = clamp(current-1, 0, Math.max(0,plot.stations.length-3));
    for (const [index,label] of plot.labels.entries()) {
      if (index < start || index >= start+3) continue;
      const step = document.createElement('span');
      step.dataset.state = plot.stations[index];
      step.textContent = (index+1)+' · '+label;
      stages.append(step);
    }
    link.append(stages);
  }
  if (plot.title) {
    const task = document.createElement('small');
    task.textContent = plot.title;
    row.append(task);
  }
  link.className = 'campus-plot';
  if (plot.portfolio) link.dataset.project = plot.label;
  else link.dataset.factoryId = plot.id;
  // Only internal station states reach the renderer. Workspace text is plain DOM text.
  link.insertAdjacentHTML('afterbegin', `<svg class="campus-svg" viewBox="-65 -126 315 272" aria-hidden="true">
    <path class="plate" d="M-59 22 57 -45 247 65 131 132Z"/>
    <g class="mf-factory">${miniFactory(plot.stations)}</g>
  </svg>`);
  const point = document.createElement('b');
  point.dataset.state = plot.status;
  return {link, row, point, plot};
}

export function createBoard({plotHref, navigatePlot, saveBoard, toast}) {
  const host = $('home-campus'), world = $('home-world'), list = $('home-list'), yard = $('yard');
  const search = $('home-search'), map = $('home-minimap'), reset = $('home-reset');
  const filters = [...$('home-filters').querySelectorAll('button')];
  let items = new Map(), positions = new Map(), saved = readLayout(), undo = null;
  let visible = [], filter = 'all', focus = null, dragging = false;
  let camera = {x:0, y:0, scale:1, fit:true};
  let extent, mapScale, timer, beforeSearch, pendingPlots;
  const point = id => positions.get(id);
  const snapshot = () => ({...camera, filter, focus, search:search.value, list:!list.hidden, scroll:list.scrollTop,
    scene:campus.active, yardCamera:{...campus.camera}});
  const remember = () => {
    clearTimeout(timer);
    timer = setTimeout(saveBoard, 140);
  };

  const campus = createCampus({
    open(plot) { focus = plot.id; navigatePlot(plot); },
    onMove() { updateZoom(); guide.layout(); remember(); }
  });
  const currentCamera = () => campus.active ? campus.camera : camera;
  const guide = createFloorGuide({
    campus,
    host,
    showAll:fit,
    open(plot) { focus = plot.id; navigatePlot(plot); },
    reveal({plot, link, row}) {
      if (campus.active) return campus.reveal(plot.id);
      if (!list.hidden) {
        row.scrollIntoView({block:'nearest', behavior:'instant'});
        return;
      }
      const rect = link.getBoundingClientRect(), view = host.getBoundingClientRect();
      if (rect.left<view.left || rect.top<view.top || rect.right>view.right || rect.bottom>view.bottom) {
        Object.assign(camera,point(plot.id),{fit:false});
        paint();
        remember();
      }
    }
  });

  function updateMap() {
    const {x,y,scale} = camera;
    const w=host.clientWidth/scale, h=host.clientHeight/scale;
    map.hidden = !extent || visible.length < 2 || camera.fit || host.clientWidth < 650 ||
      (w >= extent.width + 2*Math.abs(x-extent.x) && h >= extent.height + 2*Math.abs(y-extent.y));
    if (map.hidden) return;
    const frame = map.querySelector('i').style;
    frame.left = (x-w/2-extent.left)*mapScale+'px';
    frame.top = (y-h/2-extent.top)*mapScale+'px';
    frame.width = w*mapScale+'px';
    frame.height = h*mapScale+'px';
  }

  function updateZoom() {
    const {scale} = currentCamera();
    $('home-zoom-level').textContent = Math.max(1,Math.round(scale*100))+' %';
    $('home-zoom-in').disabled = scale >= 4;
    $('home-zoom-out').disabled = scale <= minScale();
  }

  function paintYard() {
    if (!campus.active) return;
    campus.paint();
    updateZoom();
    guide.layout();
  }

  function paint() {
    if (campus.active) return paintYard();
    const {x,y,scale} = camera;
    const tx = host.clientWidth/2-x*scale, ty = host.clientHeight/2-y*scale;
    world.style.transform = 'translate('+tx+'px,'+ty+'px) scale('+scale+')';
    host.style.backgroundPosition = tx+'px '+ty+'px';
    const grid = 26 * scale * 2 ** -Math.floor(Math.log2(scale));
    host.style.backgroundSize = grid+'px '+grid+'px';
    host.dataset.detail = scale < .44 ? 'small' : scale < .8 ? 'medium' : scale < 1.9 ? 'full' : 'near';
    host.style.setProperty('--label-scale', Math.min(2.2, 1/scale));
    host.style.setProperty('--detail', clamp((scale-1.3)/.6,0,1));
    updateZoom();
    updateMap();
    guide.layout();
  }

  function positionPlot(id) {
    const {x,y} = point(id);
    items.get(id).link.style.transform = 'translate('+x+'px,'+y+'px) translate(-50%,-50%)';
  }

  function measure() {
    extent = visible.length ? bounds(visible.map(point)) : null;
    if (!extent) return;
    mapScale = Math.min(128/extent.width, 84/extent.height);
    map.style.width = extent.width*mapScale+'px';
    map.style.height = extent.height*mapScale+'px';
    for (const id of visible) {
      const style = items.get(id).point.style;
      style.left = (point(id).x-extent.left)*mapScale+'px';
      style.top = (point(id).y-extent.top)*mapScale+'px';
    }
  }

  function fitScale() {
    return extent ? Math.min(1.65, (host.clientWidth-12)/extent.width, (host.clientHeight-12)/extent.height) : 1;
  }
  function minScale() { return Math.min(.2, campus.active ? campus.fitScale() : fitScale()); }

  function layout() {
    if (!host.clientWidth || !host.clientHeight || dragging) return;
    positions = arrange([...items.keys()],host.clientWidth,host.clientHeight,saved);
    for (const id of items.keys()) positionPlot(id);
    measure();
    if (camera.fit) camera = {x:extent?.x || 0, y:extent?.y || 0, scale:fitScale(), fit:true};
    paint();
  }

  function pan(dx,dy) {
    const view = currentCamera();
    view.x -= dx/view.scale;
    view.y -= dy/view.scale;
    view.fit = false;
    paint();
    remember();
  }

  function zoom(factor, clientX, clientY) {
    const view = currentCamera();
    const rect = (campus.active ? yard : host).getBoundingClientRect();
    const scale = clamp(view.scale*factor,minScale(),4);
    // Keep the same world point under the cursor or the midpoint of the pinch.
    const delta = 1/view.scale - 1/scale;
    view.x += ((clientX ?? rect.left+rect.width/2) - rect.left-rect.width/2)*delta;
    view.y += ((clientY ?? rect.top+rect.height/2) - rect.top-rect.height/2)*delta;
    view.fit = false;
    view.scale = scale;
    paint();
    remember();
  }

  function persist() {
    try {
      if (saved.size) localStorage.setItem(layoutKey, JSON.stringify([...saved]));
      else localStorage.removeItem(layoutKey);
    } catch {
      toast('Der Browser kann diese Anordnung nur bis zum Neuladen behalten.');
    }
    reset.hidden = !saved.size && !undo;
    const action = undo ? 'Zurücksetzen rückgängig machen' : 'Anordnung zurücksetzen';
    reset.querySelector('span').textContent = reset.title = action;
    reset.setAttribute('aria-label',action);
    remember();
  }

  function move(link,dx,dy) {
    const id = link.dataset.id;
    const {x,y} = point(id);
    dragging = true;
    positions.set(id,{x:x+dx/camera.scale, y:y+dy/camera.scale});
    positionPlot(id);
    guide.layout();
  }

  function finish(link, cancelled) {
    if (!link) return;
    dragging = false;
    if (pendingPlots) {
      const plots = pendingPlots;
      pendingPlots = null;
      queueMicrotask(() => setPlots(plots));
    }
    const {x,y} = point(link.dataset.id);
    // Reject a drop that would bury another hall, including hidden search results.
    const blocked = [...positions].some(([id,p]) => id!==link.dataset.id && Math.abs(p.x-x)<158 && Math.abs(p.y-y)<135);
    if (cancelled || blocked || !valid(x) || !valid(y)) {
      if (blocked && !cancelled) toast('Hier steht schon eine Fabrik. Wähle eine freie Fläche.');
      layout();
      return;
    }
    camera.fit = false;
    undo = null;
    saved = new Map(positions);
    measure();
    updateMap();
    persist();
  }

  function applyFilters() {
    const term = search.value.toLowerCase().trim();
    visible = [];
    for (const [id,{link,row,point,plot}] of items) {
      const match = matchesStatus(plot,filter) && plot.label.toLowerCase().includes(term);
      link.hidden = row.hidden = point.hidden = !match;
      if (match) visible.push(id);
    }
    for (const button of filters) {
      const state = button.dataset.filter;
      button.setAttribute('aria-pressed',String(filter === state));
      if (state === 'all') continue;
      const count = [...items.values()].filter(item => matchesStatus(item.plot,state)).length;
      button.hidden = !count && filter !== state;
      button.querySelector('span').textContent = count;
    }
    $('home-no-results').hidden = !items.size || visible.length > 0;
    $('home-feedback').textContent = visible.length+' von '+items.size+' Fabriken';
    layout();
    const matches = visible.map(id => items.get(id));
    if (campus.active) {
      campus.render(matches,items.size > 0 && (term !== '' || filter !== 'all'));
      updateZoom();
    }
    guide.update(matches, items);
  }

  function fit() {
    if (search.value || filter !== 'all') camera.fit = campus.camera.fit = true;
    filter = 'all';
    beforeSearch = null;
    search.value = '';
    currentCamera().fit = true;
    applyFilters();
    remember();
  }

  function setList(enabled, scene = false) {
    campus.setActive(scene);
    host.hidden = enabled || scene;
    list.hidden = !enabled;
    const toggle = $('home-list-toggle');
    toggle.querySelector('span').textContent = enabled ? 'Board' : 'Liste';
    toggle.querySelector('path').setAttribute('d', enabled ?
      'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z' :
      'M8 5h13M8 12h13M8 19h13M3 5h.1M3 12h.1M3 19h.1');
    document.querySelector('.board-footer').hidden = enabled;
    $('home-hint').textContent = scene ? 'Ziehen verschiebt das Gelände · Scrollen zoomt' : 'Ziehen verschiebt Fabrik oder Fläche · Scrollen zoomt';
    if (enabled || scene) map.hidden = true;
    else layout();
    guide.layout();
  }

  function restore(state) {
    if (!state) return;
    beforeSearch = null;
    camera = {x:state.x, y:state.y, scale:state.scale, fit:state.fit};
    filter = state.filter;
    search.value = state.search;
    focus = state.focus;
    setList(state.list,!!state.scene);
    Object.assign(campus.camera,state.yardCamera || {fit:true});
    applyFilters();
    if (state.list) list.scrollTop = state.scroll;
    if (campus.active) {
      campus.find(focus)?.focus({preventScroll:true});
      return;
    }
    const item = items.get(focus);
    if (item && !item.link.hidden) (state.list ? item.row : item.link).focus({preventScroll:true});
  }

  function setPlots(plots) {
    if (dragging) {
      pendingPlots = plots;
      return;
    }
    const active = document.activeElement;
    const hadFocus = host.contains(active) || list.contains(active);
    const next = new Map();
    for (const plot of plots) {
      const previous = items.get(plot.id);
      const item = previous && JSON.stringify(previous.plot) === JSON.stringify(plot) ?
        previous : renderPlot(plot,plotHref(plot));
      next.set(plot.id,item);
    }
    items = next;
    world.replaceChildren(...[...items.values()].map(item => item.link));
    list.replaceChildren(...[...items.values()].map(item => item.row));
    $('home-map-points').replaceChildren(...[...items.values()].map(item => item.point));
    reset.hidden = !saved.size && !undo;
    applyFilters();
    if (hadFocus && items.has(focus)) (list.hidden ? items.get(focus).link : items.get(focus).row).focus({preventScroll:true});
  }

  for (const root of [world,list]) {
    root.addEventListener('click', event => {
      const link = event.target.closest('a');
      if (!link || event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
      event.preventDefault();
      focus = link.dataset.id;
      navigatePlot(items.get(focus).plot);
    });
    root.addEventListener('focusin', event => {
      focus = event.target.dataset.id;
      if (root !== world || !event.target.matches(':focus-visible') || !point(focus)) return;
      const rect = event.target.getBoundingClientRect(), view = host.getBoundingClientRect();
      if (rect.left<view.left || rect.top<view.top || rect.right>view.right || rect.bottom>view.bottom) {
        Object.assign(camera,point(focus),{fit:false});
        paint();
      }
    });
  }

  function filterChanged() {
    camera.fit = campus.camera.fit = true;
    applyFilters();
    remember();
  }
  search.oninput = () => {
    if (search.value && !beforeSearch) beforeSearch = {...snapshot(), search:''};
    if (!search.value && beforeSearch) {
      restore(beforeSearch);
      beforeSearch = null;
      search.focus();
      remember();
    } else filterChanged();
  };
  search.onkeydown = event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      search.value = '';
      search.oninput();
      return;
    }
    if (event.key !== 'Enter' || !visible.length) return;
    const first = items.get(visible[0]);
    if (campus.active) {
      campus.reveal(first.plot.id);
      return campus.find(first.plot.id)?.focus();
    }
    if (!list.hidden) return first.row.focus();
    camera = {...point(visible[0]), scale:Math.min(2,host.clientWidth/220,host.clientHeight/180), fit:false};
    paint();
    first.link.focus({preventScroll:true});
    remember();
  };
  for (const button of filters) button.onclick = () => {
    beforeSearch = null;
    filter = filter === button.dataset.filter ? 'all' : button.dataset.filter;
    filterChanged();
  };
  $('home-scene-toggle').onclick = () => {
    beforeSearch = null;
    guide.resetStop();
    setList(false,!campus.active);
    campus.remember();
    applyFilters();
    saveBoard();
  };
  $('home-list-toggle').onclick = () => { beforeSearch = null; setList(list.hidden); saveBoard(); };
  $('home-zoom-in').onclick = () => zoom(1.25);
  $('home-zoom-out').onclick = () => zoom(.8);
  $('home-zoom-level').onclick = () => zoom(1/currentCamera().scale);
  $('home-clear').onclick = $('home-fit').onclick = fit;
  reset.onclick = () => {
    if (undo) { saved = undo; undo = null; }
    else { undo = saved; saved = new Map(); }
    persist();
    fit();
  };
  map.onclick = event => {
    const rect = map.getBoundingClientRect();
    camera.x = extent.left + (event.clientX - rect.left)/mapScale;
    camera.y = extent.top + (event.clientY - rect.top)/mapScale;
    camera.fit = false;
    paint();
    remember();
  };
  bindBoardGestures(host,{pan, zoom, fit, move, finish});
  bindBoardGestures(yard,{pan, zoom, fit});
  if (campus.preferred()) setList(false,true);
  new ResizeObserver(layout).observe(host);
  new ResizeObserver(paintYard).observe(yard);
  return {setPlots, setIdeas:guide.setIdeas, restore, snapshot, find:id => items.get(id)?.plot};
}
