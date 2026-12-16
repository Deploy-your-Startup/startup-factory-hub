import {setupNotice} from './process-setup.js';
import {initLifecycle,updateLifecycle} from './factory-lifecycle.js';
import {initProjectRegistryUi,updateProjectRegistryUi} from './project-registry-ui.js';
const $=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;};
let hooks,signature='',slackLoaded=false;
export function updateConfigurationUi(){
 const state=hooks?.getContext().state;if(!state)return;
 const host=$('configuration-startups');
 const startupSignature=JSON.stringify(state.factories.map(f=>[f.id,f.name,f.process_setup,f.project_id]));
 if(host.dataset.signature!==startupSignature){host.dataset.signature=startupSignature;host.replaceChildren();
  for(const factory of state.factories){const card=node('article','','startup-setup-card');card.append(node('h3',factory.name));
   const notice=setupNotice();notice.dataset.setupOwner=factory.id;card.append(notice);
   if(!factory.process_setup?.missing_files?.length)card.append(node('p',factory.project_id?'Process files are available.':'Connect a repository in the factory properties first.','hint'));
   host.append(card);
  }
 }
 updateProjectRegistryUi();updateLifecycle(state);
 const providers=state.model_providers||[],next=JSON.stringify([providers,state.provider?.id]);
 if(next!==signature){signature=next;const list=$('configuration-providers');list.replaceChildren();
 if(!providers.length)list.append(node('p','Connect your first model provider. Existing access can be detected automatically.','hint'));
 for(const provider of providers){const card=node('article','','provider-card');card.append(node('h3',provider.name),node('p',provider.model,'hint'),node('small',provider.id===state.provider?.id?'Default for new AI processes':'Connected'));
 const edit=node('button','Edit access','quiet');edit.onclick=()=>hooks.openProvider(provider.id);card.append(edit);
 if(provider.auth_type==='chatgpt'){card.append(node('p','Uses your ChatGPT plan','hint'));const usage=node('a','Manage usage ↗');usage.href='https://chatgpt.com/settings/usage';usage.target='_blank';usage.rel='noopener noreferrer';card.append(usage);}
 if(provider.id!==state.provider?.id){const def=node('button','Use as default','quiet');def.onclick=async()=>{def.disabled=true;try{await hooks.api('/model-providers/'+provider.id+'/default',{});await hooks.refresh();}catch(e){$('configuration-error').textContent=e.message;}finally{def.disabled=false;}};card.append(def);}list.append(card);}
 }
 const slack=state.integrations?.slack;$('slack-status').textContent=slack?.connected?'Connected to '+slack.team+' · Access verified':'Not connected yet';
 if(!slackLoaded){slackLoaded=true;$('slack-form').elements.channel.value=slack?.channel||'';}
}
export function initConfigurationUi(value){hooks=value;$('configuration-back').onclick=hooks.back;$('configuration-add-provider').onclick=()=>hooks.openProvider();
 initProjectRegistryUi(value);initLifecycle(value);
 $('slack-form').onsubmit=async e=>{e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;$('slack-result').textContent='Checking Slack access …';try{await hooks.api('/integrations/slack',Object.fromEntries(new FormData(e.target)));e.target.elements.token.value='';$('slack-result').textContent='Access saved. No message was sent.';await hooks.refresh();}catch(error){$('slack-result').textContent=error.message;}finally{button.disabled=false;}};
}
