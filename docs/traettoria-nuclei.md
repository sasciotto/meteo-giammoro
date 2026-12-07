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

## Mappa geografica e fotogrammi radar (fase sperimentale)

Oltre allo schema SVG è disponibile una mappa interattiva Leaflet/OpenStreetMap con posizione di Giammoro, centri radar, eventuale percorso storico e tratteggio del moto stimato. **È una mappa geografica**, non una previsione automatica d'impatto.

La timeline radar riproduce solo i fotogrammi realmente scaricati dalla **nuova API REST Radar-DPC v2** (non dal vecchio WMS): per ogni slot SRI viene controllato il percorso file e il timestamp UTC restituito dalla fonte, viene aperto il GeoTIFF e si crea un PNG trasparente **georiferito** nella stessa impronta EPSG:4326. I PNG e il manifest `radar_frames/frames.json` sono creati unicamente durante il deploy Pages e **non vengono persistiti nel repository**. Massimo 7 fotogrammi ogni 10 minuti (~60 minuti), compatibilmente con rete, copertura e tempo massimo dedicato all'acquisizione. Se una delle osservazioni manca, resta una lacuna, non interpolata.

- **Mappa**: sfondo OpenStreetMap con immagini SRI della Protezione Civile (stima dell'intensità al suolo, mm/h), legenda esplicita, coordinate e timestamp. La trasparenza non è dichiarazione di assenza di pioggia.
- **Controlli**: Riproduci/Pausa, cursore fotogramma, attivazione/disattivazione layer radar e link ufficiale. I movimenti di mappa e lo zoom sono interattivi, con scorrimento rotella disabilitato per non interrompere lo scroll della pagina.
- **Due tempi distinti**: i centri dei nuclei e lo storico del tracking sono misure separate dall'immagine SRI. Un fotogramma storico non deve mostrare come contemporanei centri comparsi solo dopo: il disegno dei centri viene filtrato per timestamp. Una proiezione tratteggiata è espressamente condizionale e non rappresenta pioggia futura.
- **Simulazione**: disattiva automaticamente le immagini reali, così i nuclei inventati non vengono sovrapposti a osservazioni vere.
- **Freschezza**: se l'archivio non è recente viene indicato come storico. Con mappa o radar non disponibili, restano lo schema SVG, gli indicatori di data-quality e il link originale. Nessun fallback inventa un'immagine.
- **Licenza**: dati e immagini derivate Radar-DPC © Dipartimento della Protezione Civile, **CC BY-SA 4.0**, con attribuzione e collegamento alla licenza. Sfondo © OpenStreetMap contributors.
- La sequenza radar non è una serie di centroidi interpolati e non viene usata dal backend per migliorare artificialmente confidenza o ETA.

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
