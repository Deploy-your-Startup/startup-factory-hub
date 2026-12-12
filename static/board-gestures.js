// A tap follows the real link. Capture only after intentional movement so
// opening in a new tab, keyboard activation and ordinary clicks keep working.
export function bindBoardGestures(host, {pan, zoom, fit, move, finish}) {
  const pointers = new Map();
  let space = false, drag = null, suppressClick = false, trackpadUntil = 0;
  const pair = () => {
    const [a,b] = pointers.values();
    return {x:(a.x+b.x)/2, y:(a.y+b.y)/2, distance:Math.max(1, Math.hypot(a.x-b.x, a.y-b.y))};
  };

  function movePointer(event) {
    if (!pointers.has(event.pointerId)) return;
    const before = pointers.size === 2 && pair();
    pointers.set(event.pointerId, {x:event.clientX, y:event.clientY});
    if (before) {
      const after = pair();
      pan(after.x-before.x, after.y-before.y);
      zoom(after.distance/before.distance, after.x, after.y);
    } else if (pointers.size === 1) {
      const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
      if (!drag.moving && Math.hypot(dx,dy) < 5) return;
      if (!drag.moving) {
        host.setPointerCapture(event.pointerId);
        host.classList.add('grabbing');
        drag.link?.classList.add('moving');
        drag.moving = true;
        suppressClick = true;
      }
      if (drag.link) move(drag.link, dx, dy);
      else pan(dx,dy);
      drag.x = event.clientX;
      drag.y = event.clientY;
    }
  }

  function endPointer(event) {
    if (!pointers.delete(event.pointerId)) return;
    if (pointers.size) {
      drag = {...pointers.values().next().value, moving:true};
      return;
    }
    host.classList.remove('grabbing');
    drag.link?.classList.remove('moving');
    if (drag.moving && drag.link) finish(drag.link, event.type === 'pointercancel');
    drag = null;
  }

  host.addEventListener('pointerdown', event => {
    if (event.button > 1 || pointers.size >= 2) return;
    const point = {x:event.clientX, y:event.clientY};
    pointers.set(event.pointerId, point);
    if (pointers.size === 1) {
      suppressClick = space;
      const panning = space || event.button === 1;
      // On the isometric floor every drag moves the entire view.
      drag = {...point, link:panning || !move ? null : event.target.closest('.campus-plot')};
      if (panning) event.preventDefault();
    } else {
      // A second finger changes the gesture to camera movement only.
      drag.link?.classList.remove('moving');
      if (drag.moving && drag.link) finish(drag.link, true);
      drag = {moving:true};
      suppressClick = true;
      for (const id of pointers.keys()) host.setPointerCapture(id);
    }
  });
  host.addEventListener('dragstart', event => event.preventDefault());
  host.addEventListener('pointermove', movePointer);
  host.addEventListener('pointerup', endPointer);
  host.addEventListener('pointercancel', endPointer);
  host.addEventListener('lostpointercapture', event => {
    if (event.target === host) endPointer(event);
  });
  host.addEventListener('pointerleave', event => {
    if (!drag?.moving) endPointer(event);
  });
  function suppressDragClick(event) {
    if (event.detail && suppressClick) {
      event.preventDefault();
      event.stopPropagation();
      suppressClick = false;
    }
  }
  host.addEventListener('click', suppressDragClick, true);
  host.addEventListener('auxclick', suppressDragClick, true);
  host.addEventListener('wheel', event => {
    event.preventDefault();
    // Two-axis trackpad swipes pan. Pinch events arrive as Ctrl+wheel.
    if (event.deltaX && !event.ctrlKey) trackpadUntil = event.timeStamp + 180;
    if (event.timeStamp < trackpadUntil && !event.ctrlKey) {
      pan(-event.deltaX,-event.deltaY);
      return;
    }
    const delta = event.deltaY * (event.deltaMode ? 16 : 1);
    zoom(Math.exp(-Math.max(-1, Math.min(1, delta * (event.ctrlKey ? .009 : .002)))), event.clientX, event.clientY);
  }, {passive:false});

  function releaseSpace() {
    space = false;
    host.classList.remove('panning');
  }
  function cancelDrag() {
    releaseSpace();
    for (const pointerId of pointers.keys()) endPointer({pointerId, type:'pointercancel'});
  }
  window.addEventListener('blur', cancelDrag);
  window.addEventListener('keyup', event => { if (event.code === 'Space') releaseSpace(); });
  window.addEventListener('keydown', event => {
    if (event.key === 'Escape' && drag) {
      event.preventDefault();
      cancelDrag();
      return;
    }
    if (host.hidden || !host.clientWidth || event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey ||
        document.querySelector('dialog[open]') || event.target.closest('input,textarea,select,button,[contenteditable]')) return;
    if (event.code === 'Space' && (host.contains(event.target) || host.matches(':hover'))) {
      event.preventDefault();
      space = true;
      host.classList.add('panning');
      return;
    }
    if (!host.contains(event.target) && !event.target.closest('#home-page') && event.target !== document.body) return;
    const delta = {ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];
    const link = event.target.closest('.campus-plot');
    if (event.key === '0') fit();
    else if (['+', '=','-'].includes(event.key)) zoom(event.key === '-' ? .8 : 1.25);
    else if (delta && event.shiftKey && link && move) {
      move(link, delta[0]*16, delta[1]*16);
      finish(link);
    } else if (delta) pan(-delta[0]*60, -delta[1]*60);
    else return;
    event.preventDefault();
  });
}
