# =====================================================================
# ddbb — FASE 3 su KAGGLE (il catalogo a TRE VERBI e la ricerca permissiva)
#
# LA DOMANDA DELLA FASE 3
#   La fase 2 ha misurato che il collo di bottiglia dei modelli piccoli
#   NON era la semantica della memoria ma la PERMISSIVITA' e la SCELTA
#   DEL VERBO. I numeri (fase2-risultati/results-fase2/, tre cartelle
#   datate 12-01-*, braccio ddbb = 48 campioni per modello):
#     . 0.5B  (12-01-001804): 48 chiamate su 48 campioni, ma 30 campioni
#        con TUTTE le risposte-tool vuote. I verbi scelti dicono perche':
#        30 `sbircia` con chiave 'aws' (namespace omesso) e byte_max=1
#        (l'anteprima di UN byte, non il valore), 16 `presente` (sonda
#        esistenza: risponde 0/1, mai il valore), 2 `chiedi`. Corretti: 0.
#        accuracy braccio ddbb 0.00 contro 39.58 del context-full.
#     . 1.5B  (12-01-002041): 20 chiamate su 48 campioni, cioe' 28
#        campioni su 48 senza NESSUNA chiamata; gli altri: 16 `presente`,
#        4 `get` con chiave parziale ('password-grafana' senza namespace).
#        Corretti: 0. ddbb 0.00 contro 91.67.
#     . 3B    (12-01-002342): 110 chiamate, 108 delle quali su `chiedi`
#        con query fuzzy ('aws-contraseno'): il verbo INDULGENTE vince su
#        quello preciso, ma la query e' sbagliata. 10 risposte d'errore.
#        ddbb 52.08 contro 95.83.
#   Domanda: se il catalogo si riduce ai TRE verbi che un piccolo sa
#   scegliere (cerca, apri, ricorda) e la ricerca e' quella PERMISSIVA
#   di [M16] (namespace omesso, refuso tollerato), il tasso di successo
#   dei piccoli sale?
#
# L'IPOTESI DA FALSIFICARE
#   «Il catalogo era la causa: con tre verbi soli e la ricerca permissiva
#   il piccolo arriva al valore giusto». La corsa la falsifica se, a
#   catalogo ridotto, restano i sintomi della fase 2: sul 0.5B i campioni
#   con risposte-tool tutte vuote restano ~30 su 48, sull'1.5B restano ~28
#   campioni su 48 senza nessuna chiamata, e l'accuracy del braccio ddbb
#   resta 0 su tutti e tre. In quel caso la causa non era il catalogo e va
#   cercata altrove (prompt, decoding, taglia del modello). Nessun esito
#   e' promesso qui: questo copione misura, non conclude.
#
# IL BRACCIO DI CONFRONTO NON SI RIFA' QUI
#   Il confronto e' la fase 2, gia' misurata e committed (i tre numeri
#   sopra, piu' le righe per modello in eval_summary.csv). Non si rifa':
#   stessa macchina, stesso seme, stessi 48 task — rifarla raddoppierebbe
#   la spesa per un numero che c'e' gia'. L'elenco dei numeri da estrarre
#   per il confronto sta nel blocco finale.
#
# UNA DIFFERENZA DA DICHIARARE (due manopole, non una)
#   Rispetto ai numeri della fase 2 cambiano DUE cose, non una: il
#   catalogo (5 verbi di lettura -> 2) E il suffisso conciso «Answer
#   concisely: just the value.», che il 30-11 era sempre acceso e che
#   banco/ddbb_memory.py oggi accende solo con DDBB_ANSWER_SUFFIX=1
#   (vedi SUFFISSO_CONCISO in quel file). Questo copione NON lo accende,
#   come il copione della fase 2: se si vuole il confronto a una manopola
#   sola, si esporti DDBB_ANSWER_SUFFIX=1 e si rifaccia la corsa. Il
#   risultato dichiara da solo quale dei due mondi ha misurato
#   (campo `suffisso_conciso`), quindi il confronto non si confonde.
#
# COME SI ACCENDE IL MODO (chi fa cosa)
#   DDBB_MCP_MODO=small, letto da _modo() in banco/ddbb_memory.py, che a
#   sua volta passa MOTORE_MCP_MODO=small AL SERVER: il braccio misura il
#   modo vero del motore, non un filtro del banco. In quel modo il server
#   serve SOLO tre verbi (cerca, apri, ricorda) e il plugin espone al
#   modello i due soli verbi di lettura (cerca, apri): `ricorda` e' il
#   gemello di `put`, serve al carico dei 100 fatti, non al modello.
#
# PREMESSE (le stesse della fase 1 e 2): GPU T4 x2 o P100, Internet ON,
# telefono verificato. Se le celle della fase 1 girano nello STESSO
# notebook, il pip della sua cella 1 vale anche qui: salta l'install.
# Tempo stimato su T4: ~40-60 min per i tre modelli (96 campioni).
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
BINARIO = REPO + "/mcp_server"
PLUGIN = REPO + "/banco/ddbb_memory.py"
RISULTATI = LAVORO + "/results-fase3"          # separata dalla fase 2
ZIP = LAVORO + "/risultati-fase3.zip"

#: l'unica manopola di questa fase: il modo del motore. `small` vuol dire
#: tre verbi al server (cerca, apri, ricorda) e due al modello
#: (TOOL_LETTURA_SMALL: cerca, apri). Gli altri due modi del server sono
#: deterministico e addestrata: qui non servono.
MODO = "small"

#: il catalogo che il filo DEVE elencare in modo small: e' la tabella
#: PROFILI di mcp_server.c ([M17][S7]). Un numero diverso di verbi vuol
#: dire che il modo non e' quello, e la corsa si ferma prima di spendersi.
VERBI_ATTESI = ["cerca", "apri", "ricorda"]

#: i verbi di lettura che il plugin espone al modello (TOOL_LETTURA_SMALL).
VERBI_LETTURA_ATTESI = ["cerca", "apri"]

#: gli stessi pin della fase 1 e 2, con le stesse fonti: gbench alla
#: versione di questo checkout (pyproject.toml:21), vLLM alla versione
#: MISURATA nel run committed (results/11-30-213501/metadata.json ->
#: engine.vllm_version = "0.34.0"). transformers resta fuori di proposito:
#: `pip install vllm` tira la coppia giusta (pyproject.toml:68-74).
PIN_GBENCH = "gbench==0.5.0.post1"
PIN_VLLM = "vllm==0.34.0"

#: Il braccio di confronto, gia' misurato: NON si rifa' in questa fase.
#: Ogni numero viene dai file committed, non dalla memoria:
#:   chiamate   -> ddbb_memory.tool_chiamate del result JSON
#:   vuote       -> campioni del braccio ddbb con TUTTE le risposte-tool
#:                  vuote (null o errore), contati sul tool_loop_transcript
#:                  con la stessa formula del blocco finale (_conto_tool):
#:                  sugli stessi dati da' 30 sul 0.5B, cioe' il numero del
#:                  commento di testa — la formula e' tarata, non inventata
#:   chiamanti   -> campioni del braccio ddbb che hanno chiamato almeno
#:                  una volta (0.5B 48, 1.5B 20, 3B 48 su 48)
#:   acc_ddbb    -> category_accuracy.ddbb.accuracy
#:   acc_context -> category_accuracy["context-full"].accuracy
FASE2 = {
    "Qwen2.5-0.5B-Instruct": {"chiamate": 48, "vuote": 30, "chiamanti": 48,
                              "errori": 1, "acc_ddbb": 0.00,
                              "acc_context": 39.58, "cartella": "12-01-001804"},
    "Qwen2.5-1.5B-Instruct": {"chiamate": 20, "vuote": 4, "chiamanti": 20,
                              "errori": 0, "acc_ddbb": 0.00,
                              "acc_context": 91.67, "cartella": "12-01-002041"},
    "Qwen2.5-3B-Instruct": {"chiamate": 110, "vuote": 0, "chiamanti": 48,
                            "errori": 10, "acc_ddbb": 52.08,
                            "acc_context": 95.83, "cartella": "12-01-002342"},
}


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
# nota della fase 1); le dipendenze dei giudici t_eval NON servono qui
# (questo braccio importa solo run_eval_suite).
pip(PIN_GBENCH, PIN_VLLM, "transformers")
if not os.path.isdir(REPO):
    sh("git", "clone", "--depth", "1",
       "https://github.com/SeraFRA/ddbb", REPO)
sh("make", "mcp_server", cwd=REPO)   # niente -j: un comando solo

#: gli env del braccio: DUE, e li legge il plugin (non gbench).
#: DDBB_MCP_BIN e' il percorso del binario; DDBB_MCP_MODO e' il modo e
#: vale `small` solo per questa fase. Impostati PRIMA della preflight,
#: cosi' la preflight misura lo stesso ambiente che gireranno le corse.
os.environ["DDBB_MCP_BIN"] = BINARIO
os.environ["DDBB_MCP_MODO"] = MODO
# os.environ["DDBB_ANSWER_SUFFIX"] = "1"   # <-- si accende SOLO per il
# confronto a una manopola sola con la fase 2: vedi la testa del file.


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
        esce, quindi la lettura non puo' bloccare. (Il difetto noto di
        FiloMcp — stderr non drenato — qui non morde: la preflight scrive
        poche righe di diagnosi.)"""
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
    """Il secondo anello: il PLUGIN della repo clonata deve sapere che
    esiste DDBB_MCP_MODO. Se la repo pubblica e' piu' vecchia del modo,
    il plugin passerebbe MOTORE_MCP_MODO=deterministico e la corsa
    misurerebbe la fase 2 un'altra volta: si scoprirebbe a casa, a spesa
    fatta. Quindi si importa il plugin vero (exec_module) e si chiama la
    sua _modo(), invece di fidarsi di un grep.

    Torna True se il plugin e' stato verificato davvero, False se l'import
    non e' riuscito per un motivo d'AMBIENTE (per esempio fuori da Linux:
    gbench tira dentro socketserver.UnixStreamServer, che su Windows non
    esiste). In quel caso non si ferma: il gate che conta resta il filo,
    che il modo lo legge dal server (initialize -> serverInfo.modo), e un
    plugin vecchio si vedrebbe li' comunque."""
    if not os.path.isfile(percorso):
        raise SystemExit(f"PREFLIGHT FALLITO: manca il plugin {percorso}")
    spec = importlib.util.spec_from_file_location("banco_ddbb_memory_fase3",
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
        raise SystemExit(f"PREFLIGHT FALLITO: {percorso} e' l'albero "
                         f"vecchio (mancano {mancanti}): senza DDBB_MCP_MODO "
                         f"il server girerebbe in deterministico e la fase 3 "
                         f"sarebbe la fase 2 rifatta. Aggiorna la repo.")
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
    """Quattro anelli, tutti PRIMA delle corse: il binario c'e' ed e'
    eseguibile; il plugin conosce il modo; il filo risponde a
    initialize/tools/list e il catalogo ha ESATTAMENTE tre verbi; i tre
    verbi fanno il loro mestiere, e un verbo del profilo pieno e'
    rifiutato (la prova che il modo e' vero, non un filtro del banco)."""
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
                f"MOTORE_MCP_MODO) o variabile persa per strada: in entrambi "
                f"i casi il braccio non e' quello della fase 3.")
        filo.notifica("notifications/initialized")
        elenco = filo.chiama("tools/list", {})
        nomi = [t.get("name")
                for t in ((elenco.get("result") or {}).get("tools") or [])]
        print(f"    tools/list: {len(nomi)} verbi -> {nomi}", flush=True)
        if len(nomi) != len(verbi_attesi):
            raise SystemExit(
                f"PREFLIGHT FALLITO: il catalogo ha {len(nomi)} verbi, attesi "
                f"{len(verbi_attesi)}: e' il modo SBAGLIATO ({nomi}). Con "
                f"questo catalogo la corsa misurerebbe un'altra cosa.")
        if sorted(nomi) != sorted(verbi_attesi):
            raise SystemExit(
                f"PREFLIGHT FALLITO: tre verbi, ma non questi: {sorted(nomi)} "
                f"contro {sorted(verbi_attesi)}. O la repo ha rinominato i "
                f"verbi, o il modo non e' small.")

        # 4. i tre verbi, dal filo vero
        chiave = "preflight/fase3"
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
        coda = filo.chiudi()
        if coda:
            print(f"    stderr del motore: {coda[:300]}", flush=True)
    finally:
        try:
            filo.chiudi()
        except Exception:
            pass
    print(f"    PREFLIGHT OK: modo {modo}, {len(verbi_attesi)} verbi "
          f"(lettura {verbi_lettura}), plugin verificato: "
          f"{plugin_verificato}", flush=True)


print(f">>> preflight ddbb: DDBB_MCP_BIN={BINARIO} DDBB_MCP_MODO={MODO}",
      flush=True)
preflight(BINARIO, PLUGIN, MODO, VERBI_ATTESI, VERBI_LETTURA_ATTESI)


# --- cella 2: le corse (un vllm serve per modello, hermes parser) -----
os.makedirs(RISULTATI, exist_ok=True)


def zip_aggiornato():
    """Lo zip cumulativo si riscrive e resta scaricabile dal file browser
    in ogni momento. Nella fase 3 si aggiorna dopo OGNI modello, anche
    quando la corsa e' andata male: e' la lezione delle corse perse per
    disconnessione — il dato salvato subito e' l'unico che sopravvive."""
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for radice, _, files in os.walk(RISULTATI):
            for f in files:
                p = os.path.join(radice, f)
                z.write(p, os.path.relpath(p, LAVORO))


def verdetto(prima):
    """I numeri che dicono se la corsa e' viva: status, campioni, chiamate
    al motore, modo. Il 30-11 una corsa e' morta a meta' e ce ne siamo
    accorti a casa; exit 0 di gbench non significa corsa sana."""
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
        serve.terminate()
        serve.wait()
        log.close()
        time.sleep(5)
        zip_aggiornato()      # anche un fallimento e' un dato: si salva
        print("    -> risultati-fase3.zip aggiornato (scaricabile ORA)",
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
        "--tags", "fase3-kaggle-" + nome])
    print(f"    exit {r.returncode} in {time.time()-t0:.0f}s", flush=True)
    verdetto(t0)
    serve.terminate()
    serve.wait()                              # la VRAM torna libera
    log.close()
    time.sleep(5)
    zip_aggiornato()
    print("    -> risultati-fase3.zip aggiornato (scaricabile ORA)", flush=True)

print(">>> corse finite e zip aggiornato: il riepilogo (cella 3) dice dove "
      "sono i file e quali numeri estrarre.")


# --- cella 3: il riepilogo (i file da scaricare, i numeri da estrarre) --
def _vuota(risposta):
    """Una risposta-tool che non porta dato: il `null` del silenzio onesto
    e il payload d'errore del motore. Sono i due modi in cui la fase 2 ha
    visto fallire i piccoli (verbo sbagliato, argomenti sbagliati)."""
    testo = "" if risposta is None else str(risposta).strip()
    return testo in ("", "null", "None") or '"errore"' in testo


def _conto_tool(percorso_json):
    """Il conto NOSTRO sul transcript, perche' gbench non lo da': per il
    braccio ddbb, quanti campioni hanno chiamato almeno un verbo, e quanti
    hanno avuto SOLO risposte vuote. La formula e' tarata sui dati della
    fase 2: da' 30 sul 0.5B (il numero del commento di testa), 4 sull'1.5B,
    0 sul 3B."""
    with open(percorso_json, encoding="utf-8") as f:
        dato = json.load(f)
    campioni = [t for t in (dato.get("sample_traces") or [])
                if t.get("category") == "ddbb"]
    chiamanti, tutte_vuote = 0, 0
    for t in campioni:
        transcript = t.get("tool_loop_transcript") or []
        chiamate = [c for giro in transcript if giro.get("role") == "assistant"
                    for c in (giro.get("tool_calls") or [])]
        risposte = [giro.get("content") for giro in transcript
                    if giro.get("role") == "tool"]
        if chiamate:
            chiamanti += 1
        if chiamate and all(_vuota(x) for x in risposte):
            tutte_vuote += 1
    return len(campioni), chiamanti, tutte_vuote


def riepilogo():
    """Per ogni modello: dove sono i file, cosa dicono i campi utili, e
    quali numeri vanno estratti per il confronto con la fase 2."""
    print("=" * 72)
    print("RIEPILOGO FASE 3 — file prodotti e numeri da estrarre")
    print("=" * 72)
    for m in MODELLI:
        nome = m.split("/")[-1]
        print(f"\n--- {nome} " + "-" * (60 - len(nome)))
        trovati = sorted(p for p in glob.glob(RISULTATI + "/*/*.json")
                         if nome in os.path.basename(p)
                         and "ddbb_memory" in os.path.basename(p))
        if not trovati:
            print(f"  NESSUN risultato per {nome}: la corsa non e' arrivata "
                  f"al result (guarda vllm-{nome}.log e il verdetto sopra).")
            continue
        percorso = trovati[-1]           # l'ultimo scritto per quel modello
        cartella = os.path.dirname(percorso)
        csv = cartella + "/eval_summary.csv"
        print(f"  eval_summary.csv: {csv}")
        print(f"                     (esiste: {os.path.isfile(csv)})")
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
        etichetta_modo = (modo if modo is not None
                          else "ASSENTE (plugin vecchio)")
        print(f"  modo={etichetta_modo}"
              f"  profilo={motore.get('profilo')}  "
              f"suffisso_conciso={motore.get('suffisso_conciso')}")
        if modo != "small":
            print("  ATTENZIONE: il result non dichiara modo 'small': questa "
                  "corsa NON e' il braccio della fase 3, i suoi numeri non si "
                  "confrontano con la fase 2 su questa manopola.")
        print(f"  gbench tool_rounds: campioni_con_tool="
              f"{giri.get('samples_using_tools')}  giri="
              f"{giri.get('total_rounds')}  "
              f"risposte_finali_forzate={giri.get('forced_final_answers')}")
        try:
            campioni, chiamanti, vuote = _conto_tool(percorso)
            print(f"  conto nostro sul transcript (braccio ddbb, {campioni} "
                  f"campioni): hanno chiamato={chiamanti}, con TUTTE le "
                  f"risposte-tool vuote={vuote}")
        except Exception as errore:
            print(f"  conto sul transcript non calcolabile: {errore}")
        rif = FASE2.get(nome, {})
        if rif:
            print(f"  fase 2 (catalogo pieno, cartella {rif['cartella']}): "
                  f"chiamate={rif['chiamate']} vuote={rif['vuote']} "
                  f"chiamanti={rif['chiamanti']} errori={rif['errori']} "
                  f"ddbb={rif['acc_ddbb']}% "
                  f"context-full={rif['acc_context']}%")

    print("\n" + "=" * 72)
    print("I NUMERI DA ESTRARRE DAL RISULTATO (per il confronto con la fase 2)")
    print("=" * 72)
    print("""Per OGNI modello, dal result JSON
(eval_ddbb_memory_<modello>_*.json) e dalla sua eval_summary.csv:
  1. ddbb_memory.tool_chiamate ........ chiamate al motore dal filo
                                        (fase 2: 48 / 20 / 110)
  2. ddbb_memory.tool_errori .......... risposte d'errore (fase 2: 1 / 0 / 10)
  3. campioni del braccio ddbb con TUTTE le risposte-tool vuote
     (conto nostro sul transcript) ..... fase 2: 30 / 4 / 0
  4. campioni del braccio ddbb che hanno chiamato almeno una volta
                                        fase 2: 48 / 20 / 48 su 48
  5. category_accuracy.ddbb.accuracy ... la misura che conta
                                        (fase 2: 0.00 / 0.00 / 52.08)
  6. category_accuracy['context-full'] . il controllo che il modello e il
     server siano sani (fase 2: 39.58 / 91.67 / 95.83)
  7. ddbb_memory.tool_esposti ......... deve essere ['cerca','apri']
  8. ddbb_memory.modo ................. deve essere 'small'
  9. ddbb_memory.suffisso_conciso ..... dice a quale prompt appartiene il
                                        numero: False = confronto a due
                                        manopole con la fase 2 (dichiararlo)
 10. failed_requests .................. deve essere 0, altrimenti la corsa
                                        non e' sana e i numeri sopra non si
                                        leggono
L'ipotesi si falsifica se 3 resta ~30 sul 0.5B, 4 resta ~20 sull'1.5B e 5
resta 0 su tutti e tre: allora il catalogo non era la causa.""")
    print("\nA casa: scarica risultati-fase3.zip e mettilo in "
          "gbench-study/colab-risultati/.")
    print("FINE: premi Save Version per congelare l'output per sempre.")


riepilogo()
