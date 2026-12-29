#!/usr/bin/env python3
"""osserva-ripartenze.py: la fase 1 di didattica/preregistrazione-recenti.md.

Quando Claude Code riparte con la finestra vuota (inizio di una conversazione o
compattazione), la nota che apre e' l'ultima scritta? Si guarda e basta: niente
cambia nel motore, e l'hook del prefetch in questo periodo e' muto.

  --inizio     una volta sola: fotografa la memoria e segna l'ora da cui si conta
  --raccogli   mette da parte le ripartenze nuove; dice SOLO quante sono
  --leggi      i risultati: rifiuta prima di 40 ripartenze (o del 31-1-2027)
  --prova      il gate: trascrizioni finte dal risultato noto, EXIT 1 se sbaglia

Le regole, fissate prima dei dati:
- messaggio = testo scritto dalla persona o portato dal coordinatore; gli avvisi
  automatici, i riassunti e i messaggi arrivati a turno aperto non contano;
- una ripartenza finisce al messaggio successivo o alla compattazione
  successiva. Se fra la compattazione e il messaggio l'agente non ha fatto
  niente, quel messaggio e' il suo primo e la ripartenza continua;
- se la conversazione tace da 24 ore, la ripartenza e' finita;
- dove il connettore ddbb non c'era, non si conta (e si dice quante);
- «aperta» = `get` o `open` riuscita su una nota viva a inizio ripartenza;
- contano le prime 40 con almeno 20 note vive, in ordine di tempo.

Le copie locali (.osservazione/, gitignored) contengono messaggi e nomi veri e
non escono dal PC: qui si stampano solo conteggi. Si raccoglie spesso perche'
Claude Code cancella le trascrizioni vecchie.

Uso: python strumenti/osserva-ripartenze.py --raccogli
     DDBB_BIN = il server (default ./mcp_server), MEMORIA = il db
     (default memoria-claude.db)
"""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from math import comb
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
RADICE = Path(__file__).resolve().parent.parent
CASA = RADICE / ".osservazione"
QUANTE, VIVE, TETTO, INVOLUCRO = 40, 20, 3000, 100
SCADENZA = date(2027, 1, 31)
VERBO = re.compile(r"mcp__ddbb__(\w+)$")


# --- il server vero, su copie ------------------------------------------------

def chiedi(chiamate, db=None):
    """Le risposte del server a una lista di (verbo, argomenti)."""
    binario = os.environ.get("DDBB_BIN") or str(
        RADICE / ("mcp_server.exe" if os.name == "nt" else "mcp_server"))
    righe = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}]
    righe += [{"jsonrpc": "2.0", "id": i, "method": "tools/call",
               "params": {"name": v, "arguments": a}}
              for i, (v, a) in enumerate(chiamate, 1)]
    esce = subprocess.run(
        [binario] + ([str(db)] if db else []), check=True, timeout=60,
        input="".join(json.dumps(r) + "\n" for r in righe).encode(),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env=dict(os.environ, MOTORE_MCP_MODO="deterministic")).stdout
    per_id = {r.get("id"): r for r in map(json.loads, esce.splitlines())}
    return [json.loads(per_id[i]["result"]["content"][0]["text"])
            for i in range(1, len(chiamate) + 1)]


def memoria_vera():
    """{chiave: byte del valore}, letti da una COPIA del db."""
    db = Path(os.environ.get("MEMORIA", RADICE / "memoria-claude.db"))
    with tempfile.TemporaryDirectory() as d:
        for coda in ("", ".wal"):
            if Path(str(db) + coda).exists():
                shutil.copy(str(db) + coda, Path(d) / ("copia.db" + coda))
        note, da = {}, ""
        while True:
            r = chiedi([("range", {"from": da, "to": "\U0010ffff" * 4,
                                   "k": 64})], Path(d) / "copia.db")[0]
            nuove = [v for v in r["matches"] if v["key"] not in note]
            note.update((v["key"], len(v["value"].encode())) for v in nuove)
            if not nuove:
                if not note:
                    raise SystemExit("memoria vuota: db sbagliato?")
                return note
            da = nuove[-1]["key"]


def compila(cartella):
    """per-nome.c, col prefetch.c di questo albero."""
    fuori = Path(cartella) / "per-nome.exe"
    subprocess.run([os.environ.get("CC") or shutil.which("gcc") or "cc",
                    "-std=c11", "-D_POSIX_C_SOURCE=200809L", "-O2", "-Wall",
                    "-Wextra", "-Wpedantic", "-Werror", "-I", str(RADICE), "-o", str(fuori)]
                   + [str(RADICE / f) for f in (
                       "strumenti/per-nome.c", "prefetch.c", "json.c",
                       "motore.c")] + ["-lm"], check=True)
    return fuori


def fino_a_4(programma, chiavi, messaggio):
    """Le note per nome senza [P12]: il cammino largo, quello di V3."""
    riga = " ".join(messaggio.split()).encode()[:8000].decode(errors="ignore")
    esce = subprocess.run([str(programma)], check=True, input="".join(
        x + "\n" for x in [riga] + chiavi).encode(), stdout=subprocess.PIPE)
    return esce.stdout.decode().splitlines()


def per_nome(chiavi, messaggio):
    """Le note che `prefill` serve oggi a Claude Code, con [P12]."""
    return [v["key"] for v in chiedi(
        [("put", {"key": k, "value": "x"}) for k in chiavi]
        + [("prefill", {"trace": messaggio})])[-1]["entries"]]


# --- le trascrizioni ---------------------------------------------------------

def testo(c):
    return c if isinstance(c, str) else "".join(
        p.get("text", "") for p in c or []
        if isinstance(p, dict) and p.get("type") == "text")


def voci(file):
    with open(file, encoding="utf-8") as f:
        for riga in f:
            try:
                yield json.loads(riga)
            except ValueError:
                pass                     # l'ultima riga puo' essere a meta'


def chiamate(file):
    """(ora, verbo, argomenti, risposta) di ogni chiamata a ddbb conclusa."""
    aperte = {}
    for d in voci(file):
        if d.get("type") not in ("user", "assistant"):
            continue                     # le copie grezze delle richieste
        c = (d.get("message") or {}).get("content")
        for p in c if isinstance(c, list) else []:
            if not isinstance(p, dict):
                continue
            m = VERBO.match(p.get("name", ""))
            if p.get("type") == "tool_use" and m:
                aperte[p["id"]] = (d["timestamp"], m[1], p.get("input") or {})
            elif p.get("type") == "tool_result" and \
                    p.get("tool_use_id") in aperte:
                t, v, a = aperte.pop(p["tool_use_id"])
                # il primo blocco: il secondo e' la nota in chiaro [M25]
                b = p.get("content")
                try:
                    r = json.loads(testo(b if isinstance(b, str)
                                         else (b or [])[:1]))
                except ValueError:
                    r = None
                yield t, v, a, r


def scritture(cartella):
    """Ogni put e delete riuscita, sottoagenti compresi: chiave -> storia."""
    s = {}
    for f in cartella.rglob("*.jsonl"):
        for t, v, a, r in chiamate(f):
            if v == "put" and isinstance(r, dict) and r.get("written"):
                s[(t, a["key"])] = len(a["value"].encode())
            elif v == "delete" and isinstance(r, dict) and r.get("deleted"):
                s[(t, a["key"])] = None
    return [[t, k, n] for (t, k), n in sorted(s.items())]


def vive(foto, storia, quando):
    """[[chiave, byte], ...] dall'ultima scritta; le mai viste, in fondo."""
    note = {k: foto["note"][k] for k in sorted(foto["note"], reverse=True)}
    for t, k, n in storia:
        if t >= quando:
            break
        if t < foto["ora"]:              # la foto sa gia' che cosa e' vivo
            if n is not None and k in note:
                note[k] = note.pop(k)
            continue
        note.pop(k, None)
        if n is not None:
            note[k] = n
    return [[k, n] for k, n in reversed(note.items())]


def ripartenze(file, adesso):
    """Le finestre vuote FINITE di una conversazione."""
    ora, w, primo, ultimo, ddbb, fuori = "", None, True, "", False, []

    def chiudi():
        if w and w["messaggio"]:
            fuori.append(w)

    for d in voci(file):
        if d.get("isSidechain"):
            continue
        ora = d.get("timestamp") or ora
        a = d.get("attachment") or {}
        if a.get("type") == "deferred_tools_delta":
            if "mcp__ddbb__get" in a.get("removedNames", []):
                ddbb = False
            if "mcp__ddbb__get" in a.get("addedNames", []):
                ddbb = True
        if d.get("subtype") == "compact_boundary":
            chiudi()
            w, primo = dict(id=d["uuid"], ora=ora, messaggio=ultimo,
                            tipo="compattazione", mosso=False, ddbb=False), False
        elif d.get("type") == "user" and not d.get("isMeta") and \
                not d.get("isCompactSummary"):
            t = testo((d.get("message") or {}).get("content")).strip()
            if t and not t.startswith("<task-notification"):
                if w and not w["mosso"]:
                    w["messaggio"] = t   # il primo messaggio della finestra
                else:
                    chiudi()
                    w = None
                    if primo:
                        w = dict(id=d["uuid"], ora=ora, messaggio=t,
                                 tipo="inizio", mosso=False, ddbb=False)
                primo, ultimo = False, t
        elif d.get("type") == "assistant" and w:
            w["mosso"] = True
        if w:
            w["ddbb"] = w["ddbb"] or ddbb
            w["fine"] = ora
    if w and adesso - datetime.fromisoformat(
            ora.replace("Z", "+00:00")) > timedelta(hours=24):
        chiudi()
    return fuori


def raccogli(cartella, casa, adesso):
    foto = json.loads((casa / "foto.json").read_text(encoding="utf-8"))
    dove = casa / "raccolta.json"
    r = (json.loads(dove.read_text(encoding="utf-8")) if dove.exists()
         else {"storia": [], "finestre": {}})
    storia = {(t, k): n for t, k, n in r["storia"] + scritture(cartella)}
    r["storia"] = [[t, k, n] for (t, k), n in sorted(storia.items())]
    for f in sorted(cartella.glob("*.jsonl")):
        letture = [(t, a.get("key")) for t, v, a, x in chiamate(f)
                   if v in ("get", "open") and isinstance(x, dict)
                   and x.get("value") is not None]
        for w in ripartenze(f, adesso):
            if w["ora"] < foto["ora"] or w["id"] in r["finestre"]:
                continue
            w["note"] = vive(foto, r["storia"], w["ora"])
            nomi = {k for k, _ in w["note"]}
            w["aperte"] = sorted({k for t, k in letture
                                  if w["ora"] <= t <= w["fine"]} & nomi)
            r["finestre"][w["id"]] = w
    nuovo = dove.with_suffix(".nuovo")
    nuovo.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    os.replace(nuovo, dove)
    return foto, r


def buone(r):
    f = sorted(r["finestre"].values(), key=lambda w: w["ora"])
    return [w for w in f if w["ddbb"] and len(w["note"]) >= VIVE]


# --- i numeri ----------------------------------------------------------------

def almeno(x, p):
    """P(successi >= x) quando ogni finestra ha la sua probabilita'."""
    d = [1.0]
    for q in p:
        d = [(d[i] if i < len(d) else 0) * (1 - q)
             + (d[i - 1] * q if i else 0) for i in range(len(d) + 1)]
    return sum(d[x:])


def misura(finestre, nome):
    n = len(finestre)
    ap = [set(w["aperte"]) for w in finestre]
    sorte = [len(a) / len(w["note"]) for a, w in zip(ap, finestre)]
    dado = random.Random(28)
    tiri = sum(dado.choice(w["note"])[0] in a
               for a, w in zip(ap, finestre) for _ in range(200)) / 200
    ultima = [w["note"][0][0] in a for a, w in zip(ap, finestre)]
    nuova = [u and w["note"][0][0] not in nome(w)
             for u, w in zip(ultima, finestre)]
    byte = [w["note"][0][1] + INVOLUCRO for w in finestre]
    evitate = sum(u and b <= TETTO for u, b in zip(ultima, byte))
    return {"n": n, "aprono": sum(map(bool, ap)), "caso": sum(sorte),
            "tiri": tiri, "ultima": sum(ultima),
            "p": almeno(sum(ultima), sorte), "nuova": sum(nuova),
            "kb": sum(min(b, TETTO) for b in byte) / 1000,
            "evitate": evitate}


def verdetti(m):
    n = m["n"]
    return {"V1": 4 * m["aprono"] >= n,
            "V2": 5 * m["ultima"] >= n and m["ultima"] >= 3 * m["caso"]
            and m["p"] < 0.01,
            "V3": 10 * m["nuova"] >= n,
            "V4": m["evitate"] > 0 and m["kb"] / m["evitate"] <= 12}


def leggi(foto, r):
    f = buone(r)
    if len(f) < QUANTE and date.today() <= SCADENZA:
        print("non ancora: %d ripartenze su %d" % (len(f), QUANTE))
        return 2
    vere = set(memoria_vera())
    mie = {k for k, _ in vive(foto, r["storia"], "9")}
    uguali = len(vere & mie) / max(1, len(vere | mie))
    f = f[:QUANTE]
    with tempfile.TemporaryDirectory() as d:
        programma = compila(d)
        m = misura(f, lambda w: fino_a_4(
            programma, [k for k, _ in w["note"]], w["messaggio"]))
        m["nuova_su_prefill"] = misura(f, lambda w: per_nome(
            [k for k, _ in w["note"]], w["messaggio"]))["nuova"]
    c = {"C1": m["n"] >= QUANTE, "C2": uguali >= 0.95,
         "C3": abs(m["tiri"] - m["caso"]) <= 0.02 * m["n"]}
    print("ripartenze %d, memoria ricostruita %.1f%%, a sorte %.2f calcolate "
          "e %.2f tirate" % (m["n"], 100 * uguali, m["caso"], m["tiri"]))
    for k, v in c.items():
        print("  [%s] %s" % ("OK" if v else "ROSSO", k))
    if not c["C2"] or not c["C3"]:
        print("CONTROLLI ROSSI: i risultati non si leggono")
        return 1
    print(json.dumps({k: round(v, 4) for k, v in m.items()}))
    if not c["C1"]:
        print("poche ripartenze: solo conteggi, nessun verdetto")
        return 1
    for k, v in verdetti(m).items():
        print("  [%s] %s" % ("VERDE" if v else "ROSSO", k))
    return 0


# --- il gate -----------------------------------------------------------------

def prova():
    errori = []

    def deve(nome, ok):
        print("  [%s] %s" % ("OK" if ok else "ROSSO", nome))
        if not ok:
            errori.append(nome)

    n = [0]

    def riga(**k):
        n[0] += 1
        return dict(k, uuid="u%d" % n[0],
                    timestamp="2027-01-01T00:%02d:%02d.000Z" % divmod(n[0], 60))

    def dice(t, **k):
        return [riga(type="user", message={"content": t}, **k)]

    def usa(verbo, a, r):
        i = "t%d" % n[0]
        return [riga(type="assistant", message={"content": [
            {"type": "tool_use", "id": i, "name": "mcp__ddbb__" + verbo,
             "input": a}]}), riga(type="user", message={"content": [
                 {"type": "tool_result", "tool_use_id": i, "content": [
                     {"type": "text", "text": json.dumps(r)}]}]})]

    def ddbb(k):
        return [riga(type="attachment", attachment={
            "type": "deferred_tools_delta", k: ["mcp__ddbb__get"]})]

    def compatta():
        return [riga(type="system", subtype="compact_boundary")] + dice(
            "riassunto", isCompactSummary=True)

    def apre(k):
        return usa("get", {"key": k}, {"value": "v", "confidence": 1.0})

    foto = {"ora": "2027-01-01T00:00:00.000Z",
            "note": {"nota/n%02d" % i: 50 for i in range(20)}}
    righe = (
        [{"type": "api-request-blob", "message": {"content": [
            {"type": "tool_use", "id": "x", "name": "mcp__ddbb__get"}]}}]
        + ddbb("addedNames") + dice("primo messaggio")               # 1: inizio
        + usa("put", {"key": "lavoro/a", "value": "à" * 10},
              {"written": True, "ttl": 0})
        + apre("lavoro/a")                      # nata dopo: non e' un'apertura
        + dice("<task-notification>x") + apre("nota/n03")
        + dice("secondo messaggio") + apre("nota/n04")      # fuori finestra
        + compatta() + dice("terzo messaggio")              # 2: fermo, continua
        + apre("lavoro/a") + usa("get", {"key": "nota/n05"}, None)
        + usa("delete", {"key": "nota/n00"}, {"deleted": True})
        + compatta() + apre("nota/n07")                     # 3: a meta' turno
        + dice("quarto messaggio")
        + ddbb("removedNames") + compatta() + dice("quinto messaggio")
        + dice("fermo") + usa("audit", {}, {}) + dice("sesto messaggio"))
    with tempfile.TemporaryDirectory() as d:
        casa, tr = Path(d) / "casa", Path(d) / "tr"
        casa.mkdir()
        tr.mkdir()
        (casa / "foto.json").write_text(json.dumps(foto), encoding="utf-8")
        (tr / "s.jsonl").write_text(
            "".join(json.dumps(x) + "\n" for x in righe), encoding="utf-8")
        presto = datetime(2027, 1, 1, 1, tzinfo=timezone.utc)
        raccogli(tr, casa, presto)
        (tr / "s.jsonl").unlink()        # la trascrizione sparisce, i casi no
        _, r = raccogli(tr, casa, presto)
    w = sorted(r["finestre"].values(), key=lambda x: x["ora"])
    deve("quattro ripartenze, tre col connettore",
         len(w) == 4 and len(buone(r)) == 3)
    deve("inizio: solo la nota che esisteva, anche dopo un avviso",
         w[0]["aperte"] == ["nota/n03"] and w[0]["tipo"] == "inizio")
    deve("compattazione a riposo: vale il messaggio dopo",
         w[1]["messaggio"] == "terzo messaggio"
         and w[1]["aperte"] == ["lavoro/a"])
    deve("compattazione a meta' turno: vale il messaggio prima",
         w[2]["messaggio"] == "terzo messaggio"
         and w[2]["aperte"] == ["nota/n07"])
    deve("l'ultima scritta e' in testa, coi suoi byte",
         w[1]["note"][0] == ["lavoro/a", 20])
    deve("la cancellata non c'e' piu'",
         len(w[1]["note"]) == 21 and len(w[2]["note"]) == 20)
    m = misura(w[:3], lambda x: [])
    deve("i conti: 3 aprono, 1 e' l'ultima scritta, 1 evitata",
         (m["aprono"], m["ultima"], m["nuova"], m["evitate"]) == (3, 1, 1, 1))
    deve("il caso esatto: 1/20 + 1/21 + 1/20",
         abs(m["caso"] - (2 / 20 + 1 / 21)) < 1e-12)
    deve("la coda: uguale alla binomiale",
         abs(almeno(3, [0.1] * 40) - sum(
             comb(40, i) * .1 ** i * .9 ** (40 - i)
             for i in range(3, 41))) < 1e-12)
    base = {"n": 40, "aprono": 10, "caso": 2.0, "ultima": 8, "p": 0.001,
            "nuova": 4, "kb": 96.0, "evitate": 8}
    deve("le soglie, sul filo: verdi", all(verdetti(base).values()))
    for k, v, quale in (("aprono", 9, "V1"), ("ultima", 7, "V2"),
                        ("caso", 2.7, "V2"), ("p", 0.01, "V2"),
                        ("nuova", 3, "V3"), ("kb", 96.1, "V4"),
                        ("evitate", 0, "V4")):
        deve("un passo sotto: %s rossa per %s" % (quale, k),
             [x for x, ok in verdetti(dict(base, **{k: v})).items()
              if not ok] == [quale])
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "molte.db"
        tante = {"k/%03d" % i: "\u00e0" * i for i in range(1, 151)}
        chiedi([("put", {"key": k, "value": v}) for k, v in tante.items()]
               + [("save", {})], db)
        os.environ["MEMORIA"] = str(db)
        deve("la memoria vera si legge tutta, oltre le 64 per volta",
             memoria_vera() == {k: 2 * len(v) for k, v in tante.items()})
    nomi = ["lavoro/fatture", "nota/gatto", "nota/bicicletta"]
    deve("il prefetch vero trova la nota per nome",
         per_nome(nomi, "dove sono le fatture?")[:1] == ["lavoro/fatture"])
    with tempfile.TemporaryDirectory() as d:
        programma = compila(d)
        deve("il cammino largo ne trova due dove prefill tace",
             sorted(fino_a_4(programma, ["nota/gatto", "nota/cane", "z/x"],
                             "gatto cane")) == ["nota/cane", "nota/gatto"]
             and per_nome(["nota/gatto", "nota/cane", "z/x"],
                          "gatto cane") == [])
    print("ROSSO: %d" % len(errori) if errori else "VERDE")
    return 1 if errori else 0


def main(argv):
    if argv == ["--prova"]:
        return prova()
    if argv == ["--inizio"]:
        if (CASA / "foto.json").exists():
            print("gia' iniziata", file=sys.stderr)
            return 1
        CASA.mkdir(exist_ok=True)
        ora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        note = memoria_vera()
        (CASA / "foto.json").write_text(json.dumps(
            {"ora": ora, "note": note}, ensure_ascii=False), encoding="utf-8")
        print("si conta da %s, note vive %d" % (ora, len(note)))
        return 0
    if argv not in (["--raccogli"], ["--leggi"]):
        print(__doc__)
        return 1
    cartella = (Path.home() / ".claude" / "projects"
                / re.sub(r"[^A-Za-z0-9]", "-", str(RADICE)))
    foto, r = raccogli(cartella, CASA, datetime.now(timezone.utc))
    if argv == ["--leggi"]:
        return leggi(foto, r)
    print("ripartenze raccolte %d, senza connettore %d, buone %d su %d" % (
        len(r["finestre"]),
        sum(not w["ddbb"] for w in r["finestre"].values()),
        len(buone(r)), QUANTE))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
