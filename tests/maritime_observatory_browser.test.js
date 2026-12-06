/* Browser regression: AIS belongs only to Maritime Observatory, not Tools. */
'use strict';
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'..','maritime_observatory_ui.js'),'utf8');
const auto=fs.readFileSync(path.join(__dirname,'..','auto_refresh_ui.js'),'utf8');

function element(id='',initialClass='') {
  const handlers={};
  let classes=new Set(initialClass.split(/\s+/).filter(Boolean));
  const e={
    id, textContent:'', innerHTML:'', parentElement:null,
    dataset:{}, children:[],
    addEventListener(type,fn){handlers[type]=fn;},
    trigger(type){handlers[type]?.({target:this});},
    setAttribute(){},
    appendChild(child){
      if(child.parentElement?.children){
        child.parentElement.children=child.parentElement.children.filter(x=>x!==child);
      }
      this.children.push(child);child.parentElement=this;return child;
    },
    querySelector(){return null;},
    querySelectorAll(){return [];},
    classList:{
      add(x){classes.add(x);},remove(x){classes.delete(x);},
      contains(x){return classes.has(x);}
    },
    _handlers:handlers
  };
  return e;
}
const registry=new Map();
const body=element('body','mode-home');
Object.defineProperty(body,'className',{
  set(v){const c=new Set(v.split(/\s+/).filter(Boolean));
    body.classList.contains=x=>c.has(x);},
  get(){return body.classList.contains('mode-maritime')?'mode-maritime':'mode-home';}
});
const homeBtn=element('homeBtn','mode-btn');
const toolsBtn=element('toolsBtn','mode-btn');
const modeButtons=[homeBtn,toolsBtn];
const switcher=element('switcher');
switcher.appendChild=button=>{modeButtons.push(button);registry.set(button.id,button);return button;};
const navbar=element('navbar');
const main=element('main');
navbar.parentNode=main;
main.insertBefore=view=>{
  registry.set(view.id,view);
  const health=element('maritimeHealth');
  const dock=element('maritimeAisDock');
  const aisResult=element('toolsAisResult');
  dock.appendChild(aisResult);
  registry.set(health.id,health);
  registry.set(dock.id,dock);
  registry.set(aisResult.id,aisResult);
  view.querySelectorAll=()=>[];
};
const clickHandlers=[];
const document={
  body, head:{appendChild(el){registry.set(el.id,el);}},
  getElementById(id){return registry.get(id)||null;},
  querySelector(selector){
    return selector==='.mode-switch'?switcher:selector==='.navbar'?navbar:null;
  },
  querySelectorAll(selector){return selector==='.mode-btn'?modeButtons:[];},
  createElement(){return element();},
  addEventListener(type,handler,capture){if(type==='click'&&capture)clickHandlers.push(handler);}
};
let renderCalls=0,previousCalls=0;
const now=new Date().toISOString();
const hour=new Date(Math.floor(Date.now()/3600000)*3600000).toISOString();
const data={
  tools_ais:{status:'ok',retrieved_at:now,recent_count:25},
  tools_meteogram:{available:true,is_previous_forecast:false,generated_at:now,
    hours:[{time:hour,wind_kmh:9.5,gust_kmh:16}]},
  tools_marine:{status:'ok',retrieved_at:now,
    hours:[{time:hour,wave_height:0.65,wave_period:4.5}]}
};
let aisStatus={status:'ok',retrieved_at:now,count:25};
let historyStatus={loaded:true,samples:62,paired:1,last_at:now,last_status:'ok'};
const window={
  renderForecastDashboard(){previousCalls++;},
  renderAisPanel(){renderCalls++;},
  getMaritimeAisStatus(){return aisStatus;},
  getMaritimeHistoryStatus(){return historyStatus;}
};
vm.runInNewContext(src,{window,document,Date,Number,Intl,Math,Set,Array,String},
  {filename:'maritime_observatory_ui.js'});
const maritimeBtn=registry.get('maritimeBtn');
assert.ok(maritimeBtn,'Must add a dedicated navigation button');
assert.match(registry.get('maritimeView').innerHTML,/Osservatorio Marittimo/);
assert.match(registry.get('maritimeView').innerHTML,/Mappa AIS/);
assert.match(registry.get('maritimeView').innerHTML,/Confronto meteo/);
assert.match(registry.get('maritimeView').innerHTML,/id="toolsAisResult"/);
assert.equal(registry.has('toolsPanel-ais'),false);
window.renderForecastDashboard(data);
assert.equal(previousCalls,1);
maritimeBtn.trigger('click');
assert.equal(body.classList.contains('mode-maritime'),true);
assert.equal(registry.get('toolsAisResult').parentElement,registry.get('maritimeAisDock'));
assert.equal(renderCalls,1,'Must reuse existing AIS renderer without a second request');
const status=registry.get('maritimeHealth').innerHTML;
assert.match(status,/AIS nel browser/);
assert.match(status,/AIS · ciclo GitHub/);
assert.match(status,/Vento · Giammoro/);
assert.match(status,/Onde · Golfo/);
assert.match(status,/Archivio AIS/);
assert.match(status,/62 campioni/);
assert.match(status,/Storico con previsioni meteo abbinate: 1/);
assert.match(status,/25 posizioni recenti/);
aisStatus={status:'unavailable',retrieved_at:now,count:0};
historyStatus={loaded:true,samples:62,paired:1,last_at:new Date(Date.now()-80*60000).toISOString(),last_status:'ok'};
window.renderMaritimeObservatoryHealth();
const degraded=registry.get('maritimeHealth').innerHTML;
assert.match(degraded,/non disponibile/);
assert.match(degraded,/data-state="invalid"/);
assert.match(degraded,/Ultimo dato non recente/);
clickHandlers.forEach(handler=>handler({target:{closest(){return homeBtn;}}}));
assert.equal(registry.get('toolsAisResult').parentElement,registry.get('maritimeAisDock'),
  'Leaving Observatory must not move the AIS panel into Tools');
assert.equal(maritimeBtn.classList.contains('active'),false,'Navigation button must reset');
maritimeBtn.trigger('click');
assert.equal(registry.get('toolsAisResult').parentElement,registry.get('maritimeAisDock'));
assert.equal(renderCalls,2);
assert.match(auto,/state\.mode === 'maritime'/);
assert.match(auto,/maritimeBtn/);
assert.equal(registry.get('maritimeAisDock').children.length,1,
  'Reopening Observatory must not duplicate the AIS panel');
console.log('Maritime Observatory: dedicated AIS panel, navigation, health and refresh supported');
