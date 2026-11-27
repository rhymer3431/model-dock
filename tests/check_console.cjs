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
    const screenshot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    fs.writeFileSync(path.join(runtime,'modeldock-preview.png'),Buffer.from(screenshot.data,'base64'));
    console.log('Saved runtime/modeldock-preview.png');
  } finally {
    if(ws)ws.close();
    chrome.kill();
    await Promise.race([once(chrome,'exit'),sleep(1500)]);
    try {fs.rmSync(profile,{recursive:true,force:true,maxRetries:3,retryDelay:200});}catch{}
  }
})().catch(e=>{console.error(e.message);process.exitCode=1;});
