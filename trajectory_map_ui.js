(() => {
  'use strict';
  // Real SRI GeoTIFF frames are rendered server-side and independently timestamped.
  // Never create a "radar frame" from centroid points or simulated test positions.
  const CENTER=[38.2018,15.31816];
  const SOURCE='https://radar.protezionecivile.it/#/pages/dashboard?zoom=6';
  const OSM='https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';
  // Official EUMETView WMS, outside the Radar-DPC acquisition pipeline.
  const MTG_WMS='https://view.eumetsat.int/geoserver/wms';
  const SATELLITE_LAYERS={
    cloudtype:{layer:'mtg_fd:rgb_cloudtype',label:'Cloud Type RGB · solo giorno'},
    geocolour:{layer:'mtg_fd:rgb_geocolour',label:'GeoColour RGB · giorno e notte'}
  };
  const LEAFLET_CSS='https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
  const LEAFLET_JS='https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
  const byId=id=>document.getElementById(id);
  const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>(
    {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const validPoint=p=>p&&Number.isFinite(Number(p.lat))&&Number.isFinite(Number(p.lon))&&
    Number(p.lat)>=35&&Number(p.lat)<=41&&Number(p.lon)>=12&&Number(p.lon)<=19;
  const parseTime=value=>Number.isFinite(Date.parse(value||''))?Date.parse(value):null;
  const clock=value=>{
    const stamp=parseTime(value);
    return stamp===null?'orario non verificato':new Intl.DateTimeFormat('it-IT',{
      timeZone:'Europe/Rome',hour:'2-digit',minute:'2-digit',
      day:'2-digit',month:'2-digit'
    }).format(new Date(stamp));
  };
  const timeFresh=(value,maxMinutes)=>{const t=parseTime(value);
    return t!==null&&t<=Date.now()+5*60000&&Date.now()-t<=maxMinutes*60000;
  };
  let leafletPromise=null, map=null, mapNode=null, overlay=null, satelliteOverlay=null, vectors=null,
    frameIndex=-1, playing=null, generation=0, lastModel=null,
    manifest=null, loading=null, version='', showRadar=true, forecastHorizon=0, satelliteView='radar',
    infraredManifest=null, infraredLoading=null, infraredVersion='', infraredIndex=1,
    unifiedTime=null, unifiedPlay=false, compareAligned=false;
  const integrated={nuclei:true,lightning:true,wind:false,stations:false};
  let mapRadiusKm=30;
  let viewFocus='rain';
  function fitArea(radius){
    if(!map)return;
    const r=radius===105?105:30;
    const lat=r/111.32,lon=r/(111.32*Math.cos(CENTER[0]*Math.PI/180));
    map.fitBounds([[CENTER[0]-lat,CENTER[1]-lon],
                   [CENTER[0]+lat,CENTER[1]+lon]],{
      padding:[14,14],maxZoom:r===30?11:9
    });
  }
  window.setTrajectoryMapExtent=radius=>{
    mapRadiusKm=Number(radius)===105?105:30;
    fitArea(mapRadiusKm);
  };
  window.setTrajectoryMapFocus=view=>{
    if(!['rain','clouds','lightning'].includes(view))return;
    viewFocus=view;
    pause();forecastHorizon=0;compareAligned=false;
    if(view==='clouds'){
      satelliteView='infrared';
      showRadar=false;
      loadInfrared().then(()=>{
        if(satelliteView==='infrared'&&byId('trajectoryGeoMap'))updateOverlay();
      });
    }else if(view==='lightning'){
      satelliteView='radar';showRadar=false;
      integrated.nuclei=false;integrated.lightning=true;
    }else{
      satelliteView='radar';showRadar=true;
      integrated.nuclei=true;integrated.lightning=true;
    }
    window.radar2SetActiveFocus?.(view);
    updateOverlay();
    if(map)updateIntegratedInfo();
  };

  function styles(){
    if(byId('trajectoryMapStyles'))return;
    const style=document.createElement('style');style.id='trajectoryMapStyles';
    style.textContent=[
      '.trajectory-geo-map.leaflet-container{z-index:0}',
      '.trajectory-geo-map .leaflet-control-attribution{font-size:10px!important}',
      '.trajectory-geo-map .leaflet-popup-content{font-size:12px;line-height:1.55}',
      'html[data-theme="dark"] .trajectory-geo-map{background:#1b3242}',
      'html[data-theme="dark"] .trajectory-geo-map .leaflet-control-zoom a{background:#243747;color:#edf5fa}',
      '.trajectory-geo-map [data-map-issue]{font-size:12px;padding:12px;color:var(--muted)}',
      '.trajectory-geo-map .trajectory-direction-icon{background:transparent;border:0}',
      '#trajectorySatelliteControls .trajectory-control[aria-pressed="true"]{font-weight:800;outline:2px solid var(--accent);outline-offset:1px}',
      '.trajectory-geo-map .trajectory-direction-icon span{display:block;color:#125f91;font-weight:900;font-size:26px;text-shadow:0 0 3px #fff,0 0 5px #fff}',
    ].join('\n');
    document.head.appendChild(style);
  }
  function ensureLeaflet(){
    if(window.L?.map && window.L?.imageOverlay)return Promise.resolve();
    if(leafletPromise)return leafletPromise;
    leafletPromise=new Promise((resolve,reject)=>{
      let done=false;
      const timer=setTimeout(()=>complete(Error('Leaflet non disponibile: timeout')),12000);
      function complete(error){
        if(done)return;
        done=true;clearTimeout(timer);
        error?reject(error):resolve();
      }
      if(!byId('aisLeafletCss')&&!byId('trajectoryLeafletCss')){
        const css=document.createElement('link');
        css.id='trajectoryLeafletCss';css.rel='stylesheet';css.href=LEAFLET_CSS;
        document.head.appendChild(css);
      }
      const script=document.createElement('script');
      script.src=LEAFLET_JS;script.async=true;
      script.onload=()=>window.L?.map&&window.L?.imageOverlay?complete():complete(Error('Leaflet non avviato'));
      script.onerror=()=>complete(Error('Libreria mappa non raggiungibile'));
      document.head.appendChild(script);
    }).catch(error=>{leafletPromise=null;throw error;});
    return leafletPromise;
  }
  function validManifest(data){
    if(!data||data.schema_version!=='1.0'||data.product!=='SRI'||!Array.isArray(data.frames)||
      !Array.isArray(data.bounds)||data.bounds.length!==4)return false;
    const b=data.bounds.map(Number);
    return b.every(Number.isFinite)&&b[0]>=35&&b[1]>=12&&b[2]<=41&&b[3]<=19&&
      b[0]<b[2]&&b[1]<b[3];
  }
  function cleanFrames(payload){
    if(!validManifest(payload))return {status:'unavailable',frames:[]};
    const frames=payload.frames.filter(row=>{
      if(!row||typeof row.file!=='string'||!/^radar_frames\/sri-\d{13}\.png$/.test(row.file))
        return false;
      const match=/sri-(\d{13})\.png$/.exec(row.file);
      const n=Number(match?.[1]),stamp=parseTime(row.time);
      return stamp!==null&&n===stamp&&stamp<=Date.now()+5*60000 &&
        stamp>=Date.now()-2*60*60*1000;
    }).sort((a,b)=>parseTime(a.time)-parseTime(b.time)).slice(-7);
    return {...payload,frames};
  }
  async function loadFrames(){
    const current=String(lastModel?.data?.meta?.last_check_iso||'');
    if(loading)return loading;
    if(manifest&&version===current)return manifest;
    version=current;
    forecastHorizon=0;
    loading=(async()=>{
      try{
        const response=await fetch('radar_frames/frames.json?v='+encodeURIComponent(current),{
          cache:'no-store'
        });
        if(!response.ok)throw Error('Manifest radar non acquisibile');
        const result=cleanFrames(await response.json());
        if(!result.frames.length&&!result.reserve_time&&!lastModel?.demo){
          try{
            const reply=await fetch('https://api.rainviewer.com/public/weather-maps.json',{cache:'no-store',signal:AbortSignal.timeout(4500)});
            const data=await reply.json();
            if(reply.ok&&data.host==='https://tilecache.rainviewer.com'){
              const candidate=data.radar.past.filter(row=>Number.isInteger(row.time)&&row.time*1000<=Date.now()&&
                Date.now()-row.time*1000<=2100000&&/^\/v2\/radar\/[a-zA-Z0-9_-]{1,64}$/.test(row.path)).sort((a,b)=>b.time-a.time)[0];
              if(candidate){result.reserve_time=candidate.time;result.reserve_path=candidate.path;}
            }
          }catch(_){}
        }
        manifest=result;
        frameIndex=result.frames.length-1;
        if(unifiedTime===null&&frameIndex>=0)
          unifiedTime=parseTime(result.frames[frameIndex].time);
      }catch(_){
        manifest={status:'unavailable',frames:[]};
        frameIndex=-1;
      }finally{loading=null;}
      return manifest;
    })();
    return loading;
  }
  function pause(){
    if(playing!==null){clearInterval(playing);playing=null;}
    unifiedPlay=false;
    const button=byId('trajectoryRadarPlay');
    if(button)button.textContent='Riproduci radar';
    const shared=byId('trajectoryUnifiedPlay');
    if(shared)shared.textContent='Riproduci osservazioni';
  }
  const SYNC_MS=5*60000; // Maximum allowed cross-source alignment.
  function nearestAt(rows,chosen){
    if(chosen===null||!Array.isArray(rows)||!rows.length)return null;
    return rows.filter(row=>parseTime(row.time)!==null).reduce((best,row)=>{
      const delta=Math.abs(parseTime(row.time)-chosen);
      return delta<=SYNC_MS&&(!best||delta<best.delta)?{row,delta}:best;
    },null)?.row||null;
  }
  function unifiedTicks(){
    const radar=(manifest?.frames||[]).filter(f=>parseTime(f.time)!==null);
    const ir=(infraredManifest?.frames||[]).filter(f=>parseTime(f.time)!==null);
    return [...new Set([...radar,...ir].map(f=>parseTime(f.time)))]
      .sort((a,b)=>a-b).slice(-16);
  }
  function currentFrame(){
    const frames=manifest?.frames||[];
    return unifiedTime===null?frames[frameIndex]||null:nearestAt(frames,unifiedTime);
  }
  function presentStamp(){
    return currentFrame()?parseTime(currentFrame().time):null;
  }
  // Radar frames and centroid positions are independent observations.
  // Never claim a visual match when the timestamps differ by more than four minutes.
  function compatibleTime(a,b,minutes=4){
    const first=parseTime(a),second=parseTime(b);
    return first!==null&&second!==null&&Math.abs(first-second)<=minutes*60000;
  }
  function radarMatch(m){
    if(m?.demo)return {status:'demo',point:null};
    const frame=currentFrame();
    if(!frame)return {status:'no_radar',point:null};
    const tr=m?.tr||{};
    if(compatibleTime(frame.time,tr.timestamp))return {status:'current',point:m.p};
    const history=Array.isArray(m?.history)?m.history:[];
    const candidates=history.filter(p=>validPoint(p)&&compatibleTime(frame.time,p.timestamp));
    if(candidates.length)return {status:'history',point:candidates.reduce((a,b)=>
      Math.abs(parseTime(a.timestamp)-parseTime(frame.time))<=
      Math.abs(parseTime(b.timestamp)-parseTime(frame.time))?a:b)};
    return {status:'mismatch',point:null};
  }
  function projectionRows(){
    const spatial=manifest?.spatial_nowcast;
    if(spatial?.status!=='experimental'||!Array.isArray(spatial.forecast))return [];
    const latest=manifest?.frames?.[manifest.frames.length-1];
    if(!latest||!timeFresh(latest.time,40))return [];
    return spatial.forecast.filter(p=>p?.kind==='experimental_projection'&&
      [15,30,60].includes(Number(p.horizon_minutes))&&
      /^radar_frames\/projection-(15|30|60)-\d{13}\.png$/.test(p.file||'')&&
      p.based_on===latest.time&&parseTime(p.time)!==null);
  }
  function updateSpatialStatus(){
    const rows=projectionRows();
    const status=byId('trajectorySpatialStatus');
    const note=manifest?.spatial_nowcast?.note||'Dati insufficienti per la proiezione.';
    document.querySelectorAll('[data-spatial-horizon]').forEach(button=>{
      const horizon=Number(button.dataset.spatialHorizon);
      button.disabled=horizon!==0&&(!rows.some(p=>Number(p.horizon_minutes)===horizon)||!!lastModel?.demo);
      button.setAttribute('aria-pressed',String(horizon===forecastHorizon));
      button.classList.toggle('active',horizon===forecastHorizon);
    });
    if(!status)return;
    const projected=rows.find(p=>Number(p.horizon_minutes)===forecastHorizon);
    const spatial=manifest?.spatial_nowcast||{};
    const multivector=spatial.method==='farneback_component_advection_v1';
    status.textContent=projected
      ? 'PROIEZIONE SPERIMENTALE +'+forecastHorizon+' min · stimata da SRI '+clock(projected.based_on)+
        ' · '+(multivector?'movimenti locali per nucleo (optical flow Farneback)':'traslazione dominante del campo')+
        ' · verifica retrospettiva IoU '+(Number.isFinite(Number(spatial.hindcast_iou))?Number(spatial.hindcast_iou).toFixed(2):'n.d.')+
        ' · NON osservazione radar, NON previsione di impatto'
      : 'Proiezione spaziale: '+note+' Nessun ETA o allerta derivato.';
  }
  async function loadInfrared(){
    const current=String(lastModel?.data?.meta?.last_check_iso||'');
    if(infraredLoading)return infraredLoading;
    if(infraredManifest&&infraredVersion===current)return infraredManifest;
    infraredVersion=current;
    infraredLoading=(async()=>{
      try{
        const response=await fetch('satellite_frames/frames.json?v='+encodeURIComponent(current),{cache:'no-store'});
        if(!response.ok)throw Error('Satellite IR manifest unavailable');
        const data=await response.json();
        if(data.schema_version!=='1.0'||data.layer!=='mtg_fd:ir105_hrfi'||!Array.isArray(data.frames)||
           !Array.isArray(data.bounds)||data.bounds.length!==4)throw Error('Invalid IR source');
        const frames=data.frames.filter(row=>row.kind==='observed_wms_visualization'&&
          /^satellite_frames\/ir105-\d{13}\.png$/.test(row.file||'')&&
          parseTime(row.time)===Number(/ir105-(\d{13})\.png$/.exec(row.file)?.[1])&&
          timeFresh(row.time,40)).sort((a,b)=>parseTime(a.time)-parseTime(b.time)).slice(-2);
        infraredManifest={...data,frames};
        infraredIndex=Math.max(0,frames.length-1);
        if(unifiedTime===null&&frames.length)
          unifiedTime=parseTime(frames[frames.length-1].time);
      }catch(_){
        infraredManifest={status:'unavailable',frames:[],note:'Immagini infrarosse non disponibili o non recenti.'};
      }finally{infraredLoading=null;}
      return infraredManifest;
    })();
    return infraredLoading;
  }
  function infraredFrame(){
    const frames=infraredManifest?.frames||[];
    return unifiedTime===null?frames[infraredIndex]||null:nearestAt(frames,unifiedTime);
  }
  function selectTime(time){
    const stamp=Number(time);
    if(!Number.isFinite(stamp)||!unifiedTicks().includes(stamp))return;
    pause();forecastHorizon=0;unifiedTime=stamp;
    const radar=(manifest?.frames||[]).findIndex(f=>f===nearestAt(manifest?.frames||[],stamp));
    const ir=(infraredManifest?.frames||[]).findIndex(f=>f===nearestAt(infraredManifest?.frames||[],stamp));
    frameIndex=radar;
    infraredIndex=ir;
    updateOverlay();
  }
  function reserve(){
    const t=manifest?.reserve_time;
    return /^\/v2\/radar\/[a-zA-Z0-9_-]{1,64}$/.test(manifest?.reserve_path||'')&&Number.isInteger(t)&&Date.now()>=t*1000&&Date.now()-t*1000<=2100000&&
      !manifest.frames.length&&!lastModel?.demo&&viewFocus==='rain'&&satelliteView==='radar'&&!forecastHorizon?t:null;
  }
  function corridor(L,m){
    const r=manifest?.nowcast_v5;
    if(m.demo||!showRadar||forecastHorizon||viewFocus!=='rain'||satelliteView!=='radar'||
       !r?.times?.length||!L.polygon||parseTime(currentFrame()?.time)!==parseTime(r.times.at(-1))||
       !timeFresh(r.times.at(-1),35))return;
    const point=(x,y)=>[CENTER[0]+y/111.195,CENTER[1]+x/(111.195*Math.cos(CENTER[0]*Math.PI/180))];
    for(const c of r.cells.slice(0,5)){
      if(!c.projections.length||!Number.isFinite(c.east_km))continue;
      const end=c.projections.at(-1),dx=end.east_km-c.east_km,dy=end.north_km-c.north_km;
      const length=Math.hypot(dx,dy);
      if(!length||!Number.isFinite(end.spread_km))continue;
      const side=k=>c.projections.map(p=>point(p.east_km-k*dy/length*p.spread_km,p.north_km+k*dx/length*p.spread_km));
      L.polygon([point(c.east_km,c.north_km),...side(1),...side(-1).reverse()],
        {color:'#9054c5',weight:2,dashArray:'5 6',fillOpacity:.10,interactive:false}).addTo(vectors);
    }
  }
  function showEvolution(){
    const anchor=byId('trajectoryExtendedArea');
    if(!anchor)return;
    let panel=byId('radarV5');
    if(!panel){
      panel=document.createElement('section');
      panel.id='radarV5';
      panel.className='trajectory-caption';
      anchor.insertAdjacentElement('afterend',panel);
    }
    const report=manifest?.nowcast_v5;
    const stamp=parseTime(report?.times?.at(-1));
    if(panel.previousElementSibling!==anchor)anchor.insertAdjacentElement('afterend',panel);
    panel.hidden=!!lastModel?.demo||forecastHorizon!==0||satelliteView!=='radar'||
      (stamp!=null&&stamp!==parseTime(currentFrame()?.time));
    if(panel.hidden)return;
    panel.replaceChildren();
    function line(tag,content){
      const el=document.createElement(tag);
      el.textContent=content;
      panel.appendChild(el);
    }
    line('strong','Nowcast V5.1 · Evoluzione entro 30 km · Sperimentale');
    if(lastModel?.data?.source_health?.mode)line('p','Copertura del ciclo meteo · '+lastModel.data.source_health.mode);
    if(stamp==null||Date.now()-stamp>2100000||stamp>Date.now()||!Array.isArray(report?.cells)){
      line('p','Scansione recente con copertura sufficiente non disponibile.');
      return;
    }
    const time=new Date(stamp).toLocaleTimeString('it-IT',{timeZone:'Europe/Rome',hour:'2-digit',minute:'2-digit'});
    line('p','Ultima scansione SRI delle '+time+' · '+report.times.length+' scansioni consecutive.');
    if(report.status==='insufficient_history')line('p','Servono tre scansioni per stimare il movimento.');
    if(report.excluded_sectors?.length)line('p','Copertura incompleta. Settori esclusi: '+report.excluded_sectors.join(', '));
    if(report.cells.some(c=>c.projections.length))line('p','Fascia viola tratteggiata · proiezione sperimentale a 60 minuti. Ampiezza indicativa, senza probabilità calibrata.');
    if(!report.cells.length&&!report.excluded_sectors?.length)line('p','Nessun nucleo sopra le soglie V5. Possono esserci precipitazioni deboli.');
    for(const c of report.cells.slice(0,5)){
      line('strong',c.distance_km+' km · '+c.sector+' · '+c.phase);
      if(c.direction){
        line('p','Verso '+c.direction+' a circa '+c.speed_kmh+' km/h · '+c.approach);
        line('p','Distanza stimata del centro dalla località · '+c.projections.map(p=>'+'+p.minutes+' min: '+p.distance_km+' km').join(' · '));
      }else line('p','Movimento non verificato.');
    }
    for(const c of report.lost.slice(0,5))line('p','Possibile dissipazione · ultima posizione a '+c.distance_km+' km, '+c.sector+'.');
    if(report.cells.length>5)line('p','Mostrati i cinque nuclei più vicini su '+report.cells.length+'.');
    if(report.cells.some(c=>c.direction))line('p','Proiezioni a velocità costante dalla scansione indicata. Non confermano pioggia a Giammoro.');
  }
  function updateUnifiedTimeline(){
    showEvolution();
    const slider=byId('trajectoryUnifiedSlider'),play=byId('trajectoryUnifiedPlay');
    const status=byId('trajectoryUnifiedStatus'),badges=byId('trajectoryUnifiedSources');
    const clockNode=byId('trajectoryUnifiedClock');
    if(!slider||!status||!badges||!clockNode)return;
    const ticks=unifiedTicks();
    const active=unifiedTime!==null?unifiedTime:
      (parseTime(manifest?.frames?.[manifest.frames.length-1]?.time)??ticks[ticks.length-1]??null);
    const index=ticks.indexOf(active);
    const wmsUnverified=satelliteView==='cloudtype'||satelliteView==='geocolour';
    // MTG-LI has aggregate counts, not a historically geolocated flash timeline.
    // The same clock can replay SRI/IR, but must not animate invented flashes.
    const enabled=ticks.length>0&&!lastModel?.demo&&forecastHorizon===0&&!wmsUnverified&&
      viewFocus!=='lightning'&&(viewFocus!=='clouds'||(infraredManifest?.frames||[]).length>0);
    slider.min='0';slider.max=String(Math.max(0,ticks.length-1));
    slider.value=String(Math.max(0,index));
    slider.disabled=!enabled;
    play.disabled=!enabled||ticks.length<2;
    play.textContent=unifiedPlay?'Ferma animazione':'Riproduci osservazioni';
    clockNode.textContent=wmsUnverified?'WMS: orario non verificato':
      active===null?'Orario non verificato':clock(new Date(active).toISOString());
    const radar=active===null?null:nearestAt(manifest?.frames||[],active);
    const ir=active===null?null:nearestAt(infraredManifest?.frames||[],active);
    const skew=radar&&ir?Math.abs(parseTime(radar.time)-parseTime(ir.time))/60000:null;
    const forecast=forecastHorizon>0;
    status.textContent=viewFocus==='lightning'&&!lastModel?.demo?
      'Fulmini MTG-LI: solo ultimo conteggio areale osservato. Replay storico e posizioni dei singoli flash non disponibili.':
      viewFocus==='clouds'&&!(infraredManifest?.frames||[]).length&&!lastModel?.demo?
      'Nuvole MTG IR: nessuna immagine con orario verificato disponibile. Nessun fotogramma inventato.':
      lastModel?.demo?
      'SIMULAZIONE: cronologia delle osservazioni reali disattivata.':
      forecast?
      'PREVISIONE SPERIMENTALE +'+forecastHorizon+' min · fuori dalla cronologia delle osservazioni. Nessun dato futuro osservato.':
      wmsUnverified?
      'Vista WMS satellitare: orario di acquisizione non verificabile, quindi la cronologia non attribuisce un istante all’immagine.':
      active===null?
      'Nessuna osservazione con timestamp verificato disponibile.':
      'OSSERVAZIONI · '+ticks.length+' istanti disponibili · '+(radar?'Radar SRI '+clock(radar.time):'SRI assente')+
      ' · '+(ir?'IR '+clock(ir.time):'IR assente')+
      (skew!==null?' · scarto '+skew.toFixed(1)+' min ≤ 5 min':' · nessuna sovrapposizione temporale');
    badges.innerHTML='<span class="'+(radar?'':'missing')+'">SRI: '+
      (radar?esc(clock(radar.time)):'non disponibile all’istante')+'</span>'+
      '<span class="'+(ir?'':'missing')+'">MTG IR: '+
      (ir?esc(clock(ir.time)):'non disponibile all’istante')+'</span>'+
      '<span class="'+(forecast?'forecast':'missing')+'">'+
      (forecast?'Proiezione +'+forecastHorizon+' min · NON osservazione':
        'WMS GeoColour/Cloud Type: ora immagine non verificata')+'</span>';
    const compareButton=byId('trajectoryUnifiedCompare');
    if(compareButton){
      compareButton.disabled=!!lastModel?.demo||forecast||satelliteView!=='infrared'||
        !radar||!ir||!showRadar;
      compareButton.setAttribute('aria-pressed',String(compareAligned&&!compareButton.disabled));
      compareButton.textContent=compareAligned&&!compareButton.disabled?
        'Confronto SRI + IR attivo':'Sovrapponi SRI + IR (±5 min)';
    }
  }
  async function loadStraitComparison(){
    const node=byId('trajectoryStraitComparisonStatus');
    if(!node)return;
    if(lastModel?.demo){
      node.textContent='SIMULAZIONE DIDATTICA: confronto radar/satellite reale disattivato.';
      return;
    }
    const version=String(lastModel?.data?.meta?.last_check_iso||'');
    try{
      const response=await fetch('comparison/strait.json?v='+encodeURIComponent(version),{cache:'no-store'});
      if(!response.ok)throw Error('Confronto non disponibile');
      const info=await response.json();
      if(!node.isConnected||lastModel?.demo)return;
      if(info?.schema_version!=='1.0'||info.region_name!=='Giammoro e dintorni · raggio 30 km'||
        info.radius_km!==30||!Array.isArray(info.center)||
        Math.abs(Number(info.center[0])-CENTER[0])>0.001||
        Math.abs(Number(info.center[1])-CENTER[1])>0.001||
        !info.radar||!info.satellite||!info.synchronization||
        !timeFresh(info.generated_at,45)){
        throw Error('Diagnostica non recente o non riconosciuta');
      }
      const radar=info.radar,satellite=info.satellite,sync=info.synchronization;
      const radarText=radar.status==='radar_echo'
        ? 'SRI: precipitazione osservata entro 30 km da Giammoro'+
          (Number.isFinite(Number(radar.max_sri_mm_h))?
            ' · massimo '+Number(radar.max_sri_mm_h).toFixed(2)+' mm/h':'')
        : radar.status==='no_radar_echo'
          ? 'SRI: nessun eco ≥0,25 mm/h entro 30 km, con copertura verificata'
          : 'SRI: copertura o scansione non verificabile';
      const satText=satellite.status==='image_available'
        ? 'MTG IR: immagine '+clock(satellite.time)+' (nessuna classificazione delle nubi)'
        : 'MTG IR: immagine recente non disponibile';
      const syncText=sync.aligned===true
        ? 'Acquisizioni vicine nel tempo: '+Number(sync.difference_minutes).toFixed(1)+' min'
        : 'Orari non allineati: nessun confronto simultaneo';
      node.textContent=radarText+' · '+satText+' · '+syncText+
        ' · MeteoRadar: screenshot esterno non verificato come precipitazione. Nessuna traiettoria o allerta derivata.';
    }catch(_){
      if(node.isConnected)node.textContent=
        'Monitoraggio 30 km non disponibile o non recente: nessun nucleo inferito dalle nubi satellitari.';
    }
  }
  async function loadCalibratedCtth(){
    const node=byId('trajectoryCtthStatus');
    if(!node||lastModel?.demo)return;
    const version=String(lastModel?.data?.meta?.last_check_iso||'');
    try{
      const response=await fetch('satellite_frames/ctth.json?v='+encodeURIComponent(version),{cache:'no-store'});
      if(!response.ok)throw Error('CTTH unavailable');
      const data=await response.json();
      if(!node.isConnected||lastModel?.demo)return;
      if(data?.schema_version==='1.0'&&data.collection==='EO:EUM:DAT:0681'&&
         data.status==='descriptive'&&data.quality==='calibrated_l2_geolocated'&&
         timeFresh(data.diagnostic?.timestamp_latest,45)&&
         Number(data.diagnostic?.sample_count)>=30&&
         Number.isFinite(Number(data.temperature_c))&&
         Number.isFinite(Number(data.cooling_k_per_10min))){
        node.textContent='MTG CTTH L2 verificato · '+clock(data.diagnostic.timestamp_latest)+
          ' · sommità nuvolose mediana '+Number(data.temperature_c).toFixed(1)+' °C'+
          ' · variazione '+Number(data.cooling_k_per_10min).toFixed(2)+
          ' K/10 min. Confronto a coordinate fisse, NON prova di temporale o intensificazione.';
      }else{
        node.textContent='MTG CTTH L2 · '+String(data?.note||'Dati numerici non verificabili').slice(0,200)+
          ' Nessun allarme derivato.';
      }
    }catch(_){
      if(node.isConnected)node.textContent='MTG CTTH L2: servizio numerico non disponibile; nessuna temperatura o tendenza stimata.';
    }
  }
  function satelliteStatus(message){
    const node=byId('trajectorySatelliteStatus');
    if(node)node.textContent=message;
  }
  function updateSatelliteControls(){
    document.querySelectorAll('[data-satellite-view]').forEach(button=>{
      const selected=button.dataset.satelliteView===satelliteView;
      button.setAttribute('aria-pressed',String(selected));
      button.classList.toggle('active',selected);
      button.disabled=!!lastModel?.demo&&button.dataset.satelliteView!=='radar';
    });
    if(lastModel?.demo){
      satelliteStatus('SIMULAZIONE: immagini satellitari reali disattivate.');return;
    }
    const irControls=byId('trajectoryInfraredControls');
    if(irControls)irControls.hidden=satelliteView!=='infrared';
    document.querySelectorAll('[data-ir-frame]').forEach(button=>{
      const idx=Number(button.dataset.irFrame);
      button.disabled=satelliteView!=='infrared'||!infraredManifest?.frames?.[idx];
      button.setAttribute('aria-pressed',String(idx===infraredIndex));
    });
    if(satelliteView==='radar'){
      satelliteStatus('Vista radar SRI: mostra precipitazioni osservate. Le nubi senza pioggia richiedono il satellite.');
    }else if(satelliteView==='infrared'){
      const frame=infraredFrame();
      satelliteStatus(frame
        ? 'MTG FCI IR10,5 µm · '+clock(frame.time)+' · timestamp WMS verificato · immagine visualizzata, non temperatura radiometrica. Nessuna intensificazione convettiva confermata.'
        : 'MTG IR10,5: '+(infraredManifest?.note||'acquisizione e verifica in corso')+
          ' Nessun °C o raffreddamento stimato.');
    }else{
      const meta=SATELLITE_LAYERS[satelliteView];
      satelliteStatus(meta.label+' · richiesta WMS EUMETView. Orario effettivo e freschezza del satellite NON verificati. Nessuna allerta derivata.');
    }
  }
  function updateIntegratedInfo(){
    const node=byId('trajectoryIntegratedInfo'),m=lastModel;
    if(!node||!m)return;
    document.querySelectorAll('[data-integrated-layer]').forEach(button=>{
      const active=!!integrated[button.dataset.integratedLayer];
      button.setAttribute('aria-pressed',String(active));
      button.classList.toggle('active',active);
    });
    if(m.demo){
      node.textContent='SIMULAZIONE DIDATTICA: nuclei inventati; dati reali di fulmini, vento e stazioni esclusi.';
      return;
    }
    const selectedTime=unifiedTime;
    const aligns=value=>selectedTime===null||
      (parseTime(value)!==null&&Math.abs(parseTime(value)-selectedTime)<=SYNC_MS);
    const l=m.data?.lightning||{},fresh=l.status==='ok'&&
      timeFresh(l.observed_at,35)&&aligns(l.observed_at),
      count=Number(l.radii?.['30']?.flash_count);
    const lightning=fresh&&Number.isFinite(count)&&count>=0?
      'Fulmini MTG-LI: '+count+' flash entro 30 km · '+clock(l.observed_at)+
      ' · solo conteggio d’area, nessun punto geografico':
      'Fulmini MTG-LI: dato assente o non recente';
    const wind=m.data?.territory?.metrics?.wind||{},speed=Number(wind.value),from=Number(wind.direction);
    const windValid=timeFresh(m.data?.meta?.last_check_iso,35)&&aligns(m.data?.meta?.last_check_iso)&&
      wind.value!==null&&wind.value!==undefined&&Number.isFinite(speed)&&
      wind.direction!==null&&wind.direction!==undefined&&Number.isFinite(from);
    const windInfo=windValid?
      'Vento territoriale: '+speed.toFixed(1)+' km/h · da '+((from%360+360)%360).toFixed(0)+'° · fonte non puntuale':
      'Vento territoriale: misura o direzione non verificabile';
    const stations=Array.isArray(m.data?.stations)?m.data.stations:[];
    const validStations=stations.filter(st=>st.status==='online'&&st.excluded_from_analysis!==true);
    const stationsInfo='Stazioni disponibili: '+validStations.length+
      ' · coordinate non verificate: nessun punto sulla mappa'+
      (selectedTime!==null?' · dati attuali, NON misure ricostruite all’istante scelto':'');
    const radarFrame=currentFrame();
    const radarInfo=satelliteView!=='radar'
      ? 'Vista satellitare: '+(satelliteView==='infrared'?'IR 10,5 µm':SATELLITE_LAYERS[satelliteView]?.label||'MTG')+
        ' · SRI nascosto; nessuna sincronizzazione implicita'
      : !showRadar
        ? 'SRI: livello nascosto per la vista fulmini'
      : radarFrame&&timeFresh(radarFrame.time,40)
        ? 'SRI osservato: '+clock(radarFrame.time)
        : 'SRI: acquisizione recente non verificabile';
    node.innerHTML='<span>'+esc(radarInfo)+'</span>'+
      '<span>'+esc(integrated.lightning?lightning:'Fulmini: livello nascosto')+'</span>'+
      '<span>'+esc(integrated.wind?windInfo:'Vento: livello nascosto')+'</span>'+
      '<span>'+esc(integrated.stations?stationsInfo:'Stazioni: livello nascosto')+'</span>';
  }
  function drawIntegratedContext(L,m){
    if(m.demo)return;
    const lightning=m.data?.lightning||{};
    const count=Number(lightning.radii?.['30']?.flash_count);
    if(integrated.lightning&&lightning.status==='ok'&&
       timeFresh(lightning.observed_at,35)&&
       (unifiedTime===null||compatibleTime(lightning.observed_at,
           new Date(unifiedTime).toISOString(),5))&&
       Number.isFinite(count)&&count>0){
      // A 30-km aggregate is not a geolocated flash; only draw its observation region.
      if(typeof L.circle==='function'){
        L.circle(CENTER,{radius:30000,color:'#b47b14',weight:2,
          dashArray:'3 9',fillOpacity:0,interactive:true}).addTo(vectors).bindPopup(
          'MTG-LI · '+count+' flash nel raggio di 30 km<br>'+
          'Osservazione: '+clock(lightning.observed_at)+
          '<br>Conteggio aggregato: NON sono note qui le coordinate dei singoli flash.');
      }
    }
    const wind=m.data?.territory?.metrics?.wind||{};
    const from=Number(wind.direction),speed=Number(wind.value);
    if(integrated.wind&&timeFresh(m.data?.meta?.last_check_iso,35)&&
       (unifiedTime===null||compatibleTime(m.data?.meta?.last_check_iso,
         new Date(unifiedTime).toISOString(),5))&&
       wind.direction!==null&&wind.direction!==undefined&&
       wind.value!==null&&wind.value!==undefined&&
       Number.isFinite(from)&&Number.isFinite(speed)&&speed>=0){
      const theta=((from+180)%360)*Math.PI/180;
      const length=Math.min(9,Math.max(3,speed/5));
      const end=[CENTER[0]+Math.cos(theta)*length/111.32,
        CENTER[1]+Math.sin(theta)*length/(111.32*Math.cos(CENTER[0]*Math.PI/180))];
      L.polyline([CENTER,end],{color:'#177d79',weight:4,opacity:.9})
        .addTo(vectors).bindPopup(
          'Vento territoriale (dato di contesto) · '+speed.toFixed(1)+
          ' km/h · provenienza '+((from%360+360)%360).toFixed(0)+'°'+
          '<br>La freccia indica dove soffia, NON la traiettoria delle nubi.');
      L.circleMarker(end,{radius:4,color:'#fff',weight:2,
        fillColor:'#177d79',fillOpacity:1}).addTo(vectors);
    }
  }
  function updateLiveLegend(){
    const node=byId('trajectoryLiveLegend'),scale=byId('trajectoryIntensityLegend');
    if(!node||!lastModel)return;
    const m=lastModel,frame=currentFrame();
    const forecast=forecastHorizon>0&&projectionRows().some(p=>Number(p.horizon_minutes)===forecastHorizon);
    const radarVisible=satelliteView==='radar'&&showRadar&&!m.demo&&!forecast&&!!frame;
    const measured=radarVisible&&Number.isFinite(Number(frame.echo_pixels))&&Number(frame.echo_pixels)>0;
    if(scale)scale.hidden=!measured;
    let items=['<span><i style="background:#147f62"></i>Giammoro · raggio 30 km</span>'];
    if(m.demo){
      items.push('<span>SIMULAZIONE · nessun dato meteo reale</span>');
    }else if(viewFocus==='lightning'){
      items.push('<span>Vista fulmini MTG-LI: conteggio in area 30 km; nessuna posizione geografica puntuale</span>');
    }else if(forecast){
      items.push('<span><i style="background:#125f91"></i>Proiezione +'+forecastHorizon+' min · sperimentale, NON osservata</span>');
    }else if(satelliteView==='infrared'){
      const ir=infraredFrame();
      items.push('<span>'+ (ir?'MTG IR osservato · '+esc(clock(ir.time)):'MTG IR non disponibile all’istante')+'</span>');
      if(compareAligned&&frame&&ir)
        items.push('<span><i style="background:#2a9b66"></i>SRI osservato sovrapposto · '+esc(clock(frame.time))+'</span>');
    }else if(satelliteView!=='radar'){
      items.push('<span>Nuvole MTG · orario WMS non verificato</span>');
    }else if(!radarVisible){
      items.push('<span>SRI: immagine assente o disattivata</span>');
    }else if(measured){
      items.push('<span><i style="background:#2a9b66"></i>Precipitazione SRI osservata · '+esc(clock(frame.time))+'</span>');
    }else if(Number(frame.echo_pixels)===0&&Number(frame.coverage_fraction)>=0.7){
      items.push('<span>SRI: nessun eco ≥0,25 mm/h nell’area rappresentata</span>');
    }else{
      items.push('<span>SRI: pioggia non verificabile in questo fotogramma</span>');
    }
    const radarMatchResult=radarVisible?radarMatch(m):{status:'none'};
    if(integrated.nuclei&&radarVisible&&m.tr?.status==='detected'&&m.cells?.length&&
      (radarMatchResult.status==='current'||radarMatchResult.status==='history')){
      items.push('<span><i style="background:#e56a10"></i>Centri di nuclei SRI · '+m.cells.length+'</span>');
    }
    if(integrated.nuclei&&radarVisible&&m.weakEchoes?.length&&
      compatibleTime(frame.time,m.weakEchoTimestamp))
      items.push('<span><i style="background:#ffd08a"></i>Echi deboli non tracciabili · '+m.weakEchoes.length+'</span>');
    const movement=Number(m.motion?.direction_deg),speed=Number(m.motion?.speed_kmh);
    if(integrated.nuclei&&radarVisible&&m.validated&&
       radarMatchResult.status==='current'&&Number.isFinite(movement)&&
       Number.isFinite(speed)&&speed>0){
      const compass=['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSO','SO','OSO','O','ONO','NO','NNO'];
      const bearing=compass[Math.round((((movement%360)+360)%360)/22.5)%16];
      const tendency=m.motion.approaching===true?'si avvicina':
        Number(m.motion.approach_rate_kmh)<-3?'si allontana':'transito non diretto';
      items.push('<span><i style="background:#125f91"></i>Movimento validato verso '+bearing+
        ' · '+speed.toFixed(0)+' km/h · '+tendency+'</span>');
    }
    const lightning=m.data?.lightning;
    if(integrated.lightning&&lightning?.status==='ok'&&
       timeFresh(lightning.observed_at,35)&&
       (unifiedTime===null||compatibleTime(lightning.observed_at,new Date(unifiedTime).toISOString(),5))&&
       Number.isFinite(Number(lightning.radii?.['30']?.flash_count))){
      const n=Number(lightning.radii['30'].flash_count);
      items.push('<span>'+n+' flash MTG-LI · conteggio nel raggio 30 km</span>');
    }
    node.innerHTML=items.join('');
  }
  function updateCaption(){
    const el=byId('trajectoryRadarFrameLabel');
    const slider=byId('trajectoryRadarTimeline');
    const play=byId('trajectoryRadarPlay');
    const toggle=byId('trajectoryRadarToggle');
    const frames=manifest?.frames||[];
    if(slider){slider.min='0';slider.max=String(Math.max(0,frames.length-1));
      slider.value=String(Math.max(0,frameIndex));
      slider.disabled=frames.length<2||!!lastModel?.demo;}
    if(play){play.disabled=frames.length<2||!!lastModel?.demo;
      play.textContent=playing===null?'Riproduci radar':'Pausa';}
    if(toggle){toggle.disabled=(frames.length===0&&!reserve())||!!lastModel?.demo;
      toggle.textContent=showRadar?'Radar: visibile':'Radar: nascosto';
      toggle.setAttribute('aria-pressed',String(showRadar));}
    if(!el)return;
    if(lastModel?.demo){el.textContent='SIMULAZIONE: fotogrammi radar reali nascosti. I nuclei sono inventati.';return;}
    if(viewFocus==='lightning'){
      const lightning=lastModel?.data?.lightning||{};
      const count=Number(lightning.radii?.['30']?.flash_count);
      el.textContent=lightning.status==='ok'&&timeFresh(lightning.observed_at,35)&&
        Number.isFinite(count)?
        'MTG-LI: '+count+' flash osservati entro 30 km · '+clock(lightning.observed_at)+
          ' · non localizzati individualmente':
        'MTG-LI: dato non disponibile o non recente; nessuna assenza di fulmini dedotta.';
      return;
    }
    if(satelliteView==='infrared'){
      const ir=infraredFrame();
      el.textContent=ir?'SATELLITE MTG IR10,5 osservato · '+clock(ir.time)+
        ' · timestamp WMS controllato; NON temperatura in °C'
        :'SATELLITE MTG IR10,5 non disponibile: nessuna osservazione verificata';
      return;
    }
    if(reserve()&&showRadar){el.textContent='RainViewer · mosaico generato alle '+clock(new Date(reserve()*1000).toISOString())+' · solo consultazione, copertura locale non verificata.';return;}
    if(!frames.length&&satelliteView==='radar'){el.textContent='Radar-DPC: fotogrammi non disponibili o non verificati. La mappa mostra soltanto i punti di tracking; la copertura radar non è verificabile.';return;}
    if(forecastHorizon && projectionRows().some(p=>Number(p.horizon_minutes)===forecastHorizon)){
      el.textContent='PROIEZIONE SPERIMENTALE: il radar osservato è nascosto per evitare confusione. '+
        'Torna su Osservato per consultare i fotogrammi originali.';
      return;
    }
    if(satelliteView!=='radar'){
      const infrared=satelliteView==='infrared';
      const frame=infrared?infraredFrame():null;
      el.textContent=infrared
        ? (frame?'SATELLITE MTG IR10,5 osservato · '+clock(frame.time)+
            ' · timestamp dichiarato dal WMS e PNG verificato; NON temperatura in °C'
            :'SATELLITE MTG IR10,5 non disponibile: nessuna osservazione satellitare verificata')
        : 'SATELLITE MTG '+SATELLITE_LAYERS[satelliteView]?.label+
          ' · il radar SRI e le proiezioni sono nascosti. Ora acquisizione satellitare non verificata.';
      return;
    }
    const frame=currentFrame();
    if(!frame){
      el.textContent='SRI: nessun fotogramma radar compatibile (±5 min) con l’istante selezionato. '+
        'Nessuna precipitazione radar o nucleo dedotto in assenza del dato.';
      return;
    }
    const age=timeFresh(frame.time,40);
    const latest=timeFresh(frames[frames.length-1]?.time,40);
    const gaps=frames.length>1?frames.slice(1).some((f,i)=>parseTime(f.time)-parseTime(frames[i].time)>11*60000):false;
    const match=radarMatch(lastModel);
    el.textContent='SRI osservato · '+clock(frame.time)+' · fotogramma '+(frames.indexOf(frame)+1)+'/'+frames.length+
      (age&&latest?' · recente':' · ARCHIVIO NON RECENTE')+
      (gaps?' · alcuni intervalli mancanti':'')+
      (showRadar?'':' · overlay disattivato')+
      (match.status==='history'?' · centro storico sincronizzato (±4 min)':
       match.status==='current'?' · centro recente sincronizzato (±4 min)':
       ' · ORARI NON COINCIDENTI: nessun centro sovrapposto')+
      '. I centroidi sono osservazioni separate.';
  }
  function fitAndDraw(){
    if(!map||!vectors||!lastModel)return;
    vectors.clearLayers();
    const L=window.L,m=lastModel;
    corridor(L,m);
    // The user's operational observation footprint, not an alert boundary.
    if(typeof L.circle==='function'){
      L.circle(CENTER,{radius:30000,color:'#147f62',weight:2,
        opacity:.75,fillColor:'#147f62',fillOpacity:.035,
        dashArray:'7 7',interactive:false}).addTo(vectors);
    }
    if(satelliteView!=='radar'){
      drawIntegratedContext(L,m);
      L.circleMarker(CENTER,{radius:17,color:'#147f62',weight:0,
        fillColor:'#147f62',fillOpacity:.22,interactive:false}).addTo(vectors);
      L.circleMarker(CENTER,{radius:8,color:'#fff',weight:3,
        fillColor:'#147f62',fillOpacity:1}).addTo(vectors)
        .bindPopup('Giammoro · riferimento geografico; immagine MTG non validata temporalmente');
      return;
    }
    L.circleMarker(CENTER,{radius:17,color:'#147f62',weight:0,
      fillColor:'#147f62',fillOpacity:.22,interactive:false}).addTo(vectors);
    const reference=L.circleMarker(CENTER,{
      radius:8,color:'#fff',weight:3,fillColor:'#147f62',fillOpacity:1
    }).addTo(vectors);
    reference.bindPopup('<strong>Giammoro</strong><br>Punto di riferimento, non osservazione di pioggia');
    drawIntegratedContext(L,m);
    if(!integrated.nuclei)return;
    // A selected shared time without an SRI scan is not permission to draw
    // nuclei from a different (usually newer) radar observation.
    if(!m.demo&&unifiedTime!==null&&!currentFrame())return;
    // Never draw observed centroid tracks over forecast imagery. Direction
    // arrows are independent *derived* local flow vectors, never observations.
    if(forecastHorizon&&projectionRows().some(p=>Number(p.horizon_minutes)===forecastHorizon)){
      const spatial=manifest?.spatial_nowcast||{};
      if(spatial.method==='farneback_component_advection_v1'){
        (Array.isArray(spatial.vectors)?spatial.vectors:[]).slice(0,12).forEach(v=>{
          const lat=Number(v.lat),lon=Number(v.lon),bearing=Number(v.bearing_deg);
          const speed=Number(v.speed_kmh);
          if(!Number.isFinite(lat+lon+bearing+speed)||speed<=0||speed>100||
             !validPoint({lat,lon}))return;
          const km=Math.min(9,Math.max(3,speed/6));
          const rad=bearing*Math.PI/180;
          const end=[lat+km*Math.cos(rad)/111.32,
                     lon+km*Math.sin(rad)/(111.32*Math.cos(lat*Math.PI/180))];
          L.polyline([[lat,lon],end],{color:'#07548c',weight:4,opacity:.9,dashArray:'6 6'})
            .addTo(vectors).bindPopup(
              'Vettore sperimentale optical flow · '+speed.toFixed(1)+' km/h'+
              ' · direzione '+bearing.toFixed(0)+'° · non previsione d\'impatto');
          L.circleMarker([lat,lon],{radius:6,color:'#fff',weight:2,
            fillColor:'#07548c',fillOpacity:1}).addTo(vectors);
          L.circleMarker(end,{radius:3,color:'#07548c',weight:1,
            fillColor:'#fff',fillOpacity:1}).addTo(vectors);
        });
      }
      return;
    }
    const frame=currentFrame();
    const match=radarMatch(m);
    // Historical cursor and radar carousel are separate controls: never draw a
    // currently observed centroid on an incompatible or historical radar frame.
    const manualHistory=!m.onLast && m.p?.isTracked;
    const radarMismatch=!!frame && match.status==='mismatch';
    const radarIsHistorical=!!frame && match.status==='history';
    let history=(Array.isArray(m.history)?m.history:[]).filter(validPoint);
    if(frame && !m.demo){
      const limit=parseTime(frame.time);
      history=history.filter(p=>parseTime(p.timestamp)<=limit+4*60000);
    }
    if(manualHistory && Number.isInteger(m.selectedFrame) && m.selectedFrame>=0)
      history=history.filter(p=>parseTime(p.timestamp)<=parseTime(m.history[m.selectedFrame]?.timestamp));
    // When the map shows a radar frame, the track only displays points actually
    // acquired by then. If none matches the frame, suppress the track entirely.
    if(radarMismatch)history=[];
    // Historical radar frames never receive future centroid positions.
    if(history.length>1 && m.p?.isTracked){
      L.polyline(history.map(p=>[p.lat,p.lon]),{
        color:'#7742a4',weight:5,dashArray:'8 6',opacity:.95
      }).addTo(vectors).bindPopup('Percorso osservato: centri del medesimo track, non area del nucleo.');
      history.forEach((point,i)=>{
        const isCurrent=i===history.length-1;
        L.circleMarker([point.lat,point.lon],{
          radius:isCurrent?7:5,weight:2,color:'#fff',
          fillColor:isCurrent?'#7742a4':'#9b76b7',fillOpacity:1
        }).addTo(vectors).bindPopup(
          (m.demo?'SIMULAZIONE · ':'')+'Posizione '+(i+1)+'/'+history.length+
          ' · '+clock(point.timestamp)+' · centro del nucleo');
      });
    }
    // Echoes weaker than the tracking threshold remain separately visible.
    // A selected historical radar frame must never inherit later echoes.
    const radarAligned=!!m.weakEchoTimestamp &&
      (!frame||compatibleTime(frame.time,m.weakEchoTimestamp));
    if(!m.demo && radarAligned && m.onLast){
      // No forecast is drawn from these unconfirmed regions.
      (Array.isArray(m.weakEchoes)?m.weakEchoes:[]).filter(validPoint).slice(0,20)
        .forEach((p)=>{
          L.circleMarker([Number(p.lat),Number(p.lon)],{
            radius:Math.min(13,Math.max(7,Math.sqrt(Number(p.pixels)||3)+2)),
            color:'#c66d14',weight:3,dashArray:'4 4',
            fillColor:'#ffd08a',fillOpacity:.30,
          }).addTo(vectors).bindPopup(
            'Eco radar SRI debole osservato · NON nucleo tracciato'+
            '<br>Picco '+Number(p.peak_value).toFixed(2)+' mm/h'+
            '<br>Distanza da Giammoro: '+Number(p.distance_km).toFixed(1)+' km'+
            '<br>Non produce velocità, direzione o ETA'
          );
        });
    }
    const selected=m.p;
    let active=selected&&validPoint(selected)?m.point||selected:null;
    if(frame && !m.demo){
      active=match.point&&validPoint(match.point)?match.point:null;
    }
    if(manualHistory)active=m.point&&validPoint(m.point)?m.point:null;
    // Display all candidates only in live radar view, not in historical replay.
    if(!m.demo && !radarIsHistorical && !radarMismatch && !manualHistory){
      (Array.isArray(m.cells)?m.cells:[]).filter(validPoint).slice(0,6).forEach((p,i)=>{
        if(i===0)L.circleMarker([p.lat,p.lon],{radius:19,color:'#e56a10',
          weight:0,fillColor:'#ff9c36',fillOpacity:.24,interactive:false}).addTo(vectors);
        const current=L.circleMarker([p.lat,p.lon],{
          radius:i===0?10:7,color:'#fff',weight:3,
          fillColor:i===0?'#e56a10':'#347da8',fillOpacity:1
        }).addTo(vectors);
        current.bindPopup('Centro radar '+(i+1)+' (non area di pioggia) · '+
          (i===0?'track principale':'cella secondaria')+'<br>Riferito a '+clock(m.tr.timestamp));
      });
    }else if(m.demo){
      const demoCells=(Array.isArray(m.cells)?m.cells:[]).filter(validPoint).slice(0,6);
      demoCells.forEach((p,i)=>{
        const displayed=i===0&&active&&validPoint(active)?active:p;
        L.circleMarker([displayed.lat,displayed.lon],{radius:7,color:'#fff',weight:2,
          fillColor:'#ba6e31',fillOpacity:.95}).addTo(vectors)
          .bindPopup('SIMULAZIONE DIDATTICA · nucleo inventato '+(i+1));
      });
    }else if(active&&validPoint(active)&&!radarMismatch){
      L.circleMarker([active.lat,active.lon],{radius:19,color:'#e56a10',weight:0,
        fillColor:'#ff9c36',fillOpacity:.24,interactive:false}).addTo(vectors);
      L.circleMarker([active.lat,active.lon],{radius:10,color:'#fff',weight:3,
        fillColor:'#e56a10',fillOpacity:1}).addTo(vectors)
        .bindPopup('Centro del track osservato alle '+clock(active.timestamp)+
          ' · non è il nucleo radar completo');
    }
    if(active&&validPoint(active)&&m.validated&&!radarIsHistorical&&!radarMismatch&&!manualHistory&&
       (!frame||match.status==='current')){
      // A clearly distinguishable observed direction, before the dashed hypothetical projection.
      const angle=Number(m.motion.direction_deg)*Math.PI/180;
      const arrowKm=Math.min(8,Math.max(3,Number(m.motion.speed_kmh)/6));
      const arrowEnd=[
        Number(active.lat)+arrowKm*Math.cos(angle)/111.32,
        Number(active.lon)+arrowKm*Math.sin(angle)/
          (111.32*Math.cos(Number(active.lat)*Math.PI/180))
      ];
      const names=['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSO','SO','OSO','O','ONO','NO','NNO'];
      const deg=((Number(m.motion.direction_deg)%360)+360)%360;
      const compass=names[Math.round(deg/22.5)%16];
      const tendency=m.motion.approaching===true?'in avvicinamento':
        Number(m.motion.approach_rate_kmh)<-3?'in allontanamento':'transito non diretto';
      L.polyline([[active.lat,active.lon],arrowEnd],{
        color:'#125f91',weight:5,opacity:.95
      }).addTo(vectors).bindPopup(
        (m.demo?'SIMULAZIONE · ':'')+'Movimento radar verificato verso '+compass+
        ' · '+Number(m.motion.speed_kmh).toFixed(0)+' km/h · '+tendency+
        '<br>Direzione del nucleo, NON previsione di arrivo di pioggia');
      const tip=arrowEnd,rotation=Number(m.motion.direction_deg)-90;
      if(typeof L.marker==='function'&&typeof L.divIcon==='function'){
        L.marker([Number(active.lat),Number(active.lon)],{interactive:false,
          icon:L.divIcon({className:'trajectory-motion-icon',
            html:'<span>Verso '+compass+' · '+tendency+'</span>',
            iconSize:[1,1],iconAnchor:[0,26]})}).addTo(vectors);
      }
      L.marker(tip,{interactive:false,icon:L.divIcon({
        className:'trajectory-direction-icon',
        html:'<span style="transform:rotate('+rotation+'deg)">➤</span>',
        iconSize:[30,30],iconAnchor:[15,15]
      })}).addTo(vectors);

      const theta=Number(m.motion.direction_deg)*Math.PI/180;
      const km=Number(m.motion.speed_kmh)*.5;
      const lat=Number(active.lat)+km*Math.cos(theta)/111.32;
      const lon=Number(active.lon)+km*Math.sin(theta)/
        (111.32*Math.cos(Number(active.lat)*Math.PI/180));
      if(Number.isFinite(lat)&&Number.isFinite(lon)){
        const end=[lat,lon],start=[Number(active.lat),Number(active.lon)];
        L.polyline([start,end],{color:'#125f91',weight:3,dashArray:'7 7'})
          .addTo(vectors).bindPopup('Estrapolazione lineare +30 min, NON previsione di impatto');
        L.circleMarker(end,{radius:4,color:'#125f91',fillColor:'#125f91',
          fillOpacity:1}).addTo(vectors)
          .bindPopup('Punto ipotetico a 30 min, traiettoria non garantita');
      }
    }
  }
  function updateOverlay(){
    if(!map||!window.L)return;
    if(overlay){map.removeLayer(overlay);overlay=null;}
    if(satelliteOverlay){map.removeLayer(satelliteOverlay);satelliteOverlay=null;}
    if(satelliteView!=='radar'&&!lastModel?.demo){
      if(satelliteView==='infrared'){
        const frame=infraredFrame(),bounds=infraredManifest?.bounds;
        if(frame&&Array.isArray(bounds)&&bounds.length===4){
          satelliteOverlay=window.L.imageOverlay(frame.file,
            [[bounds[0],bounds[1]],[bounds[2],bounds[3]]],
            {opacity:.88,interactive:false,alt:'MTG IR10,5 visualizzazione osservata '+clock(frame.time),
              pane:map.getPane?.('trajectorySatellite')?'trajectorySatellite':undefined}).addTo(map);
          satelliteOverlay.on?.('error',()=>{
            satelliteStatus('Il PNG MTG IR10,5 non è caricabile: osservazione satellitare non verificabile.');
          });
        }
        const radar=currentFrame(),radarBounds=manifest?.bounds;
        if(compareAligned&&showRadar&&frame&&radar&&Array.isArray(radarBounds)&&radarBounds.length===4){
          overlay=window.L.imageOverlay(radar.file,
            [[radarBounds[0],radarBounds[1]],[radarBounds[2],radarBounds[3]]],
            {opacity:.68,interactive:false,alt:'CONFRONTO SRI '+clock(radar.time)+
              ' su MTG IR '+clock(frame.time),
              pane:map.getPane?.('trajectoryComparisonRadar')?'trajectoryComparisonRadar':undefined}).addTo(map);
        }else if(compareAligned){
          compareAligned=false;
        }
        fitAndDraw();updateCaption();updateSpatialStatus();updateSatelliteControls();updateIntegratedInfo();updateUnifiedTimeline();updateLiveLegend();return;
      }
      const config=SATELLITE_LAYERS[satelliteView];
      if(config&&typeof window.L.tileLayer?.wms==='function'){
        satelliteOverlay=window.L.tileLayer.wms(MTG_WMS,{
          layers:config.layer,styles:'',format:'image/png',transparent:true,
          version:'1.1.1',opacity:.87,attribution:'MTG FCI © EUMETSAT',
          pane:map.getPane?.('trajectorySatellite')?'trajectorySatellite':undefined,
          updateWhenIdle:true
        });
        satelliteOverlay.on?.('tileerror',()=>{
          satelliteStatus('EUMETView WMS: caricamento non verificabile o errore. Consultare il prodotto ufficiale; nessuna osservazione satellitare confermata.');
        });
        satelliteOverlay.addTo(map);
      }else satelliteStatus('WMS satellitare non supportato dalla cartografia caricata. Aprire il visualizzatore ufficiale EUMETView.');
      fitAndDraw();updateCaption();updateSpatialStatus();updateSatelliteControls();updateIntegratedInfo();updateUnifiedTimeline();updateLiveLegend();
      return;
    }
    const frame=currentFrame(),bounds=manifest?.bounds;
    const projected=projectionRows().find(p=>Number(p.horizon_minutes)===forecastHorizon);
    const image=projected||frame;
    const rv=reserve();
    if(rv&&showRadar){
      overlay=window.L.tileLayer('https://tilecache.rainviewer.com'+manifest.reserve_path+'/256/{z}/{x}/{y}/2/1_0.png',{
        maxNativeZoom:7,maxZoom:17,opacity:.75,attribution:'Weather data by <a href="https://www.rainviewer.com/">RainViewer</a>'
      }).addTo(map);
      const tiles=overlay;
      tiles.on?.('tileerror',()=>{
        if(overlay!==tiles)return;
        map.removeLayer(tiles);overlay=null;manifest.reserve_time=null;updateCaption();
      });
    }
    if((projected||showRadar)&&!lastModel?.demo&&image&&Array.isArray(bounds)&&bounds.length===4){
      overlay=window.L.imageOverlay(image.file,[[bounds[0],bounds[1]],[bounds[2],bounds[3]]],{
        opacity:projected?.95:.82,interactive:false,
        alt:projected?'PROIEZIONE SPERIMENTALE non osservata +'+forecastHorizon+' min':'SRI osservato '+clock(frame.time),
        pane:map.getPane?.('trajectoryRadar')?'trajectoryRadar':undefined
      }).addTo(map);
      overlay.bringToBack?.();
      overlay.on?.('error',()=>{
        if(byId('trajectoryRadarFrameLabel'))byId('trajectoryRadarFrameLabel').textContent=
          'Immagine radar non caricabile: mostrare solo posizione e consultare Radar-DPC ufficiale.';
      });
    }
    fitAndDraw();
    updateCaption();
    updateSpatialStatus();
    updateSatelliteControls();
    updateIntegratedInfo();
    updateUnifiedTimeline();
    updateLiveLegend();
  }
  function attachControls(){
    document.querySelectorAll('[data-integrated-layer]').forEach(button=>{
      button.addEventListener('click',()=>{
        const key=button.dataset.integratedLayer;
        if(!Object.prototype.hasOwnProperty.call(integrated,key))return;
        integrated[key]=!integrated[key];
        if(map)fitAndDraw();
        updateIntegratedInfo();
        updateLiveLegend();
      });
    });
    const play=byId('trajectoryRadarPlay'),slider=byId('trajectoryRadarTimeline'),
      toggle=byId('trajectoryRadarToggle');
    byId('trajectoryUnifiedSlider')?.addEventListener('input',event=>{
      const ticks=unifiedTicks();
      const chosen=ticks[Number(event.target.value)];
      if(chosen!==undefined)selectTime(chosen);
    });
    byId('trajectoryUnifiedPlay')?.addEventListener('click',()=>{
      if(lastModel?.demo||forecastHorizon!==0)return;
      if(unifiedPlay){pause();updateUnifiedTimeline();return;}
      const ticks=unifiedTicks();
      if(ticks.length<2)return;
      pause();unifiedPlay=true;
      const at=ticks.indexOf(unifiedTime);
      let index=at<0?0:at;
      unifiedTime=ticks[index];
      frameIndex=(manifest?.frames||[]).indexOf(nearestAt(manifest?.frames||[],unifiedTime));
      infraredIndex=(infraredManifest?.frames||[]).indexOf(nearestAt(infraredManifest?.frames||[],unifiedTime));
      playing=setInterval(()=>{
        if(!document.body.classList.contains('mode-expert')||lastModel?.demo){
          pause();updateUnifiedTimeline();return;
        }
        index=(index+1)%ticks.length;
        unifiedTime=ticks[index];
        frameIndex=(manifest?.frames||[]).indexOf(nearestAt(manifest?.frames||[],unifiedTime));
        infraredIndex=(infraredManifest?.frames||[]).indexOf(nearestAt(infraredManifest?.frames||[],unifiedTime));
        updateOverlay();
      },1250);
      updateOverlay();
    });
    byId('trajectoryUnifiedCompare')?.addEventListener('click',()=>{
      if(satelliteView!=='infrared'||!currentFrame()||!infraredFrame()||lastModel?.demo)return;
      compareAligned=!compareAligned;
      updateOverlay();
    });
    document.querySelectorAll('[data-satellite-view]').forEach(button=>{
      button.addEventListener('click',()=>{
        const view=button.dataset.satelliteView;
        if(view!=='radar'&&view!=='infrared'&&!SATELLITE_LAYERS[view])return;
        if(lastModel?.demo&&view!=='radar')return;
        satelliteView=view;
        viewFocus=view==='radar'?'rain':'clouds';
        pause();forecastHorizon=0;compareAligned=false;
        window.radar2SetActiveFocus?.(viewFocus);
        updateOverlay();
        if(view==='infrared'){
          loadInfrared().then(()=>{
            if(satelliteView==='infrared'&&document.getElementById('trajectoryGeoMap'))updateOverlay();
          });
        }
      });
    });
    document.querySelectorAll('[data-ir-frame]').forEach(button=>{
      button.addEventListener('click',()=>{
        if(satelliteView!=='infrared')return;
        const idx=Number(button.dataset.irFrame);
        if(!infraredManifest?.frames?.[idx])return;
        infraredIndex=idx;
        const row=infraredManifest.frames[idx];
        if(row&&parseTime(row.time)!==null)unifiedTime=parseTime(row.time);
        updateOverlay();
      });
    });
    play?.addEventListener('click',()=>{
      if(lastModel?.demo||!manifest?.frames||manifest.frames.length<2)return;
      if(playing!==null){pause();return;}
      satelliteView='radar';forecastHorizon=0;compareAligned=false;
      unifiedTime=null;
      if(frameIndex>=manifest.frames.length-1)frameIndex=-1;
      playing=setInterval(()=>{
        if(!document.body.classList.contains('mode-expert')||lastModel?.demo){pause();return;}
        frameIndex=(frameIndex+1)%manifest.frames.length;
        unifiedTime=parseTime(manifest.frames[frameIndex].time);
        updateOverlay();
      },1000);
      updateCaption();
    });
    slider?.addEventListener('input',()=>{
      pause();satelliteView='radar';forecastHorizon=0;compareAligned=false;
      frameIndex=Number(slider.value);
      unifiedTime=parseTime(manifest?.frames?.[frameIndex]?.time);
      updateOverlay();
    });
    toggle?.addEventListener('click',()=>{
      pause();satelliteView='radar';forecastHorizon=0;compareAligned=false;showRadar=!showRadar;updateOverlay();
    });
    document.querySelectorAll('[data-spatial-horizon]').forEach(button=>{
      button.addEventListener('click',()=>{
        const horizon=Number(button.dataset.spatialHorizon);
        if(horizon&&!projectionRows().some(p=>Number(p.horizon_minutes)===horizon))return;
        if(lastModel?.demo&&horizon)return;
        pause();satelliteView='radar';forecastHorizon=horizon;compareAligned=false;
        if(horizon>0)unifiedTime=parseTime(manifest?.frames?.[manifest.frames.length-1]?.time);
        updateOverlay();
      });
    });
  }
  function teardownStaleMap(node){
    if(map && mapNode!==node){
      try{map.remove();}catch(_){}
      map=null;mapNode=null;overlay=null;satelliteOverlay=null;vectors=null;
    }
  }
  function createMap(node){
    teardownStaleMap(node);
    if(map)return;
    const L=window.L;
    mapNode=node;
    map=L.map(node,{scrollWheelZoom:false,preferCanvas:true}).setView(CENTER,10);
    L.tileLayer(OSM,{
      maxZoom:17,attribution:'&copy; OpenStreetMap contributors'
    }).addTo(map);
    map.attributionControl?.addAttribution?.('SRI: Radar-DPC · CC BY-SA 4.0');
    const radarPane=map.createPane?.('trajectoryRadar');
    if(radarPane){radarPane.style.zIndex='350';radarPane.style.pointerEvents='none';}
    const satellitePane=map.createPane?.('trajectorySatellite');
    if(satellitePane){satellitePane.style.zIndex='360';satellitePane.style.pointerEvents='none';}
    const pairedPane=map.createPane?.('trajectoryComparisonRadar');
    if(pairedPane){pairedPane.style.zIndex='370';pairedPane.style.pointerEvents='none';}
    vectors=L.layerGroup().addTo(map);
    // Start at the 30 km operational observation area; users can freely zoom out.
    fitArea(mapRadiusKm);
    window.setTimeout(()=>map?.invalidateSize?.(),0);
  }
  async function show(){
    const node=byId('trajectoryGeoMap');
    if(!node||!document.body?.classList.contains('mode-expert'))return;
    const token=++generation;
    styles();
    attachControls();
    try{
      await ensureLeaflet();
      if(token!==generation||!node.isConnected||
         !document.body?.classList.contains('mode-expert'))return;
      createMap(node);
      updateOverlay();
    }catch(_){
      if(node.isConnected)node.innerHTML='<div data-map-issue>La mappa esterna non si carica. Lo schema dei nuclei sottostante resta consultabile. <a href="'+SOURCE+'" target="_blank" rel="noopener noreferrer">Radar ufficiale</a>.</div>';
      updateCaption();
    }
    if(!manifest || version!==String(lastModel?.data?.meta?.last_check_iso||'')){
      await loadFrames();
      if(token===generation&&node.isConnected){
        if(map)updateOverlay();
        else updateCaption();
      }
    }
    // Prefetch only timestamp-validated IR frames so a single timeline can
    // show both verified sources without a manual satellite-button click.
    if(!lastModel?.demo){
      loadInfrared().then(()=>{
        if(token===generation&&node.isConnected){
          if(map)updateOverlay();
          else updateUnifiedTimeline();
        }
      });
    }
  }
  window.renderTrajectoryMap=m=>{
    lastModel=m;
    pause();
    if(m.demo){viewFocus='rain';satelliteView='radar';frameIndex=manifest?.frames?.length-1||-1;}
    // Existing trajectory rendering replaces its innerHTML; map must be remounted.
    const node=byId('trajectoryGeoMap');
    teardownStaleMap(node);
    updateCaption();
    updateIntegratedInfo();
    updateLiveLegend();
    show();
    loadCalibratedCtth();
    loadStraitComparison();
  };
  // Only render in the Analisi view. Destroy animation when user changes sections.
  document.addEventListener('click',event=>{
    const btn=event.target.closest?.('.mode-btn');
    if(!btn)return;
    pause();
    if(btn.id==='expertBtn'){
      window.setTimeout(()=>show(),80);
    }
  },true);
})();
