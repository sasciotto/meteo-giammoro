(() => {
  'use strict';
  /* AIS snapshot history: counts of distinct fresh MMSI, NEVER vessel transit totals. */
  const byId = id => document.getElementById(id);
  const esc = value => String(value ?? '—').replace(/[&<>"']/g, ch =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;','\'':'&#39;'}[ch]));
  const periods = {'24h':24*3600000, '7d':7*86400000, '30d':30*86400000};
  const it = n => Number.isFinite(n) ? n.toLocaleString('it-IT',{maximumFractionDigits:1}) : '—';
  const dateFormat = (ms,kind) => new Intl.DateTimeFormat('it-IT', {
    timeZone:'Europe/Rome', day:kind==='hour'?undefined:'2-digit',
    month:kind==='hour'?undefined:'2-digit',
    year:kind==='full'?'numeric':undefined,
    hour:kind==='hour'||kind==='full'?'2-digit':undefined,
    minute:kind==='hour'||kind==='full'?'2-digit':undefined
  }).format(new Date(ms));
  const dayKey = ms => new Intl.DateTimeFormat('sv-SE',{
    timeZone:'Europe/Rome',year:'numeric',month:'2-digit',day:'2-digit'
  }).format(new Date(ms));
  const timeMs = value => {
    const ms = Date.parse(value||'');
    return Number.isFinite(ms) ? ms : null;
  };
  let archive=null, error=false, loading=false, checkedAt=0, period='24h';
  let latestContext=null, latestRemote=null;

  function ensureStyles(){
    if(byId('aisHistoryStyles'))return;
    const style=document.createElement('style');style.id='aisHistoryStyles';
    style.textContent=[
      '.ais-history{margin-top:20px;padding-top:16px;border-top:1px solid var(--line)}',
      '.ais-history-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:end;gap:12px}',
      '.ais-history-head h3{margin:0 0 6px;font-size:18px}',
      '.ais-history-head p,.ais-history-note{margin:7px 0;color:var(--muted);font-size:12px;line-height:1.55}',
      '.ais-history-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:12px 0}',
      '.ais-history-kpi{padding:10px;border:1px solid var(--line);border-radius:11px;background:var(--surface2)}',
      '.ais-history-kpi small{display:block;color:var(--muted);font-size:11px}',
      '.ais-history-kpi strong{display:block;font-size:21px;margin-top:3px;overflow-wrap:anywhere}',
      '.ais-history-chartwrap{overflow-x:auto;margin-top:10px}',
      '.ais-history-chart{display:block;min-width:560px;width:100%;height:auto;background:var(--surface2);border:1px solid var(--line);border-radius:11px}',
      '.ais-history-legend{font-size:12px;color:var(--muted);display:flex;flex-wrap:wrap;gap:14px;margin:9px 0}',
      '.ais-history-legend span:before{content:"";display:inline-block;width:10px;height:10px;vertical-align:middle;border-radius:3px;background:var(--accent);margin-right:5px}',
      '.ais-history-legend .uncertain:before{background:#b97843}',
      '.ais-history-legend .max:before{background:#a55d8f;border-radius:50%}',
      '.ais-history-table{overflow-x:auto;margin:12px 0}',
      '.ais-history-table table{border-collapse:collapse;min-width:520px;width:100%;font-size:12px}',
      '.ais-history-table th,.ais-history-table td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line)}',
      '.ais-history-table th{color:var(--muted);background:var(--surface2)}',
      '.ais-history-message{padding:12px;background:var(--surface2);border:1px solid var(--line);border-radius:10px;margin:12px 0;font-size:13px;color:var(--muted)}',
      '@media(max-width:620px){.ais-history-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}'
    ].join('\n');
    document.head.appendChild(style);
  }
  function cleanRecords(now) {
    if(archive?.schema_version!=='1.0'||!Array.isArray(archive.records))return [];
    const result=[];
    for(const entry of archive.records){
      if(!entry||typeof entry!=='object')continue;
      const at=timeMs(entry.at);
      if(at===null||at>now+5*60000||at<now-31*86400000)continue;
      if(!['ok','no_recent_positions','unavailable'].includes(entry.status))continue;
      const count=entry.status==='ok'&&Number.isInteger(entry.count)&&entry.count>0&&entry.count<=10000
        ? entry.count : null;
      if(entry.status==='ok'&&count===null)continue;
      result.push({at,status:entry.status,count});
    }
    return result.sort((a,b)=>a.at-b.at);
  }
  function summary(rows){
    const valid=rows.filter(x=>x.status==='ok'&&x.count!==null);
    const failed=rows.filter(x=>x.status==='unavailable');
    const unknown=rows.filter(x=>x.status==='no_recent_positions');
    const counts=valid.map(x=>x.count);
    return {
      valid:valid.length, attempted:rows.length, failed:failed.length,
      unknown:unknown.length,
      average:counts.length?counts.reduce((sum,n)=>sum+n,0)/counts.length:null,
      max:counts.length?Math.max(...counts):null,
      availability:rows.length?Math.round(valid.length*1000/rows.length)/10:null,
    };
  }
  function recordedGaps(rows){
    let gaps=0,longest=null;
    for(let i=1;i<rows.length;i++){
      const minutes=(rows[i].at-rows[i-1].at)/60000;
      if(minutes>35){gaps++;longest=Math.max(longest||0,Math.round(minutes));}
    }
    return {gaps,longest};
  }
  function kpi(label,value,unit=''){
    return '<div class="ais-history-kpi"><small>'+esc(label)+'</small><strong>'+
      esc(value===null?'—':it(value))+(value===null?'':esc(unit))+'</strong></div>';
  }
  function historicalChart(rows, now, periodKey){
    const duration=periods[periodKey], lower=now-duration;
    const plotWidth=830,left=52,right=17,top=20,bottom=41,height=266;
    const W=plotWidth-left-right,H=height-top-bottom;
    let points, mode;
    if(periodKey==='24h'){
      mode='samples';
      points=rows.map(row=>({x:(row.at-lower)/duration,mean:row.count,max:row.count,status:row.status}));
    }else{
      mode='days';
      const buckets=new Map();
      for(const row of rows){
        const key=dayKey(row.at);
        if(!buckets.has(key))buckets.set(key,{key,values:[],failed:0,unknown:0,attempted:0});
        const item=buckets.get(key);item.attempted++;
        if(row.status==='ok'&&row.count!==null)item.values.push(row.count);
        else if(row.status==='unavailable')item.failed++;
        else item.unknown++;
      }
      const keys=[...buckets.keys()].sort();
      points=keys.map((key,index)=>{
        const b=buckets.get(key),mean=b.values.length?b.values.reduce((a,v)=>a+v,0)/b.values.length:null;
        return {key,x:0,mean,max:b.values.length?Math.max(...b.values):null,
          invalid:b.failed+b.unknown>0,attempted:b.attempted};
      });
      // Position by calendar date, leaving gaps where no sample exists.
      const allKeys=new Set();
      for(let t=lower;t<=now;t+=86400000)allKeys.add(dayKey(t));
      allKeys.add(dayKey(now));
      const ordered=[...allKeys].sort();
      const indexed=new Map(ordered.map((key,i)=>[key,i]));
      points.forEach(p=>{p.x=(indexed.get(p.key)+.5)/ordered.length;});
    }
    const max=Math.max(1,...points.map(p=>p.max||0));
    const ceiling=Math.max(1,Math.ceil(max*1.15));
    const xCoord=ratio=>left+W*Math.max(0,Math.min(1,ratio));
    const yCoord=value=>top+H*(1-value/ceiling);
    let svg='<svg class="ais-history-chart" viewBox="0 0 830 266" role="img" aria-label="'+
      esc(periodKey==='24h'?'Conteggi AIS per acquisizione nelle ultime 24 ore':
        'Medie giornaliere e massimi per lettura AIS negli ultimi '+(periodKey==='7d'?'7':'30')+' giorni')+'">';
    for(let i=0;i<=4;i++){
      const n=ceiling*i/4,y=yCoord(n);
      svg+='<line x1="'+left+'" y1="'+y.toFixed(1)+'" x2="'+(plotWidth-right)+'" y2="'+y.toFixed(1)+
        '" stroke="var(--line)" stroke-width="1"/>';
      svg+='<text x="'+(left-6)+'" y="'+(y+4).toFixed(1)+
        '" text-anchor="end" fill="var(--muted)" font-size="12">'+esc(it(n))+'</text>';
    }
    const barW=mode==='samples'?Math.max(3,Math.min(8,W/Math.max(90,points.length))):
      Math.max(5,Math.min(22,W/Math.max(12,periodKey==='7d'?8:32)));
    for(const p of points){
      const x=xCoord(p.x);
      if(p.mean!==null){
        const y=yCoord(p.mean),h=Math.max(1,yCoord(0)-y);
        svg+='<rect x="'+(x-barW/2).toFixed(1)+'" y="'+y.toFixed(1)+'" width="'+barW.toFixed(1)+
          '" height="'+h.toFixed(1)+'" fill="var(--accent)" opacity=".83"/>';
        if(mode==='days'&&p.max!==null){
          svg+='<circle cx="'+x.toFixed(1)+'" cy="'+yCoord(p.max).toFixed(1)+
            '" r="3.1" fill="#a55d8f"/>';
        }
      }else if(p.status==='unavailable'||p.status==='no_recent_positions'||p.invalid){
        svg+='<circle cx="'+x.toFixed(1)+'" cy="'+(top+H-3)+'" r="3" fill="#b97843"/>';
      }
    }
    for(let k=0;k<=4;k++){
      const at=lower+duration*k/4,x=xCoord(k/4);
      svg+='<text x="'+x.toFixed(1)+'" y="252" fill="var(--muted)" text-anchor="'+
        (k===0?'start':k===4?'end':'middle')+'" font-size="12">'+
        esc(dateFormat(at,periodKey==='24h'?'hour':'day'))+'</text>';
    }
    svg+='</svg>';
    return '<div class="ais-history-chartwrap">'+svg+'</div><div class="ais-history-legend">'+
      '<span>Conteggi campioni validi'+(mode==='days'?' (media giornaliera)':'')+'</span>'+
      '<span class="uncertain">Acquisizione non verificabile</span>'+
      (mode==='days'?'<span class="max">Picco giornaliero rilevato</span>':'')+'</div>';
  }
  function dailyTable(rows){
    const days=new Map();
    for(const row of rows){
      const key=dayKey(row.at);
      if(!days.has(key))days.set(key,{counts:[],missing:0});
      const d=days.get(key);
      if(row.status==='ok'&&row.count!==null)d.counts.push(row.count);
      else d.missing++;
    }
    const ordered=[...days.entries()].sort((a,b)=>b[0].localeCompare(a[0]));
    if(!ordered.length)return '';
    return '<div class="ais-history-table"><table><thead><tr>'+
      '<th>Giorno</th><th>Campioni validi</th><th>Non verificabili</th><th>Media per lettura</th><th>Picco</th>'+
      '</tr></thead><tbody>'+ordered.map(([key,row])=>'<tr><td>'+esc(key)+
      '</td><td>'+row.counts.length+'</td><td>'+row.missing+'</td><td>'+
      (row.counts.length?esc(it(row.counts.reduce((a,b)=>a+b,0)/row.counts.length)):'—')+
      '</td><td>'+(row.counts.length?esc(it(Math.max(...row.counts))):'—')+
      '</td></tr>').join('')+'</tbody></table></div>';
  }
  function render(){
    const node=byId('toolsAisHistoryResult');if(!node)return;
    ensureStyles();
    const now=Date.now(),cutoff=now-periods[period];
    const records=cleanRecords(now),rows=records.filter(row=>row.at>=cutoff&&row.at<=now);
    const totals=summary(rows);
    const gaps=recordedGaps(rows);
    const last=records.length?records[records.length-1]:null;
    const fresh=last&&now-last.at<=35*60000;
    node.innerHTML='<section class="ais-history"><div class="ais-history-head"><div>'+
      '<h3>Storico e affidabilità AIS</h3>'+
      '<p>Numero di posizioni valide rilevate a ogni lettura, non transiti di navi.</p></div>'+
      '<label class="tools-control-label">Periodo<select class="tools-control" id="aisHistoryPeriod">'+
      [['24h','24 ore'],['7d','7 giorni'],['30d','30 giorni']].map(([key,title])=>
        '<option value="'+key+'"'+(key===period?' selected':'')+'>'+title+'</option>').join('')+
      '</select></label></div>'+
      (archive?.schema_version==='1.0'?
        (rows.length?'<div class="ais-history-kpis">'+
          kpi('Media navi per lettura',totals.average)+
          kpi('Picco per lettura',totals.max)+
          kpi('Campioni verificati',totals.valid,' / '+totals.attempted)+
          kpi('Acquisizioni valide',totals.availability,'%')+'</div>'+
          historicalChart(rows,now,period)+
          (period==='24h'?'':dailyTable(rows))+
          '<p class="ais-history-note">Tentativi nel periodo: '+totals.attempted+
          '; fonte non disponibile: '+totals.failed+
          '; nessuna posizione fresca verificabile: '+totals.unknown+
          '; intervalli oltre 35 minuti fra campioni registrati: '+gaps.gaps+
          (gaps.longest!==null?' (massimo '+gaps.longest+' min)':'')+
          '. Le lacune non identificano la causa e non vengono colmate con zeri. '+
          'Le percentuali si riferiscono ai tentativi registrati, non al tempo di copertura AIS.</p>':
          '<div class="ais-history-message">Nessun campione AIS raccolto nel periodo selezionato. Lo storico inizia dalla prima acquisizione successiva all’attivazione.</div>') :
        '<div class="ais-history-message">'+(loading?'Caricamento storico AIS…':
          error?'Storico AIS temporaneamente non disponibile.':'Lo storico AIS non è ancora stato pubblicato.')+'</div>')+
      '<p class="ais-history-note">Ultimo campione: '+(last?esc(dateFormat(last.at,'full')):'non disponibile')+
      (last&&!fresh?' · storico non recente':'')+
      '. Intervalli senza acquisizioni non sono riempiti con zeri; dati precedenti all’attivazione non sono ricostruiti. Fonte: <a href="https://openwaters.io/ais/" target="_blank" rel="noopener noreferrer">Open Waters AIS</a>, soli ricevitori volontari. Archivio limitato a 31 giorni.</p>'+
      '<div id="toolsAisMeteoResult"></div></section>';
    window.renderAisMeteoPanel?.(archive,latestContext,latestRemote,period);
    byId('aisHistoryPeriod')?.addEventListener('change',event=>{
      if(!Object.prototype.hasOwnProperty.call(periods,event.target.value))return;
      period=event.target.value;render();
    });
  }
  async function load(){
    if(loading||Date.now()-checkedAt<5*60000)return;
    loading=true;checkedAt=Date.now();render();
    try{
      const response=await fetch('ais_history.json?_='+Date.now(),{cache:'no-store'});
      if(!response.ok)throw Error('HTTP '+response.status);
      const data=await response.json();
      if(data?.schema_version!=='1.0'||!Array.isArray(data.records))throw Error('Invalid AIS history');
      archive=data;error=false;
    }catch(_){error=true;}
    finally{loading=false;render();window.renderMaritimeObservatoryHealth?.();}
  }
  window.getMaritimeHistoryStatus=()=>{
    const records=Array.isArray(archive?.records)?archive.records:[];
    const valid=records.filter(row=>row?.status==='ok' && Number.isInteger(row.count) && row.count>0);
    const last=records.length?records[records.length-1]:null;
    return {
      loaded:archive?.schema_version==='1.0',
      error,
      samples:records.length,
      valid_samples:valid.length,
      paired:valid.filter(row=>!!row.weather && typeof row.weather==='object').length,
      last_at:last?.at||null,
      last_status:last?.status||null,
    };
  };
  window.renderAisHistoryPanel=(data,remote)=>{
    latestContext=data;latestRemote=remote;
    render();void load();
  };
})();
