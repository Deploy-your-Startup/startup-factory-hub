import {byPriority} from './sprowi-desk.js';

// Observe all plots, including filtered ones. Initial load, layout changes and
// polling the same job must never be treated as new events.
export function createAlerts(guide, visit, onDismiss) {
  const box = document.createElement('div');
  box.className = 'sprowi-alert';
  box.hidden = true;
  box.innerHTML = `
    <button type="button" class="sa-visit"><strong>Neu</strong><span aria-live="polite"></span></button>
    <button type="button" class="sa-skip" aria-label="Meldung verwerfen">×</button>`;
  guide.append(box);
  const badge = box.querySelector('strong'), text = box.querySelector('span');
  let previous, current;
  const unread = new Map();

  function render() {
    current = [...unread.values()].sort(byPriority)[0]?.plot;
    box.hidden = !current;
    if (!current) return;
    box.dataset.state = current.status;
    badge.textContent = unread.size === 1 ? 'Neu' : unread.size+' neu';
    const reason = current.status === 'waiting' && current.statusLabel === 'Antwort nötig'
      ? 'hat eine Frage' : {waiting:'wartet auf deine Freigabe',interrupted:'hat angehalten',passed:'ist fertig'}[current.status];
    const label = current.label+' '+reason;
    if (text.textContent !== label) text.textContent = label;
    box.title = label;
  }

  function acknowledge(id) {
    if (unread.delete(id)) render();
  }

  box.querySelector('.sa-skip').onclick = () => {
    acknowledge(current.id);
    onDismiss();
    if (!current) guide.querySelector('.sprowi-avatar').focus({preventScroll:true});
  };
  box.querySelector('.sa-visit').onclick = () => visit(current.id);

  return {
    acknowledge,
    get currentId() { return current?.id; },
    update(items) {
      if (items === previous) return;
      if (previous) {
        for (const id of unread.keys()) if (!items.has(id)) unread.delete(id);
        for (const [id,item] of items) {
          const old = previous.get(id)?.plot, plot = item.plot;
          if (!old || old === plot) continue;
          if (plot.status === old.status && plot.statusLabel === old.statusLabel &&
              plot.runId === old.runId && plot.job === old.job) {
            if (unread.has(id)) unread.set(id,item);
            continue;
          }
          if (['waiting','interrupted','passed'].includes(plot.status)) unread.set(id,item);
          else unread.delete(id);
        }
      }
      previous = items;
      render();
    }
  };
}
