import {priorityRun,runAction} from './run-actions.js';
import {openPersonalIdea} from './idea-handoff.js';

const normalize = text => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim();
const ranking = {waiting:0, interrupted:1, running:2, passed:3, pending:4};
export const byPriority = (a,b) => ranking[a.plot.status] - ranking[b.plot.status];

function reason(plot) {
  const run=priorityRun(plot);
  if (run) return runAction(run);
  if (plot.entries?.length>1) return 'View runs';
  switch (plot.status) {
    case 'waiting': return plot.statusLabel === 'Answer needed' ? 'Answer question' : 'Review plan';
    case 'interrupted': return 'Check stopped run';
    case 'passed': return 'View result';
    case 'running': return 'View progress';
    default: return plot.statusLabel;
  }
}

function summary(plots) {
  if (!plots.length) return 'There is room here for your first factory. Which idea would you like to try?';
  const count = status => plots.filter(p => p.status === status).length;
  const waiting = count('waiting'), stopped = count('interrupted');
  const attention = waiting + stopped;
  if (attention) {
    const line = attention === 1 ? 'One factory needs you.' : attention+' factories need you.';
    return line + ' I would start with '+plots[0].label+'.';
  }
  if (count('running')) return 'Work is in progress. I do not need a decision from you right now.';
  if (count('passed')) return 'Results are ready. Look at '+plots[0].label+' first.';
  return 'No urgent notifications. We can start on a new idea.';
}

// Prefer the actual name, including any prefix that might be part of it.
// Only direct the idea to an exact and unambiguous factory.
function exactDestination(plots, query) {
  const exact = plots.filter(p => normalize(p.label) === query);
  if (exact.length) return exact;
  const name = query.replace(/^(?:the |die )?(?:fabrik|factory|halle|hall) /,'');
  return name !== query && name ? plots.filter(p => normalize(p.label) === name) : [];
}

// If several labels match, let the owner pick the destination.
function named(plots, query) {
  const match = exactDestination(plots, query.replace(/^(?:show me|zeig mir) /,''));
  return match.length ? match : plots.filter(p => {
    const label = normalize(p.label);
    return label && (' '+query+' ').includes(' '+label+' ');
  });
}

function rowFor(plot, visit) {
  const button = document.createElement('button');
  button.type = 'button';
  button.dataset.state = plot.status;
  button.dataset.id = plot.id;
  const title = document.createElement('strong');
  title.textContent = plot.label;
  const detail = document.createElement('span');
  detail.textContent = reason(plot);
  button.append(title, detail);
  button.onclick = () => visit(plot.id);
  return button;
}

// All answers are derived from the current board. No transcript is sent or saved.
export function createDesk({guide,visit,inspect,ideas,hasIdeas}) {
  const dialog = document.createElement('dialog');
  dialog.id = 'sprowi-desk';
  dialog.setAttribute('aria-labelledby','sprowi-desk-title');
  dialog.innerHTML = `
    <div class="sd-top">
      <div><strong id="sprowi-desk-title">Sprowi</strong><small>Hub lead</small></div>
      <button type="button" class="sd-close" aria-label="Close dialog">×</button>
    </div>
    <div class="sd-report">
      <h2 aria-live="polite"></h2>
      <div class="sd-count"></div>
      <div class="sd-rows"></div>
    </div>
    <div class="sd-actions">
      <button type="button" class="sd-results">Product review</button>
      <button type="button" class="sd-check"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 6h11a4 4 0 0 1 0 8H8a3 3 0 0 0 0 6h10m-3-3 3 3-3 3"/><circle cx="5" cy="6" r="2"/></svg>Inspection round</button>
      <button type="button" class="sd-idea"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>Own idea</button>
      <button type="button" class="sd-catalog">Idea workshop</button>
    </div>
    <form>
      <input type="text" aria-label="Question or idea for Sprowi" placeholder="What needs me?" maxlength="1800" autocomplete="off" autofocus>
      <button type="submit" aria-label="Send"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg></button>
    </form>
    <small class="sd-hint"></small>`;
  guide.append(dialog);
  const el = selector => dialog.querySelector(selector);
  const input = el('input'), list = el('.sd-rows');
  let all = [], selected = 'summary', query = '';

  function go(id, direct=true) {
    dialog.close();
    visit(id,direct);
  }

  function showIdea(text = '',factory = null) {
    dialog.close();
    input.value = '';
    openPersonalIdea(text, factory);
  }

  function showCatalog() {
    if (!hasIdeas()) {
      selected = 'empty';
      render();
      return;
    }
    dialog.close();
    ideas();
  }

  function render() {
    const counts = {attention:'This is where I need you.',interrupted:'Stopped runs',running:'In progress',passed:'Results'};
    let title, results = all;
    if (selected === 'summary') title = summary(all);
    else if (selected === 'named') {
      results = named(all, query);
      title = results.length ? 'Which factory do you mean?' : 'I cannot find that factory right now.';
    } else if (selected === 'empty') {
      results = [];
      title = 'The idea workshop is empty. You can give me an idea of your own.';
    } else if (selected === 'unknown') {
      results = [];
      title = 'I did not understand that. Ask me “What needs me?” or name a factory.';
    } else {
      results = all.filter(p => selected === 'attention' ? ['waiting','interrupted'].includes(p.status) : p.status === selected);
      title = results.length ? counts[selected] : 'There are no notifications about that right now.';
    }
    const first = all[0];
    const hint = first ? '“Show me the factory '+first.label+'” or “Idea for '+first.label+': …”' : '“New factory” or “Idea: …”';
    el('.sd-hint').textContent = 'Local commands · '+hint;
    el('h2').textContent = title;
    el('.sd-count').textContent = results.length ? (results.length===1 ? '1 factory' : results.length+' factories')+
      (selected === 'summary' ? ' · by urgency' : '') : '';
    el('.sd-check').disabled = !all.length;
    el('.sd-catalog').hidden = !hasIdeas();
    const focused = document.activeElement?.dataset.id;
    list.replaceChildren(...results.map(plot=>rowFor(plot,go)));
    if (focused) ([...list.children].find(button=>button.dataset.id===focused)||input).focus({preventScroll:true});
  }

  function submit() {
    const text = input.value.trim(), value = normalize(text);
    const idea = text.match(/^(?:my |new |meine |neue )?ide(?:a|e)(?: (?:for|f[üu]r) (.+?))?\s*:\s*([\s\S]+)$/iu);
    if (idea) {
      const match = idea[1] && exactDestination(all, normalize(idea[1]));
      const plot = match?.length === 1 && match[0];
      // Never discard an unknown or ambiguous destination from the draft.
      if (idea[1] && !plot) {
        el('h2').textContent = 'The destination is ambiguous. Please use the exact name of a factory.';
        input.focus();
        return;
      }
      return showIdea(idea[2].trim(), plot ? (plot.portfolio ? plot.factoryId : plot.id) : null);
    }
    if (/^(own idea|my idea|new idea|idea|eigene idee|neue idee|idee)$/.test(value)) return showIdea();
    if (/^(new factory|create factory|neue factory|neue fabrik|factory anlegen|fabrik anlegen)$/.test(value)) {
      dialog.close();
      return document.getElementById('home-new-factory').click();
    }
    if (/^(ideas|get ideas|show me ideas|idea workshop|do you have ideas|give me ideas|ideen|ideen holen|zeig mir ideen|ideenwerkstatt|hast du ideen|gib mir ideen)$/.test(value)) return showCatalog();
    if (/^(inspection round|tour|kontrollgang|rundgang|(?:take a look at|look at|schau (?:mal )?in|check) (?:the|die) (?:factory|factories|halls?|fabrik(?:en)?|hallen?))$/.test(value)) {
      if (all.length) return el('.sd-check').click();
      selected = 'summary';
    } else if (/^(what needs me|who needs me|what is open|approvals|open questions|was braucht mich|wer braucht mich|was ist offen|wo bin ich (gefragt|dran)|freigaben|offene fragen)$/.test(value)) {
      selected = 'attention';
    } else if (/^(what is running|what is working|in progress|was läuft|was arbeitet|was läuft gerade|in arbeit)$/.test(value)) selected = 'running';
    else if (/^(what is done|results|done|was ist fertig|ergebnisse|fertig)$/.test(value)) selected = 'passed';
    else if (/^(what is stuck|what is stopped|stopped|was hängt|was ist gestoppt|gestoppt|abbrüche)$/.test(value)) selected = 'interrupted';
    else if (/^(status|report|overview|all|how is it going|what is new|factory hub|bericht|übersicht|alle|wie läuft es|was gibt es neues|was ist los)$/.test(value) ||
      /^(?:show me |zeig mir )?(?:all |my |the |a |alle |meine |die |eine )?(?:factor(?:y|ies)|fabrik(?:en)?|halls?|hallen?)$/.test(value)) selected = 'summary';
    else {
      query = value;
      const matches = named(all,query);
      if (matches.length === 1) return go(matches[0].id,false);
      selected = matches.length > 1 ? 'named' : 'unknown';
    }
    render();
    if (selected !== 'unknown') input.value = '';
    input.select();
  }

  el('.sd-close').onclick = () => dialog.close();
  el('.sd-idea').onclick = () => showIdea(input.value.trim());
  el('.sd-results').onclick=()=>{dialog.close();document.dispatchEvent(new CustomEvent('factory-review'))};
  el('.sd-catalog').onclick = showCatalog;
  el('.sd-check').onclick = () => {
    dialog.close();
    inspect();
  };
  el('form').onsubmit = event => { event.preventDefault(); submit(); };
  function show() {
    selected = 'summary';
    input.value = '';
    render();
    list.scrollTop = 0;
    dialog.showModal();
    input.focus();
  }

  return {
    show,
    update(items) {
      all = [...items].sort(byPriority).map(item=>item.plot);
      if (dialog.open) render();
    }
  };
}
