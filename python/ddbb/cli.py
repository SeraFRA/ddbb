"""ddbb.cli - la riga di comando, per chi non vuole scrivere Python.

    python -m ddbb dove                       # quale binario sto usando
    python -m ddbb scarica                    # l'allegato del rilascio
    python -m ddbb --modo small tools         # i verbi di quel modo
    python -m ddbb --db memoria.db call cerca query=aws k=3
    python -m ddbb serve --db memoria.db --modo addestrata

`call` stampa il payload JSON come l'ha dato il server: nessuna
abbellitura che nasconda un campo (chi legge deve vedere anche
`byte_totali`, `troncato`, `modo_db`, `omessi`).

Gli argomenti dei verbi si scrivono `chiave=valore`. Il valore si
interpreta: `true`/`false` diventano booleani, un intero diventa intero,
il resto resta stringa. Chi ha bisogno di JSON vero passi `--json`.
"""

from __future__ import annotations

import json
import sys

from .binario import (VERSIONE, ErroreBinario, percorso_eseguibile,
                      scarica, trova_binario)
from .cliente import (Cliente, ErroreTool, argomenti_da_pezzi,
                      argomenti_tipizzati, servi)
from .dottore import GUASTO, diagnosi, render
from .repl import render_carta, repl

USO = """ddbb %s - la memoria esterna, dalla riga di comando

  ddbb [--modo M] [--db FILE] [--tick N] COMANDO [ARGOMENTI]

comandi:
  repl                      il prompt interattivo (anche: `ddbb` da solo)
  doctor                    la diagnosi: cosa e' rotto e perche'
  key CHIAVE                come vive quella chiave: la sua carta
  dove                      il percorso del binario che userei
  scarica [--forza]         scarica l'allegato del rilascio (con SHA256)
  validate                  il binario risponde? (ping + verbi elencati)
  tools                     i verbi serviti in questo modo
  serve [ARGS]              sostituisce questo processo col server MCP
  call VERBO [k=v ...]      chiama un verbo e stampa il payload JSON

esempi:
  ddbb --modo small tools
  ddbb --db memoria.db call cerca query=aws k=3
  ddbb --db memoria.db call apri chiave=nota/prova byte_max=128
""" % VERSIONE


def _argomenti(pezzi: list[str]) -> dict:
    """Gli argomenti dalla riga di comando: ValueError diventa exit 2.

    Il parsing e' quello del client (`argomenti_da_pezzi`): una fonte sola
    col repl, che invece stampa il messaggio e continua.
    """
    try:
        return argomenti_da_pezzi(pezzi)
    except ValueError as e:
        print(f"{e}", file=sys.stderr)
        sys.exit(2)


def main(argv: list[str] | None = None) -> int:
    resti = list(sys.argv[1:] if argv is None else argv)
    modo = None
    db = None
    tick = None
    while resti and resti[0].startswith("--"):
        opzione = resti.pop(0)
        def valore() -> str:
            if not resti:
                print(f"{opzione} vuole un valore", file=sys.stderr)
                sys.exit(2)
            return resti.pop(0)
        if opzione == "--modo":
            modo = valore()
        elif opzione == "--db":
            db = valore()
        elif opzione == "--tick":
            tick = int(valore())
        elif opzione in ("-h", "--help"):
            print(USO)
            return 0
        elif opzione == "--version":
            print(VERSIONE)
            return 0
        else:
            print(f"opzione '{opzione}' sconosciuta\n\n{USO}", file=sys.stderr)
            return 2

    comando = resti.pop(0) if resti else None
    if not comando:
        # senza comando: se c'e' un terminale si entra nel repl. E' la
        # lezione di redis-cli - il prodotto si prova scrivendo, non
        # leggendo. Senza terminale (pipe, CI) si stampa l'uso: un repl che
        # legge uno stdin vuoto non deve sembrare un blocco.
        if sys.stdin.isatty():
            with Cliente(db=db, tick=tick, modo=modo) as c:
                return repl(c, db)
        print(USO)
        return 0

    try:
        if comando == "dove":
            print(trova_binario())
            return 0

        if comando == "scarica":
            print(scarica(forza="--forza" in resti))
            return 0

        if comando == "serve":
            return servi((([db] + ([str(tick)] if tick is not None else []))
                          if db else []))

        if comando == "validate":
            with Cliente(db=db, tick=tick, modo=modo) as c:
                verbi = c.catalogo()
                print(f"ok: modo {c.modo}, {len(verbi)} verbi: "
                      f"{', '.join(verbi)}")
            return 0

        if comando == "tools":
            with Cliente(db=db, tick=tick, modo=modo) as c:
                print(f"modo: {c.modo}")
                for nome in c.catalogo():
                    print(f"  {nome}")
            return 0

        if comando == "doctor":
            esiti = diagnosi(db, modo)
            print(render(esiti, db))
            return 1 if any(livello == GUASTO for livello, _, _ in esiti) else 0

        if comando == "key":
            if not resti:
                print("key vuole una chiave: ddbb key nota/prova",
                      file=sys.stderr)
                return 2
            with Cliente(db=db, tick=tick, modo=modo) as c:
                try:
                    carta = c.tool("come_vive", chiave=resti[0])
                except ErroreTool as e:
                    print(f"{e}", file=sys.stderr)
                    return 1
            print(render_carta(carta))
            return 0

        if comando == "repl":
            with Cliente(db=db, tick=tick, modo=modo) as c:
                return repl(c, db)

        if comando == "call":
            if not resti:
                print("call vuole un verbo", file=sys.stderr)
                return 2
            verbo = resti.pop(0)
            with Cliente(db=db, tick=tick, modo=modo) as c:
                try:
                    argomenti = argomenti_tipizzati(resti,
                                                    c.schemi().get(verbo))
                except ValueError as e:
                    print(f"{e}", file=sys.stderr)
                    return 2
                payload = c.tool(verbo, **argomenti)
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0

        print(f"comando '{comando}' sconosciuto\n\n{USO}", file=sys.stderr)
        return 2
    except ErroreTool as e:
        # l'errore del server e' una spiegazione, non un guasto: si stampa
        # come sta, e si esce con 1
        print(f"il server dice: {e}", file=sys.stderr)
        return 1
    except ErroreBinario as e:
        print(f"binario: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":                        # pragma: no cover
    sys.exit(main())
