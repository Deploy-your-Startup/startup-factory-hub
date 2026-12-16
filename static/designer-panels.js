const $=id=>document.getElementById(id);
let owner='',active='factory';
function show(name,focus=false){
 active=name;
 if(owner)sessionStorage.setItem('factory-panel:'+owner,name);
 for(const value of ['factory','changes']){
  const tab=$('designer-'+value+'-tab'),selected=value===name;
  tab.setAttribute('aria-selected',String(selected));tab.tabIndex=selected?0:-1;
  $(value==='factory'?'designer-factory-panel':'designer-changes').hidden=!selected;
  if(selected&&focus)tab.focus();
 }
 document.getElementById('factory-designer').dataset.panel=name;
}
export function updateDesignerPanels(id,coach){
 if(owner!==id){owner=id;active=sessionStorage.getItem('factory-panel:'+id)==='changes'?'changes':'factory';}
 show(active);
 $('coach-preview').hidden=coach.factoryId!==id;
 const hasProposal=!!coach.proposal;
 $('designer-changes-tab').textContent=hasProposal?($('coach-saved').hidden?'Changes · Proposal':'Changes · Saved'):'Changes';
 let empty=$('coach-empty-changes');
 if(!empty){empty=document.createElement('p');empty.id='coach-empty-changes';empty.className='hint';empty.textContent='No changes to review yet. Describe the process change in the chat to prepare a proposal.';$('coach-preview').append(empty);}
 empty.hidden=hasProposal||!$('coach-saved').hidden;
}
export function initDesignerPanels(openConversation){
 const names=['factory','changes'];
 for(const name of names){const tab=$('designer-'+name+'-tab');
  tab.onclick=()=>{if(name==='changes')openConversation();show(name);};
  tab.onkeydown=event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const next=event.key==='Home'?'factory':event.key==='End'?'changes':names[(names.indexOf(active)+1)%2];if(next==='changes')openConversation();show(next,true);};
 }
}
