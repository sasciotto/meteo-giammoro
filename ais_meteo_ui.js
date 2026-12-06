(() => {
  'use strict';
  /* AIS snapshot counts vs model forecasts; never imply vessel tracks or causality. */
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '—').replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;','\'':'&#39;'}[c]));
  const number = v => v === null || v === undefined || v === '' || typeof v === 'boolean' ||
    !Number.isFinite(Number(v)) ? null : Number(v);
  const stamp = v => {
    const n=Date.parse(v||'');
    return Number.isFinite(n)?n:null;
  };
  const time = v => {
    const ms=typeof v==='number'?v:stamp(v);
    return ms===null?'—':new Intl.DateTimeFormat('it-IT',{
      day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',timeZone:'Europe/Rome'
    }).format(new Date(ms));
  };
  const fmt = (v,unit='') => number(v)===null?'—':number(v).toLocaleString('it-IT',{maximumFractionDigits:1})+
    (unit?' '+unit:'');
  const duration={'24h':86400000,'7d':7*86400000,'30d':30*86400000};
  const day = ms => new Intl.DateTimeFormat('sv-SE',{
    timeZone:'Europe/Rome',year:'numeric',month:'2-digit',day:'2-digit'
  }).format(new Date(ms));
  const modelAge = (issued, now, maxMinutes) => {
    const t=stamp(issued);
    return t!==null && t<=now+5*60000 && now-t<=maxMinutes*60000;
  };
  const forecast = (rows, now) => {
    if(!Array.isArray(rows))return null;
    const valid=rows.filter(r=>stamp(r?.time)!==null&&Math.abs(stamp(r.time)-now)<=3600000);
    return valid.sort((a,b)=>Math.abs(stamp(a.time)-now)-Math.abs(stamp(b.time)-now))[0]||null;
  };
  function ensureStyles(){
    if($('aisMeteoStyles'))return;
    const style=document.createElement('style');style.id='aisMeteoStyles';
    style.textContent=[
      '.ais-meteo{border-top:1px solid var(--line);margin-top:18px;padding-top:16px}',
      '.ais-meteo h3{margin:0 0 7px;font-size:18px}.ais-meteo h4{margin:17px 0 6px;font-size:14px}',
      '.ais-meteo p{font-size:12px;line-height:1.55;color:var(--muted);margin:7px 0}',
      '.ais-meteo-kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:12px 0}',
      '.ais-meteo-kpi{background:var(--surface2);border:1px solid var(--line);border-radius:10px;padding:10px}',
      '.ais-meteo-kpi small{display:block;color:var(--muted);font-size:11px}',
      '.ais-meteo-kpi strong{display:block;margin-top:3px;font-size:19px;overflow-wrap:anywhere}',
      '.ais-meteo-chartbox{overflow-x:auto;max-width:100%;min-width:0;margin:8px 0}',
      '.ais-meteo-chart{display:block;width:100%;min-width:560px;height:auto;background:var(--surface2);border:1px solid var(--line);border-radius:11px}',
      '.ais-meteo-grid{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;margin:10px 0}',
      '.ais-meteo-grid>div{min-width:0}',
      '.ais-meteo-message{padding:12px;border:1px solid var(--line);border-radius:10px;background:var(--surface2)}',
      '.ais-meteo-table{overflow-x:auto;margin:12px 0}.ais-meteo-table table{min-width:690px;border-collapse:collapse;width:100%;font-size:12px}',
      '.ais-meteo-table td,.ais-meteo-table th{padding:8px 10px;text-align:left;border-bottom:1px solid var(--line)}',
      '.ais-meteo-table th{color:var(--muted);background:var(--surface2)}',
      '@media(max-width:620px){.ais-meteo-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}',
    ].join('\n');
    document.head.appendChild(style);
  }
  function kpi(label,value){
    return '<div class="ais-meteo-kpi"><small>'+esc(label)+'</small><strong>'+esc(value)+'</strong></div>';
  }
  function currentConditions(data,remote){
    const now=Date.now(),wd=data?.tools_meteogram||{},marine=data?.tools_marine||{},diag=data?.tools_ais||{};
    const windOk=wd.available===true && wd.is_previous_forecast!==true && modelAge(wd.generated_at,now,45);
    const seaOk=marine.status==='ok'&&modelAge(marine.retrieved_at,now,180);
    const w=windOk?forecast(wd.hours,now):null;
    const s=seaOk?forecast(marine.hours,now):null;
    const remoteFresh=modelAge(remote?.retrieved_at,now,35);
    const aisFresh=remoteFresh&&remote?.status==='ok'&&Array.isArray(remote.vessels);
    const diagFresh=modelAge(diag.retrieved_at,now,35)&&diag.status==='ok'&&
      Number.isInteger(diag.recent_count)&&diag.recent_count>=0;
    const count=aisFresh?remote.vessels.length:diagFresh?diag.recent_count:null;
    const source=aisFresh?'dal browser':diagFresh?'dal ciclo GitHub':'non verificabile';
    return '<h3>Situazione meteo-marittima</h3>'+
      '<p>Golfo di Milazzo e Giammoro: i modelli descrivono i rispettivi punti di previsione, non il vento e le onde attorno alle singole navi.</p>'+
      '<div class="ais-meteo-kpis">'+
      kpi('Rilevazioni AIS recenti',count===null?'—':String(count))+
      kpi('Vento previsto · Giammoro',fmt(w?.wind_kmh,'km/h'))+
      kpi('Raffiche previste · Giammoro',fmt(w?.gust_kmh,'km/h'))+
      kpi('Provenienza vento',fmt(w?.wind_direction,'°'))+
      kpi('Onde previste · Golfo',fmt(s?.wave_height,'m'))+
      kpi('Periodo onde',fmt(s?.wave_period,'s'))+'</div>'+
      '<p>Fonte AIS: Open Waters, ricevitori volontari ('+esc(source)+
      '). Consenso vento generato: '+esc(windOk?time(wd.generated_at):'non recente')+
      '; ora valida: '+esc(w?.time?time(w.time):'—')+
      '. Modello marino acquisito: '+esc(seaOk?time(marine.retrieved_at):'non recente')+
      '; ora valida: '+esc(s?.time?time(s.time):'—')+
      '. Dati modellistici, non osservazioni strumentali o informazioni per la navigazione.</p>';
  }
  function pairedSamples(history,period,now){
    if(history?.schema_version!=='1.0'||!Array.isArray(history.records))return [];
    const lower=now-duration[period];const rows=[];
    for(const entry of history.records){
      if(entry?.status!=='ok'||!Number.isInteger(entry.count)||entry.count<=0)continue;
      const at=stamp(entry.at);
      if(at===null||at<lower||at>now)continue;
      const wx=entry.weather||{},wind=wx.wind||{},sea=wx.sea||{};
      const wOk=modelAge(wind.issued_at,at,45)&&stamp(wind.valid_at)!==null&&
        Math.abs(stamp(wind.valid_at)-at)<=3600000;
      const sOk=modelAge(sea.issued_at,at,180)&&stamp(sea.valid_at)!==null&&
        Math.abs(stamp(sea.valid_at)-at)<=3600000;
      const row={at,count:entry.count,
        speed:wOk?number(wind.speed_kmh):null,
        gust:wOk?number(wind.gust_kmh):null,
        wave:sOk?number(sea.wave_height_m):null,
        period:sOk?number(sea.wave_period_s):null,
        windIssued:wOk?wind.issued_at:null,seaIssued:sOk?sea.issued_at:null};
      if([row.speed,row.gust,row.wave,row.period].some(v=>v!==null))rows.push(row);
    }
    return rows.sort((a,b)=>a.at-b.at);
  }
  function groupRows(rows,period){
    if(period==='24h')return rows;
    const groups=new Map();
    for(const row of rows){
      const key=day(row.at);
      if(!groups.has(key))groups.set(key,{key,at:row.at,counts:[],speed:[],gust:[],wave:[],period:[]});
      const g=groups.get(key);
      g.counts.push(row.count);
      for(const field of ['speed','gust','wave','period']){
        if(row[field]!==null)g[field].push(row[field]);
      }
    }
    const average=values=>values.length?values.reduce((sum,v)=>sum+v,0)/values.length:null;
    return [...groups.values()].map(g=>({
      at:g.at,day:g.key,
      count:average(g.counts),
      speed:average(g.speed),gust:average(g.gust),
      wave:average(g.wave),period:average(g.period),
    })).sort((a,b)=>a.at-b.at);
  }
  function pairedChart(rows,period,now,title,fields,unit){
    const eligible=rows.filter(row=>fields.some(f=>row[f]!==null));
    if(!eligible.length)return '';
    const sample=groupRows(eligible,period);
    const xMin=now-duration[period],xRange=duration[period];
    const x=v=>52+Math.max(0,Math.min(1,(v-xMin)/xRange))*758;
    const countMax=Math.max(1,...sample.map(r=>r.count||0))*1.12;
    const metricMax=Math.max(1,...sample.flatMap(r=>fields.map(k=>r[k]??0)))*1.12;
    const topY=v=>20+(1-v/countMax)*73;
    const bottomY=v=>140+(1-v/metricMax)*76;
    let svg='<svg class="ais-meteo-chart" viewBox="0 0 830 268" role="img" aria-label="'+
      esc(title+'; in alto numero AIS per campione, in basso '+fields.join(' e ')+' '+unit)+'">';
    for(const [a,b] of [[20,93],[140,216]]){
      svg+='<line x1="52" y1="'+b+'" x2="810" y2="'+b+'" stroke="var(--line)"/>'+
        '<line x1="52" y1="'+a+'" x2="810" y2="'+a+'" stroke="var(--line)"/>';
    }
    svg+='<text x="8" y="21" font-size="11" fill="var(--muted)">AIS</text>'+
      '<text x="8" y="146" font-size="11" fill="var(--muted)">'+esc(unit)+'</text>';
    const palette=['#168aa2','#b77a3b'];
    for(const row of sample){
      const xx=x(row.at);
      svg+='<line x1="'+xx.toFixed(1)+'" y1="'+topY(row.count).toFixed(1)+
        '" x2="'+xx.toFixed(1)+'" y2="93" stroke="var(--accent)" stroke-width="'+
        (period==='24h'?'3':'15')+'" opacity=".80"/>';
      fields.forEach((f,i)=>{
        if(row[f]===null)return;
        svg+='<circle cx="'+xx.toFixed(1)+'" cy="'+bottomY(row[f]).toFixed(1)+
          '" r="'+(period==='24h'?'2.5':'5')+'" fill="'+palette[i]+'"/>';
      });
    }
    for(let i=0;i<=4;i++){
      const at=xMin+xRange*i/4, xx=x(at);
      svg+='<text x="'+xx.toFixed(1)+'" y="255" text-anchor="'+
        (i===0?'start':i===4?'end':'middle')+'" font-size="11" fill="var(--muted)">'+
        esc(period==='24h'?time(at):day(at))+'</text>';
    }
    svg+='</svg>';
    return '<div><h4>'+esc(title)+'</h4><div class="ais-meteo-chartbox">'+svg+'</div>'+
      '<p>Barre superiori: numero medio di posizioni AIS valide per lettura'+
      (period==='24h'?'':' (media giornaliera)')+
      '. Punti inferiori: '+esc(fields.map((f,i)=>f+(i===0?' (azzurro)':' (ocra)')).join(', '))+
      ' — '+esc(unit)+'. Scale verticali indipendenti, asse temporale comune.</p></div>';
  }
  function pairedTable(rows){
    const subset=rows.slice(-10).reverse();
    if(!subset.length)return '';
    return '<h4>Campioni AIS con previsione associata</h4>'+
      '<div class="ais-meteo-table"><table><thead><tr>'+
      '<th>Acquisizione AIS</th><th>Navi rilevate</th><th>Vento previsto km/h</th>'+
      '<th>Raffiche km/h</th><th>Onde m</th><th>Periodo s</th></tr></thead><tbody>'+
      subset.map(r=>'<tr><td>'+esc(time(r.at))+'</td><td>'+esc(fmt(r.count))+
        '</td><td>'+esc(fmt(r.speed))+'</td><td>'+esc(fmt(r.gust))+
        '</td><td>'+esc(fmt(r.wave))+'</td><td>'+esc(fmt(r.period))+'</td></tr>').join('')+
      '</tbody></table></div>';
  }
  function render(archive,data,remote,period='24h'){
    const node=$('toolsAisMeteoResult');if(!node)return;
    ensureStyles();
    if(!Object.prototype.hasOwnProperty.call(duration,period))period='24h';
    const now=Date.now(),rows=pairedSamples(archive,period,now);
    const win=rows.filter(r=>r.speed!==null||r.gust!==null);
    const sea=rows.filter(r=>r.wave!==null||r.period!==null);
    node.innerHTML='<section class="ais-meteo">'+currentConditions(data,remote)+
      '<h3>Confronto storico AIS e previsioni meteo</h3>'+
      '<p>Ogni dato meteo è stato associato al campione AIS nel momento della raccolta, '+
      'con tempi e fonte verificati. Non è una misura del meteo al passaggio delle navi e '+
      'non dimostra relazioni di causa-effetto.</p>'+
      (rows.length?'<p>Campioni accoppiati nel periodo: '+rows.length+
        '; con vento: '+win.length+'; con onde: '+sea.length+
        '. I campioni precedenti all’attivazione dell’analisi restano senza meteo storico.</p>'+
        '<div class="ais-meteo-grid">'+
        pairedChart(win,period,now,'AIS · vento e raffiche previste a Giammoro',
          ['speed','gust'],'km/h')+
        pairedChart(sea,period,now,'AIS · altezza onde prevista nel Golfo di Milazzo',
          ['wave'],'m')+
        pairedChart(sea,period,now,'AIS · periodo onde previsto nel Golfo di Milazzo',
          ['period'],'s')+
        '</div>'+pairedTable(rows):
        '<div class="ais-meteo-message">Non ci sono ancora campioni AIS con previsioni meteo '+
        'associate per questo periodo. La registrazione parte dai nuovi aggiornamenti, '+
        'senza ricostruire condizioni passate.</div>')+
      '<p>Fonte AIS: <a href="https://openwaters.io/ais/" target="_blank" rel="noopener noreferrer">Open Waters AIS</a>. '+
      'Vento: consenso multi-modello Giammoro; onde: Open-Meteo Marine per il Golfo. '+
      'Nessuna interpolazione delle lacune, nessun transito dedotto da snapshot AIS. '+
      'La copertura della rete AIS può variare e i valori meteo sono previsioni modellistiche, non osservazioni.</p></section>';
  }
  window.renderAisMeteoPanel=render;
})();
