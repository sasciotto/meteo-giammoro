// Execute the real browser renderer with a deterministic clock and a minimal DOM.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('forecast_dashboard.js', 'utf8');
const check = '2026-12-17T13:17:00+01:00';
let now = Date.parse(check);
class FixedDate extends Date {
  static now() { return now; }
}
const cards = {innerHTML: ''};
const details = {innerHTML: '', querySelector: () => null};
const elements = {
  weatherMain: {closest: () => ({})},
  homeStationsOverview: cards,
  forecastDashboardStyles: {},
  forecastDetail: details,
};
let refresh;
let visibility;
const document = {
  hidden: false,
  getElementById: id => elements[id] || null,
  addEventListener: (name, callback) => {
    if (name === 'visibilitychange') visibility = callback;
  },
};
const window = {
  setInterval: (callback, interval) => {
    assert.equal(interval, 60_000);
    refresh = callback;
  },
};
vm.runInNewContext(source, {Date: FixedDate, document, window});
const data = {
  meta: {last_check_iso: check},
  stations: [
    {name: 'MeteoGiammoro', source_quality: 'primary', status: 'test'},
    {name: 'Supporto', status: 'online', temperature: 16.7, updated: '13:09 · 8 min fa'},
    {name: 'Esclusa', status: 'online', temperature: 16.7, excluded_from_analysis: true, updated: '13:15 · 2 min fa'},
    {name: 'Senza orario', status: 'online', temperature: 16.7, updated: '—'},
    {name: 'Offline', status: 'offline', temperature: 16.7, updated: '13:16 · 1 min fa'},
  ],
};
window.renderForecastDashboard(data);
assert.match(cards.innerHTML, /1 stazione con osservazione recente/);
assert.match(cards.innerHTML, /Osservazione recente · 13:09 · circa 8 min fa/);
assert.match(cards.innerHTML, /Misura esclusa · 13:15/);
assert.match(cards.innerHTML, /Stazione non disponibile · 13:16/);
assert.match(cards.innerHTML, /Orario non verificabile/);

now += 9 * 60_000;
refresh();
assert.match(cards.innerHTML, /0 stazioni con osservazione recente/);
assert.match(cards.innerHTML, /Osservazione in ritardo · 13:09 · circa 17 min fa/);
assert.doesNotMatch(cards.innerHTML, /13:09 · circa 8 min fa/);

now += 17 * 60_000;
document.hidden = true;
refresh();
assert.match(cards.innerHTML, /circa 17 min fa/);
document.hidden = false;
visibility();
assert.match(cards.innerHTML, /Aggiornamento generale non recente · 13:09 · circa 34 min fa/);
assert.doesNotMatch(cards.innerHTML, /16,7 °C/);
assert.equal(data.stations[1].updated, '13:09 · 8 min fa');

// Midnight rollover uses time at collection and the current elapsed cycle.
now = Date.parse('2026-12-18T00:02:00+01:00');
window.renderForecastDashboard({
  meta: {last_check_iso: '2026-12-18T00:01:00+01:00'},
  stations: [{name: 'Notte', status: 'online', temperature: 10, updated: '23:59 · 2 min fa'}],
});
assert.match(cards.innerHTML, /Osservazione recente · 23:59 · circa 3 min fa/);
console.log('Station freshness clock, stale cycle, excluded/offline and midnight passed');
