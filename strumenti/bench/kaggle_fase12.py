# =====================================================================
# ddbb - FASE 12 su KAGGLE (la fase 11 a taglia maggiore + [P13]: la memoria
# che si accende per ASSOCIAZIONE, non solo per somiglianza)
#
# PERCHE' QUESTA FASE ESISTE
#   Tutti i numeri in faccia finora confrontavano ddbb col CONTESTO PIENO. Ma il
#   contesto pieno non e' il concorrente: e' il lusso. Il concorrente vero e'
#   l'indice lessicale che chiunque metterebbe al suo posto — BM25, o l'FTS5 che
#   sta dentro SQLite. Il banco offline (strumenti/bench/baseline.py) ha gia'
#   misurato i BYTE: a parita' di recall, 45 byte per task contro 111, senza
#   nessun modello. Questa fase aggiunge la meta' che manca: l'ACCURATEZZA,
#   sullo stesso modello, con le stesse domande e lo stesso corpus.
#
#   Cinque bracci accoppiati (ogni domanda corre in tutti e cinque):
#     context-full  tutti i fatti nel prompt, modello nudo
#     ddbb          i fatti nel motore, `search` e `open` nel catalogo (small)
#     bm25          prime K note di Okapi BM25, iniettate, nessun tool
#     fts5          prime K note di SQLite FTS5, iniettate, nessun tool
#     ddbb-prefill  il BANCO chiede al motore (search sul filo, stessa domanda,
#                   stesso K) e inietta: stesso protocollo dei due lettori
#
# PERCHE' IL QUINTO BRACCIO (la fase 10 ha risposto con un numero)
#   La fase 10 ha chiuso a ddbb 19/48 = 39,58% contro bm25 40/48 = 83,33% e
#   fts5 40/48 = 83,33%, con context-full a 38/48 = 79,17%. I transcript hanno
#   detto il perche', e non era il motore: 22 campioni su 48 mandavano
#   `search` con `with_values:false` — una manopola che la faccia small
#   ANNUNCIAVA e il server RIFIUTAVA — e dopo l'errore il modello non
#   riparava: 22 sbagliati su 22. Riparata l'accoppiata annuncio/rifiuto, la
#   domanda che resta e' un'altra: quanto di quel divario e' il MOTORE e
#   quanto e' la TASSA di function-calling, che solo `ddbb` paga? Il braccio
#   `ddbb-prefill` la separa: stesso protocollo dei lettori classici (una
#   domanda, K note iniettate, nessun tool per il modello), lettore diverso.
#   Senza di lui la tabella confronta un modello che deve comporre una
#   chiamata con due che non devono: due cose diverse, non un confronto.
#
# COSA SI DICHIARA PRIMA (e non si aggiusta dopo)
#   - K = 3, lo stesso del banco offline. Con K=3 BM25 porta la verita' in 48/48
#     domande del corpus di fase 5: il braccio non e' sabotato.
#   - il corpus di questa corsa E' quello dell'estratto committato della
#     TAGLIA DI QUESTA CORSA (strumenti/bench/verdetti/baseline-120.json,
#     120 fatti e 120 domande, generato da `baseline.py --da-banco --estrai`
#     con DDBB_TASK_PER_TIPO=40): la preflight lo verifica riga per riga,
#     altrimenti i byte della tabella non sarebbero quelli di questa corsa e
#     il confronto fra i due banchi sarebbe un'illusione. L'estratto della
#     fase 5 (baseline.json, 100 fatti / 48 domande) resta quello della CI: non
#     si sovrascrive, perche' un estratto che cambia sotto i piedi non e' una
#     fonte.
#   - un modello solo (0.5B): la GPU si spende dove il confronto morde.
#   - il righello e' banco/righello.py, quello di sempre (date in ogni grafia).
#
# COME SI LEGGE
#   - bm25/fts5 > ddbb: l'indice lessicale e' meglio, e la faccia deve dirlo.
#     Il vantaggio ddbb resterebbe quello dei byte (2,5x) e delle funzioni che
#     un indice non ha (TTL, WAL, un padrone solo, il prefetch).
#   - ddbb >= bm25/fts5: la memoria dietro la porta non e' solo piu' economica,
#     e' anche piu' capace — ed e' la frase che il README puo' permettersi.
#   - In mezzo: si scrive il numero, e la parola "dipende" col contesto.
#
# PREMESSE: GPU T4, Internet ON, una GPU sul piano gratuito. Tempo stimato:
# ~10 min per il modello (192 generazioni) piu' ~5 min di installazione e
# preflight; lo zip si riscrive appena la corsa finisce.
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

#: TAGLIA MAGGIORE (la richiesta della notte): 1,5B invece di 0,5B. Il
#: confronto di fase 11 si rilegge a questa taglia, dove la tassa di
#: function-calling pesa meno e il lettore conta di piu'.
MODELLI = [
    "Qwen/Qwen2.5-1.5B-Instruct",
    # la seconda taglia: se sulla T4 non entra, il ciclo la salta da sola e
    # lo dichiara (vllm non risponde entro il timeout) — non muore la corsa.
    "Qwen/Qwen2.5-3B-Instruct",
]

#: i task PER TIPO: 40 x 3 = 120 task, i CINQUE bracci = 600 generazioni.
#: Con 30 ore di GPU gratis a settimana la taglia si alza, non si risparmia.
TASK_PER_TIPO = "40"

LAVORO = os.environ.get("DDBB_LAVORO", "/kaggle/working")
REPO = os.environ.get("DDBB_REPO", LAVORO + "/ddbb")
BINARIO = os.environ.get("DDBB_MCP_BIN", REPO + "/mcp_server")
PLUGIN = os.environ.get("DDBB_PLUGIN", REPO + "/banco/ddbb_baseline.py")
#: l'estratto della TAGLIA di questa corsa (120 fatti, 120 domande): generato
#: da `baseline.py --da-banco --estrai --nome-estratto baseline-120.json` con
#: DDBB_TASK_PER_TIPO=40, cioe' dalla stessa fixture e dallo stesso motore.
#: Il primo tentativo puntava a `baseline.json` (100 fatti): la preflight si e'
#: fermata dicendo "Fuori: 120 fatti, estratto: 100", ed era il suo mestiere.
ESTRATTO = REPO + "/strumenti/bench/verdetti/baseline-120.json"
RISULTATI = LAVORO + "/results-fase12"
ZIP = LAVORO + "/risultati-fase12.zip"

#: il commit SOTTO MISURA: [P13] (l'associazione appresa dall'uso) e la sua
#: correzione (`open` e' cio' da cui si impara), la promozione [I15], il
#: plugin a cinque bracci, i lettori condivisi e l'estratto a 120 fatti di
#: questa taglia (`verdetti/baseline-120.json`). La corsa precedente era
#: pinnata a 0385d5a, che l'estratto a 120 non ce l'ha: senza di lui la
#: preflight si ferma, ed e' quello che e' successo.
COMMIT = "815fec0"

#: quanta storia portarsi dietro nel clone: il pin deve stare dentro.
PROFONDITA = 60

#: il modo: `small` (tre verbi in inglese), il catalogo che le fasi 7-9 hanno
#: misurato. E' anche il modo in cui `search` porta il valore.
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
if not SOLO_PREFLIGHT:
    pip(PIN_GBENCH, PIN_VLLM, "transformers")
    if not os.path.isdir(REPO):
        sh("git", "clone", "--depth", str(PROFONDITA),
           "https://github.com/SeraFRA/ddbb", REPO)
    sh("git", "checkout", "--quiet", COMMIT, cwd=REPO)
    sh("make", "mcp_server", cwd=REPO)

    os.environ["DDBB_MCP_BIN"] = BINARIO
    os.environ["DDBB_MCP_MODO"] = MODO
    os.environ["DDBB_BASELINE_K"] = str(K_LETTORI)
    # il seme NON si cambia qui: la fixture e' quella di fase 5, cosi' i byte
    # misurati offline sono i byte di questa corsa.
    os.environ.pop("DDBB_SEME", None)
    os.environ["DDBB_TASK_PER_TIPO"] = TASK_PER_TIPO


# --- il filo MCP della preflight (un oggetto JSON per riga) ----------
class Filo:
    """Il filo MCP della preflight: un oggetto JSON per riga, stdin->stdout.

    Fa lo stesso mestiere di FiloMcp in banco/ddbb_memory.py (che non si
    importa senza gbench): qui si vuole vedere il filo PRIMA di spendere GPU.
    Niente db su disco: senza argomenti il motore nasce vuoto in RAM.
    """

    def __init__(self, binario, modo):
        ambiente = dict(os.environ)
        ambiente["MOTORE_MCP_MODO"] = modo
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
    """Filo, modo, catalogo e — soprattutto — IL CORPUS: se il corpus di questa
    corsa non e' quello dell'estratto committato, i byte della tabella offline
    non sono i byte che il modello legge qui, e il confronto non vale."""
    print("[PREFLIGHT] filo, modo small, catalogo, corpus dell'estratto",
          flush=True)
    filo = Filo(binario, modo)
    try:
        r = filo.chiama("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "preflight-fase11", "version": "1"}})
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
        # fase 10, misurato: 22 campioni su 48 persi). Se la faccia small
        # annuncia una manopola che il server rifiuta, questa corsa
        # misurerebbe di nuovo la trappola e non il prodotto.
        schemi = {t.get("name"): json.dumps(t.get("inputSchema") or {})
                  for t in ((elenco.get("result") or {}).get("tools") or [])}
        if '"with_values"' in schemi.get("search", ""):
            raise SystemExit(
                "PREFLIGHT FALLITO: la faccia small ANNUNCIA with_values, che "
                "il server rifiuta: e' esattamente la trappola che la fase 10 "
                "ha fotografato (22 campioni su 48, tutti sbagliati). Il "
                "commit pinnato e' quello giusto?")
        testo, errore = filo.tool("search", {"query": "qualsiasi",
                                             "with_values": False})
        if not errore or "with_values" not in testo:
            raise SystemExit(
                "PREFLIGHT FALLITO: la manopola non annunciata deve comunque "
                "ricevere l'errore che la NOMINA, non un silenzio che finge "
                f"di averla girata: {testo[:300]}")
        print("    with_values non annunciata, e se mandata rifiutata da un"
              " errore che la nomina", flush=True)

        fatti = [("secrets/password-grafana", "grafana-7781"),
                 ("secrets/password-aws", "aws-4412"),
                 ("subscriptions/notion-renewal", "2026-03-14"),
                 ("contacts/notion-email", "ops@notion.example")]
        for chiave, valore in fatti:
            testo, errore = filo.tool("remember", {"key": chiave,
                                                   "value": valore})
            if errore or '"written":true' not in testo.replace(" ", ""):
                raise SystemExit(f"PREFLIGHT FALLITO: remember {chiave}: "
                                 f"{testo[:300]}")
        print(f"    {len(fatti)} remember scritte nel modo small", flush=True)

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
    print(f"    corpus identico all'estratto: {len(fatti_oggi)} fatti, "
          f"{sum(len(f'{k}: {v}\\n'.encode()) for k, v in fatti_oggi)} byte",
          flush=True)

    for braccio in BRACCI:
        if f'"{braccio}"' not in open(PLUGIN, encoding="utf-8").read():
            raise SystemExit(f"PREFLIGHT FALLITO: il plugin non conosce il "
                             f"braccio {braccio!r}")
    print(f"    il plugin dichiara i cinque bracci {BRACCI}, K={plugin.K}",
          flush=True)
    print("PREFLIGHT VERDE: cinque bracci, stesso catalogo piccolo, corpus "
          "identico", flush=True)


preflight(BINARIO, MODO, VERBI_ATTESI, VERBI_LETTURA_ATTESI)

print(f">>> preflight fase 11: DDBB_MCP_BIN={BINARIO} DDBB_MCP_MODO={MODO} "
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


# --- cella 2: [P13] l'associazione sul modello vero ---------------------
os.makedirs(RISULTATI, exist_ok=True)


def _chat(base_url, sistema, utente, timeout=300):
    """Una generazione, temperatura 0: una domanda, una risposta."""
    corpo = {"model": os.environ.get("DDBB_MODELLO_SERVITO", ""),
             "messages": [{"role": "system", "content": sistema},
                          {"role": "user", "content": utente}],
             "temperature": 0.0, "max_tokens": 120}
    if not corpo["model"]:
        modelli = requests.get(base_url.rstrip("/") + "/models",
                               timeout=30).json().get("data") or []
        corpo["model"] = modelli[0]["id"] if modelli else ""
    risposta = requests.post(base_url.rstrip("/") + "/chat/completions",
                             json=corpo, timeout=timeout)
    risposta.raise_for_status()
    scelte = risposta.json().get("choices") or [{}]
    return ((scelte[0].get("message") or {}).get("content") or "").strip()


SISTEMA_ASSOC = (
    "You answer questions about the notes you are given. Answer in ONE short "
    "sentence. If the notes do not contain the answer, say plainly that you "
    "do not have it: never guess.")


def _nota(chiave, valore):
    return "%s: %s" % (chiave, valore)


def fase_assoc(base_url, nome):
    """[P13] dieci scene, tre bracci. Il numero che decide e' il RECALL del
    pacco: la chiave che risponde si trova o no?

    - sintattico: server appena nato (grafo vuoto), un `prefill` per domanda.
      E' il prefill di sempre, e la fixture e' verificata perche' il bersaglio
      NON ci entri (`strumenti/bench/prova-assoc.py`, leak 0/10 in locale).
    - associato: si apre la coppia (il turno preparatorio: l'utente guardava le
      due cose insieme), un `prefill` chiude il turno e scrive il legame, poi
      si chiede. Stesse domande, stesso K, stessa iniezione.
    - contesto-pieno: tutte le note nel prompt. E' l'ancora: se nemmeno lei
      risponde, la scena era scritta male e il numero non si legge.

    Nessuno dei tre fa comporre una chiamata al modello: la differenza e' il
    LETTORE, come nei bracci della fase 11.
    """
    sys.path.insert(0, REPO + "/banco")
    import assoc as scena_mod
    from ddbb_memory import FiloMcp
    from righello import corretto_con_date

    fatti = scena_mod.fatti()
    print(f"[P13] {len(scena_mod.SCENE)} scene x 3 bracci, {len(fatti)} note",
          flush=True)

    def misura(braccio):
        esiti = []
        for numero, scena in enumerate(scena_mod.SCENE, 1):
            filo = FiloMcp(BINARIO, modo=MODO)
            try:
                for fatto in fatti:
                    filo.tool("remember", {"key": fatto["chiave"],
                                           "value": fatto["valore"]})
                if braccio == "contesto-pieno":
                    voci = [(f["chiave"], f["valore"]) for f in fatti]
                else:
                    if braccio == "associato":
                        filo.tool("open", {"key": scena["chiave_nominata"]})
                        filo.tool("open", {"key": scena["chiave_bersaglio"]})
                        # il prefill chiude il turno: qui si scrive il legame
                        filo.tool("prefill", {"trace": "guardo le due cose "
                                                       "insieme",
                                              "byte_max": 0})
                    risposta = json.loads(filo.tool(
                        "prefill", {"trace": scena["domanda"], "byte_max": 0}))
                    voci = [(str(v.get("key")), str(v.get("value", "")))
                            for v in (risposta.get("entries") or [])]
            finally:
                filo.chiudi()
            bersaglio_nel_pacco = any(c == scena["chiave_bersaglio"]
                                      for c, _ in voci)
            utente = ("Notes found for this question:\n%s\n\n%s"
                      % ("\n".join(_nota(c, v) for c, v in voci),
                         scena["domanda"]))
            testo = _chat(base_url, SISTEMA_ASSOC, utente)
            giusto = all(corretto_con_date(oro, testo) for oro in scena["oro"])
            esiti.append({"scena": numero, "domanda": scena["domanda"],
                          "oro": scena["oro"], "risposta": testo,
                          "giusto": bool(giusto),
                          "bersaglio_nel_pacco": bool(bersaglio_nel_pacco),
                          "voci": [c for c, _ in voci]})
            print("   %s %2d: pacco=%d bersaglio=%-3s %s"
                  % (braccio, numero, len(voci),
                     "si" if bersaglio_nel_pacco else "no",
                     "GIUSTO" if giusto else "sbagliato"), flush=True)
        return esiti

    risultato = {"modello": nome, "scene": len(scena_mod.SCENE),
                 "note": len(fatti), "descrizione": "P13 associazione",
                 "bracci": {}}
    for braccio in ("sintattico", "associato", "contesto-pieno"):
        esiti = misura(braccio)
        giusti = sum(1 for e in esiti if e["giusto"])
        recall = sum(1 for e in esiti if e["bersaglio_nel_pacco"])
        risultato["bracci"][braccio] = {
            "giusti": giusti, "su": len(esiti),
            "accuracy": round(100.0 * giusti / max(1, len(esiti)), 2),
            "bersaglio_nel_pacco": recall,
            "recall_pacco": round(100.0 * recall / max(1, len(esiti)), 2),
            "esiti": esiti}
    cartella = os.path.join(RISULTATI, nome)
    os.makedirs(cartella, exist_ok=True)
    percorso = os.path.join(cartella, "eval_assoc_%s.json" % nome)
    with open(percorso, "w", encoding="utf-8") as uscita:
        json.dump(risultato, uscita, ensure_ascii=False, indent=1)
    print("[P13] scritto %s" % percorso, flush=True)
    for braccio, voce in risultato["bracci"].items():
        print("   %-13s giusti=%d/%d (%.2f%%) bersaglio_nel_pacco=%d/%d"
              % (braccio, voce["giusti"], voce["su"], voce["accuracy"],
                 voce["bersaglio_nel_pacco"], voce["su"]), flush=True)
    return risultato


# --- cella 3: le corse (un vllm serve per modello, hermes parser) -----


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
         "--max-model-len", "8192",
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
        print("    -> risultati-fase12.zip aggiornato (scaricabile ORA)",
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
        "--tags", "fase11-kaggle-" + nome])
    print(f"    exit {r.returncode} in {time.time()-t0:.0f}s", flush=True)
    verdetto(t0)
    try:
        fase_assoc("http://127.0.0.1:8000/v1", nome)
    except Exception as errore:      # la feature nuova non uccide la fase
        print("    [P13] non misurata: %s" % errore, flush=True)
    serve.terminate()
    serve.wait()                               # la VRAM torna libera
    log.close()
    time.sleep(5)
    zip_aggiornato()
    print("    -> risultati-fase12.zip aggiornato (scaricabile ORA)", flush=True)

print(">>> corse finite e zip aggiornato: il riepilogo (cella 3) dice dove "
      "sono i file e quali numeri estrarre.")


# --- cella 3: il riepilogo (i cinque bracci, i numeri che decidono) --
def riepilogo():
    """I numeri che decidono: i cinque bracci, e il confronto col banco
    offline dei byte."""
    print("\n" + "=" * 72)
    print("IL RIEPILOGO: cinque bracci, 48 task ognuno")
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
    print("I NUMERI CHE DECIDONO — dentro QUESTA corsa")
    print("=" * 72)
    print("""Dal result JSON, per ogni braccio: accuracy, correct, total.
  1. bm25/fts5 vs ddbb-prefill . IL CONFRONTO PULITO: stesso protocollo (K
                                 note iniettate, nessun tool), lettore
                                 diverso. Se qui ddbb vince o pareggia, il
                                 divario della fase 10 era la tassa di
                                 function-calling, non il motore.
  1b. ddbb-prefill vs ddbb ..... quanto costa far comporre la chiamata al
                                 modello: la differenza fra i due bracci E'
                                 la tassa, misurata in punti di accuracy.
  1c. bm25/fts5 vs ddbb ........ il lettore classico contro la memoria dietro
                                 la porta: chi risolve di piu'?
  2. ddbb vs context-full ...... la memoria CHIAMATA contro il contesto pieno
                                 (il confronto di sempre, qui col catalogo
                                 small in inglese).
  3. bm25 vs fts5 .............. due implementazioni dello stesso rank: se
                                 divergono molto, il banco ha un problema.
  4. failed_requests ........... deve essere 0.

COME SI LEGGE
- bm25 o fts5 SOPRA ddbb: l'indice lessicale e' meglio, e la faccia deve dirlo;
  il vantaggio ddbb resta quello dei byte (45 contro 111 per task, misurato
  offline) e le funzioni che un indice non ha (TTL, WAL, un padrone solo,
  prefetch).
- ddbb SOPRA o pari: la memoria non e' solo piu' economica, e' anche piu'
  capace — ed e' la frase che il README puo' permettersi.
- In mezzo: si scrive il numero, e "dipende" col suo contesto.
I byte di questa corsa si leggono col solito strumento:
  python strumenti/bench/consumo.py <cartella-dei-result>""")
    print("\nA casa: scarica risultati-fase12.zip e mettilo in "
          "gbench-study/colab-risultati/fase11/, poi si contano i byte per "
          "task risolto e le coppie discordanti per domanda.")
    print("FINE: premi Save Version per congelare l'output per sempre.")


riepilogo()
