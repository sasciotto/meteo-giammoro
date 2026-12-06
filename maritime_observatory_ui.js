(() => {
  'use strict';
  // A single AIS map/view is shared between Strumenti and the maritime desk.
  // Never clone ship data or trigger a second AIS feed.
  const byId = id => document.getElementById(id);
  const number = value => {
    if (value === null || value === undefined || value === '' ||
        typeof value === 'boolean') return null;
    const n=Number(value);return Number.isFinite(n)?n:null;
  };
  const timeMs = value => {
    const n=Date.parse(value||'');return Number.isFinite(n)?n:null;
  };
  const freshness = (value,maxMinutes) => {
    const stamp=timeMs(value),diff=stamp===null?Infinity:Date.now()-stamp;
    return diff>=-5*60000&&diff<=maxMinutes*60000;
  };
  const timeLabel = value => {
    const ms=timeMs(value);
    return ms===null?'Orario non verificabile':new Intl.DateTimeFormat('it-IT',{
      timeZone:'Europe/Rome',day:'2-digit',month:'2-digit',
      hour:'2-digit',minute:'2-digit'
    }).format(new Date(ms));
  };
  const fmt = (value,unit='') => number(value)===null?'—':
    number(value).toLocaleString('it-IT',{maximumFractionDigits:1})+
      (unit?' '+unit:'');
  const trimStatus = s => (s==='ok'?'disponibile':
    s==='stale'?'non recente':s==='no_recent_positions'?'copertura non verificata':
    s==='unavailable'?'non disponibile':'da verificare');
  let lastData=null, originalCard=null, originalPanel=null, dock=null;
  let maritimeButton=null, statusView=null, isRestoring=false;

  function styles(){
    if(byId('maritimeStyles'))return;
    const style=document.createElement('style');style.id='maritimeStyles';
    style.textContent=[
      '.maritime-only{display:none}body.mode-maritime .maritime-only{display:block}',
      '.maritime-view{margin:0 0 25px;min-width:0}',
      '.maritime-title{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;flex-wrap:wrap;margin:8px 0 13px}',
      '.maritime-title h2{font-size:clamp(23px,3vw,30px);margin:0 0 5px}',
      '.maritime-title p{margin:0;color:var(--muted);font-size:13px;line-height:1.55;max-width:760px}',
      '.maritime-jump{display:flex;gap:7px;flex-wrap:wrap;align-items:center}',
      '.maritime-jump button{background:var(--surface2);color:var(--text);border:1px solid var(--line);border-radius:11px;min-height:44px;padding:8px 11px;font-size:12px;font-weight:700;cursor:pointer}',
      '.maritime-jump button:hover{border-color:var(--accent)}',
      '.maritime-monitor{margin:12px 0 14px;padding:15px;background:var(--surface);border:1px solid var(--line);border-radius:15px}',
      '.maritime-monitor h3{margin:0 0 4px;font-size:17px}',
      '.maritime-monitor p{color:var(--muted);font-size:12px;line-height:1.5;margin:5px 0 10px}',
      '.maritime-health{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px}',
      '.maritime-health-card{padding:10px 11px;border:1px solid var(--line);border-radius:11px;background:var(--surface2);min-width:0}',
      '.maritime-health-card small{display:block;color:var(--muted);font-size:11px}',
      '.maritime-health-card strong{display:block;margin:4px 0 2px;color:var(--text);font-size:13px;line-height:1.3;overflow-wrap:anywhere}',
      '.maritime-health-card .meta{font-size:11px;color:var(--muted);overflow-wrap:anywhere}',
      '.maritime-health-card[data-state="invalid"]{border-left:3px solid var(--warn)}',
      '.maritime-health-card[data-state="valid"]{border-left:3px solid var(--ok)}',
      '.maritime-health-card[data-state="waiting"]{border-left:3px solid var(--line)}',
      '.maritime-health-detail{margin:10px 0 0;font-size:12px;color:var(--muted);line-height:1.55}',
      '#maritimeAisDock .tools-card{margin-bottom:0;min-width:0}',
      '.maritime-nav-short{display:none}',
      '#maritimeAisDock .tools-card>h3{margin-bottom:13px}',
      '#maritimeAisDock .ais-map{height:460px}',
      '.maritime-footnote{font-size:12px;line-height:1.5;margin:12px 2px;color:var(--muted)}',
      '@media(max-width:980px){.maritime-health{grid-template-columns:repeat(3,minmax(0,1fr))}}',
      '@media(max-width:650px){.maritime-health{grid-template-columns:repeat(2,minmax(0,1fr))}',
      '#maritimeAisDock .ais-map{height:350px}.maritime-title{display:block}',
      '.maritime-jump{margin-top:12px}.maritime-nav-long{display:none}.maritime-nav-short{display:inline}',
      '.navbar .mode-switch{flex-wrap:wrap;justify-content:center;max-width:100%;border-radius:15px}',
      '.navbar .mode-btn{font-size:12px;padding:8px 10px}}'
    ].join('\n');
    document.head.appendChild(style);
  }

  function nearestHour(rows){
    if(!Array.isArray(rows))return null;
    const now=Date.now();
    const sorted=rows.filter(row=>timeMs(row?.time)!==null &&
      Math.abs(timeMs(row.time)-now)<=60*60000);
    sorted.sort((a,b)=>Math.abs(timeMs(a.time)-now)-Math.abs(timeMs(b.time)-now));
    return sorted[0]||null;
  }
  function status(label,state,value,detail){
    const safeText=s=>String(s??'—').replace(/[&<>"']/g,c=>
      ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    return '<div class="maritime-health-card" data-state="'+state+'">'+
      '<small>'+safeText(label)+'</small><strong>'+safeText(value)+'</strong>'+
      '<div class="meta">'+safeText(detail)+'</div></div>';
  }

  function renderHealth(){
    if(!document.body.classList.contains('mode-maritime')||!statusView)return;
    const data=lastData||{}, now=Date.now();
    const ais=window.getMaritimeAisStatus?.()||{};
    const diag=data.tools_ais||{};
    const marine=data.tools_marine||{},wind=data.tools_meteogram||{};
    const history=window.getMaritimeHistoryStatus?.()||{};
    const cartography=window.getMaritimeMapStatus?.()||{};
    const mapLabels={
      idle:'Mappa non inizializzata',
      loading:'Caricamento cartografia…',
      initialized:'Mappa avviata · tasselli da verificare',
      ready:'Cartografia caricata',
      tiles_error:'Sfondo cartografico parziale o non disponibile',
      unavailable:'Mappa non caricabile · riprova con Aggiorna AIS',
    };
    const mapLabel=mapLabels[cartography.status]||'Stato mappa non verificabile';
    const liveReady=ais.status==='ok'&&freshness(ais.retrieved_at,35)&&
      Number.isInteger(ais.count)&&ais.count>0;
    const diagReady=diag.status==='ok'&&freshness(diag.retrieved_at,35)&&
      Number.isInteger(diag.recent_count)&&diag.recent_count>0;
    const windHour=nearestHour(wind.hours);
    const windReady=wind.available===true && wind.is_previous_forecast!==true &&
      freshness(wind.generated_at,45)&&windHour&&
      (number(windHour.wind_kmh)!==null||number(windHour.gust_kmh)!==null);
    const seaHour=nearestHour(marine.hours);
    const seaReady=marine.status==='ok'&&freshness(marine.retrieved_at,180)&&seaHour&&
      (number(seaHour.wave_height)!==null||number(seaHour.wave_period)!==null);
    const hasArchive=history.loaded===true && history.error!==true;
    const archiveReady=hasArchive&&freshness(history.last_at,35)&&
      history.last_status==='ok';
    const displayLive=liveReady?String(ais.count)+' posizioni recenti':
      ais.status==='ok'&&!freshness(ais.retrieved_at,35)?'Dataset AIS non recente':
      ais.status==='ok'?'Nessuna posizione recente confermata':trimStatus(ais.status);
    const diagLabel=diagReady?String(diag.recent_count)+' posizioni recenti':
      trimStatus(diag.status);
    statusView.innerHTML='<h3>Affidabilità delle fonti</h3>'+
      '<p>Indicatori autonomi: disponibilità del servizio e freschezza dei dati, non garanzia di copertura completa.</p>'+
      '<div class="maritime-health">'+
      status('AIS nel browser',liveReady?'valid':ais.status?'invalid':'waiting',
        displayLive,liveReady?('Acquisito '+timeLabel(ais.retrieved_at)):'Posizioni non confermate')+
      status('AIS · ciclo GitHub',diagReady?'valid':diag.status?'invalid':'waiting',
        diagLabel,diagReady?('Acquisito '+timeLabel(diag.retrieved_at)):'Diagnostica non recente')+
      status('Vento · Giammoro',windReady?'valid':'invalid',
        windReady?fmt(windHour.wind_kmh,'km/h')+' · raffiche '+fmt(windHour.gust_kmh,'km/h'):
          'Previsione non recente',windReady?('Modello: '+timeLabel(wind.generated_at)):'Nessuna misura locale implicita')+
      status('Onde · Golfo',seaReady?'valid':'invalid',
        seaReady?fmt(seaHour.wave_height,'m')+' · periodo '+fmt(seaHour.wave_period,'s'):
          'Previsione non recente',seaReady?('Modello: '+timeLabel(marine.retrieved_at)):'Non sostituisce misure di boa')+
      status('Archivio AIS',archiveReady?'valid':hasArchive?'invalid':'waiting',
        hasArchive?String(history.samples)+' campioni':history.error?'Fonte non disponibile':'Caricamento…',
        archiveReady?('Ultimo '+timeLabel(history.last_at)):
          history.error?'Lettura archivio fallita':hasArchive?'Ultimo dato non recente o non verificabile':'Storico da acquisire')+
      '</div>'+
      '<p class="maritime-health-detail" data-ais-map-status="'+
      (['idle','loading','initialized','ready','tiles_error','unavailable'].includes(cartography.status)
        ?cartography.status:'unknown')+'">'+
      '<strong>Caricamento mappa AIS:</strong> '+mapLabel+
      '. Il caricamento dei tasselli OpenStreetMap è distinto dalla disponibilità delle posizioni AIS.</p>'+
      '<p class="maritime-health-detail">'+
      'Storico con previsioni meteo abbinate: '+(hasArchive?history.paired:'—')+
      ' campioni. Le previsioni modellistiche riguardano Giammoro e un punto del Golfo, '+
      'non le singole imbarcazioni. Errori o periodi senza copertura AIS non indicano mare privo di navi. '+
      'I segnali di qualità sono informativi e non costituiscono allerta o supporto alla navigazione.</p>';
  }

  function getAISCard(){
    const panel=byId('toolsPanel-ais');
    return panel?.querySelector('.tools-card')||null;
  }
  function restore(){
    if(isRestoring||!originalCard||!originalPanel)return;
    if(originalCard.parentElement===originalPanel)return;
    isRestoring=true;
    originalPanel.appendChild(originalCard);
    isRestoring=false;
  }
  function show(){
    if(!dock||!maritimeButton)return;
    const card=originalCard||getAISCard();
    if(!card){
      dock.textContent='Il pannello Navi AIS non è disponibile.';
      return;
    }
    originalCard=card;
    originalPanel=originalPanel||byId('toolsPanel-ais');
    if(card.parentElement!==dock)dock.appendChild(card);
    document.body.className='mode-maritime';
    document.querySelectorAll('.mode-btn').forEach(button=>button.classList.remove('active'));
    maritimeButton.classList.add('active');
    renderHealth();
    window.renderAisPanel?.(lastData||{});
  }
  function scrollToArea(id){
    const node=byId(id);
    // Before the AIS request ends, the map/chart may not exist yet:
    // keep the navigation action meaningful rather than doing nothing.
    const target=node||byId('maritimeAisDock');
    target?.scrollIntoView?.({behavior:'smooth',block:'start'});
  }
  function buildView(){
    if(byId('maritimeBtn'))return;
    styles();
    const switcher=document.querySelector('.mode-switch');
    const navbar=document.querySelector('.navbar');
    if(!switcher||!navbar)return;
    maritimeButton=document.createElement('button');
    maritimeButton.type='button';
    maritimeButton.id='maritimeBtn';
    maritimeButton.className='mode-btn';
    maritimeButton.setAttribute('aria-label','Osservatorio Marittimo');
    maritimeButton.title='Osservatorio Marittimo';
    maritimeButton.innerHTML='<span class="maritime-nav-long">Osservatorio Marittimo</span>'+
      '<span class="maritime-nav-short" aria-hidden="true">Marittimo</span>';
    maritimeButton.setAttribute('aria-controls','maritimeView');
    switcher.appendChild(maritimeButton);
    const view=document.createElement('section');
    view.className='maritime-only maritime-view';view.id='maritimeView';
    view.innerHTML='<header class="maritime-title"><div><h2>Osservatorio Marittimo</h2>'+
      '<p>Golfo di Milazzo e Giammoro · AIS, vento, moto ondoso e storico. Una lettura integrata delle fonti disponibili.</p>'+
      '</div><div class="maritime-jump">'+
      '<button type="button" data-maritime-jump="toolsAisMap">Mappa AIS</button>'+
      '<button type="button" data-maritime-jump="toolsAisHistoryResult">Storico</button>'+
      '<button type="button" data-maritime-jump="toolsAisMeteoResult">Confronto meteo</button></div></header>'+
      '<div class="maritime-monitor" id="maritimeHealth" aria-live="polite"></div>'+
      '<div id="maritimeAisDock"></div>'+
      '<p class="maritime-footnote">Le posizioni AIS sono incomplete e potenzialmente ritardate. '+
      'La previsione di vento e mare non rappresenta una misura in prossimità delle navi. '+
      'Questo osservatorio non è idoneo per navigazione, sicurezza o valutazioni operative.</p>';
    navbar.parentNode.insertBefore(view,navbar.nextSibling);
    statusView=byId('maritimeHealth');
    dock=byId('maritimeAisDock');
    maritimeButton.addEventListener('click',show);
    document.addEventListener('click',event=>{
      const other=event.target?.closest?.('.mode-btn');
      if(other&&other!==maritimeButton){
        restore();
        maritimeButton.classList.remove('active');
      }
    },true);
    view.querySelectorAll('[data-maritime-jump]').forEach(button=>
      button.addEventListener('click',()=>scrollToArea(button.dataset.maritimeJump)));
    renderHealth();
  }
  window.renderMaritimeObservatoryHealth=renderHealth;
  window.openMaritimeObservatory=show;
  buildView();
  const previousRender=window.renderForecastDashboard;
  window.renderForecastDashboard=data=>{
    if(typeof previousRender==='function')previousRender(data);
    lastData=data;
    if(document.body.classList.contains('mode-maritime')){
      renderHealth();
      // Live AIS and chart panes use existing adapters, no extra API requests.
      window.renderAisPanel?.(data);
    }
  };
})();
