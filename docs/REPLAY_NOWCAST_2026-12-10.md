# Replay storico del nowcasting — 10 dicembre 2026

## Obiettivo

Misurare la capacità di individuare segnali meteo locali significativi
a 30, 60 e 120 minuti **prima** di cambiare soglie, avvisi o priorità
del radar. Nessuna modifica viene fatta ai punteggi o all'operatività.

Script: \`nowcast_historical_replay.py\`.

Report pubblico, dopo la pubblicazione GitHub Pages:
\`diagnostics/nowcast_replay.json\`.

## Dati impiegati

- \`calibration_history.json\`: 5.000 verifiche archiviate, con
  \`predicted_event\` e \`predicted_watch\` registrati al momento della
  previsione; \`observed_event\` è disponibile soltanto dopo.
- \`trajectory_observations.json\`: cronologia dei centroidi radar
  principali, distinta dai raster radar originari e dai nuclei
  secondari. Fotografia iniziale: 404 osservazioni, 128 ID.
- \`verification.json\`: metriche cumulative distinte dal campione
  rolling di 5.000 verifiche.

### Evidenza diagnostica al 10/12/2026, 16:46 UTC

| Orizzonte | Segnale | POD | FAR | CSI |
| --- | --- | ---: | ---: | ---: |
| 30 min | operatività | 47,7% | 50,9% | 31,9% |
| 30 min | watch (esplorativo) | 98,2% | 86,1% | 13,9% |
| 60 min | operatività | 33,3% | 65,7% | 20,3% |
| 60 min | watch (esplorativo) | 98,2% | 86,1% | 13,9% |
| 120 min | operatività | 2,7% | 40,0% | 2,7% |
| 120 min | watch (esplorativo) | 3,6% | 63,6% | 3,4% |

Il watch non è una previsione di impatto: a 30 minuti recupererebbe
56 TP ma aggiungerebbe **621 FP**; a 60 minuti 72 TP e **605 FP**.
La differenza POD/FAR non è un motivo per promuoverlo ad allarme.

La definizione \`local-event-v2\` usa soprattutto un nucleo radar
significativo entro 15 km alla verifica. **Non significa pioggia
misurata al suolo sul punto di Giammoro.** Le verifiche si sovrappongono
temporalmente; 111 campioni positivi per orizzonte non sono 111
temporali indipendenti.

### Persistenza futura dei precursori

Nuovi snapshot di \`verification_engine_v2.py\` conservano
\`prediction.issuance_context\`: freschezza/prodotto del radar,
distanza del nucleo più vicino, eco SRI debole più vicino
solo se recente, qualità e numero dei frame.

\`nowcast_calibration.py\` persiste questi dati come \`issuance_context\`.
Viene inoltre annotata separatamente \`verification_radar_fresh\`
rilevata **solo alla verifica**: quest'ultima non può essere usata
come segnale di previsione.

Il replay valuta in modalità shadow segnali deboli entro 15 e 30 km
**solo dove esistono i precursori registrati all'emissione**.
Gli archivi precedenti rimangono senza questi campi: non riempirli
retroattivamente da \`radar_distance_km\` o dagli \`event_drivers\`,
che sono risultati ex-post.

Le soglie di maturità del confronto shadow sono almeno 30 positivi,
100 negativi e 10 positivi nella porzione cronologica più recente.
Si tratta comunque di confronto esplorativo, non di validazione
probabilistica o approvazione operativa.

### Continuità dei centroidi

Il replay raggruppa osservazioni per \`(product, track_id)\`, ordina
per timestamp ed espone salti geografici, intervalli lunghi e
velocità implicite superiori a 75/90 km/h. Un salto può indicare
un errore di associazione fra nuclei, non necessariamente il vero
moto del fenomeno.

La simulazione dei raster grezzi SRI resta **non eseguibile** con
i soli centroidi archiviati. Occorre salvare fotogrammi coerenti
con provenienza, orario di acquisizione, tempo di disponibilità e
copertura validata per farne un replay completo.

## Come leggere il rapporto

- \`historical_verification.horizons\`: confronto appaiato allarmi/watch,
  separazione temporale 70/30, falsi negativi per driver e cluster.
- \`weak_echo_shadow_15km/30km\`: confronto sperimentale sui nuovi
  campi all'emissione; finché non matura il campione, indicazione
  \`insufficient_issuance_features\`.
- \`radar_centroid_continuity\`: salti e lacune del track principale.
- \`cumulative_reference\`: solo riferimento aggregato ufficiale,
  **non sommare** ai 5.000 casi.
- \`automatic_threshold_changes: false\`: assenza di modifiche
  automatiche a ora, soglie, previsioni, rischi o allerte.

## Passo successivo: esperimento controllato

Quando il campione con \`issuance_context\` sarà sufficiente, confrontare
su stessi episodi e finestre temporali diverse la baseline con un
precursore basato sugli echi SRI, verificando POD, FAR, CSI e copertura
radar. Solo allora prendere in considerazione una modifica esplicita
della sensibilità nella fascia 0–60 minuti.

Per 120 minuti servono soprattutto precursori dinamici e meteorologici
con registrazione all'emissione; estendere automaticamente la regola
di prossimità \`<=15 km\` a due ore sposterebbe il problema sui falsi
allarmi, senza dimostrare la qualità della previsione.
