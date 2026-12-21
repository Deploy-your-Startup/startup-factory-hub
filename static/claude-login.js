// Only the process running Claude Code can decrypt this one-time terminal input.
async function seal(publicKey, code) {
  const key = await crypto.subtle.importKey('spki', Uint8Array.from(atob(publicKey), c => c.charCodeAt(0)),
    {name:'RSA-OAEP', hash:'SHA-256'}, false, ['encrypt']);
  const encrypted = await crypto.subtle.encrypt({name:'RSA-OAEP'}, key, new TextEncoder().encode(code));
  return btoa(String.fromCharCode(...new Uint8Array(encrypted)));
}

export function claudeLogin(container, api, refresh, connected = false) {
  const panel = document.createElement('div');
  panel.innerHTML = `<button class="primary" type="button">Continue with Claude</button>
    <p role="status" class="hint"></p>
    <form hidden>
      <a target="_blank" rel="noopener noreferrer" class="primary device-continue">Open Anthropic ↗</a>
      <label>One-time code from Anthropic
        <input type="password" autocomplete="off" required maxlength="190" spellcheck="false">
      </label>
      <button class="primary">Finish sign-in</button>
    </form>
    <button class="quiet" type="button" hidden>Cancel Claude sign-in</button>`;
  container.append(panel);
  const [start, finish, cancel] = panel.querySelectorAll('button');
  const status = panel.querySelector('p'), form = panel.querySelector('form');
  const input = form.querySelector('input'), link = form.querySelector('a');
  const dialog = document.getElementById('provider-dialog');
  if (connected) {
    start.textContent = 'Sign in again with Claude';
    start.className = 'quiet';
  }
  const path = '/provider/browser-login';
  let active = null;
  function reset(message) {
    active = null;
    input.value = '';
    link.removeAttribute('href');
    cancel.hidden = form.hidden = true;
    start.hidden = false;
    status.textContent = message;
  }
  async function stop() {
    const run = active;
    dialog.removeEventListener('close', stop);
    reset('');
    if (run?.id && !run.submitted) await api(path+'/'+run.id+'/cancel', {}).catch(() => {});
  }
  cancel.onclick = stop;
  start.onclick = async () => {
    if (!window.crypto?.subtle) return reset('Use HTTPS or localhost to sign in securely.');
    dialog.addEventListener('close', stop, {once:true});
    const run = active = {};
    start.hidden = true;
    cancel.hidden = false;
    status.textContent = 'Starting Claude Code…';
    try {
      const result = await api(path, {provider:'claude'});
      run.id = result.id;
      if (active !== run) return await api(path+'/'+run.id+'/cancel', {});
      while (active === run) {
        const value = await api(path+'/'+run.id);
        if (active !== run) return;
        if (value.status === 'authorized') {
          reset('Signed in. Loading models…');
          return await refresh();
        }
        if (value.status === 'waiting' && !run.key) {
          const url = new URL(value.authorization_url);
          if (!['https://claude.com/cai/oauth/authorize','https://claude.ai/oauth/authorize'].includes(url.origin+url.pathname)
              || url.username || url.password || url.hash || !value.public_key) throw new Error('Invalid Claude sign-in link.');
          run.key = value.public_key;
          link.href = url.href;
          status.textContent = connected
            ? 'Completing sign-in replaces the Claude account for all workers in this Hub. Open Anthropic and paste the new code here.'
            : 'Sign in at Anthropic, then paste the code here.';
          form.hidden = false;
          link.focus();
        } else if (!['starting','waiting','verifying'].includes(value.status)) {
          return reset(value.error || 'Sign-in ended. Try again.');
        }
        await new Promise(resolve => setTimeout(resolve, 1500));
      }
    } catch (error) {
      if (active === run) {
        void stop();
        status.textContent = error.message;
      }
    }
  };
  form.onsubmit = async event => {
    event.preventDefault();
    const run = active;
    if (!run?.key || finish.disabled) return;
    finish.disabled = true;
    try {
      const ciphertext = await seal(run.key, input.value.trim());
      if (active !== run) return;
      input.value = '';
      run.submitted = true;
      form.hidden = cancel.hidden = true;
      status.textContent = 'Checking sign-in with Claude Code…';
      await api(path, {provider:'claude', terminal_input:{attempt_id:run.id, ciphertext}});
    } catch {
      if (active === run) {
        run.submitted = false;
        void stop();
        status.textContent = 'Could not submit the code. Start again.';
      }
    } finally { finish.disabled = false; }
  };
  return stop;
}
