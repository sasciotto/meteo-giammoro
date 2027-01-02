(() => {
  'use strict';

  const CHECK_INTERVAL_MS = 60_000;
  // GitHub Pages can fail to deploy even while data.json is saved on main.
  // Read-only public fallback: never alter forecasts or treat missing data as zero.
  const REPOSITORY_DATA_URL =
    'https://raw.githubusercontent.com/sasciotto/meteo-giammoro/main/data.json';
  const PAGES_STALE_AFTER_MS = 25 * 60_000;
  const REPOSITORY_RECHECK_MS = 5 * 60_000;
  let lastRepositoryCheck = 0;
  const STATE_KEY = 'meteo-giammoro:auto-refresh-state';
  let knownSeismicStamp = null;
  let checking = false;
  let checkingSeismic = false;

  function dataStamp(data) {
    return data?.meta?.last_check_iso || data?.meta?.generated_at || null;
  }

  function seismicStamp(data) {
    const events = Array.isArray(data?.regional) ? data.regional : [];
    return events.map(event => [
      event?.event_id || '',
      event?.time_utc || event?.time_local || '',
      event?.magnitude ?? '',
      event?.latitude ?? '',
      event?.longitude ?? '',
      event?.depth_km ?? '',
    ].join(':')).join('|');
  }

  function currentViewState() {
    const mode = document.body.classList.contains('mode-maritime')
      ? 'maritime'
      : document.body.classList.contains('mode-events')
      ? 'events'
      : document.body.classList.contains('mode-radar')
        ? 'radar'
        : document.body.classList.contains('mode-solar')
          ? 'solar'
          : document.body.classList.contains('mode-tools')
            ? 'tools'
            : document.body.classList.contains('mode-expert')
              ? 'expert'
              : 'home';
    const radarSource = document.querySelector('.radar-source-tab.active')?.dataset.radarSource || null;
    return {
      mode,
      radarSource,
      scrollY: Math.max(0, Math.round(window.scrollY || 0)),
    };
  }

  function saveViewState() {
    try {
      sessionStorage.setItem(STATE_KEY, JSON.stringify(currentViewState()));
    } catch (_) {}
  }

  function readViewState() {
    try {
      const raw = sessionStorage.getItem(STATE_KEY);
      if (!raw) return null;
      sessionStorage.removeItem(STATE_KEY);
      return JSON.parse(raw);
    } catch (_) {
      return null;
    }
  }

  function restoreViewState() {
    const state = readViewState();
    if (!state) return;

    if (state.mode === 'maritime') {
      document.getElementById('maritimeBtn')?.click();
    } else if (state.mode === 'tools') {
      document.getElementById('toolsBtn')?.click();
    } else if (state.mode === 'events') {
      document.getElementById('eventsBtn')?.click();
    } else if (state.mode === 'radar') {
      document.getElementById('radarBtn')?.click();
      if (state.radarSource) {
        document.querySelector(`[data-radar-source="${CSS.escape(state.radarSource)}"]`)?.click();
      }
    } else if (state.mode === 'solar') {
      document.getElementById('solarBtn')?.click();
    } else if (state.mode === 'expert') {
      document.getElementById('expertBtn')?.click();
    } else {
      document.getElementById('homeBtn')?.click();
    }

    if (Number.isFinite(state.scrollY) && state.scrollY > 0) {
      requestAnimationFrame(() => window.scrollTo({top: state.scrollY, behavior: 'auto'}));
    }
  }

  function reloadWithFreshUrl() {
    saveViewState();
    const url = new URL(window.location.href);
    url.searchParams.set('_refresh', Date.now().toString());
    window.location.replace(url.toString());
  }

  function validStamp(stamp) {
    const value = Date.parse(stamp || '');
    return Number.isFinite(value) && value <= Date.now() + 60000 ? value : NaN;
  }

  async function fetchJson(url, options) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch(url, {...options, signal: controller.signal});
      return {ok: response.ok, json: response.ok ? await response.json() : null};
    } finally { clearTimeout(timer); }
  }

  function isNewer(stamp) {
    const next = validStamp(stamp);
    const current = validStamp(window.meteoRenderedStamp);
    return Number.isFinite(next) && (!Number.isFinite(current) || next > current);
  }

  function showDataSource(repositoryFallback) {
    let note = document.getElementById('meteoRepositoryDataNote');
    if (!note) {
      note = document.createElement('div');
      note.id = 'meteoRepositoryDataNote';
      note.className = 'small muted';
      const target = document.querySelector('.hero-meta');
      if (!target) return;
      target.appendChild(note);
    }
    note.hidden = !repositoryFallback;
    note.textContent = repositoryFallback
      ? 'Dati dal repository GitHub · pubblicazione Pages in ritardo'
      : '';
  }

  async function applyNewer(data, repositoryFallback, initial) {
    if (!isNewer(dataStamp(data))) return false;
    if (typeof window.applyMeteoData === 'function') {
      await window.applyMeteoData(data);
      if (!window.meteoRenderedStamp || window.meteoRenderedStamp !== dataStamp(data)) {
        return false;
      }
      showDataSource(repositoryFallback);
      return true;
    }
    if (!initial && !repositoryFallback) reloadWithFreshUrl();
    return false;
  }

  async function checkForUpdate(initial = false) {
    if (checking || document.hidden) return;
    checking = true;
    const now = Date.now();
    let pagesTimestamp = NaN;
    try {
      // Cheap, cache-independent version check: only fetch 280+ KB of data if
      // the site is newer than the rendered dataset. Older deploys without a
      // manifest transparently fall back to the original full-data polling.
      let shouldFetchData = true;
      try {
        const stampResponse = await fetchJson(`status.json?_=${now}`, {
          cache: 'no-store',
        });
        if (stampResponse.ok) {
          const status = stampResponse.json;
          if (status?.schema_version === '1.0' &&
              status?.meteo_schema === '2.1') {
            pagesTimestamp = validStamp(status.meteo_stamp);
            const rendered = validStamp(window.meteoRenderedStamp);
            if (Number.isFinite(pagesTimestamp) && Number.isFinite(rendered) &&
                pagesTimestamp <= rendered) {
              shouldFetchData = false;
              if (pagesTimestamp >= rendered) showDataSource(false);
            }
          }
        }
      } catch (_) {
        // The small manifest is optional during a rolling Pages deployment.
      }
      if (shouldFetchData) {
        const response = await fetchJson(`data.json?_=${now}`, {
          cache: 'no-store',
          headers: {'Cache-Control': 'no-cache'},
        });
        if (response.ok) {
          const data = response.json;
          pagesTimestamp = validStamp(dataStamp(data));
          await applyNewer(data, false, initial);
          if (Number.isFinite(pagesTimestamp) &&
              pagesTimestamp >= validStamp(window.meteoRenderedStamp)) {
            showDataSource(false);
          }
        }
      }
    } catch (_) {
      // A broken Pages response should not prevent the independent fallback.
    }
    try {
      const renderedAge = now - validStamp(window.meteoRenderedStamp);
      const pagesAge = now - pagesTimestamp;
      const pagesStale = !Number.isFinite(pagesTimestamp) ||
        pagesAge > PAGES_STALE_AFTER_MS;
      const renderedStale = !Number.isFinite(renderedAge) ||
        renderedAge > PAGES_STALE_AFTER_MS;
      if ((pagesStale || renderedStale) &&
          now - lastRepositoryCheck >= REPOSITORY_RECHECK_MS) {
        lastRepositoryCheck = now;
        const response = await fetchJson(`${REPOSITORY_DATA_URL}?_=${now}`, {
          cache: 'no-store',
        });
        if (response.ok) {
          const data = response.json;
          // Raw GitHub is a backup read of public data, never an alert feed.
          // Render only a newer, structurally valid METEO dataset.
          if (data?.meta?.schema_version === '2.1' &&
              data?.territory?.metrics && data?.stations &&
              Array.isArray(data.stations)) {
            await applyNewer(data, true, initial);
          }
        }
      }
    } catch (_) {
      // If GitHub Raw also fails, preserve the current screen and stale warning.
    } finally {
      checking = false;
    }
  }

  async function checkSeismicUpdate(initial = false) {
    if (checkingSeismic || document.hidden || !document.body.classList.contains('mode-events')) return;
    checkingSeismic = true;
    try {
      const response = await fetchJson(`seismic_events.json?_=${Date.now()}`, {
        cache: 'no-store',
        headers: {'Cache-Control': 'no-cache'},
      });
      if (!response.ok) return;
      const data = response.json;
      const stamp = seismicStamp(data);

      if (initial || knownSeismicStamp == null) {
        knownSeismicStamp = stamp;
        return;
      }

      if (stamp !== knownSeismicStamp) {
        knownSeismicStamp = stamp;
        reloadWithFreshUrl();
      }
    } catch (_) {
      // Il monitor sismico è best-effort e non deve interferire con il meteo.
    } finally {
      checkingSeismic = false;
    }
  }

  window.addEventListener('load', () => {
    restoreViewState();
    checkForUpdate(true);
    checkSeismicUpdate(true);
    window.setInterval(() => {
      checkForUpdate(false);
      checkSeismicUpdate(false);
    }, CHECK_INTERVAL_MS);
  });

  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) {
      checkForUpdate(false);
      checkSeismicUpdate(false);
    }
  });
})();
