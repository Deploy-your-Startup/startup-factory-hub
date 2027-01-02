import {openProjectIdeas} from './board-navigation.js';
import {ideaRow} from './idea-handoff.js';
import {celebrate} from './idea-journey.js';
import {money} from './run-usage.js';

const $ = id => document.getElementById(id);
let lastHistory;
const contains = (run, idea) => (run.review?.outputs || run.outputs)?.some(out => out.file === idea.file && out.digest === idea.digest);

export function openIdeas(portfolio, run) {
  const list = $('portfolio-idea-list');
  const filter = $('idea-filter');
  const options = [new Option('All ideas',''),new Option('New startups','new-startup')];
  for (const project of portfolio.halls) options.push(new Option(project.name,project.name));
  if (run) options.push(new Option('This run','@run',true,true));
  filter.replaceChildren(...options);
  filter.onchange = () => {
    const ideas = portfolio.ideas.filter(idea => filter.value === '@run' ? contains(run,idea) :
      !filter.value || idea.target === filter.value);
    $('idea-research').disabled = portfolio.halls.some(h=>h.name===filter.value && h.research?.enabled===false);
    list.replaceChildren(...ideas.map(ideaRow));
    if (!ideas.length) list.textContent = 'No matching ideas yet. Start new research with Sprowi.';
    list.scrollTop = 0;
  };
  filter.onchange();
  $('idea-research').onclick = () => {
    if (portfolio.halls.some(h=>h.name===filter.value && h.research?.enabled===false)) return;
    $('portfolio-ideas-dialog').close();
    startResearch(portfolio.halls.find(h=>h.name===filter.value)?.name);
  };
  $('portfolio-ideas-dialog').showModal();
}

export async function startResearch(project) {
  if (project) {
    if (!await openProjectIdeas(project)) return;
  } else $('portfolio-discovery').click();
  if ($('line-new').disabled) return;
  $('line-new').click();
}

export function showResearch(portfolio,project='') {
  const runs = (portfolio.discovery_runs || []).filter(r=>!project || r.project===project);
  const key = JSON.stringify([project,runs,portfolio.ideas.map(i=>[i.file,i.digest])]);
  if (key === lastHistory) return;
  lastHistory = key;
  const latest = runs.find(r=>r.outcome==='passed' && portfolio.ideas.some(i=>contains(r,i)));
  const lastKey = project ? 'last-research:'+project : 'last-research';
  if (latest && localStorage.getItem(lastKey) !== latest.job) {
    localStorage.setItem(lastKey,latest.job);
    celebrate('found',latest.outputs.length+' suggestions · '+(latest.project || 'New startups'));
  }
  $('research-summary').textContent = runs.length ? 'Research runs · '+runs.length : 'No research runs yet';
  $('research-list').replaceChildren(...runs.map(run => {
    const row = document.createElement('li');
    const status = {running:'Running',failed:'Stopped',passed:'Done'}[run.outcome];
    const when = new Date(run.started).toLocaleString('en-GB',{dateStyle:'short',timeStyle:'short'});
    row.textContent = [when,run.project || 'New startups',status].join(' · ');
    const info = document.createElement('small');
    const duration = run.finished && Math.round((Date.parse(run.finished)-Date.parse(run.started))/1000)+' s';
    info.textContent = [duration,run.measurement?.usage && run.measurement.usage.total.toLocaleString('en-GB')+' tokens',
      run.measurement?.costs && money(run.measurement.costs.api_eur),run.commit?.slice(0,8),
      run.review && 'Merged · '+run.review.merge.slice(0,8),run.error].filter(Boolean).join(' · ');
    info.title = run.job;
    row.append(info);
    const report = document.createElement('a');
    report.href = '?lauf=' + encodeURIComponent(run.job);
    report.textContent = 'View run';
    row.append(report);
    const action = document.createElement('button');
    action.className = 'quiet';
    if (run.outcome === 'passed') {
      const n = portfolio.ideas.filter(i=>contains(run,i)).length;
      action.textContent = 'Open '+n+' ideas';
      action.disabled = !n;
      action.onclick = () => openIdeas(portfolio,run);
    } else {
      action.textContent = 'Prepare again';
      action.onclick = () => startResearch(run.project);
    }
    if (run.outcome !== 'running') row.append(action);
    if (!run.review && run.outputs?.length && /^[a-f0-9]{40}$/.test(run.commit)) {
      const review = document.createElement('details');
      const summary = document.createElement('summary');
      summary.textContent = 'Prepare private PR';
      const code = document.createElement('code');
      code.textContent = 'projects/tooling/startup-factory-hub/scripts/sprowi.sh discover propose --commit '+run.commit;
      review.append(summary,'Run this in the portfolio while this commit is the current revision. ',code);
      row.append(review);
    }
    return row;
  }));
}
