const $=id=>document.getElementById(id);
let hooks,factoryId='',generation=0,nextOffset=null,results=[],activePath='',lineOffset=0,nextLine=null;
const node=(tag,text,cls)=>{const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;};
function params(action,extra={}){return new URLSearchParams({action,run_id:$('repository-run').value,...extra});}
async function inspect(action,extra={}){return hooks.api('/factories/'+factoryId+'/inspect?'+params(action,extra));}
function stamp(data){$('repository-version').textContent=(data.run_id?'Lauf '+data.run_id:'Quell-Repository')+(data.sha?' · Commit '+data.sha.slice(0,12):'');}
async function list(append=false){
 const request=++generation,query=$('repository-query').value.trim(),search=$('repository-mode').value==='content'&&query;
 $('repository-error').textContent='';$('repository-status').textContent='Repository wird gelesen …';$('repository-more').hidden=true;
 try{
  const data=await inspect(search?'repository_search':'repository_list',{query,offset:append?nextOffset:0});if(request!==generation)return;
  if(!append){results=[];$('repository-files').replaceChildren();}
  const files=search?data.matches.map(m=>({path:m.path,readable:true,matches:m.matches})):data.items;
  for(const file of files){results.push(file);const button=node('button',file.path,'repository-file');button.type='button';button.title=file.path;button.disabled=!file.readable;if(!file.readable)button.append(node('small',' Nicht lesbar'));
   if(file.matches?.length)button.append(node('small','Zeile '+file.matches[0].line+' · '+file.matches[0].text));
   button.onclick=()=>read(file.path,Math.max(0,(file.matches?.[0]?.line||1)-1));$('repository-files').append(button);}
  nextOffset=data.next_offset;$('repository-more').hidden=nextOffset===null;stamp(data);
  $('repository-status').textContent=results.length+' Dateien angezeigt'+(nextOffset!==null?' · Weitere Seiten verfügbar':'')+(data.skipped?.length?' · '+data.skipped.length+' nicht lesbare Dateien übersprungen':'');
 }catch(e){if(request===generation){$('repository-error').textContent=e.message;$('repository-status').textContent='';}}
}
async function read(path,offset=0){
 const request=++generation;$('repository-error').textContent='';$('repository-text').textContent='Datei wird gelesen …';$('repository-file-more').hidden=true;
 try{const data=await inspect('repository_read',{path,offset});if(request!==generation)return;activePath=path;lineOffset=offset;nextLine=data.next_offset;$('repository-path').textContent=path;$('repository-text').textContent=data.items.map((line,i)=>String(offset+i+1).padStart(4)+'  '+line).join('\n')||'Leere Datei';$('repository-file-more').hidden=nextLine===null;$('repository-file-back').hidden=lineOffset===0;stamp(data);}
 catch(e){if(request===generation){$('repository-error').textContent=e.message;$('repository-text').textContent='';}}
}
export function initRepositoryUi(value){
 hooks=value;$('repo-browse').onclick=async()=>{
  factoryId=hooks.getContext().factory?.id;if(!factoryId)return;
  const runs=hooks.getContext().state.runs.filter(r=>r.factory_id===factoryId).sort((a,b)=>b.created-a.created);
  $('repository-title').textContent=hooks.getContext().factory.name+' · Repository';
  $('repository-run').replaceChildren(new Option('Quell-Repository',''),...runs.map(r=>new Option(r.task.slice(0,60)+' · '+r.id,r.id)));
  $('repository-path').textContent='Datei auswählen';$('repository-text').textContent='Dateien lesen, Inhalte durchsuchen und den Stand früherer Läufe vergleichen.';$('repository-query').value='';$('repository-file-more').hidden=true;$('repository-file-back').hidden=true;
  $('repository-refresh').disabled=false;$('repository-browser').showModal();await list();
 };
 $('repository-browser').addEventListener('close',()=>generation++);
 $('repository-search').onsubmit=e=>{e.preventDefault();list();};
 $('repository-run').onchange=()=>{generation++;$('repository-path').textContent='Datei auswählen';$('repository-text').textContent='';$('repository-file-more').hidden=true;$('repository-file-back').hidden=true;$('repository-refresh').disabled=!!$('repository-run').value;list();};
 $('repository-more').onclick=()=>list(true);$('repository-file-more').onclick=()=>read(activePath,nextLine);$('repository-file-back').onclick=()=>read(activePath,Math.max(0,lineOffset-120));
 $('repository-refresh').onclick=async()=>{const id=factoryId,button=$('repository-refresh');button.disabled=true;$('repository-error').textContent='';try{await hooks.api('/factories/'+id+'/repository-refresh',{});if(factoryId===id&&$('repository-browser').open)await list();}catch(e){if(factoryId===id)$('repository-error').textContent=e.message;}finally{button.disabled=!!$('repository-run').value;}};
}
