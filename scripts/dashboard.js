'use strict';
const $ = id => document.getElementById(id);
const keys = {management:'', inference:''};
let snapshot = null, busy = false, connected = false, audioURL = null, testRunning = false;
const labels = {overview:'Overview',models:'Models',playground:'Playground',access:'API & Access'};
const backendLabels = {'cloud-proxy':'llama.cpp','omnivoice-cpp':'OmniVoice.cpp',whisper:'whisper.cpp'};
function page(name) {
  for (const id of Object.keys(labels)) $(id).hidden = id !== name;
  document.querySelectorAll('[data-page]').forEach(b => {
    b.classList.toggle('active',b.dataset.page === name);
    if(b.dataset.page === name) b.setAttribute('aria-current','page'); else b.removeAttribute('aria-current');
  });
  $('breadcrumb').textContent = labels[name];
  if(name === 'playground') loadVoices();
}
document.querySelectorAll('[data-page],[data-go]').forEach(b => b.addEventListener('click',()=>page(b.dataset.page || b.dataset.go)));
$('connect-link').onclick = ()=>page('access');
function notice(msg, kind='good') {
  $('notice').textContent=msg; $('notice').className=kind; $('notice').hidden=!msg;
}
function state(online) {
  connected=online;
  $('connection').classList.toggle('online',online);
  $('connection-text').textContent=online?'Server connected':'Not connected';
  $('connect-link').textContent=online?'API access':'Connect';
}
async function api(path, role, body, signal) {
  if(!keys[role]) throw new Error('Connect with your '+role+' API key first.');
  const headers={Authorization:'Bearer '+keys[role]};
  const options={headers,cache:'no-store',signal};
  if(body!==undefined){
    options.method='POST';
    if(body instanceof FormData) options.body=body;
    else {headers['Content-Type']='application/json';options.body=JSON.stringify(body);}
  }
  const res=await fetch(path,options);
  if(!res.ok){
    let message='HTTP '+res.status;
    try {message=(await res.json()).error.message || message;}catch{}
    throw new Error(message);
  }
  return res;
}
function el(tag, text, className) {
  const e=document.createElement(tag); if(text!==undefined) e.textContent=text;
  if(className)e.className=className; return e;
}
const gib=n=>(n/1024).toFixed(1)+' GB';
function render(s) {
  const gpu=s.gpu?.[0];
  $('vram').textContent=gpu?gib(gpu.used_mib)+' / '+gib(gpu.total_mib):'Unavailable';
  $('vram-bar').value=gpu?Math.min(100,gpu.used_mib/gpu.total_mib*100):0;
  $('gpu-name').textContent=gpu?.name || 'No GPU metric';
  $('loaded').textContent=s.models.filter(m=>m.loaded).length;
  $('registered').textContent=s.models.length+' active registrations';
  $('queue').textContent=s.queued+' / '+s.queue_limit;
  $('queue-info').textContent=s.busy?'Inference or model operation active':'Idle';
  $('ram').textContent=gib(s.available_ram_mib);
  $('mode').textContent='Mode: '+s.mode;
  const pending=s.pending;
  const changes=pending && [...pending.add.map(x=>'+ '+x),...pending.remove.map(x=>'− '+x),...(pending.update||[]).map(x=>'~ '+x)];
  $('pending').hidden=!!pending && !changes.length;
  $('pending-text').textContent=pending?'Pending changes: '+changes.join(', ')+'. Apply when inference is idle.':'Catalog unavailable. Inspect configuration before restarting.';
  $('apply-catalog').disabled=busy||s.busy||s.queued>0||!pending||!changes?.length;
  table('overview-models',s.models,false,s);
  const merged=new Map(s.models.map(m=>[m.id,{...m,active:true}]));
  for(const m of s.staged_models||[]) {
    if(!merged.has(m.id)) merged.set(m.id,{...m,active:false});
    else if(pending?.update?.includes(m.id)) merged.set(m.id,{...m,active:true,loaded:merged.get(m.id).loaded});
  }
  table('model-table',[...merged.values()],true,s);
  const sel=$('test-model'), previous=sel.value;
  sel.replaceChildren(...s.models.map(m=>{const o=el('option',m.id);o.value=m.id;return o;}));
  if(!s.models.length)sel.append(el('option','No active models'));
  if(s.models.some(m=>m.id===previous))sel.value=previous;
  updateTask();
  $('open-add').disabled=!connected||busy||!pending;
  $('run-test').disabled=!connected||!keys.inference||testRunning||!s.models.length;
}
function table(id,items,actions,s) {
  const host=$(id); host.replaceChildren();
  if(!items.length){host.append(el('p','No models registered.','empty'));return;}
  const t=el('table'),head=el('thead'),tr=el('tr');
  for(const label of ['Model','Capability','Backend','State',...(actions?['Actions']:[])])tr.append(el('th',label));
  head.append(tr);t.append(head);const body=el('tbody');
  for(const m of items){
    const row=el('tr'),name=el('td');
    name.append(el('strong',m.id));
    if(actions&&m.checkpoint)name.append(el('small',m.checkpoint));
    row.append(name,el('td',(m.capabilities||[]).join(' · ')||'—'),el('td',backendLabels[m.backend]||m.backend||'—'));
    const removal=s.pending?.remove.includes(m.id), update=s.pending?.update?.includes(m.id), added=s.pending?.add.includes(m.id);
    const status=removal?'Removal pending':added?'Registration pending':update?'Update pending':m.loaded?'Loaded':'Idle';
    const td=el('td');td.append(el('span',status,'status '+(removal||added||update?'staged':m.loaded?'loaded':'')));row.append(td);
    if(actions){
      const td=el('td'),buttons=el('div',undefined,'actions');
      const lifecycle=el('button',m.loaded?'Unload':'Load');
      lifecycle.disabled=busy||s.busy||s.queued>0||!m.active||removal||update;
      lifecycle.onclick=()=>operate(m.loaded?'unload':'load',m.id);
      const remove=el('button',added?'Cancel':'Remove','danger');
      remove.disabled=busy||!s.pending||removal;
      remove.onclick=()=>{if(confirm('Remove registration for '+m.id+'? Checkpoint files will be kept.'))operate('unregister',m.id);};
      buttons.append(lifecycle,remove);td.append(buttons);row.append(td);
    }
    body.append(row);
  }
  t.append(body);host.append(t);
}
async function refresh(silent=false){
  if(!keys.management){if(!silent)page('access');return;}
  try{
    snapshot=await (await api('/v1/manage/status','management',undefined,AbortSignal.timeout(10000))).json();
    state(true);render(snapshot);
  }catch(e){state(false);if(!silent)notice(e.message,'error');}
}
async function operate(action,model) {
  if(busy)return;
  busy=true;if(snapshot)render(snapshot);
  notice(action+' '+model+'…');
  try{
    const res=await (await api('/v1/manage/'+action,'management',{model})).json();
    notice(res.apply_required?'Catalog updated. Apply changes when inference is idle.':model+' '+action+' completed.');
  }catch(e){notice(e.message,'error');}
  finally{busy=false;await refresh();}
}
$('refresh-overview').onclick=$('refresh-models').onclick=()=>refresh();
$('access-form').onsubmit=async e=>{
  e.preventDefault();
  keys.management=$('management-key').value.trim();
  keys.inference=$('inference-key').value.trim();
  $('management-key').value=$('inference-key').value='';
  if(!keys.management){notice('Management API key required.','error');return;}
  await refresh();
  if(connected){notice('Connected to ModelDock.');page('overview');}
};
$('disconnect').onclick=()=>{keys.management=keys.inference='';snapshot=null;state(false);location.reload();};
$('open-add').onclick=()=>{
  if(!connected){page('access');return;}
  $('add-error').textContent='';$('add-form').reset();backendFields();$('add-dialog').showModal();
};
$('close-add').onclick=()=>$('add-dialog').close();
function backendFields(){
  const llama=$('backend').value==='llama.cpp', omni=$('backend').value==='omnivoice-cpp';
  for(const [id,show] of [['draft-label',llama],['vision-label',llama],['tokenizer-label',omni]]){
    const label=$(id);label.hidden=!show;label.querySelector('input').disabled=!show;
  }
  $('tokenizer-label').querySelector('input').required=omni;
}
$('backend').onchange=backendFields;
$('add-form').onsubmit=async e=>{
  e.preventDefault();if(busy)return;
  const fields=Object.fromEntries([...new FormData(e.target)].map(([k,v])=>[k,v.trim()]).filter(([k,v])=>v));
  $('add-error').textContent='';
  if(fields.draft_model&&fields.mmproj){$('add-error').textContent='Choose either MTP or a vision projector.';return;}
  const button=e.target.querySelector('[type=submit]');button.disabled=true;busy=true;
  try{
    await api('/v1/manage/register','management',fields);
    $('add-dialog').close();notice('Model registered. Apply changes when inference is idle.');
  }catch(e){$('add-error').textContent=e.message;}
  finally{button.disabled=false;busy=false;await refresh();}
};
$('apply-catalog').onclick=async()=>{
  if(busy||!connected||!confirm('Apply catalog changes? Removed or modified models will unload; unchanged models stay loaded.'))return;
  busy=true;if(snapshot)render(snapshot);notice('Applying model catalog…');
  try{
    await api('/v1/manage/apply','management',{});
    notice('Model catalog activated.');
  }catch(e){notice(e.message,'error');}
  finally{busy=false;await refresh();}
};
function updateTask(){
  const model=snapshot?.models.find(m=>m.id===$('test-model').value);
  const caps=model?.capabilities||[], tasks=[];
  if(caps.includes('chat'))tasks.push(['chat','Text completion']);
  if(caps.includes('vision'))tasks.push(['vision','Image analysis'],['ocr','OCR']);
  if(caps.includes('tts'))tasks.push(['speech','Text to speech']);
  if(caps.includes('transcript'))tasks.push(['transcription','Speech to text']);
  const previous=$('test-task').value;
  $('test-task').replaceChildren(...tasks.map(([v,t])=>{const o=el('option',t);o.value=v;return o;}));
  if(tasks.some(([v])=>v===previous))$('test-task').value=previous;
  taskFields();
}
function taskFields(){
  const task=$('test-task').value;
  $('file-label').hidden=!['vision','ocr','transcription'].includes(task);
  $('test-file').accept=task==='transcription'?'audio/*':'image/png,image/jpeg';
  $('text-label').hidden=['ocr','transcription'].includes(task);
  $('voice-label').hidden=task!=='speech';
}
$('test-model').onchange=()=>{updateTask();loadVoices();};
$('test-task').onchange=()=>{taskFields();loadVoices();};
async function loadVoices(){
  if($('test-task').value!=='speech'||!keys.inference)return;
  try{
    const r=await (await api('/v1/audio/voices','inference')).json();
    $('test-voice').replaceChildren(...[['','Default voice'],...(r.data||[]).map(v=>[v.id,v.name])].map(([v,n])=>{const o=el('option',n);o.value=v;return o;}));
  }catch(e){notice('Voice presets: '+e.message,'error');}
}
function readImage(file){
  return new Promise((resolve,reject)=>{
    if(!file||!['image/png','image/jpeg'].includes(file.type)||file.size>8*1024*1024){reject(new Error('Select a PNG or JPEG up to 8 MiB.'));return;}
    const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error('File read failed.'));reader.readAsDataURL(file);
  });
}
$('test-form').onsubmit=async e=>{
  e.preventDefault();if(testRunning)return;
  const model=$('test-model').value, task=$('test-task').value, input=$('test-input').value, file=$('test-file').files[0];
  $('test-audio').hidden=true;if(audioURL){URL.revokeObjectURL(audioURL);audioURL=null;}
  testRunning=true;$('run-test').disabled=true;$('test-output').textContent='Running…';
  try{
    let path,body;
    if(task==='chat'||task==='vision'){
      path='/v1/chat/completions';body={model,messages:[{role:'user',content:task==='chat'?input:[{type:'text',text:input||'Describe this image.'},{type:'image_url',image_url:{url:await readImage(file)}}]}],stream:false,max_tokens:256};
    }else if(task==='ocr'){path='/v1/ocr';body={model,image:await readImage(file)};}
    else if(task==='speech'){path='/v1/audio/speech';body={model,input,voice:$('test-voice').value,response_format:'wav'};}
    else if(task==='transcription'){
      if(!file||file.size>25*1024*1024)throw new Error('Select audio up to 25 MiB.');
      path='/v1/audio/transcriptions';body=new FormData();body.append('model',model);body.append('file',file);
    }else throw new Error('Select a model and task.');
    const start=performance.now(),r=await api(path,'inference',body);
    if(task==='speech'){audioURL=URL.createObjectURL(await r.blob());$('test-audio').src=audioURL;$('test-audio').hidden=false;$('test-output').textContent='Audio generated.';}
    else {const data=await r.json();$('test-output').textContent=data.choices?.[0]?.message?.content??data.text??JSON.stringify(data,null,2);}
    $('test-output').textContent+='\n\n'+((performance.now()-start)/1000).toFixed(2)+' s elapsed';
  }catch(e){$('test-output').textContent=e.message;}
  finally{testRunning=false;$('run-test').disabled=!keys.inference;await refresh(true);}
};
$('open-add').disabled=true;$('run-test').disabled=true;
setInterval(()=>{if(connected&&!busy&&!testRunning)refresh(true);},10000);
