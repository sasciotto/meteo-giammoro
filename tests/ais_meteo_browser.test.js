/* End-to-end meteo + AIS comparison rendering; runs in GitHub CI via Node. */
'use strict';
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'..','ais_meteo_ui.js'),'utf8');
const now=Date.now();
const at=new Date(now-15*60000).toISOString();
const hour=new Date(Math.floor((now-15*60000)/3600000)*3600000).toISOString();
const issue=new Date(now-20*60000).toISOString();
const marineIssue=new Date(now-45*60000).toISOString();
const data={
  tools_meteogram:{available:true,is_previous_forecast:false,
    generated_at:new Date(now-60000).toISOString(),
    hours:[{time:new Date(Math.floor(now/3600000)*3600000).toISOString(),
      wind_kmh:12,gust_kmh:22,wind_direction:330}]},
  tools_marine:{status:'ok',retrieved_at:marineIssue,
    hours:[{time:new Date(Math.floor(now/3600000)*3600000).toISOString(),
      wave_height:0.9,wave_period:4.7,wave_direction:270}]},
  tools_ais:{status:'ok',retrieved_at:new Date(now-60000).toISOString(),recent_count:24}
};
const archive={schema_version:'1.0',records:[
  {at,status:'ok',count:24,weather:{
    wind:{issued_at:issue,valid_at:hour,speed_kmh:12,gust_kmh:22,models:4},
    sea:{issued_at:marineIssue,valid_at:hour,wave_height_m:0.9,wave_period_s:4.7}
  }}
]};
function test(archiveValue,context=data,period='24h'){
  const node={innerHTML:''},style={exists:false};
  const sandbox={Date,window:{},document:{
    getElementById(id){
      if(id==='toolsAisMeteoResult')return node;
      if(id==='aisMeteoStyles')return style.exists?style:null;
      return null;
    },
    createElement(){return {id:null,textContent:''};},
    head:{appendChild(el){if(el.id==='aisMeteoStyles')style.exists=true;}}
  }};
  vm.runInNewContext(src,sandbox,{filename:'ais_meteo_ui.js'});
  sandbox.window.renderAisMeteoPanel(archiveValue,context,null,period);
  return node.innerHTML;
}
const html=test(archive);
assert.match(html,/Situazione meteo-marittima/);
assert.match(html,/AIS · vento e raffiche previste/);
assert.match(html,/AIS · altezza onde prevista/);
assert.match(html,/AIS · periodo onde previsto/);
assert.match(html,/Campioni accoppiati nel periodo: 1/);
assert.match(html,/Campioni AIS con previsione associata/);
assert.match(html,/24/);
assert.match(html,/0,9/);
assert.match(html,/4,7/);
assert.match(html,/<svg /);
assert.match(html,/non dimostra relazioni di causa-effetto/);
for(const period of ['7d','30d']){
  const out=test(archive,data,period);
  assert.match(out,/Barre superiori/);
  assert.match(out,/media giornaliera/);
}
const noWeather=test({schema_version:'1.0',records:[{at,status:'ok',count:24}]});
assert.match(noWeather,/Non ci sono ancora campioni AIS con previsioni meteo associate/);
const failed=test({schema_version:'1.0',records:[{at,status:'unavailable',count:null,weather:archive.records[0].weather}]});
assert.match(failed,/Non ci sono ancora campioni AIS con previsioni meteo associate/);
const staleData={...data,tools_marine:{...data.tools_marine,status:'stale'}};
const staleHtml=test(archive,staleData);
assert.match(staleHtml,/Onde previste · Golfo<\/small><strong>—<\/strong>/);
const futureIssue=new Date(now+20*60000).toISOString();
const future=test({schema_version:'1.0',records:[{...archive.records[0],
  weather:{wind:{...archive.records[0].weather.wind,issued_at:futureIssue}}}]});
assert.match(future,/Non ci sono ancora campioni AIS con previsioni meteo associate/);
console.log('AIS meteo UI: current bulletin, 24h/7d/30d paired charts, provenance and missing-data checks passed');
