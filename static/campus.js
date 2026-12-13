import {renderFactoryFloor} from './vendor/dys/hall.mjs';
import {dressFloor} from './campus-scenery.js';

const key = 'factory-board:campus:v1';
const html = value => String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const clamp = (x,min,max) => Math.max(min, Math.min(x,max));

// The campus is a projection of the same view as the board. It never writes
// to the stored coordinates and the only links are the board's own routes.
export function createCampus({open,onMove}) {
  const host = document.getElementById('yard'), page = document.getElementById('home-page');
  const toggle = document.getElementById('home-scene-toggle');
  const night = document.getElementById('yard-night');
  night.onclick = () => night.setAttribute('aria-pressed',String(page.classList.toggle('night')));
  const anchors = new Map();
  const camera = {x:0, y:0, scale:1, fit:true};
  let svg, extent;

  function setActive(active) {
    host.hidden = !active;
    page.classList.toggle('on-campus',active);
    toggle.setAttribute('aria-pressed',String(active));
    toggle.querySelector('span').textContent = active ? 'Zum Board' : 'Gelände';
    if (!active) {
      host.replaceChildren();
      anchors.clear();
      svg = null;
    }
  }

  function render(matches, filtered) {
    const plots = matches.map(({plot})=>({...plot,href:'#'}));
    const activeId = host.contains(document.activeElement) && document.activeElement.dataset.id;
    anchors.clear();
    // Keep shortcuts at the end so the first factories retain their positions.
    if (!plots.length && filtered) {
      host.replaceChildren();
      svg = null;
      return;
    }
    const ideas = document.getElementById('portfolio-ideas');
    if (!filtered && !document.getElementById('portfolio-workshop').hidden) {
      plots.push({label:'Ideenwerkstatt',statusLabel:ideas.textContent.split('·').pop().trim(),
        stations:[],status:'pending',href:'#',action:ideas});
    }
    if (!filtered) {
      plots.push({label:'Neue Fabrik',statusLabel:'Freier Platz',stations:[],status:'setup',href:'#',
        action:document.getElementById('home-new-factory')});
    }
    host.innerHTML = renderFactoryFloor(plots,{html,title:'Factory Hub'});
    svg = host.querySelector('svg');
    const {x,y,width,height} = svg.viewBox.baseVal;
    extent = {x:x+width/2, y:y+height/2, width, height};
    svg.setAttribute('aria-label','Fabriken');
    for (const [index,link] of svg.querySelectorAll('a.campus-plot').entries()) {
      const plot = plots[index];
      link.classList.add('yard-plot');
      if (plot.action) {
        link.setAttribute('role','button');
        link.dataset.shortcut = plot.action.id;
        link.onclick = event => { event.preventDefault(); plot.action.click(); };
      } else {
        const item = matches[index];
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
    paint();
    anchors.get(activeId)?.focus({preventScroll:true});
  }

  // Narrow screens put the guide above the scene. On desktop keep the
  // entrance clear of the first row, using any existing margin first.
  function entranceSpace() {
    return host.offsetTop ? 0 : Math.min(220,host.clientWidth/4);
  }

  function fitScale() {
    return svg ? Math.min(1.65,(host.clientWidth-entranceSpace()-12)/extent.width,(host.clientHeight-12)/extent.height) : 1;
  }

  // Use SVG units for both axes so the floor and Sprowi share a projection.
  function paint() {
    if (!svg || !host.clientWidth || !host.clientHeight) return;
    if (camera.fit) {
      const scale = fitScale();
      const margin = (host.clientWidth-extent.width*scale)/2;
      const offset = Math.max(0,entranceSpace()-margin);
      Object.assign(camera,{x:extent.x-offset/scale, y:extent.y, scale});
    }
    const w = host.clientWidth/camera.scale, h = host.clientHeight/camera.scale;
    svg.setAttribute('viewBox',[camera.x-w/2,camera.y-h/2,w,h].join(' '));
  }

  function revealLink(link) {
    if (!link || !host.clientWidth) return;
    const rect = link.getBoundingClientRect(), box = host.getBoundingClientRect();
    if (rect.left>=box.left && rect.right<=box.right && rect.top>=box.top && rect.bottom<=box.bottom) return;
    const bounds = link.getBBox();
    Object.assign(camera, {fit:false, x:bounds.x+bounds.width/2, y:bounds.y+bounds.height/2,
      scale:Math.min(camera.scale,(box.width-24)/bounds.width,(box.height-24)/bounds.height)});
    paint();
    onMove();
  }
  host.addEventListener('focusin',event => {
    if (event.target.matches('.yard-plot:focus-visible')) revealLink(event.target);
  });

  // Read the actual projected plate and entrance from the SVG. This also works
  // after zooming or moving the floor in either direction.
  function stop(link,dock) {
    const entrance = svg.querySelector('.sprowi-floor');
    const start = entrance.getScreenCTM();
    const origin = dock.getBoundingClientRect();
    // Match the drawing's own scale as well as the camera's viewBox.
    const factory = (link || svg).querySelector('.mf-factory');
    const scale = factory.getScreenCTM().a;
    let x = start.e + 12*camera.scale, y = start.f + 5*camera.scale, facing='right';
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
    const inset = origin.width*(scale-1)/2;
    const localX = px => clamp(px-origin.x-origin.width/2,inset,host.clientWidth-origin.width-inset);
    const localY = py => clamp(py-origin.bottom,host.offsetTop+origin.height*(scale-1),dock.parentElement.clientHeight-origin.height);
    const turn = {x:localX(x+dx), y:localY(y-slope*dx), scale};
    return {x:localX(x), y:localY(y), scale, facing, turn};
  }

  return {
    render, paint, fitScale, camera, setActive, stop,
    reveal:id => revealLink(anchors.get(id)),
    preferred() { try { return localStorage.getItem(key)==='yes'; } catch { return false; } },
    remember() { try { localStorage.setItem(key,host.hidden?'no':'yes'); } catch { /* Optional preference */ } },
    get active() { return !host.hidden; },
    find:id => anchors.get(id),
    ready:()=> !!svg && !!host.clientWidth,
    place(point,guide) {
      guide.style.setProperty('--pos-x', point.x+'px');
      guide.style.setProperty('--pos-y', point.y+'px');
      guide.style.setProperty('--person', point.scale);
      guide.classList.toggle('yard-right',point.facing==='left');
      guide.classList.toggle('yard-below',point.y+100-100*point.scale<205);
    }
  };
}
