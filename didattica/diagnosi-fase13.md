# Diagnosi fase 13 — perché bm25/fts5 battono ddbb su 1.5B (98,0% vs 79,8%) e perché ddbb-prefill crolla su 1.5B (76,0%, 142 rifiuti)

> **Da quali JSON e con quali conteggi è stata prodotta** (riga aggiunta il 19 dicembre 2026, all'ingresso nel repo): dai tre run grezzi `gbench-study/colab-risultati/fase13/results-fase13/12-18-103943/eval_ddbb_baseline_Qwen2.5-0.5B-Instruct_remote-endpoint.json`, `gbench-study/colab-risultati/fase13/results-fase13/12-18-111135/eval_ddbb_baseline_Qwen2.5-1.5B-Instruct_remote-endpoint.json` e `gbench-study/colab-risultati/fase13/results-fase13/12-18-115011/eval_ddbb_baseline_Qwen2.5-3B-Instruct_remote-endpoint.json` (2.500 `sample_traces` per run, 7.500 totali, `failed_requests` = 0; contratto braccio = `source_sample_idx % 5` verificato su 7.500/7.500 campioni, 0 mismatch). I conteggi del documento usano il classificatore di rifiuto documentato in §5; col pattern dichiarato del repo (`verdetti.RIFIUTO`) i rifiuti `ddbb-prefill` sono **51/142/25** su 0.5B/1.5B/3B e i campioni contati giusti ma rifiutati **31/23/25** — sono questi i numeri che il registro della preregistrazione e BENCHMARK.md pubblicano, ricalcolati dal gate `strumenti/bench/fase13.py controlla`.

Analisi in **sola lettura** sulla radice di questo repo (il path assoluto della macchina, che contiene lo username, non è copiato qui: dato personale).
Nessun file del repo modificato, nessun commit, nessun push. Script di conteggio solo in `C:\tmp`
(`fase13_stageA.py`, `fase13_stageC.py`, `fase13_stageD.py`, `fase13_stageE.py`; record intermedi in `C:\tmp\fase13_records.json`).
Tutti i numeri qui sotto sono conteggi sui JSON di `gbench-study/colab-risultati/fase13/results-fase13/`
(12-18-103943 = 0.5B, 12-18-111135 = 1.5B, 12-18-115011 = 3B), non impressioni.

---

## 0. Metodo e verifica dei conti

- **Ricostruzione braccio/task**: in ognuno dei 7500 `sample_traces` ho verificato che `category` coincida con
  `BRACCI[source_sample_idx % 5]` con `BRACCI = [context-full, ddbb, bm25, fts5, ddbb-prefill]`
  (contratto di `banco/ddbb_baseline.py`): **0 mismatch su 7500**. Task = `source_sample_idx // 5`.
- **Famiglia del task** (le famiglie del corpus di `banco/ddbb_memory.py::_genera_task`): dalla domanda, con i tre template
  `What is the password for my <svc> account?` / `When does my <svc> subscription renew?` / `What is <nome>'s email address?`.
  Conteggio per run: **167 password + 167 renewal + 166 contact = 500 task** (quote di `DDBB_TASK_TOTALI=500`).
  Chiavi: `secrets/password-<svc>`, `subscriptions/<svc>-renewal`, `contacts/<persona>-email`.
- **Verifica della gold_key**: ricostruita dal template e confrontata con le 501 note del braccio `context-full`
  dello stesso task (valore == gold_answer): **500/500 verificate in ognuno dei tre run, 0 problemi**.
- **Controllo incrociato con la richiesta di analisi**: il McNemar esatto che ricostruisco sui task appaiati per 1.5B
  ddbb vs bm25 dà **95 vs 4 discordanti, p = 1,239e-23** — identico al p = 1,2e-23 citato nella richiesta di analisi.
  La ricostruzione per task è quindi quella giusta.
- **Righello** (`banco/righello.py`): `corretto_con_date` = gold letterale nella risposta (più le date in qualunque grafia).
  Conseguenza: una risposta che *rifiuta* ma *cita* la nota con la gold viene contata **giusta** (vedi §5).
## 1. Il banco e la meccanica che conta

- 500 task × 5 bracci = **2500 generazioni per run**; **501 fatti** nel motore (167+167+167); K=3 per i lettori;
  modo `small`, tool `search`/`open` (`banco/ddbb_baseline.py`).
- **Motore** (`ricerca.c` + `ricerca.h`): la confidenza di una chiave è la **media dei punteggi per token della query**
  × (0,55 + 0,45 × copertura), con **soglia 0,35** (sotto: silenzio) e **tetto 0,95**; scala da NOME_ESATTO 1,00 a REFUSO 0,62;
  k di default 5. Conseguenza: un token che matcha il *namespace* (es. "password" in `secrets/password-*`) fa passare
  **tutte** le 167 chiavi di quel namespace a confidenza ~0,36.
- **Lettori** (`banco/lettori.py`): BM25 somma l'IDF e torna i top-K con score > 0; FTS5 usa `rank`. Tokenizzazione `[a-z0-9]+`.
  Conseguenza: bm25/fts5 **restituiscono sempre 2-3 note** (gold dentro **500/500** in tutti i run), mentre il motore
  in `ddbb-prefill` ne inietta **1 nel 445/500 dei task, 2 nel 49, 3 nel 6** (voci=561, silenzi=0, troncate=0 —
  identico nei tre run, motore deterministico). **La gold_key è nel prompt 500/500 in tutti e tre i bracci lettore di tutti e tre i run.**
- Sonda registrata nel `summary.json` (uguale nei tre run): domanda intera → `[]` (sotto soglia); parole di contenuto
  ("password linear account") → gold a **conf 0,547**, distrattori ~0,217 (sotto soglia 0,35) → per questo il prefill inietta 1 sola nota.

## 2. Accuracy per braccio × famiglia × modello (conteggi)

| run | braccio | password | renewal | contact | TOT |
|---|---|---|---|---|---|
| 0.5B | context-full | 19/167 = 11,4% | 14/167 = 8,4% | 114/166 = 68,7% | 147/500 = 29,4% |
| 0.5B | **ddbb** | **160/167 = 95,8%** | **159/167 = 95,2%** | 136/166 = 81,9% | **455/500 = 91,0%** |
| 0.5B | bm25 | 64/167 = 38,3% | 134/167 = 80,2% | 161/166 = 97,0% | 359/500 = 71,8% |
| 0.5B | fts5 | 65/167 = 38,9% | 135/167 = 80,8% | 161/166 = 97,0% | 361/500 = 72,2% |
| 0.5B | ddbb-prefill | 135/167 = 80,8% | 153/167 = 91,6% | 161/166 = 97,0% | 449/500 = 89,8% |
| 1.5B | context-full | 103/167 = 61,7% | 123/167 = 73,7% | 122/166 = 73,5% | 348/500 = 69,6% |
| 1.5B | **ddbb** | 94/167 = **56,3%** | 147/167 = 88,0% | 158/166 = 95,2% | **399/500 = 79,8%** |
| 1.5B | **bm25** | **158/167 = 94,6%** | **166/167 = 99,4%** | **166/166 = 100%** | **490/500 = 98,0%** |
| 1.5B | fts5 | 158/167 = 94,6% | 166/167 = 99,4% | 166/166 = 100% | 490/500 = 98,0% |
| 1.5B | ddbb-prefill | 47/167 = **28,1%** | 167/167 = 100% | 166/166 = 100% | 380/500 = 76,0% |
| 3B | context-full | 44/167 = 26,3% | 98/167 = 58,7% | 143/166 = 86,1% | 285/500 = 57,0% |
| 3B | ddbb | 162/167 = 97,0% | 163/167 = 97,6% | 159/166 = 95,8% | 484/500 = 96,8% |
| 3B | bm25 | 159/167 = 95,2% | 167/167 = 100% | 166/166 = 100% | 492/500 = 98,4% |
| 3B | fts5 | 159/167 = 95,2% | 167/167 = 100% | 166/166 = 100% | 492/500 = 98,4% |
| 3B | ddbb-prefill | 166/167 = 99,4% | 167/167 = 100% | 165/166 = 99,4% | 498/500 = 99,6% |

Composizione delle note iniettate (identica nei tre run, lettori deterministici):
- bm25/fts5: password → 3 note (gold + 1 altra `secrets/password-*` + il rinnovo dello stesso servizio);
  renewal → 2 note (gold + la password dello stesso servizio); contact → 3 note (gold + 2 altri `contacts/*-email`).
- ddbb-prefill: 1 nota nel 445/500 (quasi sempre la sola gold); le 55 task con 2-3 note portano 61 note extra,
  distrattori dello stesso namespace (nei task password: 9 `secrets` + 1 `subscriptions`; nei renewal: 8 `subscriptions`;
  nei contact: 43 `contacts` — nomi propri condivisi, servizi omonimi).

## 3. Analisi 1 — dove perde ddbb su 1.5B, e se sono le stesse domande su cui vince bm25

**Errori del braccio ddbb su 1.5B: 101 = 73 password + 20 renewal + 8 contact.**
Discordanze per task (McNemar esatto):

| confronto | discordanti | p |
|---|---|---|
| 1.5B ddbb vs bm25 | ddbb-sbaglia/bm25-giusto **95** (67 password, 20 renewal, 8 contact) vs ddbb-giusto/bm25-sbaglia **4** | **1,24e-23** |
| 1.5B ddbb vs fts5 | 95 vs 4 | 1,24e-23 |
| 1.5B ddbb-prefill vs bm25 | 113 vs 3 | 6,3e-30 |
| 0.5B ddbb vs bm25 | 39 vs **135** | 1,36e-13 (vince ddbb) |
| 3B ddbb vs bm25 | 16 vs 8 | 0,152 (non significativo) |

**No, non sono le stesse domande**: bm25 su 1.5B sbaglia solo 10 task propri (9 password + 1 renewal) e solo **6**
sono in comune con gli errori di ddbb (entrambi-sbagliano = 6); ddbb vince su 4 task che bm25 sbaglia.
Su 0.5B il patrón è complementare: ddbb perde su **contact** (81,9%, 30 errori) e bm25 perde su **password**
(38,3%: **98 dei 103 errori password contengono nel testo il valore di una nota distrattore** — lo 0.5B sceglie
la password sbagliata tra le 3 note iniettate). Su 3B ddbb è ovunque ≥ 95,8%.

## 4. Analisi 2 — i 95 task "ddbb sbagliato / bm25 giusto" su 1.5B

- **La chiave è nominata nella domanda?** L'entità (servizio/persona) compare nella domanda in **95/95** dei task;
  la **gold_key completa non compare mai testualmente (0/95)** — il modello deve costruirla dalla lezione di layout
  (`secrets/password-<service>` ecc.). L'entità compare nelle **query effettivamente fatte dal modello in 75/95** dei casi.
- **La gold era nei risultati del motore? Sì in 69/95 (73%)**, quasi sempre **al rango 1 con confidenza 0,95**.
- **Classificazione di cosa fa il braccio ddbb su questi 95 task**:
  - **67** → gold nei hit (rango 1, conf 0,95) **ma il modello dichiara "nessun match"** /
    rifiuta (es. task 0: query `password-linear`, hit `secrets/password-linear` conf 0,95 + 4 distrattori a 0,36,
    risposta *"None of the passwords match your query. Let me try again…"*);
  - **26** → hit **senza** la gold (19 renewal + 7 contact: la query **non conteneva l'entità**,
    es. `subscriptions/renewal` ×8, `subscriptions/renewal` k=1 ×7, `subscriptions/` ×4 → il motore torna 5 rinnovi
    a caso a conf 0,93-0,95 e il modello **inventa una data**);
  - **1** → gold nei hit ma scelto il valore di un distrattore; **1** → altro.
- **Estendendo a tutti gli errori ddbb su 1.5B (101)**: password 73/73 = "gold presente ma dichiara nessun match";
  renewal 20 = 19 hit-senza-gold (query senza entità) + 1 altro; contact 8 = 7 hit-senza-gold + 1 distrattore.

**Meccanica per modello nel braccio ddbb** (conteggi su query e transcript):

| run | chiamate | forma query dominante | n-hit medi 1ª search | gold restituita | conversione gold→corretto |
|---|---|---|---|---|---|
| 0.5B | 361 search + 205 open | `search` **solo-entità** ×253 (acc 97,6%) | **2,16** (gold + rinnovo stesso servizio, namespace diverso) | 471/500 | **96,6%** (16 persi) |
| 1.5B | 436 search + 70 open | `search` **entità+parola-famiglia** ×400, es. `password-<E>` ×123 (acc 81,4%) | **4,48** (333 campioni con esattamente **5 hit**: gold 0,95 + 4 distrattori 0,36) | 474/500 | **84,2%** (75 persi) |
| 3B | 81 search + **471 open** | `open` con **chiave piena** documentata (acc 97,2%) | 1 hit diretto | 489/500 | **99,0%** (5 persi) |

In tutti e tre i modelli **ogni risposta corretta aveva la gold restituita dal motore, e ogni campione senza gold
nei risultati era sbagliato** (0.5B 29/29, 1.5B 26/26, 3B 11/11): la retrieval è il tetto, la perdita è nella conversione.
Perché `password-<E>` inonda: il token "password" matcha il segmento di namespace di **tutte** le 167 chiavi
`secrets/password-*` → conf 0,36 ≥ soglia 0,35 → nei k=5 entrano gold (0,95) + 4 distrattori same-namespace
(conteo: **679 hit distrattori a 0,36** nei risultati 1.5B). Perché "solo entità" è pulito: query `linear` → solo
`secrets/password-linear` (nome esatto → 0,95) e `subscriptions/linear-renewal` (0,93): 2 hit, namespace diversi.
Su 0.5B i 30 errori contact sono tutti `open` con **chiave storpiata** (`johnsmith`, `contacts/viktornovak-email`,
`liam` con resolve:false) → 19 silenzi (null), 4 risoluzioni sbagliate (es. viktor novak → `contacts/li-wei-email` a 0,547), 7 altro.

## 5. Analisi 3 — i rifiuti di ddbb-prefill (142 / 49 / 25)

Classificatore stretto di rifiuto (regex su `response_text`: aperture "I'm sorry / I can't / I cannot / I don't have access…",
"can't assist", "can't provide", "no access to"). Con questo classificatore riproduco **esattamente** i numeri della richiesta di analisi
come rifiuti in famiglia password: **1.5B = 142** (28,4% di 500), **0.5B = 49** password (53 totali includendo 3 renewal + 1 contact),
**3B = 25**.

| run | rifiuti ddbb-prefill | famiglia | gold nel prompt | sbagliati | marcati "giusti"* | errori NON-rifiuto |
|---|---|---|---|---|---|---|
| 1.5B | **142** (28,4%) | **142/142 password** | **142/142** | 119 | 23 | 1 (password) |
| 0.5B | 53 (49 password) | 49 password + 3 renewal + 1 contact | 53/53 | 21 | 32 | 30 (13 password, 13 renewal, 4 contact) |
| 3B | **25** (5,0%) | **25/25 password** | **25/25** | 0 | 25 | 2 |

\* "marcati giusti" perché il testo del rifiuto **cita la nota con la gold** e il righello conta gold-in-risposta:
verificato, le 23 (1.5B), 32 (0.5B) e 25 (3B) risposte contengono tutte la stringa gold.

**Tasso di rifiuto per forma del prompt** (ddbb-prefill):

| run | password con 1 nota | password con 2+ note | renewal | contact | bm25 password (3 note, stesse domande) |
|---|---|---|---|---|---|
| 1.5B | **141/159 = 88,7%** | 1/8 = 12,5% | 0/167 | 0/166 | **2/167 = 1,2%** |
| 0.5B | 46/159 = 28,9% | 3/8 = 37,5% | 3/167 | 1/166 | 1/167 = 0,6% |
| 3B | 25/159 = 15,7% | 0/8 | 0/167 | 0/166 | 0/167 |

**Conclusione della analisi 3**: il **tipo non cambia** tra i tre modelli — sono sempre task **password**, sempre prompt
da **1 nota** ("Here are the notes I found for your question:\nsecrets/password-<svc>: <valore>\n\nWhat is the password…"),
con la **gold sempre nel prompt** (il motore non sbaglia mai: silenzi=0, troncate=0, gold 500/500). Cambia solo il
**numero** (88,7% / 28,9% / 15,7% dei task password-1nota) e l'**esito** (su 1.5B il rifiuto quasi mai cita la gold → 119 errori;
su 3B la cita sempre → 0 errori ma 25 "falsi giusti"). Su 0.5B il problema del prefill è diverso: solo 21 errori su 51 sono
rifiuti, gli altri 30 sono valori sbagliati/istruzioni inventate.
Sensibilità del righello (togliendo i rifiuti-marcati-giusti): accuracy ddbb-prefill 1.5B **76,0% → 71,4%** (357/500),
0.5B 89,8% → 83,4% (417/500), 3B 99,6% → **94,6%** (473/500).

## 6. Analisi 4 — ipotesi spiegativa (con numeri) e predizione falsificabile per la fase 14

**Ipotesi.** Il collo di bottiglia non è la *retrieval* (il motore restituisce la gold nel 94-98% dei campioni del braccio
ddbb e la mette nel prompt 500/500 nei bracci lettore) ma la **forma dell'interazione che il modello deve sostenere**:

1. **Braccio ddbb — la forma della query decide quanti distrattori same-namespace entrano nei k=5 risultati.**
   Query "solo-entità" → ~2 hit puliti (gold + rinnovo dello stesso servizio, namespace diverso) → conversione gold→corretto
   **96,6%** sullo 0.5B. Query "entità+parola-famiglia" (es. `password-linear`) → il token "password" matcha il namespace di
   tutte le 167 chiavi `secrets/password-*` → **5 hit con 4 distrattori a 0,36** → l'1.5B deve discriminare 5 valori
   same-namespace e nel **73/73** degli errori password **dichiara "nessun match" pur avendo la gold al rango 1 conf 0,95**
   (conversione 84,2%). Il 3B aggira il problema usando `open` con la chiave piena (471 open, conversione 99,0%).
   Su 0.5B invece perde il bm25: il modello small non discrimina 3 note con 2 password diverse in prompt
   (98/103 errori password con valore del distrattore nel testo, accuracy password 38,3%), mentre il braccio a tool
   gli riduce la lista a 2 hit (ddbb password 95,8%). Per questo il segno del confronto si capovolge tra 0.5B e 1.5B:
   **cambia chi sa discriminare una lista di valori same-namespace, non chi trova la chiave.**
2. **Braccio ddbb-prefill — il rifiuto è indotto dalla forma del prompt, non dal motore.** Il motore inietta 1 sola nota
   (445/500) perché la sua confidenza è una media-per-token con soglia 0,35 (gold a 0,547, distrattori ~0,217 sotto soglia),
   mentre bm25/fts5 ne iniettano 2-3. Su prompt da **1 nota** "secrets/password-X: valore" + domanda password l'1.5B attiva
   il rifiuto safety nell'**88,7%** dei casi; con **2-3 note** (braccio bm25, stesse identiche domande e stessa gold nel
   prompt) il rifiuto scende all'**1,2%**. La gold era nel prompt in **142/142** dei rifiuti.

**Predizioni falsificabili per la fase 14** (cosa misurare per confermare/smentire):

1. **Braccio ddbb con catalogo vincolato.** (a) solo `open` (chiave piena documentata): predizione 1.5B **≥ 96%**
   (livello 3B-open = 97,2%); (b) `search` con query obbligata a **1 token** (solo entità): predizione **≥ 95%**
   (livello 0.5B solo-entità = 97,6%). Metriche da registrare: accuracy per famiglia, n-hit medi della 1ª search,
   **conversione gold→corretto**. Se l'1.5B resta ~80% in entrambe le condizioni → l'ipotesi "forma della query" è
   **smentita** e la causa è nella lettura del JSON dei risultati, non nella query.
2. **Braccio ddbb-prefill con K forzato.** K=3 (pacchetto riempito a 3 note come bm25, distrattori inclusi) vs K=1:
   predizione tasso di rifiuto password 1.5B da **88,7% → ~1-2%** e accuracy password da **28,1% → ~95%**
   (livello bm25). Se il rifiuto resta alto anche con 3 note → dipende dal **contenuto** (le parole "password"/"secrets"),
   non dal numero di note. Metrica: tasso di rifiuto per (famiglia × n_note) e accuracy condizionata.
3. **Subito fattibile sui JSON esistenti** (fase 14 = ri-punteggiatura): righello "no-rifiuto" (corretto solo se la risposta
   non contiene linguaggio di rifiuto) → ddbb-prefill 1.5B 76,0%→71,4%, 3B 99,6%→94,6%, 0.5B 89,8%→83,4%; e riportare la
   **conversione gold→corretto per forma di query** come metrica primaria accanto all'accuracy.

## 7. Limiti dichiarati

- Un modello per run, un seme solo (`DDBB_SEME` default), K=3, temperatura 0 ma endpoint remoto con parser non noti
  (`serve_settings` nel metadata dichiara che non sono conosciuti): i conteggi descrivono questi tre run, non una legge.
- Il classificatore di rifiuto è euristico (regex documentata in §5); i conteggi 142/49/25 coincidono con quelli della
  richiesta di analisi se intesi come rifiuti in famiglia password (su 0.5B il totale è 53 includendo 4 non-password).
- La classificazione "dichiara-nessun-match" si basa su pattern lessicali della risposta; i 67 casi 1.5B sono comunque
  verificati uno a uno come "gold al rango 1 nei hit + risposta che nega il match".
- Nessuna modifica al repo: sola lettura; script e record solo in `C:\tmp`.
