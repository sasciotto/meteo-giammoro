(() => {
  'use strict';

  const byId = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num = value => {
    if (value === null || value === undefined || value === '') return null;
    const x = Number(value);
    return Number.isFinite(x) ? x : null;
  };
  const fmt = (value, digits = 0) => {
    const x = num(value);
    return x == null ? '—' : x.toLocaleString('it-IT', {minimumFractionDigits: digits, maximumFractionDigits: digits});
  };
  let lastStationData = null;
  const verificationMetric = (label, value, {unit = '', digits = 0, note = ''} = {}) => {
    const rendered = num(value) == null ? '—' : fmt(value, digits);
    return `<div class="metric"><div class="k">${esc(label)}</div><div class="mv">${rendered}${rendered === '—' ? '' : esc(unit)}</div>${note ? `<div class="ms">${esc(note)}</div>` : ''}</div>`;
  };

  function ensureStyles() {
    if (byId('forecastDashboardStyles')) return;
    const style = document.createElement('style');
    style.id = 'forecastDashboardStyles';
    style.textContent = `
      .home-stations{margin:14px 0;padding:15px 16px;border:1px solid var(--line);border-radius:14px;background:var(--surface)}
      .home-stations-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:9px;margin-top:11px}
      .home-station-item{padding:11px;border:1px solid var(--line);border-radius:10px;background:var(--surface2);min-width:0}
      .home-station-item b,.home-station-item small{display:block;overflow-wrap:anywhere}
      .home-station-item small{font-size:11px;color:var(--muted);margin-top:4px}
      .home-station-observation{font-size:17px;font-weight:750;margin-top:5px}
      .home-stations-note{font-size:12px;color:var(--muted);margin-top:6px}
      .forecast-detail{margin-top:14px}
      .forecast-detail .section-title{margin-bottom:13px}
      .forecast-source{font-size:12px;color:var(--muted)}
      .forecast-stale{margin:0 0 12px;padding:10px 12px;border:1px solid #ead8aa;border-radius:11px;background:#fff8e9;color:#654c13;font-size:12px}
      .forecast-unavailable{margin-top:12px;padding:12px 14px;border-radius:12px;background:#f4f6f7;border:1px solid var(--line);color:#56636c}
      .home-nowcast{margin:0 0 14px;padding:15px 16px;border:1px solid var(--line);border-radius:14px;background:var(--surface2)}
      .home-nowcast.calm{background:#eef8f2;border-color:#cee5d7;color:#285c3d}
      .home-nowcast.watch{background:#fff8e9;border-color:#ead8aa;color:#654c13}
      .home-nowcast.incoming{background:#fff4e8;border-color:#e9cfaa;color:#6b4814}
      .home-nowcast.active{background:#fff0f0;border-color:#e8c4c4;color:#702929}
      .home-nowcast-k{font-size:10px;font-weight:800;letter-spacing:.08em;opacity:.72;text-transform:uppercase}
      .home-nowcast-title{font-size:20px;font-weight:800;line-height:1.2;margin-top:3px}
      .home-nowcast-text{font-size:13px;line-height:1.5;margin-top:5px}
      .home-nowcast-detail{font-size:11px;font-weight:700;margin-top:8px;opacity:.82}
      .home-model-outlook{margin:0 0 13px;padding:11px 13px;border:1px solid var(--line);border-radius:11px;background:var(--surface2);font-size:12px;line-height:1.5}
      .home-model-outlook strong{display:block;font-size:12px;margin-bottom:3px}
      .home-model-outlook span{display:block;color:var(--muted)}
      .home-model-outlook small{display:block;color:var(--muted);font-size:10px;margin-top:4px}
      .home-nowcast-signals{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;margin-top:11px}
      .home-nowcast-signal{min-width:0;padding:9px 10px;border:1px solid rgba(100,114,125,.2);border-radius:10px;background:rgba(255,255,255,.58)}
      .home-nowcast-signal span,.home-nowcast-signal b{display:block;min-width:0}
      .home-nowcast-signal span{margin-bottom:4px}
      .home-nowcast-signal b{padding-top:2px;white-space:normal;overflow-wrap:break-word}
      .home-nowcast-signal span{display:block;font-size:9px;font-weight:800;letter-spacing:.07em;text-transform:uppercase;opacity:.66}
      .home-nowcast-signal b{display:block;margin-top:2px;font-size:11px;line-height:1.35;overflow-wrap:anywhere}
      .hourly-strip{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(128px,1fr);gap:9px;overflow-x:auto;padding-bottom:5px;scroll-snap-type:x proximity}
      .hour-cell{scroll-snap-align:start;background:var(--surface2);border:1px solid var(--line);border-radius:13px;padding:12px;min-height:142px}
      .hour-time{font-size:12px;font-weight:760;color:var(--muted)}
      .hour-icon{font-size:27px;line-height:1.2;margin:5px 0 2px}
      .hour-temp{font-size:23px;font-weight:780}
      .hour-cond{font-size:12px;color:#40505b;min-height:36px}
      .hour-meta{font-size:11px;color:var(--muted);margin-top:7px}
      .day-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin-top:13px}
      .day-card{border:1px solid var(--line);border-radius:14px;padding:14px;background:var(--surface)}
      .day-head{display:flex;align-items:center;justify-content:space-between;gap:10px}
      .day-title{font-weight:780;font-size:17px}
      .day-icon{font-size:28px}
      .day-range{font-size:21px;font-weight:770;margin-top:5px}
      .day-meta{font-size:12px;color:var(--muted);margin-top:5px}
      .day-basis{font-size:10px;color:var(--muted);margin-top:7px}
      @media(max-width:650px){.day-grid{grid-template-columns:1fr}.hourly-strip{grid-auto-columns:minmax(122px,42vw)}.home-nowcast-title{font-size:18px}.home-nowcast-signals{grid-template-columns:repeat(2,minmax(0,1fr))}}
    `;
    document.head.appendChild(style);
  }

  function summaryIcon(status) {
    if (status === 'active') return '☂';
    if (status === 'incoming') return '↘';
    if (status === 'watch') return '◷';
    return '✓';
  }

  function renderSummaryCards(data) {
    const home = data?.home_summary || {};
    const simple = home.nowcast_simple || {};
    const hoursTitle = byId('homeHoursTitle');
    const hoursText = byId('homeHoursText');
    const hoursIcon = byId('hoursIcon');
    if (hoursTitle && simple.title) hoursTitle.textContent = simple.title;
    if (hoursText && simple.text) hoursText.textContent = simple.text;
    if (hoursIcon) hoursIcon.textContent = summaryIcon(String(simple.status || 'calm'));

    const stormTitle = byId('homeStormTitle');
    const stormText = byId('homeStormText');
    const stormIcon = byId('stormIcon');
    if (!stormTitle || !stormText || !stormIcon) return;

    const local = data?.local_precipitation || {};
    const forecast = local.forecast_0_3h || {};
    const lightning = data?.lightning || {};
    const flashes20 = lightning.status === 'ok' && lightning?.radii?.['20']?.flash_count != null ? (num(lightning.radii['20'].flash_count) || 0) : 0;
    const hazard = data?.nowcast_tracking?.hazard_cell || {};
    const distance = num(hazard.distance_km);

    if (local.status === 'active') {
      stormTitle.textContent = 'Pioggia nell’area di Giammoro';
      stormText.textContent = 'Il radar multi-raggio rileva precipitazione nell’area. Il segnale areale non viene presentato come accumulo puntuale sulla stazione.';
      stormIcon.textContent = '☂';
      return;
    }
    if (flashes20 > 0) {
      stormTitle.textContent = 'Fulmini nelle vicinanze';
      stormText.textContent = `Rilevati ${flashes20} flash entro 20 km da Giammoro.`;
      stormIcon.textContent = '⛈';
      return;
    }
    if (local.status === 'recent') {
      stormTitle.textContent = 'Pioggia terminata o attenuata';
      stormText.textContent = 'Pioggia rilevata recentemente nell’area di Giammoro; il segnale radar locale attuale è cessato o si è attenuato.';
      stormIcon.textContent = '☂';
      return;
    }
    if (distance != null && distance <= 25) {
      stormTitle.textContent = distance <= 15 ? 'Nucleo radar molto vicino' : 'Nucleo radar nelle vicinanze';
      stormText.textContent = `Una cella radar significativa si trova a circa ${fmt(distance)} km da Giammoro${hazard.bearing ? ` ${hazard.bearing}` : ''}.`;
      stormIcon.textContent = '↗';
      return;
    }
    if (local.status === 'unavailable') {
      stormTitle.textContent = 'Osservazioni pioggia non disponibili';
      stormText.textContent = 'I radar SRI/SRT1 non forniscono misure locali utilizzabili. I modelli non confermano le condizioni osservate.';
      stormIcon.textContent = '◷';
      return;
    }
    if (['weak', 'supported'].includes(String(forecast.status || ''))) {
      stormTitle.textContent = 'Piovaschi possibili';
      const wet = num(forecast.wet_models) || 0;
      const available = num(forecast.available_models) || 0;
      stormText.textContent = `Radar locale senza pioggia rilevata; ${wet}/${available} modelli mostrano un segnale di precipitazione nelle prossime 3 ore.`;
      stormIcon.textContent = '☂';
      return;
    }
    stormTitle.textContent = local.status === 'dry' ? 'Nessuna pioggia rilevata nel radar locale' : 'Pioggia locale non verificabile';
    stormText.textContent = local.status === 'dry'
      ? 'Le misure radar locali valide non rilevano pioggia al momento; l’attività dei fulmini resta non verificabile.'
      : 'Non sono disponibili osservazioni radar locali sufficienti per confermare o escludere la pioggia.';
    stormIcon.textContent = '◷';
  }

  function simpleNowcastHtml(home) {
    const row = home?.nowcast_simple || {};
    if (!row.title || !row.text) return '';
    const allowed = new Set(['calm', 'watch', 'incoming', 'active']);
    const status = allowed.has(String(row.status || '')) ? row.status : 'watch';
    const indicators = row.indicators || {};
    const radarUnknown = /(?:non verificabile|non disponibile|insufficiente)/i.test(String(indicators.radar || ''));
    const signalRows = [
      ['Radar', indicators.radar],
      ['Copertura radar', indicators.radar_coverage],
      // A missing local rain observation is already explained by the radar card.
      ...(!radarUnknown ? [['Pioggia locale', indicators.pioggia_locale]] : []),
      ['Modelli 0–3 h', indicators.modelli_0_3h],
      ['Traiettoria', indicators.trajectory],
      ['Fulmini', indicators.lightning],
      ['Distanza', indicators.distance],
      ['Eco debole', indicators.eco_debole]
    ].filter(([, value]) => value);
    const signalsHtml = signalRows.length
      ? `<div class="home-nowcast-signals">${signalRows.map(([label, value]) => `<div class="home-nowcast-signal"><span>${esc(label)}:</span><b>${esc(value)}</b></div>`).join('')}</div>`
      : '';
    // A weak echo or source limitation must remain visible even with signal chips.
    const detailHtml = row.detail
      ? `<div class="home-nowcast-detail">${esc(row.detail)}</div>`
      : '';
    return `<div class="home-nowcast ${status}" id="homeNowcastSimple" aria-label="Nowcasting semplificato prossime 3 ore">
      <div class="home-nowcast-k">Prossime 3 ore</div>
      <div class="home-nowcast-title">${esc(row.title)}</div>
      <div class="home-nowcast-text">${esc(row.text)}</div>
      ${signalsHtml}
      ${detailHtml}
    </div>`;
  }

  function modelOutlookHtml(home) {
    // Compact public forecast, not a technical skill/impact score. No fallback
    // to radar observations and no invented rain probabilities.
    const outlook = home?.multi_model || {};
    if (home?.stale || !outlook.available) return '';
    const available = num(outlook.models_count);
    const wet = num(outlook.wet_models);
    if (available == null || available <= 0 || wet == null) return '';
    const low = num(outlook.precip_min_mm);
    const high = num(outlook.precip_max_mm);
    const amount = low == null || high == null ? '' :
      ` Accumuli modellistici complessivi: ${fmt(low, 1)}–${fmt(high, 1)} mm.`;
    const main = wet > 0
      ? `${fmt(wet)} modelli su ${fmt(available)} prevedono almeno 0,5 mm di precipitazione.`
      : `Nessuno dei ${fmt(available)} modelli prevede almeno 0,5 mm di precipitazione.`;
    return `<div class="home-model-outlook" aria-label="Tendenza modellistica da 3 a 48 ore">
      <strong>Tendenza 3–48 h · previsioni dai modelli</strong>
      <span>${esc(main + amount)}</span>
      <small>Confronto deterministico fra modelli, non probabilità calibrata né osservazione radar.</small>
    </div>`;
  }

  function renderVerification(data) {
    const metricsEl = byId('verificationMetrics');
    if (!metricsEl) return;

    const verification = data?.verification || {};
    const summary = verification.summary || {};
    const events = summary.event_metrics || {};
    const total = num(summary.evaluable_results) || 0;
    const binarySamples = num(events.samples) ?? total;
    const eventSamples = num(events.event_samples) || 0;
    const noEventSamples = num(events.no_event_samples) || 0;

    const badgeEl = byId('verificationBadge');
    if (badgeEl) {
      const matureEvents = eventSamples >= 20;
      badgeEl.className = `badge ${matureEvents ? 'online' : total > 0 ? 'warning' : 'unknown'}`;
      badgeEl.textContent = total === 0
        ? 'In raccolta'
        : eventSamples === 0
          ? `${fmt(binarySamples)} campioni · 0 eventi`
          : `${fmt(eventSamples)} eventi / ${fmt(binarySamples)} campioni`;
    }

    const introEl = byId('verificationIntro');
    if (introEl) {
      if (total === 0) {
        introEl.textContent = 'La raccolta è attiva. Le metriche evento saranno calcolate quando maturano i primi campioni verificabili.';
      } else if (eventSamples === 0) {
        introEl.textContent = `${fmt(binarySamples)} campioni binari verificati, ma nessun evento osservato finora. POD e balanced accuracy non sono ancora valutabili; l’accuracy globale descrive soprattutto i non-eventi.`;
      } else if (eventSamples < 20) {
        introEl.textContent = `${fmt(eventSamples)} campioni evento su ${fmt(binarySamples)} verifiche binarie: POD, FAR, CSI e balanced accuracy sono già calcolati ma il campione evento è ancora ridotto.`;
      } else {
        introEl.textContent = `${fmt(eventSamples)} campioni evento su ${fmt(binarySamples)} verifiche binarie. Le metriche evento sono il riferimento principale; l’accuracy globale resta secondaria.`;
      }
    }

    metricsEl.innerHTML = [
      verificationMetric('Campioni evento', eventSamples, {note: `${fmt(noEventSamples)} non-eventi`}),
      verificationMetric('TP', events.true_positive, {note: 'evento previsto e osservato'}),
      verificationMetric('FP', events.false_positive, {note: 'falso allarme'}),
      verificationMetric('FN', events.false_negative, {note: 'evento mancato'}),
      verificationMetric('POD', events.event_detection_percent, {unit: ' %', digits: 1, note: 'event detection / recall'}),
      verificationMetric('FAR', events.false_alarm_ratio_percent, {unit: ' %', digits: 1, note: 'false alarm ratio'}),
      verificationMetric('CSI', events.csi_percent, {unit: ' %', digits: 1, note: 'critical success index'}),
      verificationMetric('Balanced accuracy', events.balanced_accuracy_percent, {unit: ' %', digits: 1}),
      verificationMetric('Precision', events.precision_percent, {unit: ' %', digits: 1}),
      verificationMetric('Campioni ETA', summary.eta_samples, {note: 'previsioni con ETA valutabile'}),
      verificationMetric('Errore ETA', summary.eta_mae_minutes, {unit: ' min', digits: 1, note: 'MAE'}),
      verificationMetric('Campioni traiettoria', summary.trajectory_samples, {note: 'track valutabili'}),
      verificationMetric('Errore traiettoria', summary.trajectory_mae_km, {unit: ' km', digits: 1, note: 'MAE'}),
      verificationMetric('Accuracy globale', summary.accuracy_percent, {unit: ' %', digits: 1, note: 'metrica secondaria; può essere dominata dai non-eventi'})
    ].join('');

    const confidenceEl = byId('verificationConfidence');
    if (confidenceEl) confidenceEl.textContent = summary.note || 'Metriche sperimentali ex-post; interpretare la qualità degli eventi soprattutto tramite POD, FAR, CSI e balanced accuracy.';
  }

  function ensureSection() {
    ensureStyles();
    let section = byId('forecastDetail');
    if (!section) {
      section = document.createElement('section');
      section.id = 'forecastDetail';
      section.className = 'section card forecast-detail';
      const summaryCards = byId('homeSummaryCards');
      if (summaryCards?.parentElement) {
        summaryCards.parentElement.insertBefore(section, summaryCards);
      } else {
        const alertCard = byId('homeAlertCard');
        const homeSection = alertCard?.parentElement;
        if (homeSection && alertCard) homeSection.insertBefore(section, alertCard);
      }
    }
    return section;
  }

  function renderStationOverview(data) {
    const home = byId('weatherMain')?.closest('.home-only');
    if (!home) return;
    let section = byId('homeStationsOverview');
    if (!section) {
      section = document.createElement('section');
      section.id = 'homeStationsOverview';
      section.className = 'home-stations';
      const alert = byId('homeAlertCard');
      if (alert && alert.parentElement === home) home.insertBefore(section, alert);
      else home.appendChild(section);
    }
    const stations = Array.isArray(data?.stations) ? data.stations : [];
    const support = stations.filter(s => s && s.name !== 'MeteoGiammoro' && s.source_quality !== 'primary');
    const check = Date.parse(data?.meta?.last_check_iso || '');
    const now = Date.now();
    const oldCycle = !Number.isFinite(check) || (now - check > 25 * 60 * 1000);
    const parseAge = station => {
      const match = String(station?.updated || '').match(/^\s*(\d{1,2}):(\d{2})\b/);
      const stamp = String(data?.meta?.last_check_iso || '').match(/T(\d{2}):(\d{2})/);
      if (!match || !stamp || !Number.isFinite(check)) return null;
      const hh = Number(match[1]), mm = Number(match[2]);
      if (hh > 23 || mm > 59) return null;
      let observedAge = Number(stamp[1]) * 60 + Number(stamp[2]) - hh * 60 - mm;
      if (observedAge < -10) observedAge += 1440;
      return Math.max(0, observedAge + (now - check) / 60000);
    };
    const observations = support.map(s => ({station: s, age: parseAge(s)}));
    const live = observations.filter(({station: s, age}) => !oldCycle && s.status === 'online' && !s.excluded_from_analysis && num(s.temperature) !== null && age !== null && age <= 15);
    const primary = stations.find(s => s?.name === 'MeteoGiammoro');
    const primaryNote = primary?.status === 'test' ? 'MeteoGiammoro in verifica: misure locali non utilizzate.' : 'MeteoGiammoro: misure locali non disponibili.';
    const cards = observations.map(({station: s, age}) => {
      const current = !oldCycle && s.status === 'online' && !s.excluded_from_analysis && age !== null && age <= 60;
      const ageLabel = age === null ? 'Orario non verificabile'
        : oldCycle ? 'Aggiornamento generale non recente'
        : s.excluded_from_analysis ? 'Misura esclusa'
        : s.status !== 'online' ? 'Stazione non disponibile'
        : age <= 15 ? 'Osservazione recente'
        : age <= 30 ? 'Osservazione in ritardo'
        : age <= 60 ? 'Osservazione vecchia' : 'Dato non corrente';
      const label = s.display_name || s.name || 'Stazione';
      const value = current ? num(s.temperature) : null;
      // The feed's "N min fa" was calculated at collection time, not now.
      // Use the same current age as the freshness label and summary count.
      const time = String(s.updated || '').match(/^\s*(\d{1,2}:\d{2})\b/)?.[1];
      const ageText = age !== null && time ? ` · ${time} · circa ${Math.ceil(age)} min fa` : '';
      return `<article class="home-station-item"><b>${esc(label)}</b><small>${esc(s.name || '')}</small><div class="home-station-observation">${value === null ? 'Non disponibile' : fmt(value, 1) + ' °C'}</div><small>${esc(ageLabel + ageText)}</small></article>`;
    }).join('');
    section.innerHTML = `<div class="section-title"><div><h2>Stazioni nei dintorni</h2><div class="home-stations-note">Dati osservati nelle località indicate; non sono misure di Giammoro.</div></div></div>
      <div class="home-stations-note">${oldCycle ? 'Aggiornamento generale non recente · ' : ''}${live.length} ${live.length === 1 ? 'stazione' : 'stazioni'} con osservazione recente (≤15 min) su ${support.length} di supporto. ${esc(primaryNote)}</div>
      <div class="home-stations-grid">${cards || '<p>Non sono disponibili stazioni di supporto.</p>'}</div>`;
  }

  function render(data) {
    lastStationData = data;
    renderStationOverview(data);
    renderSummaryCards(data);
    renderVerification(data);
    const section = ensureSection();
    if (!section) return;

    const home = data?.home_summary || {};
    const hourly = Array.isArray(home.hourly) ? home.hourly.slice(0, 8) : [];
    const days = Array.isArray(home.days) ? home.days.slice(0, 2) : [];
    const nowcastHtml = simpleNowcastHtml(home);
    const outlookHtml = modelOutlookHtml(home);

    if (!home.forecast_available || (!hourly.length && !days.length)) {
      section.innerHTML = `
        <div class="section-title"><div><h2>Previsione per Giammoro</h2><div class="forecast-source">Aggiornata a ogni ciclo</div></div></div>
        ${nowcastHtml}
        ${outlookHtml}
        <div class="forecast-unavailable"><strong>Previsione temporaneamente non disponibile</strong><br>I dati osservativi e radar disponibili restano consultabili; i fulmini potrebbero non essere disponibili.</div>`;
      return;
    }

    const staleHtml = home.stale
      ? `<div class="forecast-stale"><strong>Dato precedente.</strong> Ultima previsione valida di circa ${fmt(home.stale_age_minutes)} minuti fa; ${esc(home.stale_reason || 'fonte temporaneamente non disponibile')}.</div>`
      : '';

    const hourHtml = hourly.map(h => {
      const rain = num(h.precipitation);
      const gust = num(h.gust_kmh);
      return `<div class="hour-cell">
        <div class="hour-time">${esc(h.label_time || '—')}</div>
        <div class="hour-icon" aria-hidden="true">${esc(h.icon || '•')}</div>
        <div class="hour-temp">${fmt(h.temperature,1)} °C</div>
        <div class="hour-cond">${esc(h.label || '')}</div>
        <div class="hour-meta">Pioggia ${rain == null ? '—' : fmt(rain,1) + ' mm'}<br>Vento ${num(h.wind_kmh) == null ? '—' : fmt(h.wind_kmh) + ' km/h'}${gust == null ? '' : ` · raff. ${fmt(gust)} km/h`}</div>
      </div>`;
    }).join('');

    const dayHtml = days.map(day => `<div class="day-card">
      <div class="day-head"><div><div class="k">${esc(day.label || '')}</div><div class="day-title">${esc(day.condition || 'Previsione')}</div></div><div class="day-icon" aria-hidden="true">${esc(day.icon || '•')}</div></div>
      <div class="day-range">${fmt(day.temp_min,1)}° / ${fmt(day.temp_max,1)}°</div>
      <div class="day-meta">Pioggia ${fmt(day.precipitation_sum,1)} mm · raffiche max ${fmt(day.gust_max_kmh)} km/h${day.thunder_signal ? ' · possibile segnale temporalesco' : ''}</div>
      <div class="day-basis">Previsione giornaliera · fonte: ${esc(day.basis || 'modello di riferimento')} (distinta dal consenso orario)</div>
    </div>`).join('');

    const previousHourlyScroll = section.querySelector('.hourly-strip')?.scrollLeft || 0;
    const hourlyBlock = hourly.length
      ? `<div class="forecast-block-heading"><div><div class="forecast-block-eyebrow">PREVISIONE MODELLISTICA</div><h3>Prossime ore</h3></div><span class="forecast-block-hint">Scorri per vedere le ore successive</span></div>
         <div class="hourly-strip" aria-label="Previsione oraria, scorrevole" tabindex="0">${hourHtml}</div>`
      : '';
    const dayBlock = days.length
      ? `<div class="forecast-block-heading forecast-day-heading"><div><div class="forecast-block-eyebrow">PANORAMICA</div><h3>Oggi e domani</h3></div></div>
         <div class="day-grid">${dayHtml}</div>`
      : '';
    section.innerHTML = `
      <div class="section-title"><div><h2>Previsioni per Giammoro</h2></div></div>
      ${nowcastHtml}
      ${staleHtml}
      ${hourlyBlock}
      ${dayBlock}
      ${outlookHtml}`;
    const newHourlyStrip = section.querySelector('.hourly-strip');
    if (newHourlyStrip) newHourlyStrip.scrollLeft = previousHourlyScroll;
  }

  window.renderForecastDashboard = render;
  // Keep the age and availability accurate even when no new dataset arrives.
  // Only re-render the local station cards; never fetch or change weather data.
  function refreshStationAge() {
    if (!document.hidden && lastStationData) renderStationOverview(lastStationData);
  }
  window.setInterval(refreshStationAge, 60_000);
  document.addEventListener('visibilitychange', refreshStationAge);
})();
