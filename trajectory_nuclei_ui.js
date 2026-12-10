(() => {
  'use strict';
  // Schematic geographic model: NO radar imagery, NO extrapolation from one frame.
  const previousRender = window.renderForecastDashboard;
  const byId = id => document.getElementById(id);
  const CENTER = {lat: 38.2018, lon: 15.31816};
  const RADAR_URL = 'https://radar.protezionecivile.it/#/pages/dashboard?zoom=6';
  const COMPASS = ['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSW','SW','WSW','W','WNW','NW','NNW'];
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const number = value => {
    if (value === null || value === undefined || value === '' || typeof value === 'boolean') return null;
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  };
  const safePoint = p => p && number(p.lat) !== null && number(p.lon) !== null &&
    p.lat >= 35 && p.lat <= 41 && p.lon >= 12 && p.lon <= 19;
  const stamp = value => {
    const n = Date.parse(value || '');
    return Number.isFinite(n) ? n : null;
  };
  const recent = (value, limit = 35) => {
    const t = stamp(value);
    return t !== null && Date.now() - t >= -5*60000 && Date.now() - t <= limit*60000;
  };
  const fmt = (n, decimals = 0) => number(n) === null ? '—' :
    number(n).toLocaleString('it-IT', {maximumFractionDigits:decimals});
  const time = value => {
    const t = stamp(value);
    return t === null ? 'orario non verificato' : new Intl.DateTimeFormat('it-IT',{
      timeZone:'Europe/Rome',hour:'2-digit',minute:'2-digit'
    }).format(new Date(t));
  };
  const bearingName = deg => number(deg) === null ? '—' :
    COMPASS[Math.round(((number(deg)%360)+360)%360/22.5)%16];
  const project = p => ({
    x: 320 + (p.lon-CENTER.lon)*111.32*Math.cos((p.lat+CENTER.lat)*Math.PI/360)*3.65,
    y: 220 - (p.lat-CENTER.lat)*111.32*3.65
  });
  const pointDistance = (a,b) => Math.hypot(project(a).x-project(b).x,project(a).y-project(b).y)/3.65;
  const state = {data:null,demo:false,scenario:'approach',selected:0,frame:-1};
  let trackPlayback=null;
  const stopPlayback=()=>{if(trackPlayback!==null){clearInterval(trackPlayback);trackPlayback=null;}};
  const demoTime = ago => new Date(Date.now()-ago*60000).toISOString();
  const SCENARIOS = {
    approach:{label:'In avvicinamento',positions:[[38.076,15.107],[38.121,15.170],[38.166,15.233]],
      direction:45,speed:33,approaching:true,rate:24,eta:12,closest:1.9,quality:'good'},
    away:{label:'In allontanamento',positions:[[38.166,15.233],[38.121,15.170],[38.076,15.107]],
      direction:225,speed:33,approaching:false,rate:-24,quality:'good'},
    lateral:{label:'Transito laterale',positions:[[38.320,15.170],[38.320,15.220],[38.320,15.270]],
      direction:90,speed:18,approaching:false,rate:0,quality:'good'},
    uncertain:{label:'Tracking incerto',positions:[[38.076,15.107],[38.121,15.170],[38.166,15.233]],
      direction:45,speed:33,approaching:true,rate:24,quality:'suspect'}
  };
  function demoData() {
    const scenario=SCENARIOS[state.scenario]||SCENARIOS.approach;
    const trackId='ESEMPIO-NON-REALE';
    const history=scenario.positions.map(([lat,lon],i)=>({
      track_id:trackId,timestamp:demoTime(30-i*15),lat,lon,
      peak_value:[3.2,5.7,8.1][i],pixels:[23,32,42][i]
    }));
    const last=history[2];
    const cell={...last,peak_value:last.peak_value,mean_value:6.1};
    return {
      meta:{last_check_iso:demoTime(0)},
      nowcast_tracking:{
        status:'detected',product:'SRI',unit:'mm/h',timestamp:last.timestamp,
        track_id:trackId,tracked_cell:cell,cell,
        candidates:[cell,{lat:38.325,lon:15.405,peak_value:2.4,pixels:12}],
        track_history:history,association:{status:scenario.quality==='good'?'matched':'suspect'},
        track_quality:{status:scenario.quality},
        motion:{status:scenario.quality==='good'?'tracked':'suspect_association',
          direction_deg:scenario.direction,speed_kmh:scenario.speed,
          approach_rate_kmh:scenario.rate,approaching:scenario.approaching,
          closest_approach_km:scenario.closest??null,
          eta_minutes:scenario.eta??null,frames:3}
      }
    };
  }
  function model() {
    const data = state.demo ? demoData() : (state.data||{});
    const tr = data.nowcast_tracking||{};
    const primary = tr.tracked_cell||tr.cell;
    const cells = [];
    if (tr.status==='detected'&&safePoint(primary)) cells.push({...primary,isTracked:true});
    for (const candidate of (Array.isArray(tr.candidates)?tr.candidates:[])) {
      if (!safePoint(candidate) || cells.some(c => pointDistance(c,candidate)<0.6)) continue;
      cells.push({...candidate,isTracked:false});
      if (cells.length>=6) break;
    }
    // Weak SRI echoes are observations, never tracked cells or ETA candidates.
    const echoSource=Array.isArray(tr.sri_weak_echoes)?tr.sri_weak_echoes:
      (tr.product==='SRI'&&Array.isArray(tr.weak_echoes)?tr.weak_echoes:[]);
    const weakEchoes=(state.demo?[]:echoSource).filter(safePoint).slice(0,20);
    const weakEchoTimestamp=tr.sri_weak_echo_timestamp||
      (tr.product==='SRI'?tr.timestamp:null);
    const p = cells[state.selected] || cells[0] || null;
    const sourceFresh = recent(data.meta?.last_check_iso) && recent(tr.timestamp);
    const history = (Array.isArray(tr.track_history)?tr.track_history:[])
      .filter(row => safePoint(row) && stamp(row.timestamp) !== null &&
        stamp(row.timestamp) <= stamp(tr.timestamp)+5*60000 &&
        stamp(row.timestamp) >= stamp(tr.timestamp)-90*60000 &&
        (tr.track_id ? row.track_id === tr.track_id : true))
      .sort((a,b) => stamp(a.timestamp)-stamp(b.timestamp))
      .slice(-10);
    const selectedFrame = state.frame>=0 && state.frame<history.length ? state.frame : history.length-1;
    const onLast = selectedFrame===history.length-1;
    const motion=tr.motion||{};
    const quality=tr.track_quality?.status;
    const coherentInterval=history.length>=2 &&
      stamp(history[history.length-1].timestamp)-stamp(history[history.length-2].timestamp)>=2*60000 &&
      stamp(history[history.length-1].timestamp)-stamp(history[history.length-2].timestamp)<=45*60000;
    const validated = !!(state.demo || sourceFresh) && !!p?.isTracked && onLast &&
      tr.status==='detected' && tr.association?.status==='matched' &&
      quality==='good' && motion.status==='tracked' &&
      history.length>=3 && number(motion.frames)>=3 && coherentInterval && number(motion.speed_kmh)!==null &&
      number(motion.direction_deg)!==null && motion.speed_kmh>0 && motion.speed_kmh<=90;
    const historyValid=history.length>=2 && coherentInterval && sourceFresh;
    return {data,tr,cells,weakEchoes,weakEchoTimestamp,p,history,selectedFrame,onLast,motion,validated,sourceFresh,historyValid,demo:state.demo,
      point:(!onLast && p?.isTracked && history[selectedFrame])?history[selectedFrame]:p};
  }
  function radialLabel(m) {
    if(!m.validated) return 'Non verificabile';
    if(m.motion.approaching===true) return 'In avvicinamento';
    const rate=number(m.motion.approach_rate_kmh);
    if(rate!==null && rate<=-3) return 'In allontanamento';
    if(rate!==null && rate>=3) return 'Si avvicina, ma rotta non diretta';
    return 'Transito laterale o non diretto';
  }
  function movementLabel(m) {
    if (!m.p) return 'Nessun nucleo localizzabile';
    if (!m.sourceFresh) return 'Osservazione non recente: traiettoria disattivata';
    if (!m.p.isTracked) return 'Nucleo secondario: direzione non stimabile';
    if (!m.onLast) return 'Osservazione passata: nessuna proiezione';
    if (m.tr.association?.status==='ambiguous' ||
        m.motion.status==='ambiguous_association')
      return 'Nuclei vicini indistinguibili: nuova traccia, rotta precedente interrotta';
    if (m.tr.track_quality?.status==='suspect' ||
        m.motion.status==='suspect_association') return 'Associazione incerta: traiettoria non valida';
    if (!m.validated) return 'Movimento non verificabile: servono fotogrammi coerenti';
    return 'Movimento stimato verso '+bearingName(m.motion.direction_deg)+
      ' · '+fmt(m.motion.speed_kmh,1)+' km/h · '+radialLabel(m);
  }
  function extendedAreaStatus(m) {
    if(m.demo)return 'SIMULAZIONE DIDATTICA: osservazioni non reali.';
    const radius=number(m.tr.scan_radius_km);
    if(!m.sourceFresh||radius===null||radius<105||m.tr.product!=='SRI'||
       !['detected','no_cell'].includes(m.tr.status))
      return 'Monitoraggio esteso 105 km: copertura o scansione SRI non verificabile.';
    const located=(m.tr.status==='detected'?m.cells:[]).filter(safePoint).map(cell=>({
      cell,dist:pointDistance(CENTER,cell)
    })).filter(r=>r.dist<=105).sort((a,b)=>a.dist-b.dist);
    if(!located.length){
      const weak=m.weakEchoes.filter(safePoint).map(cell=>pointDistance(CENTER,cell))
        .filter(d=>d<=105).sort((a,b)=>a-b);
      return weak.length?
        'Nessun nucleo SRI tracciabile entro 105 km; eco debole più vicino a '+
        fmt(weak[0],1)+' km. Nessuna rotta o ETA verificata.':
        'Nessun nucleo SRI tracciabile entro 105 km nella scansione acquisita. '+
        'Questo non equivale a certificare assenza di pioggia.';
    }
    const nearest=located[0],cell=nearest.cell;
    const c=project(cell),p=project(CENTER);
    const angle=(Math.atan2(c.x-p.x,p.y-c.y)*180/Math.PI+360)%360;
    let message='Nucleo SRI a '+fmt(nearest.dist,1)+' km da Giammoro, settore '+
      bearingName(angle)+' (posizione, non direzione di movimento).';
    if(cell.isTracked&&m.validated){
      message+=' Moto verificato verso '+bearingName(m.motion.direction_deg)+
        ' · '+fmt(m.motion.speed_kmh,1)+' km/h · '+radialLabel(m)+'.';
    }else{
      message+=' Direzione e possibile impatto non verificabili.';
    }
    return message;
  }
  function trend(m) {
    if (!m.p?.isTracked || !m.historyValid || m.tr.track_quality?.status!=='good')
      return 'Tendenza d’intensità non determinabile';
    const points = m.history.slice(-3);
    const first = number(points[0]?.peak_value), last = number(points[points.length-1]?.peak_value);
    if (first===null || last===null || points.length<2) return 'Tendenza d’intensità non determinabile';
    const threshold=m.tr.product==='VMI'?3:Math.max(0.8,Math.abs(first)*0.25);
    return last-first>threshold ? 'Segnale radar in aumento (indicativo)' :
      first-last>threshold ? 'Segnale radar in diminuzione (indicativo)' :
      'Segnale radar sostanzialmente stabile (indicativo)';
  }
  function projected(p,m,minutes) {
    const km=number(m.motion.speed_kmh)*(minutes/60),r=m.motion.direction_deg*Math.PI/180;
    return {lat:p.lat+km*Math.cos(r)/111.32,
      lon:p.lon+km*Math.sin(r)/(111.32*Math.cos(p.lat*Math.PI/180))};
  }
  function svg(m) {
    const base=project(CENTER),circles=[10,20,30,40,50].map(km=>
      '<circle class="trajectory-distance" cx="'+base.x+'" cy="'+base.y+'" r="'+km*3.65+'"/>'+
      '<text class="trajectory-ring-label" x="'+(base.x+km*3.65+3)+'" y="'+(base.y-4)+'">'+km+' km</text>').join('');
    let path='';
    if(m.p?.isTracked && m.history.length>1) {
      path='<polyline class="trajectory-history-line" points="'+
        m.history.map(p=>{const c=project(p);return c.x+','+c.y}).join(' ')+'"/>';
      path+=m.history.map((p,i)=>{
        const c=project(p);
        return '<circle class="trajectory-history-point'+(i===m.selectedFrame?' trajectory-history-current':'')+
          '" cx="'+c.x+'" cy="'+c.y+'" r="'+(i===m.selectedFrame?6:3.5)+'"/>';
      }).join('');
    }
    let prediction='';
    if(m.validated && m.point) {
      const start=project(m.point),end=project(projected(m.point,m,30));
      prediction='<line class="trajectory-vector" x1="'+start.x+'" y1="'+start.y+
        '" x2="'+end.x+'" y2="'+end.y+'" marker-end="url(#trajectoryArrow)"/>'+
        '<text class="trajectory-projection-label" x="'+(end.x+8)+'" y="'+(end.y-7)+'">+30 min · ipotesi</text>';
    }
    const dots=m.cells.map((c,i)=>{
      const p=project(c),active=i===state.selected;
      return '<g data-trajectory-cell="'+i+'" role="button" tabindex="0" aria-label="Seleziona nucleo '+(i+1)+'">'+
        '<circle class="trajectory-cell-halo'+(active?' selected':'')+'" cx="'+p.x+'" cy="'+p.y+'" r="'+(active?13:10)+'"/>'+
        '<circle class="trajectory-cell-marker'+(active?' selected':'')+'" cx="'+p.x+'" cy="'+p.y+'" r="6"/>'+
        '<text class="trajectory-cell-label" x="'+(p.x+12)+'" y="'+(p.y+4)+'">'+(i+1)+'</text></g>';
    }).join('');
    const cursor=m.point && m.p?.isTracked && !m.onLast ? (()=> {
      const p=project(m.point);
      return '<circle class="trajectory-selected-frame" cx="'+p.x+'" cy="'+p.y+'" r="9"/>';
    })():'';
    return '<svg class="trajectory-svg" viewBox="0 0 640 440" role="img" aria-label="Schema geografico dei nuclei rispetto a Giammoro; non è una mappa radar">'+
      '<defs><marker id="trajectoryArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10Z" fill="#146d94"/></marker></defs>'+
      '<rect class="trajectory-background" width="640" height="440"/>'+
      '<line class="trajectory-axis" x1="320" y1="8" x2="320" y2="432"/>'+
      '<line class="trajectory-axis" x1="8" y1="220" x2="632" y2="220"/>'+
      circles+
      '<text class="trajectory-compass" x="320" y="24" text-anchor="middle">N</text>'+
      '<text class="trajectory-compass" x="624" y="215" text-anchor="end">E</text>'+
      '<text class="trajectory-compass" x="320" y="430" text-anchor="middle">S</text>'+
      '<text class="trajectory-compass" x="16" y="215">O</text>'+
      path+prediction+dots+cursor+
      '<circle class="trajectory-reference" cx="320" cy="220" r="7"/>'+
      '<text class="trajectory-reference-label" x="331" y="214">Giammoro</text>'+
      '</svg>';
  }
  function css() {
    if(byId('trajectoryStyles'))return;
    const style=document.createElement('style');style.id='trajectoryStyles';
    style.textContent=[
      '.trajectory-panel{margin-top:16px;min-width:0;overflow:hidden;overflow-wrap:anywhere}',
      '.trajectory-head{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:12px;min-width:0}',
      '.trajectory-head>div{min-width:0;max-width:100%}',
      '.trajectory-head h2{margin:0 0 5px;font-size:21px}',
      '.trajectory-head p,.trajectory-notice{margin:0;color:var(--muted);font-size:12px;line-height:1.55}',
      '.trajectory-layout{display:grid;grid-template-columns:minmax(0,1fr);gap:13px}',
      '.trajectory-map{min-width:0;overflow:hidden;border:1px solid var(--line);border-radius:14px;background:var(--surface2)}',
      '.trajectory-geographic-head{padding:10px 12px;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px}',
      '.trajectory-geographic-head span{font-size:11px;color:var(--muted)}',
      '.trajectory-geo-map{height:clamp(390px,58vh,660px);position:relative;background:var(--surface2);z-index:0}',
      '.trajectory-geo-map .leaflet-container{font-family:inherit}',
      '.trajectory-radar-controls{display:flex;gap:8px;flex-wrap:wrap;align-items:center;padding:11px}',
      '.trajectory-radar-controls input{min-width:85px;flex:1;accent-color:var(--accent)}',
      '.trajectory-radar-time{margin:0 12px 8px;font-size:12px;font-weight:650;overflow-wrap:anywhere}',
      '.trajectory-radar-legend{display:flex;align-items:center;flex-wrap:wrap;gap:5px;font-size:10px;color:var(--text);padding:4px 12px}',
      '.trajectory-radar-legend>span{font-weight:760;margin-right:5px}',
      '.trajectory-radar-legend i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-left:4px}',
      '.trajectory-radar-credit{font-size:10px;color:var(--muted);padding:4px 12px 10px;margin:0;line-height:1.55}',
      '.trajectory-radar-credit a{color:var(--accent)}',
      '.trajectory-schematic{margin:8px 11px 11px;border-top:1px solid var(--line);padding-top:10px}',
      '.trajectory-schematic>strong{font-size:12px;padding-left:4px}',
      '@media(max-width:620px){.trajectory-geo-map{height:310px}.trajectory-radar-controls{gap:6px;padding:8px}.trajectory-radar-controls>.trajectory-control{font-size:11px;padding:5px 7px}}',
      '.trajectory-svg{display:block;width:100%;height:auto;max-height:440px}',
      '.trajectory-background{fill:var(--surface2)}',
      '.trajectory-distance{fill:none;stroke:var(--line);stroke-width:1}',
      '.trajectory-axis{stroke:var(--line);stroke-dasharray:3 6;opacity:.7}',
      '.trajectory-ring-label,.trajectory-compass{fill:var(--muted);font-size:12px;font-weight:650}',
      '.trajectory-reference{fill:#108263;stroke:var(--surface);stroke-width:3}',
      '.trajectory-reference-label{fill:var(--text);font-size:14px;font-weight:750}',
      '.trajectory-cell-halo{fill:rgba(37,131,166,.18);stroke:#167f9e;stroke-width:2}',
      '.trajectory-cell-halo.selected{fill:rgba(37,131,166,.27);stroke-width:3}',
      '.trajectory-cell-marker{fill:#298da7;stroke:var(--surface);stroke-width:1.5}',
      '.trajectory-cell-marker.selected{fill:#065a7c}',
      '.trajectory-cell-label{fill:var(--text);font-size:14px;font-weight:800;paint-order:stroke;stroke:var(--surface2);stroke-width:3}',
      '.trajectory-history-line{fill:none;stroke:#8c659a;stroke-width:3;stroke-linecap:round;stroke-dasharray:5 5}',
      '.trajectory-history-point{fill:#916baa;stroke:var(--surface2);stroke-width:2}',
      '.trajectory-history-current{fill:#693b84}',
      '.trajectory-selected-frame{fill:none;stroke:#693b84;stroke-width:3}',
      '.trajectory-vector{stroke:#146d94;stroke-width:4;stroke-dasharray:10 6}',
      '.trajectory-projection-label{font-size:12px;font-weight:700;fill:var(--text);paint-order:stroke;stroke:var(--surface2);stroke-width:3}',
      '.trajectory-side{display:grid;gap:10px;align-content:start;min-width:0}',
      '.trajectory-box{border:1px solid var(--line);background:var(--surface2);border-radius:12px;padding:12px;min-width:0}',
      '.trajectory-box h3{margin:0 0 8px;font-size:15px}',
      '.trajectory-details{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}',
      '.trajectory-details small{color:var(--muted);font-size:11px;display:block}',
      '.trajectory-details b{font-size:14px;overflow-wrap:anywhere}',
      '.trajectory-status{font-size:14px;font-weight:740;line-height:1.45;margin:4px 0 7px}',
      '.trajectory-caption{font-size:12px;color:var(--muted);line-height:1.5;margin:6px 0 0}',
      '.trajectory-choices{display:flex;flex-wrap:wrap;gap:7px}',
      '.trajectory-control{border:1px solid var(--line);border-radius:10px;min-height:40px;padding:7px 10px;background:var(--surface);color:var(--text);font:inherit;font-weight:670;font-size:12px;cursor:pointer;max-width:100%;white-space:normal}',
      '.trajectory-integrated-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin:12px 0 8px}',
      '.trajectory-advanced{border:1px solid var(--line);border-radius:11px;margin:10px 0;background:var(--surface2);overflow:hidden}',
      '.trajectory-advanced>summary{cursor:pointer;padding:12px;font-size:13px;font-weight:750;color:var(--text)}',
      '.trajectory-advanced>summary:focus-visible{outline:2px solid var(--accent);outline-offset:-3px}',
      '.trajectory-advanced[open]>summary{border-bottom:1px solid var(--line)}',
      '.trajectory-advanced>.trajectory-reading,.trajectory-advanced>.trajectory-radar-controls,.trajectory-advanced>.trajectory-radar-time,.trajectory-advanced>.trajectory-radar-credit{margin:8px 10px}',
      '.trajectory-live-legend{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:9px 12px;font-size:11px;border-top:1px solid var(--line)}',
      '.trajectory-live-legend span{display:inline-flex;align-items:center;gap:5px;border:1px solid var(--line);background:var(--surface);padding:5px 8px;border-radius:20px}',
      '.trajectory-live-legend i{display:inline-block;width:11px;height:11px;border-radius:3px}',
      '.trajectory-radar-legend[hidden],.trajectory-radar-controls[hidden]{display:none!important}',
      '.trajectory-geo-map .trajectory-motion-icon{border:0;background:transparent}',
      '.trajectory-geo-map .trajectory-motion-icon span{display:block;white-space:nowrap;transform:translate(-50%,-100%);background:rgba(17,55,80,.95);border:1px solid #fff;color:#fff;padding:3px 6px;border-radius:6px;font-size:11px;font-weight:800;box-shadow:0 2px 6px rgba(0,0,0,.2)}',
      '.trajectory-integrated-head strong{font-size:16px}',
      '.trajectory-integrated-controls{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:8px 0 12px}',
      '.trajectory-integrated-controls button[aria-pressed="true"]{border:2px solid #177d79;background:var(--surface2);font-weight:800}',
      '.trajectory-integrated-info{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;margin:8px 0 12px}',
      '.trajectory-integrated-info span{font-size:12px;padding:9px 10px;border:1px solid var(--line);border-radius:10px;background:var(--surface2);overflow-wrap:anywhere}',
      '.trajectory-unified-timeline{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:8px;align-items:center;margin:10px 0;padding:12px;border:1px solid var(--line);border-radius:12px;background:var(--surface2)}',
      '.trajectory-unified-timeline input{width:100%;min-width:0;accent-color:var(--accent)}',
      '.trajectory-unified-status{grid-column:1/-1;font-size:12px;font-weight:650;line-height:1.55}',
      '.trajectory-unified-sources{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:7px}',
      '.trajectory-unified-sources span{font-size:11px;border-radius:20px;border:1px solid var(--line);padding:4px 9px;background:var(--surface)}',
      '.trajectory-unified-sources .missing{border-style:dashed;color:var(--muted)}',
      '.trajectory-unified-sources .forecast{border-color:#5497bc;background:var(--surface)}',
      '@media(max-width:620px){.trajectory-unified-timeline{grid-template-columns:1fr auto}.trajectory-unified-timeline input{grid-column:1/-1;grid-row:2}.trajectory-unified-timeline>button{grid-column:1}.trajectory-unified-timeline>strong{grid-column:2;grid-row:1}}',
      '@media(max-width:850px){.trajectory-integrated-info{grid-template-columns:repeat(2,minmax(0,1fr))}}',
      '@media(max-width:620px){.trajectory-integrated-info{grid-template-columns:1fr}}',
      '.trajectory-control.active{background:var(--accent);color:var(--surface);border-color:var(--accent)}',
      '.trajectory-control:disabled{opacity:.5;cursor:default}',
      '.trajectory-timeline{display:flex;gap:9px;align-items:center;margin-top:8px;flex-wrap:wrap}',
      '.trajectory-timeline input{flex:1;min-width:100px;accent-color:var(--accent)}',
      '.trajectory-demo-banner{border:2px solid #b56d31;border-radius:12px;padding:12px;margin:10px 0;background:var(--surface2);font-weight:770;font-size:13px}',
      '.trajectory-scenarios{margin:0 0 12px}',
      '.trajectory-quick-status{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0 12px}',
      '.trajectory-quick-status span{display:inline-flex;gap:7px;align-items:center;padding:8px 11px;border-radius:20px;background:var(--surface2);border:1px solid var(--line);font-size:12px;font-weight:750}',
      '.trajectory-quick-status i{width:12px;height:12px;display:inline-block;border-radius:50%;border:2px solid #fff;box-shadow:0 0 0 2px #57697a}',
      '.trajectory-quick-status .tracked{background:#e56a10}.trajectory-quick-status .weak{background:#ffd08a;border:2px dashed #c66d14}.trajectory-quick-status .reference{background:#147f62}',
      '.trajectory-reading{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin:12px 0}',
      '.trajectory-reading>div{background:var(--surface2);border:1px solid var(--line);border-radius:11px;padding:10px;min-width:0}',
      '.trajectory-reading small{display:block;color:var(--muted);font-size:11px}',
      '.trajectory-reading strong{display:block;font-size:15px;overflow-wrap:anywhere}',
      '@media(max-width:620px){.trajectory-reading{grid-template-columns:minmax(0,1fr)}}',
      '.trajectory-fallback{margin:16px;color:var(--muted);font-size:13px;text-align:center}',
      '.trajectory-foot{margin-top:10px;color:var(--muted);font-size:11px;line-height:1.5}',
      '@media(max-width:850px){.trajectory-layout{grid-template-columns:minmax(0,1fr)}}',
      '@media(max-width:420px){.trajectory-details{grid-template-columns:repeat(2,minmax(0,1fr))}.trajectory-head h2{font-size:19px}}'
    ].join('\n');
    document.head.appendChild(style);
  }
  function section() {
    css();
    let node=byId('trajectoryNucleiSection');
    if(node)return node;
    // Select the Analisi content root, not the .expert-only metadata in the header.
    const expert=document.querySelector('main.wrap > .expert-only');
    if(!expert)return null;
    node=document.createElement('section');
    node.id='trajectoryNucleiSection';
    node.className='section card trajectory-panel';
    // First panel of Analisi: immediately below the navigation menu (home view hidden).
    expert.insertBefore(node,expert.firstElementChild);
    return node;
  }
  function render() {
    const target=section();if(!target)return;
    const opened=['trajectoryQualityDetails','trajectoryTechnicalDetails','trajectorySourcesDetails']
      .filter(id=>byId(id)?.open);
    const m=model();
    const available=m.tr.status==='detected'&&m.cells.length>0;
    const main=m.p, observed=m.point||main;
    const delta=main&&observed ? project(observed) : null;
    const dist=delta ? Math.hypot(delta.x-320,delta.y-220)/3.65 : null;
    const bearing=delta ? (Math.atan2(delta.x-320,220-delta.y)*180/Math.PI+360)%360 : null;
    const eta=m.validated && m.motion.approaching===true && number(m.motion.eta_minutes)!==null &&
      m.motion.eta_minutes>=0 && m.motion.eta_minutes<=180 ? fmt(m.motion.eta_minutes)+' min':'Non stimabile';
    const latestTime=m.tr.timestamp?time(m.tr.timestamp):'non disponibile';
    const choices=m.cells.map((c,i)=>'<button type="button" class="trajectory-control'+
      (i===state.selected?' active':'')+'" data-trajectory-select="'+i+
      '" aria-pressed="'+(i===state.selected)+'">Nucleo '+(i+1)+(c.isTracked?' · principale':'')+'</button>').join('');
    const history=m.history;
    const rangeMax=Math.max(0,history.length-1);
    const disabled=history.length<2?' disabled':'';
    const sim=state.demo?'<div class="trajectory-demo-banner">SIMULAZIONE DIDATTICA · DATI INVENTATI, NON SONO OSSERVAZIONI REALI. Nessun dato di prova è inviato al motore di allerta.</div>'+
      '<div class="trajectory-choices trajectory-scenarios" role="group" aria-label="Scenario didattico">'+
      Object.entries(SCENARIOS).map(([key,config])=>'<button type="button" class="trajectory-control'+
      (state.scenario===key?' active':'')+'" data-trajectory-scenario="'+key+
      '" aria-pressed="'+(state.scenario===key)+'">'+esc(config.label)+'</button>').join('')+
      '</div>':'';
    const headline=available?movementLabel(m):
      m.tr.status==='no_cell'?'Nessun nucleo definito nel prodotto analizzato':
      'Posizione dei nuclei non verificabile in questo ciclo';
    target.innerHTML=
      '<header class="trajectory-head"><div><h2>Radar Meteo Integrato</h2>'+
      '<p>Echi di precipitazione e movimento intorno a Giammoro · raggio 30 km. '+
      'Orari distinti per fonte: le proiezioni non sono previsioni autonome.</p></div>'+
      '<div class="trajectory-choices"><button type="button" id="trajectoryDemoToggle" class="trajectory-control">'+
      (state.demo?'Torna ai dati reali':'Prova simulazione')+'</button>'+
      '<a class="source-link trajectory-control" href="'+RADAR_URL+
      '" target="_blank" rel="noopener noreferrer">Radar ufficiale</a></div></header>'+
      sim+
      '<div id="trajectoryRealReplay" aria-label="Replay storico di osservazioni reali"></div>'+
      '<p id="trajectoryExtendedArea" role="status" class="trajectory-caption" style="border:1px solid var(--line);border-radius:10px;padding:10px;margin:10px 0">'+
      '<strong>Monitoraggio esteso · 105 km</strong> · '+esc(extendedAreaStatus(m))+'</p>'+
       '<div class="trajectory-quick-status" aria-label="Legenda e conteggio osservazioni">'+
       '<span><i class="tracked"></i>'+m.cells.length+' nuclei rilevati</span>'+
       '<span><i class="weak"></i>'+m.weakEchoes.length+' echi SRI deboli non confermati</span>'+
       '<span><i class="reference"></i>Giammoro</span></div>'+
      (!state.demo&&!m.cells.length?
        '<p class="trajectory-caption" role="status" style="border:1px solid var(--line);border-radius:10px;padding:12px;margin:10px 0">'+
        '<strong>Esito del tracking SRI · '+esc(time(m.tr.timestamp))+'</strong> · '+
        (m.sourceFresh&&m.tr.status==='no_cell'?
          (m.weakEchoes.length?
            'Nessun nucleo organizzato confermato; sono disponibili '+m.weakEchoes.length+' echi deboli non tracciabili.':
            'Nessun nucleo o eco debole rilevato nel raggio di monitoraggio nel prodotto radar acquisito.'):
          'Dati radar non disponibili o non sufficientemente recenti: nessuna conclusione sulla presenza di precipitazioni.')+
        ' Le nubi visibili nelle immagini satellitari non equivalgono a precipitazioni radar e non permettono di stimare una traiettoria.</p>'
        :'')+
      (!state.demo&&m.weakEchoes.length?
        '<p class="trajectory-caption" style="margin:10px 0">Radar SRI: '+m.weakEchoes.length+
        ' area/e con echi deboli osservati (0,25 mm/h fino alla soglia del tracking). '+
        'Cerchi arancioni tratteggiati sulla mappa: <strong>non sono nuclei confermati</strong> e non producono traiettorie o ETA.</p>':'')+
      '<details class="trajectory-advanced" id="trajectoryQualityDetails"><summary>Dettagli del nucleo e verifica del tracking</summary>'+
      '<div class="trajectory-reading" aria-label="Lettura rapida del nucleo">'+
      '<div><small>Posizione rispetto a Giammoro</small><strong>'+
      esc(!available?'Non rilevabile':bearingName(bearing)+' · '+fmt(dist,1)+' km')+'</strong></div>'+
      '<div><small>Direzione di spostamento</small><strong>'+
      esc(m.validated?'Verso '+bearingName(m.motion.direction_deg)+' · '+fmt(m.motion.speed_kmh,1)+' km/h':'Non verificata')+'</strong></div>'+
      '<div><small>Tendenza rispetto a Giammoro</small><strong>'+esc(radialLabel(m))+'</strong></div></div>'+
      '<div class="trajectory-reading" aria-label="Verifica retrospettiva della traiettoria">'+
      [15,30].map(h=>{
        const row=m.tr.trajectory_verification?.horizons?.[String(h)]||{};
        const count=number(row.samples)||0;
        const err=number(row.mean_error_km);
        const tracks=number(row.distinct_tracks)||0;
        const median=number(row.median_error_km), p90=number(row.p90_error_km);
        const ready=row.assessment==='descriptive'&&count>=10&&tracks>=3;
        const description=ready&&median!==null&&p90!==null
          ? 'Mediana '+fmt(median,2)+' km · P90 '+fmt(p90,2)+' km'
          : 'Campione insufficiente ('+count+'/10 confronti · '+tracks+'/3 nuclei)';
        return '<div><small>Coerenza traiettoria +'+h+' min</small><strong>'+
          esc(description)+'</strong><small>'+
          esc(ready&&err!==null?'Errore medio '+fmt(err,2)+' km · metrica descrittiva':'Nessuna valutazione di affidabilità')+
          '</small></div>';
      }).join('')+
      '<div><small>Metodo</small><strong>Solo medesimo track · ±5 min</strong>'+
      '<small>Campione minimo 10 confronti su 3 nuclei distinti. Non è una probabilità di pioggia.</small></div></div></details>'+
      '<div class="trajectory-layout"><div class="trajectory-map">'+
      '<div class="trajectory-geographic-head"><strong>Radar all-inclusive · Giammoro e dintorni</strong>'+
      '<span>Base OpenStreetMap · SRI Radar-DPC (quando disponibile)</span></div>'+
      '<div class="trajectory-integrated-head"><strong>Livelli del radar</strong><small>Area iniziale: 30 km · zoom libero</small></div>'+
      '<div class="trajectory-integrated-controls" id="trajectoryIntegratedLayers" role="group" aria-label="Livelli integrati sulla mappa">'+
      '<button class="trajectory-control" type="button" data-integrated-layer="nuclei" aria-pressed="true">Nuclei ed echi</button>'+
      '<button class="trajectory-control" type="button" data-integrated-layer="lightning" aria-pressed="true">Fulmini · 30 km</button>'+
      '<button class="trajectory-control" type="button" data-integrated-layer="wind" aria-pressed="false">Vento locale</button>'+
      '<button class="trajectory-control" type="button" data-integrated-layer="stations" aria-pressed="false">Stazioni</button>'+
      '</div>'+
      '<div class="trajectory-unified-timeline" id="trajectoryUnifiedTimeline" aria-label="Cronologia osservativa unificata">'+
      '<button class="trajectory-control" type="button" id="trajectoryUnifiedPlay" disabled>Riproduci osservazioni</button>'+
      '<input type="range" id="trajectoryUnifiedSlider" min="0" max="0" value="0" disabled aria-label="Istante della cronologia meteorologica condivisa">'+
      '<strong id="trajectoryUnifiedClock" style="font-size:12px">Orario da verificare</strong>'+
      '<div id="trajectoryUnifiedStatus" class="trajectory-unified-status" role="status">Caricamento orari radar e satellite.</div>'+
      '<div id="trajectoryUnifiedSources" class="trajectory-unified-sources" aria-label="Disponibilità dei dati all’istante selezionato"></div>'+
      '<button class="trajectory-control" type="button" id="trajectoryUnifiedCompare" disabled aria-pressed="false">Sovrapponi SRI + IR (±5 min)</button>'+
      '</div>'+
      '<div class="trajectory-integrated-info" id="trajectoryIntegratedInfo" role="status" aria-label="Stato dei livelli del radar">'+
      '<span>Radar: caricamento dati osservati</span><span>Fulmini: verifica osservazione</span><span>Vento e stazioni: informazioni di contesto</span></div>'+
      '<div id="trajectoryGeoMap" class="trajectory-geo-map" role="region" aria-label="Mappa meteo integrata intorno a Giammoro">'+
      '<div class="trajectory-fallback">Mappa in preparazione. Schema geografico disponibile qui sotto.</div></div>'+
      '<div id="trajectoryLiveLegend" class="trajectory-live-legend" aria-live="polite" aria-label="Legenda dei dati attualmente rappresentati">'+
      '<span>Caricamento legenda osservativa…</span></div>'+
      '<details class="trajectory-advanced" id="trajectoryTechnicalDetails"><summary>Controlli radar e verifica delle sorgenti</summary>'+
      '<div class="trajectory-box" id="trajectoryStraitComparison" aria-live="polite" style="margin:10px 0;padding:12px">'+
      '<strong>Monitoraggio 30 km da Giammoro · Radar SRI / Satellite MTG</strong>'+
      '<p id="trajectoryStraitComparisonStatus" class="trajectory-caption">Verifica osservazioni e allineamento temporale in corso.</p>'+
      '<p class="trajectory-caption">Il confronto copre un cerchio di 30 km centrato su Giammoro, in ogni direzione (costa, mare, rilievi e parte dello Stretto). Le nubi satellitari non sono automaticamente precipitazioni radar o nuclei tracciabili.</p>'+
      '</div>'+
      '<div class="trajectory-radar-controls" id="trajectoryRadarControls">'+
      '<button class="trajectory-control" type="button" id="trajectoryRadarPlay" disabled>Riproduci radar</button>'+
      '<input type="range" id="trajectoryRadarTimeline" min="0" max="0" value="0" disabled aria-label="Fotogramma radar SRI ufficiale">'+
      '<button class="trajectory-control" type="button" id="trajectoryRadarToggle" aria-pressed="true">Radar: visibile</button>'+
      '</div></details><div class="trajectory-radar-controls" id="trajectorySatelliteControls" aria-label="Monitoraggio nuvolosità satellitare MTG">'+
      '<strong style="font-size:12px">Satellite MTG · nuvolosità</strong>'+
      '<button class="trajectory-control" type="button" data-satellite-view="radar" aria-pressed="true">Radar SRI</button>'+
      '<button class="trajectory-control" type="button" data-satellite-view="cloudtype" aria-pressed="false">Tipi di nube · giorno</button>'+
      '<button class="trajectory-control" type="button" data-satellite-view="geocolour" aria-pressed="false">GeoColour · giorno/notte</button>'+
      '<button class="trajectory-control" type="button" data-satellite-view="infrared" aria-pressed="false">IR 10,5 µm · orario verificato</button>'+
      '</div><div class="trajectory-radar-controls" id="trajectoryInfraredControls" hidden>'+
      '<button class="trajectory-control" type="button" data-ir-frame="0" disabled>IR precedente</button>'+
      '<button class="trajectory-control" type="button" data-ir-frame="1" disabled>IR recente</button>'+
      '</div><p class="trajectory-radar-time" id="trajectorySatelliteStatus" role="status">'+
      'Satellite MTG: seleziona un prodotto per confrontare la copertura nuvolosa con le precipitazioni. Orario satellitare non ancora verificato.</p>'+
      '<details class="trajectory-advanced" id="trajectorySourcesDetails"><summary>Fonti satellitari e note scientifiche</summary>'+
      '<p class="trajectory-radar-credit">Fonte satellite: <a href="https://view.eumetsat.int/productviewer/productDetails/mtg_fd%3Argb_cloudtype" target="_blank" rel="noopener noreferrer">EUMETView Cloud Type RGB</a> · '+
      '<a href="https://view.eumetsat.int/productviewer/productDetails/mtg_fd%3Argb_geocolour" target="_blank" rel="noopener noreferrer">GeoColour RGB</a> · '+
      '<a href="https://view.eumetsat.int/productviewer/productDetails/mtg_fd%3Air105_hrfi" target="_blank" rel="noopener noreferrer">IR10,5 µm</a>. '+
      'Cloud Type utilizza canali solari ed è diurno. Il confronto IR10,5 mostra due immagini visualizzate dal WMS con orari controllati; NON misura raffreddamento in °C, e non certifica formazione di temporali. Nessuna classificazione convettiva automatica attiva.</p>'+
      '<p class="trajectory-radar-time" id="trajectoryCtthStatus" role="status">Temperatura sommità nuvolose MTG CTTH L2: verifiche non ancora disponibili.</p></details>'+
      '<div class="trajectory-radar-controls" id="trajectorySpatialControls" aria-label="Proiezione radar spaziale sperimentale">'+
      '<strong style="font-size:12px">Proiezione spaziale sperimentale</strong>'+
      '<button class="trajectory-control" type="button" data-spatial-horizon="0" aria-pressed="true">Osservato</button>'+
      '<button class="trajectory-control" type="button" data-spatial-horizon="15" disabled>+15 min</button>'+
      '<button class="trajectory-control" type="button" data-spatial-horizon="30" disabled>+30 min</button>'+
      '<button class="trajectory-control" type="button" data-spatial-horizon="60" disabled>+60 min</button>'+
      '</div><p class="trajectory-radar-time" id="trajectorySpatialStatus" role="status">Proiezione sperimentale in verifica; non sostituisce osservazioni o allerte.</p>'+
      '<p class="trajectory-radar-time" id="trajectoryRadarFrameLabel" role="status">Fotogrammi Radar-DPC non ancora caricati.</p>'+
      '<div class="trajectory-radar-legend" id="trajectoryIntensityLegend" hidden><span>Scala SRI (mm/h)</span>'+
      '<i style="background:#2a9b66"></i>0,25–1 <i style="background:#4ec356"></i>1–2,5 '+
      '<i style="background:#ced639"></i>2,5–5 <i style="background:#faac25"></i>5–10 '+
      '<i style="background:#e65b30"></i>10–20 <i style="background:#a3387a"></i>20+</div>'+
      '<p class="trajectory-radar-credit">Fotogrammi georiferiti SRI, fonte Radar-DPC © Dipartimento della Protezione Civile · '+
      '<a href="https://creativecommons.org/licenses/by-sa/4.0/deed.it" target="_blank" rel="noopener noreferrer">CC BY-SA 4.0</a>. '+
      'Zone trasparenti: nessun pixel visualizzato sopra soglia oppure copertura assente, non prova di assenza di pioggia.</p>'+
      '<div class="trajectory-schematic"><strong>Schema dei centroidi osservati</strong>'+
      (available?svg(m):'<div class="trajectory-fallback">Nessun nucleo cartografabile verificato. Il radar può avere copertura incompleta.</div>')+
      '</div>'+
      '</div><div class="trajectory-side"><div class="trajectory-box"><h3>Situazione per Giammoro</h3>'+
      '<p class="trajectory-status" id="trajectoryMovement">'+esc(headline)+'</p>'+
      '<div class="trajectory-details">'+
      '<div><small>Provenienza</small><b>'+esc(bearing===null?'—':bearingName(bearing)+' di Giammoro')+'</b></div>'+
      '<div><small>Distanza dal centro</small><b>'+esc(fmt(dist,1))+' km</b></div>'+
      '<div><small>Movimento</small><b>'+esc(m.validated?bearingName(m.motion.direction_deg):'Non verificato')+'</b></div>'+
      '<div><small>Tendenza verso Giammoro</small><b>'+esc(radialLabel(m))+'</b></div>'+
      '<div><small>Picco radar</small><b>'+esc(fmt(observed?.peak_value,1))+' '+esc(m.tr.unit||'')+'</b></div>'+
      '<div><small>Ingresso entro 5 km</small><b>'+esc(eta)+'</b></div>'+
      '</div><p class="trajectory-caption">'+esc(trend(m))+'</p>'+
      '<p class="trajectory-caption">Osservazione radar '+esc(latestTime)+' · '+esc(m.tr.product||'prodotto non disponibile')+
      (m.sourceFresh?' · recente':' · dati non recenti/non verificati')+'</p>'+
      '</div><div class="trajectory-box"><h3>Seleziona il nucleo</h3>'+
      '<div class="trajectory-choices" id="trajectoryChoices">'+(choices||'<span class="trajectory-caption">Nessuna cella selezionabile</span>')+'</div>'+
      '<p class="trajectory-caption">Gli altri nuclei sono mostrati come posizioni, senza traiettorie attribuite.</p></div>'+
      '<div class="trajectory-box"><h3>Percorso osservato</h3>'+
      '<p class="trajectory-caption">Scorri soltanto i punti realmente acquisiti. Non è un’animazione dei fotogrammi radar.</p>'+
      '<div class="trajectory-timeline"><button id="trajectoryTrackPlay" type="button" class="trajectory-control"'+disabled+'>Riproduci percorso</button>'+ 
      '<button id="trajectoryPrev" type="button" class="trajectory-control"'+disabled+'>Precedente</button>'+
      '<input type="range" id="trajectoryFrame" min="0" max="'+rangeMax+'" value="'+Math.max(0,m.selectedFrame)+'"'+disabled+
      ' aria-label="Osservazione radar nella cronologia">'+
      '<button id="trajectoryNext" type="button" class="trajectory-control"'+disabled+'>Successiva</button></div>'+
      '<p id="trajectoryFrameTime" class="trajectory-caption">'+
      (history.length?esc('Punto '+(m.selectedFrame+1)+'/'+history.length+' · '+time(history[m.selectedFrame]?.timestamp)):'Cronologia insufficiente')+
      '</p></div></div></div>'+
      '<p class="trajectory-foot">Cerchi: distanza approssimata dal centro di Giammoro. Linea viola: centri osservati dello stesso track. '+
      'Freccia blu tratteggiata: semplice estrapolazione a 30 minuti del movimento già validato dal backend, NON previsione di impatto. '+
      'ETA soltanto per un possibile ingresso entro 5 km e non per l’arrivo di pioggia a Giammoro. '+
      'Le intensità sono valori radar puntuali; le variazioni non dimostrano un rafforzamento del temporale. '+
      'Non utilizzare per emergenze o decisioni di sicurezza.</p>';
    opened.forEach(id=>{const el=byId(id);if(el)el.open=true;});
    byId('trajectoryDemoToggle')?.addEventListener('click',()=>{
      stopPlayback();
      state.demo=!state.demo;state.selected=0;state.frame=-1;render();
    });
    target.querySelectorAll('[data-trajectory-scenario]').forEach(button=>{
      button.addEventListener('click',()=>{
        stopPlayback();state.scenario=button.dataset.trajectoryScenario;
        state.selected=0;state.frame=-1;render();
      });
    });
    target.querySelectorAll('[data-trajectory-select]').forEach(button=>{
      button.addEventListener('click',()=>{stopPlayback();state.selected=Number(button.dataset.trajectorySelect);state.frame=-1;render();});
    });
    const slider=byId('trajectoryFrame');
    slider?.addEventListener('change',()=>{
      stopPlayback();state.frame=Number(slider.value);
      render();
    });
    byId('trajectoryPrev')?.addEventListener('click',()=>{
      stopPlayback();state.frame=Math.max(0,m.selectedFrame-1);render();
    });
    byId('trajectoryNext')?.addEventListener('click',()=>{
      stopPlayback();state.frame=Math.min(history.length-1,m.selectedFrame+1);render();
    });
    target.querySelectorAll('[data-trajectory-cell]').forEach(node=>{
      const select=()=>{
        stopPlayback();state.selected=Number(node.getAttribute('data-trajectory-cell'));state.frame=-1;render();
      };
      node.addEventListener('click',select);
      node.addEventListener('keydown',event=>{
        if(event.key==='Enter'||event.key===' '){event.preventDefault();select();}
      });
    });
    byId('trajectoryTrackPlay')?.addEventListener('click',()=>{
      if(history.length<2)return;
      stopPlayback();state.frame=0;render();
      trackPlayback=setInterval(()=>{
        if(!document.body.classList.contains('mode-expert')){stopPlayback();return;}
        const index=state.frame<0?history.length-1:state.frame;
        if(index>=history.length-1){stopPlayback();return;}
        state.frame=index+1;render();
        if(state.frame>=history.length-1)stopPlayback();
      },1100);
    });
    window.renderTrajectoryMap?.(m);
    window.renderTrajectoryHistory?.();
  }
  window.renderTrajectoryNuclei = data => {
    stopPlayback();
    const next=String(data?.meta?.last_check_iso||'');
    const old=String(state.data?.meta?.last_check_iso||'');
    if(next!==old){state.selected=0;state.frame=-1;}
    state.data=data;
    render();
  };
  window.renderForecastDashboard = data => {
    if(typeof previousRender==='function')previousRender(data);
    window.renderTrajectoryNuclei(data||{});
  };
})();
