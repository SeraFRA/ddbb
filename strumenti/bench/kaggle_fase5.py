# =====================================================================
# ddbb - FASE 5 su KAGGLE (il catalogo che non annuncia cio' che non ha)
#
# LA DOMANDA DELLA FASE 5
#   La fase 4 ha chiuso la diagnosi del secondo salto: col contratto [S8]
#   il 3B sale a 85.42% (batte il contesto pieno a 66.67%, 41/48 contro
#   32/48, p=0.006), l'1.5B pareggia (64.58% = 64.58%) e lo 0.5B resta
#   sotto (35.42% contro 72.92%). Ma nei numeri e' rimasto un costo che
#   non e' un errore del modello: il 3B ha chiesto `modo:"addestrata"` 49
#   volte su 126 chiamate, perche' lo schema di `cerca` lo PUBBLICAVA. Il
#   contratto [S9] ha tolto quell'argomento dal profilo small (tabella
#   FACCIA_SMALL[]): due casi d'uso, due cataloghi.
#   Domande: (a) le chiamate del 3B scendono, o restano 126? (b) gli
#   errori-tool crollano da 49 a ~0? (c) l'accuracy si muove?
#
# L'IPOTESI DA FALSIFICARE
#   «[S9] toglie i turni sprecati senza toccare la sostanza». Si falsifica
#   se il 3B continua a chiedere `modo` (allora il modello non legge il
#   catalogo, e il catalogo non e' la leva) oppure se l'accuracy cambia
#   di piu' di quanto il numero di chiamate giustifichi.
#
# UNA MANOPOLA SOLA
#   Rispetto alla fase 4 cambia UNA cosa: il commit del server ([S9]). Sei
#   preflight, lo stesso catalogo di tre verbi, gli stessi 48 task a seme
#   fisso, hermes parser, --max-output-tokens 4096, suffisso conciso spento
#   in ENTRAMBE le fasi. Il braccio di confronto e' la fase 4, i cui numeri
#   stanno in FASE4 (letti dai file con lo stesso _conto_tool).
#
# LA SESTA PREFLIGHT E' LA RAGIONE DI QUESTA FASE
#   Nel profilo small lo schema di `cerca` NON deve contenere `modo` e la
#   descrizione NON deve nominare l'addestramento. Se quell'anello passa,
#   la corsa misura [S9]; se non passa, misura la fase 4 un'altra volta e
#   si ferma prima di spendere la GPU.
#
# RIPRESA E SALVATAGGIO
#   Lo zip cumulativo si riscrive dopo OGNI modello; con DDBB_RIPRENDI=1
#   (default) un modello che ha gia' il suo result viene saltato.
#
# PREMESSE: GPU T4, Internet ON, una sola GPU sul piano gratuito (non due
# in parallelo). Tempo stimato: ~40-60 min per i tre modelli.
#
# Niente magie `!`/`%cd`: lo script e' Python valido e si compila con
# `python -m py_compile` prima di incollarlo nei cell.
# =====================================================================

import glob
import importlib.util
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
BINARIO = os.environ.get("DDBB_MCP_BIN", REPO + "/mcp_server")
PLUGIN = os.environ.get("DDBB_PLUGIN", REPO + "/banco/ddbb_memory.py")
RISULTATI = LAVORO + "/results-fase5"          # separata dalla fase 4
ZIP = LAVORO + "/risultati-fase5.zip"

#: il commit SOTTO MISURA: contiene [S9]. Non e' `main` di oggi, e' l'albero
#: che la preflight verifica con git rev-parse prima di ogni corsa.
COMMIT = "710b1b4"

#: quanta storia portarsi dietro nel clone: il pin deve stare dentro.
PROFONDITA = 80

#: l'unica manopola: il modo del motore (tre verbi al server, due al modello).
MODO = "small"

#: il catalogo che il filo DEVE elencare in modo small (tabella PROFILI di
#: mcp_server.c [M17][S7]). Un numero diverso vuol dire che il modo non e'
#: quello, e la corsa si ferma prima di spendersi.
VERBI_ATTESI = ["cerca", "apri", "ricorda"]

#: i verbi di lettura che il plugin espone al modello (TOOL_LETTURA_SMALL).
VERBI_LETTURA_ATTESI = ["cerca", "apri"]

#: gli stessi pin della fase 1/2/3, con le stesse fonti: gbench alla versione
#: di questo checkout (pyproject.toml:21), vLLM alla versione MISURATA nel run
#: committed (results/11-30-213501/metadata.json -> engine.vllm_version).
PIN_GBENCH = "gbench==0.5.0.post1"
PIN_VLLM = "vllm==0.34.0"

#: la prova in locale: si ferma dopo la preflight (nessuna GPU, nessun pip).
SOLO_PREFLIGHT = os.environ.get("DDBB_SOLO_PREFLIGHT") == "1"

#: la ripresa: un modello col suo result gia' scritto non si rifa'.
RIPRENDI = os.environ.get("DDBB_RIPRENDI", "1") == "1"

#: Il braccio di confronto, gia' misurato: la FASE 4 (profilo small, con
#: [S8], senza [S9]). Ogni numero qui sotto viene dai file committed in
#: gbench-study/kaggle-output-fase4, letti con lo STESSO _conto_tool di
#: questo copione:
#:   chiamate   -> ddbb_memory.tool_chiamate
#:   errori     -> ddbb_memory.tool_errori (i 49 del 3B erano quasi tutti
#:                 `modo:"addestrata"`, che il catalogo pubblicava)
#:   verbi      -> nomi delle tool_calls nel tool_loop_transcript
#:   valore     -> campioni in cui una risposta di `cerca` PORTava il valore
#:   risolte    -> quante `apri` hanno dichiarato `risolto_da`
FASE4 = {
    "Qwen2.5-0.5B-Instruct": {"chiamate": 48, "errori": 0, "vuote": 4,
                              "apri_null": 4, "valore": 30, "risolte": 26,
                              "verbi": {"cerca": 18, "apri": 30},
                              "acc_ddbb": 35.42, "acc_context": 72.92},
    "Qwen2.5-1.5B-Instruct": {"chiamate": 52, "errori": 7, "vuote": 3,
                              "apri_null": 0, "valore": 45, "risolte": 0,
                              "verbi": {"cerca": 52},
                              "acc_ddbb": 64.58, "acc_context": 64.58},
    "Qwen2.5-3B-Instruct": {"chiamate": 126, "errori": 49, "vuote": 0,
                            "apri_null": 0, "valore": 48, "risolte": 0,
                            "verbi": {"cerca": 112, "apri": 15},
                            "acc_ddbb": 85.42, "acc_context": 66.67},
}

#: La previsione di [S9], scritta PRIMA della corsa: sul 3B gli errori
#: scendono da 49 a ~0 e le chiamate da 126 a ~80-100 (restano quelle
#: utili); l'accuracy non deve cambiare di piu' di qualche punto, perche'
#: 49 turni sprecati non erano 49 task sbagliati — il 3B li recuperava.
PREVISIONE = {"Qwen2.5-3B-Instruct": {"errori": 0, "chiamate": (80, 110),
                                      "acc_ddbb": (80.0, 90.0)}}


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
if not SOLO_PREFLIGHT:
    # transformers non pinnato: e' la versione che vLLM 0.34.0 pretende;
    # le dipendenze dei giudici t_eval NON servono a questo braccio.
    pip(PIN_GBENCH, PIN_VLLM, "transformers")
    if not os.path.isdir(REPO):
        sh("git", "clone", "--depth", str(PROFONDITA),
           "https://github.com/SeraFRA/ddbb", REPO)
    # il pin: l'albero sotto misura, non "main di oggi"
    sh("git", "checkout", "--quiet", COMMIT, cwd=REPO)
    sh("make", "mcp_server", cwd=REPO)   # niente -j: un comando solo

    #: gli env del braccio: li legge il plugin (non gbench). Impostati PRIMA
    #: della preflight, cosi' la preflight misura l'ambiente delle corse.
    os.environ["DDBB_MCP_BIN"] = BINARIO
    os.environ["DDBB_MCP_MODO"] = MODO
    # os.environ["DDBB_ANSWER_SUFFIX"] = "1"   # NO: spento in fase 4 e in
    # fase 4, altrimenti il confronto avrebbe due manopole.


# --- cella 1b: preflight del braccio ddbb (PRIMA delle corse) --------
class Filo:
    """Il filo MCP della preflight: un oggetto JSON per riga, stdin->stdout.

    Fa lo stesso mestiere di FiloMcp in banco/ddbb_memory.py (che non si
    importa senza gbench, e va rifatto qui perche' qui si vuole vedere il
    filo PRIMA di spendere una corsa): apre il processo col modo scelto
    nell'ambiente, saluta con initialize, elenca il catalogo, chiama i
    verbi. Niente db su disco: senza argomenti il motore nasce vuoto in
    RAM, quindi la preflight non lascia file e non prende il lucchetto.
    """

    def __init__(self, binario, modo):
        ambiente = dict(os.environ)
        ambiente["MOTORE_MCP_MODO"] = modo   # come FiloMcp: il modo va a lui
        self.proc = subprocess.Popen(
            [binario],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, bufsize=1, env=ambiente)
        self.id = 0

    def chiama(self, metodo, params):
        self.id += 1
        richiesta = {"jsonrpc": "2.0", "id": self.id, "method": metodo,
                     "params": params}
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(richiesta) + "\n")
        self.proc.stdin.flush()
        assert self.proc.stdout is not None
        riga = self.proc.stdout.readline()
        if not riga:
            raise RuntimeError("il filo MCP si e' chiuso prima della risposta")
        return json.loads(riga)

    def notifica(self, metodo):
        """Una notifica non ha id: il server non risponde, e non si legge."""
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0",
                                          "method": metodo}) + "\n")
        self.proc.stdin.flush()

    def tool(self, nome, argomenti):
        """tools/call: torna (testo del payload, c'e' un errore?)."""
        r = self.chiama("tools/call", {"name": nome, "arguments": argomenti})
        risultato = r.get("result") or {}
        testi = [c.get("text", "") for c in (risultato.get("content") or [])]
        return "\n".join(testi), bool(risultato.get("isError"))

    def chiudi(self):
        """Chiude il filo e legge lo stderr: dopo la chiusura il server
        esce, quindi la lettura non puo' bloccare."""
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


def _plugin_conosce_il_modo(percorso, modo):
    """Il PLUGIN della repo clonata deve sapere che esiste DDBB_MCP_MODO. Se
    l'albero fosse piu' vecchio, il plugin passerebbe MOTORE_MCP_MODO=
    deterministico e la corsa misurerebbe un altro mondo: si scoprirebbe a
    casa, a spesa fatta. Si importa il plugin vero e si chiama la sua
    _modo(), invece di fidarsi di un grep.

    Torna True se il plugin e' stato verificato davvero, False se l'import
    non e' riuscito per un motivo d'AMBIENTE (fuori da Linux: gbench tira
    dentro socketserver.UnixStreamServer, che su Windows non esiste). In quel
    caso non si ferma: il gate che conta resta il filo, che il modo lo legge
    dal server (initialize -> serverInfo.modo)."""
    if not os.path.isfile(percorso):
        raise SystemExit(f"PREFLIGHT FALLITO: manca il plugin {percorso}")
    spec = importlib.util.spec_from_file_location("banco_ddbb_memory_fase4",
                                                 percorso)
    modulo = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(modulo)
    except Exception as errore:
        print(f"    ATTENZIONE: il plugin {percorso} non si importa qui "
              f"({errore}). Il controllo del plugin salta; resta il gate del "
              f"filo (initialize/tools/list), che vede il modo vero.",
              flush=True)
        return False
    mancanti = [n for n in ("_modo", "TOOL_LETTURA_SMALL")
                if not hasattr(modulo, n)]
    if mancanti:
        raise SystemExit(f"PREFLIGHT FALLITO: {percorso} e' l'albero vecchio "
                         f"(mancano {mancanti}): senza DDBB_MCP_MODO il server "
                         f"girerebbe in deterministico.")
    scelto = modulo._modo()
    lettura = list(modulo.TOOL_LETTURA_SMALL)
    print(f"    plugin OK: _modo() -> {scelto!r}, verbi di lettura esposti "
          f"al modello -> {lettura}", flush=True)
    if scelto != modo:
        raise SystemExit(f"PREFLIGHT FALLITO: _modo() dice {scelto!r} con "
                         f"DDBB_MCP_MODO={os.environ.get('DDBB_MCP_MODO')!r},"
                         f" atteso {modo!r}")
    if lettura != VERBI_LETTURA_ATTESI:
        raise SystemExit(f"PREFLIGHT FALLITO: TOOL_LETTURA_SMALL e' "
                         f"{lettura}, atteso {VERBI_LETTURA_ATTESI}")
    return True


def preflight(binario, plugin, modo, verbi_attesi, verbi_lettura):
    """Cinque anelli, tutti PRIMA delle corse: il binario c'e' ed e'
    eseguibile; il plugin conosce il modo; il filo risponde a
    initialize/tools/list col catalogo ESATTO; i tre verbi fanno il loro
    mestiere e un verbo del profilo pieno e' rifiutato (la prova che il modo
    e' vero, non un filtro del banco); e infine il quinto, che e' la ragione
    di questa fase: `cerca` PORTA il valore e `apri` RISOLVE il namespace
    dimenticato. Senza il quinto, la corsa misurerebbe la fase 4 un'altra
    volta - ed e' precisamente l'errore che il quarto anello esiste per non
    ripetere."""
    # 1. il binario
    if not os.path.isfile(binario):
        raise SystemExit(f"PREFLIGHT FALLITO: manca il binario {binario} "
                         f"(make mcp_server e' passato?)")
    if not os.access(binario, os.X_OK):
        raise SystemExit(f"PREFLIGHT FALLITO: {binario} non e' eseguibile")
    print(f"    binario OK: {binario}", flush=True)

    # 2. il plugin (il modo lo passa lui al server)
    plugin_verificato = _plugin_conosce_il_modo(plugin, modo)

    # 3. il filo: initialize + tools/list
    filo = Filo(binario, modo)
    try:
        saluto = filo.chiama("initialize", {})
        info = (saluto.get("result") or {}).get("serverInfo") or {}
        modo_dichiarato = info.get("modo")
        print(f"    initialize OK: {info.get('name')} {info.get('version')}, "
              f"modo dichiarato {modo_dichiarato!r}", flush=True)
        if modo_dichiarato != modo:
            raise SystemExit(
                f"PREFLIGHT FALLITO: il server dichiara modo "
                f"{modo_dichiarato!r}, atteso {modo!r}. Motore vecchio (senza "
                f"MOTORE_MCP_MODO) o variabile persa per strada.")
        filo.notifica("notifications/initialized")
        elenco = filo.chiama("tools/list", {})
        nomi = [t.get("name")
                for t in ((elenco.get("result") or {}).get("tools") or [])]
        print(f"    tools/list: {len(nomi)} verbi -> {nomi}", flush=True)
        if len(nomi) != len(verbi_attesi):
            raise SystemExit(
                f"PREFLIGHT FALLITO: il catalogo ha {len(nomi)} verbi, attesi "
                f"{len(verbi_attesi)}: e' il modo SBAGLIATO ({nomi}).")
        if sorted(nomi) != sorted(verbi_attesi):
            raise SystemExit(
                f"PREFLIGHT FALLITO: tre verbi, ma non questi: {sorted(nomi)} "
                f"contro {sorted(verbi_attesi)}.")

        # 4. i tre verbi, dal filo vero
        chiave = "preflight/fase4"
        testo, errore = filo.tool("ricorda", {"chiave": chiave, "valore": "ok"})
        if errore or '"scritto":true' not in testo.replace(" ", ""):
            raise SystemExit(f"PREFLIGHT FALLITO: ricorda non ha scritto: "
                             f"{testo[:300]}")
        testo, errore = filo.tool("cerca", {"query": "preflight"})
        if errore or chiave not in testo:
            raise SystemExit(f"PREFLIGHT FALLITO: cerca non ha ritrovato "
                             f"{chiave}: {testo[:300]}")
        testo, errore = filo.tool("apri", {"chiave": chiave})
        if errore or "ok" not in testo:
            raise SystemExit(f"PREFLIGHT FALLITO: apri non ha aperto "
                             f"{chiave}: {testo[:300]}")
        # il verbo del profilo pieno deve essere RIFIUTATO: se `get` passa,
        # il modo non e' small e tutto il resto della preflight e' decorazione
        testo, errore = filo.tool("get", {"chiave": chiave})
        if not errore or "non e' servito" not in testo or "apri" not in testo:
            raise SystemExit(f"PREFLIGHT FALLITO: `get` e' stato servito (o "
                             f"rifiutato senza insegnare il gemello): il modo "
                             f"non e' small. Risposta: {testo[:300]}")
        print("    i tre verbi rispondono; `get` rifiutato col gemello "
              "`apri` (modo vero, non filtro)", flush=True)

        # 5. [S8]: la ricerca RISPONDE e l'apertura RISOLVE - l'anello che
        # distingue questa fase dalla 3. Si legge il JSON, non una sottostringa:
        # una risposta che *parla* di valore senza portarlo passerebbe un grep.
        testo, errore = filo.tool("cerca", {"query": "preflight"})
        if errore:
            raise SystemExit(f"PREFLIGHT FALLITO: cerca ha risposto un errore: "
                             f"{testo[:300]}")
        try:
            voci = json.loads(testo)
        except Exception as e:
            raise SystemExit(f"PREFLIGHT FALLITO: cerca non torna JSON "
                             f"({e}): {testo[:300]}")
        if not isinstance(voci, list) or not voci:
            raise SystemExit(f"PREFLIGHT FALLITO: cerca non ha trovato niente "
                             f"per 'preflight': {testo[:300]}")
        prima = voci[0] or {}
        if prima.get("valore") != "ok":
            raise SystemExit(
                f"PREFLIGHT FALLITO: [S8] spento - la prima voce di cerca non "
                f"porta il valore (valore={prima.get('valore')!r}, campi="
                f"{sorted(prima)}). Con questo server la fase 4 misurerebbe la "
                f"fase 4 un'altra volta: il commit e' quello giusto "
                f"({COMMIT})?")
        if "byte_totali" not in prima or "troncato" not in prima:
            raise SystemExit(f"PREFLIGHT FALLITO: la voce non dichiara il "
                             f"patto [M12] (byte_totali/troncato): {prima}")
        print(f"    [S8] la ricerca porta il valore: cerca -> "
              f"\"{prima.get('valore')}\", byte_totali={prima.get('byte_totali')}"
              f", troncato={prima.get('troncato')}", flush=True)

        # e l'apertura risolve la chiave col namespace OMESSO (il fallimento
        # del 0.5B in fase 4: 31 `apri` senza namespace, 31 null)
        testo, errore = filo.tool("apri", {"chiave": "fase4"})
        if errore:
            raise SystemExit(f"PREFLIGHT FALLITO: apri('fase4') ha risposto un "
                             f"errore: {testo[:300]}")
        try:
            aperto = json.loads(testo)
        except Exception as e:
            raise SystemExit(f"PREFLIGHT FALLITO: apri non torna JSON ({e}): "
                             f"{testo[:300]}")
        if not isinstance(aperto, dict) or aperto.get("chiave") != chiave:
            raise SystemExit(
                f"PREFLIGHT FALLITO: [S8] spento - apri('fase4') non ha "
                f"risolto {chiave!r} (risposta: {testo[:300]}). E' il "
                f"fallimento che questa fase esiste per curare.")
        if aperto.get("risolto_da") != "fase4":
            raise SystemExit(f"PREFLIGHT FALLITO: apri ha aperto la chiave ma "
                             f"non DICHIARA da dove (risolto_da="
                             f"{aperto.get('risolto_da')!r}): {testo[:300]}")
        print(f"    [S8] l'apertura risolve: apri('fase4') -> "
              f"{aperto.get('chiave')!r}, risolto_da={aperto.get('risolto_da')!r},"
              f" confidenza={aperto.get('confidenza')}", flush=True)

        # 6. [S9]: il catalogo di questo profilo NON annuncia `modo` e non
        # nomina l'addestramento. E' la ragione di questa fase: senza
        # l'anello, la corsa misurerebbe la fase 4 un'altra volta.
        cerca = None
        for t in ((elenco.get("result") or {}).get("tools") or []):
            if t.get("name") == "cerca":
                cerca = t
        if not cerca:
            raise SystemExit("PREFLIGHT FALLITO: `cerca` non e' in "
                             "tools/list")
        schema_txt = json.dumps(cerca.get("inputSchema") or {},
                                ensure_ascii=False)
        desc_txt = cerca.get("description") or ""
        if '"modo"' in schema_txt:
            raise SystemExit(
                "PREFLIGHT FALLITO: [S9] spento - lo schema di `cerca` "
                "annuncia ancora `modo`: e' la fase 4, non la 5. Il commit "
                f"sotto misura ({COMMIT}) contiene FACCIA_SMALL[]?")
        if "addestrata" in desc_txt:
            raise SystemExit(
                "PREFLIGHT FALLITO: [S9] spento - la descrizione di `cerca` "
                "nomina ancora l'addestramento: e' la faccia dei modi pieni.")
        print(f"    [S9] il catalogo small non annuncia `modo` e non parla "
              f"di addestramento: schema {len(schema_txt)} byte, "
              f"descrizione {len(desc_txt)} byte", flush=True)

        coda = filo.chiudi()
        if coda:
            print(f"    stderr del motore: {coda[:300]}", flush=True)
    finally:
        try:
            filo.chiudi()
        except Exception:
            pass
    print(f"    PREFLIGHT OK: modo {modo}, {len(verbi_attesi)} verbi "
          f"(lettura {verbi_lettura}), [S8] acceso e verificato, plugin "
          f"verificato: {plugin_verificato}", flush=True)


print(f">>> preflight ddbb: DDBB_MCP_BIN={BINARIO} DDBB_MCP_MODO={MODO} "
      f"commit={COMMIT}", flush=True)
if not SOLO_PREFLIGHT and os.path.isdir(REPO):
    testa = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                           text=True, capture_output=True).stdout.strip()
    print(f"    albero sotto misura: {testa} (atteso {COMMIT})", flush=True)
    if testa != COMMIT:
        raise SystemExit(f"PREFLIGHT FALLITO: la repo e' a {testa!r}, il pin "
                         f"e' {COMMIT!r}: con un altro albero il confronto con "
                         f"la fase 4 non vale.")
preflight(BINARIO, PLUGIN, MODO, VERBI_ATTESI, VERBI_LETTURA_ATTESI)
if SOLO_PREFLIGHT:
    print(">>> DDBB_SOLO_PREFLIGHT=1: mi fermo qui, nessuna GPU spesa.")
    raise SystemExit(0)


# --- cella 2: le corse (un vllm serve per modello, hermes parser) -----
os.makedirs(RISULTATI, exist_ok=True)


def zip_aggiornato():
    """Lo zip cumulativo si riscrive e resta scaricabile dal file browser in
    ogni momento. Si aggiorna dopo OGNI modello, anche quando la corsa e'
    andata male: il dato salvato subito e' l'unico che sopravvive a una
    disconnessione."""
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for radice, _, files in os.walk(RISULTATI):
            for f in files:
                p = os.path.join(radice, f)
                z.write(p, os.path.relpath(p, LAVORO))


def risultato_di(nome):
    """L'ultimo result scritto per quel modello, o None: serve alla ripresa."""
    trovati = sorted((p for p in glob.glob(RISULTATI + "/*/eval_ddbb_memory_*.json")
                      if nome in os.path.basename(p)),
                     key=os.path.getmtime)
    return trovati[-1] if trovati else None


def verdetto(prima):
    """I numeri che dicono se la corsa e' viva: status, campioni, chiamate al
    motore, modo. Una corsa morta a meta' ha exit 0 lo stesso, e ce ne siamo
    accorti a casa."""
    try:
        for percorso in [p for p in glob.glob(
                RISULTATI + "/*/eval_ddbb_memory_*.json")
                if os.path.getmtime(p) >= prima]:
            with open(percorso, encoding="utf-8") as f:
                dato = json.load(f)
            motore = dato.get("ddbb_memory", {})
            categorie = dato.get("category_accuracy", {}) or {}
            ddbb = (categorie.get("ddbb") or {}).get("accuracy")
            pieno = (categorie.get("context-full") or {}).get("accuracy")
            print(f"    verdetto {os.path.basename(percorso)}: "
                  f"status={dato.get('status')} "
                  f"campioni={dato.get('total_questions')} "
                  f"senza_risposta={dato.get('failed_requests')} "
                  f"accuracy={dato.get('accuracy')} "
                  f"ddbb={ddbb} context-full={pieno} "
                  f"chiamate_motore={motore.get('tool_chiamate')} "
                  f"errori_motore={motore.get('tool_errori')} "
                  f"modo={motore.get('modo')} "
                  f"suffisso_conciso={motore.get('suffisso_conciso')}",
                  flush=True)
    except Exception as errore:  # diagnostica, non un gate: non ferma nulla
        print(f"    (verdetto non leggibile: {errore})", flush=True)


for m in MODELLI:
    nome = m.split("/")[-1]
    if RIPRENDI and risultato_di(nome):
        print(f">>> {nome}: result gia' presente, salto (DDBB_RIPRENDI=1)",
              flush=True)
        continue
    print(">>>", nome, flush=True)
    log = open(f"{LAVORO}/vllm-{nome}.log", "w")  # su file, non nel cestino
    serve = subprocess.Popen(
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
              "- guarda vllm-%s.log nel file browser" % nome, flush=True)
        serve.terminate()
        serve.wait()
        log.close()
        time.sleep(5)
        zip_aggiornato()      # anche un fallimento e' un dato: si salva
        print("    -> risultati-fase5.zip aggiornato (scaricabile ORA)",
              flush=True)
        continue
    t0 = time.time()
    r = subprocess.run(["gbench",
        "--evals-only", "--eval-plugins-dir", REPO + "/banco",
        "--evals", "ddbb_memory",
        "--max-output-tokens", "4096",
        "--remote-endpoint", "http://127.0.0.1:8000/v1",
        "--tokenizer", m, "--served-model-id", m,
        "--results-dir", RISULTATI,
        "--tags", "fase5-kaggle-" + nome])
    print(f"    exit {r.returncode} in {time.time()-t0:.0f}s", flush=True)
    verdetto(t0)
    serve.terminate()
    serve.wait()                              # la VRAM torna libera
    log.close()
    time.sleep(5)
    zip_aggiornato()
    print("    -> risultati-fase5.zip aggiornato (scaricabile ORA)", flush=True)

print(">>> corse finite e zip aggiornato: il riepilogo (cella 3) dice dove "
      "sono i file e quali numeri estrarre.")


# --- cella 3: il riepilogo (i file da scaricare, i numeri da estrarre) --
def _vuota(risposta):
    """Una risposta-tool che non porta dato: il `null` del silenzio onesto e
    il payload d'errore del motore. Sono i due modi in cui la fase 2 e 3
    hanno visto fallire i piccoli (verbo sbagliato, argomenti sbagliati)."""
    testo = "" if risposta is None else str(risposta).strip()
    return testo in ("", "null", "None") or '"errore"' in testo


def _conto_tool(percorso_json):
    """Il conto NOSTRO sul transcript, perche' gbench non lo da': per il
    braccio ddbb, quanti campioni hanno chiamato almeno un verbo, quanti
    hanno avuto SOLO risposte vuote, quanti verbi e quante `apri` sono
    tornate vuote. La formula e' la STESSA che ha letto i numeri di FASE4."""
    with open(percorso_json, encoding="utf-8") as f:
        dato = json.load(f)
    campioni = [t for t in (dato.get("sample_traces") or [])
                if t.get("category") == "ddbb"]
    chiamanti, tutte_vuote, apri_null = 0, 0, 0
    verbi = {}
    for t in campioni:
        transcript = t.get("tool_loop_transcript") or []
        chiamate = [c for giro in transcript if giro.get("role") == "assistant"
                    for c in (giro.get("tool_calls") or [])]
        risposte = [giro.get("content") for giro in transcript
                    if giro.get("role") == "tool"]
        for c in chiamate:
            nome = ((c.get("function") or {}).get("name") or c.get("name"))
            verbi[nome] = verbi.get(nome, 0) + 1
        if chiamate:
            chiamanti += 1
        if chiamate and all(_vuota(x) for x in risposte):
            tutte_vuote += 1
        for c, risposta in zip(chiamate, risposte):
            nome = ((c.get("function") or {}).get("name") or c.get("name"))
            if nome == "apri" and _vuota(risposta):
                apri_null += 1
    return len(campioni), chiamanti, tutte_vuote, apri_null, verbi


def _conto_s8(percorso_json):
    """I due contatori che decidono se [S8] ha fatto il suo mestiere, dal
    transcript: in quanti campioni una risposta di `cerca` PORTava il valore,
    e quante `apri` sono state RISOLTE (risolto_da). Il verbo si legge dalla
    chiamata accoppiata alla risposta, non dal contenuto: `apri` porta anche
    lui valore e byte_totali, e contarli come `cerca` gonfierebbe il numero
    (successo in fase 5: 45 "cerca con valore" su un modello che ha chiamato
    solo `apri`)."""
    with open(percorso_json, encoding="utf-8") as f:
        dato = json.load(f)
    campioni = [t for t in (dato.get("sample_traces") or [])
                if t.get("category") == "ddbb"]
    cerca_con_valore, apri_risolte = 0, 0
    for t in campioni:
        transcript = t.get("tool_loop_transcript") or []
        nomi, risposte = [], []
        for giro in transcript:
            if giro.get("role") == "assistant":
                for c in (giro.get("tool_calls") or []):
                    nomi.append((c.get("function") or {}).get("name"))
            elif giro.get("role") == "tool":
                risposte.append("" if giro.get("content") is None
                                else str(giro.get("content")))
        nella_cerca = False
        for nome, testo in zip(nomi, risposte):
            if nome == "apri" and '"risolto_da"' in testo:
                apri_risolte += 1
            if nome == "cerca" and '"valore"' in testo                     and '"byte_totali"' in testo:
                nella_cerca = True
        if nella_cerca:
            cerca_con_valore += 1
    return cerca_con_valore, apri_risolte


def _conto_errori(percorso_json):
    """Quanti errori-tool, e quanti di quelli chiedono `modo`: e' la
    previsione di [S9], contata sul transcript invece che dedotta."""
    with open(percorso_json, encoding="utf-8") as f:
        dato = json.load(f)
    campioni = [t for t in (dato.get("sample_traces") or [])
                if t.get("category") == "ddbb"]
    errori, con_modo = 0, 0
    for t in campioni:
        for giro in (t.get("tool_loop_transcript") or []):
            if giro.get("role") != "tool":
                continue
            testo = "" if giro.get("content") is None else str(giro.get("content"))
            if '"errore"' in testo:
                errori += 1
                if "modo" in testo:
                    con_modo += 1
    return errori, con_modo


def riepilogo():
    """Per ogni modello: dove sono i file, cosa dicono i campi utili, e i
    numeri che servono per il confronto con la fase 4."""
    print("=" * 72)
    print("RIEPILOGO FASE 4 - file prodotti e numeri da estrarre")
    print("=" * 72)
    print(f"albero sotto misura: commit {COMMIT} (contiene [S8])")
    for m in MODELLI:
        nome = m.split("/")[-1]
        print(f"\n--- {nome} " + "-" * (60 - len(nome)))
        percorso = risultato_di(nome)
        if not percorso:
            print(f"  NESSUN risultato per {nome}: la corsa non e' arrivata "
                  f"al result (guarda vllm-{nome}.log e il verdetto sopra).")
            continue
        print(f"  eval_summary.csv: {os.path.dirname(percorso)}/eval_summary.csv")
        print(f"  result JSON:      {percorso}")
        with open(percorso, encoding="utf-8") as f:
            dato = json.load(f)
        motore = dato.get("ddbb_memory", {}) or {}
        categorie = dato.get("category_accuracy", {}) or {}
        giri = dato.get("tool_rounds", {}) or {}
        ddbb_acc = (categorie.get("ddbb") or {})
        ctx_acc = (categorie.get("context-full") or {})
        print(f"  status={dato.get('status')}  "
              f"campioni={dato.get('total_questions')}  "
              f"senza_risposta={dato.get('failed_requests')}")
        print(f"  accuracy braccio ddbb: {ddbb_acc.get('correct')}/"
              f"{ddbb_acc.get('total')} = {ddbb_acc.get('accuracy')}%   "
              f"context-full: {ctx_acc.get('correct')}/{ctx_acc.get('total')}"
              f" = {ctx_acc.get('accuracy')}%")
        print(f"  motore: chiamate={motore.get('tool_chiamate')}  "
              f"errori={motore.get('tool_errori')}  "
              f"verbi_esposti={motore.get('tool_esposti')}")
        modo = motore.get("modo")
        print(f"  modo={modo if modo is not None else 'ASSENTE (plugin vecchio)'}"
              f"  profilo={motore.get('profilo')}  "
              f"suffisso_conciso={motore.get('suffisso_conciso')}")
        if modo != "small":
            print("  ATTENZIONE: il result non dichiara modo 'small': questa "
                  "corsa NON e' il braccio della fase 4.")
        print(f"  gbench tool_rounds: campioni_con_tool="
              f"{giri.get('samples_using_tools')}  giri="
              f"{giri.get('total_rounds')}  "
              f"risposte_finali_forzate={giri.get('forced_final_answers')}")
        try:
            campioni, chiamanti, vuote, apri_null, verbi = _conto_tool(percorso)
            print(f"  conto nostro sul transcript (braccio ddbb, {campioni} "
                  f"campioni): hanno chiamato={chiamanti}, con TUTTE le "
                  f"risposte-tool vuote={vuote}, apri nulle={apri_null}, "
                  f"verbi={verbi}")
            valore, risolte = _conto_s8(percorso)
            print(f"  [S8] campioni in cui cerca PORTava il valore={valore}/"
                  f"{campioni}; apri RISOLTE (risolto_da)={risolte}")
            n_err, n_err_modo = _conto_errori(percorso)
            print(f"  [S9] errori-tool sul transcript={n_err}, di cui "
                  f"chiedono 'modo'={n_err_modo}")
        except Exception as errore:
            print(f"  conto sul transcript non calcolabile: {errore}")
            campioni = chiamanti = vuote = apri_null = None
            verbi, valore, risolte = {}, None, None
        rif = FASE4.get(nome, {})
        if rif:
            print(f"  fase 4 (con [S8], senza [S9]): "
                  f"chiamate={rif['chiamate']} errori={rif['errori']} "
                  f"vuote={rif['vuote']} apri_nulle={rif['apri_null']} "
                  f"verbi={rif['verbi']} valore={rif['valore']} "
                  f"ddbb={rif['acc_ddbb']}% "
                  f"context-full={rif['acc_context']}%")
            attesa = PREVISIONE.get(nome)
            if attesa:
                print(f"  previsione [S9] scritta prima della corsa: "
                      f"errori -> {attesa['errori']}, chiamate -> "
                      f"{attesa['chiamate'][0]}..{attesa['chiamate'][1]}, "
                      f"ddbb -> {attesa['acc_ddbb'][0]}.."
                      f"{attesa['acc_ddbb'][1]}%")

    print("\n" + "=" * 72)
    print("I NUMERI CHE DECIDONO (fase 5 contro fase 4)")
    print("=" * 72)
    print("""Per OGNI modello, dal result JSON:
  1. ddbb_memory.tool_errori .......... (fase 4: 0 / 7 / 49) — sul 3B quasi
                                        tutti erano modo:"addestrata"
  2. errori-tool con 'modo' sul transcript  (fase 4: i 49 del 3B)
  3. ddbb_memory.tool_chiamate ........ (fase 4: 48 / 52 / 126)
  4. category_accuracy.ddbb.accuracy .. (fase 4: 35.42 / 64.58 / 85.42)
  5. category_accuracy['context-full']  deve restare 72.92 / 64.58 / 66.67:
                                        se cambia, il modello o il server
                                        non sono gli stessi
  6. failed_requests .................. deve essere 0

COME SI LEGGE
- Se 2 va a 0 e 3 scende, [S9] ha tolto i turni sprecati: il catalogo era
  la leva, e il modello piccolo lo LEGGE.
- Se 2 resta alto, il modello non guarda lo schema (chiede per abitudine):
  allora la leva non e' il catalogo ma il template, e va detto.
- Se 4 sale, i turni sprecati erano anche risposte sbagliate; se 4 resta
  uguale, [S9] ha comprato efficienza e non accuracy — che e' comunque il
  punto, perche' un turno si paga e un task no.""")
    print("\nA casa: scarica risultati-fase5.zip e mettilo in "
          "gbench-study/colab-risultati/fase5/.")
    print("FINE: premi Save Version per congelare l'output per sempre.")


riepilogo()
