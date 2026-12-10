import {createTextAnnotator,marked,DOMPurify} from './vendor/reader/reader.js';
import {reviewDraftKey,readReviewDraft,reviewEntries,reviewFeedback,reviewComment as comment,reviewQuote as quote,writeReviewDraft,clearReviewDraft} from './review-drafts.js';
const $=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
let annotator=null,current=null,selected=null,generation=0,sending=false,positionFrame=null;
const clean=a=>({id:a.id,bodies:a.bodies.map(b=>({id:b.id,annotation:a.id,purpose:b.purpose,value:b.value})),target:{annotation:a.id,selector:a.target.selector.map(s=>({quote:s.quote,start:s.start,end:s.end}))}});
function allComments(){return reviewEntries(current?.draft||{files:{}});}
function error(message){$('reader-error').textContent=message;}
function persist(){
 if(!current||!annotator)return;
 current.draft.files[current.path]={hash:current.hash,annotations:annotator.getAnnotations().filter(a=>comment(a).trim()).map(clean)};
 try{writeReviewDraft(current.key,current.draft);}catch{error('Der Browser konnte den Entwurf nicht speichern. Bitte die Kommentare vor dem Schließen kopieren.');}
 renderComments();
}
function positionComment(){
 const form=$('reader-comment-form');
 if(!selected||form.hidden||!$('reader').open)return;
 const dialog=$('reader').getBoundingClientRect(),documentBox=$('reader-document').getBoundingClientRect();
 const viewport=window.visualViewport;
 const left=Math.max(dialog.left,viewport?.offsetLeft||0)+10;
 const top=Math.max(dialog.top,viewport?.offsetTop||0)+10;
 const right=Math.min(dialog.right,(viewport?.offsetLeft||0)+(viewport?.width||window.innerWidth))-10;
 const bottom=Math.min(dialog.bottom,(viewport?.offsetTop||0)+(viewport?.height||window.innerHeight))-10;
 const width=Math.min(340,Math.max(0,right-left)),gap=10;
 form.style.width=width+'px';form.style.maxHeight=Math.max(0,bottom-top)+'px';
 const rects=selected.target.selector.flatMap(s=>s.range?[...s.range.getClientRects()]:[]).filter(r=>r.width&&r.height);
 const visible=rects.filter(r=>r.bottom>Math.max(top,documentBox.top)&&r.top<Math.min(bottom,documentBox.bottom));
 const anchor=visible.at(-1)||rects.at(-1)||documentBox;
 const height=form.getBoundingClientRect().height;
 let x,y;
 if(anchor.right+gap+width<=right){x=anchor.right+gap;y=anchor.top;}
 else if(anchor.left-gap-width>=left){x=anchor.left-gap-width;y=anchor.top;}
 else{
  x=anchor.left;
  y=anchor.bottom+gap+height<=bottom?anchor.bottom+gap:anchor.top-gap-height;
 }
 form.style.left=Math.max(left,Math.min(x,right-width))+'px';
 form.style.top=Math.max(top,Math.min(y,bottom-height))+'px';
}
function schedulePosition(){
 if(positionFrame!==null)return;
 positionFrame=requestAnimationFrame(()=>{positionFrame=null;positionComment();});
}
function choose(annotations){
 const next=annotations?.[0]||null;if(next&&next.id===selected?.id)return;selected=next;$('reader-comment-form').hidden=!selected;
 if(selected){
  $('reader-quote').textContent=quote(selected);$('reader-comment').value=comment(selected);$('reader-comment-delete').hidden=!comment(selected);
  const request=generation,id=selected.id;
  requestAnimationFrame(()=>{
   if(request!==generation||selected?.id!==id||!$('reader').open||$('reader-comment-form').hidden)return;
   positionComment();
   $('reader-comment').focus({preventScroll:true});
  });
 }
}
function renderComments(){
 const list=$('reader-comments');list.replaceChildren();const entries=allComments();
 $('reader-comment-count').textContent=entries.length+' '+(entries.length===1?'Anmerkung':'Anmerkungen');
 $('reader-submit').disabled=sending||!current?.onSubmit||entries.length===0;
 for(const {path,annotation:a} of entries){const card=node('button',undefined,'reader-comment-card');card.type='button';
  card.append(node('small',path.split('/').at(-1)),node('blockquote',quote(a)),node('span',comment(a)));
  if(path===current.path)card.onclick=()=>{annotator.setSelected(a.id);choose([annotator.getAnnotationById(a.id)]);annotator.scrollIntoView(a.id,$('reader-document'));$('reader-comment').focus({preventScroll:true});};
  else{card.disabled=true;card.title='Zum Bearbeiten das zugehörige Dokument öffnen.';}
  list.append(card);
 }
 if(!entries.length)list.append(node('p','Markiere eine Textstelle im Plan und schreibe deine Anmerkung.','hint'));
}
function cleanup(){cancelAnimationFrame(positionFrame);positionFrame=null;$('reader-comment-form').hidden=true;generation++;annotator?.destroy();annotator=null;selected=null;current=null;}
export async function showReader(title,content,options=null){
 cleanup();const request=generation;$('reader-title').textContent=title;error('');$('reader').classList.toggle('plan-reader',!!options);
 $('reader-body').hidden=!!options;$('reader-review').hidden=!options;
 if(!options){$('reader-body').textContent=content;if(!$('reader').open)$('reader').showModal();return;}
 const safe=DOMPurify.sanitize(marked.parse(content,{gfm:true,breaks:false}),{USE_PROFILES:{html:true},FORBID_TAGS:['img','style','input','form','button','iframe','video','audio'],FORBID_ATTR:['style','id','name','class']});
 $('reader-markdown').innerHTML=safe;
 for(const link of $('reader-markdown').querySelectorAll('a')){if(!/^(https?:|mailto:)/i.test(link.getAttribute('href')||''))link.removeAttribute('href');else{link.target='_blank';link.rel='noopener noreferrer';}}
 $('reader-comment-form').hidden=true;$('reader-document-meta').textContent=options.path+' · Stand '+(options.sha||'unbekannt').slice(0,8);
 $('reader-draft-note').textContent=options.onSubmit?'Entwurf in diesem Browser · Erst „Zur Überarbeitung senden“ startet die Planung erneut.':'Entwurf in diesem Browser · Dieser Plan wartet aktuell nicht auf eine Freigabe.';
 $('reader-submit').hidden=!options.onSubmit;
 if(!$('reader').open)$('reader').showModal();$('reader-document').scrollTop=0;
 const hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(content)))].map(b=>b.toString(16).padStart(2,'0')).join('');if(request!==generation)return;
 const key=reviewDraftKey(options),draft=readReviewDraft(key);
 if(draft.files[options.path]&&draft.files[options.path].hash!==hash){delete draft.files[options.path];try{writeReviewDraft(key,draft);}catch{error('Der Browser konnte den aktualisierten Entwurf nicht speichern.');}}
 current={...options,key,hash,draft};
 annotator=createTextAnnotator($('reader-markdown'),{renderer:'SPANS',style:{fill:'#e3bb7b',fillOpacity:.28,underlineColor:'#e3bb7b',underlineThickness:2},user:{id:'factory-human',name:'Du'}});
 annotator.setAnnotations(draft.files[options.path]?.annotations||[]);
 const active=annotator;annotator.on('selectionChanged',()=>{if(annotator===active)choose(active.getSelected());});renderComments();
}
export function initReaderUi(){
 // Keep the editor outside the scrollable document and comment list, inside the modal.
 $('reader').append($('reader-comment-form'));
 document.addEventListener('scroll',event=>{if(!$('reader-comment-form').contains(event.target))schedulePosition();},true);
 window.addEventListener('resize',schedulePosition);
 window.visualViewport?.addEventListener('resize',schedulePosition);
 window.visualViewport?.addEventListener('scroll',schedulePosition);
 new ResizeObserver(schedulePosition).observe($('reader-comment-form'));
 $('reader-comment').addEventListener('keydown',event=>{
  if(event.key!=='Enter'||event.shiftKey||event.ctrlKey||event.altKey||event.metaKey||event.isComposing||event.keyCode===229)return;
  event.preventDefault();
  if(!sending&&$('reader-comment').value.trim())$('reader-comment-form').requestSubmit();
 });
 $('reader').addEventListener('cancel',event=>{if(sending)event.preventDefault();});
 $('reader').addEventListener('close',()=>{if(current&&annotator)persist();cleanup();});
 $('reader-comment-form').onsubmit=event=>{
  event.preventDefault();if(!selected||!annotator)return;const value=$('reader-comment').value.trim();if(!value)return;
  const updated={...selected,bodies:[{id:selected.bodies?.[0]?.id||crypto.randomUUID(),annotation:selected.id,purpose:'commenting',value}]};
  error('');annotator.updateAnnotation(updated);selected=updated;persist();annotator.setSelected();choose([]);
 };
 $('reader-comment-delete').onclick=()=>{if(!selected)return;annotator.removeAnnotation(selected.id);choose([]);persist();};
 $('reader-comment-cancel').onclick=()=>{if(selected&&!comment(selected))annotator.removeAnnotation(selected.id);annotator.setSelected();choose([]);};
 $('reader-submit').onclick=async()=>{
  if(sending||!current?.onSubmit)return;
  if(!$('reader-comment-form').hidden&&$('reader-comment').value.trim()!==comment(selected).trim()){error('Bitte die aktuelle Anmerkung zuerst speichern oder verwerfen.');return;}
  const target=current,entries=allComments();if(!entries.length)return;
  persist();const feedback=reviewFeedback(target,target.draft);
  sending=true;renderComments();error('');$('reader').setAttribute('aria-busy','true');annotator.setAnnotatingEnabled(false);
  const controls=[...$('reader').querySelectorAll('button,textarea')].map(element=>({element,disabled:element.disabled}));controls.forEach(({element})=>element.disabled=true);
  try{await target.onSubmit(feedback);clearReviewDraft(target);current=null;$('reader').close();}
  catch(e){error(e.message);}
  finally{sending=false;$('reader').removeAttribute('aria-busy');controls.forEach(({element,disabled})=>element.disabled=disabled);if(current){annotator?.setAnnotatingEnabled(true);renderComments();}}
 };
}
