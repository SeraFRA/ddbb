# =====================================================================
# ddbb - FASE 13 su KAGGLE ("scala": 500 task, tre modelli, e la baseline
# del PROMPT CACHING misurata non stimata)
#
# PERCHE' QUESTA FASE ESISTE
#   La fase 12 ha misurato i cinque bracci accoppiati a 120 task su due
#   modelli. La fase 13 alza la taglia a 500 task (la potenza del confronto
#   accoppiato: sotto i 5 punti di differenza non si dichiara effetto reale,
#   vedi didattica/preregistrazione-fase13.md H5) e aggiunge il terzo modello.
#   Soprattutto aggiunge la baseline che mancava: il PROMPT CACHING. Non e'
#   una stima: le misure (a)(b)(c) si calcolano sui prompt che il banco
#   costruisce Davvero, con `strumenti/bench/caching.py`, che riusa le stesse
#   funzioni del plugin e si e' visto verde sul gate di equivalenza
#   (2500 prompt identici su 2500). Qui la preflight LE RIGIRA col motore
#   compilato su Kaggle e si ferma se divergono dall'estratto committato.
#
# COSA SI DICHIARA PRIMA (in didattica/preregistrazione-fase13.md, commit 68704bb)
#   - n = 500 task: DDBB_TASK_PER_TIPO=167 (tetto per famiglia) e
#     DDBB_TASK_TOTALI=500 (totale esatto): 167 password + 167 rinnovi +
#     166 contatti. 500 non e' divisibile per tre; la famiglia contatti ha
#     un task in meno, dichiarato li' e stampato dalla fixture a ogni giro.
#   - tre modelli, in ordine crescente: 0.5B, 1.5B, 3B Instruct (vllm).
#   - cinque bracci accoppiati, NELLO STESSO ORDINE della fase 12:
#     context-full, ddbb, bm25, fts5, ddbb-prefill. Una generazione per task,
#     seme dichiarato (SEME=20261129, lo stesso di tutte le fasi).
#   - K=3, modo small, righello di sempre, lessico del chiamante
#     (MOTORE_LESSICO puntato a banco/lessico-bench.tsv: senza quel file il
#     pacco cambia e i numeri non sono confrontabili — la preflight si
#     ferma se il file manca).
#   - il corpus della corsa E' quello dell'estratto committato
#     (strumenti/bench/verdetti/baseline-500.json, 501 fatti e 500 domande):
#     la preflight lo verifica riga per riga, fatti E domande.
#   - `--max-model-len 16384` (non 8192): il braccio context-full porta
#     ~21,7 KB di note per task (~5.400 token con la convenzione dicharata
#     di 4 byte/token), e con 4096 token di output non starebbe in 8192.
#   - [P13] (l'associazione) NON si rigira qui: e' misurato in fase 12
#     (verdetti/fase12-assoc.json). Qui la GPU si spende sulla scala.
#
# LE MISURE DEL PROMPT CACHING (a)(b)(c)
#   Vivono in strumenti/bench/caching.py con i parametri IN TESTA AL FILE
#   (PREZZO_1M=0.15 USD/1M token di scenario, SCONTO_CACHE=0.50,
#   BYTE_PER_TOKEN=4). La preflight qui sotto rigira `caching.py --confronta`
#   col motore compilato su Kaggle: se le scelte del motore o i byte
#   divergono dall'estratto committato (verdetti/fase13-caching.json), la
#   corsa NON parte. Il riepilogo finale ristampa la tabella.
#
# PREMESSE: GPU T4, Internet ON, una GPU sul piano gratuito. Tempo: ore, non
# minuti (7500 generazioni; la stima onesta e' in preregistrazione §6). Lo
# zip si riscrive dopo OGNI modello; un modello col result gia' scritto non
# si rifa' (DDBB_RIPRENDI=1).
#
# Niente magie `!`/`%cd`: lo script e' Python valido e si compila con
# `python -m py_compile` prima di incollarlo nei cell.
# =====================================================================

import glob
import json
import os
import subprocess
import sys
import time
import zipfile

import requests

#: i TRE modelli della fase 13, in ordine crescente: i risultati parziali
#: arrivano presto e lo 0.5B e' il piu' economico da servirsi per primo.
MODELLI = [
    "Qwen/Qwen2.5-0.5B-Instruct",
    "Qwen/Qwen2.5-1.5B-Instruct",
    "Qwen/Qwen2.5-3B-Instruct",
]

#: la taglia: 167 task per famiglia (tetto) e 500 in totale (esatto):
#: 167 + 167 + 166. Dichiarato in preregistrazione §2, non aggiustato dopo.
TASK_PER_TIPO = "167"
TASK_TOTALI = "500"

LAVORO = os.environ.get("DDBB_LAVORO", "/kaggle/working")
REPO = os.environ.get("DDBB_REPO", LAVORO + "/ddbb")
BINARIO = os.environ.get("DDBB_MCP_BIN", REPO + "/mcp_server")
PLUGIN = os.environ.get("DDBB_PLUGIN", REPO + "/banco/ddbb_baseline.py")
#: l'estratto della TAGLIA di questa corsa (501 fatti, 500 domande):
#: generato da `baseline.py --da-banco --estrai --nome-estratto
#: baseline-500.json` con DDBB_TASK_PER_TIPO=167 DDBB_TASK_TOTALI=500.
ESTRATTO = REPO + "/strumenti/bench/verdetti/baseline-500.json"
#: l'estratto della baseline del prompt caching (misure (a)(b)(c)).
ESTRATTO_CACHING = REPO + "/strumenti/bench/verdetti/fase13-caching.json"
RISULTATI = LAVORO + "/results-fase13"
ZIP = LAVORO + "/risultati-fase13.zip"

#: il commit SOTTO MISURA: la fixture a 500 task (liste allungate in coda,
#: FATTI_PER_TIPO=200, DDBB_TASK_TOTALI), il plugin con l'import gbench
#: pigro, caching.py con le misure (a)(b)(c), i due estratti committati.
#: Il kernel clona da GitHub: finche' questo commit non e' la', la corsa non
#: puo' partire (dichiarato in preregistrazione §6).
COMMIT = "1744672"

#: quanta storia portarsi dietro nel clone: il pin deve stare dentro.
PROFONDITA = 60

#: il modo: `small` (tre verbi in inglese), il catalogo che le fasi 7-12
#: hanno misurato. E' anche il modo in cui `search` porta il valore.
MODO = "small"

#: il catalogo che il filo DEVE elencare in modo small: esattamente questi tre.
VERBI_ATTESI = ["open", "remember", "search"]

#: i verbi di lettura che il plugin espone al modello.
VERBI_LETTURA_ATTESI = ["open", "search"]

#: le cinque braccia, NELLO STESSO ORDINE di BRACCI in banco/ddbb_baseline.py:
#: il ri-punteggio ricava il braccio dal numero del campione, quindi l'ordine e'
#: un contratto, non un gusto.
BRACCI = ["context-full", "ddbb", "bm25", "fts5", "ddbb-prefill"]

#: quanti byte di verita' un lettore inietta: lo stesso K del banco offline.
K_LETTORI = 3

#: la finestra del modello: 16384, non 8192 (vedi il commento in testa:
#: il context-full di questa taglia non ci starebbe).
MAX_MODEL_LEN = "16384"

PIN_GBENCH = "gbench==0.5.0.post1"
PIN_VLLM = "vllm==0.34.0"

#: la prova in locale: si ferma dopo la preflight (nessuna GPU, nessun pip).
SOLO_PREFLIGHT = os.environ.get("DDBB_SOLO_PREFLIGHT") == "1"

#: la ripresa: un modello col suo result gia' scritto non si rifa'.
RIPRENDI = os.environ.get("DDBB_RIPRENDI", "1") == "1"


def pip(*argomenti):
    """pip dal processo vero: nessuna magia, lo script resta compilabile."""
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *argomenti],
                   check=True)


def sh(*comando, **kwargs):
    """Comando esterno che, se fallisce, FERMA la corsa (check=True)."""
    kwargs.setdefault("text", True)
    return subprocess.run(list(comando), check=True, **kwargs)


# --- cella 1: installazione + repo + binario (~5 min) ----------------
# Le env della taglia si imposano SEMPRE, anche con SOLO_PREFLIGHT=1: la
# preflight in locale deve vedere la STESSA fixture di Kaggle. Solo pip,
# clone e make spendono tempo (e su Kaggle la GPU).
os.environ["DDBB_MCP_BIN"] = BINARIO
os.environ["DDBB_MCP_MODO"] = MODO
os.environ["DDBB_BASELINE_K"] = str(K_LETTORI)
# il seme NON si cambia qui: la fixture e' quella dichiarata, cosi' i
# byte misurati offline sono i byte di questa corsa.
os.environ.pop("DDBB_SEME", None)
os.environ["DDBB_TASK_PER_TIPO"] = TASK_PER_TIPO
os.environ["DDBB_TASK_TOTALI"] = TASK_TOTALI
if not SOLO_PREFLIGHT:
    pip(PIN_GBENCH, PIN_VLLM, "transformers")
    if not os.path.isdir(REPO):
        sh("git", "clone", "--depth", str(PROFONDITA),
           "https://github.com/SeraFRA/ddbb", REPO)
    sh("git", "checkout", "--quiet", COMMIT, cwd=REPO)
    sh("make", "mcp_server", cwd=REPO)


# --- il filo MCP della preflight (un oggetto JSON per riga) ----------
class Filo:
    """Il filo MCP della preflight: un oggetto JSON per riga, stdin->stdout.

    Fa lo stesso mestiere di FiloMcp in banco/ddbb_memory.py (che non si
    importa senza gbench): qui si vuole vedere il filo PRIMA di spendere GPU.
    Niente db su disco: senza argomenti il motore nasce vuoto in RAM.
    IL LESSICO E' DEL CHIAMANTE: si passa MOTORE_LESSICO al server, come fa
    FiloMcp, perche' senza il lessico del banco il pacco cambia.
    """

    def __init__(self, binario, modo):
        ambiente = dict(os.environ)
        ambiente["MOTORE_MCP_MODO"] = modo
        lessico = os.path.join(REPO, "banco", "lessico-bench.tsv")
        if os.path.isfile(lessico):
            ambiente["MOTORE_LESSICO"] = lessico
        self.proc = subprocess.Popen(
            [binario],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, bufsize=1, env=ambiente)
        self.id = 0

    def chiama(self, metodo, params):
        self.id += 1
        richiesta = {"jsonrpc": "2.0", "id": self.id, "method": metodo,
                     "params": params}
        self.proc.stdin.write(json.dumps(richiesta) + "\n")
        self.proc.stdin.flush()
        riga = self.proc.stdout.readline()
        if not riga:
            raise RuntimeError("il filo MCP si e' chiuso prima della risposta")
        return json.loads(riga)

    def notifica(self, metodo):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0",
                                          "method": metodo}) + "\n")
        self.proc.stdin.flush()

    def tool(self, nome, argomenti):
        r = self.chiama("tools/call", {"name": nome, "arguments": argomenti})
        risultato = r.get("result") or {}
        testi = [c.get("text", "") for c in (risultato.get("content") or [])]
        return "\n".join(testi), bool(risultato.get("isError"))

    def chiudi(self):
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()
        try:
            if self.proc.stderr:
                return (self.proc.stderr.read() or "").strip()
        except Exception:
            pass
        return ""


# --- cella 1b: la preflight, PRIMA delle corse ----------------------
def preflight(binario, modo, verbi_attesi, verbi_lettura_attesi):
    """Filo, modo, catalogo, lessico e — soprattutto — IL CORPUS e LE MISURE
    del prompt caching: se il corpus di questa corsa non e' quello
    dell'estratto committato, i byte della tabella offline non sono i byte
    che il modello legge qui, e il confronto non vale."""
    print("[PREFLIGHT] filo, modo small, catalogo, lessico, corpus dell'estratto",
          flush=True)
    lessico = os.path.join(REPO, "banco", "lessico-bench.tsv")
    if not os.path.isfile(lessico):
        raise SystemExit("PREFLIGHT FALLITO: manca banco/lessico-bench.tsv "
                         "nell'immagine: senza il lessico del chiamante il "
                         "pacco cambia e i numeri non sono confrontabili con "
                         "le fasi pubblicate.")
    filo = Filo(binario, modo)
    try:
        r = filo.chiama("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "preflight-fase13", "version": "1"}})
        if "result" not in r:
            raise SystemExit(f"PREFLIGHT FALLITO: initialize: {r}")
        filo.notifica("notifications/initialized")

        elenco = filo.chiama("tools/list", {})
        nomi = [t.get("name") for t in
                ((elenco.get("result") or {}).get("tools") or [])]
        if sorted(nomi) != sorted(verbi_attesi):
            raise SystemExit(
                f"PREFLIGHT FALLITO: il catalogo del modo small e' {sorted(nomi)}"
                f", atteso {sorted(verbi_attesi)}. Il commit e' quello giusto "
                f"({COMMIT})?")
        print(f"    tools/list: 3 verbi {sorted(nomi)}", flush=True)

        # L'ANNUNCIO E IL RIFIUTO NON POSSONO CONTRADDIRSI (il difetto della
        # fase 10, misurato: 22 campioni su 48 persi).
        schemi = {t.get("name"): json.dumps(t.get("inputSchema") or {})
                  for t in ((elenco.get("result") or {}).get("tools") or [])}
        if '"with_values"' in schemi.get("search", ""):
            raise SystemExit(
                "PREFLIGHT FALLITO: la faccia small ANNUNCIA with_values, che "
                "il server rifiuta: e' esattamente la trappola che la fase 10 "
                "ha fotografato. Il commit pinnato e' quello giusto?")
        testo, errore = filo.tool("search", {"query": "qualsiasi",
                                             "with_values": False})
        if not errore or "with_values" not in testo:
            raise SystemExit(
                "PREFLIGHT FALLITO: la manopola non annunciata deve comunque "
                "ricevere l'errore che la NOMINA, non un silenzio che finge "
                f"di averla girata: {testo[:300]}")
        print("    with_values non annunciata, e se mandata rifiutata da un"
              " errore che la nomina", flush=True)

        fatti_prova = [("secrets/password-grafana", "grafana-7781"),
                       ("secrets/password-aws", "aws-4412"),
                       ("subscriptions/notion-renewal", "2026-03-14"),
                       ("contacts/notion-email", "ops@notion.example")]
        for chiave, valore in fatti_prova:
            testo, errore = filo.tool("remember", {"key": chiave,
                                                   "value": valore})
            if errore or '"written":true' not in testo.replace(" ", ""):
                raise SystemExit(f"PREFLIGHT FALLITO: remember {chiave}: "
                                 f"{testo[:300]}")
        print(f"    {len(fatti_prova)} remember scritte nel modo small",
              flush=True)

        testo, errore = filo.tool("search", {"query": "password grafana",
                                             "k": K_LETTORI})
        if errore:
            raise SystemExit(f"PREFLIGHT FALLITO: search: {testo[:300]}")
        voci = json.loads(testo) if testo.strip().startswith("[") else \
            (json.loads(testo).get("matches") or [])
        chiavi = [v.get("key") for v in voci if isinstance(v, dict)]
        if "secrets/password-grafana" not in chiavi:
            raise SystemExit(f"PREFLIGHT FALLITO: search non trova la chiave "
                             f"della query: {chiavi}")
        print(f"    search: {chiavi[:K_LETTORI]}", flush=True)

        # il secondo salto: open risolve il namespace omesso ([S8])
        testo, errore = filo.tool("open", {"key": "grafana"})
        if errore or "grafana-7781" not in testo:
            raise SystemExit(f"PREFLIGHT FALLITO: open('grafana') non risolve: "
                             f"{testo[:300]}")
        print("    open('grafana') risolve il namespace e porta il valore",
              flush=True)
    finally:
        coda = filo.chiudi()
        if coda:
            print(f"    (stderr del server: {coda[-300:]})", flush=True)

    # --- il corpus: la fixture di oggi contro l'estratto committato ---
    if not os.path.isfile(ESTRATTO):
        raise SystemExit(f"PREFLIGHT FALLITO: manca l'estratto {ESTRATTO}")
    with open(ESTRATTO, encoding="utf-8") as f:
        estratto = json.load(f)
    sys.path.insert(0, REPO + "/banco")
    import ddbb_baseline as plugin        # noqa: E402  (dopo il sys.path)
    import ddbb_memory as fixture         # noqa: E402
    fatti_oggi = [[k, v] for k, v in fixture._genera_fatti()]
    if fatti_oggi != estratto["corpus"]:
        primo = next((i for i, (a, b) in enumerate(
            zip(fatti_oggi, estratto["corpus"])) if a != b), None)
        raise SystemExit(
            f"PREFLIGHT FALLITO: il corpus di questa corsa NON e' quello "
            f"dell'estratto committato (prima differenza all'indice {primo}). "
            f"Fuori: {len(fatti_oggi)} fatti, estratto: "
            f"{len(estratto['corpus'])}. I byte della tabella offline non "
            f"sarebbero quelli letti qui.")
    # anche le DOMANDE: il corpus non basta, il banco deve chiedere le stesse
    # cose (la taglia si vede dalle domande, non solo dai fatti).
    import random
    task_oggi = fixture._genera_task(
        [tuple(x) for x in fatti_oggi], random.Random(fixture.SEME))
    domande_oggi = [{"domanda": t["q"], "gold": t["gold"]} for t in task_oggi]
    if domande_oggi != estratto["domande"]:
        raise SystemExit(
            f"PREFLIGHT FALLITO: le domande di questa corsa NON sono quelle "
            f"dell'estratto committato. Fuori: {len(domande_oggi)} domande, "
            f"estratto: {len(estratto['domande'])}. La taglia dichiarata e' "
            f"TASK_PER_TIPO={TASK_PER_TIPO} TASK_TOTALI={TASK_TOTALI}: e' "
            f"quella del commit pinnato?")
    print(f"    corpus identico all'estratto: {len(fatti_oggi)} fatti, "
          f"{len(domande_oggi)} domande, "
          f"{sum(len(f'{k}: {v}\\n'.encode()) for k, v in fatti_oggi)} byte",
          flush=True)

    for braccio in BRACCI:
        if f'"{braccio}"' not in open(PLUGIN, encoding="utf-8").read():
            raise SystemExit(f"PREFLIGHT FALLITO: il plugin non conosce il "
                             f"braccio {braccio!r}")
    print(f"    il plugin dichiara i cinque bracci {BRACCI}, K={plugin.K}",
          flush=True)

    # --- le misure del prompt caching, RIGIRATE col motore di qui ---
    # caching.py --confronta ri-misura (a)(b)(c) sul motore compilato su
    # Kaggle e le confronta numero per numero coll'estratto committato: se
    # il motore qui decidesse diversamente, la corsa non parte.
    if not os.path.isfile(ESTRATTO_CACHING):
        raise SystemExit(f"PREFLIGHT FALLITO: manca l'estratto "
                         f"{ESTRATTO_CACHING}")
    ambiente = dict(os.environ)
    ambiente["DDBB_TASK_PER_TIPO"] = TASK_PER_TIPO
    ambiente["DDBB_TASK_TOTALI"] = TASK_TOTALI
    ambiente["DDBB_BIN"] = binario
    r = subprocess.run([sys.executable,
                        REPO + "/strumenti/bench/caching.py", "--confronta"],
                       cwd=REPO, env=ambiente)
    if r.returncode != 0:
        raise SystemExit("PREFLIGHT FALLITO: le misure del prompt caching "
                         "ricalcolate su questo motore divergono "
                         "dall'estratto committato (vedi sopra): la corsa "
                         "non parte.")
    print("    misure (a)(b)(c) del prompt caching: identiche "
          "all'estratto committato", flush=True)
    print("PREFLIGHT VERDE: cinque bracci, stesso catalogo piccolo, lessico "
          "del banco, corpus e misure identici", flush=True)


preflight(BINARIO, MODO, VERBI_ATTESI, VERBI_LETTURA_ATTESI)

print(f">>> preflight fase 13: DDBB_MCP_BIN={BINARIO} DDBB_MCP_MODO={MODO} "
      f"plugin={PLUGIN} commit={COMMIT}", flush=True)
if COMMIT == "DA_PINNARE":
    raise SystemExit("PREFLIGHT FALLITO: COMMIT non e' pinnato — un albero "
                     "che non si sa quale sia non si misura.")
if not SOLO_PREFLIGHT and os.path.isdir(REPO):
    testa = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                           text=True, capture_output=True).stdout.strip()
    print(f"    albero sotto misura: {testa} (atteso {COMMIT})", flush=True)
    if not COMMIT.startswith(testa):
        raise SystemExit(f"PREFLIGHT FALLITO: la repo e' a {testa!r}, il pin "
                         f"e' {COMMIT!r}: con un altro albero il confronto "
                         f"non vale.")
if SOLO_PREFLIGHT:
    print(">>> DDBB_SOLO_PREFLIGHT=1: mi fermo qui, nessuna GPU spesa.")
    raise SystemExit(0)


# --- cella 2: le corse (un vllm serve per modello, hermes parser) -----
os.makedirs(RISULTATI, exist_ok=True)


def zip_aggiornato():
    """Lo zip cumulativo si riscrive dopo OGNI modello: il dato salvato subito
    e' l'unico che sopravvive a una disconnessione."""
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for radice, _, files in os.walk(RISULTATI):
            for f in files:
                p = os.path.join(radice, f)
                z.write(p, os.path.relpath(p, LAVORO))


def risultato_di(nome):
    trovati = sorted((p for p in glob.glob(RISULTATI + "/*/eval_ddbb_baseline_*.json")
                      if nome in os.path.basename(p)),
                     key=os.path.getmtime)
    return trovati[-1] if trovati else None


def verdetto(prima):
    """I numeri che dicono se la corsa e' viva: status, campioni, e i cinque
    bracci. Una corsa morta a meta' ha exit 0 lo stesso."""
    try:
        for percorso in [p for p in glob.glob(
                RISULTATI + "/*/eval_ddbb_baseline_*.json")
                if os.path.getmtime(p) >= prima]:
            with open(percorso, encoding="utf-8") as f:
                dato = json.load(f)
            categorie = dato.get("category_accuracy", {}) or {}
            bracci = " ".join(
                "%s=%s" % (c, (categorie.get(c) or {}).get("accuracy"))
                for c in BRACCI)
            print(f"    verdetto {os.path.basename(percorso)}: "
                  f"status={dato.get('status')} "
                  f"campioni={dato.get('total_questions')} "
                  f"senza_risposta={dato.get('failed_requests')} "
                  f"accuracy={dato.get('accuracy')} {bracci}", flush=True)
    except Exception as errore:  # diagnostica, non un gate: non ferma nulla
        print(f"    (verdetto non leggibile: {errore})", flush=True)


for m in MODELLI:
    nome = m.split("/")[-1]
    if RIPRENDI and risultato_di(nome):
        print(f">>> {nome}: result gia' presente, salto (DDBB_RIPRENDI=1)",
              flush=True)
        continue
    print(">>>", nome, flush=True)
    log = open(f"{LAVORO}/vllm-{nome}.log", "w")   # su file, non nel cestino
    serve = subprocess.Popen(
        ["vllm", "serve", m,
         "--tool-call-parser", "hermes",
         "--enable-auto-tool-choice",
         "--max-model-len", MAX_MODEL_LEN,
         "--port", "8000"],
        cwd=LAVORO, stdout=log, stderr=log)
    pronto = False
    for _ in range(90):
        try:
            if requests.get("http://127.0.0.1:8000/v1/models", timeout=5).ok:
                pronto = True
                break
        except Exception:
            pass
        time.sleep(10)
    if not pronto:
        print("    vLLM non e' partito per", nome,
              "- guarda vllm-%s.log nel file browser" % nome, flush=True)
        serve.terminate()
        serve.wait()
        log.close()
        time.sleep(5)
        zip_aggiornato()
        print("    -> risultati-fase13.zip aggiornato (scaricabile ORA)",
              flush=True)
        continue
    t0 = time.time()
    r = subprocess.run(["gbench",
        "--evals-only", "--eval-plugins-dir", REPO + "/banco",
        "--evals", "ddbb_baseline",
        "--max-output-tokens", "4096",
        "--remote-endpoint", "http://127.0.0.1:8000/v1",
        "--tokenizer", m, "--served-model-id", m,
        "--results-dir", RISULTATI,
        "--tags", "fase13-kaggle-" + nome])
    print(f"    exit {r.returncode} in {time.time()-t0:.0f}s", flush=True)
    verdetto(t0)
    serve.terminate()
    serve.wait()                               # la VRAM torna libera
    log.close()
    time.sleep(5)
    zip_aggiornato()
    print("    -> risultati-fase13.zip aggiornato (scaricabile ORA)", flush=True)

print(">>> corse finite e zip aggiornato: il riepilogo (cella 3) dice dove "
      "sono i file e quali numeri estrarre.")


# --- cella 3: il riepilogo (i cinque bracci, i numeri che decidono) --
def riepilogo():
    """I numeri che decidono: i cinque bracci a 500 task, e la tabella del
    prompt caching ristampata dall'estratto committato."""
    print("\n" + "=" * 72)
    print("IL RIEPILOGO: cinque bracci, 500 task ognuno, tre modelli")
    print("=" * 72)
    trovati = sorted(glob.glob(RISULTATI + "/*/eval_ddbb_baseline_*.json"))
    if not trovati:
        print("NESSUN RESULT: la corsa non ha scritto niente (guarda i log "
              "vllm-*.log nel file browser).")
        return
    for percorso in trovati:
        with open(percorso, encoding="utf-8") as f:
            dato = json.load(f)
        motore = dato.get("ddbb_baseline", {}) or {}
        categorie = dato.get("category_accuracy", {}) or {}
        nome = (dato.get("model") or os.path.basename(percorso))
        nome = nome.replace("eval_ddbb_baseline_", "").split("_")[0].split("/")[-1]
        print(f"\n[{nome}]  status={dato.get('status')} "
              f"campioni={dato.get('total_questions')} "
              f"senza_risposta={dato.get('failed_requests')} "
              f"accuracy_totale={dato.get('accuracy')}")
        for braccio in BRACCI:
            voce = categorie.get(braccio) or {}
            print(f"  {braccio:<14} accuracy={voce.get('accuracy')}  "
                  f"su {voce.get('total')} task")
        print(f"  motore: modo={motore.get('modo')} "
              f"bracci={motore.get('bracci')} "
              f"k_lettori={motore.get('k_lettori')} "
              f"tool_esposti={motore.get('tool_esposti')}")
        if (categorie.get("context-full") or {}).get("accuracy") is None:
            print("  ATTENZIONE: manca il braccio context-full, il confronto "
                  "non e' leggibile.")

    print("\n" + "=" * 72)
    print("LA BASELINE DEL PROMPT CACHING (misure (a)(b)(c), dall'estratto "
          "committato e rigirato in preflight)")
    print("=" * 72)
    ambiente = dict(os.environ)
    ambiente["DDBB_TASK_PER_TIPO"] = TASK_PER_TIPO
    ambiente["DDBB_TASK_TOTALI"] = TASK_TOTALI
    subprocess.run([sys.executable,
                    REPO + "/strumenti/bench/caching.py", "--senza-motore"],
                   cwd=REPO, env=ambiente)

    print("\n" + "=" * 72)
    print("I NUMERI CHE DECIDONO — dentro QUESTA corsa")
    print("=" * 72)
    print("""Dal result JSON, per ogni braccio: accuracy, correct, total.
  1. bm25/fts5 vs ddbb-prefill . IL CONFRONTO PULITO: stesso protocollo (K
                                 note iniettate, nessun tool), lettore
                                 diverso.
  1b. ddbb-prefill vs ddbb ..... quanto costa far comporre la chiamata al
                                 modello: la differenza fra i due bracci E'
                                 la tassa, misurata in punti di accuracy.
  1c. bm25/fts5 vs ddbb ........ il lettore classico contro la memoria dietro
                                 la porta: chi risolve di piu'?
  2. ddbb vs context-full ...... la memoria CHIAMATA contro il contesto pieno.
  3. bm25 vs fts5 .............. due implementazioni dello stesso rank: se
                                 divergono molto, il banco ha un problema.
  4. failed_requests ........... deve essere 0 (ipotesi H7).
  5. ogni differenza si legge con la soglia H5 della preregistrazione:
                                 sotto i 5 punti e p >= 0.05 si pubblica il
                                 numero e la parola «non rilevante».

COME SI LEGGE
- bm25 o fts5 SOPRA ddbb-prefill: l'indice lessicale legge meglio, e la
  faccia deve dirlo.
- ddbb-prefill SOPRA o pari: a parita' di protocollo il lettore del motore
  non e' peggiore.
- Il prompt caching NON e' una ragione per preferire context-full: le
  misure (a)(b)(c) dicono quanto costa e quando la cache prende; la
  tabella dell'accuracy dice un'altra cosa, e le due si pubblicano insieme.
I byte di questa corsa si leggono col solito strumento:
  python strumenti/bench/consumo.py <cartella-dei-result>""")
    print("\nA casa: scarica risultati-fase13.zip e mettilo in "
          "gbench-study/colab-risultati/fase13/, poi verdetti.py estrai "
          "--fase fase13 e si contano le coppie discordanti per domanda.")
    print("FINE: premi Save Version per congelare l'output per sempre.")


riepilogo()
