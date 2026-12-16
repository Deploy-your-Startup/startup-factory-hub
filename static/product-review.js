import {releasePending} from './run-status.js';

const node=(tag,text,cls)=>{
  const el=document.createElement(tag);
  if(text)el.textContent=text;
  if(cls)el.className=cls;
  return el;
};
const button=(text,action,cls='quiet')=>{
  const el=node('button',text,cls);
  el.type='button';
  el.onclick=action;
  return el;
};
const eligible=r=>r?.state==='completed' && r.delivery?.sha && !releasePending(r)
  && (!r.release_decision||r.release_decision.target==='complete');
const verdict={accept:'Freigegeben',reject:'Verworfen',revise:'Nacharbeit beauftragt'};

export function initProductReview({api,getContext,refresh}) {
  const panel=node('dialog',null,'product-review');
  panel.setAttribute('aria-label','Produktabnahme');
  document.body.append(panel);
  const close=button('Schließen',()=>panel.close());
  let generation=0;
  panel.onclose=()=>{generation++;panel.replaceChildren()};
  async function show(id,openOnly=!id) {
    const current=++generation;
    const {state}=getContext();
    const results=(state?.runs||[]).filter(eligible).sort((a,b)=>b.created-a.created);
    const runs=!openOnly?results:results.filter(r=>!r.product_review);
    const index=id?runs.findIndex(r=>r.id===id):0;
    const run=runs[index];
    const head=node('div',null,'prv-row');
    head.append(node('strong','Sprowi · Produktabnahme'),close);
    panel.replaceChildren(head);
    if(!panel.open)panel.showModal();
    panel.scrollTop=0;
    if(!run){panel.append(node('p','Keine offenen Ergebnisse.'));return}
    const {delivery:d}=run;
    const base='/runs/'+encodeURIComponent(run.id)+'/product';
    const url=base+'?sha='+encodeURIComponent(d.sha);
    const project=state.projects?.find(p=>p.id===run.project_id);
    const nav=node('div',null,'prv-row');
    const select=node('select');
    select.setAttribute('aria-label','Ergebnis auswählen');
    for(const entry of runs)select.add(new Option((entry.product_review?'✓ ':'')+(entry.delivery.title||entry.task.split('\n')[0]),entry.id));
    select.value=run.id;
    select.onchange=()=>show(select.value,openOnly);
    nav.append(select);
    if(runs.length>1)nav.append(button('Weiter →',()=>show(runs[(index+1)%runs.length].id,openOnly)));
    panel.append(nav,node('p',(project?.name||'Ergebnis')+' · '+d.sha.slice(0,10),'hint'),
      node('h2',d.title),node('p',d.summary),node('p',(d.checks||[]).join(' · '),'hint'));
    const status=node('p','Ergebnis wird geladen …','hint');
    status.setAttribute('role','status');
    panel.append(status);
    try {
      const result=await api(url);
      if(generation!==current)return;
      status.textContent='';
      const links=node('div',null,'prv-row');
      panel.append(links);
      for(const item of result.items.filter(i=>['link','preview'].includes(i.type))){
        const a=node('a',item.type==='preview'?'Ausprobieren ↗':[item.title,item.status].filter(Boolean).join(' · ')+' ↗');
        a.href=item.url;a.target='_blank';a.rel='noopener noreferrer';
        links.append(a);
        if(item.hint)panel.append(node('p',item.hint,'hint'));
      }
      const scenes=result.items.filter(i=>i.type==='comparison');
      if(scenes.length){
        const scene=node('select'),pair=node('div',null,'prv-pair');
        scene.setAttribute('aria-label','Bildvergleich');
        scenes.forEach((s,i)=>scene.add(new Option((i+1)+' / '+scenes.length+' · '+s.title,s.id)));
        scene.onchange=()=>{
          pair.replaceChildren();
          for(const [side,label] of [['before','Vorher'],['after','Nachher']]){
            const figure=node('figure'),caption=node('figcaption',label+' · lädt …');
            figure.append(caption);pair.append(figure);
            const title=scene.selectedOptions[0].text;
            api(url+'&scene='+encodeURIComponent(scene.value)+'&side='+side).then(data=>{
              if(!figure.isConnected)return;
              const image=node('img');
              image.alt=label+' · '+title;
              image.src='data:image/png;base64,'+data;
              image.onerror=()=>{caption.textContent=label+' · nicht verfügbar'};
              image.onclick=()=>figure.classList.toggle('expanded');
              figure.append(image);caption.textContent=label;
            }).catch(()=>{caption.textContent=label+' · nicht verfügbar'});
          }
        };
        panel.append(scene,pair);scene.onchange();
      }
      if(result.review){
        panel.append(node('strong',verdict[result.review.choice]),node('p',result.review.feedback));
        return;
      }
      const controls=node('div',null,'prv-row'),detail=node('div');
      panel.append(controls,detail);
      for(const [choice,label] of Object.entries(result.choices)){
        controls.append(button(label,()=>{
          const feedback=node('textarea');
          feedback.placeholder='Was soll sich ändern?';
          feedback.maxLength=3000;
          detail.replaceChildren();
          if(choice==='revise'){detail.append(feedback);feedback.focus()}
          const confirm=button(label+' bestätigen',async()=>{
            if(choice==='revise'&&!feedback.value.trim()){feedback.focus();return}
            controls.hidden=true;confirm.disabled=true;
            try {
              const saved=await api(base,{action:choice,digest:d.sha,feedback:feedback.value});
              if(current===generation){run.product_review=saved;detail.replaceChildren(node('strong',verdict[saved.choice]));}
              await refresh();
            } catch(error) {
              controls.hidden=false;confirm.disabled=false;
              detail.append(node('p',error.message));
            }
          },'primary');
          detail.append(confirm);
        },choice==='accept'?'primary':'quiet'));
      }
    } catch(error){status.textContent=error.message}
  }
  document.addEventListener('factory-review',event=>show(event.detail?.id));
  document.getElementById('process-product').onclick=()=>show(getContext().detail?.run.id);
}
