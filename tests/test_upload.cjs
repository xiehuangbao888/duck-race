// Exercise the actual upload function, including the browser Headers constraint.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../static/app.js'), 'utf8');
const elements = {
  'model-file': {files: []}, contract: {checked: true},
  'model-status': {}, builtin: {}, ready: {}
};
let sent;
const context = vm.createContext({
  identity: {id: 'test'}, $: id => elements[id],
  api: async (route, body, headers) => {sent = new Headers(headers)},
  fetchGeometry: async () => {}, toast: () => {}
});
vm.runInContext(source.slice(source.indexOf('async function loadModel('), source.indexOf("$('builtin').onclick")), context);
(async () => {
  for (const name of ['plus30_block4.onnx', '加速鸭🦆 +30%.onnx']) {
    elements['model-file'].files = [{name, size: 100, arrayBuffer: async () => new ArrayBuffer(100)}];
    await context.loadModel(false);
    assert.equal(decodeURIComponent(sent.get('X-Model-Name-Encoded')), '自训 / '+name);
    assert.equal(sent.get('X-Policy-Contract'), 'microduck-61-v1');
  }
  console.log('Upload headers passed: ASCII and Chinese/emoji/percent filenames.');
})().catch(error => {console.error(error); process.exitCode = 1});
