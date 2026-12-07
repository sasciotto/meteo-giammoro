(() => {
  'use strict';
  // Replay only historical radar centroids actually persisted by the collector.
  // No artificial frames, interpolated positions, or live hazard indicators.
  const CENTER={lat:38.2018,lon:15.31816};
  const byId=id=>document.getElementById(id);
  const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const valid=p=>p&&Number.isFinite(Number(p.lat))&&Number.isFinite(Number(p.lon))&&
    +p.lat>=35&&+p.lat<=41&&+p.lon>=12&&+p.lon<=19&&
    Number.isFinite(Date.parse(p.timestamp||''));
  const clock=t=>new Intl.DateTimeFormat('it-IT',{timeZone:'Europe/Rome',
    day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}).format(new Date(t));
  let archive=null, loading=false, open=false, selected=0, frame=-1, player=null, error='';
  let map=null, plotted=null, leafletPromise=null, mapGeneration=0, view=null;
  const OSM='https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';
  const LEAFLET_CSS='https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
  const LEAFLET_JS='https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
  const km=(a,b)=>{const toRad=Math.PI/180;
    const dLat=(Number(b.lat)-Number(a.lat))*toRad;
    const dLon=(Number(b.lon)-Number(a.lon))*toRad;
    const lat1=Number(a.lat)*toRad,lat2=Number(b.lat)*toRad;
    const h=Math.sin(dLat/2)**2+Math.cos(lat1)*Math.cos(lat2)*Math.sin(dLon/2)**2;
    return 12742.0176*Math.atan2(Math.sqrt(h),Math.sqrt(Math.max(0,1-h)));
  };
  const bearings=['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSO','SO','OSO','O','ONO','NO','NNO'];
  function bearingFromGiammoro(point){
    const phi1=CENTER.lat*Math.PI/180,phi2=Number(point.lat)*Math.PI/180;
    const dl=(Number(point.lon)-CENTER.lon)*Math.PI/180;
    const y=Math.sin(dl)*Math.cos(phi2);
    const x=Math.cos(phi1)*Math.sin(phi2)-Math.sin(phi1)*Math.cos(phi2)*Math.cos(dl);
    return bearings[Math.round(((Math.atan2(y,x)*180/Math.PI+360)%360)/22.5)%16];
  }
  function releaseMap(){
    if(map){
      try{const c=map.getCenter();view={center:[c.lat,c.lng],zoom:map.getZoom()};map.remove();}catch(_){}
    }
    map=null;plotted=null;
  }
  function ensureLeaflet(){
    if(window.L?.map && window.L?.tileLayer)return Promise.resolve(window.L);
    if(leafletPromise)return leafletPromise;
    leafletPromise=new Promise((resolve,reject)=>{
      if(!document.querySelector('link[href*="leaflet"]')){
        const css=document.createElement('link');css.rel='stylesheet';css.href=LEAFLET_CSS;
        document.head.appendChild(css);
      }
      // A different dashboard module may already be loading this same library.
      const existing=document.querySelector('script[src*="leaflet@1.9.4/dist/leaflet.js"]');
      const script=existing||document.createElement('script');
      const started=Date.now();
      if(!existing){script.src=LEAFLET_JS;script.async=true;document.head.appendChild(script);}
      const poll=setInterval(()=>{
        if(window.L?.map && window.L?.tileLayer){clearInterval(poll);resolve(window.L);}
        else if(Date.now()-started>12000){clearInterval(poll);reject(Error('Mappa geografica non caricabile'));}
      },100);
      script.addEventListener('error',()=>{clearInterval(poll);reject(Error('Libreria mappa non raggiungibile'));},{once:true});
    }).catch(e=>{leafletPromise=null;throw e;});
    return leafletPromise;
  }
  function emphasis(L,layer,point,fill,radius,halo,label,popup){
    const coords=[Number(point.lat),Number(point.lon)];
    L.circleMarker(coords,{radius:halo,color:fill,weight:0,
      fillColor:fill,fillOpacity:.22,interactive:false}).addTo(layer);
    const marker=L.circleMarker(coords,{radius,color:'#fff',weight:3,
      fillColor:fill,fillOpacity:1}).addTo(layer);
    if(popup)marker.bindPopup(popup);
    if(label)L.marker(coords,{interactive:false,icon:L.divIcon({
      className:'trajectory-history-map-chip',
      html:'<span>'+esc(label)+'</span>',iconSize:[165,28],iconAnchor:[-12,14]
    })}).addTo(layer);
    return marker;
  }
  function legend(){
    return '<div class="trajectory-history-key" aria-label="Legenda del replay">'+
      '<span><i class="giammoro"></i>Giammoro</span>'+
      '<span><i class="selected"></i>Posizione selezionata</span>'+
      '<span><i class="previous"></i>Posizioni precedenti</span>'+
      '<span><i class="track"></i>Percorso osservato</span></div>';
  }
  if(!document.getElementById('trajectoryHistoryStrongStyle')){
    const style=document.createElement('style');style.id='trajectoryHistoryStrongStyle';
    style.textContent=[
      '.trajectory-history-map-chip{background:transparent!important;border:0!important}',
      '.trajectory-history-map-chip span{display:inline-block;background:#152b3c;color:#fff;padding:5px 9px;border-radius:20px;font:bold 11px system-ui;white-space:nowrap;box-shadow:0 2px 6px #0006}',
      '.trajectory-history-key{display:flex;flex-wrap:wrap;gap:8px 16px;padding:12px 0;font-size:12px;font-weight:650}',
      '.trajectory-history-key span{display:inline-flex;align-items:center;gap:8px}',
      '.trajectory-history-key i{display:inline-block;width:13px;height:13px;border:2px solid white;border-radius:50%;box-shadow:0 0 0 2px #587184}',
      '.trajectory-history-key .giammoro{background:#147f62}',
      '.trajectory-history-key .selected{background:#e56a10}',
      '.trajectory-history-key .previous{background:#7742a4}',
      '.trajectory-history-key .track{width:24px;height:0;border:0;border-top:4px dashed #7742a4;border-radius:0;box-shadow:none}'
    ].join('');
    document.head.appendChild(style);
  }
  async function drawMap(group,index){
    const token=++mapGeneration;
    const node=byId('trajectoryHistoryMap');
    if(!node||!open||!group)return;
    try{
      const L=await ensureLeaflet();
      if(token!==mapGeneration||!node.isConnected||!open)return;
      if(!map){
        map=L.map(node,{scrollWheelZoom:false,preferCanvas:true,zoomControl:true});
        L.tileLayer(OSM,{
          maxZoom:18,attribution:'&copy; OpenStreetMap contributors'
        }).addTo(map);
        plotted=L.layerGroup().addTo(map);
        if(view)map.setView(view.center,view.zoom);
        else {
          const points=[[CENTER.lat,CENTER.lon],...group.rows.map(p=>[+p.lat,+p.lon])];
          map.fitBounds(L.latLngBounds(points).pad(0.35),{maxZoom:11});
        }
      }
      plotted.clearLayers();
      // The selected observation stays visually above the track and prior samples.
      const points=group.rows.slice(0,index+1);
      const positions=points.map(p=>[+p.lat,+p.lon]);
      if(positions.length>1)L.polyline(positions,{
        color:'#7742a4',weight:5,opacity:.95,dashArray:'8 6'
      }).addTo(plotted).bindPopup('Centroidi realmente osservati; non estensione della pioggia');
      points.slice(0,-1).forEach(p=>emphasis(L,plotted,p,'#7742a4',5,10,null,
        '<strong>Osservazione precedente</strong><br>'+esc(clock(p.timestamp))));
      emphasis(L,plotted,{lat:CENTER.lat,lon:CENTER.lon},'#147f62',8,17,
        'Giammoro','Giammoro · punto di riferimento');
      const current=points[points.length-1];
      if(current)emphasis(L,plotted,current,'#e56a10',10,20,
        'Posizione selezionata','<strong>Posizione selezionata</strong><br>'+
        esc(clock(current.timestamp))+'<br>Centro osservato, non area di pioggia');
      // Keep the basemap responsive when opening an initially hidden Analisi panel.
      setTimeout(()=>{if(map&&node.isConnected)map.invalidateSize();},0);
    }catch(err){
      if(token===mapGeneration&&node.isConnected){
        node.innerHTML='<div class="trajectory-fallback">Cartografia OpenStreetMap non disponibile. '+
          'Le coordinate e le distanze restano consultabili. '+
          '<a href="https://www.openstreetmap.org/#map=10/38.2018/15.3182" target="_blank" rel="noopener noreferrer">Apri OpenStreetMap</a>.</div>';
      }
    }
  }
  const stop=()=>{if(player!==null){clearInterval(player);player=null;}};
  function groups(){
    if(!archive||!Array.isArray(archive.observations))return [];
    const rows=archive.observations.filter(valid).sort((a,b)=>Date.parse(a.timestamp)-Date.parse(b.timestamp));
    const groups=[],lastByIdentity=new Map();
    for(const row of rows){
      const key=row.product+'|'+(row.track_id||'');
      const last=row.track_id?lastByIdentity.get(key):null;
      const gap=last?Date.parse(row.timestamp)-
        Date.parse(last.rows[last.rows.length-1].timestamp):Infinity;
      // Never draw a continuous path across ambiguous or degraded associations.
      const prev=last?.rows[last.rows.length-1];
      const same=last&&gap>0&&gap<=45*60000&&
        row.association==='matched'&&row.tracking_quality==='good'&&
        prev?.tracking_quality==='good';
      if(same)last.rows.push(row);
      else{
        const group={track_id:row.track_id||'',product:row.product,rows:[row]};
        groups.push(group);
        if(row.track_id)lastByIdentity.set(key,group);
      }
    }
    return groups.filter(g=>g.rows.length>0)
      .sort((a,b)=>Date.parse(b.rows[b.rows.length-1].timestamp)-
        Date.parse(a.rows[a.rows.length-1].timestamp)).slice(0,100);
  }
  function setFrame(index){
    const group=groups()[selected];
    if(!group)return;
    frame=Math.max(0,Math.min(index,group.rows.length-1));
    const point=group.rows[frame];
    const stamp=byId('trajectoryHistoryStamp');
    const details=byId('trajectoryHistoryDetails');
    const slider=byId('trajectoryHistorySlider');
    if(stamp)stamp.textContent='Osservazione '+(frame+1)+'/'+group.rows.length+
      ' · '+clock(point.timestamp);
    if(details)details.textContent='Centro osservato a '+km(CENTER,point).toFixed(1)+' km '+
      bearingFromGiammoro(point)+' di Giammoro · Prodotto '+point.product+' · '+
      point.tracking_quality+' · associazione '+point.association+' · coordinate '+
      Number(point.lat).toFixed(4)+', '+Number(point.lon).toFixed(4);
    if(slider)slider.value=String(frame);
    drawMap(group,frame);
  }
  function render(){
    const node=byId('trajectoryRealReplay');
    if(!node)return;
    const btn='<button type="button" class="trajectory-control" id="trajectoryHistoryToggle" aria-expanded="'+open+'">'+
      (open?'Chiudi replay reale':'Replay osservazioni reali')+'</button>';
    let content='';
    if(open){
      if(loading)content='<p class="trajectory-caption">Caricamento delle osservazioni storiche reali…</p>';
      else if(error)content='<p class="trajectory-caption">'+esc(error)+'</p>';
      else{
        const list=groups();
        if(!list.length)content='<p class="trajectory-caption">Nessun nucleo radar reale archiviato nel periodo disponibile. Non vengono creati esempi artificiali.</p>';
        else {
          selected=Math.min(selected,list.length-1);
          const g=list[selected],last=g.rows.length-1;
          const i=frame>=0?Math.min(frame,last):last, p=g.rows[i];
          const options=list.map((group,n)=>'<option value="'+n+'"'+(n===selected?' selected':'')+'>'+
            esc(group.product+' · '+clock(group.rows[0].timestamp)+' · '+group.rows.length+' osservazioni')+
            '</option>').join('');
          content='<div class="trajectory-box" style="margin-top:10px">'+
            '<h3>Archivio reale · '+list.length+' sequenze disponibili</h3>'+
            '<p class="trajectory-caption">Sono centroidi registrati dal motore radar, non immagini radar storiche. Una linea non certifica la stessa cella in presenza di associazioni dubbie.</p>'+
            '<label for="trajectoryHistorySelect" class="trajectory-caption">Seleziona sequenza storica</label>'+
            '<select id="trajectoryHistorySelect" class="trajectory-control" style="width:100%;margin:7px 0 12px">'+options+'</select>'+
            '<div id="trajectoryHistoryMap" role="region" aria-label="Mappa geografica OpenStreetMap delle posizioni radar storiche" style="height:390px;position:relative;z-index:0;border:1px solid var(--line);border-radius:12px;overflow:hidden;background:var(--surface2)">'+
            '<p class="trajectory-fallback">Caricamento cartografia OpenStreetMap…</p></div>'+
            legend()+
            '<p class="trajectory-status" id="trajectoryHistoryStamp">Osservazione '+(i+1)+'/'+g.rows.length+' · '+esc(clock(p.timestamp))+'</p>'+
            '<p class="trajectory-caption" id="trajectoryHistoryDetails">Centro osservato a '+km(CENTER,p).toFixed(1)+' km '+bearingFromGiammoro(p)+
            ' di Giammoro · Prodotto '+esc(p.product)+' · '+esc(p.tracking_quality)+
            ' · associazione '+esc(p.association)+' · coordinate '+Number(p.lat).toFixed(4)+', '+Number(p.lon).toFixed(4)+'</p>'+
            '<div class="trajectory-timeline"><button type="button" class="trajectory-control" id="trajectoryHistoryPlay"'+
            (g.rows.length<2?' disabled':'')+'>Riproduci osservazioni</button>'+
            '<input aria-label="Osservazione storica" id="trajectoryHistorySlider" type="range" min="0" max="'+last+'" value="'+i+'"'+
            (g.rows.length<2?' disabled':'')+'></div>'+
            '<p class="trajectory-caption">Solo posizioni archiviate. Nessuna interpolazione, nessuna previsione di impatto e nessuna modifica alle allerte attive.</p></div>';
        }
      }
    }
    // Each render replaces DOM nodes. Tear down the old Leaflet map before replacement.
    const mapWasPresent=!!map;
    if(mapWasPresent)releaseMap();
    node.innerHTML='<div style="margin:12px 0">'+btn+'</div>'+content;
    if(open&&!loading&&!error){
      const list=groups();
      if(list.length){
        const g=list[Math.min(selected,list.length-1)];
        drawMap(g,frame>=0?Math.min(frame,g.rows.length-1):g.rows.length-1);
      }
    }
    byId('trajectoryHistoryToggle')?.addEventListener('click',()=>{
      open=!open;stop();render();
      if(open&&!archive&&!loading)load();
    });
    byId('trajectoryHistorySelect')?.addEventListener('change',ev=>{
      stop();releaseMap();view=null;selected=Number(ev.target.value);frame=-1;render();
    });
    byId('trajectoryHistorySlider')?.addEventListener('input',ev=>{
      stop();setFrame(Number(ev.target.value));
    });
    byId('trajectoryHistoryPlay')?.addEventListener('click',()=>{
      stop();setFrame(0);
      player=setInterval(()=>{
        const g=groups()[selected];
        if(!g||!open||!document.body.classList.contains('mode-expert')||frame>=g.rows.length-1){
          stop();return;
        }
        setFrame(frame+1);
        if(frame===g.rows.length-1)stop();
      },1100);
    });
  }
  async function load(){
    loading=true;error='';render();
    try {
      const response=await fetch('trajectory_observations.json?'+Date.now(),{cache:'no-store'});
      if(!response.ok)throw Error('Archivio reale non pubblicato');
      const data=await response.json();
      if(data.schema_version!=='1.0'||!Array.isArray(data.observations))
        throw Error('Archivio storico non valido');
      archive=data;
    } catch(e) {error='Archivio reale non disponibile: '+(e.message||'errore di caricamento');}
    finally {loading=false;render();}
  }
  window.renderTrajectoryHistory=render;
})();
