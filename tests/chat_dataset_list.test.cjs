const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

test('chat merges saved and session copies while retaining changed data and saved identity', async () => {
  const saved = {id: 'saved-id', filename: 'ventas.csv', rows: [{ventas: 250, costo: 100}]};
  const context = {
    document: {getElementById: () => ({addEventListener() {}})},
    sessionStorage: {getItem: () => '[]'},
    fetch: async () => ({ok: true, json: async () => saved}),
  };
  vm.createContext(context);
  const script = fs.readFileSync(path.join(__dirname, '../frontend/chat.js'), 'utf8');
  vm.runInContext(script.replace(/loadDatasets\(\);\s*$/, ''), context);
  context.sessionFiles = [
    {filename: 'ventas.csv', rows: [{costo: 100, ventas: 250}]},
    {filename: 'ventas.csv', rows: [{ventas: 300}]},
    {filename: 'ventas.csv', rows: [{ventas: 300}]},
    {filename: 'otro.csv', rows: [{ventas: 250, costo: 100}]},
  ];
  context.savedFiles = [{id: saved.id, filename: saved.filename}];
  const result = await vm.runInContext('mergeChatDatasets(sessionFiles, savedFiles)', context);
  assert.equal(result.length, 3);
  assert.equal(result.filter(file => file.temporary).length, 2);
  const merged = result.find(file => file.id === saved.id);
  assert.equal(merged.inSession, true);
  assert.equal(merged.temporary, undefined);
});
