import {initLifecycle,updateLifecycle} from './factory-lifecycle.js';
import {initProjectRegistryUi,updateProjectRegistryUi} from './project-registry-ui.js';
const $=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;};
let hooks,signature='',slackLoaded=false;
export function updateConfigurationUi(){
 const state=hooks?.getContext().state;if(!state)return;
 updateProjectRegistryUi();updateLifecycle(state);
 const providers=state.model_providers||[],next=JSON.stringify([providers,state.provider?.id]);
 if(next!==signature){signature=next;const list=$('configuration-providers');list.replaceChildren();
 if(!providers.length)list.append(node('p','Verbinde deinen ersten Modellanbieter. Vorhandene Zugänge können automatisch erkannt werden.','hint'));
 for(const provider of providers){const card=node('article','','provider-card');card.append(node('h3',provider.name),node('p',provider.model,'hint'),node('small',provider.id===state.provider?.id?'Standard für neue KI-Prozesse':'Verbunden'));
 const edit=node('button','Zugang bearbeiten','quiet');edit.onclick=()=>hooks.openProvider(provider.id);card.append(edit);
 if(provider.auth_type==='chatgpt'){card.append(node('p','Verwendet deinen ChatGPT-Plan','hint'));const usage=node('a','Nutzung verwalten ↗');usage.href='https://chatgpt.com/settings/usage';usage.target='_blank';usage.rel='noopener noreferrer';card.append(usage);}
 if(provider.id!==state.provider?.id){const def=node('button','Als Standard verwenden','quiet');def.onclick=async()=>{def.disabled=true;try{await hooks.api('/model-providers/'+provider.id+'/default',{});await hooks.refresh();}catch(e){$('configuration-error').textContent=e.message;}finally{def.disabled=false;}};card.append(def);}list.append(card);}
 }
 const slack=state.integrations?.slack;$('slack-status').textContent=slack?.connected?'Verbunden mit '+slack.team+' · Zugang geprüft':'Noch nicht verbunden';
 if(!slackLoaded){slackLoaded=true;$('slack-form').elements.channel.value=slack?.channel||'';}
}
export function initConfigurationUi(value){hooks=value;$('configuration-back').onclick=hooks.back;$('configuration-add-provider').onclick=()=>hooks.openProvider();
 initProjectRegistryUi(value);initLifecycle(value);
 $('slack-form').onsubmit=async e=>{e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;$('slack-result').textContent='Slack-Zugang wird geprüft …';try{await hooks.api('/integrations/slack',Object.fromEntries(new FormData(e.target)));e.target.elements.token.value='';$('slack-result').textContent='Zugang gespeichert. Es wurde keine Nachricht versendet.';await hooks.refresh();}catch(error){$('slack-result').textContent=error.message;}finally{button.disabled=false;}};
}
