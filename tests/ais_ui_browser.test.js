/* End-to-end browser data filter regression. Run: node tests/ais_ui_browser.test.js */
'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '..', 'ais_ui.js'), 'utf8');

function position(overrides = {}) {
  const now = new Date();
  return {
    type:'Feature',
    geometry:{type:'Point',coordinates:[15.30,38.25]},
    properties:{
      mmsi:'247123456',name:'NAVE TEST',source:'station:receiver',
      msg_type:'PositionReport',kind:'vessel',
      seen:now.toISOString(),type:60,sog:8.2,cog:143.1,
      ...overrides
    }
  };
}

async function renderWith(features) {
  const root = {innerHTML:''};
  const ctx = {
    Date, setTimeout, console,
    window:{setInterval(){}},
    document:{
      getElementById(id) { return id === 'toolsAisResult' ? root : null; },
      createElement() { return {}; },
      head:{appendChild(){}}
    },
    fetch: async () => ({ok:true,json:async () => ({type:'FeatureCollection',features})})
  };
  vm.runInNewContext(source,ctx,{filename:'ais_ui.js'});
  ctx.window.renderAisPanel({});
  await new Promise(resolve => setImmediate(resolve));
  return root.innerHTML;
}

async function main() {
  const html = await renderWith([position()]);
  assert.match(html, /NAVE TEST/, 'A valid numeric 9-digit MMSI must be displayed');
  assert.match(html, /247123456/, 'The MMSI must be in the table');
  assert.match(html, /Passeggeri \/ traghetto/);
  assert.doesNotMatch(html, /Nessuna posizione recente acquisita/);
  const aishub = await renderWith([position({source:'aishub'})]);
  assert.match(aishub, /Nessuna posizione recente acquisita/);
  assert.doesNotMatch(aishub, /NAVE TEST/);
  const stale = await renderWith([position({seen:new Date(Date.now()-40*60*1000).toISOString()})]);
  assert.match(stale, /Nessuna posizione recente acquisita/);
  const invalid = await renderWith([position({mmsi:'24712X456'})]);
  assert.doesNotMatch(invalid, /NAVE TEST/);
  console.log('AIS browser regression: valid MMSI visible; stale, other sources and invalid MMSI excluded');
}
main().catch(error => {console.error(error);process.exitCode=1;});
