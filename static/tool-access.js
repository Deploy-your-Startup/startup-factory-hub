const el=(tag,text='',cls='')=>{
 const n=document.createElement(tag);n.textContent=text;n.className=cls;return n;
};

export function policyFields(station,selected,changed,disabled){
 const box=el('fieldset','','tool-policy');
 box.disabled=disabled;
 box.append(el('legend','Tool permissions'),el('p','Rules apply to the agent’s available tools. Fixed checks and mandatory restrictions still apply. To remove the shell, select project actions instead.','hint'));
 const names={'*':'Default for available actions',shell:'Shell',unknown:'Unknown tool'};
 const labels={allow:'Allow',ask:'Ask me',deny:'Deny',pause:'Pause for guidance'};
 const policy={...station.tool_policy};
 const rows=el('div','','policy-rows');
 function render(){
  const keys=['*',...(selected()??['shell']),'unknown'];
  for(const key of Object.keys(policy))if(!keys.includes(key))delete policy[key];
  rows.replaceChildren();
  for(const key of keys){
   const label=el('label'),select=el('select');
   select.append(new Option(key==='unknown'?'Default (deny)':'Use default',''));
   for(const action of key==='unknown'?['deny','pause']:['allow','ask','deny']){
    select.append(new Option(labels[action],action));
   }
   select.value=policy[key]||'';
   select.onchange=()=>{
    if(select.value)policy[key]=select.value;else delete policy[key];
    changed({...policy});
   };
   label.append(el('span',names[key]||key),select);rows.append(label);
  }
 }
 render();box.append(rows);
 return {box,refresh(){render();changed({...policy});}};
}

export function toolHistory(host,events,stage){
 const list=(events||[]).filter(event=>event.stage===stage);
 if(!list.length)return;
 const box=el('details','','tool-history');
 box.append(el('summary','Tool decisions · '+list.length));
 const denied=new Map();
 const labels={allow:'Allowed by policy',deny:'Denied by policy',tool_once:'Allowed once',tool_run:'Allowed for this run',tool_deny:'Denied by operator',remembered:'Previously approved'};
 for(const event of list){
  if(['denied','deny','tool_deny'].includes(event.decision))denied.set(event.tool,(denied.get(event.tool)||0)+1);
  const row=el('article');
  row.append(el('strong',event.tool+' · '+(labels[event.decision]||event.decision)));
  if(event.preview)row.append(el('code',event.preview));
  box.append(row);
 }
 for(const [tool,count] of denied)if(count>1){
  box.querySelector('summary').after(el('p',tool+' was denied '+count+' times. Check the station’s tool permissions before retrying.','hint'));
 }
 host.append(box);
}

export function toolDecision(box,request,editable,submit){
 const {tool,preview,can_allow,can_remember}=request;
 box.append(el('strong','TOOL REQUEST'),el('h3',tool),el('code',preview||'No preview available.','tool-preview'));
 if(!editable)return;
 const allow=can_allow&&!!preview;
 const note=el('label','Instructions for the agent (optional)'),feedback=el('textarea');
 feedback.rows=2;feedback.maxLength=1000;note.append(feedback);
 box.append(el('p',allow?'Check the requested action before allowing it. A run approval covers only this same action at this station.':'This tool cannot run. Explain how to proceed with the available tools.'),note);
 const actions=el('div','','tool-options'),status=el('p','','hint');
 status.setAttribute('role','status');
 const button=(label,action)=>{
  const b=el('button',label,action==='tool_once'?'primary':'quiet');
  b.type='button';
  b.onclick=async()=>{
   if(b.disabled)return;
   for(const control of box.querySelectorAll('button,textarea'))control.disabled=true;
   status.textContent='Saving decision …';
   try{await submit({action,feedback:feedback.value.trim(),question_id:request.id,digest:request.digest});}
   catch(error){status.textContent=error.message+' Close and reopen the decision to check its current state.';}
  };
  actions.append(b);
 };
 button('Deny and continue','tool_deny');
 if(allow&&can_remember)button('Allow same action this run','tool_run');
 if(allow)button('Allow once','tool_once');
 box.append(actions,status);
 return current=>{
  if(current?.digest===request.digest&&current.id===request.id)return;
  for(const control of box.querySelectorAll('button,textarea'))control.disabled=true;
  status.textContent='This request is no longer current. Reopen the decision.';
 };
}
