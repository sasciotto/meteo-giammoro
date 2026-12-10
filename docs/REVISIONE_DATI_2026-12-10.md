# Revisione tecnica METEO Giammoro — 10 dicembre 2026

## Obiettivo e perimetro

Riconciliare la nuvolosità stimata con gli echi radar reali e distinguere
osservazione, tracciamento, proiezione geometrica e probabilità di impatto.
Questa revisione NON modifica le soglie di precipitazione né inventa dati
satellitari o misure pluviometriche locali.

## Fotografia diagnostica verificata (10/12/2026, 16:12 CET)

- **Copertura del cielo:** ICON-2I 56%, DWD ICON 86%, ECMWF IFS 44%, GFS 32%.
  Mediana 50%, escursione 54 punti: disaccordo netto fra i modelli.
  Non è un'osservazione diretta del cielo di Giammoro.
- **Radar SRI:** tre celle significative, la più vicina a 20,4 km;
  eco debole SRI a 5,9 km, sotto la soglia di nucleo strutturato/tracciabile.
- **Tracking principale:** nucleo a 38,9 km, vettore WSW, due scansioni
  distanziate di 25 minuti, associazione degradada. Minima distanza
  geometrica proiettata 21,7 km: non dimostra pioggia in arrivo sul paese.
- **Pioggia locale:** segnale areale SRI fino a 3 km, pixel di Giammoro
  0 mm/h e SRT1 del pixel ~0,04 mm. Il rilevamento areale non equivale
  a osservazione del suolo nel punto di riferimento.
- **Fulmini:** DPC LTG non disponibile, MTG-LI nello snapshot era obsoleto.
  L'assenza del feed non dimostra assenza di attività elettrica.
- **Stazione MeteoGiammoro:** in test, esclusa correttamente dai calcoli.

## Problemi corretti nella PR #77

1. **Doppio motore nuvolosità**: il browser ricomputava un consenso
   indipendente e poteva mostrare una descrizione diversa dal JSON.
   Ora il backend è autoritativo, con fonte, mediana, dispersione e numero
   dei modelli validi nel tempo. La home esplicita "Stima modelli".
2. **Tracce non confermate**: due scansioni radar non bastano per un
   avvicinamento confermato. Associazioni degradate restano provvisorie
   anche quando un vettore punta verso l'area.
3. **Echi deboli occultati**: il dettaglio radar viene mostrato anche
   in presenza di indicatori sintetici; gli echi vicini non diventano
   per questo nuclei strutturati o previsioni di arrivo.
4. **Pioggia su Giammoro vs vicinanze**: distinta la stima di un pixel
   radar dal pluviometro puntuale e dalla presenza areale entro 1/3 km.
5. **Freschezza**: un tracciamento scaduto non può originare un nuovo
   messaggio di pioggia in arrivo nella home.
6. **Monitoraggio**: rapporto indipendente `diagnostics/weather_consistency.json`
   con controlli di concordanza e provenienza non bloccanti.

## Prossime priorità e condizioni per considerarle validate

### P0 — Dataset di verifica osservativa

- Analizzare falsi negativi per orizzonte 30/60/120 min e distinta
  classificazione presenza pioggia vs evento di impatto.
- Replay delle scansioni SRI archiviate con timestamp e prodotto
  comparabili; associare echi deboli, nuclei, passaggio entro 5/15 km.
- Tracciare il cambiamento delle performance con POD, FAR, CSI e campioni
  di eventi; non basarsi sulla sola accuracy dominata dalle assenze.

Al controllo del 10/12/2026 ore 16:33 CET, finestra mobile di 300 verifiche:
15 eventi verificati, 2 rilevati, 13 mancati; POD 13,3%, precisione 25%,
FAR 75%. Per 120 minuti: 0 eventi riconosciuti su 5. Campione ridotto:
non usare questi numeri per calibrare automaticamente le soglie.

### P1 — Verifica indipendente delle nubi

- Acquisire un prodotto geostazionario calibrato e georeferenziato,
  con copertura effettiva di Giammoro, timestamp e controlli qualità.
- Non scambiare CTT/CTTH, disponibilità del catalogo, infrarosso raw
  o un radar delle precipitazioni per una misura locale validata
  di cloud cover.
- Fino a validazione, tutti gli stati del cielo sono previsioni da modello.

### P1 — Traiettorie multicella e radar

- Valutare replay di più celle simultanee, occlusioni e fusioni;
  verificare associazione nei gap temporali >15 minuti.
- Esporre separatamente nuclei osservati, echi sotto soglia,
  traiettorie provvisorie e corridoi d'impatto attendibili.
- Evitare ETA se manca conferma del passaggio locale e continuità
  sufficiente della traiettoria.

### P2 — Qualità operativa e sito

- Distinguere acquisizione fallita, feed obsoleto e assenza reale di eventi.
- Rendere disponibili i report diagnostici e misurare drift della
  sensibilità del nowcast dopo ogni release.
- Eliminare progressivamente logiche duplicate in `index.html`,
  `home_polish_ui.js`, `home_forecast_v2.py` e `runtime_quality.py`
  solo attraverso refactoring coperti da test e senza alterare la
  pagina originale non richiesto.

## Policy semantica

- **Nubi = modello**, salvo verifica satellitare locale realmente valida.
- **SRI = eco precipitativo**, non nuvolosità in sé.
- **Eco debole = osservazione sotto soglia**, non nucleo tracciato.
- **Nucleo tracciabile = eco strutturato**, non sempre in avvicinamento.
- **Avvicinamento = vettore geometrico**, non arrivo sul punto.
- **Arrivo locale = traiettoria confermata e corridoio d'impatto plausibile.**
- **Allerta ufficiale = sola fonte istituzionale verificata.**
