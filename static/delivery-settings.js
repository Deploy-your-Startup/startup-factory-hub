const el = (tag, text = '') => Object.assign(document.createElement(tag), {textContent:text});
const modes = {
  pull_request:'Open a pull request', branch:'Push a branch', local:'Keep a branch in the Hub', none:'No delivery',
};
let ids = 0;

// The server sends the current choices and only the options this line accepts.
export function deliveryForm(panel, current, pending, save) {
  const {options} = current;
  const form = el('form'), status = el('p'), button = el('button','Save delivery');
  form.className = 'skill-form delivery-form';
  status.className = 'hint';
  status.setAttribute('role','status');
  button.className = 'primary';

  const group = title => {
    const fields = el('fieldset');
    fields.append(el('legend',title));
    form.append(fields);
    return fields;
  };
  // A disabled control always says why, also to screen readers.
  const field = (host, title, input, wide = false) => {
    const cell = el('div'), label = el('label',title), note = el('small');
    input.id = label.htmlFor = 'delivery-field-'+(++ids);
    note.id = input.id+'-note';
    input.setAttribute('aria-describedby',note.id);
    if (input.type === 'checkbox') {
      const line = el('div');
      line.className = 'delivery-check';
      line.append(input,label);
      cell.append(line,note);
    } else cell.append(label,input,note);
    if (wide) cell.className = 'delivery-wide';
    host.append(cell);
    return {input, set(enabled, text = '') { input.disabled = pending || !enabled; note.textContent = text; }};
  };
  const pick = (host, title, choices, value) => {
    const select = el('select');
    for (const [key,text] of choices) select.add(new Option(text,key,false,key === value));
    return field(host,title,select);
  };
  const write = (host, title, tag, value, wide) => {
    const input = el(tag);
    input.value = value;
    if (tag === 'textarea') input.rows = 4;
    return field(host,title,input,wide);
  };
  const offered = (values, value) => values.includes(value) ? values : [value,...values];

  const result = group('Result');
  const mode = pick(result,'After the checks',offered(options.mode,current.mode).map(key=>[key,modes[key]]),current.mode);
  const automatic = pick(result,'Delivery starts',[['true','Automatically'],['false','When I confirm it']],String(current.automatic));
  const planning = pick(result,'Planning documents',
    [['internal','Keep in the Hub'],['include','Add to the branch']],current.planning_documents);

  const request = group('Pull request');
  const target = write(request,'Target branch','input',current.target);
  target.input.required = true;
  const drafts = {true:'Draft', false:'Ready for review'};
  const draft = pick(request,'Open as',offered(options.draft.map(String),String(current.draft)).map(key=>[key,drafts[key]]),String(current.draft));
  const kind = pick(request,'Text written by',offered(options.kind,current.kind || 'script')
    .map(key=>[key,{agent:'Agent',script:'Script'}[key]]),current.kind || 'script');
  const types = write(request,'Allowed title types','input',current.title_types.join(', '));
  types.input.placeholder = 'Any title';
  const instructions = write(request,'Instructions for the agent','textarea',current.instructions,true);
  instructions.input.maxLength = 8000;

  const github = group('GitHub workflows');
  const ci = write(github,'Wait for these workflows','textarea',current.ci.join('\n'));
  ci.input.placeholder = 'One exact workflow name per line';
  const routes = options.ci_failed.map(item=>[item.id,'Send back to '+item.label]);
  if (current.ci_failed && !options.ci_failed.some(item=>item.id === current.ci_failed)) {
    routes.unshift([current.ci_failed,'Go to '+current.ci_failed]);
  }
  const failed = pick(github,'If a workflow fails',[['','Leave the pull request open and tell me'],...routes],current.ci_failed || '');

  const checks = group('Approved scenarios');
  const box = el('input');
  box.type = 'checkbox';
  box.checked = current.require_scenarios;
  const scenarios = field(checks,'Require a passing test for every approved scenario',box,true);

  const names = input => input.value.split('\n').map(name=>name.trim()).filter(Boolean);
  const station = !!current.station;
  let active;
  function update() {
    const pull = mode.input.value === 'pull_request', remote = pull || mode.input.value === 'branch';
    const agent = pull && kind.input.value === 'agent';
    const waits = pull && options.github && automatic.input.value === 'true';
    const only = pull ? '' : 'Only for pull requests.';
    active = {pull,agent,waits};
    mode.set(true,!station && !options.mode.includes('pull_request')
      ? 'This line has no delivery station. Add one under “Project & YAML” to push a branch or open a pull request.'
      : remote && !options.github ? 'This project is not on GitHub. The branch is kept until you push it yourself.' : '');
    automatic.set(remote && options.github,remote ? '' : 'Nothing leaves the Hub.');
    planning.set(mode.input.value !== 'none');
    target.set(pull,only);
    draft.set(pull && options.draft.length > 1,only || (options.draft.length > 1 ? '' : 'Fixed by the product review rule of this line.'));
    kind.set(pull && options.kind.length > 1,!pull && current.kind === 'agent'
      ? 'Only for pull requests. Saving switches to the script and removes the agent’s instructions and model.'
      : only || (options.kind.length < 2 ? 'Fixed for this line.' : current.kind === 'agent' && !agent
        ? 'Saving removes the agent’s instructions and model.' : agent ? '' : 'Uses the summary of the finished work.'));
    types.set(agent,agent ? 'Separate with commas, for example feat, fix, docs. Leave empty to allow any title.' : 'Checked when an agent writes the text.');
    instructions.set(agent,agent ? 'Added to the built-in task. The agent also reads the project’s pull request template.' : 'Only for the agent.');
    ci.set(waits,waits ? 'Use the names shown on GitHub. The project’s token needs read access to Actions.'
      : (options.github ? 'Needs a pull request that starts automatically.' : 'Needs a project on GitHub.')
        + (names(ci.input).length ? ' Saving removes these workflows.' : ''));
    const listed = waits && names(ci.input).length > 0;
    failed.set(listed && routes.length > 0,!listed ? 'Name a workflow first.' + (failed.input.value ? ' Saving removes this route.' : '')
      : !routes.length ? 'This line cannot send a failed workflow back to a station.' : failed.input.value ? 'Each return counts as one rework round.' : '');
    active.listed = listed;
    scenarios.set(!options.scenarios_blocked || current.require_scenarios,options.scenarios_blocked
      ? 'Not available: '+options.scenarios_blocked.replace('require_scenarios needs','this line needs')
      : 'The final check fails when a scenario has no executed, passing test.');
  }
  form.oninput = update;
  update();
  status.textContent = pending ? 'Apply the open proposal first.'
    : 'You review the change to factory.yaml before it is saved. It applies to new orders.';
  button.disabled = pending;
  form.append(button,status);
  panel.append(form);

  form.onsubmit = async event => {
    event.preventDefault();
    if (button.disabled) return;
    const delivery = {
      mode:mode.input.value, target:target.input.value.trim(), draft:draft.input.value === 'true',
      automatic:automatic.input.value === 'true', planning_documents:planning.input.value,
      ci:active.waits ? names(ci.input) : [], title_types:types.input.value.split(/[\s,]+/).filter(Boolean),
      require_scenarios:box.checked,
    };
    if (station) {
      // A complete line cannot keep an agent for a pull request it does not open.
      delivery.kind = active.pull || options.kind.length < 1 ? kind.input.value : 'script';
      if (delivery.kind === 'agent') delivery.instructions = instructions.input.value.trim();
      delivery.ci_failed = active.listed ? failed.input.value || null : null;
    }
    button.disabled = true;
    try {
      await save(delivery);
    } catch (error) {
      status.textContent = error.message;
      button.disabled = false;
    }
  };
}
