"""prova_fumo.py -- the test of the Python package against the REAL server.

It is not a demo: every line is a gate with the threshold written next to it,
and if one of them falls the process exits non-zero (the house rule: printing
is not blocking).

    cd python && python prova_fumo.py

The binary is looked up the way the package does it (DDBB_BIN, PATH, cache),
with a handy fallback for whoever works in the repo: the `mcp_server` compiled
one level above. In deterministic mode the verbs are `put`/`get`/`peek`; in
small mode `remember`/`open`, which are the verb names there (the error that
teaches names the twin, and gate [3] proves it in both directions).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# the package next to this file, without installing it
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ddbb import Cliente, ErroreTool                    # noqa: E402
from ddbb.binario import ErroreBinario, trova_binario    # noqa: E402

errori = 0


def gate(nome: str, condizione: bool, dettaglio: str = "") -> None:
    global errori
    if condizione:
        print(f"  [ok] {nome}")
    else:
        print(f"  [BROKEN] {nome} {dettaglio}")
        errori += 1


def binario_di_casa() -> str:
    """In the repo the compiled binary sits one level up, on Windows a .exe."""
    radice = Path(__file__).resolve().parent.parent
    for nome in ("mcp_server.exe", "mcp_server"):
        candidato = radice / nome
        if candidato.is_file():
            return str(candidato)
    raise SystemExit("no binary: compile with `make mcp_server`, or set "
                     "DDBB_BIN")


def gate_cache_su_macos() -> None:
    """[0] the cache is consulted on EVERY platform that has an attachment.

    The bug of 6-12: `trova_binario` asked for the attachment name only on
    windows and linux, so on macOS the cache was never looked at --
    `python -m ddbb download` downloaded, and the next command said the binary
    was not there. Here a Mac with a temporary cache is faked: if the cache is
    not consulted, the gate closes the process.
    """
    import tempfile

    from ddbb import binario as b

    sistema_vero, cache_vera, which_vero = b._sistema, b._cache, b.shutil.which
    bin_vero = os.environ.pop("DDBB_BIN", None)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            nome = "mcp_server-9.9.9-macos-arm64"
            finto = Path(tmp) / nome
            finto.write_bytes(b"finto")
            b._sistema = lambda: ("macos", "arm64")      # type: ignore[assignment]
            b._cache = lambda: Path(tmp)                 # type: ignore[assignment]
            b.shutil.which = lambda _: None              # type: ignore[assignment]
            try:
                trovato = b.trova_binario("9.9.9")
            except ErroreBinario:
                trovato = ""
            gate("the cache is consulted on macOS too",
                 Path(trovato or "/non") == finto, f"(found: {trovato!r})")
    finally:
        b._sistema, b._cache, b.shutil.which = sistema_vero, cache_vera, which_vero
        if bin_vero is not None:
            os.environ["DDBB_BIN"] = bin_vero


def main() -> int:
    print("[0] the binary cache, on every platform with an attachment")
    gate_cache_su_macos()

    # `setdefault` valuta l'argomento SEMPRE: anche con DDBB_BIN impostato
    # pretendeva un binario in radice al repo, e su un albero appena pulito
    # usciva "no binary" pur avendo il percorso in mano. Un gate che ignora
    # quello che gli dai non sta misurando quello che credi.
    if "DDBB_BIN" not in os.environ:
        os.environ["DDBB_BIN"] = binario_di_casa()
    try:
        print(f"binary: {trova_binario()}")
    except ErroreBinario as e:
        print(f"binary: {e}")
        return 1

    print("[1] the deterministic mode is the house one")
    with Cliente() as c:
        gate("initialize declares 'deterministic'",
             c.modo == "deterministic", f"(it says {c.modo})")
        verbi = c.catalogo()
        gate("tools/list lists 16 verbs", len(verbi) == 16, f"({len(verbi)})")
        gate("judge is not served in deterministic mode",
             "judge" not in verbi)

    print("[2] the verbs of the full profile: put, search, peek")
    with Cliente() as c:
        scritto = c.tool("put", key="nota/tastiera-meccanica",
                         value="60 euro")
        gate("put writes", scritto.get("written") in (True, None)
             and "error" not in scritto, str(scritto))
        # [I8] the sentinel of 0 only holds if the server does not live there:
        # the shell starts at tick 1, so a put is born above zero and
        # expires 0 stays "forever" without ambiguity (found by the encoding
        # card: before, born 0 and expires 0 on the same number)
        carta = c.tool("encoding", key="nota/tastiera-meccanica")
        gate("the server starts at tick 1: born and tick above the sentinel",
             carta.get("state") == "alive" and carta.get("born", 0) >= 1
             and carta.get("tick", 0) >= 1, str(carta))
        gate("ttl 0 means forever: expires 0 and born not zero",
             carta.get("expires") == 0 and carta.get("ttl") == 0, str(carta))
        c.tool("put", key="nota/tastiera-memb", value="25 euro")
        trovate = c.tool("search", query="tastiera")
        gate("in deterministic mode search returns a LIST (the usual shape)",
             isinstance(trovate, list), str(type(trovate)))
        gate("search finds 2 entries", len(trovate) == 2, f"({len(trovate)})")
        gate("the shortest one comes first (order of [M16])",
             trovate and trovate[0]["key"] == "nota/tastiera-memb",
             str(trovate[:1]))
        gate("the confidence is declared and lower than 1.0",
             trovate and 0.0 < trovate[0]["confidence"] < 1.0,
             str(trovate[:1]))
        anteprima = c.tool("peek", key="nota/tastiera-meccanica", byte_max=2)
        gate("peek cuts and declares it",
             anteprima.get("truncated") is True and
             anteprima.get("total_bytes") == 7, str(anteprima))
        intero = c.tool("get", key="nota/tastiera-meccanica")
        # the contract of get is {key, value, confidence}: truncated and
        # total_bytes belong to peek/describe/open, not to get. The gate says
        # THIS, not what would be convenient
        gate("get returns the value with confidence 1.0 and no truncated",
             intero.get("value") == "60 euro" and
             intero.get("confidence") == 1.0 and
             "truncated" not in intero, str(intero))
        mancante = c.tool("get", key="non/esiste")
        gate("missing key -> null, not an error", mancante is None,
             str(mancante))

    print("[3] the server's errors are explanations, notified in both "
          "directions")
    with Cliente() as c:
        for verbo, gemello in (("remember", "put"), ("open", "get")):
            try:
                c.tool(verbo, key="nota/x", value="1")
                gate(f"{verbo} is excluded in deterministic mode", False,
                     "(it did not break)")
            except ErroreTool as e:
                gate(f"in deterministic mode {verbo} points at {gemello}",
                     gemello in e.messaggio, e.messaggio)
        try:
            c.tool("search", query="tastiera", mode="trained")
            gate("mode=trained on a deterministic db teaches", False,
                 "(it did not break)")
        except ErroreTool as e:
            gate("the error names the right mode",
                 "deterministic" in e.messaggio and
                 "trained" in e.messaggio, e.messaggio)

    print("[4] the small mode: three verbs, and its names")
    with Cliente(modo="small") as c:
        verbi = c.catalogo()
        gate("initialize declares 'small'", c.modo == "small", c.modo)
        gate("tools/list lists 3 verbs", len(verbi) == 3, f"({len(verbi)})")
        gate("the three are search, open, remember",
             sorted(verbi) == ["open", "remember", "search"], str(verbi))
        c.tool("remember", key="nota/tastiera-meccanica", value="60 euro")
        # [S9]: in small mode the budget is NOT a knob of the client -- the
        # layer decides it, with a fixed cap of 128 bytes. Sending it is an
        # error that teaches, and the bench demands it: it was the missing
        # gate.
        try:
            c.tool("open", key="nota/tastiera-meccanica", byte_max=2)
            gate("in small mode byte_max is refused", False, "(no error)")
        except ErroreTool as e:
            gate("in small mode byte_max is refused and teaches why",
                 "byte_max" in e.messaggio and "128" in e.messaggio,
                 e.messaggio)
        lungo = "x" * 300
        c.tool("remember", key="nota/lunga", value=lungo)
        anteprima = c.tool("open", key="nota/lunga")
        gate("open cuts at the layer cap (128 bytes) and declares it",
             anteprima.get("truncated") is True and
             anteprima.get("total_bytes") == 300 and
             len(anteprima.get("value", "")) == 128, str(anteprima))
        intero = c.tool("open", key="nota/tastiera-meccanica")
        gate("open on a short value returns it whole and not truncated",
             intero.get("truncated") is False and
             intero.get("value") == "60 euro", str(intero))

    print("[5] the trained mode: the answer declares the mode")
    with Cliente(modo="trained") as c:
        gate("initialize declares 'trained'", c.modo == "trained",
             c.modo)
        c.tool("put", key="nota/tastiera-meccanica", value="60 euro")
        c.tool("put", key="nota/tastiera-memb", value="25 euro")
        risposta = c.tool("search", query="tastiera")
        gate("the answer is the object shape",
             isinstance(risposta, dict) and "matches" in risposta,
             str(type(risposta)))
        gate("it declares mode and db_mode",
             risposta.get("mode") == "trained" and
             risposta.get("db_mode") == "trained", str(risposta.keys()))
        gate("the index is there (determinism by artefact [S4])",
             isinstance(risposta.get("index"), str), str(risposta))
        giudizio = c.tool("judge", key="nota/tastiera-meccanica",
                          useful=True, query="tastiera")
        gate("judge is served and returns the index",
             isinstance(giudizio.get("index"), str), str(giudizio))
        dopo = c.tool("search", query="tastiera")
        gate("after the judgement the index has changed",
             dopo.get("index") != risposta.get("index"),
             f"{risposta.get('index')} -> {dopo.get('index')}")

    print("[6] the card of a key and the repl: the product from the terminal")
    with tempfile.TemporaryDirectory() as cartella:
        db = str(Path(cartella) / "repl.db")
        ambiente = dict(os.environ)
        ambiente["DDBB_BIN"] = trova_binario()
        ambiente["PYTHONPATH"] = str(Path(__file__).resolve().parent)

        def ddbb(*argomenti: str, stdin: str = "") -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, "-m", "ddbb", *argomenti],
                input=stdin, capture_output=True, text=True,
                encoding="utf-8", env=ambiente, cwd=cartella, timeout=60)

        # (a) the identity card: the real bytes, not a description
        scrittura = ddbb("--db", db, "call", "put",
                         "key=nota/carta", "value=0123456789")
        gate("the write from the command line succeeds",
             scrittura.returncode == 0 and '"written"' in scrittura.stdout,
             scrittura.stderr.strip())
        carta = ddbb("--db", db, "key", "nota/carta")
        testo = carta.stdout
        gate("`key` draws the card (state, byte, arena)",
             carta.returncode == 0 and "state" in testo
             and "byte" in testo and "arena" in testo, testo[:120])
        gate("the bytes are the real ones: 44 = 24 + 10 + 10",
             "44 = header 24 + key 10 + value 10" in testo, testo[:200])

        # (b) the type is decided by the CATALOG: `value=42` stays the string
        # "42" because the schema says string (before, it became the number 42
        # and the server refused it: a CLIENT defect)
        rip = ddbb("--db", db, "repl", stdin="\n".join([
            "put key=nota/num value=42",
            "get key=nota/num",
            "\\q",
        ]) + "\n")
        gate("the repl starts, runs and exits with 0", rip.returncode == 0,
             rip.stderr.strip()[:200])
        gate("`value=42` is the STRING \"42\" (types from the catalog)",
             '"value": "42"' in rip.stdout, rip.stdout[:200])

        # (c) the prompt catalog comes from the server, and it shows
        verbi = ddbb("--db", db, "repl", stdin="\\verbi\n\\q\n")
        gate("`\\verbi` lists the real catalog with the types",
             "mode: deterministic" in verbi.stdout
             and "put (key, value, ttl)" in verbi.stdout,
             verbi.stdout[:200])

        # (d) the error that teaches is printed WHOLE in the repl
        errore = ddbb("--db", db, "repl", stdin="sbagliato\n\\q\n")
        gate("in the repl the server's error arrives whole",
             errore.returncode == 0 and "unknown tool" in errore.stdout,
             errore.stdout[:200])

        # (e) and it does not touch the disk by mistake: there is one db only
        # (e) what the repl writes is in the db, not only in memory
        letto = ddbb("--db", db, "call", "get", "key=nota/num")
        gate("the repl wrote into the db named by --db",
             letto.returncode == 0 and '"42"' in letto.stdout,
             letto.stdout[:200])

        # (f) `serve` honours its options on BOTH sides of the command: it used
        # to ignore whatever followed it, and the documented MCP configuration
        # ran in RAM and lost every note when it stopped (26-12)
        def nota(chiave: str) -> str:
            return "".join(json.dumps(r) + "\n" for r in (
                {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "remember",
                            "arguments": {"key": chiave, "value": "v"}}}))

        for quale, nome, argomenti in (
                ("after", "s1.db", ("serve", "--db", "s1.db", "--mode", "small")),
                ("before", "s2.db", ("--db", "s2.db", "--mode", "small", "serve")),
                ("0.1 name", "s3.db",
                 ("serve", "--db", "s3.db", "--modo", "small"))):
            servito = ddbb(*argomenti, stdin=nota("nota/servita"))
            gate(f"serve takes --mode ({quale})",
                 '"mode":"small"' in servito.stdout, servito.stdout[:200])
            riletta = ddbb("--db", nome, "call", "get", "key=nota/servita")
            gate(f"serve takes --db: the note is on disk ({quale})",
                 '"value": "v"' in riletta.stdout, riletta.stdout[:200])
        for sbagliati in (("serve", "--banana"), ("serve", "s4.db"),
                          ("serve", "--mode", "banana")):
            rifiuto = ddbb(*sbagliati, stdin=nota("nota/servita"))
            gate(f"`{' '.join(sbagliati)}` is refused, not ignored",
                 rifiuto.returncode == 2 and not rifiuto.stdout
                 and sbagliati[-1] in rifiuto.stderr,
                 (rifiuto.stdout + rifiuto.stderr)[:200])

    print("[7] the doctor: a diagnosis with the threshold next to it")
    with tempfile.TemporaryDirectory() as cartella:
        db = str(Path(cartella) / "doc.db")
        ambiente = dict(os.environ)
        ambiente["DDBB_BIN"] = trova_binario()
        ambiente["PYTHONPATH"] = str(Path(__file__).resolve().parent)

        def ddbb(*argomenti: str, stdin: str = "") -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, "-m", "ddbb", *argomenti],
                input=stdin, capture_output=True, text=True,
                encoding="utf-8", env=ambiente, cwd=cartella, timeout=60)

        # (a) the hook that bit us: full WAL and a snapshot never written
        ddbb("--db", db, "call", "put", "key=nota/doc", "value=ciao")
        prima_salva = ddbb("--db", db, "doctor")
        gate("the doctor sees the empty snapshot with the full WAL",
             prima_salva.returncode == 1
             and "empty snapshot" in prima_salva.stdout,
             prima_salva.stdout[:200])
        gate("and it gives the remedy, not only the fault",
             "`save`" in prima_salva.stdout, prima_salva.stdout[:200])

        # (b) after the save the fault disappears and the exit goes back to 0
        ddbb("--db", db, "call", "save")
        dopo_salva = ddbb("--db", db, "doctor")
        gate("after `save` the fault is gone",
             "empty snapshot" not in dopo_salva.stdout,
             dopo_salva.stdout[:200])
        gate("exit 0 when there are no faults", dopo_salva.returncode == 0,
             dopo_salva.stdout[-120:])

        # (c) the service verbs are TRIED: they are not in tools/list [M18]
        gate("the doctor tries `encoding` instead of looking for it in the "
             "catalog",
             "service verbs" in dopo_salva.stdout
             and "encoding" in dopo_salva.stdout, dopo_salva.stdout[:300])

        # (d) a file that is not a db is a fault, not a maybe
        rotto = Path(cartella) / "rotto.db"
        rotto.write_bytes(b"XXXX")
        esito = ddbb("--db", str(rotto), "doctor")
        gate("a file with the wrong magic is a fault",
             esito.returncode == 1 and "PDB1" in esito.stdout,
             esito.stdout[:200])
        gate("and the doctor does not open a db it cannot read",
             "I do not open a db that cannot be read" in esito.stdout,
             esito.stdout[:300])

    if errori:
        print(f"\nFAILED: {errori} broken gates")
        return 1
    print("\nALL GATES GREEN: the package speaks the wire like the bench.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
