/* Browser-facing AIS history tests with a simulated DOM and no network. */
'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '..', 'ais_history_ui.js'), 'utf8');

async function run(records, schema = '1.0') {
  const panel={innerHTML:''};
  const select={onchange:null,addEventListener(_,callback){this.onchange=callback;}};
  const styles={};
  let requests=0;
  const context={
    Date,console,
    window:{},
    document:{
      getElementById(id){
        if(id==='toolsAisHistoryResult')return panel;
        if(id==='aisHistoryStyles')return styles.exists?styles:null;
        if(id==='aisHistoryPeriod')return select;
        return null;
      },
      createElement(tag){return {id:null,tag,textContent:''};},
      head:{appendChild(el){if(el.id==='aisHistoryStyles')styles.exists=true;}}
    },
    fetch:async ()=>{requests++;return {ok:true,json:async()=>({schema_version:schema,records})};}
  };
  vm.runInNewContext(source,context,{filename:'ais_history_ui.js'});
  context.window.renderAisHistoryPanel({});
  await new Promise(resolve=>setImmediate(resolve));
  return {panel,select,requests};
}

function record(minutesAgo,status,count){
  return {at:new Date(Date.now()-minutesAgo*60000).toISOString(),
    status,count};
}

async function main(){
  const initial=await run([]);
  assert.match(initial.panel.innerHTML,/Nessun campione AIS raccolto/);
  assert.match(initial.panel.innerHTML,/24 ore/);
  assert.match(initial.panel.innerHTML,/7 giorni/);
  assert.match(initial.panel.innerHTML,/30 giorni/);

  const data=await run([
    record(90,'ok',16),record(45,'ok',24),record(30,'unavailable',null),
    record(15,'no_recent_positions',null)
  ]);
  assert.match(data.panel.innerHTML,/Media navi per lettura/);
  assert.match(data.panel.innerHTML,/Picco per lettura/);
  assert.match(data.panel.innerHTML,/Campioni verificati/);
  assert.match(data.panel.innerHTML,/Acquisizioni valide/);
  assert.match(data.panel.innerHTML,/4.*tentativi|Tentativi nel periodo: 4/);
  assert.match(data.panel.innerHTML,/non transiti/);
  assert.match(data.panel.innerHTML,/<svg /);
  assert.match(data.panel.innerHTML,/24/);
  assert.match(data.panel.innerHTML,/Intervalli senza acquisizioni non sono riempiti con zeri/);
  data.select.onchange({target:{value:'7d'}});
  assert.match(data.panel.innerHTML,/Media per lettura/);
  assert.match(data.panel.innerHTML,/Picco giornaliero rilevato/);
  data.select.onchange({target:{value:'30d'}});
  assert.match(data.panel.innerHTML,/Picco giornaliero rilevato/);
  assert.equal(data.requests,1,'Period switch must reuse the fetched dataset');
  const missing=await run([record(5,'unavailable',null),record(30,'no_recent_positions',null)]);
  assert.match(missing.panel.innerHTML,/Campioni verificati/);
  assert.doesNotMatch(missing.panel.innerHTML,/Conteggio medio per lettura: 0/);
  const old=await run([record(35*24*60,'ok',55)]);
  assert.match(old.panel.innerHTML,/Nessun campione AIS raccolto/);
  console.log('AIS history UI: 24h, 7d, 30d render; missing data not zero; no refetch');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
