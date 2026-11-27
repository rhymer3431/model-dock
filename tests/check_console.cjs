const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const root = path.resolve(__dirname, '..');
const runtime = path.join(root,'runtime');
const profile = fs.mkdtempSync(path.join(runtime, 'modeldock-ui-'));
const chrome = spawn(process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', [
  '--headless', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
  '--remote-debugging-port=0', '--user-data-dir=' + profile,
  '--window-size=1440,900', 'about:blank'
], { windowsHide: true, stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function until(fn, timeout = 12000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    try { const result = await fn(); if (result) return result; } catch (_) {}
    await sleep(200);
  }
  throw new Error('Browser readiness timeout');
}
(async () => {
  let ws;
  try {
    const port = await until(() => fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]);
    const tabs = await (await fetch('http://127.0.0.1:'+port+'/json/list')).json();
    ws = new WebSocket(tabs.find(x => x.type === 'page').webSocketDebuggerUrl);
    await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve);ws.addEventListener('error',reject);});
    let id=0;const pending=new Map();
    ws.addEventListener('message', e=>{const m=JSON.parse(e.data),p=pending.get(m.id);if(p){pending.delete(m.id);m.error?p.reject(new Error('CDP failed')):p.resolve(m.result);}});
    function call(method,params={}) {return new Promise((resolve,reject)=>{const n=++id;pending.set(n,{resolve,reject});ws.send(JSON.stringify({id:n,method,params}));});}
    async function evaluate(expression) {const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw new Error('Browser expression failed');return r.result.value;}
    await call('Page.enable');
    await call('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
    await call('Page.navigate',{url:'http://127.0.0.1:18081/app'});
    await until(()=>evaluate('document.readyState==="complete" && document.title.includes("ModelDock")'));
    const switchLanguage = lang => evaluate('document.getElementById("language").value='+JSON.stringify(lang)+';document.getElementById("language").dispatchEvent(new Event("change"));true');
    await switchLanguage('en');
    if(!await evaluate('staticText.every(([el,key])=>Object.hasOwn(ko,key)) && staticAttrs.every(([el,attr,key])=>Object.hasOwn(ko,key))'))throw new Error('Missing static translations');
    const localKeys=JSON.parse(fs.readFileSync(path.join(runtime,'keys.json'),'utf8'));
    await evaluate('document.querySelector("[data-page=access]").click();document.getElementById("management-key").value='+JSON.stringify(localKeys.management)+';document.getElementById("inference-key").value='+JSON.stringify(localKeys.inference)+';document.getElementById("access-form").requestSubmit();true');
    await until(()=>evaluate('document.getElementById("connection-text").textContent==="Server connected" && document.getElementById("overview-models").querySelectorAll("tbody tr").length>0'));
    await evaluate('document.querySelector("[data-page=models]").click();true');
    const check=await evaluate('({title:document.title,nav:[...document.querySelectorAll("[data-page]")].map(x=>x.textContent.trim()),models:[...document.querySelectorAll("#model-table tbody tr strong")].map(x=>x.textContent),background:getComputedStyle(document.documentElement).backgroundColor})');
    console.log(JSON.stringify(check));
    if(check.nav.length!==4||check.background!=='rgb(255, 255, 255)'||!check.models.length)throw new Error('Unexpected console UI');
    await evaluate('document.getElementById("open-add").click();true');
    if(!await evaluate('document.getElementById("add-dialog").open'))throw new Error('Add dialog did not open');
    await evaluate('document.getElementById("close-add").click();true');
    await switchLanguage('ko');
    const korean=await evaluate('({lang:document.documentElement.lang,nav:[...document.querySelectorAll("[data-page]")].map(x=>x.textContent.trim()),modelIds:[...document.querySelectorAll("#model-table tbody tr strong")].map(x=>x.textContent),headers:[...document.querySelectorAll("#model-table th")].map(x=>x.textContent),connected:document.getElementById("connection-text").textContent,notice:document.getElementById("notice").textContent})');
    if(korean.lang!=='ko'||korean.nav.join('|')!=='개요|모델|추론 테스트|API 및 인증'||korean.modelIds.join('|')!==check.models.join('|')||korean.headers.join('|')!=='모델|기능|백엔드|상태|작업'||korean.connected!=='서버 연결됨'||korean.notice!=='ModelDock에 연결되었습니다.')throw new Error('Korean console state mismatch');
    await evaluate('document.getElementById("open-add").click();true');
    if(!await evaluate('document.querySelector("#add-dialog h2").textContent==="모델 등록"'))throw new Error('Korean registration dialog mismatch');
    await evaluate('document.getElementById("close-add").click();document.querySelector("[data-page=playground]").click();document.getElementById("test-input").value="Keep my prompt unchanged";output("Keep my result unchanged",true,"0.12");true');
    if(check.models.includes('qwen3.8')){
      const hasVision=await evaluate('document.getElementById("test-model").value="qwen3.8";updateTask();[...document.getElementById("test-task").options].some(o=>o.value==="vision")');
      if(!hasVision)throw new Error('Qwen3.8 image analysis task unavailable');
      await evaluate('document.getElementById("test-task").value="vision";taskFields();true');
      if(!await evaluate('!document.getElementById("file-label").hidden'))throw new Error('Qwen3.8 image file input unavailable');
    }
    const modelAndTask=await evaluate('[document.getElementById("test-model").value,document.getElementById("test-task").value]');
    await switchLanguage('en');
    if(!await evaluate('document.getElementById("test-input").value==="Keep my prompt unchanged" && document.getElementById("test-output").textContent==="Keep my result unchanged\\n\\n0.12 s elapsed"'))throw new Error('English switch changed request or response');
    await switchLanguage('ko');
    if(!await evaluate('document.getElementById("test-output").textContent==="Keep my result unchanged\\n\\n소요 시간: 0.12초" && JSON.stringify([document.getElementById("test-model").value,document.getElementById("test-task").value])==='+JSON.stringify(JSON.stringify(modelAndTask))))throw new Error('Korean switch changed selection or response');
    await evaluate('notice("Invalid API key","error");document.querySelector("[data-page=access]").click();true');
    if(!await evaluate('document.getElementById("notice").textContent==="유효하지 않은 API 키입니다." && document.querySelector("#access h1").textContent==="API 및 인증"'))throw new Error('Korean access/error translation mismatch');
    await switchLanguage('en');
    if(!await evaluate('document.getElementById("notice").textContent==="Invalid API key"'))throw new Error('English error translation mismatch');
    await switchLanguage('ko');
    await evaluate('notice("");document.querySelector("[data-page=models]").click();true');
    const screenshot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    fs.writeFileSync(path.join(runtime,'modeldock-preview-ko.png'),Buffer.from(screenshot.data,'base64'));
    await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
    await evaluate('document.querySelector("[data-page=overview]").click();true');
    if(!await evaluate('document.documentElement.scrollWidth<=window.innerWidth'))throw new Error('Korean mobile viewport overflows');
    await call('Page.reload');
    await until(()=>evaluate('document.readyState==="complete" && document.documentElement.lang==="ko" && document.getElementById("language").value==="ko"'));
    if(!await evaluate('localStorage.length===1 && localStorage.getItem("modeldock.language")==="ko" && document.getElementById("connection-text").textContent==="연결되지 않음"'))throw new Error('Language persistence or credential isolation mismatch');
    console.log('Korean/English UI, model selection, output, error localization, mobile layout, and language persistence verified.');
    console.log('Saved runtime/modeldock-preview-ko.png');
  } finally {
    if(ws)ws.close();
    chrome.kill();
    await Promise.race([once(chrome,'exit'),sleep(1500)]);
    try {fs.rmSync(profile,{recursive:true,force:true,maxRetries:3,retryDelay:200});}catch{}
  }
})().catch(e=>{console.error(e.message);process.exitCode=1;});
