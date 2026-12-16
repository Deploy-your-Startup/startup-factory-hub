import {openPersonalIdea} from './idea-handoff.js';

const normalize = text => text.toLocaleLowerCase('de').replace(/[^\p{L}\p{N}]+/gu,' ').trim();
const ranking = {waiting:0, interrupted:1, running:2, passed:3, pending:4};
export const byPriority = (a,b) => ranking[a.plot.status] - ranking[b.plot.status];

function reason(plot) {
  switch (plot.status) {
    case 'waiting': return plot.statusLabel === 'Antwort nötig' ? 'Frage beantworten' : 'Plan prüfen';
    case 'interrupted': return 'Abbruch prüfen';
    case 'passed': return 'Ergebnis ansehen';
    case 'running': return 'Fortschritt ansehen';
    default: return plot.statusLabel;
  }
}

function summary(plots) {
  if (!plots.length) return 'Hier ist Platz für deine erste Fabrik. Welche Idee möchtest du ausprobieren?';
  const count = status => plots.filter(p => p.status === status).length;
  const waiting = count('waiting'), stopped = count('interrupted');
  const attention = waiting + stopped;
  if (attention) {
    const line = attention === 1 ? 'Eine Fabrik braucht dich.' : attention+' Fabriken brauchen dich.';
    return line + ' Ich würde mit '+plots[0].label+' anfangen.';
  }
  if (count('running')) return 'Die Arbeit läuft. Im Moment brauche ich keine Entscheidung von dir.';
  if (count('passed')) return 'Es gibt fertige Ergebnisse. Schau zuerst bei '+plots[0].label+' rein.';
  return 'Keine dringenden Meldungen. Wir können eine neue Idee angehen.';
}

// Prefer the actual name, including any prefix that might be part of it.
// Only direct the idea to an exact and unambiguous factory.
function exactDestination(plots, query) {
  const exact = plots.filter(p => normalize(p.label) === query);
  if (exact.length) return exact;
  const name = query.replace(/^(?:die )?(?:fabrik|factory|halle) /,'');
  return name !== query && name ? plots.filter(p => normalize(p.label) === name) : [];
}

// If several labels match, let the owner pick the destination.
function named(plots, query) {
  const match = exactDestination(plots, query.replace(/^zeig mir /,''));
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
      <div><strong id="sprowi-desk-title">Sprowi</strong><small>Hub-Leiter</small></div>
      <button type="button" class="sd-close" aria-label="Dialog schließen">×</button>
    </div>
    <div class="sd-report">
      <h2 aria-live="polite"></h2>
      <div class="sd-count"></div>
      <div class="sd-rows"></div>
    </div>
    <div class="sd-actions">
      <button type="button" class="sd-results">Produktabnahme</button>
      <button type="button" class="sd-check"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 6h11a4 4 0 0 1 0 8H8a3 3 0 0 0 0 6h10m-3-3 3 3-3 3"/><circle cx="5" cy="6" r="2"/></svg>Kontrollgang</button>
      <button type="button" class="sd-idea"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>Eigene Idee</button>
      <button type="button" class="sd-catalog">Ideenwerkstatt</button>
    </div>
    <form>
      <input type="text" aria-label="Frage oder Idee für Sprowi" placeholder="Was braucht mich?" maxlength="1800" autocomplete="off" autofocus>
      <button type="submit" aria-label="Senden"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg></button>
    </form>
    <small class="sd-hint"></small>`;
  guide.append(dialog);
  const el = selector => dialog.querySelector(selector);
  const input = el('input'), list = el('.sd-rows');
  let all = [], selected = 'summary', query = '';

  function go(id) {
    dialog.close();
    visit(id);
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
    const counts = {attention:'Hier brauche ich dich.',interrupted:'Gestoppte Läufe',running:'In Arbeit',passed:'Ergebnisse'};
    let title, results = all;
    if (selected === 'summary') title = summary(all);
    else if (selected === 'named') {
      results = named(all, query);
      title = results.length ? 'Welche Fabrik meinst du?' : 'Ich finde diese Fabrik gerade nicht.';
    } else if (selected === 'empty') {
      results = [];
      title = 'Die Ideenwerkstatt ist leer. Du kannst mir eine eigene Idee geben.';
    } else if (selected === 'unknown') {
      results = [];
      title = 'Das habe ich nicht verstanden. Frag mich „Was braucht mich?“ oder nenne eine Fabrik.';
    } else {
      results = all.filter(p => selected === 'attention' ? ['waiting','interrupted'].includes(p.status) : p.status === selected);
      title = results.length ? counts[selected] : 'Dazu gibt es gerade keine Meldungen.';
    }
    const first = all[0];
    const hint = first ? '„Zeig mir die Fabrik '+first.label+'“ oder „Idee für '+first.label+': …“' : '„Neue Fabrik“ oder „Idee: …“';
    el('.sd-hint').textContent = 'Lokale Befehle · '+hint;
    el('h2').textContent = title;
    el('.sd-count').textContent = results.length ? (results.length===1 ? '1 Fabrik' : results.length+' Fabriken')+
      (selected === 'summary' ? ' · nach Dringlichkeit' : '') : '';
    el('.sd-check').disabled = !all.length;
    el('.sd-catalog').hidden = !hasIdeas();
    const focused = document.activeElement?.dataset.id;
    list.replaceChildren(...results.map(plot=>rowFor(plot,go)));
    if (focused) ([...list.children].find(button=>button.dataset.id===focused)||input).focus({preventScroll:true});
  }

  function submit() {
    const text = input.value.trim(), value = normalize(text);
    const idea = text.match(/^(?:meine |neue )?idee(?: f[üu]r (.+?))?\s*:\s*([\s\S]+)$/iu);
    if (idea) {
      const match = idea[1] && exactDestination(all, normalize(idea[1]));
      const plot = match?.length === 1 && match[0];
      // Never discard an unknown or ambiguous destination from the draft.
      if (idea[1] && !plot) {
        el('h2').textContent = 'Das Ziel ist nicht eindeutig. Bitte nutze den genauen Namen einer Fabrik.';
        input.focus();
        return;
      }
      return showIdea(idea[2].trim(), plot ? (plot.portfolio ? plot.factoryId : plot.id) : null);
    }
    if (/^(eigene idee|neue idee|idee)$/.test(value)) return showIdea();
    if (/^(neue factory|neue fabrik|factory anlegen|fabrik anlegen)$/.test(value)) {
      dialog.close();
      return document.getElementById('home-new-factory').click();
    }
    if (/^(ideen|ideen holen|zeig mir ideen|ideenwerkstatt|hast du ideen|gib mir ideen)$/.test(value)) return showCatalog();
    if (/^(kontrollgang|rundgang|(?:schau (?:mal )?in|check) die (?:factory|fabrik(?:en)?|hallen?))$/.test(value)) {
      if (all.length) return el('.sd-check').click();
      selected = 'summary';
    } else if (/^(was braucht mich|wer braucht mich|was ist offen|wo bin ich (gefragt|dran)|freigaben|offene fragen)$/.test(value)) {
      selected = 'attention';
    } else if (/^(was läuft|was arbeitet|was läuft gerade|in arbeit)$/.test(value)) selected = 'running';
    else if (/^(was ist fertig|ergebnisse|fertig)$/.test(value)) selected = 'passed';
    else if (/^(was hängt|was ist gestoppt|gestoppt|abbrüche)$/.test(value)) selected = 'interrupted';
    else if (/^(status|bericht|übersicht|alle|wie läuft es|was gibt es neues|was ist los|factory hub)$/.test(value) ||
      /^(?:zeig mir )?(?:alle |meine |die |eine )?(?:fabrik(?:en)?|hallen?)$/.test(value)) selected = 'summary';
    else {
      query = value;
      const matches = named(all,query);
      if (matches.length === 1) return go(matches[0].id);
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
