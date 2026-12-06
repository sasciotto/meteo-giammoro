/* AIS map: loading/partial tile/error/retry without touching ship observations. */
'use strict';
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'..','ais_ui.js'),'utf8');
let layers=[],mapBuilds=0,removed=0,healthRefreshes=0;
const root={innerHTML:''};
const mapNode={isConnected:true,innerHTML:'',getClientRects(){return [{width:360,height:320}]}};
const leaflet={
  map(){mapBuilds++;return {
    setView(){return this;},
    fitBounds(){return this;},
    remove(){removed++;},
    invalidateSize(){},
  };},
  tileLayer(){
    const events={};
    const tile={addTo(){return this;},on(event,callback){events[event]=callback;return this;},events};
    layers.push(tile);return tile;
  },
  circleMarker(){return {addTo(){return this;},bindPopup(){return this;}};},
  rectangle(){return {addTo(){return this;}};}
};
const now=new Date().toISOString();
const feature={
  type:'Feature',geometry:{type:'Point',coordinates:[15.30,38.25]},
  properties:{mmsi:'247123456',name:'NAVE TEST',source:'station:receiver',
    msg_type:'PositionReport',kind:'vessel',seen:now,type:60,sog:4.5,cog:90}
};
const window={
  L:leaflet,
  setTimeout(handler){setTimeout(handler,0);},
  setInterval(){},
  renderMaritimeObservatoryHealth(){healthRefreshes++;}
};
const document={
  body:{classList:{contains(name){return name==='mode-maritime';}}},
  getElementById(id){
    if(id==='toolsAisResult')return root;
    if(id==='toolsAisMap')return mapNode;
    return null;
  },
  createElement(){return {id:null,textContent:''};},
  head:{appendChild(){}}
};
const context={window,document,Date,Map,Set,Math,Number,Intl,
  setTimeout,clearTimeout,console,
  fetch:async()=>({ok:true,json:async()=>({type:'FeatureCollection',features:[feature]})})};
vm.runInNewContext(src,context,{filename:'ais_ui.js'});
const flush=()=>new Promise(resolve=>setImmediate(resolve));

async function main(){
  assert.equal(window.getMaritimeMapStatus().status,'idle');
  window.renderAisPanel({});
  await flush();await flush();
  assert.match(root.innerHTML,/NAVE TEST/);
  assert.equal(window.getMaritimeMapStatus().status,'initialized',
    'Map init must not pretend OSM tiles have loaded');
  assert.ok(layers.length>0);
  layers[layers.length-1].events.tileerror();
  assert.equal(window.getMaritimeMapStatus().status,'tiles_error');
  layers[layers.length-1].events.load();
  assert.equal(window.getMaritimeMapStatus().status,'tiles_error',
    'A load after a tile error must not conceal partial tile failure');

  const buildsBefore=mapBuilds;
  window.renderAisPanel({});
  window.renderAisPanel({});
  await flush();await flush();
  assert.equal(mapBuilds-buildsBefore,1,
    'Only the last pending render may initialize a Leaflet map');
  assert.equal(window.getMaritimeMapStatus().status,'initialized');
  layers[layers.length-1].events.load();
  assert.equal(window.getMaritimeMapStatus().status,'ready');

  const original=leaflet.map;
  leaflet.map=()=>{throw new Error('blocked renderer');};
  window.renderAisPanel({});
  await flush();await flush();
  assert.equal(window.getMaritimeMapStatus().status,'unavailable');
  assert.match(mapNode.innerHTML,/Mappa non caricabile/);
  assert.match(root.innerHTML,/NAVE TEST/,
    'Ship listing remains available even when map initialization fails');

  leaflet.map=original;
  window.renderAisPanel({});
  await flush();await flush();
  assert.equal(window.getMaritimeMapStatus().status,'initialized',
    'Subsequent render should recover without a new provider');
  assert.ok(healthRefreshes>=4,'Reliability pane must be informed of map status changes');
  assert.ok(removed>=1);
  console.log('AIS map health: initialized vs tiles, tileerror, failed renderer, retry and stale render guards passed');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
