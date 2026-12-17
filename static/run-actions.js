export const isOpen = entry => !entry.previous && ['waiting','running','queued'].includes(entry.status);

export function runAction(item) {
  if (item.status==='waiting') {
    if (item.statusLabel==='Answer needed') return 'Answer question';
    if (item.statusLabel==='Approval needed') return 'Review plan';
    if (item.statusLabel==='Budget approval needed') return 'Review budget';
    return 'Open decision';
  }
  if (item.status==='interrupted') return 'Check stopped run';
  return item.status==='passed' ? 'View result' : 'View progress';
}

export function priorityRun(plot) {
  const entries=(plot.entries || []).filter(item=>!item.previous && item.status===plot.status);
  return entries.length===1 && entries[0].runId ? entries[0] : null;
}
