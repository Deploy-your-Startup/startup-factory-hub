// The approval shows the actual Git diff returned by the same save path.
export async function approveProcessChange(send, path, body, defaultScope='startup') {
 const dialog=document.createElement('dialog');
 dialog.className='factory-coach';
 const title=document.createElement('h2');title.textContent='Prozessänderung genehmigen';
 const label=document.createElement('label');label.textContent='Gültigkeit';
 const scope=document.createElement('select');scope.setAttribute('aria-label','Gültigkeit der Prozessänderung');
 scope.append(new Option('Vorlage · nur für neue Startups','shared'),new Option('Dieses Startup · eigene factory.yaml','startup'));
 scope.value=defaultScope;label.append(scope);
 const source=document.createElement('p'),diff=document.createElement('pre'),error=document.createElement('p');
 source.className='hint';diff.style.cssText='max-height:45vh;overflow:auto;white-space:pre-wrap';error.setAttribute('role','alert');
 const approve=document.createElement('button');approve.className='primary';approve.textContent='Genehmigen und in Git speichern';
 const cancel=document.createElement('button');cancel.textContent='Abbrechen';cancel.className='quiet';
 dialog.append(title,label,source,diff,error,approve,cancel);document.body.append(dialog);
 let result,change,generation=0;
 async function preview(){
  const request=++generation;approve.disabled=true;error.textContent='';
  try{
   const response=await send(path,{...body,process_scope:scope.value,preview:true});
   if(request!==generation)return;
   change=response.process_change;
   if(!change)throw new Error('Die Git-Dateiänderung konnte nicht geprüft werden.');
   source.textContent=change.source+' · '+change.branch.replace('refs/heads/','')+' · '+change.base.slice(0,12);
   diff.textContent=change.diff||'Keine Änderung an den Prozessdateien.';approve.disabled=!change.diff;
  }catch(e){if(request===generation){error.textContent=e.message;diff.textContent='';}}
 }
 const choice=new Promise(resolve=>{
  const dismiss=()=>{generation++;resolve(null);dialog.close();};
  cancel.onclick=dismiss;dialog.addEventListener('cancel',e=>{e.preventDefault();dismiss();});
  approve.onclick=()=>{result={...body,process_scope:scope.value,process_digest:change.digest};resolve(result);dialog.close();};
 });
 scope.onchange=preview;dialog.showModal();await preview();
 try{return await choice;}finally{dialog.remove();}
}
