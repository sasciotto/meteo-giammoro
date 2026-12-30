(() => {
  'use strict';

  const previousRender = window.renderForecastDashboard;
  if (typeof previousRender !== 'function') return;
  window.verificationHistoryEnhancer = true;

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
  const metric = (label, value, {unit = '', digits = 0, note = ''} = {}) => {
    const rendered = num(value) == null ? '—' : fmt(value, digits);
    return `<div class="metric"><div class="k">${esc(label)}</div><div class="mv">${rendered}${rendered === '—' ? '' : esc(unit)}</div>${note ? `<div class="ms">${esc(note)}</div>` : ''}</div>`;
  };

  function horizonCard(horizon, row) {
    const percent = {unit: ' %', digits: 1};
    const events = num(row.event_samples);
    return `<article class="metric">
      <h3 style="margin:0 0 6px;font-size:16px">+${horizon} min</h3>
      <div class="small muted">${fmt(events)} campioni evento / ${fmt(row.samples)} verifiche</div>
      ${events === 0 ? '<p class="small muted">Nessun campione positivo: capacità di rilevamento non valutabile.</p>' : ''}
      <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;margin:9px 0">
        ${metric('POD', row.event_detection_percent, percent)}
        ${metric('Precisione', row.precision_percent, percent)}
        ${metric('FAR', row.false_alarm_ratio_percent, percent)}
        ${metric('CSI', row.csi_percent, percent)}
      </div>
      <div class="small muted">TP ${fmt(row.true_positive)} · FP ${fmt(row.false_positive)} · FN ${fmt(row.false_negative)}</div>
    </article>`;
  }

  function renderHistory(data) {
    const metricsEl = byId('verificationMetrics');
    if (!metricsEl) return;

    const summary = data?.verification?.summary || {};
    if (summary.metric_version !== 'local-event-v2') return;

    const rolling = summary.event_metrics || {};
    const cumulative = summary.cumulative_event_metrics || {};
    const legacy = summary.legacy_baseline?.event_metrics || {};
    const byHorizon = summary.cumulative_by_horizon || {};
    const samples = num(cumulative.samples) || 0;
    const eventSamples = num(cumulative.event_samples) || 0;
    const rollingEvents = num(rolling.event_samples) || 0;
    const rollingTotal = num(summary.total_results);
    const rollingEvaluable = num(summary.evaluable_results);
    const coverageKnown = Number.isInteger(rollingTotal) && Number.isInteger(rollingEvaluable)
      && rollingTotal > 0 && rollingEvaluable >= 0 && rollingEvaluable <= rollingTotal;
    const rollingCoverage = coverageKnown ? 100 * rollingEvaluable / rollingTotal : null;
    const legacyEvents = num(legacy.event_samples) || 0;

    const badgeEl = byId('verificationBadge');
    if (badgeEl) {
      badgeEl.className = `badge ${eventSamples >= 20 ? 'online' : samples > 0 ? 'warning' : 'unknown'}`;
      badgeEl.textContent = samples > 0
        ? `${fmt(samples)} campioni v2 · ${fmt(eventSamples)} eventi`
        : 'Metrica v2 in raccolta';
    }

    const introEl = byId('verificationIntro');
    if (introEl) {
      if (eventSamples === 0) {
        const baselineText = legacyEvents > 0
          ? ` La baseline precedente conteneva ${fmt(legacyEvents)} campioni evento con POD ${fmt(legacy.event_detection_percent, 1)}%, ma non è sommata alla v2 perché la definizione dell’evento locale è cambiata.`
          : '';
        introEl.textContent = `La metrica locale v2 ha ${fmt(samples)} campioni cumulativi e nessun evento maturato finora. Un’accuracy elevata nel campione recente non indica un miglioramento dimostrato.${baselineText}`;
      } else {
        introEl.textContent = `${fmt(eventSamples)} campioni evento su ${fmt(samples)} verifiche cumulative v2. Queste metriche non vengono più cancellate quando il rolling window di 300 risultati attraversa un periodo tranquillo.`;
      }
    }

    const horizonMetrics = `<section style="grid-column:1/-1" aria-label="Affidabilità per orizzonte">
      <h3 style="margin:8px 0">Affidabilità per orizzonte</h3>
      <p class="small muted">Metriche cumulative v2 sul proxy radar/pioggia/fulmini territoriale, non sulla sola pioggia misurata a Giammoro. I campioni possono riferirsi allo stesso evento.</p>
      <div class="grid three">${[30, 60, 120].map(horizon => horizonCard(horizon, byHorizon[String(horizon)] || {})).join('')}</div>
      <p class="small muted">POD: quota degli eventi rilevata · Precisione: quota delle previsioni di evento confermata · FAR: quota delle previsioni di evento non confermata · CSI: TP / (TP + FP + FN).</p>
    </section>`;

    metricsEl.innerHTML = [
      horizonMetrics,
      metric('Campioni cumulativi v2', samples, {note: `${fmt(cumulative.no_event_samples || 0)} non-eventi`}),
      metric('Campioni evento v2', eventSamples, {note: `${fmt(rollingEvents)} nel rolling corrente`}),
      metric('TP v2', cumulative.true_positive, {note: 'evento previsto e osservato'}),
      metric('FP v2', cumulative.false_positive, {note: 'falso allarme'}),
      metric('FN v2', cumulative.false_negative, {note: 'evento mancato'}),
      metric('POD v2', cumulative.event_detection_percent, {unit: ' %', digits: 1, note: 'event detection / recall'}),
      metric('FAR v2', cumulative.false_alarm_ratio_percent, {unit: ' %', digits: 1, note: 'false alarm ratio'}),
      metric('CSI v2', cumulative.csi_percent, {unit: ' %', digits: 1, note: 'critical success index'}),
      metric('Balanced accuracy v2', cumulative.balanced_accuracy_percent, {unit: ' %', digits: 1}),
      metric('Precision v2', cumulative.precision_percent, {unit: ' %', digits: 1}),
      metric('Accuracy v2 cumulativa', cumulative.accuracy_percent, {unit: ' %', digits: 1, note: 'secondaria; include i non-eventi'}),
      metric('Verifiche rolling valutabili', rollingCoverage, {unit: ' %', digits: 1,
        note: coverageKnown ? `${fmt(rollingEvaluable)}/${fmt(rollingTotal)} valutabili · ${fmt(rollingTotal - rollingEvaluable)} non valutabili` : 'Copertura non disponibile'}),
      metric('Accuracy rolling', summary.accuracy_percent, {unit: ' %', digits: 1, note: 'ultimi 300 risultati; non usare da sola'}),
      metric('POD baseline v1', legacy.event_detection_percent, {unit: ' %', digits: 1, note: 'metrica precedente, non direttamente comparabile'}),
      metric('FN baseline v1', legacy.false_negative, {note: 'storico precedente al cambio semantico'})
    ].join('');

    // Export only the published cumulative v2 horizon metrics, without another fetch.
    const exportRow = document.createElement('div');
    exportRow.style.cssText = 'grid-column:1/-1;display:flex;flex-wrap:wrap;gap:8px';
    const fields = ['samples','event_samples','true_positive','false_positive','false_negative','event_detection_percent','precision_percent','false_alarm_ratio_percent','csi_percent'];
    const rows = [30,60,120].map(horizon => Object.fromEntries([['horizon_minutes',horizon], ...fields.map(key => [key,num(byHorizon[String(horizon)]?.[key])])]));
    for (const format of ['CSV','JSON']) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = 'Esporta metriche v2 · ' + format;
      button.addEventListener('click', () => {
        const keys = ['horizon_minutes', ...fields];
        const body = format === 'CSV' ? [keys.join(','), ...rows.map(row => keys.map(key => row[key] ?? '').join(','))].join('\r\n') : JSON.stringify({metric_version:'local-event-v2',scope:'cumulative_by_horizon',rows},null,2);
        const url = URL.createObjectURL(new Blob([body], {type:format === 'CSV' ? 'text/csv;charset=utf-8' : 'application/json'}));
        const link = document.createElement('a');
        link.href = url;
        link.download = 'meteogiammoro-verifica-v2.' + format.toLowerCase();
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      });
      exportRow.appendChild(button);
    }
    metricsEl.appendChild(exportRow);

    const confidenceEl = byId('verificationConfidence');
    if (confidenceEl) {
      confidenceEl.textContent = summary.retention_note || 'Metriche cumulative v2 conservate separatamente dal rolling window.';
    }
  }

  window.renderForecastDashboard = data => {
    previousRender(data);
    renderHistory(data);
  };
})();
