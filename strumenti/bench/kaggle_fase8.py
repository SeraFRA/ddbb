# =====================================================================
# ddbb - FASE 8 su KAGGLE (il ponte che parla inglese, e il verbo solo)
#
# LA DOMANDA DELLA FASE 8
#   La fase 7 ha lasciato due misure che si toccano. La prima: il pacco del
#   prefill aveva recall 32/48 — 32 su 32 su password e contatti, e ZERO su
#   16 rinnovi, con la causa isolata (la parola-tipo non si incontrava:
#   "renew" contro la chiave "renewal", e il ponte dei tipi aveva solo le
#   grafie italiane). La seconda: lo 0.5B passa da 0% (profilo pieno) a
#   75% (profilo small) — il salto e' del CATALOGO, non del modello. Due
#   leve, e questa fase le misura nello stesso giro.
#
# LE DUE MANOPOLE
#   (a) il ponte dei tipi [P1] ora parla inglese: in-process il pacco sui
#       rinnovi fa 16/16 (era 0/16) e il recall totale 47/48 (era 32/48);
#   (b) un braccio nuovo, `ddbb-mini`: UN verbo solo in catalogo (`cerca`,
#       che porta gia' il valore [S8]).
#   Il resto e' fermo: stessi 48 task a seme fisso, modo small, hermes
#   parser, --max-output-tokens 4096, suffisso conciso spento.
#
# I CINQUE BRACCI (accoppiati, stesso gold su tutti)
#   1. context-full   i 100 fatti nel prompt, modello nudo (l'ancora)
#   2. ddbb           due verbi di lettura: cerca + apri (profilo small)
#   3. ddbb-mini      UN verbo: cerca, che torna le chiavi coi valori
#   4. prefill        il pacco nel prompt, nessun tool (col ponte nuovo)
#   5. prefill+tools  il pacco, coi due verbi
#
# COSA SI VUOLE SAPERE
#   [C1b] il pacco col ponte riparato batte i tool sullo 0.5B? In fase 7
#         perdeva 62,50 contro 75,00, ma perdeva 16 task che il pacco non
#         vedeva: quei 16 ora entrano.
#   [S10] il secondo verbo (`apri`) serve ancora? Se ddbb-mini >= ddbb, il
#         profilo small puo' scendere a UN verbo, e la promessa in faccia
#         cambia di un numero.
#   K3    i byte per task risolto, che restano la cosa che il pacco vince.
#
# IL PREFLIGHT (prima della GPU, e deve mordere)
#   Catalogo small = esattamente tre verbi, `prefill` NON elencato (verbo
#   di servizio [M18]) e servito lo stesso; `cerca` nel modo small PORTA
#   IL VALORE (senza, il braccio mini misurerebbe un verbo che non da'
#   niente); il pacco trova la chiave giusta su un rinnovo (il buco che
#   questa fase esiste per chiudere) e resta muto su un turno estraneo.
#
# RIPRESA E SALVATAGGIO
#   Lo zip cumulativo si riscrive dopo OGNI modello; con DDBB_RIPRENDI=1
#   (default) un modello che ha gia' il suo result viene saltato.
#
# PREMESSE: GPU T4, Internet ON, una sola GPU sul piano gratuito. Tempo
# stimato: ~90 min per i tre modelli (cinque bracci = 240 generazioni per
# modello).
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
RISULTATI = LAVORO + "/results-fase8"          # separata dalle altre fasi
ZIP = LAVORO + "/risultati-fase8.zip"

#: il commit SOTTO MISURA: contiene il verbo di servizio [M18] e i quattro
#: bracci del plugin. Non e' `main` di oggi, e' l'albero che la preflight
#: verifica con git rev-parse prima di ogni corsa.
COMMIT = "DA_PINNARE"

#: quanta storia portarsi dietro nel clone: il pin deve stare dentro.
PROFONDITA = 80

#: il modo: `small`, perche' e' il catalogo che la fase 6 non ha potuto
#: misurare — e il confronto [C1] vale solo a parita' di catalogo.
MODO = "small"

#: il catalogo che il filo DEVE elencare in modo small: esattamente questi
#: tre nomi ([M17]). `prefill` NON deve comparire: e' un verbo di servizio.
VERBI_ATTESI = ["cerca", "apri", "ricorda"]

#: i verbi di lettura che il plugin espone al modello in small
#: (TOOL_LETTURA_SMALL in banco/ddbb_memory.py).
VERBI_LETTURA_ATTESI = ["cerca", "apri"]

#: i quattro bracci, NELLO STESSO ORDINE di BRACCI in banco/ddbb_memory.py:
#: il ri-punteggio (strumenti/bench/ripunteggia.py) ricava il braccio dal
#: numero del campione, quindi l'ordine e' un contratto, non un gusto.
BRACCI = ["context-full", "ddbb", "ddbb-mini", "prefill",
          "prefill+tools"]

#: gli stessi pin della fase 1/2/3/5/6, con le stesse fonti.
PIN_GBENCH = "gbench==0.5.0.post1"
PIN_VLLM = "vllm==0.34.0"

#: la prova in locale: si ferma dopo la preflight (nessuna GPU, nessun pip).
SOLO_PREFLIGHT = os.environ.get("DDBB_SOLO_PREFLIGHT") == "1"

#: la ripresa: un modello col suo result gia' scritto non si rifa'.
RIPRENDI = os.environ.get("DDBB_RIPRENDI", "1") == "1"

#: Le corse gia' lette. `context-full` e' il controllo di coerenza: stessi
#: 48 task, stesso seme, stesso righello — se cambia, il modello o il
#: righello non sono gli stessi e nessun confronto vale.
FASE5 = {
    "Qwen2.5-0.5B-Instruct": {"ddbb": 70.83, "context-full": 79.17},
    "Qwen2.5-1.5B-Instruct": {"ddbb": 93.75, "context-full": 83.33},
    "Qwen2.5-3B-Instruct": {"ddbb": 93.75, "context-full": 91.67},
}

#: La fase 6, misurata in modo `deterministico`: serve a leggere il SALTO
#: (se il catalogo era la causa) e non come bersaglio.
FASE7 = {
    "Qwen2.5-0.5B-Instruct": {"ddbb": 75.00, "prefill": 62.50,
                              "prefill+tools": 54.17},
    "Qwen2.5-1.5B-Instruct": {"ddbb": 95.83, "prefill": 54.17,
                              "prefill+tools": 66.67},
    "Qwen2.5-3B-Instruct": {"ddbb": 87.50, "prefill": 64.58,
                            "prefill+tools": 66.67},
}

FASE6 = {
    "Qwen2.5-0.5B-Instruct": {"ddbb": 0.00, "prefill": 62.50,
                              "prefill+tools": 47.92},
    "Qwen2.5-1.5B-Instruct": {"ddbb": 0.00, "prefill": 54.17,
                              "prefill+tools": 10.42},
    "Qwen2.5-3B-Instruct": {"ddbb": 75.00, "prefill": 64.58,
                            "prefill+tools": 16.67},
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


# --- cella 1b: la preflight del prefill in modo small (PRIMA delle corse)
def preflight(binario, modo, verbi_attesi, verbi_lettura_attesi):
    """Il filo, il modo, il catalogo e il pacco: se il `prefill` non risponde
    col catalogo del modello piccolo, il braccio [C1] misura due cataloghi
    diversi e non vale. Si ferma QUI, prima della GPU."""
    print("[PREFLIGHT] filo, modo small, catalogo, verbo di servizio",
          flush=True)
    filo = Filo(binario, modo)
    try:
        # 1. il saluto dichiara il modo [S7]
        r = filo.chiama("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "preflight-fase7", "version": "1"}})
        if "result" not in r:
            raise SystemExit(f"PREFLIGHT FALLITO: initialize: {r}")
        filo.notifica("notifications/initialized")

        # 2. tools/list: ESATTAMENTE i tre verbi del profilo, e `prefill`
        #    NON elencato (verbo di servizio [M18]). Due numeri, due
        #    asserzioni: 3 elencati, 0 dei quali prefill.
        elenco = filo.chiama("tools/list", {})
        nomi = [t.get("name") for t in
                ((elenco.get("result") or {}).get("tools") or [])]
        if sorted(nomi) != sorted(verbi_attesi):
            raise SystemExit(
                f"PREFLIGHT FALLITO: il catalogo del modo small e' {sorted(nomi)}"
                f", atteso {sorted(verbi_attesi)}. Il commit e' quello giusto "
                f"({COMMIT})?")
        if "prefill" in nomi:
            raise SystemExit(
                "PREFLIGHT FALLITO: `prefill` e' ELENCATO in modo small: e' un "
                "verbo di servizio [M18], il catalogo del modello resta a tre.")
        print(f"    tools/list: 3 verbi elencati {sorted(nomi)}, "
              f"`prefill` fuori dalla lista", flush=True)

        # 3. il db della preflight: tre fatti col verbo del profilo small
        fatti = [("secrets/password-grafana", "grafana-7781"),
                 ("secrets/password-aws", "aws-4412"),
                 ("subscriptions/notion-renewal", "2026-03-14")]
        for chiave, valore in fatti:
            testo, errore = filo.tool("ricorda", {"chiave": chiave,
                                                  "valore": valore})
            if errore or '"scritto":true' not in testo.replace(" ", ""):
                raise SystemExit(f"PREFLIGHT FALLITO: ricorda {chiave}: "
                                 f"{testo[:300]}")
        print(f"    {len(fatti)} ricorda scritte nel modo small", flush=True)

        # 4. il verbo di servizio RISponde anche qui: la chiave giusta
        traccia = "qual e' la password di grafana?"
        testo, errore = filo.tool("prefill", {"traccia": traccia,
                                              "byte_max": 1024})
        if errore:
            raise SystemExit(f"PREFLIGHT FALLITO: prefill ha risposto un "
                             f"errore in modo small: {testo[:300]}")
        try:
            pacco = json.loads(testo)
        except Exception as e:
            raise SystemExit(f"PREFLIGHT FALLITO: prefill non torna JSON "
                             f"({e}): {testo[:300]}")
        voci = pacco.get("voci")
        if not isinstance(voci, list) or not voci:
            raise SystemExit(
                f"PREFLIGHT FALLITO: prefill non predice niente su una traccia "
                f"che nomina la chiave: {testo[:300]}. Il braccio prefill "
                f"misurerebbe il nulla.")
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
        print(f"    prefill in small: {len(voci)} voci, prima "
              f"{voci[0].get('chiave')!r} confidenza "
              f"{voci[0].get('confidenza')}, byte={pacco.get('byte')}, "
              f"troncato={pacco.get('troncato')}", flush=True)

        # 4b. IL PACCO SUI RINNOVI, coi pari-merito in casa: e' il buco
        #     che questa fase esiste per chiudere (0/16 in fase 7). Tre
        #     chiavi dello stesso servizio, domanda in inglese: se il pacco
        #     torna vuoto qui, il ponte dei tipi non e' quello riparato.
        for extra in [("subscriptions/netlify-renewal", "2027-03-01"),
                      ("secrets/password-netlify", "netlify-9931"),
                      ("contacts/netlify-email", "ops@netlify.example")]:
            testo, errore = filo.tool("ricorda", {"chiave": extra[0],
                                                  "valore": extra[1]})
            if errore:
                raise SystemExit(f"PREFLIGHT FALLITO: ricorda {extra[0]}: "
                                 f"{testo[:200]}")
        testo, errore = filo.tool("prefill", {"traccia":
                                              "when does my netlify"
                                              " subscription renew?",
                                              "byte_max": 1024})
        rinnovo = json.loads(testo) if not errore else {"voci": []}
        chiavi_r = [v.get("chiave") for v in (rinnovo.get("voci") or [])]
        if "subscriptions/netlify-renewal" not in chiavi_r:
            raise SystemExit(
                f"PREFLIGHT FALLITO: il pacco non trova il RINNOVO con i"
                f" pari-merito in casa (voci: {chiavi_r}). E' il buco del 5"
                f" dicembre (0/16): senza il ponte inglese questo giro"
                f" misura la fase 7 un'altra volta.")
        print(f"    il rinnovo coi pari-merito in casa: pacco = {chiavi_r}",
              flush=True)

        # 4c. `cerca` nel modo small PORTA IL VALORE ([S8]): e' la premessa
        #     del braccio mini — un verbo solo, che deve bastare da solo.
        testo, errore = filo.tool("cerca", {"query": "netlify renewal"})
        if errore:
            raise SystemExit(f"PREFLIGHT FALLITO: cerca in small: "
                             f"{testo[:300]}")
        voci_c = json.loads(testo)
        prima = (voci_c or [{}])[0] if isinstance(voci_c, list) else {}
        if prima.get("valore") in (None, ""):
            raise SystemExit(
                f"PREFLIGHT FALLITO: `cerca` in small non porta il valore"
                f" (campi: {sorted(prima)}): il braccio mini misurerebbe un"
                f" verbo che non da' niente.")
        print(f"    [S8] cerca in small porta il valore: {prima.get('valore')!r}",
              flush=True)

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

        # 6. il taglio dichiarato, e la mancanza che si nomina [M14]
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
        testo, errore = filo.tool("prefill", {})
        if not errore or "traccia" not in testo:
            raise SystemExit(f"PREFLIGHT FALLITO: prefill senza traccia non "
                             f"ha insegnato il campo: {testo[:300]}")
        print(f"    taglio dichiarato (byte_max 40 -> {stretto.get('byte')} "
              f"byte) e l'errore che nomina `traccia`", flush=True)

        # 7. i verbi di lettura del profilo small ci sono tutti
        mancanti = [v for v in verbi_lettura_attesi if v not in nomi]
        if mancanti:
            raise SystemExit(f"PREFLIGHT FALLITO: mancano i verbi di lettura "
                             f"{mancanti}")
        print("PREFLIGHT VERDE: cinque bracci, stesso catalogo piccolo",
              flush=True)
    finally:
        coda = filo.chiudi()
        if coda:
            print(f"    (stderr del server: {coda[-400:]})", flush=True)


preflight(BINARIO, MODO, VERBI_ATTESI, VERBI_LETTURA_ATTESI)


print(f">>> preflight fase 8: DDBB_MCP_BIN={BINARIO} DDBB_MCP_MODO={MODO} "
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
        "--tags", "fase8-kaggle-" + nome])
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


# --- cella 3: il riepilogo (i cinque bracci, i numeri che decidono) --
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
        rif7 = FASE7.get(nome)
        if rif7:
            print(f"  fase 7 (modo small, quattro bracci): ddbb={rif7['ddbb']} "
                  f"prefill={rif7['prefill']} "
                  f"prefill+tools={rif7['prefill+tools']}")
        rif6 = FASE6.get(nome)
        if rif6:
            print(f"  fase 6 (modo deterministico): ddbb={rif6['ddbb']} "
                  f"prefill={rif6['prefill']} "
                  f"prefill+tools={rif6['prefill+tools']}")

    print("\n" + "=" * 72)
    print("I NUMERI CHE DECIDONO (C1, C2, K5)")
    print("=" * 72)
    print("""Per OGNI modello, dal result JSON:
  1. category_accuracy.prefill ....... [C1] la memoria DAVANTI alla porta,
                                       nessun tool: se qui lo 0.5B batte il
                                       suo ddbb (70,83% in fase 5), il collo
                                       era la chiamata e la cura funziona.
  2. category_accuracy.ddbb .......... il confronto (fase 5, modo small: 70,83 / 93,75 /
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
