// Local browser smoke check; no AI requests or third-party packages are needed.
const {spawn, execFileSync} = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');

async function main() {
  const root = path.resolve(__dirname, '..');
  const artifacts = fs.mkdtempSync(path.join(os.tmpdir(), 'dashboard-preview-'));
  const python = execFileSync('py', ['-c', 'import sys; print(sys.executable)'], {encoding:'utf8', windowsHide:true}).trim();
  const appEnv = {...process.env, AUTH_DB_PATH:path.join(artifacts, 'auth.sqlite3'), AUTH_COOKIE_SECURE:'false', AUTH_SESSION_HOURS:'8'};
  execFileSync(python, ['-c', "from backend.auth import AuthStore; from backend.config import AUTH_DB_PATH; AuthStore(AUTH_DB_PATH).create_user('browser-test@example.com', 'Browser-test-password-123!')"], {cwd:root, env:appEnv, windowsHide:true});
  const server = spawn(python, ['-m', 'uvicorn', 'backend.app:app', '--port', '8011', '--host', '127.0.0.1'], {cwd:root, env:appEnv, windowsHide:true, stdio:'ignore'});
  const browser = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--remote-debugging-port=9224', `--user-data-dir=${path.join(artifacts, 'profile')}`, 'about:blank',
  ], {windowsHide:true, stdio:'ignore'});
  let socket;
  let send;
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  async function poll(url) {
    for (let i = 0; i < 80; i++) {
      try {const res = await fetch(url); if(res.ok) return await res.json();} catch {}
      await pause(200);
    }
    throw new Error(`Service did not start: ${url}`);
  }
  try {
    await poll('http://127.0.0.1:8011/health');
    const targets = await poll('http://127.0.0.1:9224/json/list');
    socket = new WebSocket(targets.find(target => target.type === 'page').webSocketDebuggerUrl);
    await new Promise(resolve => socket.addEventListener('open', resolve, {once:true}));
    let id = 0;
    const pending = new Map();
    const errors = [];
    socket.addEventListener('message', event => {
      const data = JSON.parse(event.data);
      if (data.method === 'Runtime.exceptionThrown') errors.push(data.params.exceptionDetails.text);
      if (data.id && pending.has(data.id)) {
        const request = pending.get(data.id); pending.delete(data.id);
        data.error ? request.reject(new Error(JSON.stringify(data.error))) : request.resolve(data.result);
      }
    });
    send = (method, params = {}) => new Promise((resolve, reject) => {
      const requestId = ++id;
      pending.set(requestId, {resolve, reject});
      socket.send(JSON.stringify({id:requestId, method, params}));
    });
    async function evaluate(expression) {
      const response = await send('Runtime.evaluate', {expression, awaitPromise:true, returnByValue:true});
      if (response.exceptionDetails) throw new Error(JSON.stringify(response.exceptionDetails));
      return response.result.value;
    }
    await send('Runtime.enable');
    await send('Page.enable');
    await send('Emulation.setDeviceMetricsOverride', {width:1440, height:1000, deviceScaleFactor:1, mobile:false});
    await send('Page.navigate', {url:'http://127.0.0.1:8011'});
    for (let i = 0; i < 60; i++) {
      if (await evaluate("document.readyState === 'complete' && !!document.getElementById('loginForm')")) break;
      await pause(100);
    }
    assert.equal(await evaluate('location.pathname'), '/login');
    let loginShot = await send('Page.captureScreenshot', {format:'png'});
    fs.writeFileSync(path.join(artifacts, 'login.png'), Buffer.from(loginShot.data, 'base64'));
    await evaluate("document.getElementById('email').value = 'browser-test@example.com'; document.getElementById('password').value = 'Incorrect-password'; document.getElementById('loginForm').onsubmit({preventDefault(){}})");
    assert.match(await evaluate("document.getElementById('loginError').textContent"), /incorrectos/);
    await evaluate("document.getElementById('password').value = 'Browser-test-password-123!'; document.getElementById('loginBtn').click()");
    for (let i = 0; i < 60; i++) {
      try {if (await evaluate("document.readyState === 'complete' && typeof state !== 'undefined'")) break;} catch {}
      await pause(100);
    }
    const document = await send('DOM.getDocument');
    const input = await send('DOM.querySelector', {nodeId:document.root.nodeId, selector:'#fileInput'});
    const samples = path.join(root, 'frontend', 'ejemplos');
    await send('DOM.setFileInputFiles', {nodeId:input.nodeId, files:fs.readdirSync(samples).filter(name => name.endsWith('.csv')).map(name => path.join(samples,name))});
    const count = await evaluate("document.getElementById('loadBtn').onclick().then(() => state.datasets.length)");
    assert.equal(count, 6);
    await evaluate(`{
      const originalFetch = window.fetch.bind(window);
      window.fetch = (url, options) => String(url).endsWith('/api/analyze')
        ? Promise.resolve(new Response(JSON.stringify({analysis:'INFORME DE PRUEBA\\n\\nSe detectaron patrones relevantes. Revisar los indicadores de este archivo.'}), {headers:{'Content-Type':'application/json'}}))
        : originalFetch(url, options);
    }`);
    await evaluate("document.getElementById('analyzeAllBottomBtn').onclick()");
    assert.equal(await evaluate('state.datasets.filter(d => d.analysisGenerated).length'), 6);
    await evaluate("document.getElementById('reportSection').scrollIntoView({behavior:'instant'})");
    let shot = await send('Page.captureScreenshot', {format:'png'});
    fs.writeFileSync(path.join(artifacts, 'desktop-report.png'), Buffer.from(shot.data, 'base64'));
    await send('Browser.setDownloadBehavior', {behavior:'allow', downloadPath:artifacts});
    await evaluate("document.getElementById('pdfAllBottomBtn').onclick()");
    for(let i=0;i<60 && !fs.existsSync(path.join(artifacts,'analisis_completo.pdf'));i++) await pause(100);
    assert(fs.readFileSync(path.join(artifacts,'analisis_completo.pdf')).subarray(0,4).equals(Buffer.from('%PDF')));
    await evaluate("document.getElementById('allChartsBtn').onclick()");
    assert.equal(await evaluate("document.querySelectorAll('#allChartContent svg').length > 10"), true);
    assert.equal(await evaluate("Array.from(document.querySelectorAll('#allChartContent .chart-scroll')).every(el => el.scrollWidth <= el.clientWidth)"), true);
    await send('Emulation.setDeviceMetricsOverride', {width:390, height:844, deviceScaleFactor:1, mobile:true});
    await evaluate("document.getElementById('carouselBtn').onclick(); window.scrollTo({top:0,behavior:'instant'})");
    await pause(150);
    assert.equal(await evaluate('document.documentElement.scrollWidth <= window.innerWidth'), true);
    shot = await send('Page.captureScreenshot', {format:'png'});
    fs.writeFileSync(path.join(artifacts, 'mobile.png'), Buffer.from(shot.data, 'base64'));
    assert.equal(await evaluate("document.getElementById('accountEmail').textContent"), 'browser-test@example.com');
    await evaluate("document.getElementById('logoutBtn').click()");
    for (let i = 0; i < 60; i++) {
      try {if (await evaluate("location.pathname === '/login' && !!document.getElementById('loginForm')")) break;} catch {}
      await pause(100);
    }
    assert.equal(await evaluate("fetch('/api/auth/me').then(res => res.status)"), 401);
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({result:'PASS', checks:'login screen, wrong password, real login, six CSV uploads, full PDF download, mobile width, real logout, no JS errors', artifacts}));
  } finally {
    if(send) await send('Browser.close').catch(() => {});
    if(socket) socket.close();
    server.kill();
    browser.kill();
  }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
