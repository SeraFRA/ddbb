"""prova_fumo.py — la prova del pacchetto Python contro il server VERO.

Non e' una demo: ogni riga e' un gate con la soglia scritta accanto, e se
una salta il processo esce diverso da zero (la regola di casa: stampare
non e' bloccare).

    cd python && python prova_fumo.py

Il binario si cerca come fa il pacchetto (DDBB_BIN, PATH, cache), con un
fallback comodo per chi lavora nel repo: il `mcp_server` compilato un
piano sopra. In deterministico si usano `put`/`get`/`sbircia`; in small
`ricorda`/`apri`, che li' sono i nomi dei verbi (l'errore che insegna
dice il gemello, e il gate [3] lo prova nelle due direzioni).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# il pacchetto accanto a questo file, senza installarlo
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ddbb import Cliente, ErroreTool                    # noqa: E402
from ddbb.binario import ErroreBinario, trova_binario    # noqa: E402

errori = 0


def gate(nome: str, condizione: bool, dettaglio: str = "") -> None:
    global errori
    if condizione:
        print(f"  [ok] {nome}")
    else:
        print(f"  [ROTTO] {nome} {dettaglio}")
        errori += 1


def binario_di_casa() -> str:
    """Nel repo il binario compilato sta un piano sopra, su Windows .exe."""
    radice = Path(__file__).resolve().parent.parent
    for nome in ("mcp_server.exe", "mcp_server"):
        candidato = radice / nome
        if candidato.is_file():
            return str(candidato)
    raise SystemExit("nessun binario: compila con `make mcp_server`, oppure "
                     "metti DDBB_BIN")


def gate_cache_su_macos() -> None:
    """[0] la cache si consulta su OGNI piattaforma che ha un allegato.

    Il bug del 6-12: `trova_binario` chiedeva il nome dell'allegato solo su
    windows e linux, quindi su macOS la cache non veniva mai guardata —
    `python -m ddbb scarica` scaricava, e il comando dopo diceva che il
    binario non c'era. Qui si finge un Mac con una cache temporanea: se la
    cache non viene consultata, il gate chiude il processo.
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
            gate("la cache si consulta anche su macOS",
                 Path(trovato or "/non") == finto, f"(trovato: {trovato!r})")
    finally:
        b._sistema, b._cache, b.shutil.which = sistema_vero, cache_vera, which_vero
        if bin_vero is not None:
            os.environ["DDBB_BIN"] = bin_vero


def main() -> int:
    print("[0] la cache del binario, su tutte le piattaforme con un allegato")
    gate_cache_su_macos()

    os.environ.setdefault("DDBB_BIN", binario_di_casa())
    try:
        print(f"binario: {trova_binario()}")
    except ErroreBinario as e:
        print(f"binario: {e}")
        return 1

    print("[1] il modo deterministico e' quello di casa")
    with Cliente() as c:
        gate("initialize dichiara 'deterministico'",
             c.modo == "deterministico", f"(dice {c.modo})")
        verbi = c.catalogo()
        gate("tools/list elenca 14 verbi", len(verbi) == 14, f"({len(verbi)})")
        gate("giudica non e' servito in deterministico",
             "giudica" not in verbi)

    print("[2] i verbi del profilo pieno: put, cerca, sbircia")
    with Cliente() as c:
        scritto = c.tool("put", chiave="nota/tastiera-meccanica",
                         valore="60 euro")
        gate("put scrive", scritto.get("scritto") in (True, None)
             and "errore" not in scritto, str(scritto))
        # [I8] la sentinella dello 0 vale solo se il server non ci abita:
        # il guscio parte a tick 1, quindi una put nasce sopra lo zero e
        # scadenza 0 resta "per sempre" senza ambiguita' (trovato dalla
        # carta di come_vive: prima nato 0 e scadenza 0 sullo stesso numero)
        carta = c.tool("come_vive", chiave="nota/tastiera-meccanica")
        gate("il server parte a tick 1: nato e tick sopra la sentinella",
             carta.get("stato") == "viva" and carta.get("nato", 0) >= 1
             and carta.get("tick", 0) >= 1, str(carta))
        gate("ttl 0 vuol dire per sempre: scadenza 0 e nato non-zero",
             carta.get("scadenza") == 0 and carta.get("ttl") == 0, str(carta))
        c.tool("put", chiave="nota/tastiera-memb", valore="25 euro")
        trovate = c.tool("cerca", query="tastiera")
        gate("in deterministico cerca torna una LISTA (forma di sempre)",
             isinstance(trovate, list), str(type(trovate)))
        gate("cerca trova 2 voci", len(trovate) == 2, f"({len(trovate)})")
        gate("la piu' corta e' in testa (ordine di [M16])",
             trovate and trovate[0]["chiave"] == "nota/tastiera-memb",
             str(trovate[:1]))
        gate("la confidenza e' dichiarata e minore di 1.0",
             trovate and 0.0 < trovate[0]["confidenza"] < 1.0,
             str(trovate[:1]))
        anteprima = c.tool("sbircia", chiave="nota/tastiera-meccanica",
                           byte_max=2)
        gate("sbircia taglia e lo dichiara",
             anteprima.get("troncato") is True and
             anteprima.get("byte_totali") == 7, str(anteprima))
        intero = c.tool("get", chiave="nota/tastiera-meccanica")
        # il contratto di get e' {chiave, valore, confidenza}: il troncato
        # e byte_totali sono di sbircia/tutto_di/apri, non di get. Il gate
        # dice QUESTO, non quello che sarebbe comodo
        gate("get torna il valore con la confidenza 1.0 e nessun troncato",
             intero.get("valore") == "60 euro" and
             intero.get("confidenza") == 1.0 and
             "troncato" not in intero, str(intero))
        mancante = c.tool("get", chiave="non/esiste")
        gate("chiave assente -> null, non un errore", mancante is None,
             str(mancante))

    print("[3] gli errori del server sono spiegazioni, notificate in due "
          "direzioni")
    with Cliente() as c:
        for verbo, gemello in (("ricorda", "put"), ("apri", "get")):
            try:
                c.tool(verbo, chiave="nota/x", valore="1")
                gate(f"{verbo} escluso in deterministico", False,
                     "(non ha rotto)")
            except ErroreTool as e:
                gate(f"in deterministico {verbo} rimanda a {gemello}",
                     gemello in e.messaggio, e.messaggio)
        try:
            c.tool("cerca", query="tastiera", modo="addestrata")
            gate("modo=addestrata su db deterministico insegna", False,
                 "(non ha rotto)")
        except ErroreTool as e:
            gate("l'errore nomina il modo giusto",
                 "deterministico" in e.messaggio and
                 "addestrata" in e.messaggio, e.messaggio)

    print("[4] il modo small: tre verbi, e i suoi nomi")
    with Cliente(modo="small") as c:
        verbi = c.catalogo()
        gate("initialize dichiara 'small'", c.modo == "small", c.modo)
        gate("tools/list elenca 3 verbi", len(verbi) == 3, f"({len(verbi)})")
        gate("i tre sono cerca, apri, ricorda",
             sorted(verbi) == ["apri", "cerca", "ricorda"], str(verbi))
        c.tool("ricorda", chiave="nota/tastiera-meccanica", valore="60 euro")
        # [S9]: in small il budget NON e' una manopola del client — lo decide
        # il layer, con un tetto fisso di 128 byte. Mandarlo e' un errore che
        # insegna, e il banco lo pretende: era il gate che mancava.
        try:
            c.tool("apri", chiave="nota/tastiera-meccanica", byte_max=2)
            gate("in small byte_max e' rifiutato", False, "(non ha rotto)")
        except ErroreTool as e:
            gate("in small byte_max e' rifiutato e insegna il perche'",
                 "byte_max" in e.messaggio and "128" in e.messaggio,
                 e.messaggio)
        lungo = "x" * 300
        c.tool("ricorda", chiave="nota/lunga", valore=lungo)
        anteprima = c.tool("apri", chiave="nota/lunga")
        gate("apri taglia al tetto del layer (128 byte) e lo dichiara",
             anteprima.get("troncato") is True and
             anteprima.get("byte_totali") == 300 and
             len(anteprima.get("valore", "")) == 128, str(anteprima))
        intero = c.tool("apri", chiave="nota/tastiera-meccanica")
        gate("apri un valore corto lo torna tutto e non troncato",
             intero.get("troncato") is False and
             intero.get("valore") == "60 euro", str(intero))

    print("[5] il modo addestrata: la risposta dichiara il modo")
    with Cliente(modo="addestrata") as c:
        gate("initialize dichiara 'addestrata'", c.modo == "addestrata",
             c.modo)
        c.tool("put", chiave="nota/tastiera-meccanica", valore="60 euro")
        c.tool("put", chiave="nota/tastiera-memb", valore="25 euro")
        risposta = c.tool("cerca", query="tastiera")
        gate("la risposta e' la forma a oggetto",
             isinstance(risposta, dict) and "trovate" in risposta,
             str(type(risposta)))
        gate("dichiara modo e modo_db",
             risposta.get("modo") == "addestrata" and
             risposta.get("modo_db") == "addestrata", str(risposta.keys()))
        gate("l'indice c'e' (determinismo per artefatto [S4])",
             isinstance(risposta.get("indice"), str), str(risposta))
        giudizio = c.tool("giudica", chiave="nota/tastiera-meccanica",
                          utile=True, query="tastiera")
        gate("giudica e' servito e ritorna l'indice",
             isinstance(giudizio.get("indice"), str), str(giudizio))
        dopo = c.tool("cerca", query="tastiera")
        gate("dopo il giudizio l'indice e' cambiato",
             dopo.get("indice") != risposta.get("indice"),
             f"{risposta.get('indice')} -> {dopo.get('indice')}")

    print("[6] la carta di una chiave e il repl: il prodotto dal terminale")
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

        # (a) la carta d'identita': i byte veri, non una descrizione
        scrittura = ddbb("--db", db, "call", "put",
                         "chiave=nota/carta", "valore=0123456789")
        gate("la scrittura da riga di comando riesce",
             scrittura.returncode == 0 and '"scritto"' in scrittura.stdout,
             scrittura.stderr.strip())
        carta = ddbb("--db", db, "key", "nota/carta")
        testo = carta.stdout
        gate("`key` disegna la carta (stato, byte, arena)",
             carta.returncode == 0 and "stato" in testo
             and "byte" in testo and "arena" in testo, testo[:120])
        gate("i byte sono quelli veri: 44 = 24 + 10 + 10",
             "44 = header 24 + chiave 10 + valore 10" in testo, testo[:200])

        # (b) il tipo lo decide il CATALOGO: `valore=42` resta la stringa
        # "42" perche' lo schema dice stringa (prima diventava il numero 42
        # e il server lo rifiutava: un difetto del CLIENT)
        rip = ddbb("--db", db, "repl", stdin="\n".join([
            "put chiave=nota/num valore=42",
            "get chiave=nota/num",
            "\\q",
        ]) + "\n")
        gate("il repl parte, esegue e esce con 0", rip.returncode == 0,
             rip.stderr.strip()[:200])
        gate("`valore=42` e' la STRINGA \"42\" (tipi dal catalogo)",
             '"valore": "42"' in rip.stdout, rip.stdout[:200])

        # (c) il catalogo del prompt viene dal server, e si vede
        verbi = ddbb("--db", db, "repl", stdin="\\verbi\n\\q\n")
        gate("`\\verbi` elenca il catalogo vero coi tipi",
             "modo: deterministico" in verbi.stdout
             and "put (chiave, valore, ttl)" in verbi.stdout,
             verbi.stdout[:200])

        # (d) l'errore che insegna si stampa INTERO nel repl
        errore = ddbb("--db", db, "repl", stdin="sbagliato\n\\q\n")
        gate("nel repl l'errore del server arriva intero",
             errore.returncode == 0 and "tool sconosciuto" in errore.stdout,
             errore.stdout[:200])

        # (e) e non tocca il disco per sbaglio: il db e' uno solo
        # (e) quel che il repl scrive e' nel db, non solo in memoria
        letto = ddbb("--db", db, "call", "get", "chiave=nota/num")
        gate("il repl ha scritto nel db indicato da --db",
             letto.returncode == 0 and '"42"' in letto.stdout,
             letto.stdout[:200])

    print("[7] il dottore: diagnosi con la soglia scritta accanto")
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

        # (a) l'hook che ci ha morso: WAL pieno e snapshot mai scritto
        ddbb("--db", db, "call", "put", "chiave=nota/doc", "valore=ciao")
        prima_salva = ddbb("--db", db, "doctor")
        gate("il dottore vede lo snapshot vuoto col WAL pieno",
             prima_salva.returncode == 1 and "snapshot vuoto" in prima_salva.stdout,
             prima_salva.stdout[:200])
        gate("e dice il rimedio, non solo il guasto",
             "`salva`" in prima_salva.stdout, prima_salva.stdout[:200])

        # (b) dopo il salva il guasto sparisce e l'exit torna 0
        ddbb("--db", db, "call", "salva")
        dopo_salva = ddbb("--db", db, "doctor")
        gate("dopo `salva` non c'e' piu' il guasto",
             "snapshot vuoto" not in dopo_salva.stdout,
             dopo_salva.stdout[:200])
        gate("exit 0 quando non ci sono guasti", dopo_salva.returncode == 0,
             dopo_salva.stdout[-120:])

        # (c) i verbi di servizio si PROVANO: non sono in tools/list [M18]
        gate("il dottore prova `come_vive` invece di cercarlo nel catalogo",
             "verbi di servizio" in dopo_salva.stdout
             and "come_vive" in dopo_salva.stdout, dopo_salva.stdout[:300])

        # (d) un file che non e' un db e' un guasto, non un forse
        rotto = Path(cartella) / "rotto.db"
        rotto.write_bytes(b"XXXX")
        esito = ddbb("--db", str(rotto), "doctor")
        gate("un file con la magia sbagliata e' un guasto",
             esito.returncode == 1 and "PDB1" in esito.stdout,
             esito.stdout[:200])
        gate("e il dottore non apre un db che non si legge",
             "non apro un db che non si legge" in esito.stdout,
             esito.stdout[:300])

    if errori:
        print(f"\nFALLITO: {errori} gate rotti")
        return 1
    print("\nTUTTI I GATE VERDI: il pacchetto parla il filo come il banco.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
