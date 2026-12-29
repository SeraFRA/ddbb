#!/usr/bin/env python3
"""prova-ponte.py: mcp_bridge vero, col gateway vero, contro il server vero.

Le prove del passo 2 di didattica/preregistrazione-ponte.md, coi loro numeri:

  T5   5 ponti partono insieme a lavagna spenta, 60 volte (10 aperture su
       ognuno di 6 db): 60 su 60 rispondono tutti e vedono le note di tutti
  T6   il gateway muore durante una richiesta, 30 volte: 30 errori dichiarati
       con l'id giusto, poi il ponte risponde di nuovo; 0 scritture ripetute.
       Se muore a riposo, 10 volte: nessun errore, la richiesta dopo riesce
  T7   il file-porta punta a un altro: un programma muto, uno che risponde
       altro, la lavagna di un altro db. Il ponte accende la sua entro 5
       secondi, e agli altri non arriva nessuna scrittura
  T9   le stesse 100 righe al server e al ponte: uscita identica, byte per byte
  T10  500 letture alternate fra server e ponte: p50 al massimo il doppio, p99
       al massimo 20 ms (da sola, dopo le altre)
  T13  il db e' in mano a un mcp_server: se non lo lascia, il ponte esce entro 7
       secondi con un messaggio; se lo lascia, il ponte si collega. A vita in
       corso risponde -32002 e poi riprende. Chiusa la chat che ha acceso la
       lavagna, le altre continuano con lo stesso gateway

  T14  claude-code e mistral-vibe insieme sulla stessa lavagna, 1.000 letture a
       testa mentre il gateway muore 4 volte: la nota in chiaro [M25] arriva
       sempre al primo e mai al secondo, e il testo e' quello giusto
       (didattica/preregistrazione-acapo.md)

Uso: python strumenti/prova-ponte.py [T5 T6 ...]
     DDBB_BRIDGE, DDBB_GATEWAY, DDBB_BIN = i tre programmi (default in radice)
     EXIT 1 se una prova e' rossa
"""
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
EXE = ".exe" if os.name == "nt" else ""


def programma(variabile, nome):
    return str(Path(os.environ.get(variabile) or
                    RADICE / (nome + EXE)).resolve())


PONTE = programma("DDBB_BRIDGE", "mcp_bridge")
SERVER = programma("DDBB_BIN", "mcp_server")
GATEWAY = programma("DDBB_GATEWAY", "mcp_gateway")
AMBIENTE = dict(os.environ, MOTORE_MCP_MODO="deterministic",
                DDBB_GATEWAY=GATEWAY)
LIMITE = 20                              # secondi: oltre, la prova e' rossa


def riga(verbo, i=1, **argomenti):
    return json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                       "params": {"name": verbo, "arguments": argomenti}})


class Filo:
    """Un programma MCP su stdio: il server o il ponte."""
    def __init__(self, *comando):
        self.p = subprocess.Popen(
            [str(c) for c in comando], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=AMBIENTE)

    def manda(self, testo):
        self.p.stdin.write(testo.encode() + b"\n")
        self.p.stdin.flush()

    def leggi(self):
        guardia = threading.Timer(LIMITE, self.p.kill)
        guardia.start()
        try:
            r = self.p.stdout.readline()
        finally:
            guardia.cancel()
        if not r:
            raise RuntimeError("nessuna risposta")
        return json.loads(r)

    def __call__(self, verbo, **argomenti):
        self.manda(riga(verbo, **argomenti))
        r = self.leggi()
        if "result" not in r:
            raise RuntimeError("errore dal filo: %s" % r)
        return json.loads(r["result"]["content"][0]["text"])

    def __enter__(self):
        return self

    def __exit__(self, *_):
        for f in (self.p.stdin, self.p.stdout):
            try:
                f.close()
            except OSError:
                pass
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()


def ponte(db, vuoto=1):
    return Filo(PONTE, "--exit-empty=%d" % vuoto, db, "1")


def pid_di(db):
    """Il pid del padrone, dal cartellino del lucchetto (byte 64) [I11]."""
    with open(str(db) + ".lock", "rb", buffering=0) as f:
        f.seek(64)
        # il pid finisce al newline: dopo puo' restare la coda di uno piu' lungo
        return int(f.read(16).split(b"\n")[0])


def segnale(pid, quale):
    """ferma = congela il processo; uccidi = lo termina senza saluti."""
    if os.name != "nt":
        os.kill(pid, signal.SIGSTOP if quale == "ferma" else signal.SIGKILL)
        return
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    h = ctypes.c_void_p(k.OpenProcess(0x0801, False, pid))
    if not h.value:
        raise OSError("OpenProcess su %d" % pid)
    if quale == "ferma":
        ctypes.WinDLL("ntdll").NtSuspendProcess(h)
    else:
        k.TerminateProcess(h, 1)
    k.CloseHandle(h)


def t5(d):
    def un_db(quale):
        db, buone = d / ("t5-%d.db" % quale), 0
        for giro in range(10):
            ponti = [ponte(db) for _ in range(5)]
            try:
                for i, p in enumerate(ponti):
                    p.manda(riga("put", key="g%d/%d" % (giro, i), value="v"))
                scritte = sum("result" in p.leggi() for p in ponti)
                viste = [len(p("range", **{"from": "g%d/" % giro,
                                           "to": "g%d/~" % giro,
                                           "k": 64})["matches"])
                         for p in ponti]
                buone += scritte == 5 and viste == [5] * 5
            except (RuntimeError, OSError):
                pass
            finally:
                for p in ponti:
                    p.__exit__()
            # meta' dei giri riparte mentre la lavagna si sta spegnendo
            time.sleep(2.2 if giro % 2 else 0.1)
        return buone
    with ThreadPoolExecutor(6) as e:
        buone = sum(e.map(un_db, range(6)))
    return buone == 60, "%d aperture buone su 60" % buone


def t6(d):
    def un_db(quale):
        db = d / ("t6-%d.db" % quale)
        dichiarati = tornati = ripetute = riposo = 0
        with ponte(db, 5) as p:
            p("put", key="base", value="v")
            for giro in range(6):
                pid = pid_di(db)
                segnale(pid, "ferma")
                p.manda(riga("put", 700 + giro, key="volo/%d" % giro,
                             value="v"))
                time.sleep(0.3)
                segnale(pid, "uccidi")
                r = p.leggi()
                dichiarati += (r.get("id") == 700 + giro and
                               r.get("error", {}).get("code") == -32001)
                tornati += (p("get", key="base") or {}).get("value") == "v"
                ripetute += p("get", key="volo/%d" % giro) is not None
            for giro in range(2):
                segnale(pid_di(db), "uccidi")
                time.sleep(0.3)
                riposo += p("put", key="riposo/%d" % giro,
                            value="v")["written"]
        return dichiarati, tornati, ripetute, riposo
    with ThreadPoolExecutor(5) as e:
        s = [sum(x) for x in zip(*e.map(un_db, range(5)))]
    return s == [30, 30, 0, 10], "dichiarati %d, tornati %d su 30; scritture " \
        "ripetute %d; a riposo %d su 10" % tuple(s)


def t7(d):
    ricevuti = []

    def estraneo(risposta):
        s = socket.create_server(("127.0.0.1", 0))

        def serve():
            while True:
                try:
                    c, _ = s.accept()
                    c.settimeout(3)
                    while True:
                        dato = c.recv(65536)
                        if not dato:
                            break
                        ricevuti.append(dato)
                        if risposta:
                            c.sendall(risposta)
                except socket.timeout:
                    continue
                except OSError:
                    return
        threading.Thread(target=serve, daemon=True).start()
        return s

    muto, altro = estraneo(None), estraneo(b'{"jsonrpc":"2.0","id":1,'
                                           b'"result":{}}\n')
    esiti = {}
    with ponte(d / "t7-altrui.db", 30) as vicino:
        vicino("put", key="sua", value="v")
        porta_vicina = Path(str(d / "t7-altrui.db") + ".porta").read_text()\
            .split()[0]
        porte = {"muto": muto.getsockname()[1], "altro": altro.getsockname()[1],
                 "vicino": porta_vicina, "morta": 9}

        def caso(nome):
            db = d / ("t7-%s.db" % nome)
            Path(str(db) + ".porta").write_text("%s\n%s\n" % (
                porte[nome], "0" * 32))
            t = time.monotonic()
            with ponte(db) as p:
                scritta = p("put", key="mia", value="v")["written"]
                dopo = time.monotonic() - t
                return scritta and p("audit")["live"] == 1 and dopo <= 5
        with ThreadPoolExecutor(4) as e:
            esiti = dict(zip(porte, e.map(caso, porte)))
        intatto = vicino("audit")["live"] == 1
    muto.close()
    altro.close()
    fuga = any(b"mia" in x for x in ricevuti)
    return all(esiti.values()) and intatto and not fuga, \
        "%s; scritture finite altrove: %s" % (
            ", ".join("%s %s" % (k, "ok" if v else "NO")
                      for k, v in esiti.items()), fuga or not intatto)


def t9(d):
    righe = [json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                         "params": {}}),
             '{"jsonrpc":"2.0","method":"notifications/initialized"}',
             '{"jsonrpc":"2.0","id":"testo","method":"ping"}',
             '{"jsonrpc":"2.0","id":1,"method":"tools/list"}',
             "non e' json", "", '{"jsonrpc":"2.0","id":2}', "[]", "7",
             '{"id":null,"method":"ping"}',
             '{"jsonrpc":"2.0","id":3,"method":"che/cosa"}',
             riga("inventato"), riga("get"), riga("get", key="assente")]
    for i in range(20):
        k = "nota/%s%02d" % ("\u03a9" if i % 3 else "", i)
        righe += [riga("put", 10 + i, key=k, value="\u00e0\"\\\n" * (i * i)),
                  riga("get", 50 + i, key=k),
                  riga("search", 90 + i, query="nota")]
    righe += [riga("put", key="grande", value="x" * 900000),
              riga("get", key="grande"), riga("delete", key="grande")]
    righe += [riga(v) for v in ("audit", "metrics", "prefetch_stat")]
    while len(righe) < 100:
        righe.append(riga("prefill", len(righe), trace="nota %d" % len(righe)))
    ingresso = "".join(r + "\n" for r in righe).encode()
    uscite = []
    for comando in ([SERVER, d / "t9-s.db", "1"],
                    [PONTE, "--exit-empty=1", d / "t9-p.db", "1"]):
        e = subprocess.run([str(c) for c in comando], input=ingresso,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           env=AMBIENTE, timeout=60)
        uscite.append((e.returncode, e.stdout))
    righe_u = [u.split(b"\n") for _, u in uscite]
    diverse = sum(a != b for a, b in zip(*righe_u)) + abs(
        len(righe_u[0]) - len(righe_u[1]))
    ok = len(righe) == 100 and uscite[0] == uscite[1] and len(righe_u[0]) > 90
    return ok, "%d righe mandate, %d tornate, %d diverse, exit %d e %d" % (
        len(righe), len(righe_u[0]) - 1, diverse, uscite[0][0], uscite[1][0])


def t10(d):
    tempi = ([], [])
    with Filo(SERVER, d / "t10-s.db", "1") as s, ponte(d / "t10-p.db") as p:
        for x in (s, p):
            x("put", key="a", value="v" * 1800)
            for _ in range(20):
                x("get", key="a")
        for _ in range(500):
            for x, t in zip((s, p), tempi):
                q = time.perf_counter()
                x("get", key="a")
                t.append((time.perf_counter() - q) * 1000)
    (s50, s99), (p50, p99) = ((sorted(t)[250], sorted(t)[495]) for t in tempi)
    return p50 <= 2 * s50 and p99 <= 20, "p50 %.2f ms contro %.2f (%.2f " \
        "volte), p99 %.2f contro %.2f" % (p50, s50, p50 / s50, p99, s99)


def t13(d):
    def ostinato():
        db = d / "t13-a.db"
        with Filo(SERVER, db, "1") as s:
            s("put", key="a", value="v")
            t = time.monotonic()
            e = subprocess.run([PONTE, str(db), "1"], input=b"", env=AMBIENTE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=LIMITE)
            return e.returncode == 1 and b"[I11]" in e.stderr and \
                not e.stdout and time.monotonic() - t <= 7

    def gentile():
        db = d / "t13-b.db"
        with Filo(SERVER, db, "1") as s:
            s("put", key="a", value="v")
            p = ponte(db)
            time.sleep(1.5)
        with p:
            return p("get", key="a")["value"] == "v"

    def a_vita():
        db = d / "t13-c.db"
        with ponte(db) as p:
            p("put", key="a", value="v")
            segnale(pid_di(db), "uccidi")
            time.sleep(0.3)
            with Filo(SERVER, db, "1") as s:
                s("get", key="a")
                p.manda(riga("put", 9, key="b", value="v"))
                r = p.leggi()
            return r["id"] == 9 and r["error"]["code"] == -32002 and \
                p("get", key="b") is None and p("get", key="a") is not None

    def eredita():
        db = d / "t13-d.db"
        with ponte(db) as primo:
            primo("put", key="a", value="v")
            pid = pid_di(db)
            secondo = ponte(db)
            secondo("get", key="a")
        with secondo:
            time.sleep(2.5)
            return secondo("get", key="a") is not None and pid_di(db) == pid

    casi = (ostinato, gentile, a_vita, eredita)
    with ThreadPoolExecutor(4) as e:
        esiti = [f.result() for f in [e.submit(c) for c in casi]]
    return all(esiti), ", ".join("%s %s" % (c.__name__, "ok" if x else "NO")
                                 for c, x in zip(casi, esiti))


def t14(d):
    db, valore = d / "t14.db", "latte\nuova\n"
    chiaro = "\nvalue as plain text:\n" + valore
    pronti = threading.Barrier(3)

    def cliente(nome, attesi):
        giuste = 0
        with ponte(db, 5) as p:
            p.manda(json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"clientInfo": {"name": nome, "version": "1"}}}))
            p.leggi()
            p("put", key="lista", value=valore)
            for i in range(1000):
                if i % 200 == 199:        # qui il gateway muore, a riposo
                    pronti.wait(LIMITE)
                    pronti.wait(LIMITE)
                p.manda(riga("get", i, key="lista"))
                r = p.leggi()
                testi = [b["text"] for b in r["result"]["content"]]
                giuste += (r["id"] == i and testi[1:] == attesi and
                           json.loads(testi[0])["value"] == valore)
        return giuste

    with ThreadPoolExecutor(2) as e:
        claude = e.submit(cliente, "claude-code", [chiaro])
        vibe = e.submit(cliente, "mistral-vibe", [])
        padroni = set()
        for _ in range(5):
            pronti.wait(LIMITE)
            padroni.add(pid_di(db))
            if len(padroni) < 5:
                segnale(pid_di(db), "uccidi")
                time.sleep(0.3)
            pronti.wait(LIMITE)
        s = claude.result(), vibe.result(), len(padroni) - 1
    return s == (1000, 1000, 4), "claude-code %d, mistral-vibe %d su 1000; " \
        "ripartenze %d" % s


def main(argv):
    prove = {"T5": t5, "T6": t6, "T7": t7, "T9": t9, "T13": t13,
             "T14": t14, "T10": t10}
    if any(a not in prove for a in argv):
        print(__doc__)
        return 2
    scelte = argv or list(prove)
    rosse = 0

    def corri(nome, d):
        try:
            return prove[nome](Path(d))
        except Exception as err:          # una prova che cade e' rossa
            return False, "%s: %s" % (type(err).__name__, err)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        with ThreadPoolExecutor(5) as e:
            attese = {n: e.submit(corri, n, d) for n in scelte if n != "T10"}
            esiti = {n: a.result() for n, a in attese.items()}
        if "T10" in scelte:
            time.sleep(3)                 # le lavagne delle altre si spengono
            esiti["T10"] = corri("T10", d)
    for nome, (ok, che) in esiti.items():
        rosse += not ok
        print("  [%s] %-3s %s" % ("OK" if ok else "ROSSO", nome, che))
    print("ROSSO: %d" % rosse if rosse else "VERDE")
    return 1 if rosse else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
