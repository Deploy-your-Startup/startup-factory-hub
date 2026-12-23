// Files for an order or an answer. The Hub stores them first; the action then sends only IDs and names.
import {config} from './windmill-api.js';

const MAX_FILES = 20, MAX_BYTES = 50 * 1024 * 1024;
const element = (tag, value = '', cls = '') => Object.assign(document.createElement(tag), {textContent:value, className:cls});

export function fileSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  return bytes < 1024 ** 2 ? Math.round(bytes / 1024) + ' KB' : (bytes / 1024 ** 2).toFixed(1) + ' MB';
}

function upload(file, onProgress, signal) {
  // fetch has no upload progress.
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('POST', '/api/v1/attachments');
    request.setRequestHeader('X-Factory-Local', '1');
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    request.upload.onprogress = event => event.lengthComputable && onProgress(event.loaded / event.total);
    request.onerror = () => reject(new Error('The upload was interrupted.'));
    request.onload = () => {
      let data = {};
      try { data = JSON.parse(request.responseText); } catch { /* A proxy may answer without JSON. */ }
      if (request.status === 200) resolve(data);
      else reject(new Error(data.detail || 'The upload failed (' + request.status + ').'));
    };
    signal.addEventListener('abort', () => request.abort());
    request.send(file);
  });
}

// One picker per form. Every order or question keeps its own files, like its text draft.
export function attachmentPicker(host, textarea, dropZone = host) {
  const drafts = new Map();
  let key = '', enabled = false;
  const input = Object.assign(element('input'), {type:'file', multiple:true, hidden:true});
  const button = Object.assign(element('button', '+ Attach files', 'quiet'), {type:'button'});
  const list = element('ul', '', 'attachment-list'), error = element('p', '', 'dialog-error');
  error.setAttribute('role', 'alert');
  list.setAttribute('aria-label', 'Attached files');
  host.classList.add('attachment-picker');
  host.hidden = true;
  const hint = element('span', 'Any format, up to 50 MB per file. You can also drop or paste files.', 'hint');
  host.append(button, hint, input, list, error);
  const files = () => drafts.get(key) || [];

  function render() {
    list.replaceChildren(...files().map(entry => {
      const row = element('li');
      const state = entry.error || (entry.id ? fileSize(entry.size) : Math.round(entry.progress * 100) + ' %');
      const remove = Object.assign(element('button', '✕', 'quiet'), {type:'button'});
      remove.setAttribute('aria-label', 'Remove ' + entry.name);
      remove.onclick = () => {
        entry.stop.abort();
        const kept = files().filter(item => item !== entry);
        drafts.set(key, kept);
        render();
        (list.querySelector('button') || button).focus();
      };
      row.toggleAttribute('data-failed', Boolean(entry.error));
      row.append(element('span', entry.name, 'attachment-name'), element('small', state), remove);
      return row;
    }));
    list.hidden = !files().length;
  }

  function add(selected) {
    error.textContent = '';
    const owner = key, current = [...files()];
    for (const file of selected) {
      if (current.length >= MAX_FILES) { error.textContent = `You can attach at most ${MAX_FILES} files.`; break; }
      if (!file.size) { error.textContent = `${file.name} is empty or a folder.`; continue; }
      if (file.size > MAX_BYTES) { error.textContent = `${file.name} is larger than 50 MB.`; continue; }
      const entry = {name:file.name || 'pasted-file', size:file.size, progress:0, stop:new AbortController()};
      current.push(entry);
      const refresh = () => { if (key === owner) render(); };
      upload(file, value => { entry.progress = value; refresh(); }, entry.stop.signal)
        .then(data => { entry.id = data.id; }, failure => { entry.error = failure.message; })
        .finally(refresh);
    }
    drafts.set(owner, current);
    render();
  }

  button.onclick = () => input.click();
  input.onchange = () => { add([...input.files]); input.value = ''; };
  textarea.addEventListener('paste', event => {
    const pasted = [...event.clipboardData?.files || []];
    // Office apps add a picture of copied text. Keep the text in that case.
    if (!enabled || !pasted.length || event.clipboardData.getData('text/plain')) return;
    event.preventDefault();
    add(pasted);
  });
  const carriesFiles = event => enabled && !host.closest('[hidden]') && event.dataTransfer?.types.includes('Files');
  dropZone.addEventListener('dragover', event => {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    host.dataset.drop = '';
  });
  dropZone.addEventListener('dragleave', event => {
    if (!dropZone.contains(event.relatedTarget)) delete host.dataset.drop;
  });
  dropZone.addEventListener('drop', event => {
    delete host.dataset.drop;
    if (!carriesFiles(event)) return;
    event.preventDefault();
    add([...event.dataTransfer.files]);
  });
  config().then(value => { enabled = Boolean(value.uploads); host.hidden = !enabled; }, () => {});

  return {
    show(owner) { if (key !== owner) { key = owner; error.textContent = ''; render(); } },
    any: () => files().length > 0,
    clear(owner) { drafts.delete(owner); if (key === owner) render(); },
    // The fields of the request. An unfinished or failed upload must not be lost silently.
    fields() {
      if (files().some(entry => entry.error)) throw new Error('Remove the files that could not be uploaded, or attach them again.');
      if (files().some(entry => !entry.id)) throw new Error('Your files are still uploading. Please wait a moment.');
      return files().length ? {attachments:files().map(({id, name}) => ({id, name}))} : {};
    },
  };
}

export function showAttachments(host, attachments = []) {
  host.hidden = !attachments.length;
  const signature = JSON.stringify(attachments.map(item => item.id));
  if (host.dataset.signature === signature) return;
  host.dataset.signature = signature;
  host.replaceChildren(...attachments.map(item => {
    const row = element('li');
    row.append(element('span', item.name, 'attachment-name'), element('small', fileSize(item.size)));
    return row;
  }));
}
