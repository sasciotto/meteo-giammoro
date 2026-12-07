# Traiettoria nuclei · prototipo interattivo

**Stato:** prova sperimentale in **Analisi → Radar-DPC → Traiettoria nuclei**.
La home, l'Osservatorio Marittimo, il radar ufficiale e il nowcast restano invariati.

## Scopo

Rispondere, senza confondere misure e previsioni, a:
- **Dove si trova?** Coordinate del centro del nucleo radar, con punto di riferimento Giammoro e cerchi concentrici di distanza.
- **Da quale direzione arriva?** Posizione osservata rispetto a Giammoro, in settori cardinali.
- **Dove si sta muovendo?** Freccia indicativa del movimento solo se il backend ha associato almeno due centri con intervallo coerente, qualità buona e movimento validato.
- **Si avvicina o si allontana da Giammoro?** Tendenza radiale esplicita basata sul segno della velocità di avvicinamento, senza confonderla con la direzione geografica (es. "verso ESE" non equivale a "verso Giammoro").
- **Ci interesserà?** Eventuale *ETA di ingresso entro 5 km dal centro* calcolata dal backend, mai promessa di precipitazione reale sulla località; altre traiettorie possono sfiorare o non avvicinarsi.
- **Si rafforza?** Solo variazione *indicativa del picco radar*, non prova di intensificazione dinamica del temporale.

## Origine dei dati

Il pannello riusa **solo** `data.json → nowcast_tracking` già prodotto da `nowcast_v4.py` / `nowcast_v2.py`, comprendente `candidates`, `tracked_cell`, `track_history`, `association`, `track_quality`, `motion`, `timestamp`. Il tracciamento del centro è computato sui prodotti Radar-DPC, non sulle immagini del radar ufficiale.

L'interfaccia genera uno **schema geografico relativo** con coordinate reali per le posizioni dei centri. Non include contorni delle precipitazioni, sfondo cartografico, animazione dei raster, fulmini o geometrie di impatto. Il link «Radar ufficiale» apre il prodotto di riferimento separato.

## Regole conservatrici

1. Il dataset e il timestamp radar devono avere **≤35 minuti** e non essere nel futuro oltre 5 minuti.
2. Una freccia non appare finché il backend non indica `status: tracked`, `association.status: matched`, `track_quality.status: good`, `direction_deg`, `speed_kmh`, almeno due punti dello stesso `track_id` e un ultimo intervallo fra **2 e 45 minuti**.
3. Per nuove celle, associazioni sospette, dati assenti o scaduti compare solo la posizione e la spiegazione «movimento non verificabile». Non si interpolano osservazioni mancanti.
4. La freccia tratteggiata proietta fino a +30 minuti a velocità costante: **illustrazione condizionale**, non previsione di una cella reale o di impatto. Non esiste un cono di probabilità calibrato in questa versione.
5. Le **intensità** sono picchi SRI mm/h o VMI dBZ del radar; le variazioni sono "segnale in aumento / stabile / diminuzione (indicativo)", calcolate solo sui punti omogenei disponibili.
6. L'ETA è mostrata esclusivamente quando proviene dal backend, è ≤180 min, e `motion.approaching === true`. È un potenziale ingresso entro **5 km** dal punto Giammoro; non indica pioggia nella località.
7. Le celle secondarie vengono visualizzate e selezionate, **senza attribuire loro** velocità, direzione o cronologia della cella tracciata.
8. Il pulsante **Prova simulazione** usa tre centri inventati e valori test, con banner chiarissimo «SIMULAZIONE DIDATTICA · DATI INVENTATI ... NON È UN EVENTO REALE». I dati fittizi esistono solo nel browser, non vengono registrati né passati ai processi del nowcast o al feed pubblico.

## Interazioni e accessibilità

- Clic o Invio/Spazio sui marker dei nuclei per selezione; pulsanti testuali disponibili anche per tastiera.
- Timeline con punti del **solo track già osservato**; comandi Precedente / Successiva e cursore, disabilitati con meno di due osservazioni. La proiezione sparisce quando è selezionato un momento passato.
- Layout responsive chiaro/scuro, funzionamento offline e nessuna nuova chiave, servizio o libreria.
- Indicatori e legenda sono espliciti, senza semafori che potrebbero essere confusi con allerte ufficiali.

## Evoluzioni successive, non incluse nell'MVP

1. Archiviare **solo centroidi radar già prodotti dal backend** per fino a 90 minuti, senza retrodatarli, così da vedere il movimento anche quando il track_id cambia.
2. Implementare una sequenza delle **immagini radar effettive** solo quando esiste una fonte pubblica autorizzata, con timestamp di ogni fotogramma e caching.
3. Stimare margini di errore di traiettoria e intensità su dati storici prima di introdurre coni o percentuali di probabilità.
4. Eseguire validazione ex-post della minima distanza rispetto a Giammoro e confrontarla con pluviometri locali, separando sempre assenza di misura da assenza di pioggia.

Lo strumento è puramente informativo e non sostituisce le allerte ufficiali.
