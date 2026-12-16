export const reviewDraftKey=target=>'factory-plan-review:'+target.runId+':'+(target.digest||target.sha);
export const reviewComment=a=>a?.bodies?.find(b=>b.purpose==='commenting')?.value||'';
export const reviewQuote=a=>a.target.selector.map(s=>s.quote).join('\n');
export function readReviewDraft(key){
 try{const draft=JSON.parse(sessionStorage.getItem(key));if(!draft?.files||typeof draft.files!=='object'||Array.isArray(draft.files))return {files:{}};
  for(const [path,file] of Object.entries(draft.files))if(!file||typeof file.hash!=='string'||!Array.isArray(file.annotations)||!file.annotations.every(a=>a&&typeof a.id==='string'&&Array.isArray(a.bodies)&&a.bodies.every(b=>b&&typeof b.value==='string')&&Array.isArray(a.target?.selector)&&a.target.selector.every(s=>s&&typeof s.quote==='string'&&Number.isInteger(s.start)&&Number.isInteger(s.end))))delete draft.files[path];
  return draft;
 }catch{return {files:{}};}
}
export const reviewEntries=draft=>Object.entries(draft.files).flatMap(([path,file])=>file.annotations.filter(a=>reviewComment(a).trim()).map(annotation=>({path,annotation})));
export function reviewFeedback(target,draft=readReviewDraft(reviewDraftKey(target))){
 const entries=reviewEntries(draft);
 return entries.length?'Inline annotations on plan revision '+target.sha+'\n\n'+entries.map(({path,annotation:a},i)=>`${i+1}. ${path}\nPassage: ${reviewQuote(a)}\nAnnotation: ${reviewComment(a)}`).join('\n\n'):'';
}
export function writeReviewDraft(key,draft){
 if(reviewEntries(draft).length)sessionStorage.setItem(key,JSON.stringify(draft));else sessionStorage.removeItem(key);
 window.dispatchEvent(new CustomEvent('review-draft-change',{detail:{key}}));
}
export function clearReviewDraft(target){writeReviewDraft(reviewDraftKey(target),{files:{}});}
