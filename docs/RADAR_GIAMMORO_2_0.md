# Radar Giammoro 2.0 — interfaccia integrata

## Scopo

Un solo radar web per l'utente: mappa Leaflet/OpenStreetMap, visualizzazione
SRI osservata, satellite MTG, fulminazioni MTG-LI e contesto vento/stazioni.
Il nuovo livello \`radar_experience_ui.js\` **non** calcola, modifica o
inventa fenomeni, nuclei, traiettorie o allerte: usa i moduli esistenti.

## Schermata iniziale Radar Meteo Integrato

- **Mappa centrale**: raggio iniziale 30 km intorno a Giammoro, zoom manuale
  e pulsante di estensione a 105 km. La selezione del raggio modifica
  unicamente la mappa, non la definizione degli eventi o delle allerte.
- **Pioggia**: fotogrammi radar SRI e marcatori di nuclei/echi
  solo quando gli orari delle due sorgenti sono compatibili.
- **Nuvole**: immagini MTG IR10,5 con orari verificati se disponibili.
  Nessuna stima di temperatura o copertura nuvolosa locale derivata
  automaticamente dall'immagine.
- **Fulmini**: conteggio MTG-LI entro 30 km, senza inventare coordinate
  dei singoli flash e senza replay storico se non acquisito.
- **Altri livelli**: vento territoriale, numero delle stazioni,
  centri radar, Cloud Type e GeoColour. Per i WMS con orario non
  verificato è prevista una dicitura esplicita, senza attribuzione di
  un momento fittizio all'immagine.
- **Cronologia unica**: play/pausa e selezione di fotogrammi osservati.
  Il confronto fra SRI e IR resta disponibile soltanto quando il loro
  timestamp è compatibile. Le proiezioni future sono esperimenti
  separati dagli istanti osservati.
- **Sintesi in italiano**: localizzazione del nucleo, posizione,
  moto confermato/provvisorio, possibile passaggio e datazione.
  Un avvicinamento geometrico NON equivale all'arrivo di pioggia.
- **Approfondimenti**: diagnostica del tracking, fonti, stazioni,
  replay centroidi, simulazioni e proiezioni. Sono conservati,
  ma non appesantiscono la prima lettura.
- **Simboli chiari**: area SRI colorata, eco debole con cerchio
  arancione tratteggiato, moto validato blu e proiezione tratteggiata
  non osservata.

## Sicurezza e limiti

- Quando non sono disponibili dati recenti, la situazione resta
  **non verificabile**: trasparenza non significa cielo asciutto.
- I radar SRI rappresentano echi precipitativi; il satellite MTG
  rappresenta nuvole o segnali radiometrici, non precipita necessariamente.
- Il movimento di un nucleo è assegnato solo a un track con
  associazione attendibile, cronologia coerente e almeno 3 scansioni.
  Nessuna velocità o ETA è assegnata agli echi deboli.
- I fulmini MTG-LI disponibili sono conteggi areali, non coordinate
  dei singoli flash.
- Stazioni senza coordinate validate non vengono collocate sulla mappa.
- La modalità didattica rimane esplicitamente separata dai dati reali.
- Interfaccia responsiva, supporto tema chiaro/scuro, tastiera,
  focus visibile, etichette descrittive dei controlli, e preferenza
  \`prefers-reduced-motion\`.

## Architettura e verifiche

Il livello grafico entra in \`site_prepare.py\` **dopo** i moduli radar
e archivio storico. Riutilizza gli stessi ID DOM per non duplicare
la rete, i dati, il rendering Leaflet o il collector.

\`trajectory_map_ui.js\` espone soltanto due azioni di presentazione:

- \`window.setTrajectoryMapFocus('rain'|'clouds'|'lightning')\`;
- \`window.setTrajectoryMapExtent(30|105)\`.

La suite aggiunge controlli con browser reale a 1440, 390 e 320 px,
interazioni fra livelli, zoom, cronologia, fonti, approfondimenti,
modalità demo e tema scuro. Le soglie operative restano immutate.
