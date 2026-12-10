const $ = id => document.getElementById(id);
let hooks, attempt = null, provider = null, timer = null, generation = 0, reconnectAccount = null, reconnectProvider = null;
function stopPolling() { clearTimeout(timer); timer = null; }
function clearAttempt() {
  sessionStorage.removeItem('factory-browser-login');
  sessionStorage.removeItem('factory-browser-login-provider');
}
function message(text, copied = false) {
  $('browser-login-status').textContent = text;
  $('browser-login-status').classList.toggle('copy-success', copied);
}
async function copyCode(request = generation) {
  const code = $('browser-login-code').textContent;
  if (!code || $('browser-login-device').hidden) return;
  try {
    await navigator.clipboard.writeText(code);
    if (request === generation && !$('browser-login-device').hidden && $('browser-login-code').textContent === code) {
      message('Zwischenablage kopiert', true);
    }
  } catch {
    if (request === generation && !$('browser-login-device').hidden && $('browser-login-code').textContent === code) {
      message('Automatisches Kopieren nicht möglich. Nutze das Kopier-Icon oder markiere und kopiere den Code.');
    }
  }
}
function hideDevice() {
  $('browser-login-start').hidden = false;
  $('browser-login-device').hidden = true;
  $('browser-login-code').textContent = '';
  $('browser-login-link').hidden = true;
  $('browser-login-cancel').hidden = true;
}
function showDevice(value) {
  if (!value.user_code || !value.authorization_url) return;
  const url = new URL(value.authorization_url);
  if (url.origin !== 'https://auth.openai.com' || url.pathname !== '/codex/device' || url.search || url.hash) {
    throw new Error('Ungültige Anmeldeseite.');
  }
  $('browser-login-code').textContent = value.user_code;
  $('browser-login-start').hidden = true;
  $('browser-login-device').hidden = false;
  $('browser-login-link').href = url.href;
  $('browser-login-link').hidden = false;
  $('browser-login-cancel').hidden = false;
}
async function loadModels(request = generation) {
  $('browser-login-connect').disabled = true;
  $('browser-login-model').replaceChildren();
  message('Verfügbare Modelle werden geladen …');
  try {
    const data = await hooks.api(provider ? '/model-providers/' + provider.id + '/models' : '/provider/browser-login/' + attempt.id + '/models');
    if (request !== generation) return;
    $('browser-login-model').replaceChildren(...data.models.map(m => new Option(m, m)));
    if (provider?.model) $('browser-login-model').value = provider.model;
    $('browser-login-selection').hidden = false;
    $('browser-login-connect').disabled = !$('browser-login-model').value;
    message((provider?.account_email || attempt?.email || 'ChatGPT') + ' · Angemeldet. Modell auswählen und Verbindung prüfen.');
  } catch (error) {
    if (request === generation) { $('browser-login-selection').hidden = false; message(error.message); }
  }
}
async function poll(request) {
  if (request !== generation || !attempt) return;
  try {
    const result = await hooks.api('/provider/browser-login/' + attempt.id);
    if (request !== generation) return;
    attempt = {...attempt, ...result};
    if (['authorized', 'connected'].includes(result.status)) {
      hideDevice();
      await loadModels(request);
      if (request === generation) $('browser-login-start').disabled = false;
      return;
    }
    if (['failed', 'cancelled'].includes(result.status)) {
      clearAttempt();
      message(result.error || 'Anmeldung abgebrochen.');
      $('browser-login-start').disabled = false;
      hideDevice();
      return;
    }
    const firstCode = result.status === 'waiting' && !$('browser-login-code').textContent;
    showDevice(result);
    if (firstCode) await copyCode(request);
    timer = setTimeout(() => poll(request), 1500);
  } catch (error) {
    if (request === generation) {
      clearAttempt();
      message(error.message);
      $('browser-login-start').disabled = false;
      hideDevice();
    }
  }
}
export async function openBrowserLogin(saved) {
  stopPolling();
  const request = ++generation;
  provider = saved?.oauth_id ? saved : null;
  reconnectAccount = provider?.oauth_id || null;
  reconnectProvider = provider?.id || null;
  attempt = null;
  hideDevice();
  $('browser-login-selection').hidden = true;
  $('browser-login-model').replaceChildren();
  $('browser-login-start').disabled = false;
  $('browser-login-start').textContent = provider ? 'Erneut mit ChatGPT anmelden' : 'Continue with ChatGPT';
  message('Zuerst den Anmeldecode kopieren, danach weiter zu OpenAI.');
  const id = sessionStorage.getItem('factory-browser-login');
  if (id && (sessionStorage.getItem('factory-browser-login-provider') || null) === reconnectProvider) {
    attempt = {id};
    provider = null;
    $('browser-login-start').disabled = true;
    message('Anmeldung wird fortgesetzt. Kopiere den Code und wähle „Weiter zu OpenAI“.');
    await poll(request);
  } else if (provider?.protocol === 'codex') {
    await loadModels(request);
  } else if (provider) {
    message('Bitte diesen bisherigen Zugang einmal über die neue Gerätecode-Anmeldung verbinden.');
  }
}
export function initBrowserLogin(value) {
  hooks = value;
  $('browser-login-start').onclick = async () => {
    stopPolling();
    const request = ++generation, account = provider?.oauth_id || reconnectAccount, prior = attempt;
    attempt = null;
    hideDevice();
    $('browser-login-start').disabled = true;
    $('browser-login-selection').hidden = true;
    message('Anmeldecode wird vorbereitet …');
    let started;
    try {
      if (prior?.status === 'waiting') await hooks.api('/provider/browser-login/' + prior.id + '/cancel', {});
      started = await hooks.api('/provider/browser-login', {account_id: account});
      if (request !== generation) {
        await hooks.api('/provider/browser-login/' + started.id + '/cancel', {});
        return;
      }
      attempt = started;
      $('browser-login-cancel').hidden = false;
      sessionStorage.setItem('factory-browser-login', started.id);
      sessionStorage.setItem('factory-browser-login-provider', reconnectProvider || '');
      provider = null;
      showDevice(started);
      message(started.status === 'waiting' ? 'Code bereit. Kopiere ihn und wähle anschließend „Weiter zu OpenAI“.' : 'Anmeldecode wird vorbereitet …');
      poll(request);
      await copyCode(request);
    } catch (error) {
      if (request === generation) {
        clearAttempt();
        hideDevice();
        message(error.message);
        $('browser-login-start').disabled = false;
      }
    }
  };
  $('browser-login-copy').onclick = () => copyCode();
  $('browser-login-cancel').onclick = async () => {
    if (!attempt) return;
    const request = generation;
    try {
      const result = await hooks.api('/provider/browser-login/' + attempt.id + '/cancel', {});
      if (request !== generation) return;
      attempt = {...attempt, ...result};
      if (result.status !== 'cancelled') { await poll(request); return; }
      stopPolling(); generation++;
      clearAttempt();
      message('Anmeldung abgebrochen.');
      $('browser-login-start').disabled = false;
      hideDevice();
    } catch (error) { if (request === generation) message(error.message); }
  };
  $('browser-login-models').onclick = () => loadModels();
  $('browser-login-model').onchange = () => { $('browser-login-connect').disabled = !$('browser-login-model').value; };
  $('browser-login-connect').onclick = async () => {
    const request = generation, button = $('browser-login-connect');
    button.disabled = true;
    message('Modellverbindung wird mit einer kurzen Antwort geprüft …');
    try {
      const model = $('browser-login-model').value;
      const result = await hooks.api(provider ? '/model-providers' : '/provider/browser-login/' + attempt.id + '/connect', provider
        ? {id: provider.id, name: provider.name, base_url: provider.base_url, protocol: provider.protocol, model, api_key: ''}
        : {model});
      if (request !== generation) return;
      provider = result;
      reconnectAccount = result.oauth_id;
      reconnectProvider = result.id;
      clearAttempt();
      message(result.name + ' verbunden und geprüft · ' + result.model + ' ✓');
      await hooks.refresh();
    } catch (error) { if (request === generation) message(error.message); }
    finally { if (request === generation) button.disabled = !$('browser-login-model').value; }
  };
}
