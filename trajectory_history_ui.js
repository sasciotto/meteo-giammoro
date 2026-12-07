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
  function chart(group,index){
    const rows=group.rows.slice(0,index+1);
    const all=group.rows;
    const offsets=all.map(p=>({
      x:(Number(p.lon)-CENTER.lon)*111.32*Math.cos(CENTER.lat*Math.PI/180),
      y:(Number(p.lat)-CENTER.lat)*111.32
    }));
    const maxDist=Math.max(15,...offsets.map(p=>Math.max(Math.abs(p.x),Math.abs(p.y))))*1.15;
    const project=p=>({x:300+p.x*250/maxDist,y:245-p.y*195/maxDist});
    const positions=offsets.slice(0,index+1).map(project);
    const path=positions.map((p,i)=>(i?'L':'M')+p.x.toFixed(1)+' '+p.y.toFixed(1)).join(' ');
    const dots=positions.map((p,i)=>'<circle cx="'+p.x+'" cy="'+p.y+'" r="'+
      (i===index?7:4)+'" fill="'+(i===index?'#b66a24':'#8952a2')+
      '" stroke="white" stroke-width="2"/>').join('');
    return '<svg viewBox="0 0 600 490" role="img" aria-label="Centroidi radar osservati rispetto a Giammoro, non fotogrammi radar" style="width:100%;height:auto;max-height:400px;background:var(--surface2);border-radius:12px">'+
      '<line x1="300" y1="12" x2="300" y2="476" stroke="var(--line)" stroke-dasharray="4 5"/>'+
      '<line x1="12" y1="245" x2="588" y2="245" stroke="var(--line)" stroke-dasharray="4 5"/>'+
      '<text x="300" y="24" text-anchor="middle" fill="var(--text)">N</text>'+
      '<text x="300" y="483" text-anchor="middle" fill="var(--text)">S</text>'+
      '<text x="18" y="240" fill="var(--text)">O</text>'+
      '<text x="582" y="240" text-anchor="end" fill="var(--text)">E</text>'+
      '<path d="'+path+'" stroke="#8952a2" stroke-width="3" stroke-dasharray="5 5" fill="none"/>'+
      dots+'<circle cx="300" cy="245" r="7" fill="#148365" stroke="white" stroke-width="2"/>'+
      '<text x="310" y="235" fill="var(--text)">Giammoro</text>'+
      '<text x="18" y="460" fill="var(--muted)" font-size="12">Scala orientativa: ±'+Math.round(maxDist)+' km</text></svg>';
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
            chart(g,i)+
            '<p class="trajectory-status">Osservazione '+(i+1)+'/'+g.rows.length+' · '+esc(clock(p.timestamp))+'</p>'+
            '<p class="trajectory-caption">Prodotto '+esc(p.product)+' · '+esc(p.tracking_quality)+
            ' · associazione '+esc(p.association)+' · coordinate '+Number(p.lat).toFixed(4)+', '+Number(p.lon).toFixed(4)+'</p>'+
            '<div class="trajectory-timeline"><button type="button" class="trajectory-control" id="trajectoryHistoryPlay"'+
            (g.rows.length<2?' disabled':'')+'>Riproduci osservazioni</button>'+
            '<input aria-label="Osservazione storica" id="trajectoryHistorySlider" type="range" min="0" max="'+last+'" value="'+i+'"'+
            (g.rows.length<2?' disabled':'')+'></div>'+
            '<p class="trajectory-caption">Solo posizioni archiviate. Nessuna interpolazione, nessuna previsione di impatto e nessuna modifica alle allerte attive.</p></div>';
        }
      }
    }
    node.innerHTML='<div style="margin:12px 0">'+btn+'</div>'+content;
    byId('trajectoryHistoryToggle')?.addEventListener('click',()=>{
      open=!open;stop();render();
      if(open&&!archive&&!loading)load();
    });
    byId('trajectoryHistorySelect')?.addEventListener('change',ev=>{
      stop();selected=Number(ev.target.value);frame=-1;render();
    });
    byId('trajectoryHistorySlider')?.addEventListener('input',ev=>{
      stop();frame=Number(ev.target.value);render();
    });
    byId('trajectoryHistoryPlay')?.addEventListener('click',()=>{
      stop();frame=0;render();
      player=setInterval(()=>{
        const g=groups()[selected];
        if(!g||!open||!document.body.classList.contains('mode-expert')||frame>=g.rows.length-1){
          stop();return;
        }
        frame++;render();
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
