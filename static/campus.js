import {renderFactoryFloor} from './vendor/dys/hall.mjs';
import {dressFloor} from './campus-scenery.js';

const key = 'factory-board:campus:v1';
const sectionSize = 6;
const html = value => String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const clamp = (x,min,max) => Math.max(min, Math.min(x,max));

// The campus is a projection of the same view as the board. It never writes
// to the stored coordinates and the only links are the board's own routes.
export function createCampus({open,changePage,onMove}) {
  const host = document.getElementById('yard'), page = document.getElementById('home-page');
  const pages = document.getElementById('yard-pages'), toggle = document.getElementById('home-scene-toggle');
  const prev = document.getElementById('yard-prev'), next = document.getElementById('yard-next');
  const night = document.getElementById('yard-night');
  night.onclick = () => night.setAttribute('aria-pressed',String(page.classList.toggle('night')));
  const anchors = new Map();
  let section = 0, visible = [], svg, filtered;

  function setActive(active) {
    host.hidden = !active;
    page.classList.toggle('on-campus',active);
    toggle.setAttribute('aria-pressed',String(active));
    toggle.querySelector('span').textContent = active ? 'Zum Board' : 'Gelände';
    if (!active) {
      host.replaceChildren();
      anchors.clear();
      pages.hidden = true;
      svg = null;
    }
  }

  function render(matches, isFiltered = filtered) {
    visible = matches;
    filtered = isFiltered;
    const count = Math.ceil(visible.length/sectionSize);
    section = clamp(section,0,count-1);
    pages.hidden = count < 2;
    prev.disabled = !section;
    next.disabled = section >= count-1;
    pages.querySelector('span').textContent = 'Abschnitt '+(section+1)+' / '+count;
    const batch = visible.slice(section*sectionSize,(section+1)*sectionSize);
    const plots = batch.map(({plot})=>({...plot,href:'#'}));
    const activeId = host.contains(document.activeElement) && document.activeElement.dataset.id;
    anchors.clear();
    // Use spare plots as real shortcuts. A filtered view shows matches only.
    if (!plots.length && filtered) {
      host.replaceChildren();
      svg = null;
      return;
    }
    const ideas = document.getElementById('portfolio-ideas');
    if (!filtered && plots.length < sectionSize && !document.getElementById('portfolio-workshop').hidden) {
      plots.unshift({label:'Ideenwerkstatt',statusLabel:ideas.textContent.split('·').pop().trim(),
        stations:[],status:'pending',href:'#',action:ideas});
    }
    if (!filtered && plots.length < sectionSize) {
      plots.push({label:'Neue Fabrik',statusLabel:'Freier Platz',stations:[],status:'setup',href:'#',
        action:document.getElementById('home-new-factory')});
    }
    host.innerHTML = renderFactoryFloor(plots,{html,title:'Factory Hub'});
    svg = host.querySelector('svg');
    svg.setAttribute('aria-label','Fabriken');
    for (const [index,link] of svg.querySelectorAll('a.campus-plot').entries()) {
      const plot = plots[index];
      link.classList.add('yard-plot');
      if (plot.action) {
        link.setAttribute('role','button');
        link.dataset.shortcut = plot.action.id;
        link.onclick = event => { event.preventDefault(); plot.action.click(); };
      } else {
        const item = batch.find(item=>item.plot.id === plot.id);
        // Keep the factory's distinctive roof, equipment and real station
        // signals when switching views. Only the floor owns its transform.
        const building = item.link.querySelector('.mf-factory').cloneNode(true);
        link.querySelector('.mf-factory').replaceChildren(...building.childNodes);
        anchors.set(plot.id,link);
        link.dataset.id = plot.id;
        link.setAttribute('href',item.link.getAttribute('href'));
        link.setAttribute('aria-label',item.link.getAttribute('aria-label'));
        link.onclick = event => {
          if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button) return;
          event.preventDefault();
          open(item.plot);
        };
        if (plot.entries?.length>1) {
          link.querySelector('.floor-sub').textContent = plot.openCount ? plot.openCount+' OFFEN' : plot.entries.length+' LÄUFE';
        }
      }
      link.onkeydown = event => {
        if (event.key === ' ') {
          event.preventDefault();
          link.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));
        }
      };
    }
    dressFloor(svg);
    if (filtered && batch.length===1) reveal(batch[0].plot.id);
    anchors.get(activeId)?.focus({preventScroll:true});
  }

  function move(delta) {
    section += delta;
    render(visible);
    host.scrollLeft = 0;
    changePage();
    (delta > 0 && next.disabled ? prev : delta < 0 && prev.disabled ? next : document.activeElement).focus({preventScroll:true});
  }
  prev.onclick = () => move(-1);
  next.onclick = () => move(1);
  host.addEventListener('scroll',onMove);

  function reveal(id) {
    const index = visible.findIndex(item=>item.plot.id===id);
    if (index < 0) return;
    if (!anchors.has(id)) {
      section = Math.floor(index/sectionSize);
      render(visible);
    }
    const rect = anchors.get(id).getBoundingClientRect(), box = host.getBoundingClientRect();
    if (rect.left<box.left+38 || rect.right>box.right-38) {
      host.scrollLeft += rect.x + rect.width/2 - box.x - box.width/2;
    }
  }

  // Read the actual projected plate and entrance from the SVG. This also works
  // with an offset viewBox, letterboxing and a horizontally scrolled floor.
  function stop(link,dock) {
    const entrance = svg.querySelector('.sprowi-floor');
    const start = entrance.getScreenCTM();
    const origin = dock.getBoundingClientRect();
    const scale = clamp(svg.getScreenCTM().a,.68,1.14);
    let x = start.e + 12*scale, y = start.f + 5*scale, facing='right';
    if (link) {
      const plate = link.querySelector('.plate');
      const [a,b,c] = [0,1,3].map(i=>plate.points.getItem(i).matrixTransform(plate.getScreenCTM()));
      const back = [...svg.querySelectorAll('a.campus-plot')].indexOf(link)%2===0;
      const side = back ? 1.12 : -.12;
      x = (a.x+c.x)/2 + side*(b.x-a.x);
      y = (a.y+c.y)/2 + side*(b.y-a.y);
      facing = back ? 'left' : 'right';
    }
    // Intersect this side aisle with the walkway just in front of the belt.
    // In the isometric projection the two slopes have opposite signs.
    const belt = svg.querySelector('.belt-base');
    const [a,b] = [0,1].map(i=>belt.points.getItem(i).matrixTransform(belt.getScreenCTM()));
    const slope = (b.y-a.y)/(b.x-a.x);
    const dx = (y-a.y-24*scale-slope*(x-a.x))/(2*slope);
    const localX = px => clamp(px-origin.x-origin.width/2,0,host.clientWidth-origin.width);
    const turn = {x:localX(x+dx), y:y-slope*dx-origin.bottom, scale:scale*.82};
    return {x:localX(x), y:y-origin.bottom, scale:link ? scale*.82 : scale, facing, turn};
  }

  return {
    render, reveal, setActive, stop,
    preferred() { try { return localStorage.getItem(key)==='yes'; } catch { return false; } },
    remember() { try { localStorage.setItem(key,host.hidden?'no':'yes'); } catch { /* Optional preference */ } },
    get active() { return !host.hidden; },
    get page() { return section; },
    set page(index) { section = Number.isInteger(index) ? index : 0; },
    get scroll() { return host.scrollLeft; },
    set scroll(left) { host.scrollLeft = left || 0; },
    find:id => anchors.get(id),
    ready:()=> !!svg && !!host.clientWidth,
    place(point,guide) {
      guide.style.setProperty('--pos-x', point.x+'px');
      guide.style.setProperty('--pos-y', point.y+'px');
      guide.style.setProperty('--person', point.scale);
      guide.classList.toggle('yard-right',point.facing==='left');
    }
  };
}
