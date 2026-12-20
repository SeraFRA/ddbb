# Preregistrazione PACK/UNPACK — "una sorta di zip sul file binario per trasportarla altrove, fatto da noi"

*20 dicembre 2026, 17:37 in Italia (16:37 UTC). Scritta PRIMA del codice:
il commit che introduce questo file e' la sua data certa. Le decisioni
dell'umano qui sotto non si cambiano dopo aver visto i numeri; le scelte
dell'AI dove l'umano ha lasciato il campo aperto sono marcate [AI] e
restano discutibili in review. Se una previsione si rivelera' sbagliata,
si aggiungera' una riga datata in fondo invece di riscrivere la storia.*

## 1. La metafora e la sua meccanica

**Metafora (dell'umano):** «una sorta di zip sul file binario per
trasportarla altrove, fatto da noi» — un archivio portabile e verificabile
della memoria ddbb. Nome di lavoro: **pack/unpack**.

**Meccanica (nel mondo reale):** non e' uno zip. Uno zip e' compressione
byte-level piu' un indice; qui le dipendenze sono zero oltre la stdlib, e
la «compattazione» che serve e' quella che il motore sa gia' fare:
`motore_compatta` butta le voci morte e ordina l'arena per chiave. La
tecnica vera e' il **formato deterministico con catena di integrita'**:
stesso contenuto -> stessi byte -> stesso hash, e un manifesto che si
verifica da solo prima di fidarsi di un byte. E' il pattern di un
**content-addressed snapshot** (come il manifest di un obraz OCI o di un
restic repo): il file si verifica da solo, senza fidarsi del trasporto.

**Cosa NON e'** (obitorio, decision 1 dell'umano): un compressore
scritto a mano. Niente zlib/deflate (zero dipendenze oltre la stdlib), e
un deflate scritto a mano sarebbe ~500 righe di codice crittografico-like
non verificabile a occhio per un guadagno che il workload non chiede: il
collo di bottiglia e' il turno del modello e l'`fsync`, non i byte su
disco (gia' dichiarato in `docs/storage.md`, «No compression, no LZ4»).
**Obitorio: COMPRESSORE BYTE-LEVEL — escluso perche' le dipendenze sono
zero oltre la stdlib e il workload non paga i byte; la compattazione e'
quella del motore (`motore_compatta`: solo voci vive).** Se si vuole
misurare quanto spam c'e' nell'arena e dichiararlo, lo fara' il gate
[PACK] stampando byte arena / byte payload.

## 2. Le decisioni prese dall'umano (preregistrate, non si cambiano)

1. **Nessuna compressione byte-level nella prima versione.** La
   «compattazione» e' `motore_compatta` (solo voci vive). Il compressore
   scritto a mano resta nell'obitorio col motivo scritto (sopra).
2. **Formato nuovo, deterministico**: stesso input -> stessi byte ->
   stesso hash (nessun timestamp da muro, ordine delle chiavi stabile).
   Manifesto con: versione del formato, versione del motore, tick,
   numero di chiavi vive, sha256 del payload.
3. **Due verbi nuovi sul filo, IN INGLESE** (il filo parla inglese dalla
   0.2): `pack` e `unpack`. I nomi sul filo vivono in `filo.h`
   (`FILO_V_*`) e il prodotto li usa da li'; i banchi in `prove/` restano
   a letterali. Aggiornare `catalogo.c` (CATALOGO), `docs/verbs.md`,
   `docs/wire.md` (tabella di migrazione), `python/ddbb/filo.py`
   (rigenerato da `strumenti/genera-filo.py`).
4. **pack lavora sul db APERTO dal proprietario** (il motore impacchetta
   la propria memoria) e scrive un file nuovo; **unpack crea un file
   nuovo e RIFIUTA se la destinazione esiste gia' o e' posseduta**
   (un solo padrone [I11]).
5. **Dichiarazioni obbligatorie**: il calore non viaggia (RAM only,
   riparti freddo); il tick VIAGGIA col file come in PDB2 e all'unpack
   vale il massimo fra tick richiesto e tick del file; l'archivio e' un
   DERIVATO, mai una seconda fonte di verita'; privacy: un archivio puo'
   contenere credenziali, documentarlo.
6. **Il loader deve leggere SIA il snapshot PDB2 esistente SIA il nuovo
   archivio** (formato su disco = contratto).

## 3. Le scelte dell'AI dove il campo era aperto [AI]

- **Estensione e magia: `.ddbp`, magia `DDBP`.** [AI] Coerente col
  nome di lavoro; la magia si dichiara col file come PDB1/PDB2 si
  dichiarano con la loro.
- **Layout del manifesto: 100 byte fissi**, tutti i campi u32 in
  little-endian ESPLICITO (byte per byte, non memcpy nativo — il
  determinismo non deve dipendere dalla piattaforma):
  `|0..4 magia DDBP|4..8 versione formato u32 (=1)|8..24 versione motore
  (16 byte ASCII zero-padded, es. "0.3.0")|24..28 tick u32|28..32 chiavi
  vive dichiarate u32|32..36 byte payload u32|36..68 sha256 del payload|
  68..100 sigillo: sha256 dei primi 68 byte|`, poi il payload.
- **Il sigillo del manifesto [AI]:** lo sha256 copre il payload
  (decision 2), ma i campi del manifesto resterebbero manipolabili in
  silenzio (un tick flippato non si vedrebbe). Perche' l'archivio sia
  «verificabile» davvero, gli ultimi 32 byte sono lo sha256 dei primi 68:
  qualunque byte flippato — nel manifesto O nel payload — romppe la
  catena e il loader/unpack rifiutano. Non cambia la decision 2 (tutti i
  campi richiesti ci sono), la rende verificabile.
- **Il payload sono i record PDB2 verbatim, in ordine canonico di
  chiave** [AI]: dopo `motore_compatta` l'arena e' solo vive + ordinata,
  quindi payload = byte dell'arena. Il loader riusa il ciclo di
  validazione PDB2 (CRC per record, prefisso sicuro) senza una riga di
  logica nuova: il formato nuovo e' un involucro verificabile attorno al
  formato vecchio, non un secondo parser.
- **unpack scrive un file PDB2 nativo** [AI], non una copia
  dell'archivio: l'archivio e' trasporto, il db spacchettato e' un
  cittadino di prima classe che anche una binary vecchia (che legge PDB2
  ma non DDBP) sa aprire. Scrive solo i record validi al tick efficace
  (stesso filtro del loader), col tick = max(richiesto, file) nell'header
  PDB2. Il loader (decision 6) legge comunque DDBP direttamente: si puo'
  aprire un archivio come db senza spacchettarlo.
- **pack sovrascrive atomicamente** [AI] (tmp + fsync + rename, il
  pattern [I12] di `salva`): l'archivio e' un derivato, come lo snapshot;
  la refusal se la destinazione esiste vale solo per unpack (decision 4,
  che la nomina solo li'). **Guard in piu' [AI]:** pack rifiuta se la
  destinazione canonica e' il file del db aperto (un archivio non
  sovrascrive la fonte che lo contiene).
- **Il tick richiesto dall'unpack e' il tick corrente del motore del
  server** [AI] (l'orologio e' del chiamante [I8]: il chiamante del
  motore e' il layer MCP). Nell'API C `motore_unpack(archivio, dest,
  adesso, ...)` il parametro e' esplicito, cosi' i gate lo fissano.
- **La versione del motore nel manifesto** vive in `motore.h`
  (`MOTORE_VERSIONE "0.3.0"`) e la CI la confronta con `VERSION`
  (estensione del gate esistente, non un numero scritto a mano senza
  gate).
- ** Ownership all'unpack [AI]:** il layer MCP trattiene il lucchetto OS
  di `<dest>.lock` (senza registrarne la proprieta') per tutta la
  creazione, e controlla il registro in-process: la finestra fra
  controllo e creazione si chiude per ogni processo che rispetta il
  contratto [I11]. Finestra residua dichiarata: uno scrittore che non
  prende il lucchetto (un `cp`) resta fuori contratto, come in [I11].
- **Il client Python non cambia** [AI] se non per `filo.py` rigenerato:
  il client e' generico (`call pack name=...` funziona senza metodi
  nuovi). Nulla di decorativo.

## 4. Invarianti (prima del codice)

- **[PA1] Determinismo:** stesso contenuto logico -> stessi byte
  dell'archivio -> stesso sha256. Nessun timestamp da muro, ordine
  canonico (memcmp sulle chiavi, poi lunghezza — il comparatore della
  compattazione), campi u32 little-endian espliciti.
- **[PA2] Solo vive:** il payload contiene solo voci vive al tick di
  pack (la compattazione del motore), mai tombstone ne' spazzatura.
- **[PA3] Catena di integrita':** magia + versione formato + sigillo
  (sha256 del manifesto) + sha256 del payload + conteggi coerenti.
  Qualunque manomissione di un byte ovunque rifiutata da loader e unpack.
- **[PA4] Un solo padrone [I11]:** unpack rifiuta destinazione esistente
  o posseduta; pack rifiuta di sovrascrivere il db aperto.
- **[PA5] Il tick viaggia e non torna indietro [I13]:** manifesto e
  header PDB2 spacchettato portano il tick; all'unpack vale il massimo
  fra tick richiesto e tick del file.
- **[PA6] Il calore non viaggia [I14]:** l'archivio non porta tocchi ne'
  ultimo tocco; chi riapre riparte freddo (come ogni riavvio).
- **[PA7] L'archivio e' un derivato:** mai una seconda fonte di verita';
  il db aperto resta quello che comanda, il WAL non si tocca (pack non
  e' un save: niente taglio del WAL [W5]).
- **[PA8] Loader a due formati [I10 esteso]:** `motore_apri_da` legge
  PDB1, PDB2 e DDBP; il formato su disco resta un contratto che si
  cambia solo leggendo entrambe le versioni.
- **[PA9] Privacy dichiarata:** un archivio contiene i VALORI, credenziali
  comprese (chiavi `secrets/...`): va trattato come il db, documentato in
  docs e nel catalogo del verbo.

## 5. Ipotesi con falsificazioni e soglie numerate (i gate [PACK])

Ogni ipotesi ha il suo gate in `prove/demo_motore.c` (motore) e
`prove/demo_mcp.c` (filo), EXIT != 0 se salta, e va visto ROSSO su un
mutante fuori dall'albero prima di dichiararlo verde.

- **H1 (roundtrip byte-identico):** pack -> unpack (tick richiesto =
  tick del file) -> riapri -> pack: i due archivi sono **byte-identici**
  (soglia: 0 byte diversi su confronto integrale; sha256 uguali).
  Falsificazione: qualunque differenza di byte.
- **H2 (hash stabile fra due pack):** due `motore_pack` di fila sullo
  stesso db producono file **byte-identici** (soglia: 0 byte diversi;
  e lo sha256 del payload e' lo stesso in entrambi i manifesti).
- **H3 (unpack rifiuta destinazione esistente):** creata una destinazione,
  unpack deve fallire con errore dichiarato (soglia: 1 refusal su 1
  tentativo; il file esistente deve restare **byte-identico** a prima,
  0 byte toccati).
- **H4 (unpack rifiuta archivio manomesso):** su una COPIA dell'archivio
  FUORI dall'albero di lavoro (temp dir), (a) un byte flippato nel
  payload e (b) un byte flippato nel manifesto (sigillo) devono essere
  rifiutati entrambi (soglia: 2 refusal su 2 tentativi; nessun file
  destinazione creato, 0 byte scritti).
- **H5 (loader legge entrambi i formati):** lo stesso contenuto salvato
  come PDB2 e packtato come DDBP si riapre con `motore_apri_da` da
  entrambi i file con **stesse chiavi e stessi valori** (soglia: N/N
  chiavi lette da entrambi, 0 divergenze; e il tick ripreso dal DDBP e'
  quello del manifesto).
- **H6 (sha256 vero, non un hash di fantasia):** l'implementazione
  sha256 in C deve riprodurre i vettori di test noti: sha256("") =
  `e3b0c442...b855` e sha256("abc") = `ba7816bf...15ad` (soglia: 2/2
  vettori esatti, 64 esadecimali ciascuno).
- **H7 (filo):** sul server vero, `pack` risponde senza isError con
  `packed:true` e sha256 di 64 esadecimali; `unpack` sul file appena
  packtato risponde `unpacked:true`; `unpack` con destinazione esistente
  risponde isError (soglia: 3/3 comportamenti attesi). Il giro di
  `strumenti/prova-filo.py` include pack e unpack in ogni modo completo.
- **H8 (il calore non viaggia):** una chiave toccata 100 volte prima del
  pack riapre dall'archivio con tocchi = 0 (soglia: 0 tocchi, dichiarato
  — e' [PA6], non un bug).

## 6. Rischi dichiarati

1. **TOCTOU sulla destinazione dell'unpack:** fra controllo ed creazione
   un altro processo potrebbe prenderne la proprieta'. Mitigazione: il
   layer trattiene il lucchetto OS per tutta l'operazione + registro
   in-process. Residuo: scrittori fuori contratto (documentato).
2. **Deriva della versione del motore** nel manifesto rispetto a
   `VERSION`: mitigata dal gate CI esteso; se la CI non gira, il numero
   puo' mentire (dichiarato).
3. **Endianness dei record:** i record nel payload sono il layout PDB2
   (u32 nativi, little-endian su ogni target supportato); i campi del
   manifesto sono little-endian espliciti. Un target big-endian
   produrrebbe record illeggibili altrove — oggi nessun target supportato
   lo e', dichiarato come limite ereditato da PDB2.
4. **Pack compatta il db aperto** (effetto collaterale su arena e
   derivati, come `salva`): dichiarato; su arena grandi costa una
   compattazione (~64 ms a 50k chiavi, misurato dal banco esistente).
5. **Archivio = copie di credenziali in giro:** [PA9], documentato;
   l'archivio va trattato come il db (permessi, cancellazione).
6. **Crescita del vocabolario del filo:** due verbi nuovi annunciati in
   tools/list nei modi pieni; in `small` non compaiono (profilo di
   default come `save`). Il gate del filo controlla che non ci siano
   doppioni ne' verbi fuori da `filo.h`.

## 7. Registro datato (si aggiunge in fondo, non si riscrive)

- 2026-12-20: preregistrazione committata da sola, prima del codice.
- 2026-12-20 (correzione in corsa, gate visto rosso): **H8 soglia
  corretta da «0 tocchi» a «1 tocco»**. Il gate [PACK] e' andato rosso
  alla prima corsa: dopo la riapertura dall'archivio `motore_calore`
  dava 1, non 0. Verificato sul comportamento ESISTENTE (PDB2): anche
  una riapertura da snapshot dà 1 — in `derivo` ogni voce nuova nasce
  con `tocchi = 1` («nasce calda di un tocco: l'ha appena scritta
  qualcuno», motore.c). L'invariante [PA6] vero e': la STORIA del calore
  non viaggia (50 tocchi prima del pack -> 1 dopo, non 51), e il
  freddo dopo riapertura e' IDENTICO fra PDB2 e DDBP. La soglia 0 era
  un'invenzione mia, non un comportamento del motore: corretta con la
  misura, non con l'opinione.
