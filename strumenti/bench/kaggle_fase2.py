# =====================================================================
# ddbb — FASE 2 su KAGGLE (il braccio con la MEMORIA ESTERNA)
# Stesso modello (bf16 via vLLM, hermes parser), due bracci accoppiati:
#   context-full: 100 fatti nel prompt, modello nudo
#   ddbb:         i fatti nel motore ddbb (via filo MCP), i tool in catalogo
# Strumento: il plugin banco/ddbb_memory.py della repo SeraFRA/ddbb,
# binario mcp_server compilato da make (Linux: nessun .exe).
# Il conto delle chiamate-errore sale dal filo VERO (put escluse).
#
# PREMESSE (le stesse della fase 1): GPU T4 x2 o P100, Internet ON,
# telefono verificato. Se le celle della fase 1 girano nello STESSO
# notebook, il pip della sua cella 1 vale anche qui: salta l'install.
# Tempo stimato su T4: ~40-60 min per i tre modelli (96 campioni).
#
# CORREZIONI DEL 01-12 (racconto in gbench-study/NOTA-AMBIENTE.md):
#   1. I pin sono gli stessi della fase 1 (gbench e vLLM misurati ieri),
#      ma le dipendenze dei giudici t_eval NON si installano qui: questo
#      braccio non le usa (ddbb_memory.py importa solo
#      gbench.runners.eval_suites.base.run_eval_suite; sono i giudici
#      Plan/Reason di t_eval a volere sentence-transformers e networkx,
#      docs/evals/t_eval.md:98). Chi corre le due fasi nello stesso
#      notebook le trova gia' installate dalla cella 1 della fase 1.
#   2. Gli env del braccio ddbb sono UNO solo — DDBB_MCP_BIN — e ora c'e'
#      una preflight che lo verifica PRIMA delle corse: il binario esiste,
#      e' eseguibile e risponde davvero a un tools/list sul filo (un oggetto
#      JSON per riga). Se il motore non parte, si sa subito e non a corsa
#      finita.
#   3. Niente magie `!`/`%cd`: lo script e' Python valido e si compila con
#      `python -m py_compile` prima di incollarlo nei cell.
# =====================================================================

import glob
import json
import os
import subprocess
import sys
import time
import zipfile

import requests

MODELLI = [
    "Qwen/Qwen2.5-0.5B-Instruct",
    "Qwen/Qwen2.5-1.5B-Instruct",
    "Qwen/Qwen2.5-3B-Instruct",
]

LAVORO = "/kaggle/working"
REPO = LAVORO + "/ddbb"
BINARIO = REPO + "/mcp_server"

#: gli stessi pin della fase 1, con le stesse fonti: gbench alla versione di
#: questo checkout (pyproject.toml:21, quella che ha prodotto i risultati di
#: ieri), vLLM alla versione MISURATA nel run committed
#: (results/11-30-213501/metadata.json: engine.vllm_version = "0.34.0").
#: transformers e torch restano fuori di proposito: sono hardware/CUDA-
#: specifici e `pip install vllm` tira la coppia giusta (pyproject.toml:68-74).
PIN_GBENCH = "gbench==0.5.0.post1"
PIN_VLLM = "vllm==0.34.0"


def pip(*argomenti):
    """pip dal processo vero: nessuna magia, lo script resta compilabile."""
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *argomenti],
                   check=True)


def sh(*comando, **kwargs):
    """Comando esterno che, se fallisce, FERMA la corsa (check=True):
    `!git clone` in un notebook stampa l'errore e prosegue, e si paga la
    corsa intera per un albero che non c'e'."""
    kwargs.setdefault("text", True)
    return subprocess.run(list(comando), check=True, **kwargs)


# --- cella 1: installazione + repo + binario (~5 min) ----------------
# transformers non pinnato: e' la versione che vLLM 0.34.0 pretende (stessa
# nota della fase 1); qui le dipendenze dei giudici t_eval NON servono.
pip(PIN_GBENCH, PIN_VLLM, "transformers")
if not os.path.isdir(REPO):
    sh("git", "clone", "--depth", "1",
       "https://github.com/SeraFRA/ddbb", REPO)
sh("make", "mcp_server", cwd=REPO)   # niente -j: un comando solo


# --- cella 1b: preflight del braccio ddbb ----------------------------
def _verifica_motore(binario):
    """L'unica variabile d'ambiente del braccio: DDBB_MCP_BIN.

    La preflight fa quello che fara' il plugin, ma prima: apre il filo
    (un oggetto JSON per riga, stdin/stdout) e chiede `tools/list`. Cosi'
    un binario non eseguibile, linkato male o che muore subito si vede qui
    e non come 96 campioni a vuoto. Il catalogo atteso e' quello di
    TOOL_LETTURA in banco/ddbb_memory.py.
    """
    if not os.path.isfile(binario):
        raise SystemExit(f"PREFLIGHT FALLITO: manca il binario {binario} "
                         f"(make mcp_server e' passato?)")
    if not os.access(binario, os.X_OK):
        raise SystemExit(f"PREFLIGHT FALLITO: {binario} non e' eseguibile")
    richiesta = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list",
                            "params": {}}) + "\n"
    esito = subprocess.run([binario], input=richiesta, capture_output=True,
                           text=True, timeout=60)
    riga = (esito.stdout or "").strip().splitlines()
    if esito.returncode != 0 or not riga:
        raise SystemExit(f"PREFLIGHT FALLITO: il motore non risponde "
                         f"(exit {esito.returncode}, stderr "
                         f"{(esito.stderr or '')[:300]})")
    catalogo = [t.get("name") for t in
                json.loads(riga[0]).get("result", {}).get("tools", [])]
    print(f"    motore OK: {len(catalogo)} tool sul filo -> {catalogo}",
          flush=True)
    return catalogo


os.environ["DDBB_MCP_BIN"] = BINARIO
print(f">>> preflight ddbb: DDBB_MCP_BIN={BINARIO}", flush=True)
_verifica_motore(BINARIO)

# --- cella 2: le corse (un vllm serve per modello, hermes parser) -----
os.makedirs(LAVORO + "/results-fase2", exist_ok=True)


def zip_aggiornato():
    # salvataggio a fine CORSA (la lezione di Colab): lo zip cumulativo
    # si riscrive e resta scaricabile dal file browser in ogni momento
    with zipfile.ZipFile(LAVORO + "/risultati-fase2.zip", "w",
                         zipfile.ZIP_DEFLATED) as z:
        for radice, _, files in os.walk(LAVORO + "/results-fase2"):
            for f in files:
                p = os.path.join(radice, f)
                z.write(p, os.path.relpath(p, LAVORO))


def verdetto(prima):
    """I numeri che dicono se la corsa e' viva: status, campioni, chiamate
    al motore. Il 30-11 una corsa e' morta a meta' e ce ne siamo accorti a
    casa; exit 0 di gbench non significa corsa sana."""
    try:
        for percorso in [p for p in glob.glob(
                LAVORO + "/results-fase2/*/eval_ddbb_memory_*.json")
                if os.path.getmtime(p) >= prima]:
            with open(percorso, encoding="utf-8") as f:
                dato = json.load(f)
            motore = dato.get("ddbb_memory", {})
            print(f"    verdetto {os.path.basename(percorso)}: "
                  f"status={dato.get('status')} "
                  f"campioni={dato.get('total_questions')} "
                  f"senza_risposta={dato.get('failed_requests')} "
                  f"accuracy={dato.get('accuracy')} "
                  f"chiamate_motore={motore.get('tool_chiamate')}",
                  flush=True)
    except Exception as errore:  # diagnostica, non un gate: non ferma nulla
        print(f"    (verdetto non leggibile: {errore})", flush=True)


for m in MODELLI:
    nome = m.split("/")[-1]
    print(">>>", nome, flush=True)
    log = open(f"{LAVORO}/vllm-{nome}.log", "w")  # su file, non nel cestino:
    serve = subprocess.Popen(                      # piattaforma non testata
        ["vllm", "serve", m,
         "--tool-call-parser", "hermes",        # il formato tool-call di Qwen
         "--enable-auto-tool-choice",
         "--max-model-len", "8192",
         "--port", "8000"],
        cwd=LAVORO, stdout=log, stderr=log)
    pronto = False
    for _ in range(90):                        # vLLM parte con calma
        try:
            if requests.get("http://127.0.0.1:8000/v1/models", timeout=5).ok:
                pronto = True
                break
        except Exception:
            pass
        time.sleep(10)
    if not pronto:
        print("    vLLM non e' partito per", nome,
              "— guarda vllm-%s.log nel file browser" % nome, flush=True)
        serve.terminate(); serve.wait()
        continue
    t0 = time.time()
    r = subprocess.run(["gbench",
        "--evals-only", "--eval-plugins-dir", REPO + "/banco",
        "--evals", "ddbb_memory",
        "--max-output-tokens", "4096",
        "--remote-endpoint", "http://127.0.0.1:8000/v1",
        "--tokenizer", m, "--served-model-id", m,
        "--results-dir", LAVORO + "/results-fase2",
        "--tags", "fase2-kaggle-" + nome])
    print(f"    exit {r.returncode} in {time.time()-t0:.0f}s", flush=True)
    verdetto(t0)
    serve.terminate(); serve.wait()           # la VRAM torna libera
    log.close()
    time.sleep(5)
    zip_aggiornato()
    print("    -> risultati-fase2.zip aggiornato (scaricabile ORA)", flush=True)

print("FINE: premi Save Version per congelare l'output per sempre.")
# =====================================================================
# A casa: scarica risultati-fase2.zip (e i log vllm se qualcosa ha
# sbattuto), mettili in gbench-study/colab-risultati/ della repo.
# =====================================================================
