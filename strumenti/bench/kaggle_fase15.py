# =====================================================================
# ddbb - FASE 15 su KAGGLE ("la forma dell'interazione OLTRE Qwen2.5":
# 150 task, UN modello Nanbeige4.3-3B, cinque bracci accoppiati)
#
# VARIAZIONE DATATA 24-12 (riga del 24-12 in coda a
# didattica/preregistrazione-fase15.md): la corsa e' RIDOTTA da 500 a 150
# task (50 per famiglia x 3 = 750 generazioni) dopo che la prima corsa e'
# stata cancellata dal limite di sessione Kaggle (~12 h). Le ipotesi P1-P3
# e le soglie NON cambiano; la conseguenza statistica DICHIARATA (soglia di
# 5 punti = 7,5 task, potenza di McNemar ridotta, esito nullo meno
# conclusivo) sta in coda al registro, non qui riscritta.
#
# PERCHE' QUESTA FASE ESISTE
#   La fase 14 ha verificato su Qwen2.5-1.5B che il collo di bottiglia e'
#   la FORMA DELL'INTERAZIONE (P1: ddbb-open 96,2% e ddbb-1tok 96,6% contro
#   il controllo ddbb 79,0%; P3: +17,2/+17,6 pt con p esatto McNemar
#   < 0,05) e che il rifiuto del prefill e' indotto dalla forma del prompt
#   da 1 nota (P2: rifiuti password 85,0% del controllo contro 1,8% del k3).
#   Questa fase chiede se il risultato SI GENERALIZZA oltre la famiglia
#   Qwen2.5: stesso corpus, stessi cinque bracci, UN modello mai misurato
#   dal banco, Nanbeige/Nanbeige4.3-3B.
#
# PASSO 0 — VERIFICA DEL MODELLO FATTA PRIMA (in
# didattica/preregistrazione-fase15.md §0, con URL e righe)
#   - repo HF esatto: Nanbeige/Nanbeige4.3-3B, sha
#     2840e39d4ab71e0b7fc34c9ee2b3acfcae134a12, Apache-2.0; e' LUI la
#     variante instruct/chat (nell'org esistono -Base per 4.2-3B e 4.3-33B,
#     NON per 4.3-3B);
#   - il chat template supporta il tool calling: blocco <tools> passando
#     tools, formati xml (default) e json, tool_response nei turni, token
#     speciali <tool_call>=166105 e </tool_call>=166106;
#   - il README del modello prescrive vLLM con --tool-call-parser
#     qwen3_coder --reasoning-parser qwen3 --enable-auto-tool-choice;
#   - vLLM 0.34.0 (lo STESSO pin della fase 14) lo serve via backend
#     transformers: registry tag v0.34.0 riga 796, "NanbeigeForCausalLM":
#     ("transformers", "TransformersForCausalLM").
#
# COSA SI DICHIARA PRIMA (in didattica/preregistrazione-fase15.md, commit 52972cd)
#   - corpus della fase 13/14, seme 20261129, estratto committato
#     (strumenti/bench/verdetti/baseline-500.json, 501 fatti e 500 domande).
#     VARIAZIONE 24-12: la corsa usa 150 task (50 per famiglia); la preflight
#     verifica la taglia dichiarata [G1] e il prefisso delle password [G2],
#     e DICHIARA il limite [L1]: col seme consumato in modo diverso il
#     corpus 150 NON e' un sottoinsieme verificabile dell'estratto 500
#     (misurato: 59/150 fatti e domande con gold concorde presenti), quindi
#     il confronto per-task con le fasi 13/14 non e' possibile su questa
#     corsa. Dettagli in preflight e nel registro.
#   - UN solo modello: Nanbeige/Nanbeige4.3-3B (vllm 0.34.0, parser
#     qwen3_coder + reasoning-parser qwen3 come prescrive il README del
#     modello; la fase 14 usava hermes per Qwen2.5).
#   - cinque bracci accoppiati, NELL'ORDINE contratto della fase 14
#     (idx % 5): ddbb (controllo), ddbb-open, ddbb-1tok, ddbb-prefill
#     (controllo), ddbb-prefill-k3. Una generazione per task, temperatura 0.
#   - MODO NON-THINKING dichiarato (enable_thinking=False): il template di
#     Nanbeige ha il thinking acceso di default; gbench lo spegne col flag
#     thinking=False del plugin.
#   - ipotesi P1-P3 adattate (prereg. §5): P1 generalizzazione = ddbb-open
#     OPPURE ddbb-1tok battono ddbb di >= 5 pt con p esatto McNemar < 0,05
#     anche su Nanbeige (regola H5); P2 prefill-k3 con rifiuti password
#     <= 5% e secondo righello sopra il controllo; P3 falsificazione
#     dichiarata se nessuno dei due confronti supera H5.
#   - Implementazione nel layer banco/plugin (banco/ddbb_fase15.py): il
#     plugin RIUSA le funzioni del plugin della fase 14 (import, non copia:
#     stessi cataloghi, stesse lezioni, stessi lettori, campioni costruiti
#     da fase14._campioni). Nessun file C toccato.
#   - `--max-model-len 8192` (come la fase 14: manca il braccio
#     context-full; il modello dichiara 512K di contesto, 8192 e' una scelta
#     del banco).
#
# LA PREFLIGHT
#   Come la fase 14 (filo, modo small, catalogo dei tre verbi, trappola
#   with_values, lessico del chiamante, gate degli import del plugin, rigira di
#   caching.py --confronta come gate di identita' del motore) Piu' il
#   controllo di RIUSO: il plugin della fase 15 deve usare le meccaniche
#   della fase 14 (BRACCI e cataloghi identici per costruzione, campioni
#   da fase14._campioni nel sorgente).
#   VARIAZIONE 24-12 sul corpus: non piu' «riga per riga contro l'estratto»
#   (impossibile: la corsa e' a 150 task, l'estratto e' a 500 e il seme si
#   consuma in modo diverso). Ora: [G1] taglia dichiarata esatta, [G2]
#   prefisso delle password identico all'estratto, [L1] limite DICHIARATO
#   (corpus 150 non sottoinsieme verificabile dell'estratto 500: confronto
#   per-task con le fasi 13/14 non possibile, ancoraggi P1-P3 dentro la
#   corsa). I gate del MOTORE (caching.py --confronta, prova-fase14.py)
#   girano alla taglia della fase 13/14 (167/500), perche' verificano il
#   motore e i costruttori contro estratti a 500 task: la taglia della corsa
#   non cambia ne' l'uno ne' gli altri.
#   - strumenti/bench/prova-fase14.py col binario della corsa: la meccanica
#     dei bracci E' quella della fase 14 (gate [F1]-[F7]), rigirata sul
#     motore di questa corsa.
#
# PREMESSE: GPU T4, Internet ON, una GPU sul piano gratuito. Tempo: ore, non
# minuti (750 generazioni; la stima onesta e' nella riga del 24-12 in coda al
# registro: ~3,5-4,2 h a 16-20 s/generazione, entro il limite di sessione). Lo
# zip si riscrive dopo OGNI modello; un modello col result gia' scritto non
# si rifa' (DDBB_RIPRENDI=1).
#
# IL PIN DEL COMMIT: COMMIT e' pinnato allo sha del commit pushato che
# introduce la taglia corrente (vedi il commento sopra COMMIT). Il kernel
# clona da GitHub e fa checkout di COMMIT: finche' quel commit non e' su
# GitHub, il lancio GPU si RIFIUTA di partire (vedi sotto). Non si aggira:
# si dice all'umano.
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

#: l'UNICO modello della fase 15: Nanbeige4.3-3B, il piu' recente della
#: famiglia Nanbeige 3B (Apache-2.0). Il repo HF E' la variante instruct/chat
#: (nessun -Base esiste per 4.3-3B: verificato nel PASSO 0, prereg. §0).
MODELLI = [
    "Nanbeige/Nanbeige4.3-3B",
]

#: la REVISIONE HF pinnata del modello: lo sha di main verificato via API
#: HF il 21-12 (lastModified 2026-12-11, precedente alla corsa fallita:
#: e' esattamente il codice che quella corsa avrebbe eseguito). Il repo
#: contiene codice custom (tag "custom_code", auto_map in config): con
#: --trust-remote-code vLLM lo ESEGUE. Pinnare la revisione rende quel
#: codice immutabile e ispezionabile a uno sha noto invece che a un main
#: mobile: e' la ragione per cui il rischio e' accettabile qui (modello
#: pubblico, Apache-2.0, non gated). Dichiarato nel commit del fix.
REVISIONE_HF = "2840e39d4ab71e0b7fc34c9ee2b3acfcae134a12"

#: la taglia della CORSA: RIDOTTA il 24-12 (riga datata in coda a
#: didattica/preregistrazione-fase15.md) da 167+167+166=500 task a
#: 50+50+50=150 task (750 generazioni), dopo la cancellazione della prima
#: corsa per il limite di sessione Kaggle (~12 h a 16-20 s/generazione, il
#: backend transformers di vLLM su Nanbeige e' lento). Le ipotesi e le soglie
#: non cambiano; la conseguenza statistica e' DICHIARATA nel registro.
TASK_PER_TIPO = "50"
TASK_TOTALI = "150"

#: la taglia dei gate di identita' del MOTORE (caching.py --confronta e
#: prova-fase14.py nella preflight): RESTA quella della fase 13/14
#: (167 + 167 + 166 = 500). Quei gate confrontano il motore e i costruttori
#: con estratti committati a 500 task e verificano cose che la taglia della
#: corsa non cambia (le scelte di search del motore, la meccanica dei
#: bracci): farli girare a 150 li farebbe diverger in silenzio. Dichiarato
#: nella preflight e nel registro (riga del 24-12).
TAGLIA_GATE_PER_TIPO = "167"
TAGLIA_GATE_TOTALI = "500"

LAVORO = os.environ.get("DDBB_LAVORO", "/kaggle/working")
REPO = os.environ.get("DDBB_REPO", LAVORO + "/ddbb")
BINARIO = os.environ.get("DDBB_MCP_BIN", REPO + "/mcp_server")
PLUGIN = os.environ.get("DDBB_PLUGIN", REPO + "/banco/ddbb_fase15.py")
#: l'estratto committato della fase 13 (501 fatti, 500 domande): NON e'
#: quello della taglia di questa corsa (150 task, variabile 24-12) e non si
#: tocca. La preflight ci verifica contro il prefisso delle password [G2] e
#: DICHIARA il limite [L1] sul resto (vedi la sezione corpus in preflight).
#: Generato da `baseline.py --da-banco --estrai --nome-estratto
#: baseline-500.json` con DDBB_TASK_PER_TIPO=167 DDBB_TASK_TOTALI=500.
ESTRATTO = REPO + "/strumenti/bench/verdetti/baseline-500.json"
#: l'estratto della baseline del prompt caching della fase 13: qui non si
#: ripubblica, si RIGIRA come gate di identita' del motore (il braccio
#: controllo ddbb-prefill deve fare le stesse scelte di search).
ESTRATTO_CACHING = REPO + "/strumenti/bench/verdetti/fase13-caching.json"
RISULTATI = LAVORO + "/results-fase15"
ZIP = LAVORO + "/risultati-fase15.zip"

#: il nome della eval (il plugin banco/ddbb_fase15.py espone
#: run_ddbb_fase15): i file dei result saranno eval_ddbb_fase15_*.json.
EVAL_NAME = "ddbb_fase15"

#: il commit SOTTO MISURA: il kernel clona da GitHub e fa checkout di
#: COMMIT. Pinnato al commit del 24-12 che riduce la corsa a 150 task
#: (750 generazioni): l'albero sotto misura deve essere quello con la
#: taglia dichiarata nel registro (riga del 24-12), non quello della
#: corsa cancellata. Si ripinna dopo OGNI push autorizzato dall'umano,
#: copiando lo sha qui sotto.
COMMIT = "b4076942b1b4e89d6c3f6927df2c8fa825a93584"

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

#: i cinque bracci, NELLO STESSO ORDINE di BRACCI in banco/ddbb_fase15.py
#: (che li riusa da banco/ddbb_fase14.py): il ri-punteggio ricava il braccio
#: dal numero del campione, quindi l'ordine e' un contratto, non un gusto.
#: Dichiarato in preregistrazione §1.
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
    """Filo, modo, catalogo, lessico, il corpus della corsa (taglia esatta
    [G1], prefisso password [G2], limite dichiarato [L1] — variabile 24-12:
    la corsa e' a 150 task, l'estratto committato resta a 500 e il corpus
    150 non ne e' sottoinsieme verificabile), l'identita' del motore per il
    braccio controllo e la meccanica dei bracci (gate alla taglia 167/500,
    dichiarata)."""
    print("[PREFLIGHT] filo, modo small, catalogo, lessico, corpus della "
          "corsa (taglia [G1], prefisso [G2], limite dichiarato [L1]), "
          "meccanica dei bracci", flush=True)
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
            "clientInfo": {"name": "preflight-fase15", "version": "1"}})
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

    # --- il corpus: la fixture della corsa contro l'estratto committato ---
    # VARIAZIONE DATATA 24-12 (registro in didattica/preregistrazione-fase15.md):
    # la corsa e' ridotta a 150 task (50 per famiglia); l'estratto committato
    # RESTA quello a 500 task e non si tocca. Con la taglia diversa il
    # generatore consuma il seme in modo diverso: le password (prima famiglia
    # pescata) restano un prefisso identico, ma rinnovi e contatti sono un
    # ALTRO pescaggio — misurato in locale il 24-12: 59/150 fatti presenti
    # nell'estratto, 59/150 domande con gold concorde. L'identita' col
    # sottoinsieme NON e' verificabile: la si DICHIARA come limite [L1] qui
    # sotto invece di forzare il verde. Restano gate con soglia numerata:
    #  [G1] la fixture produce ESATTAMENTE la taglia dichiarata (fatti, task,
    #       quote per famiglia);
    #  [G2] le password della corsa sono il PREFISSO di quelle dell'estratto
    #       (la famiglia che il seme consuma per prima non dipende dalla
    #       taglia: se questo saltasse, il generatore sarebbe cambiato).
    if not os.path.isfile(ESTRATTO):
        raise SystemExit(f"PREFLIGHT FALLITO: manca l'estratto {ESTRATTO}")
    with open(ESTRATTO, encoding="utf-8") as f:
        estratto = json.load(f)
    sys.path.insert(0, REPO + "/banco")
    import ddbb_fase15 as plugin        # noqa: E402  (dopo il sys.path)
    import ddbb_memory as fixture       # noqa: E402
    import random
    fatti_oggi = [[k, v] for k, v in fixture._genera_fatti()]
    task_oggi = fixture._genera_task(
        [tuple(x) for x in fatti_oggi], random.Random(fixture.SEME))
    domande_oggi = [{"domanda": t["q"], "gold": t["gold"]} for t in task_oggi]

    # [G1] la taglia dichiarata, esatta: fatti, task, quote per famiglia.
    per_tipo = int(TASK_PER_TIPO)
    totale = int(TASK_TOTALI)
    base, resto = divmod(totale, 3)
    quote_attese = [min(per_tipo, base + (1 if i < resto else 0))
                    for i in range(3)]
    fatti_attesi = (max(40, min(per_tipo, fixture.FATTI_PER_TIPO))
                    + 2 * max(30, min(per_tipo, fixture.FATTI_PER_TIPO)))
    quote_oggi = [sum(1 for t in task_oggi if t["cat"] == cat)
                  for cat in ("password", "renewal", "contact")]
    if (len(fatti_oggi) != fatti_attesi or len(task_oggi) != totale
            or quote_oggi != quote_attese):
        raise SystemExit(
            f"PREFLIGHT FALLITO [G1]: la fixture non produce la taglia "
            f"dichiarata. Fatti {len(fatti_oggi)} (attesi {fatti_attesi}), "
            f"task {len(task_oggi)} (attesi {totale}), quote {quote_oggi} "
            f"(attese {quote_attese}). TASK_PER_TIPO={TASK_PER_TIPO} "
            f"TASK_TOTALI={TASK_TOTALI}: e' quella del commit pinnato?")
    print(f"    [G1] taglia esatta: {len(fatti_oggi)} fatti, "
          f"{len(task_oggi)} task, quote password/rinnovi/contatti "
          f"{quote_oggi} (attese {quote_attese})", flush=True)

    # [G2] le password della corsa sono il prefisso di quelle dell'estratto.
    pwd_oggi = [f for f in fatti_oggi if f[0].startswith("secrets/")]
    pwd_estratto = [f for f in estratto["corpus"]
                    if f[0].startswith("secrets/")]
    if len(pwd_oggi) != per_tipo or pwd_oggi != pwd_estratto[:len(pwd_oggi)]:
        raise SystemExit(
            f"PREFLIGHT FALLITO [G2]: le {len(pwd_oggi)} password della corsa "
            f"non sono il prefisso delle {len(pwd_estratto)} dell'estratto "
            f"committato: il generatore e' cambiato e nemmeno la famiglia di "
            f"testa e' piu' confrontabile con le fasi pubblicate.")
    print(f"    [G2] le {len(pwd_oggi)} password della corsa sono il "
          f"prefisso delle {len(pwd_estratto)} dell'estratto", flush=True)

    # [L1] LIMITE DICHIARATO, non un gate: rinnovi, contatti e le gold delle
    # domande sono un altro pescaggio (stesso generatore, stesso seme, ma il
    # seme si consuma in modo diverso quando la taglia cambia). Si misura e
    # si stampa invece di nasconderlo: il confronto PER-TASK coi numeri delle
    # fasi 13/14 non e' possibile su questa corsa; gli ancoraggi di P1-P3
    # restano i controlli di Nanbeige misurati nella stessa corsa
    # (preregistrazione §3), accoppiati per task DENTRO la corsa.
    insieme_estratto = {tuple(x) for x in estratto["corpus"]}
    fatti_comuni = sum(1 for f in fatti_oggi if tuple(f) in insieme_estratto)
    domande_estratto = {(d["domanda"], d["gold"])
                        for d in estratto["domande"]}
    domande_comuni = sum(1 for d in domande_oggi
                         if (d["domanda"], d["gold"]) in domande_estratto)
    print(f"    [L1] LIMITE DICHIARATO (registro 24-12): il corpus di questa "
          f"corsa NON e' un sottoinsieme verificabile dell'estratto a 500 "
          f"task — misurati ora: {fatti_comuni}/{len(fatti_oggi)} fatti e "
          f"{domande_comuni}/{len(domande_oggi)} domande (testo+gold) "
          f"presenti nell'estratto. Confronto per-task con le fasi 13/14: "
          f"NON possibile; ancoraggi P1-P3: i controlli di Nanbeige nella "
          f"stessa corsa.", flush=True)
    print(f"    corpus della corsa: {len(fatti_oggi)} fatti, "
          f"{len(domande_oggi)} domande, "
          f"{sum(len(f'{k}: {v}\\n'.encode()) for k, v in fatti_oggi)} byte",
          flush=True)

    # --- il plugin: i cinque bracci, nell'ordine contratto, e il RIUSO ------
    # Il plugin della fase 15 NON ridefinisce le meccaniche: le riusa dalla
    # fase 14 (import, non copia). Qui si verifica il riuso invece di
    # cercare i letterali nel sorgente (che per definizione non ci sono).
    import ddbb_fase14 as plugin14      # noqa: E402
    if list(plugin.BRACCI) != list(BRACCI):
        raise SystemExit(f"PREFLIGHT FALLITO: il plugin dichiara i bracci "
                         f"{list(plugin.BRACCI)}, attesi {BRACCI}: "
                         "l'ordine e' un contratto (idx % 5).")
    if plugin.BRACCI is not plugin14.BRACCI:
        raise SystemExit("PREFLIGHT FALLITO: i BRACCI del plugin fase 15 non "
                         "SONO quelli della fase 14 (riuso strutturale "
                         "rotto): i bracci devono essere riusati, non "
                         "ricopiati.")
    for nome_attr in ("CATALOGO_DDBB", "CATALOGO_OPEN", "CATALOGO_1TOK", "K"):
        if getattr(plugin, nome_attr) is not getattr(plugin14, nome_attr):
            raise SystemExit(f"PREFLIGHT FALLITO: {nome_attr} del plugin "
                             "fase 15 non e' quello della fase 14: il riuso "
                             "strutturale e' rotto.")
    sorgente_plugin = open(PLUGIN, encoding="utf-8").read()
    for riuso in ("fase14._campioni", "fase14._leggi_ddbb_k3"):
        if riuso not in sorgente_plugin:
            raise SystemExit(f"PREFLIGHT FALLITO: nel sorgente del plugin "
                             f"fase 15 manca il riuso {riuso!r}: i campioni "
                             "e i lettori devono venire dalla fase 14.")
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
          f"cataloghi ristretti lato client, meccaniche RIUSATE dalla "
          f"fase 14 (verificato)", flush=True)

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
    #
    # VARIAZIONE 24-12 DICHIARATA: questo gate (e prova-fase14.py qui sotto)
    # gira alla TAGLIA DELLA FASE 13/14 (TAGLIA_GATE_*, 167/500), NON a
    # quella della corsa (150). Perche': confronta il motore con estratti
    # committati a 500 task e verifica scelte del motore e meccanica dei
    # bracci, che la taglia della corsa non cambia; a 150 divergerebbe in
    # silenzio per la sola taglia. Il corpus della corsa e' verificato
    # sopra ([G1][G2]) col limite dichiarato [L1].
    if not os.path.isfile(ESTRATTO_CACHING):
        raise SystemExit(f"PREFLIGHT FALLITO: manca l'estratto "
                         f"{ESTRATTO_CACHING}")
    ambiente = dict(os.environ)
    ambiente["DDBB_TASK_PER_TIPO"] = TAGLIA_GATE_PER_TIPO
    ambiente["DDBB_TASK_TOTALI"] = TAGLIA_GATE_TOTALI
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

    # --- la meccanica dei bracci, sul motore di qui -----------------------
    # prova-fase14.py verifica i gate [F1]-[F7] dichiarati in
    # preregistrazione-fase14.md §2: cataloghi ristretti, responding di open
    # con chiave piena e di search a un token, lettore k3 con pacchetti da K
    # note, identita' byte per byte dei due controlli. La meccanica dei
    # bracci della fase 15 E' quella della fase 14 (il plugin la riusa per
    # costruzione, verificato sopra): il gate si rigira sul motore di questa
    # corsa.
    r = subprocess.run([sys.executable,
                        REPO + "/strumenti/bench/prova-fase14.py"],
                       cwd=REPO, env=ambiente)
    if r.returncode != 0:
        raise SystemExit("PREFLIGHT FALLITO: la meccanica dei bracci "
                         "non torna sul motore di questa corsa (vedi sopra): "
                         "la corsa non parte.")
    print("    meccanica dei bracci verificata sul motore (gate "
          "[F1]-[F7], la stessa della fase 14, alla taglia di gate 167/500)",
          flush=True)
    print("PREFLIGHT VERDE: cinque bracci, stesso catalogo piccolo, lessico "
          "del banco, taglia dichiarata verificata [G1], prefisso password "
          "identico [G2], limite del corpus DICHIARATO [L1], motore "
          "identico, meccanica verificata", flush=True)


preflight(BINARIO, MODO, VERBI_ATTESI, VERBI_LETTURA_ATTESI)

print(f">>> preflight fase 15: DDBB_MCP_BIN={BINARIO} DDBB_MCP_MODO={MODO} "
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
                     "del commit pushato che introduce banco/ddbb_fase15.py "
                     "e questo script, dopo l'autorizzazione dell'umano.")
if os.path.isdir(REPO):
    testa = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                           text=True, capture_output=True).stdout.strip()
    print(f"    albero sotto misura: {testa} (atteso {COMMIT})", flush=True)
    if not COMMIT.startswith(testa):
        raise SystemExit(f"PREFLIGHT FALLITO: la repo e' a {testa!r}, il pin "
                         f"e' {COMMIT!r}: con un altro albero il confronto "
                         f"non vale.")


# --- cella 2: la corsa (un vllm serve, parser qwen3_coder del README) ---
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
    # Il parser e' quello che il README del modello prescrive (righe
    # 341-348): qwen3_coder legge il formato XML di default del template di
    # Nanbeige (tool_call_format='xml'); la fase 14 usava hermes per
    # Qwen2.5. Il reasoning-parser qwen3 separa il canale di ragionamento.
    serve = subprocess.Popen(
        ["vllm", "serve", m,
         "--tool-call-parser", "qwen3_coder",
         "--reasoning-parser", "qwen3",
         "--trust-remote-code",
         "--revision", REVISIONE_HF,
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
        print("    -> risultati-fase15.zip aggiornato (scaricabile ORA)",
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
        "--tags", "fase15-kaggle-" + nome])
    print(f"    exit {r.returncode} in {time.time()-t0:.0f}s", flush=True)
    verdetto(t0)
    serve.terminate()
    serve.wait()                               # la VRAM torna libera
    log.close()
    time.sleep(5)
    zip_aggiornato()
    print("    -> risultati-fase15.zip aggiornato (scaricabile ORA)", flush=True)

print(">>> corsa finita e zip aggiornato: il riepilogo (cella 3) dice dove "
      "sono i file e quali numeri estrarre.")


# --- cella 3: il riepilogo (i cinque bracci, i numeri che decidono) --
def riepilogo():
    """I numeri che decidono: i cinque bracci a 150 task (taglia ridotta
    24-12, registro in coda alla preregistrazione), e le soglie P1-P3
    preregistrate con cui si leggono."""
    print("\n" + "=" * 72)
    print(f"IL RIEPILOGO: cinque bracci, {TASK_TOTALI} task ognuno, "
          f"UN modello")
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
strumenti/bench/fase14.py. Le soglie, dichiarate in
didattica/preregistrazione-fase15.md §5:
  P1. su Nanbeige4.3-3B: ddbb-open OPPURE ddbb-1tok batte il controllo
      ddbb di >= 5 punti col righello del banco E p esatto di McNemar
      < 0,05 (regola H5)? (su Qwen2.5-1.5B l'effetto era +17,2/+17,6 pt)
  P2. su Nanbeige con ddbb-prefill-k3: (a) tasso di rifiuto nei task
      password <= 5% (riferimento fase 14 su 1.5B: controllo 85,0% -> k3
      1,8%); (b) accuracy col SECONDO righello SOPRA il controllo
      ddbb-prefill misurato nella stessa corsa (riferimento fase 14:
      71,4% -> 95,0%)
  P3. ddbb-open vs ddbb e ddbb-1tok vs ddbb su Nanbeige, regola H5
      (>= 5 punti E p esatto di McNemar < 0,05): se NESSUNO dei due
      supera la soglia, l'ipotesi della forma dell'interazione NON si
      generalizza oltre Qwen2.5 (falsificazione dichiarata).
Metriche registrate oltre all'accuracy: accuracy per famiglia, n-hit medi
della prima search, conversione gold->corretto, quota di query conformi
all'istruzione di un token (ddbb-1tok, dai transcript), tasso di rifiuto
per (famiglia x n_note iniettate), task k3 con meno di 3 note, e — per
questa fase — quanti turni di tool il modello fa in media per braccio.
""" + f"  failed_requests ... deve essere 0, {int(TASK_TOTALI) * len(BRACCI)} "
    f"campioni ({TASK_TOTALI} x {len(BRACCI)} x 1 modello).\n" + """
  NOTA 24-12 (registro in coda alla preregistrazione): corsa ridotta a
  150 task — la soglia H5 di 5 punti corrisponde a 7,5 task e la potenza
  di McNemar e' ridotta: un esito nullo sara' MENO conclusivo. Le soglie
  non cambiano; il confronto per-task con le fasi 13/14 non e' possibile
  (corpus 150 non sottoinsieme dell'estratto 500, limite dichiarato in
  preflight [L1]): gli ancoraggi sono i controlli di Nanbeige in corsa.
  OGNI differenza si legge con la soglia H5: sotto i 5 punti o con
  p >= 0.05 si pubblica il numero e la parola «non rilevante».
  I DUE RIGHELLI si pubblicano sempre insieme: l'accuracy come la conta
  il banco e quella senza i campioni «giusto ma rifiutato».

COME SI LEGGE
- P1 verificata: la forma dell'interazione si generalizza oltre Qwen2.5.
- P2 verificata: anche su Nanbeige il rifiuto era indotto dal prompt da 1
  nota; con 3 note il guardrail non scatta (o scatta molto meno).
- P3 falsificata: ne' open ne' la query a un token muovono Nanbeige — si
  scrive nel registro in coda alla preregistrazione, senza riscrivere la
  storia.
- Se i bracci a tool fanno zero tool call, la fase misura il template e
  non la forma della query: si pubblica il conto e si dichiara prima di
  giudicare P1-P3.
I byte di questa corsa si leggono col solito strumento:
  python strumenti/bench/consumo.py <cartella-dei-result>""")
    print("\nA casa: scarica risultati-fase15.zip e mettilo in "
          "gbench-study/colab-risultati/fase15/, poi si scrive lo strumento")
    print("di estrazione dei verdetti (sul modello di fase14.py) e si contano")
    print("le coppie discordanti per domanda contro le soglie P1-P3.")
    print("FINE: premi Save Version per congelare l'output per sempre.")


riepilogo()
