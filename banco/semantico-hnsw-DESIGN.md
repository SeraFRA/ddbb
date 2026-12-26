# Spike semantico HNSW — DESIGN (invarianti scritti PRIMA del codice)

Branch `sperimentale-semantico-hnsw`, worktree `/c/tmp/ddbb-semantico`.
SPIKE SOLO NEL BANCO: zero codice prodotto C, zero LLM. Script: `banco/semantico_hnsw.py`.

## 1. Cosa si misura

Se un indice semantico **HNSW** su embedding trova il «pacco» di note giuste
meglio del prefill sintattico **[P12]** e dell'associazione **[P13]**, con la
STESSA metrica del gate [P13]: la recall del pacco, `bersaglio_nel_pacco`
(`strumenti/bench/kaggle_fase12.py:445`) — per ogni domanda, la chiave gold
(`chiave_bersaglio`) e' nel top-k? Nessun modello a valle: la metrica e' del
retriever, non dell'accuratezza.

Modello di embedding: **sentence-transformers/multilingual-e5-small** (384
dimensioni, CPU, fp32), con i prefissi che e5 richiede: `query: ` per le
domande, `passage: ` per le note. Testo della nota: `chiave: valore`, lo stesso
della misura pubblicata (`strumenti/bench/p13-semantico.py`, `semantico_top1`).

## 2. Corpus e riferimenti pubblicati (numeri di confronto, NON rimisurati qui)

Corpus: `banco/assoc.py` — famiglia **A** (`SCENE`, 10 scene) e famiglia **B**
(`SCENA_ARBITRARIA`, 10 scene); 30 note per famiglia (10 `chiave_nominata` +
10 `chiave_bersaglio` + 10 `RUMORE`); 20 domande; gold = `chiave_bersaglio`.
E' lo stesso corpus della misura [P13]-contro-embedding gia' pubblicata.

Riferimenti committati (letti, non rieseguiti — vedi limiti §6):

| braccio | famiglia A | famiglia B | fonte |
|---|---|---|---|
| sintattico [P12] (prefill a grafo vuoto), bersaglio nel pacco | 0/10 | 0/10 | `BENCHMARK.md:659-660`; bit nell'estratto `strumenti/bench/verdetti/p13-semantico.json`; `fase12-assoc.json` (pacco 0/10) |
| associato [P13], bersaglio nel pacco | 10/10 | 10/10 | stesse fonti |
| embedding pubblicati top-1 (all-MiniLM-L6-v2 «en», paraphrase-multilingual-MiniLM-L12-v2 «ml»): bersaglio | 1/10 (en), 1/10 (ml) | 0/10, 0/10 | `BENCHMARK.md:657-660` |
| embedding pubblicati top-1: chiave nominata | 9/10 (en), 9/10 (ml) | 10/10, 10/10 | `BENCHMARK.md:657-660` |

Il contratto [P13] e il verdetto stanno in `didattica/preregistrazione.md`
(sezioni «Il contratto [P13]» e «Il verdetto [P13]», riga 477 e 524); la
previsione «nella famiglia A vince il semantico» e' gia' **caduta** con i
lettori MiniLM (riga 596 ss.). Questo spike misura un altro lettore (e5-small)
e l'indice HNSW sopra di lui.

## 3. Cosa si misura, in dettaglio

- **(b) esatto vs HNSW.** Coseno esatto (brute force in numpy) contro HNSW
  (hnswlib, `space='cosine'`): parametri dichiarati **M=16, ef_construction=200,
  ef=50**, seed di hnswlib dichiarto (default 100). k dichiarati: **k=1** (il
  taglio del pacco, «una voce») e **k=3** (il K del banco, `ddbb_fase14.K`).
  Due metriche: (i) accordo HNSW-vs-esatto = media di |topk_HNSW ∩ topk_esatto|/k;
  (ii) recall del gold nel top-k, per esatto e per HNSW.
- **(c) recall del pacco semantico vs pubblicato.** Per ogni domanda: gold nel
  top-k semantico (esatto e HNSW)? Confronto con i bit pubblicati sintattico /
  associato sulle STESSE 20 domande; il legame fra le due misure e' verificato
  meccanicamente (soglia S1), non promesso.
- **(d) quantizzazione scalare int8 simulata in numpy.** Per-vettore simmetrica:
  `scale = max|v| / 127`, `q = round(v/scale)` in [-127, 127] (int8), ricostruito
  `q * scale`. Byte per vettore: fp32 = 384×4 = **1536 B**; int8 = 384 + 4
  (scale fp32) = **388 B**. Recall@k esatto prima/dopo (sul dequantizzato).
- **(e) gate finale** con le soglie di §4, EXIT != 0 se una fallisce; mutante
  fuori albero visto ROSSO (§7).

## 4. SOGLIE numerate, dichiarate PRIMA di qualsiasi corsa

EXIT != 0 se una sola salta. «Rosso» qui significa: lo spike ha misurato
qualcosa di rotto, non che il mondo e' come speravamo.

- **S0 — dimensioni del modello.** L'embedding ha **384 dimensioni**
  (multilingual-e5-small), verificato a runtime prima di vettorizzare.
- **S1 — legame col pubblicato.** Le 20 coppie (domanda, chiave_bersaglio) della
  fixture `banco/assoc.py` coincidono con quelle dell'estratto committato
  `strumenti/bench/verdetti/p13-semantico.json` (20/20). Se no, sto misurando un
  altro esperimento: ROSSO.
- **S2 — accordo HNSW vs esatto.** Media sulle 20 domande di
  |topk_HNSW ∩ topk_esatto| / k **>= 0,95** per k=1 e per k=3 (a parita' di k).
  (Riportato anche per famiglia, senza soglia: con 10 domande per famiglia una
  sola discordanza fa 0,90, e una soglia li' misurererebbe il caso, non l'indice.)
- **S3 — lettore non sabotato.** Il top-1 semantico e' una chiave viva e
  pertinente della scena (la `chiave_nominata` **o** la `chiave_bersaglio`) in
  **almeno 8/10 scene per famiglia**. E' la stessa soglia del banco pubblicato
  (`SOGLIA_NOMINATA = 8`, `strumenti/bench/p13-semantico.py:88`), estesa a
  «nominata o bersaglio» perche' qui il bersaglio puo' legittimamente vincere:
  se il top-1 finite su una nota di `RUMORE`, l'embedding e' rotto (prefissi,
  normalizzazione, testo), non «scarsa».
- **S4 — quantizzazione.** La caduta di recall@k esatto (fp32 → int8
  dequantizzato), sulle 20 domande complessive, e' **<= 0,05 in valore
  assoluto** per k=1 e k=3; e i byte int8
  per vettore sono **<** byte fp32 (strutturale: 388 < 1536).
- **S5 — tesi dello spike (direzionale).** Recall del pacco semantico **HNSW**
  (l'indice sotto misura; l'esatto si riporta a fianco) a k=1
  **> recall del pacco sintattico pubblicato (letto dall'estratto, 0/20)**,
  cioe' **>= 1/20**. Se il semantico non batte nemmeno il sintattico, la

Misurati **senza soglia** (dichiarati, non gate): recall semantico contro
l'associato pubblicato (20/20); ripartizione per famiglia; parametri HNSW
effettivi; byte fp32/int8; tempo di costruzione/query (solo informativo, corpus
troppo piccolo per concluderci qualcosa — vedi §6).

## 5. Ambiente (fuori dal repo)

venv in `/c/tmp/ddbb-venv` (NON nel repo), Python **3.12.16** standalone via uv:
il Python di sistema (3.14.5) non ha wheel hnswlib per cp314 e la build da
sorgenti richiede MSVC, assente — dichiarato, non aggirato in silenzio.
Pacchetti: torch CPU (indice pytorch.org/whl/cpu), sentence-transformers,
hnswlib, numpy. Cache dei vettori in `/c/tmp` (fuori dal repo, per costruzione
non committabile). Se il download del modello o dei pacchetti fallisce, lo spike
si ferma li' con il rapporto dell'errore vero.

## 6. Cosa NON si misura in questo spike (limiti dichiarati in testa)

- **Accuracy a valle col modello (LLM)**: viene dopo, solo se il pacco vince.
  Nessun LLM eseguito qui.
- **Gli bracci sintattico [P12] e associato [P13] NON sono rieseguiti**: zero
  codice prodotto C, nessun server compilato in questo worktree. I loro numeri
  sono quelli PUBBLICATI committati (§2). Non riverificati sul filo in questa
  sessione: e' un limite, non una verifica.
- **Latenza/throughput HNSW vs brute force**: 30 note per famiglia sono troppo
  poche per un numero che significhi qualcosa; si riportano solo recall e byte.
- **Il corpus a 120 task** (fixture `ddbb_memory`, fasi 12-15): non misurato
  qui. La metrica scelta e' quella del gate [P13] sul corpus [P13], come deciso
  dall'umano; i numeri [P12] su quel corpus vivono in `verdetti/fase12.json`.
- **e5-small e' un modello diverso** dai due lettori pubblicati (MiniLM en/ml):
  i numeri sono confrontabili come «lettore semantico», non sono la stessa
  misura ripetuta.
- **Memoria dei pesi del modello** (centinaia di MB) contro il motore C: fuori
  perimetro; qui si contano solo i byte dei vettori.
- **L'estratto dello spike** (`--estrai`, default
  `strumenti/bench/verdetti/semantico-hnsw.json`) e' committato per la
  tracciabilita', ma `verdetti.py controlla` **non** lo ricalcola: estenderlo e'
  fuori perimetro di questo spike, e il limite e' dichiarato qui.

## 7. Mutante fuori albero

Copia di `banco/semantico_hnsw.py` in `/c/tmp/mutante-semantico/` con il difetto
iniettato (indice HNSW non costruito — `add_points` saltato — o ef minimo): il
gate deve andare **ROSSO** li', con EXIT != 0 e la soglia saltata nominata.
Un verde che non si e' mai visto rosso non e' un gate (AGENTS.md, «Un'accusa si
paga con un gate, e il gate si guarda mordere»).

---

## ESITO della corsa — scritto DOPO la misura, non fa parte della preregistrazione

Corsa del 26-12-2026 su questo branch: `HF_HOME=C:/tmp/hf-cache python
banco/semantico_hnsw.py` nel venv `/c/tmp/ddbb-venv` (Python 3.12.16, torch
CPU, hnswlib compilato da sorgente col g++ di MSYS2). Estratto committato:
`strumenti/bench/verdetti/semantico-hnsw.json`. Numeri soli da esecuzioni vere.

- **S0-S4 verdi.** Dimensioni 384; legame col pubblicato 20/20; accordo HNSW vs
  esatto **1,000** a k=1 e k=3 (con 30 note per famiglia l'indice approssima
  l'esatto: e' atteso qui, non e' una misura di scala); top-1 pertinente 10/10
  per famiglia; int8 **388 B contro 1536 B** per vettore (3,96x; 23280 contro
  92160 B su 60 note) con caduta di recall **|0,000|** a entrambi i k.
- **S5 ROSSO (EXIT=1): la tesi direzionale e' falsificata a k=1.** Recall del
  pacco semantico HNSW **0/20**, pari al sintattico pubblicato 0/20, contro
  l'associato pubblicato 20/20. Il top-1 semantico e' la chiave **nominata** in
  20/20 scene: lo stesso modo di fallire gia' pubblicato per i due MiniLM
  (BENCHMARK.md §7) — la frase pesa sull'entita' che nomina, non su cio' che
  chiede. Con un terzo modello (e5-small, multilingue) il risultato si ripete.
- **A k=3** (riportato senza soglia di parita': il sintattico non e' stato
  rieseguito, limite dichiarato §6): semantico **12/20** — famiglia A **10/10**
  (entro il top-3 il contenuto basta), famiglia B **2/10** (dove la risposta non
  condivide niente con la domanda, solo il legame arriva: pubblicato 10/10).
- **Mutante fuori albero visto rosso** (`/c/tmp/mutante-semantico`, `add_items`
  saltato): S2 rosso a **0,000** (contro 1,000 in-tree), 40 errori HNSW contati
  e stampati, recall HNSW@3 **0/20** (contro 12/20), EXIT=1; S0/S1/S3/S4 verdi:
  il gate morde sul meccanismo dell'indice, non sul caso.
- **Bug trovato e riparato prima del commit** (voce in
  `didattica/post-mortem.md`): nella sezione int8 la matrice di similarita'
  fp32 traboccava dal loop precedente (famiglia B) invece di essere ricalcolata
  per famiglia — il gate S4 stampava 4/20 dove la sezione recall ne stampava
  12/20; e' la contraddizione fra due numeri dello stesso run ad averlo
  fatto vedere. Dopo il fix i due numeri coincidono (12/20).
