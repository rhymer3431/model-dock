'use strict';
const $ = id => document.getElementById(id);
const keys = {management:'', inference:''};
// UI text only: never translate model IDs, checkpoint paths, user input or generated output.
const ko = {
  "ModelDock · Local inference console": "ModelDock · 로컬 추론 콘솔",
  "LOCAL INFERENCE": "로컬 추론",
  "WORKSPACE": "작업 공간",
  "Workspace": "작업 공간",
  "Overview": "개요",
  "Models": "모델",
  "Playground": "추론 테스트",
  "API & Access": "API 및 인증",
  "Not connected": "연결되지 않음",
  "127.0.0.1 · Local only": "127.0.0.1 · 로컬 전용",
  "Connect": "연결",
  "INFERENCE ENGINE": "추론 엔진",
  "Monitor local compute, serving state and model availability.": "로컬 연산 자원, 서빙 상태 및 모델 가용성을 확인합니다.",
  "Manage models": "모델 관리",
  "GPU memory": "GPU 메모리",
  "Connect to view GPU": "연결 후 GPU 정보 확인",
  "Loaded models": "로드된 모델",
  "Active catalog": "활성 모델 목록",
  "Request queue": "요청 대기열",
  "Waiting requests": "대기 중인 요청",
  "Available RAM": "사용 가능한 RAM",
  "Serving mode": "서빙 모드",
  "Serving models": "서빙 모델",
  "Refresh": "새로고침",
  "Connect using your management API key to see live model status.": "관리 API 키로 연결하면 실시간 모델 상태를 확인할 수 있습니다.",
  "GPU memory includes other processes. Models load on demand unless explicitly loaded.": "GPU 메모리에는 다른 프로세스의 사용량도 포함됩니다. 수동으로 로드하지 않은 모델은 요청 시 로드됩니다.",
  "MODEL CATALOG": "모델 목록",
  "Register checkpoints and control their serving lifecycle.": "체크포인트를 등록하고 모델의 서빙 상태를 관리합니다.",
  "+ Add model": "+ 모델 추가",
  "Apply changes": "변경 사항 적용",
  "Registered models": "등록된 모델",
  "Connect using your management API key.": "관리 API 키로 연결하세요.",
  "Removing a registration never deletes checkpoint files. Apply changes without restarting the engine; unchanged workers stay loaded.": "등록을 삭제해도 체크포인트 파일은 삭제되지 않습니다. 엔진 재시작 없이 변경 사항을 적용하며, 변경되지 않은 모델은 로드 상태를 유지합니다.",
  "INFERENCE TEST": "추론 테스트",
  "Send a single request directly to a model. No agents or conversation history.": "모델에 단일 요청을 직접 보냅니다. 에이전트나 대화 기록을 사용하지 않습니다.",
  "Model": "모델",
  "Connect to list models": "연결 후 모델 선택",
  "Task": "작업 유형",
  "Input": "입력",
  "Enter a prompt or speech text": "프롬프트 또는 합성할 텍스트를 입력하세요",
  "Input file": "입력 파일",
  "Voice preset": "음성 프리셋",
  "Default voice": "기본 음성",
  "Run inference": "추론 실행",
  "Response": "응답",
  "No request yet.": "아직 실행한 요청이 없습니다.",
  "CONNECTION": "연결 설정",
  "Separate keys for inference and catalog administration.": "추론과 모델 관리는 별도의 API 키를 사용합니다.",
  "Management API key": "관리 API 키",
  "Inference API key (optional for management)": "추론 API 키 (모델 관리만 할 경우 선택 사항)",
  "Disconnect": "연결 해제",
  "Keys stay in this page's memory only. Reloading clears them. The upstream admin key is not used.": "키는 이 페이지의 메모리에만 보관되며 새로고침 시 초기화됩니다. 내부 런타임 관리자 키는 사용하지 않습니다.",
  "External clients": "외부 클라이언트",
  "OpenAI-compatible base URL": "OpenAI 호환 기본 URL",
  "Use the following authorization header for model requests:": "모델 요청에는 다음 인증 헤더를 사용하세요.",
  "In PowerShell from the project root:": "프로젝트 루트에서 PowerShell로 실행하세요.",
  "To copy a key locally without displaying it:": "키를 화면에 표시하지 않고 클립보드에 복사하려면:",
  "Paste into the corresponding field. Clear the clipboard after use.": "해당 입력란에 붙여넣고 사용 후 클립보드를 비우세요.",
  "Register model": "모델 등록",
  "Close": "닫기",
  "Register an existing local checkpoint. Paths are relative to the models directory.": "기존 로컬 체크포인트를 등록합니다. 경로는 models 폴더 기준입니다.",
  "Model ID": "모델 ID",
  "Backend": "백엔드",
  "llama.cpp — language / vision": "llama.cpp — 언어 / 비전",
  "OmniVoice.cpp — speech synthesis": "OmniVoice.cpp — 음성 합성",
  "whisper.cpp — transcription": "whisper.cpp — 음성 인식",
  "Checkpoint": "체크포인트",
  "MTP draft checkpoint (optional)": "MTP 드래프트 체크포인트 (선택)",
  "Vision projector (optional)": "비전 프로젝터 (선택)",
  "Tokenizer filename": "토크나이저 파일명",
  "Language": "언어",
  "Server connected": "서버 연결됨",
  "API access": "API 인증",
  "Unavailable": "사용 불가",
  "No GPU metric": "GPU 지표 없음",
  "{count} active registrations": "활성 등록 {count}개",
  "Inference or model operation active": "추론 또는 모델 작업 중",
  "Idle": "대기 중",
  "Mode: {mode}": "모드: {mode}",
  "Single model": "단일 모델",
  "Dynamic": "동적 관리",
  "Resident": "다중 상주",
  "Pending changes: {changes}. Apply when inference is idle.": "적용 대기: {changes}. 추론 작업이 없을 때 적용하세요.",
  "Catalog unavailable. Inspect configuration before restarting.": "모델 목록을 확인할 수 없습니다. 설정을 확인하세요.",
  "No active models": "활성 모델 없음",
  "No models registered.": "등록된 모델이 없습니다.",
  "Capability": "기능",
  "State": "상태",
  "Actions": "작업",
  "Removal pending": "삭제 대기",
  "Registration pending": "등록 대기",
  "Update pending": "수정 대기",
  "Loaded": "로드됨",
  "Load": "로드",
  "Unload": "언로드",
  "Remove": "삭제",
  "Cancel": "취소",
  "Remove registration for {model}? Checkpoint files will be kept.": "{model} 등록을 삭제하시겠습니까? 체크포인트 파일은 유지됩니다.",
  "Loading {model}…": "{model} 로드 중…",
  "Unloading {model}…": "{model} 언로드 중…",
  "Removing {model}…": "{model} 등록 삭제 중…",
  "{model} loaded.": "{model} 로드 완료.",
  "{model} unloaded.": "{model} 언로드 완료.",
  "{model} registration removed.": "{model} 등록 삭제 완료.",
  "Catalog updated. Apply changes when inference is idle.": "모델 목록을 수정했습니다. 추론 작업이 없을 때 변경 사항을 적용하세요.",
  "Management API key required.": "관리 API 키가 필요합니다.",
  "Connect with your management API key first.": "먼저 관리 API 키로 연결하세요.",
  "Connect with your inference API key first.": "먼저 추론 API 키로 연결하세요.",
  "Connected to ModelDock.": "ModelDock에 연결되었습니다.",
  "Choose either MTP or a vision projector.": "MTP와 비전 프로젝터 중 하나만 선택하세요.",
  "Model registered. Apply changes when inference is idle.": "모델을 등록했습니다. 추론 작업이 없을 때 변경 사항을 적용하세요.",
  "Apply catalog changes? Removed or modified models will unload; unchanged models stay loaded.": "모델 목록 변경 사항을 적용할까요? 삭제하거나 수정한 모델은 언로드되며, 변경되지 않은 모델은 로드 상태를 유지합니다.",
  "Applying model catalog…": "모델 목록 적용 중…",
  "Model catalog activated.": "모델 목록 적용 완료.",
  "Text completion": "텍스트 생성",
  "Image analysis": "이미지 분석",
  "OCR": "OCR",
  "Text to speech": "음성 합성",
  "Speech to text": "음성 인식",
  "chat": "텍스트",
  "vision": "비전",
  "tts": "음성 합성",
  "transcript": "음성 인식",
  "Voice presets: {error}": "음성 프리셋: {error}",
  "Select a PNG or JPEG up to 8 MiB.": "8 MiB 이하의 PNG 또는 JPEG 파일을 선택하세요.",
  "File read failed.": "파일을 읽지 못했습니다.",
  "Running…": "추론 중…",
  "Describe this image.": "이 이미지를 설명해 주세요.",
  "Select audio up to 25 MiB.": "25 MiB 이하의 음성 파일을 선택하세요.",
  "Select a model and task.": "모델과 작업 유형을 선택하세요.",
  "Audio generated.": "음성 생성 완료.",
  "{seconds} s elapsed": "소요 시간: {seconds}초",
  "Invalid API key": "유효하지 않은 API 키입니다.",
  "API key required": "API 키가 필요합니다.",
  "Inference queue full": "추론 대기열이 가득 찼습니다.",
  "Inference queue timeout": "추론 대기 시간이 초과되었습니다.",
  "Inference is active or queued": "추론 작업이 진행 중이거나 대기 중입니다.",
  "Model catalog activation is in progress": "모델 목록을 적용하는 중입니다.",
  "ModelDock runtime status unavailable": "ModelDock 런타임 상태를 확인할 수 없습니다.",
  "ModelDock runtime unavailable": "ModelDock 런타임에 연결할 수 없습니다.",
  "ModelDock model list unavailable": "모델 목록을 불러올 수 없습니다.",
  "Expected an empty JSON object": "빈 JSON 객체가 필요합니다.",
  "Request too large": "요청 크기가 제한을 초과했습니다.",
  "Catalog activation failed. Check runtime/engine.log.": "모델 목록 적용에 실패했습니다. runtime/engine.log를 확인하세요.",
  "Catalog activation failed": "모델 목록 적용에 실패했습니다.",
  "Invalid model registration or missing local files": "모델 등록 정보가 잘못되었거나 로컬 파일이 없습니다.",
  "Model catalog is busy or unavailable": "모델 목록을 수정하는 중이거나 사용할 수 없습니다.",
  "Expected a registered model": "등록된 모델을 선택하세요.",
  "Model catalog changed. Refresh and retry.": "모델 목록이 변경되었습니다. 새로고침한 후 다시 시도하세요.",
  "Model catalog changed. Retry with the current model list.": "모델 목록이 변경되었습니다. 현재 모델 목록으로 다시 시도하세요.",
  "ModelDock model operation failed": "모델 작업에 실패했습니다.",
  "Unsupported transcription model": "지원하지 않는 음성 인식 모델입니다.",
  "OCR requires a registered vision model": "OCR에는 등록된 비전 모델이 필요합니다.",
  "Unsupported speech model or parameters": "지원하지 않는 음성 모델 또는 설정입니다.",
  "Speech input required": "합성할 텍스트를 입력하세요.",
  "Streaming requires WAV. Buffered formats are WAV and MP3.": "스트리밍에는 WAV 형식이 필요합니다. 일반 출력은 WAV와 MP3를 지원합니다.",
  "Unknown voice preset": "등록되지 않은 음성 프리셋입니다.",
  "Unsupported chat model or parameters": "지원하지 않는 텍스트 생성 모델 또는 설정입니다.",
  "Text request exceeds 1 MiB": "텍스트 요청이 1 MiB를 초과했습니다.",
  "Invalid model or request": "모델 또는 요청이 올바르지 않습니다.",
  "ModelDock could not complete the request. Check model status or worker logs.": "요청을 완료하지 못했습니다. 모델 상태 또는 워커 로그를 확인하세요.",
  "Invalid OCR response from model": "모델의 OCR 응답 형식이 잘못되었습니다.",
  "Invalid console origin": "허용되지 않은 콘솔 접속 주소입니다.",
  "Unknown ModelDock API route": "지원하지 않는 ModelDock API 경로입니다.",
  "ModelDock API unavailable": "ModelDock API에 연결할 수 없습니다.",
  "Failed to fetch": "서버에 연결할 수 없습니다.",
  "The operation was aborted due to timeout": "요청 시간이 초과되었습니다."
};
const LANG_KEY = 'modeldock.language';
let language = 'en';
try { language = localStorage.getItem(LANG_KEY) || (navigator.language.toLowerCase().startsWith('ko') ? 'ko' : 'en'); } catch { language = navigator.language.toLowerCase().startsWith('ko') ? 'ko' : 'en'; }
if (!['ko','en'].includes(language)) language = 'en';
function t(key, values = {}) {
  const text = language === 'ko' && Object.hasOwn(ko,key) ? ko[key] : key;
  return text.replace(/\{(\w+)\}/g, (match, name) => Object.hasOwn(values,name) ? String(values[name]) : match);
}
const staticText = [...document.querySelectorAll('[data-i18n]')].map(el => [el,el.textContent]);
const staticAttrs = [...document.querySelectorAll('[data-i18n-placeholder],[data-i18n-aria]')].flatMap(el =>
  ['placeholder','aria-label'].filter(attr=>el.hasAttribute(attr)).map(attr=>[el,attr,el.getAttribute(attr)]));
let currentPage = 'overview', noticeState = null, addError = '';
let resultState = {message:'No request yet.',raw:false,elapsed:null};
function displayResult() {
  const {message,raw,elapsed} = resultState;
  $('test-output').textContent = (raw ? message : t(message)) + (elapsed === null ? '' : '\n\n'+t('{seconds} s elapsed',{seconds:elapsed}));
}
function output(message,raw=false,elapsed=null) {
  resultState={message,raw,elapsed};displayResult();
}
function showAddError(message) {
  addError=message;$('add-error').textContent=t(message);
}
function setLanguage(value) {
  language = ['ko','en'].includes(value) ? value : 'en';
  try { localStorage.setItem(LANG_KEY,language); } catch {}
  document.documentElement.lang=language;
  document.title=t('ModelDock · Local inference console');
  $('language').value=language;
  for(const [el,key] of staticText) el.textContent=t(key);
  for(const [el,attr,key] of staticAttrs) el.setAttribute(attr,t(key));
  $('breadcrumb').textContent=t(labels[currentPage]);
  state(connected);
  if(snapshot)render(snapshot);
  if(noticeState)notice(noticeState.msg,noticeState.kind,noticeState.values);
  showAddError(addError);
  displayResult();
  const defaultVoice=$('test-voice').querySelector('option[value=""]');
  if(defaultVoice)defaultVoice.textContent=t('Default voice');
}

let snapshot = null, busy = false, connected = false, audioURL = null, testRunning = false;
const labels = {overview:'Overview',models:'Models',playground:'Playground',access:'API & Access'};
const backendLabels = {'cloud-proxy':'llama.cpp','llama.cpp':'llama.cpp','omnivoice-cpp':'OmniVoice.cpp',whisper:'whisper.cpp'};
const modeLabels = {single:'Single model',dynamic:'Dynamic',resident:'Resident'};
function page(name) {
  currentPage=name;
  for (const id of Object.keys(labels)) $(id).hidden = id !== name;
  document.querySelectorAll('[data-page]').forEach(b => {
    b.classList.toggle('active',b.dataset.page === name);
    if(b.dataset.page === name) b.setAttribute('aria-current','page'); else b.removeAttribute('aria-current');
  });
  $('breadcrumb').textContent = t(labels[name]);
  if(name === 'playground') loadVoices();
}
document.querySelectorAll('[data-page],[data-go]').forEach(b => b.addEventListener('click',()=>page(b.dataset.page || b.dataset.go)));
$('connect-link').onclick = ()=>page('access');
function notice(msg, kind='good', values={}) {
  noticeState={msg,kind,values};
  const localizedValues=msg==='Voice presets: {error}' ? {...values,error:t(values.error)} : values;
  $('notice').textContent=t(msg,localizedValues); $('notice').className=kind; $('notice').hidden=!msg;
}
function state(online) {
  connected=online;
  $('connection').classList.toggle('online',online);
  $('connection-text').textContent=t(online?'Server connected':'Not connected');
  $('connect-link').textContent=t(online?'API access':'Connect');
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
  $('vram').textContent=gpu?gib(gpu.used_mib)+' / '+gib(gpu.total_mib):t('Unavailable');
  $('vram-bar').value=gpu?Math.min(100,gpu.used_mib/gpu.total_mib*100):0;
  $('gpu-name').textContent=gpu?.name || t('No GPU metric');
  $('loaded').textContent=s.models.filter(m=>m.loaded).length;
  $('registered').textContent=t('{count} active registrations',{count:s.models.length});
  $('queue').textContent=s.queued+' / '+s.queue_limit;
  $('queue-info').textContent=t(s.busy?'Inference or model operation active':'Idle');
  $('ram').textContent=gib(s.available_ram_mib);
  $('mode').textContent=t('Mode: {mode}',{mode:t(modeLabels[s.mode]||s.mode)});
  const pending=s.pending;
  const changes=pending && [...pending.add.map(x=>'+ '+x),...pending.remove.map(x=>'− '+x),...(pending.update||[]).map(x=>'~ '+x)];
  $('pending').hidden=!!pending && !changes.length;
  $('pending-text').textContent=pending?t('Pending changes: {changes}. Apply when inference is idle.',{changes:changes.join(', ')}):t('Catalog unavailable. Inspect configuration before restarting.');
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
  if(!s.models.length)sel.append(el('option',t('No active models')));
  if(s.models.some(m=>m.id===previous))sel.value=previous;
  updateTask();
  $('open-add').disabled=!connected||busy||!pending;
  $('run-test').disabled=!connected||!keys.inference||testRunning||!s.models.length;
}
function table(id,items,actions,s) {
  const host=$(id); host.replaceChildren();
  if(!items.length){host.append(el('p',t('No models registered.'),'empty'));return;}
  const tableNode=el('table'),head=el('thead'),tr=el('tr');
  for(const label of ['Model','Capability','Backend','State',...(actions?['Actions']:[])])tr.append(el('th',t(label)));
  head.append(tr);tableNode.append(head);const body=el('tbody');
  for(const m of items){
    const row=el('tr'),name=el('td');
    name.append(el('strong',m.id));
    if(actions&&m.checkpoint)name.append(el('small',m.checkpoint));
    row.append(name,el('td',(m.capabilities||[]).map(tKey=>t(tKey)).join(' · ')||'—'),el('td',backendLabels[m.backend]||m.backend||'—'));
    const removal=s.pending?.remove.includes(m.id), update=s.pending?.update?.includes(m.id), added=s.pending?.add.includes(m.id);
    const status=removal?'Removal pending':added?'Registration pending':update?'Update pending':m.loaded?'Loaded':'Idle';
    const td=el('td');td.append(el('span',t(status),'status '+(removal||added||update?'staged':m.loaded?'loaded':'')));row.append(td);
    if(actions){
      const td=el('td'),buttons=el('div',undefined,'actions');
      const lifecycle=el('button',t(m.loaded?'Unload':'Load'));
      lifecycle.disabled=busy||s.busy||s.queued>0||!m.active||removal||update;
      lifecycle.onclick=()=>operate(m.loaded?'unload':'load',m.id);
      const remove=el('button',t(added?'Cancel':'Remove'),'danger');
      remove.disabled=busy||!s.pending||removal;
      remove.onclick=()=>{if(confirm(t('Remove registration for {model}? Checkpoint files will be kept.',{model:m.id})))operate('unregister',m.id);};
      buttons.append(lifecycle,remove);td.append(buttons);row.append(td);
    }
    body.append(row);
  }
  tableNode.append(body);host.append(tableNode);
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
  notice({load:'Loading {model}…',unload:'Unloading {model}…',unregister:'Removing {model}…'}[action],'good',{model});
  try{
    const res=await (await api('/v1/manage/'+action,'management',{model})).json();
    notice(res.apply_required?'Catalog updated. Apply changes when inference is idle.':{load:'{model} loaded.',unload:'{model} unloaded.',unregister:'{model} registration removed.'}[action],'good',{model});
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
  showAddError('');$('add-form').reset();backendFields();$('add-dialog').showModal();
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
  showAddError('');
  if(fields.draft_model&&fields.mmproj){showAddError('Choose either MTP or a vision projector.');return;}
  const button=e.target.querySelector('[type=submit]');button.disabled=true;busy=true;
  try{
    await api('/v1/manage/register','management',fields);
    $('add-dialog').close();notice('Model registered. Apply changes when inference is idle.');
  }catch(e){showAddError(e.message);}
  finally{button.disabled=false;busy=false;await refresh();}
};
$('apply-catalog').onclick=async()=>{
  if(busy||!connected||!confirm(t('Apply catalog changes? Removed or modified models will unload; unchanged models stay loaded.')))return;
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
  $('test-task').replaceChildren(...tasks.map(([v,label])=>{const o=el('option',t(label));o.value=v;return o;}));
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
    $('test-voice').replaceChildren(...[['','Default voice'],...(r.data||[]).map(v=>[v.id,v.name])].map(([v,n])=>{const o=el('option',v?n:t(n));o.value=v;return o;}));
  }catch(e){notice('Voice presets: {error}','error',{error:e.message});}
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
  testRunning=true;$('run-test').disabled=true;output('Running…');
  try{
    let path,body;
    if(task==='chat'||task==='vision'){
      path='/v1/chat/completions';body={model,messages:[{role:'user',content:task==='chat'?input:[{type:'text',text:input||t('Describe this image.')},{type:'image_url',image_url:{url:await readImage(file)}}]}],stream:false,max_tokens:256};
    }else if(task==='ocr'){path='/v1/ocr';body={model,image:await readImage(file)};}
    else if(task==='speech'){path='/v1/audio/speech';body={model,input,voice:$('test-voice').value,response_format:'wav'};}
    else if(task==='transcription'){
      if(!file||file.size>25*1024*1024)throw new Error('Select audio up to 25 MiB.');
      path='/v1/audio/transcriptions';body=new FormData();body.append('model',model);body.append('file',file);
    }else throw new Error('Select a model and task.');
    const start=performance.now(),r=await api(path,'inference',body);
    if(task==='speech'){audioURL=URL.createObjectURL(await r.blob());$('test-audio').src=audioURL;$('test-audio').hidden=false;output('Audio generated.',false,((performance.now()-start)/1000).toFixed(2));}
    else {const data=await r.json();output(data.choices?.[0]?.message?.content??data.text??JSON.stringify(data,null,2),true,((performance.now()-start)/1000).toFixed(2));}
  }catch(e){output(e.message);}
  finally{testRunning=false;$('run-test').disabled=!keys.inference;await refresh(true);}
};
$('open-add').disabled=true;$('run-test').disabled=true;
$('language').onchange=()=>setLanguage($('language').value);
setLanguage(language);
setInterval(()=>{if(connected&&!busy&&!testRunning)refresh(true);},10000);
