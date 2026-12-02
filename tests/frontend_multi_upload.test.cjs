const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname, '../frontend/index.html'), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function setup() {
  const nodes = new Map();
  const alerts = [];
  const downloads = [];
  function node(tag) {
    return {tag, children: [], value: '', disabled: false, files: [], textContent: '',
      appendChild(child) {this.children.push(child);},
      replaceChildren() {this.children = [];},
      click() {if (tag === 'a') downloads.push({name: this.download, href: this.href});},
      remove() {},
      scrollIntoView(options) {this.scrollCalls = (this.scrollCalls || 0) + 1; this.scrollOptions = options;},
    };
  }
  for (const match of html.matchAll(/id="([^"]+)"/g)) nodes.set(match[1], node('div'));
  const context = {
    location: {protocol: 'http:', origin: 'http://localhost:8000'},
    document: {body: node('body'), createElement: node, getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, node('div'));
      return nodes.get(id);
    }},
    alert: message => alerts.push(message), renderCharts() {}, setTimeout() {},
    URL: class extends URL {static createObjectURL() {return 'blob:pdf';} static revokeObjectURL() {}},
    fetch: async (url, options) => {
      const body = JSON.parse(options.body);
      if (body.filename === 'mal.csv') return {ok: false, json: async () => ({detail: 'Archivo vacío'})};
      return {ok: true, json: async () => ({filename: body.filename, rows: [{producto: body.content}], metrics: {total_registros: 1}, inferred_columns: {product:'producto'}, charts: []})};
    },
  };
  vm.createContext(context);
  vm.runInContext(script, context);
  return {context, nodes, alerts, downloads, run: code => vm.runInContext(code, context)};
}
const file = (name, content = name) => ({name, text: async () => content});

test('loads multiple files, preserves each report and appends later uploads', async () => {
  const app = setup();
  app.nodes.get('fileInput').files = [file('ventas.csv'), file('inventario.csv')];
  await app.nodes.get('loadBtn').onclick();
  assert.equal(app.run('state.datasets.length'), 2);
  assert.equal(app.nodes.get('datasetSelect').children.length, 2);
  assert.equal(app.nodes.get('datasetToolbar').hidden, false);
  app.nodes.get('analysisOutput').value = 'Reporte de ventas';
  app.run('selectDataset(1)');
  assert.match(app.nodes.get('analysisOutput').value, /inventario.csv/);
  app.run('selectDataset(0)');
  assert.equal(app.nodes.get('analysisOutput').value, 'Reporte de ventas');
  app.nodes.get('fileInput').files = [file('gastos.csv')];
  await app.nodes.get('loadBtn').onclick();
  assert.equal(app.run('state.datasets.length'), 3);
  assert.equal(app.run('state.activeDataset.filename'), 'gastos.csv');
  assert.equal(app.nodes.get('fileInput').disabled, false);
});

test('a failed file does not prevent valid files loading or discard existing data', async () => {
  const app = setup();
  app.nodes.get('fileInput').files = [file('mal.csv'), file('bueno.csv')];
  await app.nodes.get('loadBtn').onclick();
  assert.equal(app.run('state.datasets.length'), 1);
  assert.match(app.nodes.get('uploadStatus').textContent, /mal.csv: Archivo vacío/);
  app.nodes.get('fileInput').files = [file('mal.csv')];
  await app.nodes.get('loadBtn').onclick();
  assert.equal(app.run('state.activeDataset.filename'), 'bueno.csv');
  assert.equal(app.nodes.get('loadBtn').disabled, false);
});

test('an analysis completing after switching files stays with its original file', async () => {
  const app = setup();
  app.nodes.get('fileInput').files = [file('a.csv'), file('b.csv')];
  await app.nodes.get('loadBtn').onclick();
  let finish;
  app.context.fetch = () => new Promise(resolve => {finish = resolve;});
  const request = app.nodes.get('analyzeBtn').onclick();
  assert.equal(app.nodes.get('reportSection').scrollCalls, 1);
  assert.equal(app.nodes.get('reportSection').scrollOptions.behavior, 'smooth');
  assert.match(app.nodes.get('analysisStatus').textContent, /Analizando a.csv/);
  app.run('selectDataset(1)');
  finish({ok: true, json: async () => ({analysis:'Análisis de A'})});
  await request;
  assert.match(app.nodes.get('analysisOutput').value, /b.csv/);
  app.run('selectDataset(0)');
  assert.equal(app.nodes.get('analysisOutput').value, 'Análisis de A');
});

test('separate picker selections accumulate before loading instead of replacing earlier files', async () => {
  const app = setup();
  const input = app.nodes.get('fileInput');
  input.files = [file('a.csv'), file('b.csv')];
  input.onchange({target: input});
  input.files = [file('c.csv')];
  input.onchange({target: input});
  input.files = [];
  assert.equal(app.nodes.get('uploadList').children.length, 3);
  await app.nodes.get('loadBtn').onclick();
  assert.equal(app.run('state.datasets.length'), 3);
  assert.equal(app.run('state.datasets.map(d => d.filename).join(",")'), 'a.csv,b.csv,c.csv');
  assert.equal(app.run('state.uploads.filter(u => u.status === "loaded").length'), 3);
  assert.equal(app.nodes.get('uploadList').children.length, 3);
});

test('all six sample files remain visible and each opens its own data', async () => {
  const app = setup();
  const names = fs.readdirSync(path.join(__dirname, '../frontend/ejemplos')).filter(name => name.endsWith('.csv'));
  app.nodes.get('fileInput').files = names.map(name => file(name));
  await app.nodes.get('loadBtn').onclick();
  assert.equal(app.run('state.datasets.length'), 6);
  for (let i = 1; i < names.length; i++) {
    app.nodes.get('uploadList').children[i].children[1].onclick();
    assert.equal(app.run('state.activeDataset.filename'), names[i]);
    assert.match(app.nodes.get('activeFileLabel').textContent, new RegExp(names[i]));
  }
});

test('a chart rendering error cannot mark a valid upload as failed or duplicate it on retry', async () => {
  const app = setup();
  app.context.renderCharts = () => {throw new Error('SVG no disponible');};
  app.nodes.get('fileInput').files = [file('a.csv'), file('b.csv')];
  await app.nodes.get('loadBtn').onclick();
  assert.equal(app.run('state.datasets.length'), 2);
  assert.equal(app.run('state.uploads.filter(u => u.status === "error").length'), 0);
  assert.match(app.nodes.get('chartStatus').textContent, /archivo está cargado/);
  app.nodes.get('fileInput').files = [];
  await app.nodes.get('loadBtn').onclick();
  assert.equal(app.run('state.datasets.length'), 2);
});

test('PDF captures the active file and downloads directly even after selection changes', async () => {
  const app = setup();
  app.nodes.get('fileInput').files = [file('a.csv'), file('b.csv')];
  await app.nodes.get('loadBtn').onclick();
  let finish;
  let submitted;
  app.nodes.get('analysisOutput').value = 'El análisis actual, sin regenerar';
  app.context.fetch = (url, options) => {
    if (options && options.method === 'POST') {
      submitted = JSON.parse(options.body);
      return new Promise(resolve => {finish = resolve;});
    }
    return Promise.resolve({ok: true, blob: async () => ({type: 'application/pdf'})});
  };
  const request = app.nodes.get('pdfBtn').onclick();
  app.run('selectDataset(1)');
  finish({ok: true, json: async () => ({download_url:'/api/download-pdf?file=report.pdf'})});
  await request;
  assert.equal(submitted.reports[0].rows[0].producto, 'a.csv');
  assert.equal(submitted.reports[0].analysis, 'El análisis actual, sin regenerar');
  assert.equal(submitted.report_text, 'El análisis actual, sin regenerar');
  assert.equal(app.downloads[0].name, 'analisis_a.pdf');
  assert.equal(app.downloads[0].href, 'blob:pdf');
  assert.equal(app.nodes.get('pdfBtn').disabled, false);
});

test('complete PDF includes every existing report from the bottom button without analyzing again', async () => {
  const app = setup();
  app.nodes.get('fileInput').files = [file('a.csv'), file('b.csv')];
  await app.nodes.get('loadBtn').onclick();
  app.run(`state.datasets[0].analysis = 'REPORT_ALPHA'; state.datasets[0].analysisGenerated = true;
    state.datasets[1].analysis = 'REPORT_BETA'; state.datasets[1].analysisGenerated = true; renderReport();`);
  const requests = [];
  app.context.fetch = async (url, options) => {
    if (options && options.method === 'POST') {
      requests.push({url, body:JSON.parse(options.body)});
      return {ok: true, json: async () => ({download_url:'/api/download-pdf?file=unique.pdf'})};
    }
    return {ok: true, blob: async () => ({type:'application/pdf'})};
  };
  await app.nodes.get('pdfAllBottomBtn').onclick();
  assert.equal(requests.length, 1);
  assert.match(requests[0].url, /export-pdf$/);
  assert.equal(requests[0].body.reports.length, 2);
  assert.match(requests[0].body.report_text, /REPORT_ALPHA/);
  assert.match(requests[0].body.report_text, /REPORT_BETA/);
  assert.equal(app.downloads[0].name, 'analisis_completo.pdf');
  assert.match(app.nodes.get('exportStatusBottom').textContent, /Descarga iniciada/);
});

test('current PDF follows the all-reports tab and both export button pairs are locked during analysis', async () => {
  const app = setup();
  app.nodes.get('fileInput').files = [file('a.csv'), file('b.csv')];
  await app.nodes.get('loadBtn').onclick();
  let finish;
  app.context.fetch = () => new Promise(resolve => {finish = resolve;});
  const analysis = app.nodes.get('analyzeBtn').onclick();
  for (const id of ['pdfBtn','pdfBottomBtn','pdfAllBtn','pdfAllBottomBtn']) assert.equal(app.nodes.get(id).disabled, true);
  finish({ok:true, json:async () => ({analysis:'Resultado actual'})});
  await analysis;
  app.nodes.get('reportAllBtn').onclick();
  const visible = app.nodes.get('analysisOutput').value;
  let payload;
  app.context.fetch = async (url, options) => {
    if (options && options.method === 'POST') {
      payload = JSON.parse(options.body);
      return {ok:true, json:async () => ({download_url:'/api/download-pdf?file=all.pdf'})};
    }
    return {ok:true, blob:async () => ({type:'application/pdf'})};
  };
  await app.nodes.get('pdfBottomBtn').onclick();
  assert.equal(payload.reports.length, 2);
  assert.equal(payload.report_text, visible);
  assert.equal(payload.reports[1].status, 'Sin análisis generado');
});

test('carousel controls keep the summary, chart label and active dataset synchronized', async () => {
  const app = setup();
  app.nodes.get('fileInput').files = [file('clientes.csv'), file('ventas.csv')];
  await app.nodes.get('loadBtn').onclick();
  app.run(`state.datasets[0].metrics.summary = [{label:'Compras mensuales (total)', value:118, format:'number'}];
    state.datasets[1].metrics.summary = [{label:'Ventas', value:500, format:'money'}]; selectDataset(0);`);
  assert.equal(app.nodes.get('metrics').children[0].children[0].textContent, 'Compras mensuales (total)');
  assert.equal(app.nodes.get('metrics').children[0].children[1].textContent, '118');
  app.nodes.get('nextDatasetBtn').onclick();
  assert.equal(app.nodes.get('chartFileLabel').textContent, 'ventas.csv');
  assert.equal(app.nodes.get('metrics').children[0].children[1].textContent, '$500');
  app.nodes.get('nextChartDatasetBtn').onclick();
  assert.equal(app.run('state.activeDataset.filename'), 'clientes.csv');
  assert.match(app.nodes.get('carouselPosition').textContent, /1 de 2/);
});

test('all summaries and charts render separate containers for every file and return to carousel', async () => {
  const app = setup();
  app.nodes.get('fileInput').files = [file('a.csv'), file('b.csv'), file('c.csv')];
  await app.nodes.get('loadBtn').onclick();
  const targets = [];
  app.context.renderCharts = (charts, count, target, status) => {targets.push(target);};
  app.nodes.get('allSummariesBtn').onclick();
  assert.equal(app.nodes.get('allView').hidden, false);
  assert.equal(app.nodes.get('summaryCard').hidden, true);
  assert.equal(app.nodes.get('allSummaryContent').children.length, 3);
  assert.equal(app.nodes.get('allChartContent').children.length, 3);
  assert.equal(new Set(targets).size, 3);
  assert.match(app.nodes.get('allSummaryContent').children[2].children[0].textContent, /c.csv/);
  app.nodes.get('allChartsBtn').onclick();
  assert.equal(app.nodes.get('allCharts').scrollCalls, 1);
  app.nodes.get('carouselBtn').onclick();
  assert.equal(app.nodes.get('allView').hidden, true);
  assert.equal(app.nodes.get('summaryCard').hidden, false);
});

test('analyze all runs once per file, continues past failures and preserves separate reports', async () => {
  const app = setup();
  app.nodes.get('fileInput').files = [file('a.csv'), file('b.csv'), file('c.csv')];
  await app.nodes.get('loadBtn').onclick();
  const sent = [];
  app.context.fetch = async (url, options) => {
    const name = JSON.parse(options.body).rows[0].producto;
    sent.push(name);
    return name === 'b.csv'
      ? {ok: false, json: async () => ({detail:'Error de prueba'})}
      : {ok: true, json: async () => ({analysis:`Reporte exclusivo de ${name}`})};
  };
  await app.nodes.get('analyzeAllBottomBtn').onclick();
  assert.deepEqual(sent, ['a.csv', 'b.csv', 'c.csv']);
  const report = app.nodes.get('analysisOutput').value;
  assert.match(report, /Reporte exclusivo de a.csv/);
  assert.match(report, /No se pudo analizar b.csv: Error de prueba/);
  assert.match(report, /Reporte exclusivo de c.csv/);
  assert.match(app.nodes.get('analysisStatus').textContent, /2 de 3 archivos analizados; 1 con error/);
  for (const id of ['analyzeBtn','analyzeAllBtn','analyzeCurrentBottomBtn','analyzeAllBottomBtn']) assert.equal(app.nodes.get(id).disabled, false);
  app.run('selectDataset(2)');
  assert.equal(app.nodes.get('analysisOutput').value, 'Reporte exclusivo de c.csv');
  assert.equal(app.nodes.get('reportSection').scrollCalls, 1);
});

test('bottom current-file button analyzes only the visible carousel file', async () => {
  const app = setup();
  app.nodes.get('fileInput').files = [file('a.csv'), file('b.csv')];
  await app.nodes.get('loadBtn').onclick();
  app.nodes.get('nextDatasetBtn').onclick();
  const sent = [];
  app.context.fetch = async (url, options) => {
    sent.push(JSON.parse(options.body).rows[0].producto);
    return {ok: true, json: async () => ({analysis:'Reporte de B'})};
  };
  await app.nodes.get('analyzeCurrentBottomBtn').onclick();
  assert.deepEqual(sent, ['b.csv']);
  assert.equal(app.nodes.get('analysisOutput').value, 'Reporte de B');
});
