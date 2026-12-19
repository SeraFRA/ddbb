# Preregistrazione della FASE 13 — "scala": 500 task, tre modelli, e la baseline del PROMPT CACHING

*18 dicembre 2026, 11:18 in Italia (10:18 UTC). Scritta PRIMA della corsa:
il commit che introduce questo file e' la sua data certa. Le decisioni qui
sotto sono quelle prese dall'umano e non si cambiano dopo aver visto i
numeri; se una previsione si rivelera' sbagliata, si aggiungera' una riga
datata in fondo invece di riscrivere la storia.*

## 1. Le decisioni prese (non si cambiano)

- **n = 500 task** (non i 120 della fase 12).
- **Tre modelli**, serviti con vllm come in fase 12
  (`vllm==0.34.0`, parser hermes, `--enable-auto-tool-choice`):
  `Qwen/Qwen2.5-0.5B-Instruct`, `Qwen/Qwen2.5-1.5B-Instruct`,
  `Qwen/Qwen2.5-3B-Instruct`.
- **Cinque bracci accoppiati, gli stessi della fase 12 e NELLO STESSO
  ORDINE**: `context-full`, `ddbb`, `bm25`, `fts5`, `ddbb-prefill`.
  L'ordine e' un contratto: chi ri-punteggia ricava il braccio dal numero
  del campione.
- **Una generazione per task**, temperatura 0, **seme dichiarato**:
  `SEME = 20261129` (lo stesso di tutte le fasi: la fixture e' una fonte
  sola, `banco/ddbb_memory.py`).
- **Baseline nuova obbligatoria: PROMPT CACHING, misurata e non stimata**,
  con tre misure (a)(b)(c) descritte in §4. Lo sconto di cache e' un
  **parametro dichiarato in testa al file** (`SCONTO_CACHE` in
  `strumenti/bench/caching.py` e in `strumenti/bench/kaggle_fase13.py`),
  non una stima fatta a posteriori.
- **Preregistrazione prima della corsa** (questo file), **estratto
  committato + gate**: corpus e misure della fase 13 stanno in
  `strumenti/bench/verdetti/baseline-500.json` e
  `strumenti/bench/verdetti/fase13-caching.json`, ricalcolati da
  `strumenti/bench/verdetti.py` e da `strumenti/bench/caching.py
  --confronta` col motore vero.

Totale generazioni: 500 task × 5 bracci × 3 modelli = **7500**.

## 2. Come 500 task diventa un numero di fixture (dichiarato, non aggiustato)

La fixture genera i task in tre famiglie (password, rinnovi, contatti) e
500 non e' divisibile per tre. Il dimensionamento, misurato in locale prima di
scrivere questa riga:

- `DDBB_TASK_PER_TIPO = 167` (il tetto per famiglia) e
  **`DDBB_TASK_TOTALI = 500`** (il totale esatto): le quote risultanti sono
  **167 password + 167 rinnovi + 166 contatti = 500**. La famiglia
  `contatti` ha un task in meno: e' dichiarato qui e stampato a ogni
  generazione dalla fixture stessa, non scoperto dopo.
- Per pescare 167 task per famiglia senza rimpiazzo servono almeno 167
  fatti per famiglia: le liste `servizi` e `persone` in
  `banco/ddbb_memory.py` sono state allungate **in coda** da 40 a 200
  elementi e `FATTI_PER_TIPO` e' passato da 40 a 200. I primi 40 elementi
  di entrambe le liste non sono stati toccati.
- **Gate di non-regressione, gia' verificato in locale**: il corpus+task
  alle taglie pubblicate e' identico a prima della modifica. sha256 di
  `json.dumps([fatti, task], ensure_ascii=False)` in utf-8:
  - taglia 16 (fasi 5-8): `7f11333cdf8d097ab006748cfa4325c0b4464e47450dfc8defebc92dd6712adc` — invariato;
  - taglia 40 (fase 12): `f8a86aa2b98a894ef2b3ca38253d470b86eec05ef82d689692c19f109bd70608` — invariato.
  In CI il gate esistente `baseline.py --da-banco --confronta
  --nome-estratto baseline-120.json` rifa' lo stesso controllo a ogni push.
- **Il corpus della fase 13, misurato in locale prima della corsa**:
  501 fatti (167+167+167), 501 chiavi distinte, **167 password distinte su
  167 (zero collisioni)**, 21634 byte di corpus; sha256 del corpus+task:
  `b3859fca6552ea19125a78e724294eddbe7c07397b7aed1ae7f0d6789c4f3b75`.
  La preflight del kernel lo confronta riga per riga con l'estratto
  committato e si rifiuta di partire se divergono, come in fase 12.
- Il prompt del braccio `context-full` porta tutto il corpus: **~21,7 KB
  per task** (misurati: 21698 byte con una domanda di esempio). Con la
  convenzione dichiarata di 4 byte/token sono ~5.400 token: con
  `--max-model-len 8192` e `--max-output-tokens 4096` non ci starebbe
  (5.400 + 4.096 > 8.192). Per questo la fase 13 gira con
  **`--max-model-len 16384`**, dichiarato qui prima della corsa.

## 3. Cosa resta fermo dalla fase 12

- K = 3 note iniettate dai lettori (`DDBB_BASELINE_K=3`), il modo `small`
  del server (catalogo `open`, `remember`, `search`), il righello
  `banco/righello.py` (gold letterale piu' le date in ogni grafia).
- **Il lessico e' del chiamante**: il server va lanciato con
  `MOTORE_LESSICO` puntato a `banco/lessico-bench.tsv` copiato nell'immagine
  (lo fa `FiloMcp` in `banco/ddbb_memory.py` quando il file c'e', ed e'
  committato). Senza quel file il pacco cambia e i numeri non sono
  confrontabili con le fasi pubblicate.
- Il bit di **rifiuto** per domanda e per braccio (`verdetti.py`, colonna
  «of which apologies»): un rifiuto non e' un errore di recupero.
- La ripresa: un modello col suo result gia' scritto non si rifa'
  (`DDBB_RIPRENDI=1`), e lo zip dei risultati si riscrive dopo OGNI
  modello.

## 4. La baseline del PROMPT CACHING: cosa si misura esattamente

Le misure (a)(b)(c) **non richiedono GPU**: sono proprieta' dei prompt che
il banco costruisce, e si misurano in locale col motore vero
(`strumenti/bench/caching.py`, che riusa la costruzione dei campioni di
`banco/ddbb_baseline.py` — una fonte sola, non una copia). Si pubblicano
con l'estratto **prima** della corsa GPU.

- **(a) Byte iniettati per task, per braccio.** Per ogni task e ogni
  braccio, i byte UTF-8 del messaggio utente che il modello riceve
  (header + note iniettate + domanda). Per `ddbb` le note non sono
  iniettate: il prompt e' la sola lezione di layout, e i byte che il
  modello legge dal filo si misurano a parte dalla corsa (riserva gia'
  dicharata di `consumo.py`).
- **(b) Frazione di domande consecutive il cui prefisso e' davvero
  identico.** Definizione operativa, dichiarata qui: il prompt di ogni
  task e' `testa + domanda`; due task consecutivi (nell'ordine di
  sottomissione) hanno «prefisso identico» se le loro **teste** sono
  byte-identiche. Si misura in **due condizioni**:
  - **ordine fissato**: le note dentro il prompt stanno nell'ordine che
    la fixture e i lettori producono;
  - **ordine mescolato**: le note dentro il prompt sono mescolate con un
    seme dichiarato (`SEME_MESCOLANZA = SEME + 1`, in testa a
    `caching.py`) — perché **se il banco mescola la cache non prende**,
    e questa misura lo dimostra invece di supporlo.
  Insieme alla frazione si pubblica il **prefisso comune medio in byte**
  fra prompt consecutivi (LCP), che e' la grandezza che una cache reale
  riuserebbe.
- **(c) Costo per task, DUE colonne dichiarate**: `prezzo pieno` e
  `prezzo cachato`. Formula dicharata in testa a `caching.py`:
  `token = byte / BYTE_PER_TOKEN` (BYTE_PER_TOKEN = 4: i byte sono
  misurati, i token sono una stima dichiarata);
  `costo_pieno = token × PREZZO_1M / 1e6`;
  `costo_cachato = (token − token_in_cache) × PREZZO_1M / 1e6 +
  token_in_cache × PREZZO_1M × (1 − SCONTO_CACHE) / 1e6`, dove
  `token_in_cache` e' il prefisso comune con la richiesta precedente.
  **Parametri in testa al file, non stimati a posteriori**:
  `PREZZO_1M = 0.15` USD per 1M token di input (parametro di scenario,
  NON la tariffa di un provider specifico) e **`SCONTO_CACHE = 0.50`**
  (50% di sconto sui token in cache).

**Riserva onesta, dichiarata prima**: (b) e (c) misurano il *presupposto*
del prompt caching sui prompt del banco (prefissi identici, byte
riusabili), **non** l'hit rate effettivo di vllm, che lavora a blocchi di
token e ha una politica LRU tutta sua. Se la corsa GPU vorra' l'hit rate
vero, si misurera' dai log di vllm: qui non si finge di averlo.

## 5. Le ipotesi, con falsificazioni e soglie numerate

Le soglie su (a)(b)(c) si giudicano **subito**, sui numeri misurati in
locale prima della corsa GPU; quelle sull'accuracy si giudicano dopo.

| # | ipotesi | falsificata se |
|---|---|---|
| H1 | i bracci lettori iniettano almeno **50× meno** byte per task di `context-full` (misura a) | anche uno solo fra `bm25`, `fts5`, `ddbb-prefill` ha rapporto byte(context-full)/byte(braccio) **< 50** |
| H2 | con **ordine fissato** la frazione di coppie consecutive a prefisso identico e' **≥ 0,95** per `context-full` e per `ddbb` (teste fisse), e **≤ 0,05** per `bm25`, `fts5`, `ddbb-prefill` (le note cambiano a ogni domanda) | una delle quattro disuguaglianze non vale |
| H3 | con **ordine mescolato** la frazione di `context-full` scende **≤ 0,05**: la cache non prende se il banco mescola le note | resta **> 0,05** |
| H4 | con `SCONTO_CACHE = 0,50`, il costo cachato medio per task di `context-full` (ordine fissato) e' **≤ 60%** del prezzo pieno, e per i tre lettori e' **≥ 95%** del pieno (misura c) | una delle due disuguaglianze non vale |
| H5 | **soglia minima di effetto REALE** sull'accuracy: fra due bracci, una differenza si considera reale solo se e' **≥ 5 punti percentuali** (25 task su 500) **E** con p esatto di McNemar **< 0,05**. Sotto i 5 punti la differenza si pubblica ma si dichiara «non rilevante» | e' la regola di lettura, non una previsione: si applica a ogni confronto della tabella |
| H6 | i **rifiuti** (bit di rifiuto) non superano il **10%** dei campioni di nessun braccio su nessun modello (in fase 12 il peggiore era ~5,5%) | un braccio/modello supera il 10% |
| H7 | `failed_requests` = **0** su tutti e tre i modelli, e ogni modello ha i suoi 2500 campioni (500 × 5) | anche uno solo fra i tre non torna |

**Da dove viene la soglia dei 5 punti (H5), dichiarato col calcolo.**
Con 500 coppie accoppiate e un tasso di discordanza atteso del 25%
(125 coppie discordanti, l'ordine di grandezza misurato in fase 12),
l'errore standard di McNemar e' `sqrt(125)/500 ≈ 2,2%`: per avere
p < 0,05 servono circa `1,96 × sqrt(125) ≈ 22` task di differenza, cioe'
~4,4 punti. Si e' scelto **5 punti (25 task)** come soglia minima
reale: e' il piu' piccolo effetto che questo banco puo' dichiarare tale
senza inseguire il rumore. Con 120 task (fase 12) la stessa soglia
richiedeva ~9,5 punti: la fase 13 **migliora la risoluzione del banco**,
ed e' il motivo per cui si spende GPU qui.

**Ipotesi di scala (descrittiva, non un gate).** Ci si aspetta che le
accuracy a 500 task stiano entro **±5 punti** da quelle della fase 12
sugli stessi modelli (1.5B e 3B) e sugli stessi bracci. Non e' un gate
perché **il corpus cambia** (501 fatti contro 120: il contesto pieno e'
piu' lungo e piu' rumoroso): se il divario supera i 5 punti si scrive il
numero e lo si spiega col corpus, non lo si assorbe.

## 6. Rischi dichiarati prima della corsa

- **Tempo.** 7500 generazioni contro le 1200 della fase 12 (2226 s): il
  rapporto e' ~6×, e il braccio `context-full` e' ora ~5× piu'
  lungo nel prompt. La stima onesta e' «ore, non minuti»; non si pubblica
  una stima di tempo piu' precisa di questa. Contromisure gia' in atto:
  zip riscritto dopo ogni modello, ripresa per modello, modelli in ordine
  crescente (0.5B, 1.5B, 3B) perché i risultati parziali arrivino presto.
- **VRAM.** `--max-model-len 16384` con il 3B su una T4 da 16 GB puo'
  non entrare: il meccanismo della fase 12 salta il modello che non parte
  e lo dichiara nel log; la corsa non muore. Se salta, si legge «non
  misurato», non si stima.
- **Il pin del commit.** Il kernel clona `github.com/SeraFRA/ddbb` e fa
  checkout del commit pinnato in testa a `kaggle_fase13.py`: **la corsa
  non puo' partire su un commit che esiste solo in locale**. Il pin sara'
  il commit che introduce la fixture a 500 task; finche' quel commit non
  e' su GitHub, il lancio e' bloccato e va detto all'umano, non aggirato.
- **Cosa non si puo' verificare in locale**: le accuracy (serve la GPU),
  i token veri (servirebbe il tokenizer del modello: qui si dichiarano i
  byte e la convenzione 4 byte/token), l'hit rate di vllm (vedi §4).

## 7. Criteri di lettura dei risultati (prima dei numeri)

- `bm25`/`fts5` sopra `ddbb-prefill`: l'indice lessicale legge meglio, e
  la faccia lo dira'.
- `ddbb-prefill` sopra o pari: a parita' di protocollo (K note iniettate,
  nessun tool) il lettore del motore non e' peggiore.
- `ddbb` contro `ddbb-prefill`: la differenza e' la **tassa di
  function-calling**, in punti di accuracy.
- Il prompt caching **non** e' una ragione per preferire `context-full`:
  H1-H4 dicono quanto costa e quando la cache prende; la tabella
  dell'accuracy dice un'altra cosa, e le due si pubblicano insieme.
- Ogni differenza sotto la soglia H5 si pubblica col suo numero e la
  parola «non rilevante»: il dato onesto anche quando smentisce l'idea.

---

## Registro datato (la storia non si riscrive)

**18 dicembre 2026 — H4 e' falsificata nella sua seconda disuguaglianza,
dai numeri misurati in locale prima della corsa GPU** (estratto
`verdetti/fase13-caching.json`, gate `caching.py --confronta` verde).
La soglia registrata qui sopra resta com'e': non si ritocca. I numeri veri:
il costo cachato su prezzo pieno e' **50,16% per context-full** (sotto la
soglia del 60%: quella parte di H4 tiene), ma per i lettori e' **85,09%
(bm25), 85,09% (fts5), 78,29% (ddbb-prefill)** — sotto il 95% che avevamo
registrato. La ragione e' misurata, non inventata: l'LCP medio fra prompt
consecutivi dei lettori e' ~60 byte su ~202 (l'header condiviso e il
prefisso comune delle domande contano davvero come cache), quindi lo
sconto del 50% su quella frazione lascia un risparmio del ~15-22%, non del
~5% che ci aspettavamo. Lettura onesta: la cache **non** ripaga i lettori
come ripaga context-full (50% contro 78-85% del prezzo pieno), ma il
nostro «≥95%» era troppo ottimista per costruzione. H1 (107x/107x/159x di
byte in meno), H2 (1,000/1,000/0,000/0,000/0,000) e H3 (0,000 con ordine
mescolato) sono verificate dai medesimi numeri.

**19 dicembre 2026 — H6 e' falsificata dai risultati della corsa**
(estratto `verdetti/fase13.json`, gate `fase13.py controlla` verde: i numeri
qui sotto sono quelli che il gate ricalcola dai bit committati). La soglia
registrata in §5 resta com'e': non si ritocca. I rifiuti del braccio
`ddbb-prefill`, contati col pattern dichiarato `verdetti.RIFIUTO`, sono
**142/500 = 28,4% su 1.5B** e **51/500 = 10,2% su 0.5B** (49 con le scuse
proper, 9,8%: due dei 51 sono falsi positivi del pattern), contro il **10%**
registrato: entrambi sopra soglia. Su 3B sono 25/500 = 5,0%. Lettura onesta:
non e' un guasto del recupero — la gold era gia' nel prompt in 142/142
(1.5B), 51/51 (0.5B) e 25/25 (3B) di quei rifiuti — e' il guardrail del
modello davanti a una nota che sembra una credenziale: la trappola della
fase 12, a scala piu' grande.

**19 dicembre 2026 — la diagnosi e' nel repo, con le predizioni
falsificabili per la fase 14.** Il perche' di questi numeri (e degli altri
della corsa) sta in `didattica/diagnosi-fase13.md`, prodotta in sola lettura
dai tre JSON grezzi della corsa. Le predizioni falsificabili che porta alla
fase 14 sono la §6 di quel documento: nel braccio `ddbb` con catalogo
vincolato (solo `open` con chiave piena: 1.5B **≥ 96%**; `search` obbligata
a un token, la sola entita': **≥ 95%**), e in `ddbb-prefill` con **K=3
forzato**, dove il tasso di rifiuto sui task password deve scendere da
**88,7% a ~1-2%** e l'accuracy password da 28,1% a ~95%. Se in una di queste
condizioni i numeri non si muovono, l'ipotesi della diagnosi e' smentita e
lo si scrive qui in coda, come si e' fatto per H4 e per H6.
