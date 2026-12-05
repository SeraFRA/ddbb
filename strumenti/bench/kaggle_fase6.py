# =====================================================================
# ddbb - FASE 6 su KAGGLE (il prefill: la memoria davanti alla porta)
#
# LA DOMANDA DELLA FASE 6
#   La fase 5 (5 dicembre, numeri in CHANGELOG.md) ha lasciato una coda che
#   non e' un'opinione: sullo 0.5B ddbb arriva a 70,83% mentre il contesto
#   pieno fa 79,17% — il divario resta, e i due modelli piu' grandi hanno
#   gia' passato il contesto (93,75 contro 83,33 e 91,67). Il collo dello
#   0.5B non e' il database ma il COSTO della chiamata giusta: scegliere il
#   verbo e gli argomenti costa, e chi sbaglia il primo salto non arriva al
#   secondo. Se il muro e' la CHIAMATA, la cura non e' insegnare a chiamare
#   meglio: e' NON far chiamare. Il motore sceglie le voci col prefetch
#   [P1][P12] e le mette davanti alla domanda (tool `prefill` [M18]); il
#   modello legge soltanto.
#
# I QUATTRO BRACCI (stessi 48 task a seme fisso, accoppiati)
#   1. context-full   i 100 fatti nel prompt, modello nudo (il confronto)
#   2. ddbb           i fatti nel motore, i tool nel catalogo: SCOPRIRE
#   3. prefill        il pacchetto del motore nel prompt, NESSUN tool
#   4. prefill+tools  lo stesso pacchetto, coi tool del braccio 2
#
# I CRITERI (didattica/preregistrazione.md, [C1] e [C2])
#   C1  prefill-only >= tools-only sullo 0.5B? Si falsifica se il pacchetto
#       non porta il valore giusto nella domanda.
#   C2  il pacchetto regge anche a 1.5B e 3B, o li danneggia (inquina)?
#   K5  nessuna iniezione su un turno estraneo (il silenzio resta).
#   K3  i byte di prompt per task risolto: il grafico gemello del README.
#   Il braccio 3 e' la prova nuda: se il pacchetto e' sbagliato non c'e'
#   nessun tool a rimediare, e si vede subito.
#
# UNA MANOPOLA SOLA
#   Rispetto alla fase 5 cambiano il PLUGIN (due bracci in piu') e il server
#   (il verbo `prefill`): il modo e' `deterministico`, perche' `prefill` vive
#   nei profili PIENI e non in small ([S7]/[M17]: il profilo small resta a
#   tre verbi, e un quarto verbo di servizio lo inquinerebbe). Stessi 48
#   task, hermes parser, --max-output-tokens 4096, suffisso conciso spento.
#
# IL PREFLIGHT E' LA RAGIONE DI QUESTA FASE
#   Se `prefill` non porta le voci giuste sul db della corsa, i bracci 3 e 4
#   misurano il nulla e si spendono due ore di GPU: la cella 1b scrive tre
#   fatti, chiede il pacchetto e LO LEGGE (chiave giusta, troncato
#   dichiarato, estraneo muto, errore che nomina `traccia`). Se non passa,
#   la corsa si ferma li'.
#
# RIPRESA E SALVATAGGIO
#   Lo zip cumulativo si riscrive dopo OGNI modello; con DDBB_RIPRENDI=1
#   (default) un modello che ha gia' il suo result viene saltato. La lezione
#   del 30-11: un notebook disconnesso non salva niente — qui lo zip si
#   aggiorna prima di ogni attesa lunga.
#
# PREMESSE: GPU T4, Internet ON, una sola GPU sul piano gratuito. Tempo
# stimato: ~60-90 min per i tre modelli (quattro bracci = 192 generazioni
# per modello, il doppio della fase 5).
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

MODELLI = [
    "Qwen/Qwen2.5-0.5B-Instruct",
    "Qwen/Qwen2.5-1.5B-Instruct",
    "Qwen/Qwen2.5-3B-Instruct",
]

LAVORO = os.environ.get("DDBB_LAVORO", "/kaggle/working")
REPO = os.environ.get("DDBB_REPO", LAVORO + "/ddbb")
BINARIO = os.environ.get("DDBB_MCP_BIN", REPO + "/mcp_server")
PLUGIN = os.environ.get("DDBB_PLUGIN", REPO + "/banco/ddbb_memory.py")
RISULTATI = LAVORO + "/results-fase6"          # separata dalla fase 5
ZIP = LAVORO + "/risultati-fase6.zip"

#: il commit SOTTO MISURA: contiene `prefill` [M18] e i quattro bracci del
#: plugin. Non e' `main` di oggi, e' l'albero che la preflight verifica.
COMMIT = "DA_PINNARE"

#: quanta storia portarsi dietro nel clone: il pin deve stare dentro.
PROFONDITA = 80

#: il modo: `deterministico`, perche' `prefill` vive nei profili pieni.
MODO = "deterministico"

#: i quattro bracci, NELLO STESSO ORDINE di BRACCI in banco/ddbb_memory.py:
#: il ri-punteggio (strumenti/bench/ripunteggia.py) ricava il braccio dal
#: numero del campione, quindi l'ordine e' un contratto, non un gusto.
BRACCI = ["context-full", "ddbb", "prefill", "prefill+tools"]

#: i verbi di lettura che il plugin espone al modello nel profilo pieno
#: (TOOL_LETTURA in banco/ddbb_memory.py): se cambiano la', cambiano qui.
VERBI_LETTURA_ATTESI = ["cerca", "get", "chiedi", "sbircia", "tutto_di",
                        "presente"]

#: gli stessi pin della fase 1/2/3/5, con le stesse fonti.
PIN_GBENCH = "gbench==0.5.0.post1"
PIN_VLLM = "vllm==0.34.0"

#: la prova in locale: si ferma dopo la preflight (nessuna GPU, nessun pip).
SOLO_PREFLIGHT = os.environ.get("DDBB_SOLO_PREFLIGHT") == "1"

#: la ripresa: un modello col suo result gia' scritto non si rifa'.
RIPRENDI = os.environ.get("DDBB_RIPRENDI", "1") == "1"

#: la fase 5, gia' misurata (i due bracci di allora, 48 task, in
#: didattica/preregistrazione.md). Serve a due cose, e nessuna e' un gate:
#: (a) il braccio context-full DEVE tornare gli stessi numeri — se cambia,
#: modello o seme o righello non sono gli stessi e il confronto non vale;
#: (b) il lettore vede dove la cura dovrebbe mordere: i due punti dello
#: 0.5B (35.42 contro 79.17) sono il bersaglio di [C1].
FASE5 = {
    "Qwen2.5-0.5B-Instruct": {"ddbb": 70.83, "context-full": 79.17},
    "Qwen2.5-1.5B-Instruct": {"ddbb": 93.75, "context-full": 83.33},
    "Qwen2.5-3B-Instruct": {"ddbb": 93.75, "context-full": 91.67},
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


# --- il filo MCP della preflight (un oggetto JSON per riga) ----------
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


# --- cella 1b: la preflight del prefill (PRIMA delle corse) ----------
def preflight(binario, modo, verbi_lettura_attesi):
    """Il filo, il modo, il catalogo e il pacco: se il `prefill` non porta
    le voci giuste sul db della corsa, i bracci 3 e 4 misurano il nulla.
    Quindi si ferma QUI, prima della GPU."""
    print("[PREFLIGHT] filo, modo, catalogo, prefill", flush=True)
    filo = Filo(binario, modo)
    try:
        # 1. il saluto dichiara il modo [S7]
        r = filo.chiama("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "preflight-fase6", "version": "1"}})
        if "result" not in r:
            raise SystemExit(f"PREFLIGHT FALLITO: initialize: {r}")
        filo.notifica("notifications/initialized")

        # 2. il catalogo: `prefill` [M18] c'e', e i verbi di lettura pure
        elenco = filo.chiama("tools/list", {})
        nomi = [t.get("name") for t in
                ((elenco.get("result") or {}).get("tools") or [])]
        if "prefill" not in nomi:
            raise SystemExit(
                f"PREFLIGHT FALLITO: `prefill` [M18] non e' nel catalogo: "
                f"{sorted(nomi)}. Il commit e' quello giusto ({COMMIT})?")
        mancanti = [v for v in verbi_lettura_attesi if v not in nomi]
        if mancanti:
            raise SystemExit(
                f"PREFLIGHT FALLITO: mancano i verbi di lettura {mancanti}: "
                f"{sorted(nomi)}")
        print(f"    catalogo: {len(nomi)} verbi, `prefill` compreso",
              flush=True)

        # 3. il db della preflight: tre fatti dal filo VERO, uno dei quali
        #    e' la risposta che la traccia deve pescare
        fatti = [("secrets/password-grafana", "grafana-7781"),
                 ("secrets/password-aws", "aws-4412"),
                 ("subscriptions/notion-renewal", "2026-03-14")]
        for chiave, valore in fatti:
            testo, errore = filo.tool("put", {"chiave": chiave,
                                              "valore": valore})
            if errore or '"scritto":true' not in testo.replace(" ", ""):
                raise SystemExit(f"PREFLIGHT FALLITO: put {chiave}: "
                                 f"{testo[:300]}")
        print(f"    {len(fatti)} put scritte", flush=True)

        # 4. il pacco: una traccia che DEVE pescare, letta come JSON
        traccia = "what is the grafana password?"
        testo, errore = filo.tool("prefill", {"traccia": traccia,
                                              "byte_max": 1024})
        if errore:
            raise SystemExit(f"PREFLIGHT FALLITO: prefill ha risposto un "
                             f"errore: {testo[:300]}")
        try:
            pacco = json.loads(testo)
        except Exception as e:
            raise SystemExit(f"PREFLIGHT FALLITO: prefill non torna JSON "
                             f"({e}): {testo[:300]}")
        voci = pacco.get("voci")
        if not isinstance(voci, list) or not voci:
            raise SystemExit(
                f"PREFLIGHT FALLITO: prefill non predice niente su una "
                f"traccia che nomina la chiave: {testo[:300]}. I bracci 3 e 4 "
                f"misurerebbero il nulla.")
        chiavi = [v.get("chiave") for v in voci]
        if "secrets/password-grafana" not in chiavi:
            raise SystemExit(f"PREFLIGHT FALLITO: il pacco non contiene la "
                             f"chiave della traccia: {chiavi}")
        if pacco.get("byte", 0) > 1024:
            raise SystemExit(f"PREFLIGHT FALLITO: byte_max 1024 violato: "
                             f"{pacco.get('byte')}")
        if "troncato" not in pacco:
            raise SystemExit(f"PREFLIGHT FALLITO: il pacco non dichiara il "
                             f"taglio [M13]: {sorted(pacco)}")
        print(f"    prefill: {len(voci)} voci, prima "
              f"{voci[0].get('chiave')!r} confidenza "
              f"{voci[0].get('confidenza')}, byte={pacco.get('byte')}, "
              f"troncato={pacco.get('troncato')}", flush=True)

        # 5. [K5] il silenzio: una traccia estranea non deve iniettare
        testo, errore = filo.tool("prefill", {"traccia":
                                              "capital of France, please"})
        if errore:
            raise SystemExit(f"PREFLIGHT FALLITO: prefill (estraneo): "
                             f"{testo[:300]}")
        estraneo = json.loads(testo)
        if estraneo.get("voci"):
            raise SystemExit(
                f"PREFLIGHT FALLITO: [K5] spento - una traccia estranea ha "
                f"iniettato {[v.get('chiave') for v in estraneo['voci']]}: "
                f"il pacchetto inquina la finestra.")
        print("    [K5] la traccia estranea resta muta (0 voci)", flush=True)

        # 6. il taglio: un byte_max piccolo deve tagliare e DICHIARARLO
        testo, errore = filo.tool("prefill", {"traccia": traccia,
                                              "byte_max": 40})
        if errore:
            raise SystemExit(f"PREFLIGHT FALLITO: prefill (byte_max 40): "
                             f"{testo[:300]}")
        stretto = json.loads(testo)
        if stretto.get("byte", 0) > 40:
            raise SystemExit(f"PREFLIGHT FALLITO: byte_max 40 violato: "
                             f"{stretto.get('byte')}")
        if stretto.get("voci") and not stretto.get("troncato"):
            raise SystemExit(f"PREFLIGHT FALLITO: il pacco ha tagliato senza "
                             f"dichiararlo: {stretto}")
        print(f"    il taglio si dichiara: byte_max 40 -> "
              f"byte={stretto.get('byte')} troncato={stretto.get('troncato')}",
              flush=True)

        # 7. la mancanza: senza `traccia` l'errore la NOMINA [M14]
        testo, errore = filo.tool("prefill", {})
        if not errore or "traccia" not in testo:
            raise SystemExit(f"PREFLIGHT FALLITO: prefill senza traccia non "
                             f"ha insegnato il campo: {testo[:300]}")
        print("    l'errore che insegna: senza `traccia` il campo si nomina",
              flush=True)
        print("PREFLIGHT VERDE: i quattro bracci possono spendere la GPU",
              flush=True)
    finally:
        coda = filo.chiudi()
        if coda:
            print(f"    (stderr del server: {coda[-400:]})", flush=True)


preflight(BINARIO, MODO, VERBI_LETTURA_ATTESI)

print(f">>> preflight fase 6: DDBB_MCP_BIN={BINARIO} DDBB_MCP_MODO={MODO} "
      f"plugin={PLUGIN} commit={COMMIT}", flush=True)
if COMMIT == "DA_PINNARE":
    raise SystemExit("PREFLIGHT FALLITO: COMMIT non e' pinnato — un albero "
                     "che non si sa quale sia non si misura.")
# il plugin del clone DEVE avere i quattro bracci: se ne ha due, la corsa
# misura la fase 5 un'altra volta e lo scopri solo a casa, dopo due ore.
if os.path.isfile(PLUGIN):
    with open(PLUGIN, encoding="utf-8") as f:
        testo_plugin = f.read()
    for braccio in BRACCI:
        if f'"{braccio}"' not in testo_plugin:
            raise SystemExit(f"PREFLIGHT FALLITO: il plugin {PLUGIN} non "
                             f"conosce il braccio {braccio!r}: questo albero "
                             f"misura due bracci, non quattro.")
    print("    il plugin dichiara i quattro bracci", flush=True)
else:
    raise SystemExit(f"PREFLIGHT FALLITO: plugin non trovato: {PLUGIN}")
if not SOLO_PREFLIGHT and os.path.isdir(REPO):
    testa = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                           text=True, capture_output=True).stdout.strip()
    print(f"    albero sotto misura: {testa} (atteso {COMMIT})", flush=True)
    if testa != COMMIT:
        raise SystemExit(f"PREFLIGHT FALLITO: la repo e' a {testa!r}, il pin "
                         f"e' {COMMIT!r}: con un altro albero il confronto "
                         f"non vale.")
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
            bracci = " ".join(
                "%s=%s" % (c, (categorie.get(c) or {}).get("accuracy"))
                for c in BRACCI)
            print(f"    verdetto {os.path.basename(percorso)}: "
                  f"status={dato.get('status')} "
                  f"campioni={dato.get('total_questions')} "
                  f"senza_risposta={dato.get('failed_requests')} "
                  f"accuracy={dato.get('accuracy')} "
                  f"{bracci} "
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


# --- cella 3: il riepilogo (i quattro bracci, i numeri che decidono) -
def riepilogo():
    """I numeri che decidono [C1]/[C2]/[K3], per modello. Si legge il JSON,
    non una stampa: `category_accuracy` e' il conto che gbench fa per
    braccio, e i quattro bracci hanno un nome ciascuno."""
    print("\n" + "=" * 72)
    print("IL RIEPILOGO: quattro bracci per modello")
    print("=" * 72)
    trovati = sorted(glob.glob(RISULTATI + "/*/eval_ddbb_memory_*.json"))
    if not trovati:
        print("NESSUN RESULT: la corsa non ha scritto niente (guarda i log "
              "vllm-*.log nel file browser).")
        return
    for percorso in trovati:
        with open(percorso, encoding="utf-8") as f:
            dato = json.load(f)
        motore = dato.get("ddbb_memory", {}) or {}
        categorie = dato.get("category_accuracy", {}) or {}
        # il nome corto, dal campo o dal file: serve a ritrovare la fase 5
        nome = (dato.get("model") or os.path.basename(percorso))
        nome = nome.replace("eval_ddbb_memory_", "").split("_")[0].split("/")[-1]
        acc = {}
        for braccio in BRACCI:
            voce = categorie.get(braccio) or {}
            acc[braccio] = (voce.get("accuracy"), voce.get("total"))
        print(f"\n[{nome}]  status={dato.get('status')} "
              f"campioni={dato.get('total_questions')} "
              f"senza_risposta={dato.get('failed_requests')} "
              f"accuracy_totale={dato.get('accuracy')}")
        for braccio in BRACCI:
            a, n = acc[braccio]
            print(f"  {braccio:<14} accuracy={a}  su {n} task")
        print(f"  motore: modo={motore.get('modo')} "
              f"bracci={motore.get('bracci')} "
              f"chiamate={motore.get('tool_chiamate')} "
              f"errori={motore.get('tool_errori')} "
              f"suffisso_conciso={motore.get('suffisso_conciso')}")
        if acc["context-full"][0] is None:
            print("  ATTENZIONE: manca il braccio context-full, il confronto "
                  "non e' leggibile.")
        rif = FASE5.get(nome)
        if rif:
            print(f"  fase 5 (due bracci): ddbb={rif['ddbb']} "
                  f"context-full={rif['context-full']}")
            if acc["context-full"][0] is not None and \
                    abs(acc["context-full"][0] - rif["context-full"]) > 0.01:
                print("  ATTENZIONE: il braccio context-full NON torna la "
                      "fase 5 — modello, seme o righello sono cambiati, e il "
                      "confronto con la fase 5 non vale. Dillo, non "
                      "aggiustarlo.")

    print("\n" + "=" * 72)
    print("I NUMERI CHE DECIDONO (C1, C2, K5)")
    print("=" * 72)
    print("""Per OGNI modello, dal result JSON:
  1. category_accuracy.prefill ....... [C1] la memoria DAVANTI alla porta,
                                       nessun tool: se qui lo 0.5B batte il
                                       suo ddbb (70,83% in fase 5), il collo
                                       era la chiamata e la cura funziona.
  2. category_accuracy.ddbb .......... il confronto (fase 5: 70,83 / 93,75 /
                                       93,75)
  3. category_accuracy['prefill+tools'] se il pacco AIUTA o INQUINA quando
                                       il modello puo' ancora cercare
  4. category_accuracy['context-full'] deve tornare la fase 5 (79.17 /
                                       83.33 / 91.67): se non torna, il
                                       confronto non vale e va detto
  5. failed_requests ................. deve essere 0

COME SI LEGGE
- prefill > ddbb sullo 0.5B: il muro era la CHIAMATA, non la memoria. E'
  [C1], ed e' la ragione per cui esiste questa fase.
- prefill < ddbb a 1.5B/3B: il pacchetto non serve dove la chiamata
  funziona gia', e iniettarlo costa byte senza comprare task — [C2] dira'
  che il prefill e' una cura per i piccoli, non un default.
- prefill+tools > prefill: il pacco e' un buon punto di partenza ma non
  basta; prefill+tools < prefill: il pacco e' sufficiente e i tool sono
  rumore in piu' (la scoperta che cambierebbe il catalogo).
- Tutti uguali: il pacco non tocca niente. Allora il numero da guardare e'
  K3 (byte per task risolto), non l'accuracy.""")
    print("\nA casa: scarica risultati-fase6.zip e mettilo in "
          "gbench-study/colab-risultati/fase6/.")
    print("FINE: premi Save Version per congelare l'output per sempre.")


riepilogo()
