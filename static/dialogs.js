// Use the same cancel path as Escape so each dialog can veto dismissal.
const edits = new WeakMap();
document.addEventListener('input', event => {
  const field = event.target;
  const dialog = field.closest('dialog:modal');
  if (!dialog || !event.isTrusted ||
      !field.matches('textarea, input:not([type]), input:is([type=text],[type=number],[type=url],[type=password],[type=email]), form select, form input:is([type=checkbox],[type=radio]), [contenteditable=true]')) return;
  if (!edits.has(dialog)) edits.set(dialog, new Set());
  edits.get(dialog).add(field);
});
document.addEventListener('close', event => edits.delete(event.target), true);

function changed(field) {
  if (field.matches('select')) {
    const defaults = [...field.options].filter(option => option.defaultSelected);
    if (!defaults.length && !field.multiple) return field.selectedIndex !== 0;
    return [...field.options].some(option => option.defaultSelected !== option.selected);
  }
  if (field.matches('[type=checkbox],[type=radio]')) return field.checked !== field.defaultChecked;
  return (field.value ?? field.textContent) !== (field.defaultValue ?? '');
}

function dismiss(dialog) {
  const draft = [...(edits.get(dialog) || [])].some(field =>
    dialog.contains(field) && field.getClientRects().length &&
    changed(field));
  if (draft && !confirm('Close this dialog? Unsaved edits may be lost.')) return;
  if (dialog.requestClose) dialog.requestClose();
  else if (dialog.dispatchEvent(new Event('cancel', {cancelable:true}))) dialog.close();
}

function backdrop(event) {
  const dialog = event.target;
  if (!dialog.matches('dialog:modal')) return;
  const box = dialog.getBoundingClientRect();
  if (event.clientX < box.left || event.clientX >= box.right ||
      event.clientY < box.top || event.clientY >= box.bottom) return dialog;
}

let press;
document.addEventListener('pointerdown', event => {
  press = event.isPrimary && event.button === 0 ? backdrop(event) : null;
}, true);
document.addEventListener('pointercancel', () => { press = null; }, true);
document.addEventListener('click', event => {
  const dialog = press;
  press = null;
  if (dialog && event.detail && backdrop(event) === dialog) dismiss(dialog);
}, true);
