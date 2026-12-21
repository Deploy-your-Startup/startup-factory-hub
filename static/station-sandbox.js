import {configHref} from './factory-lines.js';
const el=(tag,text='')=>Object.assign(document.createElement(tag),{textContent:text});

export function sandboxForm(panel,c,stage,hooks){
 const flow=c.after,station=flow.stations[stage],defaults=flow.sandbox||{};
 const local=station.sandbox||{},current={...defaults,...local};
 const network={mode:'unrestricted',...defaults.network,...local.network};
 const form=el('form'),fields=el('fieldset'),status=el('p'),save=el('button','Save sandbox');
 form.className='skill-form';status.className='hint';status.setAttribute('role','status');
 fields.disabled=!!c.pending;save.disabled=!!c.pending;save.className='primary';
 fields.append(el('legend','Project commands'));
 const field=(title,input)=>{const label=el('label',title);label.append(input);fields.append(label);return input;};
 const pick=(title,choices,value)=>{
  const select=field(title,el('select'));
  for(const [key,text] of choices)select.add(new Option(text,key,false,key===value));
  return select;
 };
 const enabled=pick('Isolation',[['inherit','Use line default ('+(defaults.enabled?'on':'off')+')'],['on','On'],['off','Off']],
   local.enabled==null?'inherit':local.enabled?'on':'off');
 const image=field('Local Docker image',el('input'));
 image.value=current.image||'';image.placeholder='Worker image';
 const mode=pick('Network',[['unrestricted','Unrestricted'],['disabled','Offline'],['restricted','HTTPS via proxy']],network.mode);
 const lists={};
 for(const [key,title] of [['allow','Allowed domains'],['deny','Denied domains']]){
  const input=field(title,el('textarea'));input.rows=2;input.placeholder='One exact host per line';
  input.value=(network[key]||[]).join('\n');lists[key]=input;
 }
 function update(){
  const active=enabled.value==='inherit'?defaults.enabled:enabled.value==='on';
  mode.disabled=image.disabled=!active;
  for(const input of Object.values(lists))input.disabled=!active||mode.value!=='restricted';
  status.textContent=active?'Each shell command, hook and check gets a fresh container. Only checkout files persist. Git metadata and model calls stay outside. HTTPS uses port 443. Deny wins.':'Project commands use the existing Windmill worker. Network rules are inactive.';
 }
 form.oninput=update;update();
 form.append(fields,save,status);panel.append(form);
 form.onsubmit=async event=>{
  event.preventDefault();
  if(save.disabled)return;
  const sandbox={};
  if(enabled.value!=='inherit')sandbox.enabled=enabled.value==='on';
  if(image.value.trim()!==(defaults.image||''))sandbox.image=image.value.trim()||null;
  const net={mode:mode.value};
  for(const [key,input] of Object.entries(lists))net[key]=input.value.toLowerCase().split(/[\s,]+/).filter(Boolean);
  const baseline={mode:'unrestricted',allow:[],deny:[],...defaults.network};
  for(const key of Object.keys(net))if(JSON.stringify(net[key])===JSON.stringify(baseline[key]))delete net[key];
  if(Object.keys(net).length)sandbox.network=net;
  save.disabled=fields.disabled=true;
  const url=configHref(c.factory);
  try{
   const config=await hooks.api(url+'&stage='+encodeURIComponent(stage));
   if(!panel.isConnected)return;
   if(JSON.stringify(config.effective.stations[stage].sandbox||{})!==JSON.stringify(local))throw Error('Station changed. Reload the line.');
   await hooks.api(url,{revision:config.revision,stage,sandbox});
   await hooks.refresh();hooks.toast('Sandbox settings saved for new orders.');
  }catch(error){status.textContent=error.message;}
  finally{save.disabled=fields.disabled=!!c.pending;}
 };

}
