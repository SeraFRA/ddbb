#!/usr/bin/env python3
"""prova-lavagna.py: il gateway vero, con piu' clienti insieme.

Le prove dei passi 1 e 3 di didattica/preregistrazione-ponte.md, coi loro numeri:

  T1   4 clienti scrivono 250 note a testa INSIEME, il gateway viene ucciso
       senza `save` e riaperto: 1000 ritrovate su 1000, coi valori giusti
  T2   A e B leggono note diverse, 20 turni alternati: 0 note legate;
       due lette dallo stesso cliente: almeno 1
  T3   una POST HTTP con dentro una `put`, intera e spezzata: 0 note scritte
  T4   due clienti leggono la stessa lista INSIEME e poi la riscrivono, 200
       volte: 400 aggiunte su 400, chi arriva secondo e' rifiutato e unisce.
       Undici casi uno a uno (creata in due, letta a meta', cancellata...). Un
       cliente solo, 3000 richieste a caso: 0 rifiuti
  T8   --exit-empty: vivo finche' c'e' un cliente, poi si spegne da solo entro
       10 secondi oltre il tempo chiesto, esce con 0 e toglie il file-porta
  T11  in modo trained, A cerca e B apre: la ricerca di A non riceve il voto

Le prove girano insieme, ognuna sul suo db in una cartella temporanea.

Uso: python strumenti/prova-lavagna.py [--lunga]
     --lunga     T8 col tempo vero, 60 secondi, invece di 2
     DDBB_GW     il gateway (default ./mcp_gateway); EXIT 1 se una e' rossa
"""
import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
GW = str(Path(os.environ.get("DDBB_GW") or RADICE / (
    "mcp_gateway.exe" if os.name == "nt" else "mcp_gateway")).resolve())


class Lavagna:
    def __init__(self, db, *opzioni, modo="deterministic"):
        self.db = db
        self.p = subprocess.Popen(
            [GW, *opzioni, str(db), "1"], stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=dict(os.environ,
                                                MOTORE_MCP_MODO=modo))
        riga = self.p.stdout.readline().decode()
        if not riga.startswith("gateway: 127.0.0.1:"):
            raise RuntimeError("il gateway non parte: %r" % riga)
        self.porta = int(riga.split(":")[2].split()[0])

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.p.poll() is None:
            self.p.kill()
        self.p.wait()
        self.p.stdout.close()


class Cliente:
    def __init__(self, porta):
        self.s = socket.create_connection(("127.0.0.1", porta), 20)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.f = self.s.makefile("rb")

    def __call__(self, verbo, **argomenti):
        self.s.sendall((json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": verbo, "arguments": argomenti}}) + "\n")
            .encode())
        r = json.loads(self.f.readline())
        return json.loads(r["result"]["content"][0]["text"])

    def chiudi(self):
        self.f.close()
        self.s.close()


def t1(d, _):
    db, quante = d / "t1.db", 250
    with Lavagna(db) as g:
        insieme = threading.Barrier(4)

        def scrive(chi):
            c = Cliente(g.porta)
            insieme.wait()
            return sum(c("put", key="c%d/%03d" % (chi, i),
                         value="v%d-%d" % (chi, i))["written"]
                       for i in range(quante))
        with ThreadPoolExecutor(4) as e:
            scritte = sum(e.map(scrive, range(4)))
        g.p.kill()
        g.p.wait()
    with Lavagna(db) as g:
        c = Cliente(g.porta)
        giuste = sum((c("get", key="c%d/%03d" % (k, i)) or {}).get("value")
                     == "v%d-%d" % (k, i)
                     for k in range(4) for i in range(quante))
    return scritte == giuste == 1000, "%d scritte, %d ritrovate" % (
        scritte, giuste)


def t2(d, _):
    with Lavagna(d / "t2.db") as g:
        a, b = Cliente(g.porta), Cliente(g.porta)
        for i in range(20):
            a("put", key="casa/%02d" % i, value="v")
            a("put", key="ufficio/%02d" % i, value="v")
        for i in range(20):
            a("get", key="casa/%02d" % i)
            b("get", key="ufficio/%02d" % i)
            (a if i % 2 else b)("prefill", trace="niente")
            (b if i % 2 else a)("prefill", trace="niente")
        fra = a("audit")["assoc"]
        a("get", key="casa/01")
        a("get", key="casa/02")
        a("prefill", trace="niente")
        dentro = a("audit")["assoc"]
    return fra == 0 and dentro >= 1, "note legate fra clienti %d, nello stesso %d" % (
        fra, dentro)


def t3(d, _):
    with Lavagna(d / "t3.db") as g:
        a = Cliente(g.porta)
        chiuse = 0
        for quale in ("intera", "spezzata"):
            corpo = json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "put", "arguments": {
                    "key": "http/" + quale, "value": "v"}}}) + "\n"
            testa = ("POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: "
                     "text/plain\r\nContent-Length: %d\r\n\r\n" % len(corpo))
            s = socket.create_connection(("127.0.0.1", g.porta), 5)
            try:
                if quale == "intera":
                    s.sendall((testa + corpo).encode())
                else:
                    s.sendall(testa.encode())
                    time.sleep(0.3)
                    s.sendall(corpo.encode())
                chiuse += s.recv(4096) == b""
            except ConnectionError:
                chiuse += 1
            s.close()
        scritte = a("audit")["live"]
        # chi ha gia' parlato bene riceve l'errore e resta: [M1] non cambia
        a.s.sendall(b"non e' json\n")
        resta = "error" in json.loads(a.f.readline()) and \
            a("audit")["coherent"]
    return scritte == 0 and chiuse == 2 and resta, \
        "%d note scritte, %d porte chiuse su 2" % (scritte, chiuse)


RIFIUTO = -32003

# i verbi che portano il valore intero: leggere con uno qualsiasi e' leggere
# (`open` c'e' solo nel modo small: ha il suo caso)
LETTURE = {
    "get": lambda c, k: c("get", key=k)["value"],
    "peek": lambda c, k: c("peek", key=k, byte_max=4096)["value"],
    "describe": lambda c, k: c("describe", key=k)["value"],
    "range": lambda c, k: c("range", **{"from": k, "to": k})
    ["matches"][0]["value"],
    "ask": lambda c, k: next(x["value"] for x in c("ask", query=k)
                             if x["key"] == k)}


def rifiutata(r, valore):
    return r.get("code") == RIFIUTO and r.get("value") == valore


def t4_lista(porta):
    """200 giri: tutti e due leggono, POI tutti e due scrivono."""
    Cliente(porta)("put", key="lista", value="")
    insieme, rifiuti, verbi = threading.Barrier(2, timeout=30), [], \
        list(LETTURE.values())

    def agente(nome):
        c = Cliente(porta)
        for i in range(200):
            testo = verbi[i % len(verbi)](c, "lista")
            insieme.wait()
            for _ in range(9):
                r = c("put", key="lista", value=testo + "%s%d " % (nome, i))
                if r.get("written"):
                    break
                if r.get("code") != RIFIUTO:
                    raise RuntimeError(r)
                rifiuti.append(nome)
                testo = r["value"]            # unisce: il nuovo piu' il suo
            else:
                raise RuntimeError("rifiutata anche dopo aver unito")
            insieme.wait()

    with ThreadPoolExecutor(2) as e:
        for f in [e.submit(agente, n) for n in "ab"]:
            f.result()
    voci = Cliente(porta)("get", key="lista")["value"].split()
    return len(set(voci)) if len(voci) == len(set(voci)) else -1, len(rifiuti)


def t4_casi(d):
    db, no = d / "t4-casi.db", []

    def caso(nome, ok):
        if not ok:
            no.append(nome)

    with Lavagna(db) as g:
        a, b = Cliente(g.porta), Cliente(g.porta)

        def prepara(k):
            a("put", key=k, value="prima versione")
            a("get", key=k)
            b("get", key=k)
            a("put", key=k, value="seconda versione")

        a("get", key="creata"), b("get", key="creata")
        a("put", key="creata", value="di A")
        caso("creata in due", rifiutata(b("put", key="creata", value="di B"),
                                        "di A"))
        prepara("meta")
        b("describe", key="meta", byte_max=3)
        b("peek", key="meta", byte_max=3)
        b("range", **{"from": "meta", "to": "meta", "byte_max": 90})
        caso("letta a meta'", rifiutata(b("put", key="meta", value="x"),
                                        "seconda versione"))
        prepara("del")
        caso("cancellata", rifiutata(b("delete", key="del"),
                                     "seconda versione") and
             b("delete", key="del").get("deleted") is True)
        prepara("uguale")
        caso("stesso testo", b("put", key="uguale", value="seconda versione")
             .get("written") is True)
        prepara("sparita")
        a("delete", key="sparita")
        caso("sparita", b("put", key="sparita", value="x")
             .get("written") is True)
        a("put", key="mai-letta", value="v")
        caso("mai letta", b("put", key="mai-letta", value="x")
             .get("written") is True)
        caso("dopo aver scritto", a("put", key="mai-letta", value="y")
             .get("code") == RIFIUTO)
        a("put", key="riletta", value="uno")
        c = Cliente(g.porta)              # nuovo: 512 posti liberi
        c("get", key="riletta")
        for i in range(511):              # la tabella delle viste si riempie
            c("get", key="altra/%d" % i)
        c("get", key="riletta")
        c("get", key="altra/ancora")      # e una se ne deve andare
        a("put", key="riletta", value="due")
        caso("tabella piena", rifiutata(c("put", key="riletta", value="x"),
                                        "due"))
        for k in ("calda", "calda"):
            a("put", key=k, value="v")
        prima = a("encoding", key="calda")["touches"]
        a("put", key="calda", value="w")      # il controllo non e' un uso
        caso("il calore", a("encoding", key="calda")["touches"] == prima + 1)
        prepara("disco")
        b("put", key="disco", value="non deve restare")
    with Lavagna(db) as g:
        caso("sul disco", Cliente(g.porta)("get", key="disco")["value"] ==
             "seconda versione")
    with Lavagna(d / "t4-small.db", modo="small") as g:
        a, b = Cliente(g.porta), Cliente(g.porta)
        a("remember", key="nota", value="uno"), b("open", key="nota")
        a("remember", key="nota", value="due")
        caso("modo small", rifiutata(b("remember", key="nota", value="x"),
                                     "due"))
    return no


def t4_solo(d):
    """Un cliente solo non viene mai rifiutato, qualunque cosa faccia."""
    q, rifiuti, scritte, ora = random.Random(4), 0, 0, 1
    with Lavagna(d / "t4-solo.db") as g:
        c = Cliente(g.porta)
        for _ in range(3000):
            k = "n/%d" % q.randrange(40)
            che = q.random()
            if che < 0.45:
                r = c("put", key=k, value="v%d" % q.randrange(9999),
                      ttl=q.choice((0, 0, 3)))
                scritte += "written" in r
            elif che < 0.55:
                r = c("delete", key=k)
            elif che < 0.6:
                ora += 1
                r = c("advance", now=ora)
            else:
                verbo = q.choice(("get", "range", "peek", "describe"))
                r = c(verbo, **({"from": k, "to": k} if verbo == "range"
                                else {"key": k}))
            rifiuti += isinstance(r, dict) and r.get("code") == RIFIUTO
    return rifiuti, scritte


def t4(d, _):
    with Lavagna(d / "t4.db") as g:
        voci, rifiuti = t4_lista(g.porta)
    no = t4_casi(d)
    solo, scritte = t4_solo(d)
    return voci == 400 and rifiuti >= 200 and not no and solo == 0 and \
        scritte > 1000, "aggiunte %d su 400, rifiuti %d; casi rossi: %s; da " \
        "solo %d rifiuti su %d scritture" % (
            voci, rifiuti, ", ".join(no) or "nessuno", solo, scritte)


def t8(d, lunga):
    db, attesa = d / "t8.db", 60 if lunga else 2
    porta = Path(str(db) + ".porta")
    opzione = "--exit-empty" + ("" if lunga else "=%d" % attesa)
    with Lavagna(d / "t8-acceso.db") as sempre, Lavagna(db, opzione) as g:
        c = Cliente(g.porta)
        c("put", key="a", value="v")
        time.sleep(attesa + 3)
        occupato = g.p.poll() is None and porta.exists()
        c.chiudi()
        inizio = time.monotonic()
        try:
            uscita = g.p.wait(attesa + 10)
        except subprocess.TimeoutExpired:
            uscita = None
        dopo = time.monotonic() - inizio
        resto = sempre.p.poll() is None
    tolto = not porta.exists()
    with Lavagna(db) as g:
        nota = Cliente(g.porta)("get", key="a")
    ok = occupato and uscita == 0 and dopo >= attesa and tolto and \
        resto and nota and nota["value"] == "v"
    return ok, "col cliente vivo %s, spento dopo %.1f s (chiesti %d), exit %s" \
        % (occupato, dopo, attesa, uscita)


def t11(d, _):
    with Lavagna(d / "t11.db", modo="trained") as g:
        a, b, c = (Cliente(g.porta) for _ in range(3))
        a("put", key="casa/gatto", value="v")

        def indice():
            return c("search", query="zzz", mode="trained")["index"]
        prima = indice()
        a("search", query="gatto")
        b("get", key="casa/gatto")
        altrui = indice() != prima
        a("get", key="casa/gatto")
        suo = indice() != prima
    return not altrui and suo, "voto se apre B: %s, se apre A: %s" % (
        altrui, suo)


def main(argv):
    if argv not in ([], ["--lunga"]):
        print(__doc__)
        return 2
    prove = {"T1": t1, "T2": t2, "T3": t3, "T4": t4, "T8": t8,
             "T11": t11}
    rosse = 0
    with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(6) as e:
        attese = {n: e.submit(f, Path(d), bool(argv))
                  for n, f in prove.items()}
        for nome, a in attese.items():
            try:
                ok, che = a.result()
            except Exception as err:      # una prova che cade e' rossa
                ok, che = False, "%s: %s" % (type(err).__name__, err)
            rosse += not ok
            print("  [%s] %-3s %s" % ("OK" if ok else "ROSSO", nome, che))
    print("ROSSO: %d" % rosse if rosse else "VERDE")
    return 1 if rosse else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
