/* Radar Giammoro 2.0: UI only. Reuses all existing, independently timestamped sources.
 * No generated rain, cloud observations, trajectories, ETA or official warnings. */
(() => {
  'use strict';
  const originalRender = window.renderTrajectoryMap;
  if (typeof originalRender !== 'function') return;
  const byId = id => document.getElementById(id);
  const CENTER = [38.2018, 15.31816];
  const state = {focus:'rain', more:false, expanded:false, radius:30};
  let lastModel=null;
  const num = v => v === null || v === undefined || v === '' ||
    !Number.isFinite(Number(v)) ? null : Number(v);
  const fresh = time => {
    const value = Date.parse(time || '');
    return Number.isFinite(value) && value <= Date.now() + 300000 &&
      Date.now() - value <= 35*60000;
  };
  const dist = p => {
    const lat=num(p?.lat), lon=num(p?.lon);
    if(lat===null || lon===null) return null;
    const r=Math.PI/180, dLat=(lat-CENTER[0])*r, dLon=(lon-CENTER[1])*r;
    const h=Math.sin(dLat/2)**2+Math.cos(CENTER[0]*r)*Math.cos(lat*r)*Math.sin(dLon/2)**2;
    return 6371.0088*2*Math.atan2(Math.sqrt(h),Math.sqrt(Math.max(0,1-h)));
  };
  const compass=degrees=>['N','NE','E','SE','S','SO','O','NO'][
    Math.round(((degrees%360)+360)%360/45)%8];
  const sector=p=>{
    const lat=num(p?.lat),lon=num(p?.lon);
    if(lat===null||lon===null)return 'direzione non disponibile';
    const r=Math.PI/180,dl=(lon-CENTER[1])*r,
      y=Math.sin(dl)*Math.cos(lat*r),
      x=Math.cos(CENTER[0]*r)*Math.sin(lat*r)-
        Math.sin(CENTER[0]*r)*Math.cos(lat*r)*Math.cos(dl);
    return compass(Math.atan2(y,x)/r);
  };
  const km=value=>value===null?'—':value.toLocaleString('it-IT',{maximumFractionDigits:1})+' km';
  const localClock=value=>{
    if(!fresh(value))return 'orario non recente/non verificato';
    return new Intl.DateTimeFormat('it-IT',{timeZone:'Europe/Rome',
      day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}).format(new Date(value));
  };
  function styles(){
    if(byId('radar2Styles'))return;
    const st=document.createElement('style');st.id='radar2Styles';
    st.textContent=[
      '#trajectoryNucleiSection.radar2{padding:15px;max-width:100%;min-width:0}',
      '.radar2 .trajectory-head{margin-bottom:11px}',
      '.radar2 .trajectory-head h2{font-size:clamp(20px,2.4vw,27px);letter-spacing:-.025em}',
      '.radar2-top{display:grid;gap:10px;margin-bottom:12px}',
      '.radar2-toolbar{display:flex;gap:8px;align-items:center;justify-content:space-between;flex-wrap:wrap}',
      '.radar2-views,.radar2-radius{display:flex;gap:6px;flex-wrap:wrap;align-items:center}',
      '.radar2-views button,.radar2-radius button,.radar2-more button{font:inherit;font-weight:750;font-size:13px;min-height:44px;padding:8px 13px;border:1px solid var(--line);border-radius:11px;background:var(--surface);color:var(--text);cursor:pointer}',
      '.radar2-views button[aria-pressed="true"],.radar2-radius button[aria-pressed="true"],.radar2-more button[aria-pressed="true"]{border:2px solid var(--accent);background:var(--surface2);color:var(--text)}',
      '.radar2-views button:disabled,.radar2-more button:disabled{opacity:.55;cursor:not-allowed}',
      '.radar2 button:focus-visible,.radar2 summary:focus-visible{outline:3px solid var(--accent);outline-offset:3px}',
      '.radar2-radius span{font-size:11px;color:var(--muted)}',
      '.radar2-radius button{font-size:12px;min-height:37px;padding:6px 11px}',
      '.radar2-more{display:flex;gap:7px;align-items:center;flex-wrap:wrap;padding:11px;background:var(--surface2);border:1px solid var(--line);border-radius:12px}',
      '.radar2-more[hidden]{display:none!important}',
      '.radar2-more small{font-size:11px;color:var(--muted);flex-basis:100%}',
      '.radar2-summary{border:1px solid var(--line);border-radius:14px;background:var(--surface2);padding:12px 14px;display:grid;gap:6px}',
      '.radar2-summary-head{display:flex;justify-content:space-between;gap:8px;align-items:center;flex-wrap:wrap}',
      '.radar2-summary-head strong{font-size:15px}.radar2-summary-head small{font-size:11px;color:var(--muted)}',
      '.radar2-summary p{margin:0;color:var(--text);font-size:13px;line-height:1.55}',
      '.radar2-summary .radar2-note{font-size:11px;color:var(--muted)}',
      '.radar2 .trajectory-layout{display:block}',
      '.radar2 .trajectory-map{background:var(--surface);border-radius:16px}',
      '.radar2 .trajectory-geo-map{height:clamp(430px,65dvh,780px);min-height:390px}',
      '.radar2 .trajectory-geographic-head{padding:8px 12px}',
      '.radar2 .trajectory-geographic-head strong{font-size:12px}',
      '.radar2 .trajectory-unified-timeline{margin:0;padding:12px;border:0;border-top:1px solid var(--line);border-radius:0;background:var(--surface);grid-template-columns:auto minmax(0,1fr) auto}',
      '.radar2 #trajectoryUnifiedPlay{font-size:13px;min-height:42px}',
      '.radar2 #trajectoryUnifiedCompare:disabled{display:none}',
      '.radar2 .trajectory-unified-status{font-size:11px;color:var(--muted);font-weight:550}',
      '.radar2 .trajectory-live-legend{border-top:1px solid var(--line);padding:8px 10px}',
      '.radar2 .trajectory-live-legend span{font-size:10px}',
      '.radar2 #trajectoryRadarFrameLabel,.radar2 #trajectorySatelliteStatus{font-size:11px;font-weight:500;line-height:1.5;margin:6px 12px}',
      '.radar2[data-focus="rain"] #trajectorySatelliteStatus,.radar2[data-focus="lightning"] #trajectorySatelliteStatus{display:none}',
      '.radar2-key{display:flex;gap:10px;flex-wrap:wrap;align-items:center;padding:9px 12px;border-top:1px solid var(--line);font-size:11px;color:var(--muted)}',
      '.radar2-key span{display:inline-flex;align-items:center;gap:6px}',
      '.radar2-key i{display:inline-block;width:11px;height:11px;border-radius:50%}',
      '.radar2-key .rain{background:#2a9b66}.radar2-key .weak{border:2px dashed #c66d14;background:#ffd08a}',
      '.radar2-key .track{width:20px;height:0;border-top:3px solid #125f91;border-radius:0}',
      '.radar2-key .projection{width:20px;height:0;border-top:3px dashed #125f91;border-radius:0}',
      '.radar2-sources{margin:0;border-top:1px solid var(--line);background:var(--surface)}',
      '.radar2-sources>summary{cursor:pointer;padding:9px 12px;font-size:11px;color:var(--muted)}',
      '.radar2-sources #trajectoryUnifiedSources{padding:9px 12px}',
      '.radar2-advanced{margin:12px 0 0;border:1px solid var(--line);background:var(--surface2);border-radius:13px;overflow:hidden}',
      '.radar2-advanced>summary{padding:14px 15px;cursor:pointer;color:var(--text);font-size:13px;font-weight:800}',
      '.radar2-advanced[open]>summary{border-bottom:1px solid var(--line)}',
      '.radar2-advanced-body{display:grid;gap:10px;padding:12px;min-width:0}',
      '.radar2 .trajectory-integrated-info{margin:4px 0;grid-template-columns:repeat(2,minmax(0,1fr))}',
      '.radar2 .trajectory-quick-status{margin:0}.radar2 .trajectory-quick-status span{font-size:11px;padding:6px 9px}',
      '.radar2 .trajectory-side{display:grid;gap:9px}',
      '.radar2 .trajectory-schematic{margin:8px 0}',
      '@media(max-width:700px){',
        '#trajectoryNucleiSection.radar2{padding:10px}',
        '.radar2 .trajectory-geo-map{height:clamp(365px,56dvh,560px);min-height:340px}',
        '.radar2-views{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px;width:100%}',
        '.radar2-views button{padding:8px 3px;min-width:0;font-size:11px;min-height:44px}',
        '.radar2-views button:last-child{font-size:10px}',
        '.radar2 .trajectory-unified-timeline{grid-template-columns:minmax(0,1fr) auto}',
        '.radar2 .trajectory-unified-timeline input{grid-column:1/-1;grid-row:2}',
        '.radar2 .trajectory-unified-timeline>button{grid-column:1}',
        '.radar2 .trajectory-unified-timeline>strong{grid-column:2;grid-row:1}',
        '.radar2 .trajectory-integrated-info{grid-template-columns:1fr}',
      '}',
      '@media(max-width:345px){.radar2 .trajectory-geo-map{height:345px}.radar2-summary-head{display:block}.radar2-views button{font-size:10px}}',
      '@media(prefers-reduced-motion:reduce){.radar2 button{transition:none}}'
    ].join('\n');
    document.head.appendChild(st);
  }
  function status(m){
    if(m.demo)return {
      label:'SIMULAZIONE DIDATTICA',
      message:'Posizioni inventate per prova: non sono osservazioni o allerte reali.',
      note:'Per tornare alle osservazioni usa “Torna ai dati reali”.'
    };
    if(state.focus==='clouds')return {
      label:'Nuvole · satellite MTG',
      message:'Visualizzazione infrarossa MTG, se disponibile. Le immagini mostrano strutture nuvolose, non certificano la copertura del cielo o precipitazioni al suolo su Giammoro.',
      note:'Le immagini IR sono selezionate con orario verificato; le viste Cloud Type e GeoColour WMS hanno invece un orario non verificato.'
    };
    if(state.focus==='lightning'){
      const lightning=m.data?.lightning||{};
      const count=num(lightning.radii?.['30']?.flash_count);
      const available=lightning.status==='ok'&&fresh(lightning.observed_at)&&count!==null&&count>=0;
      return available?{
        label:'Fulmini · raggio 30 km',
        message:count===0?'Nessun flash MTG-LI conteggiato nel periodo osservato.':
          count+' flash MTG-LI conteggiati nel raggio di 30 km da Giammoro.',
        note:'Osservazione delle '+localClock(lightning.observed_at)+
          '. È un conteggio areale, non la posizione dei singoli fulmini.'
      }:{
        label:'Fulmini · dato non verificabile',
        message:'La sorgente MTG-LI non offre un conteggio recente verificato per il raggio di 30 km.',
        note:'La mancanza di dati non dimostra assenza di attività elettrica.'
      };
    }
    const tr=m.tr||{};
    if(!m.sourceFresh||!['detected','no_cell'].includes(tr.status))return {
      label:'Dati radar non verificabili',
      message:'Non è possibile stabilire la situazione radar attuale né la direzione dei nuclei.',
      note:'L’assenza del dato non equivale ad assenza di precipitazioni.'
    };
    const cells=(m.cells||[]).map(p=>({p,d:dist(p)})).filter(x=>x.d!==null&&x.d<=105)
      .sort((a,b)=>a.d-b.d);
    const local=cells.filter(x=>x.d<=30);
    const weakAvailable=m.tr?.sri_weak_echo_status==='available'&&fresh(m.weakEchoTimestamp);
    const weak=weakAvailable?
      (m.weakEchoes||[]).map(p=>({p,d:dist(p)}))
        .filter(x=>x.d!==null&&x.d<=30).sort((a,b)=>a.d-b.d):[];
    const nearest=local[0]||cells[0]||null;
    const displayed=m.p&&dist(m.p)!==null?{p:m.p,d:dist(m.p)}:nearest;
    let message='';
    if(!displayed){
      message=weak.length?
        'Nessun nucleo tracciabile nel raggio di 30 km. Eco SRI debole a '+
          km(weak[0].d)+': non ha traiettoria o ETA.':
        'Nessun nucleo tracciabile entro 30 km nella scansione disponibile.';
    }else{
      message='Nucleo a '+km(displayed.d)+' a '+sector(displayed.p)+' di Giammoro'+
        (displayed.d>30?' (oltre il raggio iniziale)':'')+'. ';
      if(!m.validated){
        message+='Movimento non confermato: servono scansioni coerenti.';
      }else{
        const direction=num(m.motion?.direction_deg),speed=num(m.motion?.speed_kmh);
        const closest=num(m.motion?.closest_approach_km);
        message+=direction===null||speed===null?'Direzione non verificabile.':
          'Movimento verificato verso '+compass(direction)+' a '+Math.round(speed)+' km/h. ';
        if(m.motion?.approaching===true&&closest!==null&&closest>15)
          message+='Si avvicina geometricamente, ma non è previsto un passaggio diretto su Giammoro.';
        else if(m.motion?.approaching===true&&closest!==null&&closest<=5)
          message+='Possibile passaggio entro 5 km: pioggia sul punto non confermata.';
        else if(m.motion?.approaching===true)
          message+='Avvicinamento geometrico: possibile impatto non confermato.';
        else message+='Nessun avvicinamento diretto confermato su Giammoro.';
      }
      if(weak.length)message+=' Echi SRI deboli nell’area: '+weak.length+' (non tracciati).';
    }
    return {
      label:local.length+' nuclei entro 30 km · '+
        (weakAvailable?weak.length+' echi deboli':'echi deboli da verificare'),
      message,
      note:'Radar '+(tr.product||'non identificato')+' · '+localClock(tr.timestamp)+
        (tr.product==='VMI'?'. VMI: riflettività dBZ, non prova di pioggia al suolo.':
          '. SRI: echi precipitativi, non nuvole né misura di pioggia al suolo.')
    };
  }
  const shell=[
    '<div class="radar2-top" id="radar2Top">',
      '<div class="radar2-toolbar">',
        '<div class="radar2-views" role="group" aria-label="Visualizzazione della mappa meteo">',
          '<button type="button" data-radar2-focus="rain" aria-pressed="true">Pioggia</button>',
          '<button type="button" data-radar2-focus="clouds" aria-pressed="false">Nuvole</button>',
          '<button type="button" data-radar2-focus="lightning" aria-pressed="false">Fulmini</button>',
          '<button type="button" id="radar2Other" aria-expanded="false" aria-controls="radar2More">Altri livelli</button>',
        '</div>',
        '<div class="radar2-radius" role="group" aria-label="Raggio iniziale mappa">',
          '<span>Area</span><button type="button" data-radar2-radius="30" aria-pressed="true">30 km</button>',
          '<button type="button" data-radar2-radius="105" aria-pressed="false">105 km</button>',
        '</div>',
      '</div>',
      '<div class="radar2-more" id="radar2More" hidden>',
        '<button type="button" data-radar2-integrated="wind" aria-pressed="false">Vento</button>',
        '<button type="button" data-radar2-integrated="stations" aria-pressed="false">Stazioni</button>',
        '<button type="button" data-radar2-integrated="nuclei" aria-pressed="true">Centri radar</button>',
        '<button type="button" data-radar2-satellite="cloudtype">Tipi di nube · WMS</button>',
        '<button type="button" data-radar2-satellite="geocolour">GeoColour · WMS</button>',
        '<button type="button" data-radar2-satellite="infrared">Infrarosso MTG</button>',
        '<small>I WMS mostrano immagini con orario non verificato. Vento e stazioni sono informazioni attuali, non replay storico.</small>',
      '</div>',
      '<div class="radar2-summary" id="radar2Summary" role="status" aria-live="polite">',
        '<div class="radar2-summary-head"><strong id="radar2SummaryTitle"></strong><small id="radar2MapScope">Giammoro · vista 30 km</small></div>',
        '<p id="radar2SummaryText"></p><p class="radar2-note" id="radar2SummaryNote"></p>',
      '</div>',
    '</div>'
  ].join('');
  const key=[
    '<div class="radar2-key" aria-label="Simboli meteo della mappa">',
      '<span><i class="rain"></i>Precipitazione radar</span>',
      '<span><i class="weak"></i>Eco debole non tracciato</span>',
      '<span><i class="track"></i>Moto verificato</span>',
      '<span><i class="projection"></i>Proiezione sperimentale, non osservata</span>',
    '</div>'
  ].join('');
  function sync(){
    const scope=byId('radar2MapScope');
    if(scope)scope.textContent='Giammoro · vista '+state.radius+' km';
    document.querySelectorAll('[data-radar2-focus]').forEach(button=>{
      button.setAttribute('aria-pressed',String(button.dataset.radar2Focus===state.focus));
    });
    document.querySelectorAll('[data-radar2-radius]').forEach(button=>{
      button.setAttribute('aria-pressed',String(Number(button.dataset.radar2Radius)===state.radius));
    });
    const menu=byId('radar2More'),other=byId('radar2Other');
    if(menu)menu.hidden=!state.more;
    if(other)other.setAttribute('aria-expanded',String(state.more));
    document.querySelectorAll('[data-radar2-integrated]').forEach(button=>{
      const control=document.querySelector('[data-integrated-layer="'+
        button.dataset.radar2Integrated+'"]');
      button.setAttribute('aria-pressed',control?.getAttribute('aria-pressed')||'false');
    });
  }
  function updateSummary(){
    if(!lastModel||!byId('radar2Summary'))return;
    const reading=status(lastModel);
    byId('radar2SummaryTitle').textContent=reading.label;
    byId('radar2SummaryText').textContent=reading.message;
    byId('radar2SummaryNote').textContent=reading.note;
  }
  function build(m){
    lastModel=m;
    styles();
    const root=byId('trajectoryNucleiSection');
    const layout=root?.querySelector('.trajectory-layout');
    const container=root?.querySelector('.trajectory-map');
    const mapNode=byId('trajectoryGeoMap');
    if(!root||!layout||!container||!mapNode)return;
    root.classList.add('radar2');
    root.classList.toggle('radar2-demo',!!m.demo);
    if(m.demo)state.focus='rain';
    root.dataset.focus=state.focus;
    const box=document.createElement('div');
    box.innerHTML=shell;
    layout.insertAdjacentElement('beforebegin',box.firstElementChild);
    updateSummary();
    const timeline=byId('trajectoryUnifiedTimeline');
    if(timeline)mapNode.insertAdjacentElement('afterend',timeline);
    const timestamps=byId('trajectoryUnifiedSources');
    if(timestamps&&timeline){
      const sources=document.createElement('details');
      sources.className='radar2-sources';
      sources.innerHTML='<summary>Orari e disponibilità delle fonti</summary>';
      sources.appendChild(timestamps);
      timeline.insertAdjacentElement('afterend',sources);
    }
    byId('trajectoryLiveLegend')?.insertAdjacentHTML('beforebegin',key);
    const details=document.createElement('details');
    details.id='radar2Advanced';
    details.className='radar2-advanced';
    details.open=state.expanded;
    details.innerHTML='<summary>Approfondimenti: nuclei, fonti, stazioni e proiezioni</summary>'+
      '<div class="radar2-advanced-body"></div>';
    layout.insertAdjacentElement('afterend',details);
    const inside=details.querySelector('.radar2-advanced-body');
    [
      byId('trajectoryExtendedArea'),byId('trajectoryRealReplay'),
      byId('trajectoryQualityDetails'),root.querySelector('.trajectory-integrated-head'),
      byId('trajectoryIntegratedLayers'),byId('trajectoryIntegratedInfo'),
      byId('trajectoryTechnicalDetails'),byId('trajectorySatelliteControls'),
      byId('trajectoryInfraredControls'),byId('trajectorySourcesDetails'),
      byId('trajectorySpatialControls'),byId('trajectorySpatialStatus'),
      root.querySelector('.trajectory-side')
    ].forEach(el=>{if(el)inside.appendChild(el);});
    const diagram=root.querySelector('.trajectory-schematic');
    if(diagram&&!m.demo)inside.appendChild(diagram);
    const liveLegend=byId('trajectoryLiveLegend');
    if(liveLegend)inside.appendChild(liveLegend);
    const quick=root.querySelector('.trajectory-quick-status');
    if(quick)inside.appendChild(quick);
    root.querySelectorAll('[data-radar2-focus]').forEach(button=>{
      button.disabled=!!m.demo&&button.dataset.radar2Focus!=='rain';
    });
    root.querySelectorAll('[data-radar2-satellite]').forEach(button=>{
      button.disabled=!!m.demo;
    });
    root.querySelectorAll('[data-radar2-integrated]').forEach(button=>{
      button.disabled=!!m.demo&&button.dataset.radar2Integrated!=='nuclei';
    });
    // Keep diagnostic paragraphs and long scientific caveats discoverable
    // without placing them before the map on every refresh.
    root.querySelectorAll(':scope > p.trajectory-caption, :scope > p.trajectory-foot')
      .forEach(el=>inside.appendChild(el));
    details.addEventListener('toggle',()=>{state.expanded=details.open;});
    byId('radar2Other')?.addEventListener('click',()=>{
      state.more=!state.more;sync();
    });
    root.querySelectorAll('[data-radar2-focus]').forEach(button=>{
      button.addEventListener('click',()=>{
        state.focus=button.dataset.radar2Focus;
        root.dataset.focus=state.focus;
        updateSummary();
        window.setTrajectoryMapFocus?.(state.focus);
        sync();
      });
    });
    root.querySelectorAll('[data-radar2-radius]').forEach(button=>{
      button.addEventListener('click',()=>{
        state.radius=Number(button.dataset.radar2Radius)===105?105:30;
        window.setTrajectoryMapExtent?.(state.radius);sync();
      });
    });
    root.querySelectorAll('[data-radar2-integrated]').forEach(button=>{
      button.addEventListener('click',()=>{
        root.querySelector('[data-integrated-layer="'+button.dataset.radar2Integrated+'"]')?.click();
        sync();
      });
    });
    root.querySelectorAll('[data-radar2-satellite]').forEach(button=>{
      button.addEventListener('click',()=>{
        root.querySelector('[data-satellite-view="'+button.dataset.radar2Satellite+'"]')?.click();
        state.focus='clouds';root.dataset.focus='clouds';updateSummary();sync();
      });
    });
    sync();
  }
  window.radar2SetActiveFocus=focus=>{
    if(['rain','clouds','lightning'].includes(focus)){
      state.focus=focus;
      const root=byId('trajectoryNucleiSection');
      if(root)root.dataset.focus=focus;
      updateSummary();
      sync();
    }
  };
  window.renderTrajectoryMap=m=>{build(m);originalRender(m);};
})();
