import './dialogs.js';
import {claudeLogin} from './claude-login.js';
let stopClaude;
import {updateProcessSetup} from './process-setup.js';
import {approveProcessChange} from './process-approval.js';
import {initSchedules} from './schedules.js';
import {FEATURE,chooseLine,lineOf,lineName,runLine,renderLinePicker} from './factory-lines.js';
import {orderLimits, showOrderLimits, showPause} from './budgets.js';
import {showUsage} from './run-usage.js';
import {updateRunView} from './run-view.js';
import {updateEngineer} from './engineer.js';
import {updateRequirementReport} from './requirement-report.js';
import {updateReviewComparison} from './review-comparison.js';
import {runModel,modelLabel} from './run-model.js';
import {initPortfolioReport} from './portfolio-report.js';
import {initIdeaHandoff} from './idea-handoff.js';
import {nativeApi,config} from './windmill-api.js';
import {attachmentPicker,showAttachments} from './attachments.js';
import {showReader,initReaderUi} from './reader-ui.js';
import {initHomeUi,updateHomeUi,boardSnapshot,restoreBoard,findPlot,showRuns,enterFactory} from './home-ui.js';
import {initBoardNavigation,initialDestination,ensureDestination,factoryHref,plotHref,visit,navigateHome,navigatePlot} from './board-navigation.js';
import {initBrowserLogin,openBrowserLogin} from './browser-login.js';
import {initRepositoryUi} from './repository-ui.js';
import {updateProjectRegistryUi} from './project-registry-ui.js';
import {initConfigurationUi,updateConfigurationUi} from './configuration-ui.js';
import {initDesignerUi,updateDesignerUi} from './designer-ui.js';
import {initWorkspaceUi,updateWorkspace,showMonitoring,showFactoryView,showConfigurationView,openNewFactory} from './workspace-ui.js';
import {initCoachUi,openFactoryCoach,initializeFactoryProcess,openSavedCoach,deleteSavedCoach,isCoachBusy,updateCoachModels} from './coach-ui.js';
import {stationLabels} from './run-status.js';
import {focusRun,initProcessUi,updateProcessUi,openProcessMenu,openFactoryEditor,humanIcon} from './process-ui.js';
import {initExperimentUi,updateExperimentUi,focusExperimentGate,experimentStatus,isExperimentRun} from './product-experiment.js';
import {renderFactoryView,stationStatus} from './factory-view.js';
'use strict';
const $ = id => document.getElementById(id);
let token = new URLSearchParams(location.hash.slice(1)).get('token') || sessionStorage.getItem('factory-windmill-token') || '';
if (location.hash.startsWith('#token=')) history.replaceState(history.state, '', location.pathname + location.search);
if (token) sessionStorage.setItem('factory-windmill-token', token);
let localAccess = false;
let state = null, activeId = sessionStorage.getItem('factory-run') || '', detail = null, selectedStation = '';
let initialRunChosen=false,activeFactoryId=sessionStorage.getItem('factory-selected')||'',refreshSequence=0;
let viewMode=sessionStorage.getItem('factory-view')||'home';
const destination=initialDestination();
if(destination){
 initialRunChosen=true;activeId=destination.run||'';activeFactoryId=destination.factory||'';
 viewMode=destination.view||'home';
}
let busy = false, lastDetail = '', toastTimer,renderedFactoryId='';
const orderDrafts=new Map(),orderFiles=attachmentPicker($('task-attachments'),$('task'),$('composer'));
$('task').addEventListener('input',()=>orderDrafts.set(renderedFactoryId,$('task').value));
const labels = {budget_paused:'Budget approval needed', queued:'Waiting for the next job', running:'The factory is working', awaiting_approval:'Your approval is needed', completed:'Result branch ready', stopped:'Run stopped', needs_input:'Your answer is needed'};
function text(tag, value, cls) { const el=document.createElement(tag);el.textContent=value;if(cls)el.className=cls;return el; }
function toast(message) { $('toast').textContent=message;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,7000); }
async function api(path,body,raw=false,method){
 try{
  if(body&&!body.preview&&!body.run_id&&(path.startsWith('/factory/config?')||/^\/factories\/[^/]+\/stations\/[^/]+\/model$/.test(path))){
   body=await approveProcessChange((p,b)=>nativeApi(p,b,token),path,body);
   if(!body)throw new Error('Process change not applied.');
  }
  return await nativeApi(path,body,token,method);
 }catch(error){if(error.status===401)$('auth-wall').hidden=false;throw error;}
}

async function action(fn){if(busy)return;busy=true;document.querySelectorAll('.dialog-error').forEach(e=>e.textContent='');try{await fn();await refresh(true);}catch(e){toast(e.message);const error=$('provider-dialog').open?$('provider-error'):$('repo-dialog').open?$('repo-error'):null;if(error)error.textContent=e.message;}finally{busy=false;}}
function updateSetup(){if(!state)return;const factory=currentFactory();
 updateProcessSetup(factory,async id=>{if(isCoachBusy())throw new Error('The agent is still working. Please wait a moment.');await selectFactory(id,false,'design');await afterDesignerLoad(()=>initializeFactoryProcess());},id=>{openSettings();const notice=[...document.querySelectorAll('[data-setup-owner]')].find(el=>el.dataset.setupOwner===id);(notice?.closest('article')||$('configuration-startups')).scrollIntoView({block:'start'});},state.factories);
}
function openSettings(){showConfigurationView();updateConfigurationUi();updateSetup();}
const repositoryDrafts=new Map();
function openRepository(){
 const factory=currentFactory(),id=factory?.id||'',form=$('project-form');
 const project=state.projects.find(p=>p.id===factory?.project_id);
 if(form.dataset.mode==='registry'||form.dataset.factoryId!==id){const draft=repositoryDrafts.get(id);const values=draft||{name:project?.name||factory?.name||'',source:project?.source||factory?.registry?.source||'',ref:project?.ref||factory?.registry?.ref||'HEAD',git_token:'',allowed_paths:project?.allowed_paths?.join('\n')??form.elements.allowed_paths.defaultValue};for(const [k,v] of Object.entries(values))if(form.elements[k])form.elements[k].value=v;form.dataset.factoryId=id;}
 repositoryMode(false);
 form.elements.git_token.placeholder=project?.has_git_token?'Leave empty to keep the saved token':'Only for private remotes';
 $('repo-error').textContent='';$('use-local-repo').hidden=!state?.suggested_project;$('repo-dialog').showModal();
}
function repositoryMode(registry){
 const form=$('project-form');form.dataset.mode=registry?'registry':'project';
 $('repo-title').textContent=registry?'Your projects. One registry.':'Your code. Your repository.';
 $('repo-description').textContent=registry?'Connect the repository that contains projects.yaml. The Factory Hub refreshes the project list on opening and regularly after that.':(state.portfolio||state.project_registry?.connected?'Connecting adds the project to projects.yaml.':'Without a project registry, the connection stays limited to this Hub.');
 $('repo-name-field').hidden=registry;form.elements.name.disabled=registry;
 for(const details of form.querySelectorAll('details'))details.hidden=registry;
 $('registry-clear-token-field').hidden=!registry||!state?.project_registry?.has_git_token;
 form.elements.clear_git_token.checked=false;
 $('repo-submit').textContent=registry?'Connect project registry →':'Connect repository →';
 $('project-result').textContent='';
}
function openRegistryRepository(){
 const form=$('project-form'),registry=state?.project_registry;
 form.reset();repositoryMode(true);form.dataset.factoryId='';
 form.elements.source.value=registry?.source||'';form.elements.ref.value=registry?.ref||'HEAD';
 form.elements.git_token.value='';form.elements.git_token.placeholder=registry?.has_git_token?'Leave empty to keep the saved token':'Only for private remotes';
 $('repo-error').textContent='';$('use-local-repo').hidden=true;$('repo-dialog').showModal();
}
$('project-form').addEventListener('input',e=>{if(e.currentTarget.dataset.mode!=='registry'){const values=Object.fromEntries(new FormData(e.currentTarget));delete values.clear_git_token;repositoryDrafts.set(e.currentTarget.dataset.factoryId||'',values);}});

let providerInitialized=false;
const presets={openai:{name:'OpenAI',base_url:'https://api.openai.com/v1',protocol:'responses',link:'https://platform.openai.com/api-keys'},anthropic:{name:'Claude / Anthropic',base_url:'https://api.anthropic.com/v1',protocol:'anthropic',link:'https://console.anthropic.com/settings/keys'},openrouter:{name:'OpenRouter',base_url:'https://openrouter.ai/api/v1',protocol:'openai',link:'https://openrouter.ai/settings/keys'},ollama:{name:'Ollama',base_url:'http://host.docker.internal:11434/v1',protocol:'openai'}};
function providerPreset(key){const form=$('provider-form'),preset=presets[key];if(preset){for(const k of ['name','base_url','protocol'])form.elements[k].value=preset[k];}else{form.elements.name.value='';form.elements.base_url.value='';form.elements.protocol.value='openai';$('provider-advanced').open=true;}const link=$('provider-key-link');link.hidden=!preset?.link;if(preset?.link){link.href=preset.link;link.textContent='Open API keys at '+preset.name+' ↗';}form.elements.api_key.placeholder=key==='ollama'?'Usually not needed for local instances':'Paste key here';}
const setupProvider=$('setup-provider');
for(const option of $('provider-form').elements.preset.options) setupProvider.add(new Option(option.textContent,option.value));
function setupProviderSections(){
 const value=setupProvider.value;
 const manual=Boolean(value && !['detected','chatgpt','claude'].includes(value));
 $('browser-login').hidden=value!=='chatgpt';
 $('claude-access').hidden=!['detected','claude'].includes(value);
 $('detected-providers').closest('section').hidden=value!=='detected';
 $('provider-manual').hidden=!manual;
 $('provider-manual').open=manual;
 if(manual){
  const form=$('provider-form');
  form.elements.preset.value=value;
  form.elements.preset.dispatchEvent(new Event('change'));
 }
}
setupProvider.onchange=setupProviderSections;
async function openProvider(id=null,setup=false){
 id=typeof id==='string'?id:'';
 $('provider-error').textContent='';const form=$('provider-form');
 if(!providerInitialized||form.dataset.editId!==id){form.reset();providerPreset('openai');form.dataset.editId=id;$('provider-models').replaceChildren();$('provider-result').textContent='';
 const value=state?.model_providers?.find(p=>p.id===id);
 if(value){for(const k of ['name','base_url','model','protocol'])form.elements[k].value=value[k]||'';form.elements.preset.value=Object.keys(presets).find(k=>presets[k].base_url===value.base_url&&presets[k].protocol===value.protocol)||'custom';$('provider-advanced').open=true;}
 providerInitialized=true;}
 const saved=state?.model_providers?.find(p=>p.id===id),claude=saved?.protocol==='claude',managed=!!saved?.oauth_id||claude;
 $('provider-manual').open=!!id&&!managed;
 $('provider-manual').hidden=$('provider-form').hidden=managed;
 $('setup-provider-label').hidden=!setup;
 $('provider-form').elements.preset.closest('label').hidden=setup;
 $('browser-login').hidden=claude;
 $('detected-providers').closest('section').hidden=false;
 if(setup){setupProvider.options[0].textContent=state?.provider?'Keep current access or choose another':'Choose access';setupProvider.value='';setupProviderSections();}
 $('provider-dialog').showModal();await openBrowserLogin(state?.model_providers?.find(p=>p.id===id));await scanProviders();
}

async function renderDetectedProvider(item,list){
 const card=document.createElement('div');card.className='detected-card';
 const copy=document.createElement('div');copy.append(text('strong',item.name),text('p',item.detail));card.append(copy);list.append(card);
 if(!item.available){
  if(item.command){
   const copyButton=text('button','Copy command','quiet');copyButton.type='button';
   const status=text('p','','hint');status.setAttribute('role','status');
   copyButton.onclick=async()=>{try{await navigator.clipboard.writeText(item.command);status.textContent='Copied to clipboard';}catch{status.textContent='Automatic copying is not possible. Select and copy the command.';}};
   if(item.id==='claude-code')stopClaude=claudeLogin(copy,api,scanProviders);
   const fallback=document.createElement('details');
   fallback.append(text('summary','Advanced · Sign in from a terminal'),text('code',item.command,'detected-command'),copyButton,status);
   copy.append(fallback);
  }
  return;
 }
 if(item.id==='claude-code')stopClaude=claudeLogin(copy,api,scanProviders,true);
 let selectedModel=item.model||'';
 const label=text('label','Model for '+item.name,'detected-model-label');
 const select=document.createElement('select');select.setAttribute('aria-label','Model for '+item.name);select.disabled=true;select.append(new Option('Loading models …',''));label.append(select);copy.append(label);
 const status=text('p','Available models are loaded through your access.','hint');status.setAttribute('role','status');copy.append(status);
 const button=text('button','Use →','primary');button.type='button';button.disabled=true;card.append(button);
 select.onchange=()=>{selectedModel=select.value;button.disabled=!selectedModel;button.textContent='Use model →';};
 button.onclick=()=>action(async()=>{
  button.disabled=true;button.textContent='Checking model …';
  try{
   const result=await api('/provider/use-existing',{connection_id:item.id,model:selectedModel,add_only:true});
   if(result.needs_model)throw new Error('Please choose a model first.');
   providerInitialized=false;
   $('provider-form').elements.api_key.value='';$('provider-models').replaceChildren();
   $('provider-result').textContent=item.name+' is connected and verified · '+result.model+' ✓';
   status.textContent='Connected model: '+result.model;button.textContent='Connected ✓';
   toast(item.name+' is available as a model provider.');
  }finally{button.disabled=!selectedModel;if(button.textContent==='Checking model …')button.textContent='Try again →';}
 });
 try{
  const result=await api('/provider/existing-models',{connection_id:item.id});selectedModel=result.model||'';
  select.replaceChildren(new Option('Choose model',''),...result.models.map(m=>new Option(m,m)));
  if(selectedModel&&!result.models.includes(selectedModel))select.append(new Option(selectedModel+' (previous model)',selectedModel));
  select.value=selectedModel;select.disabled=false;button.disabled=!selectedModel;
  status.textContent=result.models.length+' models available. Confirm your choice with “Use”.';
 }catch(error){
  const input=document.createElement('input');input.value=selectedModel;input.placeholder='Model name';input.setAttribute('aria-label','Model for '+item.name);
  input.oninput=()=>{selectedModel=input.value.trim();button.disabled=!selectedModel;button.textContent='Use model →';};
  select.replaceWith(input);button.disabled=!selectedModel;
  status.textContent='The model list could not be loaded. Try “Search again” or enter a model name. Your active access is kept.';
 }
}
async function scanProviders(){
 if(stopClaude){await stopClaude();stopClaude=null;}
 const claude=$('claude-provider');claude.replaceChildren();
 const list=$('detected-providers');list.replaceChildren(text('p','Looking for existing access …','hint'));
 try{
  const data=await api('/provider/discover');list.replaceChildren();
  if(!data.connections.length)list.append(text('p','No model access is set up here yet. Connect your provider below.','hint'));
  const found=data.connections.some(item=>item.id==='claude-code');
  $('claude-access').hidden=!found||(!$('setup-provider-label').hidden&&!['claude','detected'].includes(setupProvider.value));
  if(!found)claude.append(text('p','Claude Code is unavailable on this worker.','hint'));
  await Promise.all(data.connections.map(item=>renderDetectedProvider(item,item.id==='claude-code'?claude:list)));
 }catch(e){list.replaceChildren(text('p','The search failed. You can connect a provider manually below.','hint'));$('provider-error').textContent=e.message;}
}
function canNavigate(){if(isCoachBusy()){toast('The agent is still working. Wait a moment before switching views.');return false;}return true;}
// Loading a designer also reads the coach preview. Wait for that initial read
// before checking whether an actual agent action should block navigation.
let designerPreview;
function afterDesignerLoad(next){return designerPreview?designerPreview.then(next,next):next();}
function openHome(){afterDesignerLoad(()=>{if(canNavigate())navigateHome();});}
function showHome(){closeEntry();viewMode='home';showFactoryView('home');updateDesignerUi(false);updateHomeUi();updateWorkspace();window.scrollTo({top:0,behavior:'instant'});$('home-title').focus({preventScroll:true});}
function currentFactory(){
 const run=activeId&&(detail?.run.id===activeId?detail.run:state?.runs.find(r=>r.id===activeId));
 return lineOf(state?.factories.find(f=>f.id===activeFactoryId),run?runLine(run):undefined);
}
async function selectLine(workflow){
 const select=$(viewMode==='design'?'designer-line-choice':'composer-line-choice');
 if(busy||isCoachBusy()){select.value=currentFactory().workflow;toast('The agent is still working. Wait a moment before switching lines.');return;}
 chooseLine(activeFactoryId,workflow);selectedStation='';
 await refresh(true,true);
}
function loadSelection(){
 // Keep the previous factory's draft, labels and actions out of the new view.
 main.dataset.runId='';main.dataset.factoryId='';
 $('designer-new-order').disabled=true;
 $('composer').hidden=true;
 $('start').disabled=true;
 showFactoryView('loading');
 entryStatus(viewMode==='design'?'Loading factory …':'Loading order …');
 const known=state?.factories.some(f=>f.id===activeFactoryId)&&(!activeId||state.runs.some(r=>r.id===activeId));
 return refresh(true,known&&!busy);
}
async function selectFactory(id,newOrder=false,mode='order'){
 if(isCoachBusy()){toast('The agent is still working. Wait a moment before switching factories.');return;}
 // A loaded designer already has this factory's empty order form and draft.
 const reuseComposer=viewMode==='design'&&mode==='order'&&newOrder&&!activeId&&!detail&&
  id===activeFactoryId&&id===renderedFactoryId&&!$('factory-designer').hidden&&
  !$('designer-new-order').disabled&&!$('composer').hidden;
 activeFactoryId=id;const runs=state?.runs.filter(r=>r.factory_id===id&&!isExperimentRun(r))||[];const stored=sessionStorage.getItem('factory-run:'+id);
 activeId=(newOrder||mode==='design'||mode==='experiment')?'':(runs.find(r=>r.id===stored)||runs.find(r=>r.human_request)||runs.slice().sort((a,b)=>b.created-a.created)[0])?.id||'';
 visit(activeId?plotHref({runId:activeId}):factoryHref(id,mode));
 viewMode=mode;
 selectedStation='';lastDetail='';sessionStorage.setItem('factory-selected',id);sessionStorage.setItem('factory-run',activeId);
 if(reuseComposer){
  showFactoryView(viewMode);updateWorkspace();await updateDesignerUi(false);
  return;
 }
 await loadSelection();
}
async function selectRun(id){
 if(viewMode==='design'&&isCoachBusy()){toast('The agent is still working. Wait a moment before opening the order.');return;}
 visit(plotHref({runId:id}));
 viewMode='order';
 activeId=id;const run=state?.runs.find(r=>r.id===id);if(run)activeFactoryId=run.factory_id;
 selectedStation='';lastDetail='';sessionStorage.setItem('factory-run',id);await loadSelection();
}
const entry = $('factory-entry');
const main = document.querySelector('main');
let slowEntry;
function entryStatus(message, failed=false) {
 clearTimeout(slowEntry);
 entry.hidden=false;
 entry.toggleAttribute('data-error',failed);
 $('entry-status').textContent=message;
 $('entry-retry').hidden=!failed;
 if(!failed) slowEntry=setTimeout(()=>{
  $('entry-status').textContent='Connecting to the Factory Hub is taking longer than usual.';
  $('entry-retry').hidden=false;
 },12000);
}
function closeEntry() {
 clearTimeout(slowEntry);
 entry.hidden=true;
}
$('entry-retry').onclick=()=>location.reload();
let refreshing=false,lastWorkspaceCheck=0;
const inProgress=run=>['running','queued'].includes(run?.state);
async function refresh(force=false,reuse=false){
 if(refreshing&&!force)return;refreshing=true;
 const sequence=++refreshSequence;
 try{
 const previousRun=JSON.stringify(state?.runs.find(r=>r.id===activeId));
 const query=new URLSearchParams({compact:'true'});
 if(!state)query.set('initial','true');
 if(!force&&state?.revision)query.set('revision',state.revision);
 if(!reuse){
  const next=await api('/state?'+query);
  if(sequence!==refreshSequence)return;
  lastWorkspaceCheck=Date.now();
  if(next.unchanged){
   // Registry sync and monitoring have independent timers.
   updateProjectRegistryUi();
   if(!activeId||!inProgress(detail?.run)){updateWorkspace();return;}
  }else state=next;
 }
 $('auth-wall').hidden=true;
 if(!ensureDestination()){activeId='';activeFactoryId='';detail=null;selectedStation='';}
 if(!initialRunChosen){initialRunChosen=true;const stored=state.runs.find(r=>r.id===activeId);if(stored)activeFactoryId=stored.factory_id;else if(!activeFactoryId){activeId=state.runs.find(r=>r.human_request)?.id||'';activeFactoryId=state.runs.find(r=>r.id===activeId)?.factory_id||'';}}
 if(activeId&&!state.runs.some(r=>r.id===activeId))activeId='';
 const selected=state.runs.find(r=>r.id===activeId);if(selected)activeFactoryId=selected.factory_id;
 if(!state.factories.some(f=>f.id===activeFactoryId))activeFactoryId=state.factories[0]?.id||'';
 const factory=currentFactory();if(factory){state.factory=factory.effective||factory.configuration;state.stations=state.factory.stations;}
 sessionStorage.setItem('factory-selected',activeFactoryId);sessionStorage.setItem('factory-run',activeId);if(activeId)sessionStorage.setItem('factory-run:'+activeFactoryId,activeId);
 const project=state.projects.find(p=>p.id===factory?.project_id);
 $('repo-label').textContent=project?`01 / ${project.name} connected`:'01 / Connect repository';
 $('factory-repo-detail').textContent=project?project.name+' · '+project.source+' · '+project.ref:'Connect the repository for this factory.';
 $('repo-chip').querySelector('.dot').classList.toggle('mint',!!project);
 $('composer-project').textContent=project?'Order for '+factory.name+' · '+project.name:'Connect a repository for this factory.';
 if(project&&factory.lines)$('composer-project').textContent+=' · '+lineName(factory);
 $('composer-provider').hidden=!project||!!state.provider;
 renderLinePicker($('composer-line'),factory,selectLine);
 renderLinePicker($('designer-line-picker'),factory,selectLine);
 if(project&&!state.provider) $('composer-project').textContent+=' · A model provider is needed before you can start.';
 const contractError=factory&&Object.hasOwn(factory,'contract_error')?factory.contract_error:project?.contract_error;
 if(project&&contractError)$('composer-project').textContent+=' · '+contractError;
 $('start').disabled=!project||!!contractError||!!factory?.process_setup?.missing_files?.length||!state.provider||!state.windmill.configured;
 const requestedId=activeId;
 if(requestedId){
  const unchanged=!force&&detail?.run.id===requestedId&&!inProgress(selected)&&
   selected?.state===detail.run.state&&['completed','stopped'].includes(selected.state)&&
   previousRun===JSON.stringify(selected);
  if(!unchanged){
   const next=await api('/runs/'+requestedId);
   if(sequence!==refreshSequence||activeId!==requestedId)return;
   detail=next;
  }
 }else detail=null;
 if(renderedFactoryId!==activeFactoryId){renderedFactoryId=activeFactoryId;$('task').value=orderDrafts.get(activeFactoryId)||'';}
 orderFiles.show(activeFactoryId);showAttachments($('order-attachments'),detail?.run.attachments);
 document.querySelector('main').dataset.runId=activeId;document.querySelector('main').dataset.factoryId=activeFactoryId;
 const experiment=experimentContext();
 const status=experimentStatus(detail)||labels[detail?.run.state];
 $('composer').hidden=!!activeId||experiment.preview;
 $('order-eyebrow').textContent=activeId?'ORDER · '+(status||detail.run.state):'NEW ORDER';
 $('order-title').textContent=detail?.run.task||(experiment.preview?'Plan product experiment':'What would you like to build?');
 await renderDetail();updateHomeUi();updateWorkspace();updateConfigurationUi();
 updateSetup();
 updateRunView(detail?.run,selectRun,state.runs);
 updateEngineer(detail?.run, api);
 updateRequirementReport(detail?.run, api);
 updateReviewComparison(detail?.run, api);
 showUsage(detail);
 showPause(detail,api,refresh);
 if(!activeId&&factory)showOrderLimits(factory.workflow&&factory.workflow!==FEATURE?factory.id+':'+factory.workflow:factory.id,state.factory);
 if(main.hidden){
  closeEntry();
  $('designer-new-order').disabled=true;
  main.hidden=false;
  document.querySelector('header').inert=false;
  updateHomeUi();
  initBoardNavigation({getContext,canNavigate,afterDesignerLoad,showHome,selectFactory,selectRun,toast,boardSnapshot,restoreBoard,findPlot,showRuns,enterFactory,
   showMonitoring(scope){
    closeEntry();viewMode='monitoring';activeId='';detail=null;
    main.dataset.runId='';
    updateDesignerUi(false);showMonitoring(scope);
   },report:initPortfolioReport(api)});
  sessionStorage.removeItem('factory-view');
 }else if(!entry.hidden){
  closeEntry();
  if($('configuration-page').hidden&&$('monitoring-page').hidden)showFactoryView(viewMode);
 }
 const preview=updateDesignerUi(viewMode==='design');
 if(viewMode==='design')designerPreview=preview;
 try{await preview;}finally{if(designerPreview===preview)designerPreview=null;}
 if(sequence===refreshSequence&&viewMode==='design')$('designer-new-order').disabled=!factory||factory.id!==activeFactoryId;
 updateCoachModels();
 }catch(e){
  if(sequence!==refreshSequence)return;
  if((main.hidden||!entry.hidden) && e.status!==401) entryStatus('The Factory Hub could not load the data.', true);
  else if(force) toast(e.message);
  if(e.status===401) closeEntry();
  $('health').textContent='Connection interrupted';
 }finally{if(sequence===refreshSequence)refreshing=false;}
}
function experimentContext(){return {preview:viewMode==='experiment'&&!activeId&&!!state?.experiment_line,detail,factoryId:activeFactoryId};}
function renderStations(){
 if(!state)return;
 const flow=detail?.run.configuration?.flow||(experimentContext().preview?state.experiment_line:state.factory);
 if(selectedStation&&!flow.stations[selectedStation])selectedStation='';
 const priorFocus=$('stations').contains(document.activeElement)?document.activeElement?.dataset.station:null;
 $('stations').replaceChildren();
 Object.entries(flow.stations).sort(([,a],[,b])=>a.number-b.number).forEach(([key,s])=>{
  const status=stationStatus(key,detail),active=detail?.run.stage===key;
  const button=document.createElement('button');button.dataset.station=key;button.dataset.state=status;button.title=s.label+' · '+stationLabels[status];button.append(text('b',String(s.number).padStart(2,'0')+' / '+(s.crew==='pair'?'YOU + AI':{agent:'KI',script:'AUTO',human:'YOU'}[s.kind])),text('span',s.label,'station-name'));button.querySelector('.station-name').append(text('small',stationLabels[status],'station-status-label'));
  const model=runModel(detail?.run,key);
  if(model){
   const last=detail.steps.filter(step=>step.stage===key).at(-1)?.model_settings;
   const line=modelLabel(last||model);
   button.querySelector('.station-name').append(text('small',line,'station-model-label'));
   if(last&&!['completed','stopped','failed','cancelled'].includes(detail.run.state)&&line!==modelLabel(model))button.querySelector('.station-name').append(text('small','Next visit · '+modelLabel(model),'station-model-label'));
  }
  button.classList.toggle('active',active&&!['completed','stopped','needs_input'].includes(detail?.run.state));button.classList.toggle('done',status==='passed');button.classList.toggle('failed',['failed','findings'].includes(status));button.classList.toggle('selected',(selectedStation||detail?.run.human_request?.station||detail?.run.stage||flow.start)===key);button.setAttribute('aria-pressed',String((selectedStation||detail?.run.human_request?.station||detail?.run.stage||flow.start)===key));if(detail?.run.human_request?.station===key){const icon=text('span','','needs-human-icon');icon.innerHTML=humanIcon;icon.setAttribute('aria-label','Human needed');button.append(icon);button.classList.add('needs-human');}button.onclick=()=>openProcessMenu(key);$('stations').append(button);
 });
 if(priorFocus)[...$('stations').children].find(b=>b.dataset.station===priorFocus)?.focus();
 renderFactoryView({state,flow,detail,selectedStation,onStation:openProcessMenu,onFactory:()=>navigatePlot({overview:true,factoryId:activeFactoryId})});
}
async function selectStation(key){selectedStation=key;await renderDetail();}
async function renderDetail(){
 renderStations();updateProcessUi();updateExperimentUi(experimentContext());
 $('run-state').textContent=detail?(experimentStatus(detail)||labels[detail.run.state]||detail.run.state):'Ready when you are.';
}
$('open-settings').onclick=openSettings;$('repo-chip').onclick=openRepository;$('scan-providers').onclick=scanProviders;
$('use-local-repo').onclick=()=>{$('project-form').elements.source.value=state.suggested_project;};
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>$(b.dataset.close).close());
$('composer-provider').onclick=()=>openProvider();
$('composer').onsubmit=e=>{e.preventDefault();action(async()=>{
 if(viewMode!=='order'||activeId||$('composer').hidden||renderedFactoryId!==activeFactoryId||$('start').disabled)return;
 const factoryId=activeFactoryId,task=$('task').value,workflow=currentFactory()?.lines&&currentFactory().workflow;
 const budgets=orderLimits(),files=orderFiles.fields();
 const run=await api('/runs',{factory_id:factoryId,task,...files,...(workflow?{workflow}:{}),...(Object.keys(budgets).length?{budgets}:{})});
 $('order-budget').dataset.owner='';orderFiles.clear(factoryId);
 if(orderDrafts.get(factoryId)===task)orderDrafts.delete(factoryId);
 // The owner can change halls or edit a new draft while Windmill accepts this one.
 if(renderedFactoryId===factoryId&&$('task').value===task){
  $('task').value='';
  if(viewMode==='order'&&activeFactoryId===factoryId&&!activeId){
   activeId=run.id;visit(plotHref({runId:activeId}));sessionStorage.setItem('factory-run',activeId);selectedStation='';
  }
 }
 toast('Feature accepted. Specification is starting.');
});};
$('project-form').onsubmit=e=>{e.preventDefault();action(async()=>{const form=e.target,f=Object.fromEntries(new FormData(form));$('repo-submit').disabled=true;
 try{
  if(form.dataset.mode==='registry'){
   $('project-result').textContent='Reading project registry …';
   const r=await api('/project-registry',{source:f.source,ref:f.ref,git_token:f.git_token,clear_git_token:form.elements.clear_git_token.checked});
   form.elements.git_token.value='';$('repo-dialog').close();toast(r.project_count+' projects loaded from the registry.');return;
  }
  delete f.clear_git_token;f.allowed_paths=f.allowed_paths.split('\n').map(s=>s.trim()).filter(Boolean);$('project-result').textContent='Checking repository …';if(form.dataset.factoryId)f.factory_id=form.dataset.factoryId;
  const r=await api('/projects',f);activeFactoryId=r.factory_id;activeId='';$('project-result').textContent=`Connected · ${r.sha.slice(0,8)}`;form.elements.git_token.value='';repositoryDrafts.delete(form.dataset.factoryId);toast(r.name+(state.portfolio||state.project_registry?.connected?' is connected and listed in projects.yaml.':' is connected in the Hub only.'));
 }catch(error){$('repo-error').textContent=error.message;$('project-result').textContent='';throw error;}finally{$('repo-submit').disabled=false;}
});};
function providerValues(){const value=Object.fromEntries(new FormData($('provider-form')));delete value.preset;if($('provider-form').dataset.editId)value.id=$('provider-form').dataset.editId;return value;}
$('provider-form').onsubmit=e=>{e.preventDefault();action(async()=>{$('provider-result').textContent='Checking access …';try{const result=await api('/model-providers',providerValues());e.target.elements.api_key.value='';$('provider-result').textContent=result.name+' connected and verified ✓';}catch(error){$('provider-result').textContent='Your existing access is kept.';throw error;}});};
$('test-provider').onclick=()=>action(async()=>{$('provider-result').textContent='Checking active access …';await api('/provider/test',{});$('provider-result').textContent='Connection verified ✓';});
$('load-models').onclick=()=>action(async()=>{const result=await api('/model-providers/models',providerValues());$('provider-models').replaceChildren(...result.models.map(m=>new Option(m,m)));$('provider-result').textContent=result.models.length+' models loaded. Choose your model in the field above.';$('provider-form').elements.model.focus();});
$('provider-form').elements.preset.onchange=e=>{$('provider-form').elements.api_key.value='';$('provider-form').elements.model.value='';$('provider-models').replaceChildren();providerPreset(e.target.value);};
$('selected-process').onclick=()=>openProcessMenu(selectedStation||detail?.run.human_request?.station||detail?.run.stage||(experimentContext().preview?state.experiment_line.start:state.factory.start));
$('auth-form').onsubmit=e=>{e.preventDefault();token=$('auth-token').value.trim();sessionStorage.setItem('factory-windmill-token',token);$('auth-wall').hidden=true;if(main.hidden)entryStatus('Loading data …');refresh(true).then(checkHealth);};
async function checkHealth(){if(!token&&!localAccess)return;try{const h=await api('/health');$('health').textContent=h.windmill==='connected'?'● Windmill connected':'○ Windmill unreachable';}catch{$('health').textContent='○ Not connected';}}
const getContext=()=>({state,detail,factory:currentFactory(),activeFactoryId,activeId,viewMode});
initSchedules(api,getContext);
initWorkspaceUi({api,getContext,deleteOrder:async order=>{
 if(isCoachBusy())throw new Error('Wait for the agent to finish before deleting an order.');
 const result=await api('/factories/'+encodeURIComponent(order.factoryId)+'/orders/'+encodeURIComponent(order.id)+'/delete',{task:order.task});
 for(const id of result.run_ids){if(sessionStorage.getItem('factory-run:'+order.factoryId)===id)sessionStorage.removeItem('factory-run:'+order.factoryId);}
 if(result.run_ids.includes(activeId)){activeId='';detail=null;sessionStorage.removeItem('factory-run');await navigatePlot({overview:true,factoryId:order.factoryId});}
 await refresh(true);
},selectFactory,selectRun,toast,openSavedCoach,deleteSavedCoach,openHome,openDesigner:id=>selectFactory(id,false,'design'),showSelectedView:()=>showFactoryView(viewMode),openCoach:openFactoryCoach,openEditor:()=>openFactoryEditor(state.factory.start)});
async function openOrder(factoryId) {
 if(!canNavigate()) return;
 await selectFactory(factoryId,true,'order');
 if(viewMode!=='order'||activeFactoryId!==factoryId||renderedFactoryId!==factoryId||activeId||$('composer').hidden||$('factory-page').hidden)return false;
 $('task').scrollIntoView({block:'center',behavior:'instant'});
 $('task').focus({preventScroll:true});
 return true;
}
initIdeaHandoff({getContext,canNavigate,openNewFactory,orderDrafts,openOrder,toast});
initHomeUi({archiveOrder:async id=>{
 await api('/runs/'+encodeURIComponent(id)+'/archive',{});
 await refresh(true);
},startLineOrder:async value=>{const result=await api("/line-orders",value);await refresh(true);return result;},getContext,canNavigate,toast,openHome,
 openOverview:factoryId=>{
  closeEntry();
  viewMode='runs';activeFactoryId=factoryId || '';activeId='';detail=null;
  main.dataset.runId='';main.dataset.factoryId=activeFactoryId;
  showFactoryView(viewMode);updateWorkspace();updateSetup();window.scrollTo({top:0,behavior:'instant'});
 },
 openPortfolioView:plot=>{if(plot)visit(plotHref(plot));closeEntry();viewMode='portfolio';showFactoryView(viewMode);window.scrollTo({top:0,behavior:'instant'});},
 openOrder,
 openExperiment:async id=>{if(canNavigate()){await selectFactory(id,true,'experiment');$('order-title').focus();}},
 startPortfolioOrder:(portfolio_project,order_key)=>api('/runs',{portfolio_project,order_key}),newFactory:openNewFactory,openRun:async id=>{await selectRun(id);window.scrollTo({top:0,behavior:'instant'});focusRun(id);},openDesigner:async(id,workflow)=>{if(workflow&&canNavigate())chooseLine(id,workflow);await selectFactory(id,false,'design');window.scrollTo({top:0,behavior:'instant'});}});
$('designer-home').onclick=openHome;
$('designer-new-order').onclick=()=>openOrder(activeFactoryId);
document.querySelector('.wordmark').onclick=event=>{if(event.button||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;event.preventDefault();openHome();};
initReaderUi();
initRepositoryUi({api,getContext});
initConfigurationUi({api,openHome,toast,getContext,refresh:()=>refresh(true),openProvider,openRegistryRepository,openSettings,back:()=>showFactoryView(viewMode)});
initDesignerUi({api,getContext,showReader,toast,refresh:()=>refresh(true),openCoach:openFactoryCoach,selectRun});
showFactoryView(viewMode);
initBrowserLogin({api,refresh:()=>refresh(true)});
initCoachUi({api,getContext,openProvider,refresh:()=>refresh(true),toast,selectRun,selectFactory,openEditor:stage=>openFactoryEditor(stage||state.factory.start)});
initExperimentUi({api,selectRun,refresh:()=>refresh(true)});
import {initProductReview} from './product-review.js';
initProductReview({api,getContext,refresh:()=>refresh(true)});
initProcessUi({api,getContext,selectStation,selectRun,refresh:()=>refresh(true),toast,showReader,focusExperimentGate});
entryStatus('Opening Factory Hub …');
config().then(settings => {
 localAccess = settings.localAccess === true;
 if(token || localAccess) {
  entryStatus(viewMode==='home'?'Loading Factory Hub …':'Loading data …');
  refresh(true).then(async () => {
    if(state && new URLSearchParams(location.search).get('setup')==='model') await openProvider(null,true);
    await checkHealth();
  });
 } else {closeEntry();$('auth-wall').hidden=false;}
}).catch(() => {entryStatus('The connection to the Factory Hub could not be established.',true);});
// Background tabs otherwise enqueue full workspace snapshots on every tick.
function refreshVisible(){
 if(document.hidden||main.hidden||!(token||localAccess)||busy)return;
 const active=state?.runs.some(inProgress)||inProgress(detail?.run)||
  state?.portfolio?.halls?.some(hall=>['running','queued'].includes(hall.receipt?.outcome));
 // Keep live board updates responsive. Back off on idle detail and settings screens.
 if(state?.revision&&!active&&viewMode!=='home'&&viewMode!=='monitoring'&&Date.now()-lastWorkspaceCheck<15000)return;
 refresh();
}
document.addEventListener('visibilitychange',()=>{lastWorkspaceCheck=0;refreshVisible();});
setInterval(refreshVisible,5000);
setInterval(()=>{if(!document.hidden)checkHealth();},30000);
