# Meteo Giammoro — Dashboard 2.1

Dashboard meteorologica pubblica e automatica per **Giammoro (Pace del Mela, ME)**, circa **38.2018 N, 15.31816 E**.

**Modello di analisi meteo creato da Salvatore Sciotto**

Dashboard pubblica: https://sasciotto.github.io/meteo-giammoro/

> Per riprendere lo sviluppo usare **[`PROJECT_CONTEXT.md`](PROJECT_CONTEXT.md)** come fonte operativa principale e più aggiornata. Questo README descrive l'architettura corrente a livello sintetico.

## Principi del progetto

- Il riferimento territoriale è sempre **Giammoro**.
- Le stazioni vicine sono solo supporto e validazione: mantengono identità geografica e rete originaria; non vengono rinominate come Giammoro e non vengono mediate per creare un falso dato locale.
- Un dato assente resta `null` / non disponibile: non viene inventato.
- Nel nowcasting 0–3 h le osservazioni hanno priorità sui modelli.
- Le allerte ufficiali prevalgono sull'interpretazione locale.
- Il progetto deve restare a **costo monetario zero**: GitHub Actions, GitHub Pages e fonti gratuite.
- La modalità **Meteo** deve restare semplice; **Analisi dettagliata** espone le informazioni tecniche.

## Stato della stazione MeteoGiammoro

La stazione primaria **MeteoGiammoro** è configurata come `test` ed esclusa dai calcoli: il feed osservativo con timestamp attendibile non è ancora validato. Questo stato non equivale a `online`.

Il rientro previsto è:

`maintenance` → `test` (visibile ma ancora esclusa) → `online` solo dopo validazione.

Non va riattivata automaticamente come fonte primaria.

## Pipeline attiva

```text
collector.py
  ↓
nowcast_v4.py
  ↓
home_forecast_v2.py
  ↓
runtime_quality.py
  ↓
verification_engine_v2.py
  ↓
site_prepare.py
  ↓
GitHub Pages artifact/deploy
  ↓
persistenza JSON su main
```

### Collector

`collector.py` acquisisce e normalizza:

- stazioni locali e di supporto;
- modelli deterministici;
- ensemble;
- radar e satellite DPC;
- allerte ufficiali;
- dati necessari alla prima valutazione territoriale.

Lo stato corrente è scritto in `data.json` con **schema 2.1**.

### Nowcasting 0–3 h

Entry point attivo: **`nowcast_v4.py`**.

La catena mantiene `nowcast_engine.py` e `nowcast_v2.py` come base/legacy. La v4 aggiunge e coordina:

- tracking multi-cella e multi-frame;
- separazione tra `tracked_cell` e `hazard_cell`;
- quality score del tracking (`good`, `degraded`, `suspect`, `unavailable`);
- rimozione di ETA/closest approach quando l'associazione temporale è sospetta;
- EUMETSAT MTG Lightning Imager;
- quality guard;
- trend di pressione modellistico;
- protezioni sui dati incoerenti, incluso il dew point.

Ordine di priorità indicativo nel nowcasting:

1. Radar-DPC;
2. fulminazioni EUMETSAT MTG-LI;
3. osservazioni/stazioni affidabili;
4. modelli sul punto come supporto.

### Previsione breve e 3–48 h

Entry point attivo: **`home_forecast_v2.py`**; `home_forecast.py` resta motore base.

La home usa ICON-2I come base oraria principale quando disponibile e mostra separatamente il consenso multi-modello 3–48 h tra:

- ItaliaMeteo / ARPAE ICON-2I;
- DWD ICON;
- ECMWF IFS;
- NOAA GFS.

Il consenso espone numero di modelli con precipitazione significativa, range, mediana e accordo/dispersione.

Se la previsione home fallisce temporaneamente, la v2 può riusare l'ultima previsione valida fino a **6 ore**, marcandola esplicitamente come **Dato precedente** e impostando il collector come `degraded`.

### Ensemble 2–7+ giorni

Sono collegati:

- ECMWF ENS;
- ICON EPS;
- GEFS.

Vanno letti come spread/incertezza, non come singola previsione deterministica.

## Fonti osservative

### Stazioni

Il collector usa il database live del Centro Meteorologico Siciliano come aggregatore e conserva la rete originaria. Le aree di supporto configurate includono:

- Pace del Mela / area Giammoro;
- Milazzo;
- San Filippo del Mela;
- Santa Lucia del Mela;
- Gualtieri Sicaminò (DRPC, Protezione Civile; quota riportata dalla fonte 175 m);
- Merì;
- Monforte San Giorgio;
- Barcellona Pozzo di Gotto;
- Messina;
- Venetico;
- San Pier Marina;
- San Pier Niceto.

### Traiettoria nuclei · prova interattiva

Nella sezione **Analisi**, accanto a Radar-DPC, è disponibile una **mappa geografica navigabile** dell'area di Giammoro e Golfo di Milazzo, con fotogrammi SRI Radar-DPC ufficiali realmente acquisiti, timeline fino a circa 60 minuti (se i dati sono disponibili), posizioni dei centri radar, provenienza, storico e traiettoria validata dal backend. Rimane lo schema geografico alternativo. Il pulsante **Prova simulazione** è soltanto didattico e disabilita l'overlay del radar reale. I fotogrammi provengono da GeoTIFF veri della nuova API REST; non vengono inventate immagini e gli archivi non sono salvati in Git. Specifica e limitazioni: [Traiettoria nuclei](docs/traettoria-nuclei.md).

### Radar e satellite DPC

Prodotti usati:

- `SRI` — intensità di pioggia;
- `VMI` — riflettività massima;
- `SRT1` — cumulata ultima ora;
- `CUM24` — cumulata 24 h;
- `TEMP` — temperatura interpolata rete termometrica;
- `IR_108` — satellite infrarosso.

Quando applicabile vengono calcolate statistiche locali in intorni di 5/15/30 km.

### Fulminazioni

Fonte automatica di riferimento:

**EUMETSAT MTG Lightning Imager L2 Lightning Flashes**, raccolta da un workflow indipendente e utilizzata dal nowcasting solo quando il granulo è recente, i timestamp sono validati e i conteggi sono coerenti. La fonte LTG/LAMPINET DPC legacy non è disponibile tramite REST v2 (404) e il suo layer WMS storico restituisce 400; per evitare ripetuti errori non viene interrogata per impostazione predefinita. Il controllo legacy può essere riabilitato esplicitamente con `METEO_ENABLE_LEGACY_LTG=1` se la fonte verrà ripristinata.

Il messaggio *nessun fulmine nel granulo disponibile* è mostrato soltanto quando il prodotto MTG-LI è realmente valido; in caso di granulo assente, scaduto o non verificato lo stato è **non disponibile**, non zero. Il satellite non certifica necessariamente fulmini con impatto al suolo.

Le credenziali sono fornite esclusivamente tramite GitHub Secrets:

- `EUMETSAT_CONSUMER_KEY`
- `EUMETSAT_CONSUMER_SECRET`

Non devono mai essere pubblicate nel frontend o nei file statici.

## Allerte ufficiali

Fonti:

- CFD/DRPC Sicilia — avviso regionale/PDF;
- Dipartimento Protezione Civile nazionale — bollettino di criticità/allerta per cross-validation.

Zona DPC di riferimento:

`Nord-Orientale, versante tirrenico e isole Eolie`

L'avviso regionale resta la fonte di dettaglio; il bollettino nazionale viene usato per validare automaticamente il livello quando possibile. Se la validazione non è sicura, il quality guard evita di presentare come certo un colore estratto euristicamente.

`config/overrides.json` va usato solo per override manuali temporanei e tracciabili, mai per lasciare un livello di allerta fisso.

## Frontend e deploy

File sorgente principali:

- `index.html`
- `forecast_dashboard.js`

La pagina pubblicata viene preparata da `site_prepare.py`, che attualmente corregge ancora alcuni elementi legacy del markup sorgente. In particolare:

- rimuove la vecchia card combinata OGGI E DOMANI;
- collega la home a `data.home_summary.current` quando disponibile;
- integra `forecast_dashboard.js` nel medesimo flusso dati;
- mantiene **un solo fetch di `data.json`** per ciclo frontend;
- gestisce il fallback “Previsione temporaneamente non disponibile” e il badge “Dato precedente”.

Una futura semplificazione deve rendere `index.html` già coerente con l'HTML finale e ridurre il ruolo correttivo di `site_prepare.py`.

## Audit radar e coerenza meteorologica (11 dicembre 2026)

La verifica automatica aggiunge controlli diagnostici di sola lettura:

- `radar_track_audit.py`: coppie storiche di centroidi associate sullo stesso prodotto e track, con scansioni datate (2–45 min), qualità **good per entrambe**, associazione corrente `matched`, velocità non superiore a 100 km/h. Un primo punto `good` non dimostra movimento. Le tendenze radiali sono osservazioni storiche, non ETA né previsione di impatto.
- `weather_consistency_audit.py`: separazione dei massimi entro 5 km dal pixel radar stimato su Giammoro; allerta non verificata; stazione primaria in test; controlli su nuvolosità e traiettoria.
- Report Pages: `diagnostics/radar_tracks.json`, `diagnostics/nowcast.json`, `diagnostics/nowcast_replay.json`, `diagnostics/weather_consistency.json`.
- Home: indicazione distinta di intensità radar stimata sul punto e massimo nel raggio di 5 km, fonte dell'allerta non verificata, e stazione primaria in verifica.
- Le verifiche `local-event-v2` sono proxy territoriali e finestre temporali sovrapposte: POD/FAR/CSI vanno mostrati con campioni e senza attribuire loro indipendenza meteorologica. Il replay è **descrittivo**, non autorizza cambi automatici di soglie.
- La fonte siciliana regionale può fallire per SSL: **non** disabilitare TLS, non attribuire verde per assenza del dato. Le allerte ufficiali vanno consultate alla fonte.
- Ripristino della stazione locale solo con feed autenticato, timestamp/freschezza e confronto osservativo validati, mai in base al solo stato dichiarato.

## Verifica ex-post

Entry point attivo: **`verification_engine_v2.py`**; `verification_engine.py` resta base.

Orizzonti:

- 30 min;
- 60 min;
- 120 min.

La v2 separa hazard locale e track radar e calcola metriche evento/non-evento:

- TP / TN / FP / FN;
- POD / event detection;
- precision;
- false alarm ratio;
- specificity;
- balanced accuracy;
- CSI.

`accuracy_percent` resta disponibile per compatibilità ma non deve essere usata come metrica principale quando i campioni sono dominati dai non-eventi.

### Nuova diagnostica degli episodi — 11 dicembre 2026

Il replay `diagnostics/nowcast_replay.json` include ora `historical_verification.horizons.*.error_clusters`: raggruppa separatamente falsi allarmi e fenomeni non intercettati in intervalli di verifica distanti al massimo 45 minuti. Sono contati campioni e cluster temporali, mantenendo distinti gli orizzonti 30/60/120 min. I cluster non sono temporali indipendenti né misure pluviometriche locali. Nessuna soglia, allerta o ETA viene modificata.

### Confronto SRI all'emissione per episodio (30/60 min)

Nel report `diagnostics/nowcast_replay.json`, `historical_verification.horizons.30/60.issuance_radar_by_episode` raggruppa hit, miss, falsi allarmi e assenza corretta in cluster temporali di 45 minuti. Considera soltanto scansioni SRI esplicitamente registrate **prima** della verifica (`source=issuance_only`, prodotto SRI, stato disponibile, età 0–35 minuti). Conta separatamente cluster con copertura valida, eco debole entro 15/30 km e eco entro 15 km con track `good` su almeno 3 frame.

Il report espone anche `eligible_issuance_rows`, `eligible_positive_rows`, `eligible_negative_rows` e `precursor_comparison_status`. Se manca una classe (evento / non-evento), il confronto dichiara esplicitamente la propria insufficienza, senza promuovere nuove regole operative.

Una traccia presente in qualsiasi emissione del cluster non dimostra preavviso all'inizio dell'episodio. I cluster e la loro copertura non rappresentano una verifica causale, una probabilità calibrata o una prova di superiorità di una soglia. Il confronto quantitativo di strategie resta confinato al `radar_shadow_30_60` sulle stesse righe e su split cronologico con embargo. Nessun aggiornamento automatico a soglie, ETA o allerte.

### Persistenza dei precursori e replay

`calibration_history_sync.py` aggiorna `calibration_history.json` dopo la verifica ex-post in ogni ciclo. Conserva fino a 5.000 righe valutabili, deduplicate per snapshot e orizzonte, senza alterare gli esiti e senza inventare metadati radar al momento dell'emissione. `issuance_context` viene registrato soltanto quando era già presente nello snapshot della previsione; osservazioni radar e driver alla verifica rimangono esiti **ex-post**, mai precursori. Il file viene ora incluso nella persistenza Git del ciclo principale prima del replay. In caso di conflitto Git, `calibration_history_persist.py` riconcilia indipendentemente lo storico remoto e quello locale tramite un worktree temporaneo, senza sovrascrivere campioni recenti; sono previsti test di idempotenza e provenienza.

Le verifiche precedenti senza contesto di emissione non possono essere sanate retroattivamente; la capacità di validazione crescerà soltanto raccogliendo nuovi eventi.

## Automazione e scheduling

Workflow principale: `.github/workflows/update-weather.yml`.

Trigger principali:

- `workflow_dispatch`;
- push sui file di codice/configurazione rilevanti;
- cron di backup: `7,22,37,52 * * * *`.

Una freshness guard può evitare cicli duplicati se `data.json` è molto recente.

Il deploy Pages avviene **prima** della persistenza JSON su `main`, così un eventuale conflitto Git non rende obsoleta la pagina pubblica. La persistenza usa fetch/rebase/retry fino a 3 tentativi.

Heartbeat: `.github/workflows/weather-heartbeat.yml`.

Il sistema è self-relaying:

1. dispatch di `update-weather.yml`;
2. attesa circa 15 minuti;
3. nuovo dispatch dell'heartbeat;
4. retry in caso di errori.

Il cron del workflow principale resta un backup opportunistico. `cron-job.org` e Render non sono parte dell'infrastruttura corrente.

## File principali

### Core

- `collector.py`
- `nowcast_engine.py` — base/legacy
- `nowcast_v2.py` — tracking base e logiche legacy
- `nowcast_v4.py` — entry point nowcast attivo
- `lightning_mtg_li.py` — collector indipendente MTG-LI con snapshot validato
- `quality_guard.py`
- `home_forecast.py` — motore base
- `home_forecast_v2.py` — entry point home attivo
- `runtime_quality.py`
- `verification_engine.py` — base
- `verification_engine_v2.py` — entry point verifica attivo
- `site_prepare.py`

### Stato persistente

- `data.json`
- `history.json`
- `verification.json`
- `events.json`

### Configurazione

- `config/stations.json`
- `config/overrides.json`

### CI/CD

- `.github/workflows/update-weather.yml`
- `.github/workflows/weather-heartbeat.yml`

## Esecuzione locale e test

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
```

Per le modifiche al progetto, `python -m pytest -q` deve essere eseguito prima di considerare valida la modifica.

## Debito tecnico / priorità correnti

Le priorità operative sono mantenute in `PROJECT_CONTEXT.md`. In sintesi:

1. eliminare i testi LTG/LAMPINET legacy residui in `nowcast_v2.py`;
2. valorizzare POD/FAR/CSI/balanced accuracy/event samples nella UI tecnica;
3. rifinire il fallback stale quando attraversa ore o cambio data;
4. ridurre il debito frontend e la necessità di patch in `site_prepare.py`;
5. irrobustire il parser dell'allerta regionale con fixture PDF reali;
6. raccogliere eventi reali sufficienti per validare ETA, traiettoria e metriche evento;
7. validare MeteoGiammoro in modalità `test` prima di qualunque rientro `online`.

## Sicurezza e limiti

La dashboard ha finalità informative. Per allerte e comportamenti di protezione civile fanno fede esclusivamente le autorità competenti.

Le fonti real-time possono avere ritardi, manutenzioni o anomalie: il sistema conserva stato/età del dato e deve preferire l'assenza del dato a una stima non dichiarata.
