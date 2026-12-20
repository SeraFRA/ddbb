# =====================================================================
# ddbb - FASE 14 su KAGGLE ("la forma dell'interazione": 500 task, tre
# modelli, cinque bracci accoppiati sulla forma della query e del pacchetto)
#
# PERCHE' QUESTA FASE ESISTE
#   La diagnosi della fase 13 (didattica/diagnosi-fase13.md) ha misurato
#   che il collo di bottiglia non e' la retrieval ma la FORMA
#   DELL'INTERAZIONE: su 1.5B in 69/95 task la gold era rango 1 a
#   confidenza 0,95 ma il modello ha dichiarato "nessun match" in 67;
#   l'1.5B chiede password-<E> e inonda i k=5 di 4 distrattori
#   same-namespace a 0,36, lo 0.5B chiede solo-entita' (2,16 hit,
#   conversione 96,6%), il 3B usa open con chiave piena (471 open, 99,0%).
#   E i rifiuti prefill sono tutti in famiglia password, con la gold nel
#   prompt 142/142, tasso 88,7% su prompt da 1 nota contro 1,2% di bm25
#   con 3 note. Questa fase misura le contromisure.
#
# COSA SI DICHIARA PRIMA (in didattica/preregistrazione-fase14.md, commit bc1be02)
#   - STESSO corpus della fase 13: 500 task, seme 20261129, estratto
#     committato (strumenti/bench/verdetti/baseline-500.json): la diagnosi
#     e' stata fatta su quei task, cambiare corpus romperebbe
#     l'accoppiamento. La preflight lo verifica riga per riga, fatti E
#     domande.
#   - tre modelli, in ordine crescente: 0.5B, 1.5B, 3B Instruct (vllm).
#   - cinque bracci accoppiati, NELL'ORDINE contratto (idx % 5):
#     ddbb (controllo identico alla fase 13), ddbb-open (solo open con la
#     chiave piena), ddbb-1tok (search con query di UN token), ddbb-prefill
#     (controllo identico), ddbb-prefill-k3 (prefill con K=3 note forzato).
#     Una generazione per task, temperatura 0, seme dichiarato.
#   - ipotesi P1-P3 con soglie numerate e falsificazioni (prereg. §5),
#     regola H5 della fase 13 invariata (>= 5 punti E p esatto McNemar
#     < 0,05), pattern verdetti.RIFIUTO con il bit "giusto ma rifiutato"
#     (due righelli).
#   - Implementazione nel layer banco/plugin (banco/ddbb_fase14.py):
#     cataloghi ristretti e lezioni lato client, NESSUN knob di prodotto
#     (il K=3 forzato e' riempito con query di search aggiuntive dal
#     client, politica dichiarata in prereg. §2). Nessun file C toccato.
#   - `--max-model-len 8192` (non 16384): manca il braccio context-full;
#     misurato in locale il prompt piu' lungo e' 637 byte e il catalogo
#     [search, open] 2253 byte.
#
# LA PREFLIGHT
#   Come la fase 13 (filo, modo small, catalogo dei tre verbi, trappola
#   with_values, lessico del chiamante, corpus e domande riga per riga
#   contro l'estratto committato) Piu':
#   - il rigira di caching.py --confronta come GATE DI IDENTITA' del
#     motore per il braccio controllo ddbb-prefill (non si ripubblicano le
#     misure (a)(b)(c): si verifica che il motore faccia le stesse scelte
#     di search dell'estratto committato);
#   - strumenti/bench/prova-fase14.py col binario della corsa: la
#     meccanica dei bracci nuovi (gate [F1]-[F7]) sul motore vero.
#
# PREMESSE: GPU T4, Internet ON, una GPU sul piano gratuito. Tempo: ore, non
# minuti (7500 generazioni; la stima onesta e' in preregistrazione §6). Lo
# zip si riscrive dopo OGNI modello; un modello col result gia' scritto non
# si rifa' (DDBB_RIPRENDI=1).
#
# IL PIN DEL COMMIT: COMMIT e' "DA_PINNARE". Il kernel clona da GitHub:
# finche' il commit che introduce banco/ddbb_fase14.py e questo script non
# e' su GitHub, il lancio GPU si RIFIUTA di partire (vedi sotto). Non si
# aggira: si dice all'umano.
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

#: i TRE modelli della fase 14, in ordine crescente: i risultati parziali
#: arrivano presto e lo 0.5B e' il piu' economico da servirsi per primo.
MODELLI = [
    "Qwen/Qwen2.5-0.5B-Instruct",
    "Qwen/Qwen2.5-1.5B-Instruct",
    "Qwen/Qwen2.5-3B-Instruct",
]

#: la taglia: la STESSA della fase 13 (167 task per famiglia, 500 in
#: totale: 167 + 167 + 166). Dichiarato in preregistrazione §1.
TASK_PER_TIPO = "167"
TASK_TOTALI = "500"

LAVORO = os.environ.get("DDBB_LAVORO", "/kaggle/working")
REPO = os.environ.get("DDBB_REPO", LAVORO + "/ddbb")
BINARIO = os.environ.get("DDBB_MCP_BIN", REPO + "/mcp_server")
PLUGIN = os.environ.get("DDBB_PLUGIN", REPO + "/banco/ddbb_fase14.py")
#: l'estratto della TAGLIA di questa corsa (501 fatti, 500 domande): lo
#: STESSO della fase 13, generato da `baseline.py --da-banco --estrai
#: --nome-estratto baseline-500.json` con DDBB_TASK_PER_TIPO=167
#: DDBB_TASK_TOTALI=500.
ESTRATTO = REPO + "/strumenti/bench/verdetti/baseline-500.json"
#: l'estratto della baseline del prompt caching della fase 13: qui non si
#: ripubblica, si RIGIRA come gate di identita' del motore (il braccio
#: controllo ddbb-prefill deve fare le stesse scelte di search).
ESTRATTO_CACHING = REPO + "/strumenti/bench/verdetti/fase13-caching.json"
RISULTATI = LAVORO + "/results-fase14"
ZIP = LAVORO + "/risultati-fase14.zip"

#: il nome della eval (il plugin banco/ddbb_fase14.py espone
#: run_ddbb_fase14): i file dei result saranno eval_ddbb_fase14_*.json.
EVAL_NAME = "ddbb_fase14"

#: il commit SOTTO MISURA: **DA_PINNARE** — il commit che introduce
#: banco/ddbb_fase14.py, strumenti/bench/prova-fase14.py e questo script.
#: Il kernel clona da GitHub: finche' quel commit non e' la', la corsa non
#: puo' partire (dichiarato in preregistrazione §6). Si pinna DOPO il push
#: autorizzato dall'umano, copiando lo sha qui sotto.
COMMIT = "9682834fe670d6dbe392c821424b7463e433bd22"

#: quanta storia portarsi dietro nel clone: il pin deve stare dentro.
PROFONDITA = 60

#: il modo: `small` (tre verbi in inglese), il catalogo che le fasi 7-13
#: hanno misurato. E' anche il modo in cui `search` porta il valore.
MODO = "small"

#: il catalogo che il filo DEVE elencare in modo small: esattamente questi tre.
VERBI_ATTESI = ["open", "remember", "search"]

#: i verbi di lettura che il plugin espone al modello (nei tre cataloghi
#: ristretti, lato client).
VERBI_LETTURA_ATTESI = ["open", "search"]

#: i cinque bracci, NELLO STESSO ORDINE di BRACCI in banco/ddbb_fase14.py:
#: il ri-punteggio ricava il braccio dal numero del campione, quindi l'ordine
#: e' un contratto, non un gusto. Dichiarato in preregistrazione §1.
BRACCI = ["ddbb", "ddbb-open", "ddbb-1tok", "ddbb-prefill", "ddbb-prefill-k3"]

#: quanti byte di verita' un lettore inietta: lo stesso K del banco offline.
K_LETTORI = 3

#: la finestra del modello: 8192, non 16384 (vedi il commento in testa:
#: manca il braccio context-full; misure in preregistrazione §4).
MAX_MODEL_LEN = "8192"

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


def _interprete_della_corsa():
    """L'interprete con gbench installato: quello in cui la corsa girera'.

    Ordine: DDBB_GBENCH_PY (override esplicito), poi sys.executable (su
    Kaggle il pip di cella 1 ci ha installato gbench), poi il venv di
    gbench-study in locale (gbench-study/ e' gitignorato: nel clone di
    Kaggle non c'e'). La sonda non importa gbench (find_spec): su Windows
    gbench.runners non si importa nemmeno (UnixStreamServer in quality.py),
    ma gbench e' installato e i suoi file sono quelli che la corsa vedra'.
    """
    candidati = []
    override = os.environ.get("DDBB_GBENCH_PY")
    if override:
        candidati.append(override)
    candidati.append(sys.executable)
    for relativo in (("gbench-study", ".venv", "Scripts", "python.exe"),
                     ("gbench-study", ".venv", "bin", "python")):
        candidati.append(os.path.join(REPO, *relativo))
    sonda = ("import importlib.util, sys; importlib.invalidate_caches(); "
             "sys.exit(0 if importlib.util.find_spec('gbench') else 1)")
    for cand in candidati:
        if not cand or not os.path.isfile(cand):
            continue
        if subprocess.run([cand, "-c", sonda],
                          capture_output=True).returncode == 0:
            return cand
    raise SystemExit("PREFLIGHT FALLITO: nessun interprete con gbench "
                     "installato (si puo' indicare con DDBB_GBENCH_PY): "
                     "senza gbench non si possono verificare gli import del "
                     "plugin e la corsa morderebbe su Kaggle invece che qui.")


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
    """Filo, modo, catalogo, lessico, IL CORPUS dell'estratto, l'identita'
    del motore per il braccio controllo e la meccanica dei bracci nuovi:
    se il corpus di questa corsa non e' quello dell'estratto committato, i
    confronti con i numeri della fase 13 non valgono."""
    print("[PREFLIGHT] filo, modo small, catalogo, lessico, corpus "
          "dell'estratto, meccanica dei bracci", flush=True)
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
            "clientInfo": {"name": "preflight-fase14", "version": "1"}})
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
    import ddbb_fase14 as plugin        # noqa: E402  (dopo il sys.path)
    import ddbb_memory as fixture       # noqa: E402
    fatti_oggi = [[k, v] for k, v in fixture._genera_fatti()]
    if fatti_oggi != estratto["corpus"]:
        primo = next((i for i, (a, b) in enumerate(
            zip(fatti_oggi, estratto["corpus"])) if a != b), None)
        raise SystemExit(
            f"PREFLIGHT FALLITO: il corpus di questa corsa NON e' quello "
            f"dell'estratto committato (prima differenza all'indice {primo}). "
            f"Fuori: {len(fatti_oggi)} fatti, estratto: "
            f"{len(estratto['corpus'])}. I confronti con la fase 13 non "
            f"sarebbero accoppiati.")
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

    # --- il plugin: i cinque bracci, nell'ordine contratto ---------------
    for braccio in BRACCI:
        if f'"{braccio}"' not in open(PLUGIN, encoding="utf-8").read():
            raise SystemExit(f"PREFLIGHT FALLITO: il plugin non conosce il "
                             f"braccio {braccio!r}")
    if list(plugin.BRACCI) != list(BRACCI):
        raise SystemExit(f"PREFLIGHT FALLITO: il plugin dichiara i bracci "
                         f"{list(plugin.BRACCI)}, attesi {BRACCI}: "
                         "l'ordine e' un contratto (idx % 5).")
    # i cataloghi ristretti sono SOTTOINSIEMI del catalogo del server: la
    # restrizione e' lato client, il prodotto non cambia.
    for nome_cat, cat in (("ddbb", plugin.CATALOGO_DDBB),
                          ("ddbb-open", plugin.CATALOGO_OPEN),
                          ("ddbb-1tok", plugin.CATALOGO_1TOK)):
        if not cat or not set(cat) <= set(nomi):
            raise SystemExit(f"PREFLIGHT FALLITO: il catalogo {nome_cat} "
                             f"{cat} non e' un sottoinsieme dei verbi del "
                             f"server {nomi}")
    if sorted(set(plugin.CATALOGO_DDBB) | set(plugin.CATALOGO_OPEN)
              | set(plugin.CATALOGO_1TOK)) != sorted(verbi_lettura_attesi):
        raise SystemExit("PREFLIGHT FALLITO: i verbi di lettura dei "
                         "cataloghi non sono quelli attesi "
                         f"{verbi_lettura_attesi}")
    print(f"    il plugin dichiara i cinque bracci {BRACCI}, K={plugin.K}, "
          f"cataloghi ristretti lato client", flush=True)

    # --- gli import del plugin, QUELLI DIFFERITI DENTRO LE FUNZIONI inclusi
    # La corsa del 20-12 e' morta su Kaggle dopo sei minuti con zero
    # generazioni: il plugin importava gbench.runners.eval_suite (singolare)
    # DENTRO _run_eval_suite, e il modulo esiste solo al plurale. Importare
    # il modulo del plugin non fa scattare gli import dentro le funzioni:
    # la preflight vedeva verde. Qui controlla-import.py risolve OGNI
    # istruzione di import del sorgente del plugin — a qualsiasi profundita' —
    # nell'interprete della corsa, verificando che ogni modulo esista (la
    # classe ModuleNotFoundError). Non esegue il codice dei moduli: su
    # Windows gbench.runners non si importa nemmeno (UnixStreamServer), ma
    # i file ci sono e su Kaggle Linux l'import riesce.
    interprete = _interprete_della_corsa()
    r = subprocess.run([interprete,
                        REPO + "/strumenti/bench/controlla-import.py",
                        PLUGIN], cwd=REPO)
    if r.returncode != 0:
        raise SystemExit("PREFLIGHT FALLITO: un import del plugin non si "
                         "risolve nell'ambiente della corsa (vedi sopra): "
                         "e' la classe di errore che ha fermato la corsa del "
                         "20-12 su Kaggle dopo sei minuti. La corsa non "
                         "parte.")
    print("    tutti gli import del plugin risolvono nell'interprete della "
          "corsa (differiti inclusi)", flush=True)

    # --- l'identita' del motore per il braccio controllo ------------------
    # caching.py --confronta ri-misura (a)(b)(c) della FASE 13 sul motore
    # compilato qui e le confronta numero per numero coll'estratto
    # committato: non si ripubblicano, si verifica che le scelte di search
    # del motore siano quelle dell'estratto (il braccio ddbb-prefill
    # controllo deve essere identico alla fase 13).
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
        raise SystemExit("PREFLIGHT FALLITO: le misure della fase 13 "
                         "ricalcolate su questo motore divergono "
                         "dall'estratto committato (vedi sopra): il braccio "
                         "controllo non sarebbe identico. La corsa non parte.")
    print("    motore identico all'estratto della fase 13 (scelte di "
          "search del braccio controllo)", flush=True)

    # --- la meccanica dei bracci nuovi, sul motore di qui -----------------
    # prova-fase14.py verifica i gate [F1]-[F7] dichiarati in
    # preregistrazione §2: cataloghi ristretti, responding di open con
    # chiave piena e di search a un token, lettore k3 con pacchetti da K
    # note, identita' byte per byte dei due controlli.
    r = subprocess.run([sys.executable,
                        REPO + "/strumenti/bench/prova-fase14.py"],
                       cwd=REPO, env=ambiente)
    if r.returncode != 0:
        raise SystemExit("PREFLIGHT FALLITO: la meccanica dei bracci nuovi "
                         "non torna sul motore di questa corsa (vedi sopra): "
                         "la corsa non parte.")
    print("    meccanica dei bracci nuovi verificata sul motore (gate "
          "[F1]-[F7])", flush=True)
    print("PREFLIGHT VERDE: cinque bracci, stesso catalogo piccolo, lessico "
          "del banco, corpus identico, motore identico, meccanica verificata",
          flush=True)


preflight(BINARIO, MODO, VERBI_ATTESI, VERBI_LETTURA_ATTESI)

print(f">>> preflight fase 14: DDBB_MCP_BIN={BINARIO} DDBB_MCP_MODO={MODO} "
      f"plugin={PLUGIN} commit={COMMIT}", flush=True)
if SOLO_PREFLIGHT:
    print(">>> DDBB_SOLO_PREFLIGHT=1: preflight verde, mi fermo qui — "
          "nessuna GPU spesa.", flush=True)
    print(">>> RICORDO: il lancio GPU resta BLOCCATO finche' COMMIT non e' "
          f"pinnato a un commit su GitHub (ora COMMIT={COMMIT!r}): si pinna "
          "dopo il push autorizzato dall'umano, non si aggira.", flush=True)
    raise SystemExit(0)
if COMMIT == "DA_PINNARE":
    raise SystemExit("PREFLIGHT FALLITO: COMMIT non e' pinnato — un albero "
                     "che non si sa quale sia non si misura. Si pinna lo sha "
                     "del commit pushato che introduce banco/ddbb_fase14.py "
                     "e questo script, dopo l'autorizzazione dell'umano.")
if os.path.isdir(REPO):
    testa = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                           text=True, capture_output=True).stdout.strip()
    print(f"    albero sotto misura: {testa} (atteso {COMMIT})", flush=True)
    if not COMMIT.startswith(testa):
        raise SystemExit(f"PREFLIGHT FALLITO: la repo e' a {testa!r}, il pin "
                         f"e' {COMMIT!r}: con un altro albero il confronto "
                         f"non vale.")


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
    trovati = sorted((p for p in glob.glob(
        RISULTATI + f"/*/eval_{EVAL_NAME}_*.json")
        if nome in os.path.basename(p)),
        key=os.path.getmtime)
    return trovati[-1] if trovati else None


def verdetto(prima):
    """I numeri che dicono se la corsa e' viva: status, campioni, e i cinque
    bracci. Una corsa morta a meta' ha exit 0 lo stesso."""
    try:
        for percorso in [p for p in glob.glob(
                RISULTATI + f"/*/eval_{EVAL_NAME}_*.json")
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
        print("    -> risultati-fase14.zip aggiornato (scaricabile ORA)",
              flush=True)
        continue
    t0 = time.time()
    r = subprocess.run(["gbench",
        "--evals-only", "--eval-plugins-dir", REPO + "/banco",
        "--evals", EVAL_NAME,
        "--max-output-tokens", "4096",
        "--remote-endpoint", "http://127.0.0.1:8000/v1",
        "--tokenizer", m, "--served-model-id", m,
        "--results-dir", RISULTATI,
        "--tags", "fase14-kaggle-" + nome])
    print(f"    exit {r.returncode} in {time.time()-t0:.0f}s", flush=True)
    verdetto(t0)
    serve.terminate()
    serve.wait()                               # la VRAM torna libera
    log.close()
    time.sleep(5)
    zip_aggiornato()
    print("    -> risultati-fase14.zip aggiornato (scaricabile ORA)", flush=True)

print(">>> corse finite e zip aggiornato: il riepilogo (cella 3) dice dove "
      "sono i file e quali numeri estrarre.")


# --- cella 3: il riepilogo (i cinque bracci, i numeri che decidono) --
def riepilogo():
    """I numeri che decidono: i cinque bracci a 500 task, e le soglie P1-P3
    preregistrate con cui si leggono."""
    print("\n" + "=" * 72)
    print("IL RIEPILOGO: cinque bracci, 500 task ognuno, tre modelli")
    print("=" * 72)
    trovati = sorted(glob.glob(RISULTATI + f"/*/eval_{EVAL_NAME}_*.json"))
    if not trovati:
        print("NESSUN RESULT: la corsa non ha scritto niente (guarda i log "
              "vllm-*.log nel file browser).")
        return
    for percorso in trovati:
        with open(percorso, encoding="utf-8") as f:
            dato = json.load(f)
        motore = dato.get(EVAL_NAME, {}) or {}
        categorie = dato.get("category_accuracy", {}) or {}
        nome = (dato.get("model") or os.path.basename(percorso))
        nome = nome.replace(f"eval_{EVAL_NAME}_", "").split("_")[0].split("/")[-1]
        print(f"\n[{nome}]  status={dato.get('status')} "
              f"campioni={dato.get('total_questions')} "
              f"senza_risposta={dato.get('failed_requests')} "
              f"accuracy_totale={dato.get('accuracy')}")
        for braccio in BRACCI:
            voce = categorie.get(braccio) or {}
            print(f"  {braccio:<18} accuracy={voce.get('accuracy')}  "
                  f"su {voce.get('total')} task")
        print(f"  motore: modo={motore.get('modo')} "
              f"bracci={motore.get('bracci')} "
              f"k_lettori={motore.get('k_lettori')} "
              f"cataloghi={motore.get('cataloghi')}")
        k3 = motore.get("prefill_k3") or {}
        print(f"  prefill_k3: voci={k3.get('voci')} corti={k3.get('corti')} "
              f"silenzi={k3.get('silenzi')} "
              f"senza_template={k3.get('senza_template')}")

    print("\n" + "=" * 72)
    print("I NUMERI CHE DECIDONO — le soglie preregistrate (P1-P3)")
    print("=" * 72)
    print("""Dal result JSON, per ogni braccio: accuracy, correct, total.
Poi si estraggono i verdetti (tre bit per domanda e braccio: correctness,
rifiuto col pattern verdetti.RIFIUTO, giusto-ma-rifiutato) con lo
strumento che si scrivera' COI RISULTATI, sul modello di
strumenti/bench/fase13.py. Le soglie, dichiarate in
didattica/preregistrazione-fase14.md §5:
  P1. su 1.5B: ddbb-open OPPURE ddbb-1tok >= 95% col righello del banco?
      (il controllo ddbb era 79,8%)
  P2. su 1.5B con ddbb-prefill-k3: (a) tasso di rifiuto nei task password
      <= 5% (atteso ~1-2%; il controllo era 88,7% su prompt da 1 nota);
      (b) accuracy col SECONDO righello > 71,4% (il valore del controllo)
  P3. ddbb-open vs ddbb e ddbb-1tok vs ddbb su 1.5B, regola H5
      (>= 5 punti E p esatto di McNemar < 0,05): se NESSUNO dei due
      supera la soglia, l'ipotesi della forma dell'interazione e'
      FALSIFICATA e il problema e' altrove.
Metriche registrate oltre all'accuracy: accuracy per famiglia, n-hit medi
della prima search, conversione gold->corretto, quota di query conformi
all'istruzione di un token (ddbb-1tok, dai transcript), tasso di rifiuto
per (famiglia x n_note iniettate), task k3 con meno di 3 note.
  failed_requests ... deve essere 0 su tutti e tre i modelli, 2500
                     campioni ciascuno (500 x 5).
  OGNI differenza si legge con la soglia H5: sotto i 5 punti o con
  p >= 0.05 si pubblica il numero e la parola «non rilevante».
  I DUE RIGHELLI si pubblicano sempre insieme: l'accuracy come la conta
  il banco e quella senza i campioni «giusto ma rifiutato».

COME SI LEGGE
- P1 verificata: la forma della query era il collo di bottiglia del braccio
  a tool su 1.5B; la cura sta nel catalogo e nella lezione, non nel motore.
- P2 verificata: il rifiuto era indotto dal prompt da 1 nota; con 3 note
  il guardrail non scatta (o scatta molto meno).
- P3 falsificata: ne' open ne' la query a un token muovono l'1.5B — si
  scrive nel registro in coda alla preregistrazione, senza riscrivere la
  storia.
I byte di questa corsa si leggono col solito strumento:
  python strumenti/bench/consumo.py <cartella-dei-result>""")
    print("\nA casa: scarica risultati-fase14.zip e mettilo in "
          "gbench-study/colab-risultati/fase14/, poi si scrive lo strumento")
    print("di estrazione dei verdetti (sul modello di fase13.py) e si contano")
    print("le coppie discordanti per domanda contro le soglie P1-P3.")
    print("FINE: premi Save Version per congelare l'output per sempre.")


riepilogo()
