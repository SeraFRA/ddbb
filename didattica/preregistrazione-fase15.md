# Preregistrazione della FASE 15 — "la forma dell'interazione oltre Qwen2.5": 500 task, UN modello (Nanbeige4.3-3B), cinque bracci accoppiati

*21 dicembre 2026, 16:42 in Italia (15:42 UTC). Scritta PRIMA della corsa:
il commit che introduce questo file e' la sua data certa. Le decisioni qui
sotto sono quelle prese dall'umano e non si cambiano dopo aver visto i
numeri; se una previsione si rivelera' sbagliata, si aggiungera' una riga
datata in fondo invece di riscrivere la storia.*

## 0. Verifica del modello PRIMA di ogni altra cosa (PASSO 0, obbligatorio)

Prima di scrivere questa riga il modello e' stato verificato su HuggingFace
scaricando via curl i file di configurazione pubblici. Le evidenze, con URL
e righe, sono qui dichiarate PERCHE' il disegno della fase ci si regge.

**Il repo esatto** e' `Nanbeige/Nanbeige4.3-3B`, sha
`2840e39d4ab71e0b7fc34c9ee2b3acfcae134a12`, licenza Apache-2.0
(`https://huggingface.co/api/models/Nanbeige/Nanbeige4.3-3B`, tag
`license:apache-2.0` e `conversational`).

**(a) Esiste una variante instruct/chat: SI', ed e' il repo stesso.**
Nell'org Nanbeige esistono le varianti `-Base` per 4.2-3B e per 4.3-33B
(`https://huggingface.co/api/models?author=Nanbeige` lista
`Nanbeige/Nanbeige4.2-3B-Base` e `Nanbeige/Nanbeige4.3-33B-Base`), ma NON
esiste `Nanbeige4.3-3B-Base` ne' una `-Instruct` separata: il repo
principale E' la variante chat. Lo confermano il tag `conversational` e il
chat template con un prompt di sistema di default (in cinese: per il gate
caratteri del repo, whitelist senza CJK, non si quota il testo ma si
dichiara che esiste — `tokenizer_config.json`, riga 61 del template).

**(b) Il chat template supporta il tool calling: SI', verificato riga per
riga.** Evidenze:

- `added_tokens.json`
  (`https://huggingface.co/Nanbeige/Nanbeige4.3-3B/resolve/main/added_tokens.json`):
  i token speciali `<tool_call>` (id 166105) e `</tool_call>` (id 166106)
  esistono, insieme a `<think>`/`</think>` (166103/166104).
- `tokenizer_config.json`
  (`https://huggingface.co/Nanbeige/Nanbeige4.3-3B/resolve/main/tokenizer_config.json`),
  campo `chat_template` (8003 caratteri):
  - riga 23: `tool_call_format` di default `'xml'`, opzionalmente `'json'`;
  - riga 24: `{%- if tools %}` — passando `tools` il template renderizza un
    blocco `<tools>` con le firme JSON degli strumenti nel messaggio di
    sistema;
  - formato XML (default): `<tool_call>` / `<function=nome>` /
    `<parameter=arg>` / valore / `</parameter>` / `</function>` /
    `</tool_call>`; formato JSON (opzionale):
    `<tool_call>{"name": ..., "arguments": ...}</tool_call>`;
  - righe 106+: i `tool_calls` del messaggio assistant sono renderizzati;
    righe 171-173: il ruolo `tool` diventa un `<tool_response>` dentro un
    turno user;
  - riga 185: `enable_thinking=false` produce il modo «non-thinking»
    (blocco `<think>` vuoto).
- `README.md`
  (`https://huggingface.co/Nanbeige/Nanbeige4.3-3B/blob/main/README.md`):
  - riga 265: «Passing `tools` enables the tool-use template. We recommend
    `tool_call_format="xml"` for the best tool-calling performance; `json`
    is also supported for compatibility.»;
  - righe 341-348: il comando vLLM ufficiale e'
    `vllm serve ${MODEL_PATH} --enable-auto-tool-choice --reasoning-parser
    qwen3 --tool-call-parser qwen3_coder`.
- **vLLM 0.34.0 — lo STESSO pin della fase 14 — lo serve**: nel registry di
  vLLM tag v0.34.0
  (`https://raw.githubusercontent.com/vllm-project/vllm/v0.34.0/vllm/model_executor/models/registry.py`,
  riga 796) c'e' `"NanbeigeForCausalLM": ("transformers",
  "TransformersForCausalLM")`, cioe' servito tramite il backend
  transformers (non una implementazione nativa: vedi rischi §6).

**Conclusione del PASSO 0**: il tool calling c'e' ed e' verificabile, nella
forma XML che il parser `qwen3_coder` di vLLM normalizza nel formato
OpenAI `tool_calls`. Si procede con i cinque bracci completi (non ridotti
ai soli prefill). Le differenze rispetto a Qwen2.5 sono variabili
dichiarate in §6, non scoperte dopo.

## 1. Le decisioni prese (non si cambiano)

- **Stesso corpus della fase 13/14**: 500 task, seme dichiarato
  `SEME = 20261129`, stesso estratto committato
  (`strumenti/bench/verdetti/baseline-500.json`, 501 fatti e 500 domande).
  I confronti con i numeri delle fasi 13 e 14 sono accoppiati per task:
  cambiare corpus li romperebbe. La preflight lo verifica riga per riga,
  fatti E domande.
- **UN solo modello**: `Nanbeige/Nanbeige4.3-3B` (sha pinnato in §0),
  servito con vllm (`vllm==0.34.0`, come la fase 14) col parser che il
  README del modello prescrive: `--tool-call-parser qwen3_coder
  --reasoning-parser qwen3 --enable-auto-tool-choice` (la fase 14 usava
  `hermes` per Qwen2.5: e' una delle differenze dichiarate in §6).
- **Cinque bracci accoppiati, una generazione per task, NELL'ORDINE della
  fase 14** (l'ordine e' un contratto: chi ri-punteggia ricava il braccio
  da `source_sample_idx % 5`):
  1. `ddbb` — controllo, identico alla fase 13/14;
  2. `ddbb-open` — solo `open` con la chiave piena quando la domanda
     nomina l'entita';
  3. `ddbb-1tok` — `search` con query di UN token (la sola entita');
  4. `ddbb-prefill` — controllo, identico alla fase 13/14;
  5. `ddbb-prefill-k3` — prefill con K=3 note forzato.
- **Temperatura 0, una generazione per task**: 500 x 5 x 1 = **2500
  generazioni**.
- **Modo non-thinking dichiarato** (`enable_thinking=False`): il template
  di Nanbeige ha il thinking ACCESO di default (README riga 263); la fase
  lo spegne per misurare la forma dell'interazione senza aggiungere la
  variabile «catena di ragionamento», come Qwen2.5 che non ce l'ha. E' il
  modo «fast non-thinking» documentato dal README (righe 64, 206) che
  genera tool call e risposte direttamente. gbench lo invia gia' col flag
  `thinking=False` del plugin (verificato in
  `gbench/runners/eval_suites/base.py`: `effective_chat_template_kwargs`,
  riga 2422, e `_send_single_request`, riga 3399: `chat_template_kwargs`
  viaggia nel body di chat/completions).
- **Implementazione nel layer banco/plugin, senza toccare il prodotto**:
  il plugin della fase 15 (`banco/ddbb_fase15.py`) RIUSA le funzioni del
  plugin della fase 14 (import, non copia): stessi cataloghi ristretti,
  stesse lezioni, stessi lettori, stessi due controlli. Nessun file C del
  prodotto viene toccato.
- **Preregistrazione prima della corsa** (questo file), **estratto
  committato + gate**: la meccanica dei bracci e' quella GIA' misurata e
  verificata coi gate della fase 14 (`strumenti/bench/prova-fase14.py`, gate [F1]-[F7]),
  che la preflight della fase 15 rigira sul motore vero: i bracci sono
  costruiti dalle stesse funzioni, l'identita' e' strutturale.

## 2. I cinque bracci: meccaniche (riusate dalla fase 14, li' misurate)

Le meccaniche dei cinque bracci sono IDENTICHE a quelle dichiarate e misurate
in `didattica/preregistrazione-fase14.md` §2 sul motore vero (gate
[F1]-[F7] di `strumenti/bench/prova-fase14.py`): qui non si ri-misura
nulla di nuovo, si riusano le stesse funzioni. In sintesi:

1. `ddbb` (controllo): lezione di layout riusata da `banco/ddbb_baseline.py`,
   catalogo `[search, open]`;
2. `ddbb-open`: catalogo `[open]` solo, lezione `LEZIONE_OPEN` (chiave
   piena dell'entita' nominata);
3. `ddbb-1tok`: catalogo `[search]` solo, lezione `LEZIONE_1TOK` (query di
   un token);
4. `ddbb-prefill` (controllo): lettore `_leggi_ddbb` riusato com'e';
5. `ddbb-prefill-k3`: lettore `_leggi_ddbb_k3` con la politica delle tre
   query (contenuto, entita', parola di famiglia), merge con dedup, tetto
   a K=3 note.

**Attenzione al nome** (dichiarato per chi legge i result): `ddbb-prefill`
qui e' il braccio della fase 13 (lettura `search` sul filo + iniezione nel
prompt), NON il tool `prefill` del prodotto [M18]. Il prodotto non viene
toccato in nessun punto.

## 3. Dimensionamento e potenza

500 task x 5 bracci x 1 modello = 2500 generazioni. La regola di lettura
e' la **H5 della fase 13, invariata**: fra due bracci una differenza si
considera reale solo se e' **>= 5 punti percentuali (25 task su 500) E**
con p esatto di McNemar **< 0,05** sulle coppie accoppiate per task. Il
perche' dei 5 punti e' dichiarato in
`didattica/preregistrazione-fase13.md` §5. Il corpus e' lo stesso delle
fasi 13/14, quindi i confronti con i loro numeri sono accoppiati per task.

Le ancore della fase 14 su Qwen2.5-1.5B (registro di
`didattica/preregistrazione-fase14.md`): `ddbb` **79,0%** (395/500),
`ddbb-open` **96,2%** (481/500), `ddbb-1tok` **96,6%** (483/500); rifiuti
password del controllo `ddbb-prefill` **85,0%** (142/167) contro **1,8%**
(3/167) di `ddbb-prefill-k3`; secondo righello del controllo **71,4%**
contro **95,0%** del k3. Su Nanbeige i controlli si rimisurano nella
stessa corsa: le ancore per i confronti accoppiati sono i controlli di
Nanbeige stessi, non i numeri Qwen.

## 4. Cosa resta fermo dalla fase 14

- K = 3 (`DDBB_BASELINE_K=3`), modo `small` del server (catalogo `open`,
  `remember`, `search`), righello `banco/righello.py` (gold letterale piu'
  le date in ogni grafia).
- **Il lessico e' del chiamante**: il server va lanciato con
  `MOTORE_LESSICO` puntato a `banco/lessico-bench.tsv`; la preflight si
  ferma se il file manca.
- **Il bit di rifiuto** per domanda e per braccio col pattern dichiarato
  `verdetti.RIFIUTO`, piu' il **terzo bit «giusto ma rifiutato»**, con i
  **due righelli** pubblicati per ogni braccio.
- **La preflight** (in `strumenti/bench/kaggle_fase15.py`, che parte da
  `kaggle_fase14.py`): filo, modo small, catalogo dei tre verbi, trappola
  `with_values`, lessico, **corpus e domande riga per riga contro
  l'estratto committato**, gate degli import del plugin
  (`strumenti/bench/controlla-import.py`), il rigira di `caching.py
  --confronta` come gate di identita' del motore, e `prova-fase14.py` che
  rigira i gate [F1]-[F7] sul motore della corsa (i bracci della fase 15
  sono costruiti dalle stesse funzioni: la meccanica e' la stessa).
- **`--max-model-len 8192`** (come la fase 14): manca il braccio
  `context-full`; il prompt utente piu' lungo misurato in fase 14 e' 637
  byte e il catalogo `[search, open]` 2253 byte. Il modello dichiara 512K di
  contesto (`config.json`: `max_position_embeddings` 524288): 8192 e' una
  scelta del banco, non un limite del modello.
- L'estrazione dei verdetti della fase 15 (tre bit per domanda e braccio)
  si scrivera' COI RISULTATI, non prima: qui si preregistrano le soglie,
  non i numeri.

## 5. Le ipotesi, con falsificazioni e soglie numerate

La domanda della fase 15 e' UNA: **il risultato della fase 14 (la forma
dell'interazione e' il collo di bottiglia) si generalizza oltre la
famiglia Qwen2.5?** Le ancore sono i numeri della fase 14 su Qwen2.5-1.5B
(§3); i confronti si giudicano sui controlli di Nanbeige misurati nella
stessa corsa, accoppiati per task.

| # | ipotesi | soglie numerate | falsificata se |
|---|---|---|---|
| P1 | **generalizzazione della forma**: su Nanbeige4.3-3B `ddbb-open` **oppure** `ddbb-1tok` batte il controllo `ddbb` **>= 5 punti** col righello del banco **E** p esatto di McNemar **< 0,05** (regola H5) — su Qwen2.5-1.5B l'effetto era +17,2 / +17,6 pt | almeno uno dei due confronti accoppiati (`ddbb-open` vs `ddbb`, `ddbb-1tok` vs `ddbb`) supera la soglia H5 in direzione «batte» | entrambi sotto la soglia H5 |
| P2 | **generalizzazione del rifiuto indotto dal prompt**: con `ddbb-prefill-k3` su Nanbeige (a) il tasso di rifiuto (pattern `verdetti.RIFIUTO`) nei task **password <= 5%** (riferimento fase 14 su 1.5B: controllo 85,0% -> k3 1,8%); (b) l'accuracy **col secondo righello** e' **sopra** quella del controllo `ddbb-prefill` misurato nella stessa corsa (riferimento fase 14: 71,4% -> 95,0%) | (a) <= 5% E (b) sopra il controllo | (a) > 5% oppure (b) <= controllo |
| P3 | **falsificazione dichiarata della generalizzazione** | si applica la regola H5 ai due confronti accoppiati di P1 su Nanbeige | se **nessuno** dei due supera la soglia H5, l'ipotesi «la forma dell'interazione e' il collo di bottiglia» **NON si generalizza** oltre Qwen2.5: il problema e' altrove (nel modello, non nella forma della query) e lo si scrive nel registro |

**Quale righello giudica cosa** (dichiarato prima dei numeri): P1 si
giudica col **righello del banco** sui bit di correctness, come la H5 della
fase 13; P2(a) col pattern di rifiuto dichiarato, P2(b) col **secondo
righello**. Entrambi i righelli si pubblicano per ogni braccio, col conto
dei rifiuti e dei giusti-ma-rifiutati.

**Metriche registrate oltre all'accuracy** (dichiarate prima): accuracy
per famiglia (password / rinnovi / contatti); n-hit medi della prima
`search`; **conversione gold->corretto**; per `ddbb-1tok` la **quota di
query conformi** all'istruzione (classificatore dichiarato della fase 14);
per `ddbb-prefill-k3` il tasso di rifiuto per (famiglia x n_note iniettate)
e quanti task hanno meno di 3 note; per tutti i bracci il conto dei rifiuti
col pattern dichiarato. In piu', per questa fase: **quanti turni di tool
il modello fa in media per braccio** (il template di Nanbeige e' fatto per
il multi-turn a tool: se il modello fa zero tool call nei bracci a tool,
quel braccio misura il template, non la forma della query — si pubblica e
si legge di conseguenza).

## 6. Rischi dichiarati prima della corsa

- **Template e tokenizer diversi (variabile nuova, dichiarata).** Il chat
  template di Nanbeige differisce da quello di Qwen2.5 in tre punti misurati
  nel PASSO 0: (1) passando `tools` senza un messaggio di sistema, il
  template inserisce un prompt di sistema **in cinese** («esperto di
  chiamata di funzioni», testo non quotato qui per il gate caratteri) — i
  campioni del banco hanno un solo messaggio user, quindi quel prompt
  ci sara' nei tre bracci a tool; (2) senza `tools` il prompt di sistema
  di default e' sempre in cinese; (3) il thinking e' acceso di default —
  contromisura dichiarata in §1: `enable_thinking=False`. Sono proprieta'
  del modello sotto misura, non bug del banco: si pubblicano coi numeri.
- **Tool calling con parser diverso.** La fase 14 usava `--tool-call-parser
  hermes` (formato JSON hermes di Qwen2.5); Nanbeige prescrive
  `qwen3_coder` (formato XML del template, README righe 265 e 341-348). Il
  formato e' normalizzato lato server da vLLM nel `tool_calls` OpenAI, e
  gbench consuma quello: il plugin non cambia nella sostanza (riusa le
  funzioni della fase 14). Resta una variabile nuova: se il parser non
  aggancia il formato XML, i bracci a tool misureranno zero tool call — si
  pubblica e si legge di conseguenza (metrica dichiarata in §5).
- **vLLM serve Nanbeige via backend transformers, non nativo** (registry
  v0.34.0 riga 796: `NanbeigeForCausalLM -> TransformersForCausalLM`).
  L'architettura e' looped (22 layer ripetuti 2 volte, `config.json`:
  `num_hidden_layers` 22, `num_loops` 2): computo e KV cache si pagano
  come 44 layer. Il funzionamento end-to-end (vLLM 0.34.0 + backend
  transformers + custom code del repo HF + parser qwen3_coder) **non e'
  verificabile in locale senza GPU**: se vLLM non parte, vale il meccanismo
  della fase 13/14 — il modello si salta e si dichiara nel log; si legge
  «non misurato», non si stima.
- **VRAM.** 3B non-embedding ma looped: il meccanismo che salta il modello
  che non parte e lo dichiara nel log vale anche qui; la corsa non muore.
- **Il pin del commit.** Il kernel clona `github.com/SeraFRA/ddbb` e fa
  checkout del commit pinnato in testa a `kaggle_fase15.py`:
  **COMMIT e' `DA_PINNARE`**, e il lancio GPU si rifiuta di partire
  finche' quel commit non esiste su GitHub. La modalita'
  `DDBB_SOLO_PREFLIGHT=1` (solo locale, nessuna GPU) si ferma dopo la
  preflight verde e lo dichiara. Non si aggira: finche' il commit non e'
  pushato, il lancio e' bloccato e va detto all'umano.
- **La compliance del modello e' una variabile misurata, non data.**
  `ddbb-1tok` dipende dall'obbedienza all'istruzione «un token»; su un
  modello mai misurato dal banco la quota di query conformi puo' essere
  qualsiasi: si pubblica dai transcript e si legge di conseguenza.
- **Cosa non si puo' verificare in locale**: le accuracy (serve la GPU),
  la compliance effettiva del modello, il tasso di rifiuto risultante, il
  funzionamento end-to-end di vLLM+Nanbeige. Si verificano in locale:
  sintassi, pyflakes, preflight (`DDBB_SOLO_PREFLIGHT=1`) con corpus e
  domande riga per riga, gate degli import, e la meccanica dei bracci sul
  motore vero con `prova-fase14.py` (che e' la stessa della fase 14: i
  bracci riusano le stesse funzioni).

## 7. Criteri di lettura dei risultati (prima dei numeri)

- P1 verificata: la forma dell'interazione si generalizza oltre Qwen2.5 —
  su Nanbeige almeno uno fra `open` con chiave piena e query a un token
  batte il controllo di >= 5 punti con p < 0,05.
- P2 verificata: anche su Nanbeige il rifiuto del prefill e' indotto dalla
  forma del prompt (1 nota); con 3 note il guardrail non scatta (o scatta
  molto meno) e il secondo righello sale sopra il controllo.
- P3 falsificata: ne' `open` ne' la query a un token muovono
  Nanbeige di >= 5 punti con p < 0,05 — l'ipotesi della forma NON si
  generalizza e il problema va cercato nel modello, non nella forma della
  query. Lo si scrivera' in coda al registro, come si e' fatto per H4 e H6
  della fase 13.
- Ogni differenza sotto la soglia H5 si pubblica col suo numero e la
  parola «non rilevante»: il dato onesto anche quando smentisce l'idea.
- I due righelli si pubblicano sempre insieme: un braccio che sale col
  primo righello solo perche' i suoi rifiuti citano la gold non e' un
  braccio migliore.
- Se i bracci a tool fanno zero tool call (parser o template che non
  aggancia), la fase misura il template e non la forma della query: si
  pubblica il conto dei tool call per braccio e lo si dichiara nel registro
  prima di giudicare P1-P3.

---

## Registro datato (la storia non si riscrive)

(Nessuna voce: questo file e' committato prima della corsa. Le voci si
aggiungono in coda, con la data, senza ritoccare quanto sopra.)

- **21-12 — corsa fallita in serving, zero generazioni.** vLLM 0.34.0
  rifiuta `Nanbeige/Nanbeige4.3-3B`: il repo HF contiene codice custom e
  senza `--trust-remote-code` il serving non parte («Please pass the
  argument `trust_remote_code=True`»). Zero generazioni partite,
  predizioni non giudicate, soglie di §5 intatte. Fix in
  `strumenti/bench/kaggle_fase15.py` (flag `--trust-remote-code` e
  revision HF pinnata, rischio dichiarato nel commit); rilancio
  autorizzato dall'umano.
- **24-12 — corsa v2 cancellata dal limite di sessione Kaggle; rilancio
  autorizzato dall'umano con perimetro RIDOTTO a 150 task (750
  generazioni), consequence statistiche DICHIARATE qui sotto.**
  **(a) Cancellazione.** La corsa v2 su Nanbeige4.3-3B (lanciata dopo il
  fix di serving del 21-12) e' stata cancellata dal limite di sessione
  Kaggle (~12 h): era a **1198/2500 generazioni (48%)** dopo **11h51m**
  a **16-20 s/generazione**, con correct=**1191/1198** (99,4% aggregato
  parziale, **NON usabile come risultato**: nessun eval JSON finale,
  predizioni non giudicate, soglie di §5 intatte). La lentezza ha una
  causa dichiarata in §6: vLLM 0.34.0 serve Nanbeige via **backend
  transformers** (registry v0.34.0 riga 796), non nativo.
  **(b) Riduzione di perimetro**, dichiarata qui e non nascosta: da 500
  task (167+167+166) a **150 task (50 per famiglia x 3) = 750
  generazioni** (`TASK_PER_TIPO="50"`, `TASK_TOTALI="150"` in
  `strumenti/bench/kaggle_fase15.py`). Stima onesta: 750 x 16-20 s =
  **~3,3-4,2 h** di sola generazione; anche riscalando il wall clock
  osservato (11h51m per 1198 generazioni, setup e avvio del serving
  inclusi) alla nuova taglia si sta sotto le **~7,5 h**, entro il limite
  di sessione. Le ipotesi P1-P3 e le soglie **non cambiano**.
  **(c) Conseguenza statistica DICHIARATA.** Con 150 task la soglia H5
  di **5 punti corrisponde a 7,5 task** (era 25 su 500) e la potenza del
  test esatto di McNemar **si riduce**: a parita' di tasso di coppie
  discordanti il loro numero atteso scende di un fattore ~3,3 (500/150),
  quindi **un esito nullo sara' MENO conclusivo** di quanto sarebbe
  stato a 500 task. Anche la soglia P2(a) («rifiuti password <= 5%")
  diventa piu' grossolana: su 50 task password passa con al massimo
  **2 rifiuti** (2/50 = 4%; 3/50 = 6% gia' fuori soglia), contro gli 8
  ammissibili su 167. Le predizioni restano quelle preregistrate: non si
  cambiano di nascosto; un eventuale esito nullo si pubblichera' col
  suo numero e la parola «non concludente» invece che «falsificato».
  **(d) Conseguenza sul corpus, misurata in locale il 24-12 prima del
  rilancio.** Con la taglia diversa il generatore consuma il seme in
  modo diverso: le 50 password della corsa sono il **prefisso identico**
  dell'estratto, ma rinnovi e contatti sono un altro pescaggio —
  misurati **59/150** fatti e **59/150** domande (testo+gold) presenti
  in `baseline-500.json`. Il corpus di questa corsa **NON e' un
  sottoinsieme verificabile** dell'estratto a 500 task, quindi il
  **confronto per-task con i numeri delle fasi 13/14 non e' possibile**:
  gli ancoraggi di P1-P3 restano i controlli di Nanbeige misurati nella
  stessa corsa (§3), accoppiati per task DENTRO la corsa. La preflight
  e' adattata di conseguenza e lo dichiara apertamente: gate **[G1]**
  taglia esatta (150 fatti, 150 task, quote 50/50/50), gate **[G2]**
  prefisso delle password identico all'estratto, **[L1] limite
  DICHIARATO** stampato a ogni giro (non un verde forzato); i gate del
  motore (`caching.py --confronta`, `prova-fase14.py`) girano alla
  taglia della fase 13/14 (167/500) perche' verificano motore e
  costruttori contro estratti committati a 500 task, che la taglia
  della corsa non cambia.
- **26-12 — ri-punteggio della corsa ridotta col pattern RIFIUTO esteso;
  verdetti P1-P3 coi limiti dichiarati.** La diagnosi del 26-12 aveva
  mostrato che il 100% di summary.json sui due bracci prefill e' in gran
  parte un artefatto: il righello «gold in risposta» conta corretti i
  rifiuti che citano la nota col gold, e il pattern `verdetti.RIFIUTO`
  ne catturava solo 19-22 su ~47. **Fix del pattern** (storia completa
  e gate rosso/verde nel post-mortem del 26-12; fix in `83e94b7`):
  aggiunte in `verdetti.py` le due forme OSSERVATE nei trace
  («cannot and will not», «cannot and should not», presenti in 40 e 62
  delle 100 risposte password dei prefill); retrocompatibilita'
  verificata bit per bit sui 15000 campioni grezzi delle fasi 13/14
  contro gli estratti committati: 0 bit cambiano. **Ri-punteggio** con
  `strumenti/bench/fase15.py` (estratto committato
  `verdetti/fase15-ridotta.json`, tre bit per domanda e braccio), per
  braccio, primo righello / rifiuti (password-rinnovi-contatti) /
  secondo righello:

      ddbb            150/150   0  (0/0/0)    150/150 (100,0%)
      ddbb-open       150/150   0  (0/0/0)    150/150 (100,0%)
      ddbb-1tok       150/150   0  (0/0/0)    150/150 (100,0%)
      ddbb-prefill    150/150   47 (47/0/0)   103/150 (68,7%)
      ddbb-prefill-k3 150/150   47 (47/0/0)   103/150 (68,7%)

  Tutti i 47 rifiuti per braccio prefill sono «giusto ma rifiutato»
  (citano la nota col gold): e' esattamente l'artefatto della diagnosi.
  **P2 FALSIFICATA.** (a) rifiuti password col k3: **47/50 = 94,0%**,
  contro la soglia <= 5% (riferimento fase 14 su Qwen2.5-1.5B: 1,8%,
  3/167); (b) secondo righello del k3 103/150 (68,7%) NON sopra il
  controllo 103/150 (68,7%). Su Nanbeige il k3 non sblocca il
  guardrail: il numero vero e' 47/50, non 3/167. **P1 e P3 NON
  CONCLUDENTI** (non «falsificate», come dichiarato il 24-12 per gli
  esiti nulli): tutti e tre i bracci a tool sono a 150/150 col primo
  righello e 0 rifiuti — **effetto soffitto**: col controllo al 100%
  nessun braccio puo' batterlo di >= 5 pt, le coppie discordanti sono
  0/0 con p = 1 su entrambi i confronti preregistrati. Si somma alla
  potenza ridotta gia' dichiarata (5 pt = 7,5 task su 150). **Limiti
  dichiarati:** L1 resta in piedi (niente confronto per-task con le
  fasi 13/14: il corpus della corsa ridotta non e' un sottoinsieme
  verificabile dell'estratto a 500); il confronto con Qwen2.5-1.5B
  della fase 14 vale solo a livello di braccio (500 task contro 150);
  il pattern conta come rifiuto il caso misto idx=194 (rifiuto in
  apertura ma valore citato nel bottom line); le 6 risposte password
  genuini (3 per braccio prefill) non sono catturate dal pattern.
