(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const esc = value => String(value ?? '—').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const number = value => {
    if (value === null || value === undefined || value === '' || typeof value === 'boolean') return null;
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  };
  const fmt = (value, decimals = 1) => {
    const n = number(value);
    return n === null ? '—' : n.toLocaleString('it-IT', {maximumFractionDigits: decimals});
  };
  const dateLabel = value => {
    if (!value) return 'Orario non disponibile';
    const dt = new Date(value);
    return Number.isFinite(dt.valueOf())
      ? new Intl.DateTimeFormat('it-IT', {day:'2-digit', month:'2-digit', hour:'2-digit', minute:'2-digit', timeZone:'Europe/Rome'}).format(dt)
      : String(value).slice(0, 22);
  };
  let latest = null;
  let activeTab = 'meteogram';
  let archiveData = null;
  let archiveLoading = false;
  let rainHistory = null;
  let rainHistoryLoading = false;
  const TABS = [
    ['meteogram','Meteogramma'],['wind','Vento'],['stations','Stazioni'],['rain','Pioggia'],
    ['marine','Meteo mare'],['ais','Navi AIS'],['archive','Archivio']
  ];
  const METRICS = {
    temperature:['Temperatura','temperature','°C'],
    precipitation:['Precipitazione','precipitation','mm/h'],
    wind_kmh:['Vento','wind_kmh','km/h'],
    gust_kmh:['Raffiche','gust_kmh','km/h'],
    cloud_cover:['Nuvolosità','cloud_cover','%']
  };
  const marineKeys = {
    wave_height:['Altezza onde','wave_height','m'],
    wave_period:['Periodo onde','wave_period','s'],
    sea_surface_temperature:['Temperatura mare','sea_surface_temperature','°C']
  };
  function styles() {
    if (byId('toolsStyles')) return;
    const style = document.createElement('style');
    style.id = 'toolsStyles';
    style.textContent = [
      '.tools-only{display:none}body.mode-tools .tools-only{display:block}',
      '.tools-view{margin:0 0 25px}.tools-head{margin:7px 0 14px}',
      '.tools-head h2{margin:0 0 5px;font-size:clamp(23px,3vw,30px)}',
      '.tools-head p,.tools-note{margin:4px 0;color:var(--muted);font-size:13px;line-height:1.55}',
      '.tools-tabs{display:flex;flex-wrap:wrap;gap:7px;margin:12px 0 16px}',
      '.tools-tab{font:inherit;font-size:12px;font-weight:750;border:1px solid var(--line);border-radius:11px;background:var(--surface2);color:var(--text);padding:10px 12px;min-height:44px;cursor:pointer}',
      '.tools-tab.active{background:var(--accent);border-color:var(--accent);color:var(--bg)}',
      'html:not([data-theme="dark"]) .tools-tab.active{color:#fff}',
      '.tools-tab:focus-visible,.tools-control:focus-visible{outline:3px solid var(--accent);outline-offset:3px}',
      '.tools-panel{display:none}.tools-panel.active{display:block}',
      '.tools-card{background:var(--surface);border:1px solid var(--line);border-radius:15px;padding:16px;margin-bottom:12px;min-width:0}',
      '.tools-card h3{margin:0 0 9px;font-size:18px}.tools-card h4{margin:0 0 5px}',
      '.tools-controls{display:flex;gap:11px;flex-wrap:wrap;align-items:flex-end;margin-bottom:12px}',
      '.tools-control-label{display:grid;gap:5px;color:var(--muted);font-size:12px;font-weight:730}',
      '.tools-control{max-width:100%;border:1px solid var(--line);border-radius:9px;padding:10px;background:var(--surface2);color:var(--text);font:inherit;font-size:13px;min-height:44px}',
      '.tools-check{display:inline-flex;gap:6px;align-items:center;color:var(--text);font-size:13px;min-height:44px}',
      '.tools-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:9px;margin:10px 0}',
      '.tools-kpi{background:var(--surface2);border:1px solid var(--line);border-radius:11px;padding:11px;min-width:0}',
      '.tools-kpi small{display:block;color:var(--muted);font-size:11px}.tools-kpi b{font-size:19px;display:block;margin-top:3px;overflow-wrap:anywhere}',
      '.tools-table-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:11px}',
      '.tools-table{border-collapse:collapse;min-width:640px;width:100%;font-size:12px;color:var(--text)}',
      '.tools-table th,.tools-table td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line);white-space:nowrap;vertical-align:top}',
      '.tools-table th{color:var(--muted);background:var(--surface2);font-weight:760}',
      '.tools-table tr:last-child td{border-bottom:0}',
      '.tools-table td small{display:block;font-size:10px;color:var(--muted);white-space:normal;max-width:290px}',
      '.tools-plot-wrap{overflow-x:auto}.tools-plot{width:100%;min-width:480px;height:auto;display:block;background:var(--surface2);border:1px solid var(--line);border-radius:11px}',
      '.tools-legend{display:flex;gap:12px;flex-wrap:wrap;margin:7px 0;font-size:12px;color:var(--muted)}',
      '.tools-legend i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:5px;vertical-align:middle}',
      '.tools-status{font-size:12px;color:var(--muted);margin:7px 0}',
      '.tools-warning{padding:10px 12px;border:1px solid var(--line);border-left:4px solid var(--warn);border-radius:9px;background:var(--surface2);font-size:12px;color:var(--text);margin:9px 0}',
      '.tools-empty{padding:17px;background:var(--surface2);color:var(--muted);border-radius:11px;font-size:13px}',
      '.tools-source{font-size:11px;color:var(--muted);margin-top:11px;overflow-wrap:anywhere}',
      '.tools-source a{color:var(--accent);text-decoration:underline}',
      '.tools-wind-rose{width:100%;max-width:290px;height:auto;display:block;margin:auto;color:var(--text)}',
      '.tools-wind-flex{display:grid;grid-template-columns:minmax(210px,1fr) minmax(0,2fr);align-items:center;gap:14px}',
      '@media(max-width:700px){.tools-wind-flex{grid-template-columns:1fr}}',
      '@media(max-width:700px){.navbar .mode-switch{flex-wrap:wrap;justify-content:center;max-width:100%}.navbar .mode-switch .mode-btn{flex:1 1 auto;min-height:44px}.tools-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.tools-card{padding:12px}.tools-controls{gap:8px}.tools-tab{flex:1 1 43%}}',
      '@media(max-width:440px){.navbar .mode-switch .mode-btn{flex:1 1 32%;font-size:12px;padding:9px 7px}}',
      '@media(max-width:355px){.tools-kpis{grid-template-columns:1fr}.tools-tab{flex:1 1 100%}}'
    ].join('\n');
    document.head.appendChild(style);
  }
  function chart(series, key, unit, options = {}) {
    const values = series.flatMap(row => (row.rows || []).map(x => number(x[key])).filter(x => x !== null));
    if (!values.length) return '<div class="tools-empty">Nessun valore verificabile per il parametro selezionato.</div>';
    const low = options.zeroFloor ? 0 : Math.min(...values);
    const high = Math.max(...values);
    const ymin = low === high ? low - (options.zeroFloor ? 0 : 1) : low;
    const ymax = high === ymin ? high + 1 : high;
    const palette = ['#188aa4','#bb6c29','#7867cf','#529b68','#c45c78'];
    const w=760,h=236,left=48,top=15,right=16,bottom=37;
    const count=Math.max(2,...series.map(s=>(s.rows||[]).length));
    const X=i=>left+(w-left-right)*i/(count-1);
    const Y=v=>top+(h-top-bottom)*(1-(v-ymin)/(ymax-ymin));
    let svg='<svg class="tools-plot" viewBox="0 0 760 236" role="img" aria-label="'+esc(options.label || key)+'; valori consultabili anche nella tabella">';
    for (let k=0;k<=4;k++) {
      const value=ymin+(ymax-ymin)*k/4, y=Y(value);
      svg+='<line x1="'+left+'" y1="'+y.toFixed(1)+'" x2="'+(w-right)+'" y2="'+y.toFixed(1)+'" stroke="var(--line)" stroke-width="1"/>';
      svg+='<text x="'+(left-7)+'" y="'+(y+4).toFixed(1)+'" text-anchor="end" fill="var(--muted)" font-size="12">'+esc(fmt(value,1))+'</text>';
    }
    const marks=(series[0]?.rows||[]);
    for (const index of [0,Math.floor((count-1)/2),count-1]) {
      if (!marks[index]) continue;
      svg+='<text x="'+X(index).toFixed(1)+'" y="221" text-anchor="middle" fill="var(--muted)" font-size="11">'+esc(dateLabel(marks[index].time))+'</text>';
    }
    const legend=[];
    for (let i=0;i<series.length;i++) {
      const item=series[i],color=palette[i%palette.length];
      let points=[];
      const paths=[];
      (item.rows||[]).forEach((row,index)=>{
        const value=number(row[key]);
        if (value === null) {
          if(points.length>1) paths.push(points);
          points=[];
        } else points.push([X(index),Y(value),row.time,value]);
      });
      if(points.length>1)paths.push(points);
      for(const path of paths){
        const d=path.map((pt,j)=>(j?'L':'M')+pt[0].toFixed(1)+','+pt[1].toFixed(1)).join(' ');
        svg+='<path d="'+d+'" stroke="'+color+'" stroke-width="'+(i===0?2.8:1.9)+'" fill="none" stroke-linecap="round" stroke-linejoin="round"/>';
      }
      legend.push('<span><i style="background:'+color+'"></i>'+esc(item.name)+'</span>');
    }
    svg+='</svg>';
    return '<div class="tools-plot-wrap">'+svg+'</div><div class="tools-legend">'+legend.join('')+'</div><div class="tools-note">Unità: '+esc(unit)+'. I grafici mostrano soltanto i valori effettivamente disponibili.</div>';
  }
  function fieldRow(label, value, unit='') {
    return '<div class="tools-kpi"><small>'+esc(label)+'</small><b>'+esc(fmt(value))+(number(value)===null?'':' '+esc(unit))+'</b></div>';
  }
  function table(headers, rows) {
    return '<div class="tools-table-wrap"><table class="tools-table"><thead><tr>'+headers.map(x=>'<th scope="col">'+esc(x)+'</th>').join('')+'</tr></thead><tbody>'+rows.join('')+'</tbody></table></div>';
  }
  function models() {
    const data=latest?.tools_meteogram||{},other=latest?.home_summary||{};
    const stored=Array.isArray(data.hours)&&data.hours.length?data.hours:other.hourly||[];
    return {hours:stored,models:data.models||{},source:data.source||other.source||'Previsione modellistica',previous:!!(data.is_previous_forecast||other.stale)};
  }
  function renderMeteogram() {
    const d=models(), variable=byId('toolsMeteoVariable')?.value||'temperature';
    const hours=Math.min(72,Number(byId('toolsMeteoHours')?.value||48));
    const compare=!!byId('toolsModelCompare')?.checked;
    const [label,key,unit]=METRICS[variable];
    const main=d.hours.slice(0,hours);
    const series=[{name:'Consenso',rows:main}];
    const byModel=Object.entries(d.models).slice(0,4)
      .map(([name,rows])=>[name,new Map((rows||[]).map(r=>[r.time,r]))]);
    if(compare) for(const [name,lookup] of byModel)
      series.push({name,rows:main.map(row=>lookup.get(row.time)||{time:row.time})});
    byId('toolsMeteogramResult').innerHTML=main.length ? [
      d.previous?'<div class="tools-warning">Previsione precedente: consultare l’orario di generazione.</div>':'',
      '<p class="tools-note">'+esc(d.source)+'. Orizzonte mostrato: '+main.length+' ore. Il consenso è una stima modellistica, non un’osservazione.</p>',
      chart(series,key,unit,{label,zeroFloor:variable==='precipitation'}),
      table(['Ora','Consenso',...(compare?byModel.map(([name])=>name):[])],
        main.map(r=>'<tr><td>'+esc(dateLabel(r.time))+'</td><td>'+esc(fmt(r[key]))+' '+esc(unit)+'</td>'+
          (compare?byModel.map(([,lookup])=>'<td>'+esc(fmt(lookup.get(r.time)?.[key]))+'</td>').join(''):'')+'</tr>'))
    ].join(''):'<div class="tools-empty">Meteogramma non disponibile: non vengono creati valori sostitutivi.</div>';
  }
  function stationAge(station) {
    const m=String(station.updated||'').match(/(\d+)\s*min\s*fa/i);
    const checked=Date.parse(latest?.meta?.last_check_iso||'');
    if(!m || !Number.isFinite(checked))return null;
    // Station-age labels refer to the collector check time; account for stale Pages.
    return Number(m[1])+Math.max(0,Math.floor((Date.now()-checked)/60000));
  }
  function renderStations() {
    const all=latest?.stations||[];
    const filter=byId('toolsStationsFilter')?.value||'all';
    const rows=all.filter(s=>filter==='all'||(filter==='recent'?s.status==='online'&&stationAge(s)!==null&&stationAge(s)<=15:s.status==='online'));
    const online=all.filter(s=>s.status==='online').length;
    byId('toolsStationSummary').innerHTML='<div class="tools-kpis">'+fieldRow('Stazioni online',online,'/ '+all.length)+fieldRow('Osservazioni ≤15 min',all.filter(s=>s.status==='online'&&stationAge(s)!==null&&stationAge(s)<=15).length,'')+'</div>'+
      '<p class="tools-note">“Online” indica la disponibilità nel feed, non necessariamente la freschezza della singola osservazione. Ogni stazione mantiene nome e rete originali.</p>';
    const body=rows.map(s=>{
      const age=stationAge(s);
      const freshness=s.status!=='online'?'Non disponibile':age===null?'Età non verificabile':age<=15?'Recente':age<=30?'In ritardo':'Da rivalidare';
      const source=s.display_name&&s.display_name!==s.name?'<small>Stazione reale: '+esc(s.name)+'</small>':'';
      const valid=s.status==='online'&&!s.excluded_from_analysis;
      return '<tr><td><strong>'+esc(s.display_name||s.name)+'</strong>'+source+'</td><td>'+esc(s.network||'—')+'</td><td>'+esc(freshness)+'<small>'+esc(s.updated||'—')+'</small></td><td>'+esc(valid?fmt(s.temperature):'—')+'</td><td>'+esc(valid?fmt(s.wind):'—')+'</td><td>'+esc(valid?fmt(s.rain_1h):'—')+'</td></tr>';
    });
    byId('toolsStationsResult').innerHTML=table(['Stazione','Rete','Freschezza','°C','Vento km/h','Pioggia 1 h mm'],body);
  }
  function renderRain() {
    const d=latest||{},metric=d.territory?.metrics||{},rain=metric.rain_1h||{},radar=d.dpc_observations?.products||{};
    const stationRows=(d.stations||[]).filter(s=>s.status==='online'&&!s.excluded_from_analysis&&s.name!=='MeteoGiammoro');
    const stationRain=stationRows.filter(s=>number(s.rain_1h)!==null);
    const forecast=(d.home_summary?.hourly||[]).slice(0,3);
    const forecastRain=forecast.length===3&&forecast.every(r=>number(r.precipitation)!==null)
      ?forecast.reduce((n,r)=>n+number(r.precipitation),0):null;
    byId('toolsRainResult').innerHTML=[
      '<div class="tools-kpis">',
      fieldRow('Radar SRT1, ultima ora',rain.value,'mm'),
      fieldRow('Consenso prossime 3 ore',forecastRain,'mm'),
      fieldRow('Stazioni con pioggia 1 h',stationRain.length,''),
      '<div class="tools-kpi"><small>Radar SRI</small><b>'+(radar.SRI?.ok?'Disponibile':'Non disponibile')+'</b></div>',
      '</div>',
      '<div class="tools-warning">La cumulata radar SRT1 è una stima areale, non la lettura di un pluviometro a Giammoro. La previsione 3 h è la somma delle mediane orarie modellistiche, non una probabilità.</div>',
      '<p class="tools-note">Fonte ultima ora: '+esc(rain.quality||'non verificata')+'. Radar SRI: '+esc(radar.SRI?.timestamp||'orario non disponibile')+'.</p>',
      table(['Stazione reale','Pioggia 15 min','Pioggia 1 h','Pioggia oggi','Aggiornamento'],
        stationRows.map(s=>'<tr><td>'+esc(s.name)+'</td><td>'+esc(fmt(s.rain_15m))+'</td><td>'+esc(fmt(s.rain_1h))+'</td><td>'+esc(fmt(s.rain_day))+'</td><td>'+esc(s.updated||'—')+'</td></tr>')),
      '<h4>Storico pioggia osservata</h4><div class="tools-controls"><label class="tools-control-label" for="toolsRainStation">Stazione<select id="toolsRainStation" class="tools-control"></select></label></div><div id="toolsRainHistory" aria-live="polite"></div>'
    ].join('');
    const select=byId('toolsRainStation');
    const names=Object.keys(rainHistory?.stations||{});
    select.innerHTML=names.map((name,i)=>'<option value="'+esc(name)+'">'+esc(name)+'</option>').join('');
    if(names.length) {select.value=names[0];select.addEventListener('change',renderRainGraph)}
    byId('toolsRainHistory').innerHTML=rainHistoryLoading?'<div class="tools-empty">Caricamento storico stazioni…</div>':
      rainHistory?'<div class="tools-note">Seleziona una stazione per consultare i campioni storici.</div>':
      '<div class="tools-empty">Storico non ancora disponibile.</div>';
    if(names.length)renderRainGraph();
  }
  function renderRainGraph() {
    const name=byId('toolsRainStation')?.value;
    const records=rainHistory?.stations?.[name]||[];
    const rows=records.filter(x=>number(x.rain_day_mm)!==null).map(x=>({time:x.at,rain_day_mm:x.rain_day_mm}));
    const target=byId('toolsRainHistory');
    if(!target)return;
    target.innerHTML=rows.length?'<div class="tools-note">Accumulo giornaliero riportato dalla stazione: può azzerarsi al cambio del giorno. Non è una cumulata continua.</div>'+
      chart([{name:'Accumulo giornaliero',rows}], 'rain_day_mm','mm',{zeroFloor:true,label:'Pioggia giornaliera della stazione'}):
      '<div class="tools-empty">Nessun campione storico valido per questa stazione.</div>';
  }
  async function loadRainHistory() {
    if(rainHistory||rainHistoryLoading)return;
    rainHistoryLoading=true;
    try {
      const r=await fetch('station_rain_history.json?_='+Date.now(),{cache:'no-store'});
      if(!r.ok)throw Error('HTTP '+r.status);
      const raw=await r.json();
      if(raw?.schema_version==='1.0'&&raw.stations&&typeof raw.stations==='object')rainHistory=raw;
    } catch(_) {
      rainHistory=null;
    } finally {rainHistoryLoading=false;if(activeTab==='rain')renderRain()}
  }
  const bearingName = value => {
    const n=number(value);
    if(n===null||n<0||n>360)return '—';
    return ['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSO','SO','OSO','O','ONO','NO','NNO'][Math.round((n%360)/22.5)%16];
  };
  function windRose(rows) {
    const directions=rows.filter(row=>number(row.wind_direction)!==null&&number(row.wind_kmh)>=2);
    const counts=Array(16).fill(0);
    directions.forEach(row=>counts[Math.round((number(row.wind_direction)%360)/22.5)%16]++);
    const max=Math.max(0,...counts), cx=145,cy=145;
    let svg='<svg class="tools-wind-rose" viewBox="0 0 290 290" role="img" aria-label="Rosa direzionale delle previsioni modello: frequenza di provenienza del vento, non osservazioni">';
    for(const radius of [37,69,101]){
      svg+='<circle cx="145" cy="145" r="'+radius+'" fill="none" stroke="var(--line)" stroke-width="1"/>';
    }
    for(let i=0;i<16;i++){
      const a=i*Math.PI/8, outer=max?20+81*counts[i]/max:0;
      const x1=cx+19*Math.sin(a),y1=cy-19*Math.cos(a);
      const x2=cx+outer*Math.sin(a),y2=cy-outer*Math.cos(a);
      if(counts[i])svg+='<line x1="'+x1.toFixed(1)+'" y1="'+y1.toFixed(1)+'" x2="'+x2.toFixed(1)+'" y2="'+y2.toFixed(1)+'" stroke="var(--accent)" stroke-width="11" stroke-linecap="round"/>';
    }
    for(const [label,deg] of [['N',0],['E',90],['S',180],['O',270]]){
      const a=deg*Math.PI/180;
      svg+='<text x="'+(cx+120*Math.sin(a)).toFixed(1)+'" y="'+(cy-120*Math.cos(a)+4).toFixed(1)+'" font-size="15" font-weight="700" text-anchor="middle" fill="var(--text)">'+label+'</text>';
    }
    svg+='</svg>';
    return '<div>'+svg+'<p class="tools-note" style="text-align:center">'+(directions.length?esc(directions.length)+' ore di previsione con direzione valida':'Direzione modellistica non disponibile')+'</p></div>';
  }
  function stationWindDirection(value) {
    const n=number(value);
    if(n!==null&&n>=0&&n<=360)return bearingName(n)+' ('+fmt(n,0)+'°)';
    const name=String(value||'').trim().toUpperCase();
    return /^(N|NNE|NE|ENE|E|ESE|SE|SSE|S|SSO|SO|OSO|O|ONO|NO|NNO)$/.test(name) ? name : '—';
  }
  function windObservations() {
    const rows=(latest?.stations||[]).filter(s=>s.status==='online'&&!s.excluded_from_analysis&&s.name!=='MeteoGiammoro'&&
      stationAge(s)!==null&&stationAge(s)<=30&&(number(s.wind)!==null||number(s.gust)!==null));
    if(!rows.length)return '<div class="tools-empty">Nessun dato anemometrico recente verificabile dalle stazioni di supporto.</div>';
    return table(['Stazione reale','Vento km/h','Raffiche km/h','Provenienza','Età stazione'],
      rows.map(s=>'<tr><td>'+esc(s.name)+'<small>'+esc(s.network||'Rete non dichiarata')+'</small></td>'+
        '<td>'+esc(fmt(s.wind))+'</td><td>'+esc(fmt(s.gust))+'</td>'+
        '<td>'+esc(stationWindDirection(s.wind_direction))+'</td><td>'+esc(stationAge(s))+' min</td></tr>'));
  }
  function renderWind() {
    const data=models(),rows=data.hours||[],target=byId('toolsWindResult');
    if(!target)return;
    const horizon=Math.min(72,Number(byId('toolsWindHours')?.value||24));
    const selected=rows.slice(0,horizon);
    const valid=selected.filter(row=>number(row.wind_kmh)!==null);
    const gusts=selected.map(row=>number(row.gust_kmh)).filter(v=>v!==null);
    const first=valid[0]||{};
    const compare=!!byId('toolsWindCompare')?.checked;
    const byModel=Object.entries(data.models).slice(0,4)
      .map(([name,modelRows])=>[name,new Map(modelRows.map(row=>[row.time,row]))]);
    const series=[{name:'Consenso',rows:selected}];
    if(compare)for(const [name,lookup] of byModel)series.push({name,rows:selected.map(row=>lookup.get(row.time)||{time:row.time})});
    target.innerHTML=[
      data.previous?'<div class="tools-warning">Previsione precedente: verificare gli orari dei dati prima dell’uso.</div>':'',
      '<p class="tools-note">Previsione del vento riferita a Giammoro; i valori modello non sono misure locali. Direzione = provenienza meteorologica. Consenso direzionale mostrato solo quando almeno due modelli concordano sufficientemente.</p>',
      valid.length?'<div class="tools-kpis">'+fieldRow('Vento prima ora',first.wind_kmh,'km/h')+
        fieldRow('Raffica massima prevista',gusts.length?Math.max(...gusts):null,'km/h')+
        fieldRow('Direzione prima ora',first.wind_direction,'°')+
        fieldRow('Modelli prima ora',first.model_count,'')+'</div>':'<div class="tools-empty">Previsione vento non disponibile; nessun valore ricostruito.</div>',
      valid.length?'<div class="tools-wind-flex">'+windRose(selected)+chart(series,'wind_kmh','km/h',{zeroFloor:true,label:'Velocità del vento prevista a Giammoro'})+'</div>':'',
      valid.length?'<h4>Raffiche previste</h4>'+chart(series,'gust_kmh','km/h',{zeroFloor:true,label:'Raffiche di vento previste a Giammoro'}):'',
      selected.length?table(['Ora','Vento km/h','Raffiche km/h','Provenienza','Range vento modelli km/h'],
        selected.map(r=>'<tr><td>'+esc(dateLabel(r.time))+'</td><td>'+esc(fmt(r.wind_kmh))+'</td><td>'+esc(fmt(r.gust_kmh))+
        '</td><td>'+esc(bearingName(r.wind_direction))+(number(r.wind_direction)!==null?' ('+esc(fmt(r.wind_direction,0))+'°)':'')+
        '</td><td>'+esc(fmt(r.wind_min))+' – '+esc(fmt(r.wind_max))+'</td></tr>')):'',
      '<h4>Misure recenti delle stazioni limitrofe</h4>',windObservations(),
      '<div class="tools-warning">Le stazioni vicine non rappresentano misure di Giammoro; la stazione MeteoGiammoro resta esclusa finché non sarà verificata. La rosa rappresenta ore di previsione, non frequenze climatologiche osservate.</div>'
    ].join('');
  }
  function renderMarine() {
    const data=latest?.tools_marine||{},rows=data.hours||[];
    const first=rows.find(row=>number(row.wave_height)!==null||number(row.sea_surface_temperature)!==null)||{};
    const valid=data.status==='ok'||data.status==='stale';
    const age=data.status==='stale'?'Previsione precedente ('+fmt(data.stale_age_minutes,0)+' min)':
      data.status==='ok'?'Modello disponibile':'Nessun modello disponibile';
    const target=byId('toolsMarineResult');
    target.innerHTML=[
      '<p class="tools-note">'+esc(age)+'. Orario acquisizione: '+esc(dateLabel(data.retrieved_at))+'.</p>',
      valid?'<div class="tools-kpis">'+fieldRow('Altezza onde',first.wave_height,'m')+
        fieldRow('Direzione provenienza',first.wave_direction,'°')+
        fieldRow('Periodo onde',first.wave_period,'s')+
        fieldRow('Temperatura mare',first.sea_surface_temperature,'°C')+'</div>':'',
      valid?chart([{name:'Onde significative',rows:rows.slice(0,73)}],'wave_height','m',{zeroFloor:true,label:'Altezza onde nel Golfo di Milazzo'}):
        '<div class="tools-empty">Previsione del mare temporaneamente non disponibile. Nessun valore sostitutivo.</div>',
      valid?'<h4>Onde di swell</h4><div class="tools-kpis">'+fieldRow('Altezza swell',first.swell_wave_height,'m')+
        fieldRow('Provenienza swell',first.swell_wave_direction,'°')+
        fieldRow('Periodo swell',first.swell_wave_period,'s')+
        fieldRow('Velocità corrente',first.ocean_current_velocity,'km/h')+'</div>':'',
      valid?chart([{name:'Swell',rows:rows.slice(0,73)}],'swell_wave_height','m',{zeroFloor:true,label:'Altezza onde di swell previste'}):'',
      valid?chart([{name:'Corrente marina',rows:rows.slice(0,73)}],'ocean_current_velocity','km/h',{zeroFloor:true,label:'Velocità della corrente marina prevista'}):'',
      '<div class="tools-warning">Dati modellistici offshore, non misure di boa. Risoluzione e accuratezza limitate vicino alla costa: non usare da soli per la navigazione. Correnti e swell sono opzionali e restano assenti se il modello non li fornisce.</div>',
      '<p class="tools-source">Golfo di Milazzo, punto richiesto 38,24° N · 15,30° E. Cella modello: '+
        esc(fmt(data.model_grid_point?.latitude,2))+'° N · '+esc(fmt(data.model_grid_point?.longitude,2))+
        '° E. <a href="https://open-meteo.com/en/docs/marine-weather-api" target="_blank" rel="noopener noreferrer">Fonte Open-Meteo Marine e modelli</a>.</p>'
    ].join('');
  }
  function renderArchive() {
    const d=archiveData;
    const target=byId('toolsArchiveResult');
    if(!d){target.innerHTML=archiveLoading?'<div class="tools-empty">Caricamento archivio meteorologico…</div>':
      '<div class="tools-empty">Archivio non disponibile. Lo storico non viene ricostruito artificialmente.</div>';return}
    const period=Number(byId('toolsArchivePeriod')?.value||30);
    const cutoff=Date.now()-period*86400000;
    const events=(d.events||[]).filter(x=>Date.parse(x.started_at||'')>=cutoff)
      .sort((a,b)=>Date.parse(b.started_at)-Date.parse(a.started_at));
    const days={};
    for (const row of events) {
      const day=new Intl.DateTimeFormat('sv-SE', {year:'numeric',month:'2-digit',day:'2-digit',timeZone:'Europe/Rome'}).format(new Date(row.started_at));
      days[day]=(days[day]||0)+1;
    }
    const daily=Object.entries(days).sort((a,b)=>b[0].localeCompare(a[0]));
    const lines=events.slice(0,100).map(ev=>
      '<tr><td>'+esc(dateLabel(ev.started_at))+'</td><td>'+esc(ev.type||'Segnale radar')+'</td>'+
      '<td>'+esc(fmt(ev.min_radar_distance_km))+'</td><td>'+esc(fmt(ev.max_rain_1h_mm))+
      '</td><td>'+esc(fmt(ev.max_flashes_20km,0))+'</td></tr>');
    target.innerHTML=[
      '<div class="tools-kpis">'+fieldRow('Segnali registrati',events.length,'')+
      fieldRow('Giorni con segnali',daily.length,'')+'</div>',
      '<div class="tools-warning">Gli eventi sono segnali diagnostici radar/fulmini, non necessariamente precipitazioni osservate a Giammoro. Non sono un archivio ufficiale degli eventi estremi.</div>',
      '<h4>Giorni con segnalazioni</h4>',
      daily.length?table(['Giorno','Numero segnali'],daily.map(([day,n])=>'<tr><td>'+esc(day)+'</td><td>'+esc(n)+'</td></tr>')):'<p class="tools-note">Nessun segnale archiviato nel periodo.</p>',
      '<h4>Eventi recenti</h4>',
      lines.length?table(['Inizio','Tipo','Radar minimo km','Pioggia 1 h mm','Flash 20 km'],lines):
        '<p class="tools-note">Nessun evento storico nel periodo selezionato.</p>',
      '<p class="tools-source">Fonte: archivio diagnostico del progetto, aggiornamento '+esc(dateLabel(d.updated_at))+'. Fino a 100 eventi mostrati.</p>'
    ].join('');
  }
  async function loadArchive() {
    if(archiveData||archiveLoading)return;
    archiveLoading=true;renderArchive();
    try {
      const response=await fetch('events.json?_='+Date.now(),{cache:'no-store'});
      if(!response.ok)throw Error('HTTP '+response.status);
      const data=await response.json();
      if(data?.schema_version==='1.0'&&Array.isArray(data.events))archiveData=data;
    } catch(_){archiveData=null}
    finally{archiveLoading=false;if(activeTab==='archive')renderArchive()}
  }
  function renderActive() {
    if(!latest)return;
    if(activeTab==='meteogram')renderMeteogram();
    if(activeTab==='wind')renderWind();
    if(activeTab==='stations')renderStations();
    if(activeTab==='rain')renderRain();
    if(activeTab==='marine')renderMarine();
    if(activeTab==='ais')window.renderAisPanel?.(latest);
    if(activeTab==='archive')renderArchive();
  }
  function selectTab(tab) {
    if(!TABS.some(x=>x[0]===tab))return;
    activeTab=tab;
    document.querySelectorAll('.tools-tab').forEach(button=>{
      const active=button.dataset.toolTab===tab;
      button.classList.toggle('active',active);
      button.setAttribute('aria-selected',String(active));
    });
    document.querySelectorAll('.tools-panel').forEach(panel=>panel.classList.toggle('active',panel.dataset.toolPanel===tab));
    renderActive();
    if(tab==='archive')loadArchive();
    if(tab==='rain')loadRainHistory();
  }
  function buildView() {
    if(byId('toolsBtn'))return;
    styles();
    const switcher=document.querySelector('.mode-switch');
    const navbar=document.querySelector('.navbar');
    if(!switcher||!navbar)return;
    const button=document.createElement('button');
    button.type='button';button.className='mode-btn';button.id='toolsBtn';
    button.textContent='Strumenti';button.setAttribute('aria-controls','toolsView');
    switcher.appendChild(button);
    const view=document.createElement('section');
    view.className='tools-only tools-view';view.id='toolsView';
    view.innerHTML='<header class="tools-head"><h2>Strumenti meteorologici</h2>'+
      '<p>Meteogramma, vento avanzato, confronto delle stazioni, pioggia, Golfo di Milazzo e archivio degli eventi.</p></header>'+
      '<div class="tools-tabs" role="tablist" aria-label="Strumenti">'+
      TABS.map(([id,label],i)=>'<button type="button" class="tools-tab'+(i===0?' active':'')+
        '" id="toolsTab-'+id+'" role="tab" data-tool-tab="'+id+'" aria-controls="toolsPanel-'+id+
        '" aria-selected="'+(i===0?'true':'false')+'">'+esc(label)+'</button>').join('')+'</div>'+
      TABS.map(([id])=>'<section id="toolsPanel-'+id+'" role="tabpanel" aria-labelledby="toolsTab-'+id+
        '" class="tools-panel'+(id==='meteogram'?' active':'')+'" data-tool-panel="'+id+'">'+
        '<div class="tools-card">'+
        (id==='meteogram'?'<h3>Meteogramma fino a 72 ore</h3>'+
          '<div class="tools-controls"><label class="tools-control-label">Parametro<select id="toolsMeteoVariable" class="tools-control">'+
          Object.entries(METRICS).map(([k,v])=>'<option value="'+k+'">'+esc(v[0])+'</option>').join('')+
          '</select></label><label class="tools-control-label">Orizzonte<select id="toolsMeteoHours" class="tools-control">'+
          '<option value="24">24 ore</option><option value="48" selected>48 ore</option><option value="72">72 ore</option>'+
          '</select></label><label class="tools-check"><input id="toolsModelCompare" type="checkbox"/> Confronta modelli</label></div>'+
          '<div id="toolsMeteogramResult"></div>':
        id==='wind'?'<h3>Analisi avanzata del vento — Giammoro</h3>'+
          '<div class="tools-controls"><label class="tools-control-label">Orizzonte<select id="toolsWindHours" class="tools-control">'+
          '<option value="12">12 ore</option><option value="24" selected>24 ore</option><option value="48">48 ore</option><option value="72">72 ore</option></select></label>'+
          '<label class="tools-check"><input id="toolsWindCompare" type="checkbox"/> Confronta modelli</label></div>'+
          '<div id="toolsWindResult" aria-live="polite"></div>':
        id==='stations'?'<h3>Osservatorio stazioni</h3><div id="toolsStationSummary"></div>'+
          '<div class="tools-controls"><label class="tools-control-label">Mostra<select class="tools-control" id="toolsStationsFilter">'+
          '<option value="all">Tutte</option><option value="online">Online</option><option value="recent">Recenti ≤15 min</option></select></label></div>'+
          '<div id="toolsStationsResult"></div>':
        id==='rain'?'<h3>Monitor della pioggia</h3><div id="toolsRainResult"></div>':
        id==='marine'?'<h3>Meteo mare — Golfo di Milazzo</h3><div id="toolsMarineResult"></div>':
        id==='ais'?'<h3>Traffico marittimo AIS — Golfo di Milazzo</h3>'+
          '<div class="tools-controls"><button type="button" class="tools-tab" id="toolsOpenMaritime">Apri Osservatorio Marittimo</button></div>'+
          '<div id="toolsAisResult"></div>':
        '<h3>Archivio eventi meteorologici</h3><div class="tools-controls"><label class="tools-control-label">Periodo'+
          '<select class="tools-control" id="toolsArchivePeriod"><option value="7">7 giorni</option>'+
          '<option value="30" selected>30 giorni</option><option value="90">90 giorni</option></select></label></div>'+
          '<div id="toolsArchiveResult"></div>')+
        '</div></section>').join('');
    navbar.parentNode.insertBefore(view,navbar.nextSibling);
    button.addEventListener('click',()=>{
      document.body.className='mode-tools';
      document.querySelectorAll('.mode-btn').forEach(b=>b.classList.remove('active'));
      button.classList.add('active');
      renderActive();
    });
    document.addEventListener('click',event=>{
      const other=event.target.closest('.mode-btn');
      if(other&&other!==button)button.classList.remove('active');
    });
    view.querySelectorAll('.tools-tab').forEach(tab=>tab.addEventListener('click',()=>selectTab(tab.dataset.toolTab)));
    ['toolsMeteoVariable','toolsMeteoHours','toolsModelCompare'].forEach(id=>byId(id)?.addEventListener('change',renderMeteogram));
    ['toolsWindHours','toolsWindCompare'].forEach(id=>byId(id)?.addEventListener('change',renderWind));
    byId('toolsStationsFilter')?.addEventListener('change',renderStations);
    byId('toolsArchivePeriod')?.addEventListener('change',renderArchive);
    byId('toolsOpenMaritime')?.addEventListener('click',()=>window.openMaritimeObservatory?.());
    selectTab('meteogram');
  }
  buildView();
  const previousRender=window.renderForecastDashboard;
  window.renderForecastDashboard=data=>{
    if(typeof previousRender==='function')previousRender(data);
    latest=data;
    if(document.body.classList.contains('mode-tools'))renderActive();
  };
})();