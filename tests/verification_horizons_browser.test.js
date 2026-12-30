const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const downloads = [], blobs = new Map(), revoked = [];
function element(tag) {
  return {tag, style:{}, children:[], appendChild(child){this.children.push(child);},
    addEventListener(name, fn){this[name] = fn;},
    ...(tag === 'a' ? {click(){downloads.push({name:this.download, body:blobs.get(this.href)});}} : {})};
}
const metrics = element('div');
Object.defineProperty(metrics, 'innerHTML', {get(){return this.html || '';},set(value){this.html=value;this.children=[];}});
const document = {getElementById: id => id === 'verificationMetrics' ? metrics : null, createElement:element};
class TestBlob {constructor(parts, options){this.text=parts.join('');this.type=options.type;}}
let nextUrl=0;
const URL = {createObjectURL(blob){const url='blob:test/'+(++nextUrl);blobs.set(url,blob);return url;},revokeObjectURL(url){revoked.push(url);}};
let renderCount = 0;
const window = {renderForecastDashboard: () => { renderCount += 1; }};
vm.runInNewContext(fs.readFileSync('verification_history_ui.js', 'utf8'), {window, document, Blob:TestBlob, URL, setTimeout:fn=>fn()});
const data = {verification: {summary: {
  metric_version: 'local-event-v2',
  total_results: 300, evaluable_results: 242,
  cumulative_by_horizon: {
    '30': {samples: 100, event_samples: 20, true_positive: 10, false_positive: 5, false_negative: 10,
           event_detection_percent: 50, precision_percent: 66.7, false_alarm_ratio_percent: 33.3, csi_percent: 40},
    '60': {samples: 50, event_samples: 0, true_positive: 0, false_positive: 0, false_negative: 0,
           event_detection_percent: null, precision_percent: null, false_alarm_ratio_percent: null, csi_percent: null},
  },
}}};
window.renderForecastDashboard(data);
assert.equal(renderCount, 1);
const cards = [...metrics.innerHTML.matchAll(/<article class="metric">([\s\S]*?)<\/article>/g)].map(m => m[1]);
assert.equal(cards.length, 3);
assert.match(metrics.innerHTML, /80,7 %/);
assert.match(metrics.innerHTML, /242\/300 valutabili · 58 non valutabili/);
assert.match(cards[0], /\+30 min/);
assert.match(cards[0], /20 campioni evento \/ 100 verifiche/);
assert.match(cards[0], /50,0 %/);
assert.match(cards[0], /66,7 %/);
assert.match(cards[0], /33,3 %/);
assert.match(cards[0], /40,0 %/);
assert.match(cards[0], /TP 10 · FP 5 · FN 10/);
assert.match(cards[1], /\+60 min/);
assert.match(cards[1], /Nessun campione positivo/);
assert.doesNotMatch(cards[1], /0,0 %/);
assert.match(cards[1], /TP 0 · FP 0 · FN 0/);
assert.match(cards[2], /\+120 min/);
assert.match(cards[2], /— campioni evento \/ — verifiche/);
assert.doesNotMatch(cards[2], /Nessun campione positivo|0,0 %/);
console.log('Verification horizon cards: explicit metrics, sample counts, missing values and zero passed');

const buttons = metrics.children[0].children;
assert.equal(buttons.length,2);
buttons[0].click(); buttons[1].click();
assert.equal(downloads[0].name,'meteogiammoro-verifica-v2.csv');
assert.equal(downloads[0].body.type,'text/csv;charset=utf-8');
const csv = downloads[0].body.text.split('\r\n');
assert.equal(csv.length,4);
assert.equal(csv[1],'30,100,20,10,5,10,50,66.7,33.3,40');
assert.equal(csv[2],'60,50,0,0,0,0,,,,');
assert.equal(csv[3],'120,,,,,,,,,');
assert.equal(downloads[1].name,'meteogiammoro-verifica-v2.json');
const json=JSON.parse(downloads[1].body.text);
assert.equal(json.metric_version,'local-event-v2');
assert.equal(json.rows[1].true_positive,0);
assert.equal(json.rows[2].samples,null);
assert.equal(revoked.length,2);
window.renderForecastDashboard(data);
assert.equal(metrics.children.length,1);
console.log('Export CSV/JSON: content, missing values, zero and repeated rendering passed');

window.renderForecastDashboard({verification:{summary:{metric_version:'local-event-v2',total_results:0,evaluable_results:0}}});
assert.match(metrics.innerHTML, /Copertura non disponibile/);
