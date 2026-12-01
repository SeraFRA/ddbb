# =====================================================================
# ddbb - FASE 4 su KAGGLE (la ricerca che risponde: [S8] contro il salto)
#
# LA DOMANDA DELLA FASE 4
#   La fase 3 ha misurato che il collo di bottiglia non era (solo) il
#   catalogo: con tre verbi e la ricerca permissiva i numeri restano
#   0.00 / 0.00 / 50.00 contro un contesto pieno di 72.92 / 64.58 /
#   66.67. Le tracce dicono perche', e non e' il verbo: e' il SECONDO
#   SALTO. L'1.5B ha chiamato `cerca` 57 volte e `apri` ZERO (risponde
#   col nome che ha letto); il 0.5B ha chiamato `apri` 31 volte su 31 con
#   la chiave senza namespace e ha ricevuto 31 `null` (33 campioni con
#   TUTTE le risposte-tool vuote). Il 3B fa il salto e paga il prezzo.
#   Domanda: se la ricerca PORTA il valore e l'apertura RISOLVE il
#   namespace dimenticato, i piccoli arrivano alla risposta?
#
# L'IPOTESI DA FALSIFICARE
#   «Il secondo salto era la causa: togliendolo, i piccoli arrivano al
#   valore». La corsa la falsifica se, col contratto [S8] acceso,
#   l'accuracy del braccio ddbb resta 0.00 sul 0.5B e sull'1.5B **mentre**
#   il valore e' arrivato davvero nelle risposte (contatore `valore_in_cerca`
#   del riepilogo): in quel caso il modello ce l'aveva sotto gli occhi e non
#   l'ha usato, e la causa non e' il salto - e' il modello o il template.
#   Nessun esito e' promesso qui: questo copione misura, non conclude.
#
# UNA MANOPOLA SOLA (e perche' il confronto e' onesto)
#   Rispetto alla fase 3 cambia UNA cosa: il codice del server, cioe' il
#   commit. Modelli, 48 task (seme fisso), parser hermes, --max-output-tokens
#   4096, catalogo, modo `small`, accensione del suffisso conciso (spento in
#   entrambe): tutto identico. Il braccio di confronto e' la fase 3, gia'
#   misurata e committed, e i suoi numeri stanno in FASE3 qui sotto - letti
#   dai file con lo stesso _conto_tool che gira in questa corsa, non dalla
#   memoria.
#
# IL COMMIT E' UN PIN, NON UN BRANCH
#   Il server sotto misura e' il commit COMMIT, che contiene il contratto
#   [S8]: la preflight lo verifica con `git rev-parse` e si FERMA se non
#   torna. Un clone di `main` senza pin misurerebbe un albero che domani non
#   e' piu' quello, e un confronto con la fase 3 non varrebbe niente.
#
# LA PROVA IN LOCALE (prima di spendere GPU)
#   Il copione si ferma dopo la preflight con DDBB_SOLO_PREFLIGHT=1 e legge
#   il binario e il plugin da DDBB_MCP_BIN / DDBB_PLUGIN:
#     DDBB_SOLO_PREFLIGHT=1 DDBB_MCP_BIN=./mcp_server.exe \
#       DDBB_PLUGIN=banco/ddbb_memory.py python strumenti/bench/kaggle_fase4.py
#   Se il quinto anello (cerca porta il valore, apri risolve) non passa qui,
#   non passa nemmeno su Kaggle e la corsa non va spesa.
#
# RIPRESA E SALVATAGGIO (la lezione delle due corse perse)
#   Lo zip cumulativo si riscrive dopo OGNI modello; con DDBB_RIPRENDI=1
#   (default) un modello che ha gia' il suo result viene saltato, cosi' una
#   disconnessione costa quel modello e non la notte.
#
# PREMESSE: GPU T4, Internet ON, telefono verificato. Una GPU sola sul piano
# gratuito: questa fase NON va in parallelo con un'altra.
# Tempo stimato su T4: ~40-60 min per i tre modelli (96 campioni ciascuno),
# piu' ~5 min di installazione e compilazione.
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
RISULTATI = LAVORO + "/results-fase4"          # separata dalla fase 3
ZIP = LAVORO + "/risultati-fase4.zip"

#: il commit SOTTO MISURA: contiene [S8]. Non e' `main` di oggi, e' l'albero
#: che la preflight verifica con git rev-parse prima di ogni corsa.
COMMIT = "b024c67"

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

#: Il braccio di confronto, gia' misurato: la FASE 3 (profilo small, senza
#: [S8]). Ogni numero qui sotto e' stato estratto dai file committed in
#: gbench-study/kaggle-output-fase3 con lo STESSO _conto_tool di questo
#: copione - compresi i verbi chiamati e quante `apri` sono tornate vuote:
#:   verbi        -> nomi delle tool_calls nel tool_loop_transcript
#:   apri_null    -> risposte-tool di `apri` riconosciute vuote
#:   vuote        -> campioni con TUTTE le risposte-tool vuote
FASE3 = {
    "Qwen2.5-0.5B-Instruct": {"chiamate": 48, "errori": 2, "vuote": 33,
                              "apri_null": 31, "verbi": {"cerca": 17, "apri": 31},
                              "acc_ddbb": 0.00, "acc_context": 72.92},
    "Qwen2.5-1.5B-Instruct": {"chiamate": 57, "errori": 15, "vuote": 6,
                              "apri_null": 0, "verbi": {"cerca": 57, "apri": 0},
                              "acc_ddbb": 0.00, "acc_context": 64.58},
    "Qwen2.5-3B-Instruct": {"chiamate": 79, "errori": 0, "vuote": 0,
                            "apri_null": 0, "verbi": {"cerca": 49, "apri": 30},
                            "acc_ddbb": 50.00, "acc_context": 66.67},
}

#: Il tetto misurato a tavolino sui fatti della fase 3 (fatti rigenerati dal
#: seme di banco/ddbb_memory.py): la risposta giusta era GIA' nella prima voce
#: di `cerca` in 13/48 (0.5B), 38/48 (1.5B), 47/48 (3B). E' il tetto di questa
#: fase SE il modello usa il valore che riceve: 27% / 79% / 98%.
TETTO = {"Qwen2.5-0.5B-Instruct": (13, 48),
         "Qwen2.5-1.5B-Instruct": (38, 48),
         "Qwen2.5-3B-Instruct": (47, 48)}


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
    # os.environ["DDBB_ANSWER_SUFFIX"] = "1"   # NO: spento in fase 3 e in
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
    dimenticato. Senza il quinto, la corsa misurerebbe la fase 3 un'altra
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
        print(f"    i tre verbi rispondono; `get` rifiutato col gemello "
              f"`apri` (modo vero, non filtro)", flush=True)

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
                f"fase 3 un'altra volta: il commit e' quello giusto "
                f"({COMMIT})?")
        if "byte_totali" not in prima or "troncato" not in prima:
            raise SystemExit(f"PREFLIGHT FALLITO: la voce non dichiara il "
                             f"patto [M12] (byte_totali/troncato): {prima}")
        print(f"    [S8] la ricerca porta il valore: cerca -> "
              f"\"{prima.get('valore')}\", byte_totali={prima.get('byte_totali')}"
              f", troncato={prima.get('troncato')}", flush=True)

        # e l'apertura risolve la chiave col namespace OMESSO (il fallimento
        # del 0.5B in fase 3: 31 `apri` senza namespace, 31 null)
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
                         f"la fase 3 non vale.")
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
        print("    -> risultati-fase4.zip aggiornato (scaricabile ORA)",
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
        "--tags", "fase4-kaggle-" + nome])
    print(f"    exit {r.returncode} in {time.time()-t0:.0f}s", flush=True)
    verdetto(t0)
    serve.terminate()
    serve.wait()                              # la VRAM torna libera
    log.close()
    time.sleep(5)
    zip_aggiornato()
    print("    -> risultati-fase4.zip aggiornato (scaricabile ORA)", flush=True)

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
    tornate vuote. La formula e' la STESSA che ha letto i numeri di FASE3."""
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
    e quante `apri` sono state RISOLTE (risolto_da) invece che nulle. Se il
    valore e' arrivato e l'accuracy non si muove, la causa non e' il salto."""
    with open(percorso_json, encoding="utf-8") as f:
        dato = json.load(f)
    campioni = [t for t in (dato.get("sample_traces") or [])
                if t.get("category") == "ddbb"]
    cerca_con_valore, apri_risolte = 0, 0
    for t in campioni:
        transcript = t.get("tool_loop_transcript") or []
        nella_cerca = False
        for giro in transcript:
            if giro.get("role") != "tool":
                continue
            testo = "" if giro.get("content") is None else str(giro.get("content"))
            if '"risolto_da"' in testo:
                apri_risolte += 1
            if '"valore"' in testo and '"byte_totali"' in testo:
                nella_cerca = True
        if nella_cerca:
            cerca_con_valore += 1
    return cerca_con_valore, apri_risolte


def riepilogo():
    """Per ogni modello: dove sono i file, cosa dicono i campi utili, e i
    numeri che servono per il confronto con la fase 3."""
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
        except Exception as errore:
            print(f"  conto sul transcript non calcolabile: {errore}")
            campioni = chiamanti = vuote = apri_null = None
            verbi, valore, risolte = {}, None, None
        rif = FASE3.get(nome, {})
        if rif:
            print(f"  fase 3 (stesso catalogo, SENZA [S8]): "
                  f"chiamate={rif['chiamate']} errori={rif['errori']} "
                  f"vuote={rif['vuote']} apri_nulle={rif['apri_null']} "
                  f"verbi={rif['verbi']} "
                  f"ddbb={rif['acc_ddbb']}% "
                  f"context-full={rif['acc_context']}%")
        tetto = TETTO.get(nome)
        if tetto and campioni:
            print(f"  tetto misurato a tavolino (risposta gia' nella prima voce "
                  f"di cerca): {tetto[0]}/{tetto[1]} = "
                  f"{100.0*tetto[0]/tetto[1]:.0f}%")

    print("\n" + "=" * 72)
    print("I NUMERI CHE DECIDONO (fase 4 contro fase 3)")
    print("=" * 72)
    print("""Per OGNI modello, dal result JSON
(eval_ddbb_memory_<modello>_*.json) e dalla sua eval_summary.csv:
  1. category_accuracy.ddbb.accuracy ... la misura che conta
                                        (fase 3: 0.00 / 0.00 / 50.00)
  2. [S8] campioni con il valore in cerca  se e' 0, [S8] non e' arrivato al
     modello e il resto non si legge
  3. [S8] apri RISOLTE ................. (fase 3: 0 - le 31 `apri` del 0.5B
                                        erano tutte nulle)
  4. campioni con TUTTE le risposte-tool vuote
                                        (fase 3: 33 / 6 / 0)
  5. ddbb_memory.tool_chiamate ......... (fase 3: 48 / 57 / 79)
  6. category_accuracy['context-full'] . il controllo che modello e server
                                        siano sani (fase 3: 72.92 / 64.58 /
                                        66.67)
  7. ddbb_memory.modo .................. deve essere 'small'
  8. failed_requests ................... deve essere 0, altrimenti la corsa
                                        non e' sana e i numeri non si leggono

COME SI LEGGE
- Se 1 sale verso il tetto e 2 e' alto: il salto era la causa, e [S8] ha
  pagato.
- Se 2 e' alto ma 1 resta 0.00 sul 0.5B o sull'1.5B: il modello aveva il
  valore sotto gli occhi e non l'ha usato. La causa non era il salto: e' il
  modello o il template, e va detto invece di aggiungere un altro verbo.
- Se 2 e' basso: il valore non e' arrivato (server sbagliato o `cerca`
  spenta), e prima di leggere qualsiasi numero si guarda la preflight.
- Il confronto con la fase 3 e' a UNA manopola (il codice del server) SOLO
  se suffisso_conciso=False in entrambe: se qui e' True, i mondi sono due.""")
    print("\nA casa: scarica risultati-fase4.zip e mettilo in "
          "gbench-study/colab-risultati/fase4/.")
    print("FINE: premi Save Version per congelare l'output per sempre.")


riepilogo()
