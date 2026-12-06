(() => {
  'use strict';
  // Loaded only by the existing static-site bundling pipeline.
  const byId = id => document.getElementById(id);
  const esc = value => String(value ?? '—').replace(/[&<>"']/g, ch =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;','\'':'&#39;'}[ch]));
  const number = value => {
    if(value===null||value===undefined||value===''||typeof value==='boolean')return null;
    const n=Number(value);return Number.isFinite(n)?n:null;
  };
  const timeLabel = value => {
    const ms=Date.parse(value||'');
    return Number.isFinite(ms) ? new Intl.DateTimeFormat('it-IT',{
      day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',timeZone:'Europe/Rome'
    }).format(new Date(ms)) : 'Orario non verificabile';
  };
  const labelAge = minutes => minutes<1?'meno di 1 min':Math.floor(minutes)+' min';
  const VALID_AGE_MS = 30*60000, PAGE_AGE_MS = 35*60000;
  const CENTER=[38.2018,15.31816];
  const BOUNDS=[[38.07,15.07],[38.52,15.61]];
  const TILE='https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';
  const CSS='https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
  const JS='https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
  let leafletPromise=null, map=null, mapGeneration=0;
  let mapStatus={status:'idle',checked_at:null};
  function updateMapStatus(status) {
    if(mapStatus.status===status)return;
    mapStatus={status,checked_at:new Date().toISOString()};
    window.renderMaritimeObservatoryHealth?.();
  }
  window.getMaritimeMapStatus=()=>({...mapStatus});
  let latest=null, typeFilter='all', nameFilter='';
  let remoteSnapshot=null, requestedAt=0, loading=false;
  const REMOTE_URL='https://ais.openwaters.io/v1/vessels?bbox=38.07%2C15.07%2C38.52%2C15.61&max_age=30m&kind=vessel';
  const VALID_POSITIONS=new Set(['PositionReport','StandardClassBPositionReport',
    'ExtendedClassBPositionReport','LongRangeAisBroadcastMessage']);
  function permittedSource(value){
    return typeof value==='string' && ['station:','udp:','mmsi:'].some(prefix=>value.startsWith(prefix));
  }
  function remoteFeature(feature){
    const p=feature?.properties||{},g=feature?.geometry||{};
    const coords=g.type==='Point'&&Array.isArray(g.coordinates)?g.coordinates:[];
    const lat=number(coords[1]),lon=number(coords[0]),seen=Date.parse(p.seen||'');
    const mmsi=String(p.mmsi??'');
    if(!permittedSource(p.source)||p.kind!=='vessel'||!VALID_POSITIONS.has(p.msg_type)||
      !/^\d{9}$/.test(mmsi)||lat===null||lon===null||!Number.isFinite(seen)||
      lat<BOUNDS[0][0]||lat>BOUNDS[1][0]||lon<BOUNDS[0][1]||lon>BOUNDS[1][1]||
      Date.now()-seen>VALID_AGE_MS||seen-Date.now()>5*60000)return null;
    const type=number(p.type);
    const typeCode=type!==null&&type>=0&&type<=99?Math.trunc(type):null;
    let typeLabel='Altro / non classificato';
    if(typeCode!==null&&typeCode>=60&&typeCode<70)typeLabel='Passeggeri / traghetto';
    else if(typeCode!==null&&typeCode>=70&&typeCode<80)typeLabel='Mercantile';
    else if(typeCode!==null&&typeCode>=80&&typeCode<90)typeLabel='Petroliera / cisterna';
    else if(typeCode===30)typeLabel='Pesca';
    else if(typeCode===36)typeLabel='Vela';
    else if(typeCode===37)typeLabel='Diporto';
    const sog=number(p.sog),cog=number(p.cog);
    return {mmsi,name:String(p.name||'').trim().slice(0,70)||null,
      ship_type:typeCode,type_label:typeLabel,latitude:lat,longitude:lon,
      speed_kn:sog!==null&&sog>=0&&sog<=102.2?sog:null,
      course_deg:cog!==null&&cog>=0&&cog<360?cog:null,
      position_time:p.seen,source:p.source};
  }
  async function loadRemote(force=false){
    if(loading || (!force&&Date.now()-requestedAt<120000))return;
    loading=true;requestedAt=Date.now();
    try{
      const response=await fetch(REMOTE_URL,{cache:'no-store',mode:'cors'});
      if(!response.ok)throw new Error('HTTP '+response.status);
      const data=await response.json();
      if(data?.type!=='FeatureCollection'||!Array.isArray(data.features))throw new Error('Invalid GeoJSON');
      const ships=new Map();
      for(const feature of data.features){
        const ship=remoteFeature(feature);
        if(!ship)continue;
        const old=ships.get(ship.mmsi);
        if(!old||Date.parse(ship.position_time)>Date.parse(old.position_time))ships.set(ship.mmsi,ship);
      }
      remoteSnapshot={status:ships.size?'ok':'no_recent_positions',
        retrieved_at:new Date().toISOString(),vessels:[...ships.values()],
        total_provider_features:data.features.length};
    }catch(_){
      remoteSnapshot={status:'unavailable',retrieved_at:new Date().toISOString(),vessels:[]};
    }finally{
      loading=false;if(latest)render(latest);
      window.renderMaritimeObservatoryHealth?.();
    }
  }

  function ensureStyles(){
    if(byId('aisStyles'))return;
    const el=document.createElement('style');el.id='aisStyles';
    el.textContent=[
      '.ais-status{font-size:13px;color:var(--muted);margin:7px 0 12px;line-height:1.55}',
      '.ais-filters{display:flex;flex-wrap:wrap;gap:12px;align-items:end;margin:12px 0}',
      '.ais-map{height:440px;min-height:320px;width:100%;border:1px solid var(--line);border-radius:11px;overflow:hidden;background:var(--surface2)}',
      '.ais-list{overflow-x:auto;margin-top:12px}.ais-list table{border-collapse:collapse;min-width:610px;width:100%;font-size:12px}',
      '.ais-list th,.ais-list td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line)}',
      '.ais-list th{color:var(--muted);background:var(--surface2)}',
      '.ais-message{padding:14px;background:var(--surface2);border:1px solid var(--line);border-radius:11px;color:var(--muted);font-size:13px}',
      '.ais-filters label{min-width:0;max-width:100%}',
      '.ais-filters input,.ais-filters select{box-sizing:border-box;width:100%;min-width:0;max-width:100%}',
      '.ais-attribution{font-size:11px;color:var(--muted);line-height:1.5;margin:12px 0}',
      '.ais-attribution a{color:var(--accent);text-decoration:underline}',
      '@media(max-width:620px){.ais-map{height:350px}.ais-filters{gap:9px}.ais-filters label{flex:1 1 160px}.ais-filters button{flex:1 1 160px}}'
    ].join('\n');
    document.head.appendChild(el);
  }
  function ensureLeaflet(){
    if(window.L?.map)return Promise.resolve();
    if(leafletPromise)return leafletPromise;
    leafletPromise=new Promise((resolve,reject)=>{
      let finished=false;
      const timer=setTimeout(()=>complete(new Error('Leaflet: timeout')),12000);
      function complete(error){
        if(finished)return;
        finished=true;clearTimeout(timer);
        if(error)reject(error);else resolve();
      }
      if(!byId('aisLeafletCss')){
        const css=document.createElement('link');css.id='aisLeafletCss';css.rel='stylesheet';css.href=CSS;document.head.appendChild(css);
      }
      const script=document.createElement('script');script.src=JS;script.async=true;
      script.onload=()=>window.L?.map?complete():complete(new Error('Leaflet non disponibile'));
      script.onerror=()=>complete(new Error('Impossibile caricare la mappa'));
      document.head.appendChild(script);
    }).catch(err=>{leafletPromise=null;throw err});
    return leafletPromise;
  }
  function category(v){
    const type=number(v?.ship_type);
    if(type!==null && type>=60 && type<70)return 'passenger';
    if(type!==null && type>=70 && type<80)return 'cargo';
    if(type!==null && type>=80 && type<90)return 'tanker';
    if(type!==null && [30,36,37].includes(type))return 'small';
    return 'other';
  }
  function currentVessels(_data){
    const ds=remoteSnapshot||{};
    const retrieved=Date.parse(ds.retrieved_at||'');
    if(ds.status!=='ok'||!Number.isFinite(retrieved)||
       retrieved>Date.now()+5*60000||Date.now()-retrieved>PAGE_AGE_MS)return [];
    return (Array.isArray(ds.vessels)?ds.vessels:[]).filter(v=>{
      const stamp=Date.parse(v.position_time||'');
      return Number.isFinite(stamp)&&stamp<=Date.now()+5*60000&&Date.now()-stamp<=VALID_AGE_MS;
    });
  }
  function filteredVessels(data){
    const needle=nameFilter.trim().toLocaleLowerCase('it-IT');
    return currentVessels(data).filter(v=>(typeFilter==='all'||category(v)===typeFilter) &&
      (!needle||String(v.name||'').toLocaleLowerCase('it-IT').includes(needle)||
      String(v.mmsi||'').includes(needle)));
  }
  function vesselPopup(v){
    const age=(Date.now()-Date.parse(v.position_time))/60000;
    return '<strong>'+esc(v.name||'Nave senza nome')+'</strong><br>'+
      'MMSI '+esc(v.mmsi)+' · '+esc(v.type_label)+'<br>'+
      'Velocità: '+(number(v.speed_kn)===null?'n/d':esc(v.speed_kn)+' kn')+'<br>'+
      'Rotta: '+(number(v.course_deg)===null?'n/d':esc(v.course_deg)+'°')+'<br>'+
      'Ultima posizione: '+esc(timeLabel(v.position_time))+' ('+esc(labelAge(age))+' fa)';
  }
  async function renderMap(vessels){
    const node=byId('toolsAisMap');
    if(!node||!node.isConnected||!node.getClientRects().length)return;
    const generation=++mapGeneration;
    updateMapStatus('loading');
    try{
      await ensureLeaflet();
      if(generation!==mapGeneration || !node.isConnected || !node.getClientRects().length)return;
      if(map){map.remove();map=null}
      map=window.L.map(node,{scrollWheelZoom:false,preferCanvas:true}).setView([38.26,15.32],10);
      let tileErrors=0;
      const tiles=window.L.tileLayer(TILE,{
        maxZoom:17,attribution:'&copy; OpenStreetMap contributors'
      }).addTo(map);
      // A Leaflet instance can initialize while map tiles are unavailable.
      updateMapStatus('initialized');
      tiles.on?.('tileerror',()=>{
        if(generation!==mapGeneration)return;
        tileErrors++;
        updateMapStatus('tiles_error');
      });
      tiles.on?.('load',()=>{
        if(generation===mapGeneration && tileErrors===0)updateMapStatus('ready');
      });
      window.L.circleMarker(CENTER,{radius:6,color:'#fff',weight:2,fillColor:'#166d87',fillOpacity:1})
        .addTo(map).bindPopup('Giammoro — riferimento meteorologico');
      window.L.rectangle(BOUNDS,{color:'#188aa4',weight:1,dashArray:'4 4',fill:false}).addTo(map);
      vessels.forEach(v=>{
        const color=category(v)==='tanker'?'#9b5b28':category(v)==='passenger'?'#215aa0':
          category(v)==='cargo'?'#107f76':'#835c8e';
        window.L.circleMarker([v.latitude,v.longitude],{
          radius:7,color:'#fff',weight:1.6,fillColor:color,fillOpacity:.94
        }).addTo(map).bindPopup(vesselPopup(v));
      });
      map.fitBounds(BOUNDS,{padding:[10,10]});
      window.setTimeout(()=>{if(generation===mapGeneration)map?.invalidateSize()},0);
    }catch(_){
      if(generation!==mapGeneration)return;
      if(map){try{map.remove()}catch(_){}map=null}
      updateMapStatus('unavailable');
      if(node.isConnected)node.innerHTML='<div class="ais-message">Mappa non caricabile. Le posizioni AIS restano consultabili nella tabella. Usa “Aggiorna AIS” per riprovare.</div>';
    }
  }
  function render(data){
    latest=data;
    const root=byId('toolsAisResult');
    if(!root)return;
    ensureStyles();
    mapGeneration++;
    if(map){map.remove();map=null}
    const ds=remoteSnapshot||{},vessels=filteredVessels(data),all=currentVessels(data);
    const retrieved=Date.parse(ds.retrieved_at||'');
    const pageFresh=Number.isFinite(retrieved)&&retrieved<=Date.now()+5*60000&&Date.now()-retrieved<=PAGE_AGE_MS;
    const available=ds.status==='ok'&&pageFresh;
    const showMap=!!document.body?.classList?.contains?.('mode-maritime')||available;
    const emptyMessage=(!pageFresh&&ds.status==='ok')?'Dataset AIS non recente: posizioni nascoste.':
      ds.status==='unavailable'?'Collegamento AIS non disponibile: copertura non verificabile.':
      ds.status==='no_recent_positions'?'Nessuna posizione recente acquisita nel periodo osservato: copertura non verificata.':
      !ds.status?(loading?'Lettura AIS in corso…':'Modulo AIS non ancora acquisito.'):'Nessuna posizione AIS recente verificabile.';
    const now=Date.now();
    const isRecent=(value,minutes)=>{
      const stamp=Date.parse(value||'');
      return Number.isFinite(stamp)&&stamp<=now+5*60000&&now-stamp<=minutes*60000;
    };
    const closest=rows=>{
      if(!Array.isArray(rows))return null;
      const candidates=rows.filter(row=>{
        const t=Date.parse(row?.time||'');
        return Number.isFinite(t)&&Math.abs(now-t)<=3600000;
      });
      return candidates.sort((a,b)=>Math.abs(Date.parse(a.time)-now)-
        Math.abs(Date.parse(b.time)-now))[0]||null;
    };
    const windData=data?.tools_meteogram||{},marineData=data?.tools_marine||{};
    const wind=windData.available===true && windData.is_previous_forecast!==true &&
      isRecent(windData.generated_at,45)?closest(windData.hours)||{}:{};
    const sea=marineData.status==='ok'&&isRecent(marineData.retrieved_at,180)?
      closest(marineData.hours)||{}:{};

    root.innerHTML=[
      '<p class="ais-status">Rilevazioni AIS ricevute dalla rete volontaria Open Waters nella zona di Milazzo e Giammoro. Lettura: <strong>'+esc(timeLabel(ds.retrieved_at))+'</strong>. Connessione diretta alla fonte: le posizioni non sono conservate nel repository. La copertura non rappresenta tutte le navi presenti.</p>',
      '<div class="tools-kpis">',
      '<div class="tools-kpi"><small>Navi con posizione recente</small><b>'+(available?all.length:'—')+'</b></div>',
      '<div class="tools-kpi"><small>Finestra massimo dato</small><b>30 min</b></div>',
      '<div class="tools-kpi"><small>Vento previsto Giammoro</small><b>'+(number(wind.wind_kmh)===null?'—':esc(wind.wind_kmh)+' km/h')+'</b></div>',
      '<div class="tools-kpi"><small>Onde previste Golfo</small><b>'+(number(sea.wave_height)!==null?esc(sea.wave_height)+' m':'—')+'</b></div>',
      '</div>',
      '<div class="ais-filters"><label class="tools-control-label">Tipologia<select class="tools-control" id="toolsAisType">'+
      [['all','Tutte'],['passenger','Passeggeri / traghetti'],['cargo','Mercantili'],['tanker','Petroliere'],['small','Pesca, vela, diporto'],['other','Altre / non classificate']]
        .map(([value,label])=>'<option value="'+value+'"'+(typeFilter===value?' selected':'')+'>'+label+'</option>').join('')+
      '</select></label><label class="tools-control-label">Cerca nome o MMSI<input class="tools-control" id="toolsAisSearch" type="search" value="'+esc(nameFilter)+'" placeholder="Nome nave o MMSI"/></label><button type="button" class="tools-tab" id="toolsAisRefresh">Aggiorna AIS</button></div>',
      showMap?'<div id="toolsAisMap" class="ais-map" role="region" aria-label="Mappa delle posizioni AIS recenti, copertura non garantita"></div>':'',
      available?(vessels.length?
        '<div class="ais-list"><table><thead><tr><th>Nave</th><th>Tipo</th><th>Velocità</th><th>Rotta</th><th>Ultima posizione</th></tr></thead><tbody>'+
        vessels.map(v=>'<tr><td><strong>'+esc(v.name||'Nave senza nome')+'</strong><small style="display:block">MMSI '+esc(v.mmsi)+'</small></td><td>'+
          esc(v.type_label)+'</td><td>'+(number(v.speed_kn)===null?'—':esc(v.speed_kn)+' kn')+'</td><td>'+
          (number(v.course_deg)===null?'—':esc(v.course_deg)+'°')+'</td><td>'+esc(timeLabel(v.position_time))+'</td></tr>').join('')+
        '</tbody></table></div>':'<div class="ais-message">Nessuna nave corrisponde ai filtri selezionati.</div>'):
        '<div class="ais-message">'+esc(emptyMessage)+'</div>',
      '<div id="toolsAisHistoryResult" aria-live="polite"></div>',
      '<p class="ais-attribution"><strong>Fonte:</strong> <a href="https://openwaters.io/ais/" target="_blank" rel="noopener noreferrer">Open Waters AIS</a>, stazioni volontarie (condizioni <a href="https://openwaters.io/ais/#license" target="_blank" rel="noopener noreferrer">ODbL / CC0</a>). Sono esclusi i record AISHub, AISStream e delle fonti non autorizzate. <strong>Non utilizzare questa mappa per navigazione o sicurezza.</strong> I dati di vento e onde sono previsioni modellistiche del territorio, non misure in prossimità delle singole navi.</p>'
    ].join('');
    window.renderAisHistoryPanel?.(latest,remoteSnapshot);
    byId('toolsAisType')?.addEventListener('change',e=>{typeFilter=e.target.value;render(latest)});
    byId('toolsAisSearch')?.addEventListener('change',e=>{nameFilter=e.target.value;render(latest)});
    byId('toolsAisRefresh')?.addEventListener('click',()=>loadRemote(true));
    if(showMap)renderMap(vessels);
    else updateMapStatus('idle');
    window.renderMaritimeObservatoryHealth?.();
  }
  window.getMaritimeAisStatus=()=>({
    status:remoteSnapshot?.status||null,
    retrieved_at:remoteSnapshot?.retrieved_at||null,
    count:currentVessels(latest||{}).length,
  });
  window.renderAisPanel=data=>{
    latest=data;
    render(data);
    void loadRemote(false);
  };
  window.setInterval(()=>{
    if(document.body.classList.contains('mode-maritime') ||
      (document.body.classList.contains('mode-tools') &&
       document.querySelector('.tools-tab.active')?.dataset.toolTab==='ais')){
      void loadRemote(false);
    }
  },60000);
})();
