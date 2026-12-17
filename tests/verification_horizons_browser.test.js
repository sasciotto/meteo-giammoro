const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const metrics = {innerHTML: ''};
const document = {getElementById: id => id === 'verificationMetrics' ? metrics : null};
let renderCount = 0;
const window = {renderForecastDashboard: () => { renderCount += 1; }};
vm.runInNewContext(fs.readFileSync('verification_history_ui.js', 'utf8'), {window, document});
const data = {verification: {summary: {
  metric_version: 'local-event-v2',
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
