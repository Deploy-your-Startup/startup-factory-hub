const $=id=>document.getElementById(id);
let hooks,syncing=false,lastAttempt=0,requestError='',registryVersion='';

export function updateProjectRegistryUi(){
 const registry=hooks?.getContext().state?.project_registry;
 const version=JSON.stringify([registry?.source,registry?.ref,registry?.synced_at]);
 if(version!==registryVersion){registryVersion=version;requestError='';}
 const local=hooks?.getContext().state?.portfolio;
 const connected=!!registry?.connected;
 $('registry-configure').hidden=!!local;
 $('configuration-registry').querySelector('.hint').hidden=!!local;
 if(local&&!connected){
  $('registry-source').textContent='Local projects.yaml';
  $('registry-status').textContent=local.halls.length+' projects in the local portfolio';
  $('registry-refresh').hidden=true;
  $('home-registry-status').hidden=true;
  return;
 }
 $('registry-configure').textContent=connected?'Edit repository':'Connect repository';
 $('registry-source').textContent=connected?registry.source+' · '+registry.ref:'';
 $('registry-refresh').hidden=!connected;$('registry-refresh').disabled=syncing;
 const status=connected?registry.project_count+' projects · '+(registry.synced_at?'Last loaded: '+new Date(registry.synced_at*1000).toLocaleString('en-GB'):'Not loaded yet'):'No project registry connected yet.';
 $('registry-status').textContent=syncing?'Refreshing projects …':status;
 $('registry-error').textContent=requestError||registry?.error||'';
 $('home-registry-status').hidden=!connected;
 $('home-registry-status').textContent=(requestError||registry?.error)?'The project registry is unreachable. The last loaded overview is kept.':syncing?'Refreshing project registry …':registry?.project_count+' projects from your registry · Refreshes automatically every minute';
 if(connected&&!syncing&&!document.hidden&&!$('home-page').hidden&&!$('repo-dialog').open&&Date.now()-Math.max(lastAttempt,(registry.last_attempt||0)*1000)>60000)syncRegistry(false);
}

async function syncRegistry(force){
 if(syncing)return;
 syncing=true;lastAttempt=Date.now();requestError='';updateProjectRegistryUi();
 try{await hooks.api('/project-registry/sync',{force});await hooks.refresh();}
 catch(error){requestError=error.message;}
 finally{syncing=false;updateProjectRegistryUi();}
}

export function initProjectRegistryUi(value){
 hooks=value;
 $('registry-configure').onclick=hooks.openRegistryRepository;
 $('registry-refresh').onclick=()=>syncRegistry(true);
 $('home-registry-settings').onclick=()=>{hooks.openSettings();$('configuration-registry').focus();$('configuration-registry').scrollIntoView({block:'start'});};
}
