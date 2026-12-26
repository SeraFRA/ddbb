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

---

## SPIKE 2 PREREGISTRATO — gli hidden states dello STESSO LM causale come lettore

Sezione aggiunta il **26-12-2026** (ora locale 16:14), **PRIMA di qualsiasi
corsa**: nessun forward e' ancora stato eseguito, nessun numero e' ancora
stato misurato. Commit della sola preregistrazione precedente alla corsa.
Domanda dell'umano: il «lettore» semantico non e' un modello di embedding
esterno ma gli **hidden states dello stesso LM causale** che risponderebbe.
Stessa fixture, stessa metrica (recall del pacco / `bersaglio_nel_pacco`),
stesso corpus dello spike 1. Script: `banco/semantico_hiddenstates.py`.
SPIKE SOLO NEL BANCO: zero codice prodotto C, **nessuna generazione** (il LM
non risponde alle domande: solo forward con `output_hidden_states=True`).

### 1. Modello e testi

- Modello: **Qwen/Qwen2.5-0.5B** via `transformers`, CPU, torch CPU, dtype
  **fp32** dichiarato, `model.eval()`, `output_hidden_states=True`. Struttura
  attesa verificata a runtime: hidden size **896**, **24 layer** → **25
  tensori** hidden states (embedding + 24 layer). Se il download del modello
  fallisce lo spike si ferma li' con l'errore vero, dichiarato.
- Testi **byte-identici** a quelli dello spike 1 (estratto committato
  `semantico-hnsw.json`, campo `prefissi`): note = `passage: <chiave>: <valore>`,
  domande = `query: <domanda>` (campioni: `passage: pratiche/rossi-termine:
  la pratica di Rossi si chiama termine-rosso` / `query: a che ora era
  fissato il termine della pratica di Rossi?`). L'unica variabile rispetto
  allo spike 1 e' il **lettore** (e5-small → hidden states Qwen): i prefissi
  e5 dentro un LM causale non hanno un significato suo, ma tenerli rende il
  confronto controllato. Scelta dichiarata, non ottimizzata.
- Nessun chat template, testo grezzo; **un forward per testo** (nessuna
  padding: il mean e' sui token veri, non sui pad). Tokenizer del modello.

### 2. Layer e pooling (dichiarati PRIMA)

Layer: **ultimo** (`hidden_states[-1]`, indice 24) e **intermedio**
(`hidden_states[12]`, output del layer 12 di 24: stesso forward, costo
zero aggiuntivo — dichiarato).

Varianti di pooling (6), tutte riusano gli stessi forward:

| # | variante | layer | pooling |
|---|---|---|---|
| V1 | `last-lasttoken` | 24 (ultimo) | last-token — **PRIMARIA** |
| V2 | `last-mean` | 24 | mean sui token |
| V3 | `last-echo2-lasttoken` | 24 | echo (testo ripetuto 2 volte, separatore `\n`), last-token |
| V4 | `last-echo2-mean` | 24 | echo, mean |
| V5 | `mid12-lasttoken` | 12 | last-token |
| V6 | `mid12-mean` | 12 | mean |

Forward previsti: **160** = 80 testi (60 note + 20 domande) × 2 condizioni
(normale + echo). Contati e stampati a runtime, con i tempi (solo
informativi: corpus minuscolo).

La variante **primaria V1** e' dichiarata prima: e' il letto naturale di un
LM causale (lo stato dell'ultimo token e' cio' che il modello userebbe per
predire il token successivo). Le soglie direzionali H5/H6 si applicano a V1;
tutte le 6 varianti si riportano côte à côte **senza soglia** (il confronto
fra varianti e' la misura, non un gate).

### 3. Metriche (stesse dello spike 1, pari a pari)

Per OGNI variante: vettori di note e domande L2-normalizzati, **coseno
esatto** (numpy), recall del gold (`chiave_bersaglio`) a **k=1 e k=3** per
famiglia (A e B separati) e totale; **top-1 sulla chiave nominata**
(conteggio per famiglia e totale — la stessa metrica che allo spike 1 ha
dato 20/20); top-1 pertinente (nominata o bersaglio).

Opzionale, solo se avanza tempo: accordo **HNSW vs esatto** per la sola
variante primaria, parametri identici allo spike 1 (M=16, ef_construction=200,
ef=50, seed 100, space cosine). Se non fatto, si dichiara non fatto.

### 4. SOGLIE numerate (dichiarate PRIMA di qualsiasi corsa; EXIT != 0 se una salta)

Strutturali (se saltano, la misura non vale):

- **H0 — struttura del modello.** hidden size **896** e **25** tensori hidden
  states, verificati a runtime prima di vettorizzare.
- **H1 — legame col pubblicato.** le 20 coppie (domanda, bersaglio, nominata,
  famiglia) della fixture coincidono con `strumenti/bench/verdetti/
  p13-semantico.json` (20/20). Come S1 dello spike 1.
- **H2 — conteggi.** 60 note e 20 domande vettorizzate; forward conteggiati
  = **160** (80 normali + 80 echo); i conteggi veri si stampano.
- **H3 — lettore non sabotato (V1).** top-1 pertinente (nominata o bersaglio)
  in **>= 8/10** scene per famiglia. Come S3 dello spike 1
  (`SOGLIA_NOMINATA = 8`).
- **H4 — pooling sane** (acciuga i mutanti): (a) ogni vettore grezzo ha norma
  **finita e > 0**, e dopo normalizzazione L2 norma **1 ± 1e-4**, valori tutti
  finiti; (b) a parita' di layer ultimo, i vettori `mean` e `last-token`
  degli stessi 80 testi **non sono la stessa misura travestita**: coseno medio
  a coppie **< 0,9999** e finito.

Direzionali (il rosso qui e' la tesi falsificata, non la misura rotta — si
riporta onestamente, come S5 dello spike 1):

- **H5 — vs pubblicato.** recall gold @k=1 esatto di V1 **> sintattico
  pubblicato** (letto meccanicamente dall'estratto `p13-semantico.json`:
  0/20), cioe' **>= 1/20**.
- **H6 — vs spike 1.** recall gold @k=3 esatto di V1 **> spike 1 e5-small**
  (letto meccanicamente dall'estratto `semantico-hnsw.json`: 12/20), cioe'
  **>= 13/20**.

Senza soglia (dichiarati, non gate): recall e top-1 nominata di OGNI variante
(V1-V6), ripartizione per famiglia, tempi di forward, accordo HNSW (se fatto),
confronto variante-per-variante con spike 1 e pubblicati.

### 5. Cosa NON si misura (limiti dichiarati in testa)

- **Nessuna generazione**: il LM non risponde alle domande; si leggono solo
  gli hidden states. Accuracy a valle con LLM: non misurata.
- **HNSW su hidden states: opzionale**, solo V1, solo se avanza tempo.
- I bracci **sintattico [P12] e associato [P13] NON sono rieseguiti**: numeri
  pubblicati letti dagli estratti committati, non riverificati sul filo.
- **Un solo LM causale** (Qwen2.5-0.5B): il risultato non si generalizza a
  «gli hidden states dei LM» in generale.
- **Un solo layer intermedio** (indice 12): non si esplorano tutti i 24 layer.
- Testi con prefissi e5 (scelta di controllo, §1): non e' il prompt ottimale
  per un LM causale; un prompt diverso potrebbe dare numeri diversi — non
  misurato qui.
- Latenza/throughput e memoria dei pesi del modello: fuori perimetro (corpus
  minuscolo; come spike 1 §6).
- L'estratto (`strumenti/bench/verdetti/semantico-hiddenstates.json`) e'
  committato per tracciabilita', ma `verdetti.py controlla` **non** lo
  ricalcola: limite dichiarato, come spike 1.

### 6. Mutanti fuori albero (il gate si guarda mordere)

Copia di `banco/semantico_hiddenstates.py` in `/c/tmp/mutante-hiddenstates/`
con difetto iniettato: il gate deve andare **ROSSO** li', con EXIT != 0 e la
soglia saltata nominata.

- **M1 — vettori azzerati**: dopo il pooling ogni vettore e' moltiplicato per
  0 → **H4a** rosso (norma grezza 0).
- **M2 — pooling sbagliato**: la funzione di pooling ignora la variante
  richiesta e restituisce sempre il last-token → **H4b** rosso (coseno medio
  mean-vs-lasttoken = 1,0, non < 0,9999).

---

## ESITO della corsa SPIKE 2 — scritto DOPO la misura, non fa parte della preregistrazione

Corsa del 26-12-2026: `HF_HOME=C:/tmp/hf-cache python
banco/semantico_hiddenstates.py` nel venv `/c/tmp/ddbb-venv` (Python 3.12.16,
torch 2.16.0+cpu, transformers 5.27.1). Modello Qwen/Qwen2.5-0.5B scaricato in
`/c/tmp/hf-cache` (954 MB, download riuscito al primo tentativo). Estratto
committato: `strumenti/bench/verdetti/semantico-hiddenstates.json`. Numeri soli
da esecuzioni vere. **EXIT=1: 3 soglie saltate (H3 su A, H3 su B, H6).**

- **H0, H1, H2, H4a, H4b, H5 verdi.** Struttura 896 hidden / 24 layer / 25
  tensori; legame col pubblicato 20/20; conteggi 60 note + 20 domande + **160
  forward** (22,1 s di chiamata al modello, **0,138 s/forward**, tokenizzazione
  esclusa); 480/480 vettori con norme sane; coseno medio mean-vs-lasttoken
  **0,8359** < 0,9999; H5: recall@1 della primaria **1/20 > 0/20** sintattico
  pubblicato (di un soffio).
- **H3 ROSSO su entrambe le famiglie** (primaria `last-lasttoken`): top-1
  pertinente **1/10 (A) e 0/10 (B)**, soglia >= 8. Il top-1 non cade nemmeno
  sull'entita' nominata: cade su poche note «hub» (note/vacanze-estate,
  note/password-wifi, in-corso/appunto-sei). H3 era dichiarata strutturale con
  la logica dello spike 1 («top-1 sul RUMORE = lettore rotto»): qui la
  meccanica e' provata integra (H0/H1/H2/H4a/H4b verdi, accordo HNSW 1,000,
  fixture 20/20, e il mean pooling sulla STESSA pipeline cade su chiavi di
  scena 8-11/20), quindi il rosso e' il **dato vero**, non un sabotaggio
  tecnico: il last-token grezzo di questo LM causale non e' un lettore
  funzionante su questa fixture. La misura vale; la variante primaria no.
- **H6 ROSSO**: recall@3 della primaria **2/20** contro il **12/20** dello
  spike 1 (e5-small, letto dall'estratto). La tesi «hidden states meglio del
  modello di embedding dedicato» e' **falsificata** su questo banco.
- **Tutte le 6 varianti** (coseno esatto, recall gold / top-1 nominata / top-1
  pertinente, su 20 domande):

  | variante | r@1 A | r@1 B | r@3 A | r@3 B | top-1 nominata | pertinente |
  |---|---|---|---|---|---|---|
  | last-lasttoken (PRIMARIA) | 1/10 | 0/10 | 1/10 | 1/10 | 0/20 | 1/20 |
  | last-mean | 1/10 | 0/10 | 4/10 | 1/10 | 8/20 | 9/20 |
  | last-echo2-lasttoken | 1/10 | 1/10 | 1/10 | 2/10 | 1/20 | 3/20 |
  | last-echo2-mean | 2/10 | 0/10 | 4/10 | 0/10 | **11/20** | **13/20** |
  | mid12-lasttoken | 0/10 | 0/10 | 1/10 | 0/10 | 0/20 | 0/20 |
  | mid12-mean | 0/10 | 0/10 | 0/10 | 0/10 | 2/20 | 2/20 |

  Nessuna variante avvicina lo spike 1 (e5-small: r@1 0/20, r@3 12/20 — A
  10/10 B 2/10 —, top-1 nominata 20/20) ne' l'associato pubblicato (20/20).
- **HNSW opzionale eseguito** sulla sola primaria (parametri dello spike 1):
  accordo vs esatto **1,000** a k=1 e k=3 su entrambe le famiglie, 0 errori
  (senza soglia, come dichiarato: con 30 note per famiglia l'indice approssima
  l'esatto).
- **Mutanti fuori albero visti rossi** (`/c/tmp/mutante-hiddenstates/`, copia
  del script + `assoc.py`, difetto di UNA riga in `pool()`):
  **M1** vettori azzerati → **H4a rosso 0/480** («norma grezza 0,0»), EXIT=1,
  5 soglie saltate (H4a, H3 x2, H5, H6); **M2** pooling sbagliato (mean
  restituisce last-token) → **H4b rosso, coseno medio 1,0000** >= 0,9999,
  EXIT=1, 4 soglie saltate (H4b, H3 x2, H6), e in M2 le righe «mean» sono
  identiche a quelle «last-token» come il difetto impone.
- **Diagnostica POST-HOC** (non preregistrata, dichiarata qui; script fuori
  albero `/c/tmp/diagnosi-hiddenstates.py`, NON committato): sonda di timing
  **0,119 s/forward** (conferma lo 0,138 s della corsa); distribuzione dei
  coseni sulla famiglia A: **last-token min 0,645 max 0,870 media 0,776**
  (std 0,048) con top-1 su soli **3 hub distinti** su 10 domande; **mean min
  0,798 max 0,964 media 0,911** con top-1 su 4 chiavi di scena. Lettura: gli
  hidden states grezzi di un LM causale formano uno **spazio anisotropo**
  (cono stretto) — il coseno e' compresso in una banda alta e stretta e il
  ranking e' dominato da pochi hub. E' un modo di fallire DIVERSO da e5-small
  (che almeno cadeva sull'entita' nominata 20/20) e peggiore in recall.
