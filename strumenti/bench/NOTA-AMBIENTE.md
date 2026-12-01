# NOTA D'AMBIENTE — fase 1 e fase 2 su Kaggle, cosa era rotto e cosa ho cambiato

Data: 01-12 (la corsa misurata è quella del 30-11/01-12, notebook
`francescoseragni/ddbb-benchmark`). Questo file è il racconto in italiano
del solo lavoro d'ambiente: nessuna scienza nuova, nessun numero nuovo.

---

## 1. Cosa mancava davvero (misurato, non ipotizzato)

Le due diagnosi di partenza erano: (a) `t_eval` morto per dipendenze Python
mancanti; (b) golden bloccato da bubblewrap. **La (b) è giusta, la (a) è
sbagliata**: i numeri dicono un'altra cosa, e vale la pena scriverla perché
la diagnosi comoda avrebbe fatto rifare la stessa corsa per niente.

### 1.1 `t_eval`: non mancavano i pacchetti — è morto il server vLLM

Dove sta la prova:

- `kaggle-output/results/11-30-213501/logs/server_Qwen2.5-0.5B-Instruct_hf.log:5690`
  ```
  torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 304.00 MiB.
  GPU 0 has a total capacity of 14.56 GiB of which 194.81 MiB is free.
  Including non-PyTorch memory, this process has 12.75 GiB memory in use.
  Process 564 has 1.62 GiB memory in use.
  ```
  e subito dopo, `:5698`, `vllm.v1.engine.exceptions.EngineDeadError`, con
  l'API server che risponde `500` e poi smette di ascoltare. Ora dell'evento:
  `21:40:53`, cioè **5 minuti dopo** l'avvio del server (`21:35:44`).
- `kaggle-output/results/11-30-213501/eval_t_eval_Qwen2.5-0.5B-Instruct_hf.json`:
  `failed_requests: 7057` su `total_questions: 8716`,
  `request_harness_errors: {"endpoint_failure": 7057}`,
  `response_health: {"ok": 1621, "truncated": 31, "looping": 7, "request_failed": 7057}`.
  Nei `sample_traces` l'errore è sempre lo stesso, e non è un errore di
  modello: `ClientConnectorError: Cannot connect to host 127.0.0.1:8000`.
- `file_status`: `instruct`, `plan_str`, `plan_json` = `success`; da
  `reason_str` in poi tutto `failed`. Cioè: **1666 risposte sono state
  generate e scorate** prima che il server morisse.

Quindi le dipendenze non c'entrano, per due motivi indipendenti:

1. Se `sentence-transformers` o `networkx` fossero mancati, `t_eval` non
   avrebbe risposto "nessuna risposta dall'endpoint": si sarebbe **fermato
   prima della prima richiesta** con `infra_required`, perché il controllo è
   esplicito e a inizio corsa (`gbench/third_party/eval_suites/t_eval.py:128-131`
   `REQUIRED_PACKAGES`, `:149` `missing_packages`, `:545-546` l'hard-error).
2. La cella 1 del notebook le installava già (`pip install -q gbench
   transformers vllm sentence-transformers networkx`), senza pin.
   Nel log del notebook non c'è **nessuna** occorrenza di `INFRA REQUIRED`
   né di `missing_packages`.

Cosa ha svuotato la GPU: l'embedder dei giudici. Il risultato lo registra
lui stesso, in `t_eval_embedder`:

```json
{"en": {"model": "sentence-transformers/all-mpnet-base-v2",
        "revision": "e8c3b32e...", "device": "cuda", "fallback": false}}
```

`device: cuda` vuol dire che l'embedder (~440 MB + il contesto CUDA di torch)
è finito **sulla stessa GPU** del server, che aveva prenotato il 90% della
VRAM (`metadata.json`: `gpu_memory_utilization: 0.9`, `num_gpus: 1`,
`vllm 0.34.0`). Su una T4 da 14.56 GiB restano ~1.4 GiB: il primo
`empty_strided_cuda` da 304 MiB non passa, `EngineCore` muore, e con lui la
corsa. Il "Process 564 has 1.62 GiB" nell'errore è esattamente quella
contesa. La documentazione lo dice come rischio noto
(`docs/evals/t_eval.md:113-116`: l'embedder carica sulla GPU quando torch ne
vede una, e ripiega sulla CPU solo se il caricamento **fallisce**).

La stessa morte è avvenuta su tutte e tre le taglie: stesso binario, stesso
schema, stesso errore.

### 1.2 Golden: bubblewrap davvero assente

`kaggle-output/results/11-30-203017/summary.json` → `failures`:

> `code_canonical: python_exec needs the code sandbox: this suite executes
> model-written code and gbench requires bubblewrap for process isolation
> (GBENCH_SANDBOX=required, the default), but bubblewrap is not installed.`

È il ramo "non installato" di `gbench/runners/eval_suites/sandbox.py:139-143`
(non quello "installato ma bloccato" di `sandbox.py:129-137`): sul runtime Kaggle
`bwrap` proprio non c'era. Il golden set ha 16 controlli, `code_canonical` è
uno (`docs/golden-set.md:12,20`) e il suo matcher è `python_exec`, che esegue
codice scritto dal modello.

---

## 2. Cosa ho cambiato

Solo tre file. `gbench-study/` è gitignored (scrivo libero); in repo ho
toccato **un file solo**, `banco/ddbb_memory.py`, e solo per il suffisso.

### 2.1 `gbench-study/kaggle_fase1.py`

**Dipendenze, pinnate, con la fonte accanto a ciascuna:**

| pin | perché sta lì | fonte nel repo |
|---|---|---|
| `sentence-transformers==6.1.0` | giudici Plan/Reason/Retrieve/Understand: BERTScore canonica | `docs/evals/t_eval.md:98`; pin preso da `uv.lock:5526-5527` |
| `networkx==3.3` | matching ungherese dei piani | `docs/evals/t_eval.md:98`, `pyproject.toml:210-212`; pin da `uv.lock:3525-3526` |
| `vllm==0.34.0` | è la versione **misurata** ieri: senza pin la prossima corsa non è confrontabile | `kaggle-output/results/11-30-213501/metadata.json` → `engine.vllm_version` |
| `gbench==0.5.0.post1` | è la versione **di questo checkout**, quella che ha prodotto i risultati (i messaggi nel log combaciano alla lettera, per esempio l'errore del golden con `sandbox.py:139-143`) | `pyproject.toml:21` |
| `transformers` (nudo) | non pinnato di proposito: lo tira vLLM, e un pin nostro inchioderebbe la coppia transformers/torch a una build CUDA che sulla T4 non è quella | `pyproject.toml:68-74` |

I **nomi di import** sono quelli veri, letti dal codice e non dalla memoria:
t_eval controlla il modulo `sentence_transformers` (pip
`sentence-transformers`) e il modulo `networkx` (pip `networkx`)
— `gbench/third_party/eval_suites/t_eval.py:128-131`; e i giudici fanno
`from sentence_transformers import SentenceTransformer, util` in
`gbench/third_party/_teval_vendor/{planning,reason_retrieve_understand,review}_evaluator.py:26`
e `import networkx as nx` in `planning_evaluator.py:17` e
`reason_retrieve_understand_evaluator.py:15`.

**Preflight delle dipendenze** (nuova cella 1b): import secchi dei due moduli
+ stampa delle versioni risolte. Se mancassero, la corsa si ferma *subito*
con un messaggio che dice cosa installare, invece di bruciare un'ora.

**La vera correzione di `t_eval`: VRAM.** Ogni corsa ora passa
`--gpu-memory-utilization 0.80` (default 0.90; flag documentato in
`docs/cli-reference.md:94`), lasciando ~2.9 GiB per l'embedder, più
`PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` (consiglio che vLLM stesso
stampa nel suo errore OOM). Il device dell'embedder **non** viene forzato: se
la GPU lo regge, il risultato resta confrontabile con la leaderboard; se non
lo regge, gbench ripiega da solo sulla CPU e lo dichiara in
`t_eval_embedder.fallback`, che toglie la confrontabilità
(`docs/evals/t_eval.md:116-121`). L'ultima spiaggia, scritta nel commento:
`GBENCH_T_EVAL_DEVICE=cpu` (`t_eval.py:230`, `docs/evals/t_eval.md:116`),
sapendo che sulla CPU il Plan può cambiare punteggio (un pareggio di BERTScore
vale 0.4444 su GPU e 0.6667 su CPU, `docs/evals/t_eval.md:118-119`).

**Sandbox: la strada dichiarata.** Nuova funzione `_preflight_sandbox()`:

1. se `bwrap` manca, prova `apt-get install -y bubblewrap` (su Kaggle il
   notebook gira come root: i log di ieri scrivono in `/root/.cache`), poi
   `sudo -n ...` se esiste sia `sudo` sia `apt-get`;
2. **chiede a gbench** se bwrap *funziona* lì, con la sua stessa prova
   (`sandbox.sandbox_available()`, `sandbox.py:92`, che esegue
   `bwrap ... python -c print(1)`) — non con un'euristica mia: un bwrap
   installato ma bloccato (niente user namespace) conta come non disponibile,
   per contratto (`sandbox.py:129-137`);
3. se non isola, passa a `GBENCH_SANDBOX=none` (`docs/environment-variables.md:26`)
   **dichiarandolo in tre posti**: nel log, in `sandbox-decisione.txt` dentro
   `risultati-fase1.zip`, e nel riepilogo finale a fine notebook. Il rischio
   scritto nero su bianco: il codice del modello gira direttamente sull'host,
   **e il notebook Kaggle gira come root**.

Se invece nemmeno la prova si può eseguire (import di gbench rotto), **non**
si spegne il sandbox a naso: si resta su `required`, il che per contratto fa
**saltare** `code_canonical` con il motivo nel risultato. Un golden saltato
si legge; un golden unsandboxed per errore no.

**Verdetto a fine corsa** (nuova funzione `_verdetto`): legge il result JSON
appena scritto e stampa `status`, `failed_requests`, `accuracy` (o i
`*_withheld_reason`) — e per il golden `passed/failed/error_cases` più le
`failures`. Serve perché il 30-11 una corsa è morta a metà e ce ne siamo
accorti a casa: **exit 0 di gbench non vuol dire corsa sana.**

**Compilabilità.** Le magie `!pip` sono diventate `subprocess`, così lo script
è Python valido e si può gated con `python -m py_compile` prima di incollarlo
nei cell (prima non si compilava affatto: `SyntaxError` a riga 26).

### 2.2 `gbench-study/kaggle_fase2.py`

- Stessi pin di gbench/vLLM; **le dipendenze di t_eval qui non si installano**
  e il commento dice perché: questo braccio importa solo
  `gbench.runners.eval_suites.base.run_eval_suite`; sono i giudici Plan/Reason
  a volere sentence-transformers e networkx (`docs/evals/t_eval.md:98`). Chi
  corre le due fasi nello stesso notebook le trova già installate dalla
  cella 1 della fase 1.
- **Verifica degli env del braccio ddbb**: l'unica variabile è `DDBB_MCP_BIN`
  (letta dal plugin con `os.environ.get("DDBB_MCP_BIN", "mcp_server")`), e il
  notebook la imposta con un path assoluto. In più ora c'è una preflight che
  la verifica *facendo* quello che farà il plugin: apre il filo (un oggetto
  JSON per riga), manda `tools/list` e controlla che risponda. Niente altre
  variabili d'ambiente: gbench gira con `--remote-endpoint`, quindi non serve
  che l'ambiente di gbench sappia servire (vLLM gira come processo suo).
- `!git clone` / `!make` / `%cd` → `subprocess.run(..., check=True)`: in un
  notebook una magia fallita stampa e **prosegue**, e si paga la corsa per un
  albero che non c'è.
- `verdetto()` a fine corsa: `status`, campioni, `failed_requests`,
  `accuracy`, `chiamate_motore`.

### 2.3 `banco/ddbb_memory.py` (l'unico file di repo toccato)

Il suffisso `Answer concisely: just the value.` non è più appeso sempre: è
**opt-in, default spento** (`DDBB_ANSWER_SUFFIX=1` lo riaccende; accetta
`1/yes/true/on`). Il commento sopra la costante dichiara l'ipotesi e il test:

> l'1.5B ha fatto **20** chiamate al motore su 48 campioni del braccio ddbb
> (0.5B: 48; 3B: 110) — cioè **al più 28 campioni su 48 senza nessuna
> chiamata** (28 solo se ogni campione che chiama chiama una volta sola: il
> conto viene dal filo, non dai campioni, che il plugin non conta). Il test:
> stessa corsa, stesso seme, suffisso spento contro acceso; il numero che
> decide è `tool_chiamate` all'1.5B (20 oggi) con la sua accuracy.

Il risultato ora registra `suffisso_conciso: true|false`: senza, un numero sui
tool-call non si sa a quale prompt appartiene. Nient'altro in quel file.

---

## 3. Cosa NON ho potuto verificare (e perché)

Non ho GPU, non ho un runtime Kaggle, non ho una sessione del notebook. Quindi:

- **La correzione dell'OOM è una diagnosi misurata, non una cura provata.**
  Che 0.80 di VRAM basti (440 MB di embedder + ~1 GiB di contesto CUDA di
  torch, su 2.9 GiB liberi) è aritmetica plausibile, non un esperimento. Se
  non basta, si vedrà allo stesso modo di ieri — e il verdetto lo dirà subito.
- **`bubblewrap` su Kaggle**: non posso sapere se `apt-get` funziona né se il
  runtime concede user namespace non privilegiati. So solo che il 30-11 `bwrap`
  non era installato (ramo "not installed" del messaggio, non quello
  "blocked"). Per questo la prova gira **prima** delle corse e la scelta
  finisce nel log e nello zip.
- **`pip` con i pin**: che `gbench==0.5.0.post1` e `vllm==0.34.0` esistano
  sull'indice che vede Kaggle è un'inferenza (i risultati di ieri sono stati
  prodotti da quel codice: i messaggi combaciano alla lettera con i sorgenti
  di questo checkout). Se pip non li trovasse, la cella 1 si ferma
  (`check=True`) invece di installare in silenzio qualcos'altro — e la
  preflight stampa comunque le versioni risolte.
- **Le versioni di `sentence-transformers`/`networkx`**: 6.1.0 e 3.3 sono i
  pin di `uv.lock` di questo checkout, cioè l'ambiente contro cui il repo si
  collauda — **non** necessariamente quello in cui gira Kaggle. Non ho una
  misura delle versioni che c'erano ieri (il `pip` era `-q` e nessun file le
  registra): questo è il buco di riproducibilità che la preflight, da ora,
  chiude da sola.
- **`transformers` resta non pinnato**: scelta dichiarata (`pyproject.toml:68-74`).
  Chi vuole il confronto strettissimo coi numeri di ieri lo pinni a mano.
- **La scienza non è toccata**: nessun numero nuovo, nessuna soglia nuova, e
  la corsa resta non confrontabile con la leaderboard ovunque gbench lo dica.

Cose **viste e non toccate** (fuori dal mandato, dichiarate qui):

- In `banco/ddbb_memory.py`, `FiloMcp.__init__` apre `stderr=subprocess.PIPE` e
  **non lo drena mai**: se `mcp_server` scrivesse molto su stderr, il filo si
  bloccherebbe. Con 100 `put` non succede; a volumi diversi sì. Non l'ho
  corretto perché in quel file avevo licenza di toccare solo il suffisso.
  **Aggiornamento (2-12-2026): curato.** Lo stderr va ora su un file
  temporaneo e `stderr_ultime()` ne restituisce le ultime righe. Misura che
  ridimensiona la trappola invece di gonfiarla: 2000 `put` scrivono **68 byte**
  di stderr in 2 righe, quindi il tubo da 64 KiB non si sarebbe riempito. La
  cura resta perché e' il difetto strutturale (un tubo non drenato prima o poi
  si riempie), non perché sia successo.
- I 48 campioni del braccio `context-full` non hanno chiamate per costruzione
  (non hanno tool): il "28 su 48" riguarda solo il braccio `ddbb`.

---

## 4. Come si verifica al primo run (numeri che confermano o smentiscono)

Da leggere **nell'ordine**, prima di guardare qualsiasi punteggio.

**a) Le dipendenze ci sono (preflight, stdout del notebook).**
Atteso: `OK sentence-transformers 6.1.0`, `OK networkx 3.3`, e la riga
`vllm=0.34.0 gbench=0.5.0.post1 ...`. Se la preflight si ferma, il problema
è quello e non si è speso niente.

**b) La cura dell'OOM ha retto.** Nel result di `t_eval`:
- `failed_requests == 0` e `request_harness_errors` vuoto → **la diagnosi è
  confermata e la cura funziona**;
- `t_eval_embedder.en.device` = `"cuda"` con `fallback: false` → la corsa
  resta confrontabile con la leaderboard; `"cpu"` o `fallback: true` → è
  sopravvissuta ma **non** è confrontabile, e `leaderboard_comparable_reason`
  lo dirà (`docs/evals/t_eval.md:121`);
- `accuracy` non nullo, `file_status` con tutti e 16 i file a `success`;
- se invece `failed_requests` torna grande con
  `endpoint_failure` ≈ numero di richieste e il log del server mostra di nuovo
  `torch.OutOfMemoryError` **allora** la contesa era più dura del previsto:
  si passa a `GBENCH_T_EVAL_DEVICE=cpu` (spendendo la confrontabilità) o si
  abbassa ancora `--gpu-memory-utilization`. Il numero che smentisce la mia
  cura è: OOM anche a 0.80.

**c) Il sandbox: quale delle tre strade è toccata.** In
`sandbox-decisione.txt` (dentro `risultati-fase1.zip`) e nel riepilogo finale:
- `bubblewrap ATTIVO` → `code_canonical` gira isolato;
- `GBENCH_SANDBOX=none` + motivo → il golden è misura del modello **ma** con
  codice eseguito sull'host come root: da tenere scritto accanto al numero;
- `resta 'required'` → `code_canonical` **salta** e il golden vale 15 controlli
  su 16, non 16: va dichiarato, non arrotondato.

**d) Il braccio ddbb (fase 2).** Atteso dal preflight:
`motore OK: 13 tool sul filo -> ['put', 'get', 'sbircia', 'tutto_di', 'chiedi',
'intervallo', 'quanti', 'presente', 'del', 'avanza', 'audit', 'salva',
'prefetch_stat']` — il catalogo completo con cui il plugin seleziona i 5 di
lettura. Poi, nel verdetto: `accuracy` per modello e `chiamate_motore`. Il
numero che decide l'ipotesi del suffisso è `chiamate_motore` all'1.5B:
**> 20 = il suffisso spegneva le chiamate** (ipotesi confermata);
**= 20 o simile = non era il suffisso**, e la causa va cercata altrove
(catalogo, template del modello, descrizioni dei tool). Con
`DDBB_ANSWER_SUFFIX=1` la corsa di controllo deve tornare ai numeri di ieri —
se non ci torna, anche il confronto col passato è inutile e va detto.

**e) Gate di compilazione (locale, già eseguito).**
`python -m py_compile kaggle_fase1.py kaggle_fase2.py` → exit 0;
`python -m py_compile banco/ddbb_memory.py` → exit 0.
