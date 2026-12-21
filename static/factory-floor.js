import {draw} from './floor-scene.js';

const floors = new WeakMap();
const create = (tag, cls, text) => {
  const item = document.createElement(tag);
  item.className = cls;
  if (text !== undefined) item.textContent = text;
  return item;
};
function button(cls, label) {
  const item = create('button', cls);
  item.type = 'button';
  item.setAttribute('aria-label', label);
  return item;
}

function mount(container) {
  container.classList.add('factory-floor');
  const view = create('div','ff-viewport'), world=create('div','ff-world');
  view.tabIndex=0;
  view.setAttribute('role','region');
  view.setAttribute('aria-label','Explore production lines');
  view.append(world);
  const controls = create('div','ff-zoom');
  const minus = button('','Zoom out'), reset = button('','Reset view'), plus = button('','Zoom in');
  minus.textContent='−';
  plus.textContent='+';
  controls.append(minus,reset,plus);
  container.replaceChildren(view,controls);
  const floor = {world,view,scale:1};
  function zoom(scale,x=view.clientWidth/2,y=view.clientHeight/2) {
    const prev = floor.scale;
    scale = Math.min(1.8,Math.max(.5,Math.round(scale*100)/100));
    world.style.width = floor.width*scale+'px';
    world.style.height = floor.height*scale+'px';
    world.firstChild.style.transform = 'scale('+scale+')';
    floor.scale=scale;
    view.scrollTo((view.scrollLeft+x)*scale/prev-x, (view.scrollTop+y)*scale/prev-y);
    reset.textContent = Math.round(scale*100)+' %';
    plus.disabled = scale>=1.8;
    minus.disabled = scale<=.5;
  }
  floor.adjust = () => zoom(floor.scale,0,0);
  floor.reset = () => {
    zoom(.90);
    view.scrollTo(floor.homeX*floor.scale-view.clientWidth*.44,floor.homeY*floor.scale-192);
    const station=floor.focusStation&&[...world.querySelectorAll('[data-station]')].find(el=>el.dataset.station===floor.focusStation);
    if(station&&view.clientWidth){const box=station.getBoundingClientRect(),frame=view.getBoundingClientRect();view.scrollTo(view.scrollLeft+box.x+box.width/2-frame.x-frame.width/2,view.scrollTop+box.y+box.height/2-frame.y-frame.height/2);}
  };
  minus.onclick=()=>zoom(floor.scale-.15);
  plus.onclick=()=>zoom(floor.scale+.15);
  reset.onclick=floor.reset;
  view.addEventListener('keydown',e=>{
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key==='+' || e.key==='=') plus.click();
    else if (e.key==='-') minus.click();
    else if (e.key==='0') reset.click();
    else if ((e.key===' ' || e.key==='Enter') && e.target.matches('[role=button]')) {
      e.target.dispatchEvent(new MouseEvent('click',{bubbles:true}));
    } else return;
    e.preventDefault();
  });
  view.addEventListener('wheel',e=>{
    if (!e.ctrlKey) return;
    e.preventDefault();
    const rect=view.getBoundingClientRect();
    zoom(floor.scale*Math.exp(-e.deltaY*.01),e.clientX-rect.left,e.clientY-rect.top);
  },{passive:false});
  let drag=null;
  view.addEventListener('pointerdown',e=>{
    if (e.pointerType!=='mouse'||e.button!==0) return;
    drag={x:e.clientX,y:e.clientY,left:view.scrollLeft,top:view.scrollTop};
  });
  view.addEventListener('pointermove',e=>{
    if (!drag || !(e.buttons&1)) return;
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if (Math.hypot(dx,dy)>5 && !drag.moving) {
      drag.moving=true;
      view.setPointerCapture(e.pointerId);
      view.classList.add('ff-moving');
    }
    if (drag.moving) view.scrollTo(drag.left-dx,drag.top-dy);
  });
  const end = ()=>{drag=null;view.classList.remove('ff-moving');};
  view.addEventListener('pointerup',end);
  view.addEventListener('pointercancel',end);
  view.addEventListener('click',e=>{
    const target=e.target.closest('[role=button][data-line]');
    if (!target) return;
    world.querySelector('[aria-pressed=true]')?.setAttribute('aria-pressed','false');
    target.setAttribute('aria-pressed','true');
    floor.select(target.dataset.line,target.dataset.station);
  });
  const resize=new ResizeObserver(()=>{
    if(!view.clientWidth||!floor.width)return;
    if(floor.pendingReset){floor.pendingReset=false;floor.reset();}else floor.adjust();
  });
  resize.observe(container);
  floors.set(container,floor);
  return floor;
}
export function renderFloor(container,model,onSelect) {
  const previous = floors.get(container);
  const floor = previous && container.contains(previous.view) ? previous : mount(container);
  floor.select=onSelect;floor.focusStation=model.focusStation;
  const {identity, lines, edges} = model;
  const key=JSON.stringify([identity,lines.map(({id,label,active,stations,travelled,parts,liveStage,working,stopped})=>[id,label,active,stations,travelled,parts,liveStage,working,stopped]),edges]);
  if (floor.key===key) return;
  floor.key=key;
  const changed = floor.identity !== identity;
  floor.identity = identity;
  const focused=floor.world.contains(document.activeElement) && document.activeElement.dataset;
  const selected=floor.world.querySelector('[aria-pressed=true]')?.dataset;
  const {map,...dimensions}=draw(model);
  Object.assign(floor,dimensions);
  floor.world.replaceChildren(map);
  if (changed) {
    floor.pendingReset=!floor.view.clientWidth;
    floor.reset();
    // Reveal the actionable station on narrow screens without moving the page.
    const waiting=map.querySelector('.ff-station[data-status=waiting]');
    if (waiting && floor.view.clientWidth<680) {
      const viewport=floor.view.getBoundingClientRect();
      const bounds=waiting.getBoundingClientRect();
      floor.view.scrollBy(bounds.left+bounds.width/2-viewport.left-viewport.width/2,
        bounds.top-viewport.top-95);
    }
    return;
  }
  floor.adjust();
  function find(data) {
    return [...map.querySelectorAll('[role=button]')].find(el=>
      el.dataset.line===data.line && el.dataset.station===data.station);
  }
  if (selected) find(selected)?.setAttribute('aria-pressed','true');
  if (focused) (find(focused) || floor.view).focus({preventScroll:true});
}
