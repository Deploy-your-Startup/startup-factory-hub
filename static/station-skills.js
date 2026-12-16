const local='skills.codex.';
const labels={skills:'Skills',available_skills:'Pakete bei Bedarf',tools:'Projektaktionen',inputs:'Projektdateien',before:'Skripte davor',after:'Skripte danach'};
const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n;};
export function skillName(id){
 return id==='skills.grilling'?'Grilling':id.startsWith(local)?id.split('.')[2]+' · Codex':id;
}
function choices(config,stage){
 const resources=Object.entries(config.harness?.resources||{});
 const scripts=Object.entries(config.harness?.actions||{}).filter(([id])=>id.startsWith('scripts.'))
  .map(([id,item])=>[id,id,item.argv.join(' ')]);
 const files=resources.map(([id,item])=>[id,id,item.path]);
 const skills=[],packages=config.harness?.packages||{};
 const tools=Object.entries(config.harness?.actions||{}).filter(([id])=>/^(scripts|checks)\./.test(id))
  .map(([id,item])=>[id,id,item.argv.join(' ')]);
 if(['specify','plan_review'].includes(config.effective?.stations?.[stage]?.role||stage))skills.push(['skills.grilling','Grilling','Hub · Offene Fragen gemeinsam klären']);
 for(const [id,title,path] of files)if(id.startsWith('skills.'))skills.push([id,title,packages[id]?'Paket · '+path+' · '+packages[id].tree.slice(0,10):'Projekttext · '+path]);
 for(const item of config.local_skills||[])skills.push([item.id,item.name,
  'Codex · '+item.source+'/skills · '+item.size.toLocaleString('de-DE')+' Zeichen']);
 return {skills,available_skills:skills.filter(([id])=>packages[id]),tools,inputs:files.filter(([id])=>!id.startsWith('skills.')),before:scripts,after:scripts};
}

export async function openSkills(panel,c,stage,hooks,equal){
 if(panel.childElementCount)return;
 const station=c.after.stations[stage];
 const url='/factory/config?factory_id='+encodeURIComponent(c.factory.id);
 const status=el('p','Lade verfügbare Skills …','hint');status.setAttribute('role','status');panel.append(status);
 try{
  const config=await hooks.api(url+'&stage='+encodeURIComponent(stage));
  if(!panel.isConnected)return;
  if(!equal(config.effective?.stations?.[stage],c.before.stations[stage]))throw Error('Station geändert. Bitte erneut öffnen.');
  const form=el('form','','skill-form'),save=el('button','Auswahl speichern','primary');
  save.type='submit';save.disabled=true;
  const groups=choices(config,stage),draft={},changes={};
  const update=key=>{
   if(equal(draft[key],station[key]||[]))delete changes[key];else changes[key]=draft[key];
   save.disabled=c.pending||!Object.keys(changes).length;
  };
  form.append(el('p','Projektpakete unter Skills müssen aktiviert werden. Pakete bei Bedarf laden erst auf Aufruf. Einzeldateien und lokale Codex-Skills liefern nur Text. Wähle jedes Paket nur einmal.','hint'));
  for(const [key,title] of Object.entries(labels)){
   const group=el('fieldset'),legend=el('legend',title);group.append(legend);
   group.disabled=c.pending;
   if(key==='tools')group.append(el('p','Eine Aktionsliste ersetzt die freie Shell. Eine gespeicherte leere Liste sperrt alle Aktionen. Entferne tools im YAML für den Standardzugriff.','hint'));
   const selected=draft[key]=[...(station[key]||[])];
   const options=groups[key];
   for(const id of selected)if(!options.some(o=>o[0]===id))options.unshift([id,skillName(id),'Gespeicherte Auswahl · nicht im aktuellen Katalog']);
   if(!options.length)group.append(el('p',key==='skills'?'Keine Skills verfügbar. Lokale Skills im Hub synchronisieren oder im Projekt hinterlegen.':'Keine passenden Einträge in factory-interface.yaml.','hint'));
   const rows=[];
   function number(){
    legend.textContent=title+' · '+selected.length;
    for(const [id,badge] of rows)badge.textContent=selected.includes(id)?String(selected.indexOf(id)+1):'';
   }
   for(const [id,name,detail] of options){
    const row=el('label','','skill-choice'),input=el('input'),body=el('span'),badge=el('b');
    input.type='checkbox';input.value=id;input.checked=selected.includes(id);
    input.onchange=()=>{
     if(input.checked)selected.push(id);else selected.splice(selected.indexOf(id),1);
     number();update(key);
    };
    body.append(el('strong',name),el('small',detail));rows.push([id,badge]);row.append(input,body,badge);group.append(row);
   }
   number();form.append(group);
  }
  status.textContent=c.pending?'Vorschau · Übernimm zuerst den Vorschlag oder beginne ein neues Gespräch.':
   'Die Reihenfolge folgt deiner Auswahl. Gilt für neue Aufträge und Versuche dieser Fabrik.';
  const footer=el('div','','skill-footer');footer.append(status,save);form.append(footer);panel.append(form);
  if(config.contract_error)form.prepend(el('p',config.contract_error,'hint'));
  form.onsubmit=async event=>{
   event.preventDefault();if(save.disabled||!panel.isConnected)return;
   save.disabled=true;const groups=form.querySelectorAll('fieldset');groups.forEach(g=>g.disabled=true);
   status.textContent='Speichere Auswahl …';
   try{
    await hooks.api(url,{revision:config.revision,stage,selection:changes});
    await hooks.refresh();
    if(panel.isConnected){panel.replaceChildren();await openSkills(panel,c,stage,hooks,equal);}
    hooks.toast('Auswahl für '+station.label+' gespeichert.');
   }catch(error){
    status.textContent=error.message;
    if(error.status!==409){save.disabled=false;groups.forEach(g=>g.disabled=false);}
   }
  };
 }catch(error){status.textContent=error.message;}
}
