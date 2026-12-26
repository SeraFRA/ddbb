"""ddbb.cli - the command line, for whoever does not want to write Python.

    python -m ddbb where                      # which binary am I using
    python -m ddbb download                   # the release attachment
    python -m ddbb --mode small tools         # the verbs of that mode
    python -m ddbb --db memoria.db call search query=aws k=3
    python -m ddbb serve --db memoria.db --mode trained

`call` prints the JSON payload exactly as the server gave it: no make-up
that hides a field (who reads it must see `total_bytes`, `truncated`,
`db_mode`, `omitted` too).

The arguments of the verbs are written `key=value`. The value is
interpreted: `true`/`false` become booleans, an integer becomes an integer,
the rest stays a string. Whoever needs real JSON passes `--json`.

The names of the commands and of the options are English, like the wire;
the 0.1 Italian spellings (`dove`, `scarica`, `--modo`, `--forza`) are
translated on the way in and keep working - an old habit is not an error.
"""

from __future__ import annotations

import json
import sys

from . import filo
from .binario import (VERSIONE, ErroreBinario, percorso_eseguibile,
                      scarica, trova_binario)
from .cliente import (Cliente, ErroreTool, argomenti_da_pezzi,
                      argomenti_tipizzati, servi, verbo_canonico)
from .dottore import FAULT, diagnosi, render
from .repl import render_carta, repl

USO = """ddbb %s - the external memory, from the command line

  ddbb [--mode M] [--db FILE] [--tick N] COMMAND [ARGUMENTS]

commands:
  repl                      the interactive prompt (also: `ddbb` alone)
  doctor                    the diagnosis: what is broken and why
  key KEY                   how that key lives: its card
  where                     the path of the binary I would use
  download [--force]        download the release attachment (with SHA256)
  validate                  does the binary answer? (ping + verbs listed)
  tools                     the verbs served in this mode
  serve                     replace this process with the MCP server
                            (its options may also follow it)
  call VERB [k=v ...]       call a verb and print the JSON payload

examples:
  ddbb --mode small tools
  ddbb --db memoria.db call search query=aws k=3
  ddbb --db memoria.db call open key=nota/prova byte_max=128
""" % VERSIONE

# i nomi della 0.1, in ingresso: comandi e opzioni si traducono una volta
# sola qui, cosi' il resto del file conosce solo il nome del contratto
ALIAS_COMANDI = {"dove": "where", "scarica": "download"}
ALIAS_OPZIONI = {"--modo": "--mode", "--forza": "--force"}



def _argomenti(pezzi: list[str]) -> dict:
    """The arguments from the command line: ValueError becomes exit 2.

    The parsing is the client's one (`argomenti_da_pezzi`): one source shared
    with the repl, which instead prints the message and goes on.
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
    servire = False
    while resti and (resti[0].startswith("--") or resti[0] == "serve"):
        # `serve` takes nothing of its own, so the options may also follow it.
        # POST MORTEM (26-12): they used to be ignored in silence, and
        # `serve --db memoria.db` ran in RAM and lost every note at the end.
        if resti[0] == "serve":
            servire = True
            resti.pop(0)
            continue
        # l'alias si traduce SOLO dove un'opzione puo' stare: un valore
        # che vale esattamente "--forza" resta un valore
        opzione = ALIAS_OPZIONI.get(resti[0], resti[0])
        resti.pop(0)
        def valore() -> str:
            if not resti:
                print(f"{opzione} wants a value", file=sys.stderr)
                sys.exit(2)
            return resti.pop(0)
        if opzione == "--mode":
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
            print(f"unknown option '{opzione}'\n\n{USO}", file=sys.stderr)
            return 2

    if servire:
        if resti:
            print(f"serve does not take '{resti[0]}': only --db FILE, "
                  "--mode M, --tick N", file=sys.stderr)
            return 2
        comando = "serve"
    else:
        comando = resti.pop(0) if resti else None
    if comando:
        comando = ALIAS_COMANDI.get(comando, comando)
    if not comando:
        # no command: with a terminal we enter the repl. It is the lesson of
        # redis-cli - the product is tried by typing, not by reading. Without
        # a terminal (pipe, CI) the usage is printed: a repl reading an empty
        # stdin must not look like a hang.
        if sys.stdin.isatty():
            with Cliente(db=db, tick=tick, modo=modo) as c:
                return repl(c, db)
        print(USO)
        return 0

    try:
        if comando == "where":
            print(trova_binario())
            return 0

        if comando == "download":
            print(scarica(forza="--force" in resti or "--forza" in resti))
            return 0

        if comando == "serve":
            if not db:
                print("serve: no --db, so the db lives in RAM and ends with "
                      "this process", file=sys.stderr)
            try:
                return servi((([db] + ([str(tick)] if tick is not None
                                       else [])) if db else []), modo)
            except ValueError as e:
                print(f"{e}", file=sys.stderr)
                return 2

        if comando == "validate":
            with Cliente(db=db, tick=tick, modo=modo) as c:
                verbi = c.catalogo()
                print(f"ok: mode {c.modo}, {len(verbi)} verbs: "
                      f"{', '.join(verbi)}")
            return 0

        if comando == "tools":
            with Cliente(db=db, tick=tick, modo=modo) as c:
                print(f"mode: {c.modo}")
                for nome in c.catalogo():
                    print(f"  {nome}")
            return 0

        if comando == "doctor":
            esiti = diagnosi(db, modo)
            print(render(esiti, db))
            return 1 if any(livello == FAULT for livello, _, _ in esiti) else 0

        if comando == "key":
            if not resti:
                print("key wants a key: ddbb key nota/prova",
                      file=sys.stderr)
                return 2
            with Cliente(db=db, tick=tick, modo=modo) as c:
                try:
                    carta = c.tool(filo.V_ENCODING, key=resti[0])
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
                print("call wants a verb", file=sys.stderr)
                return 2
            verbo = resti.pop(0)
            with Cliente(db=db, tick=tick, modo=modo) as c:
                try:
                    argomenti = argomenti_tipizzati(
                        resti, c.schemi().get(verbo_canonico(verbo)))
                except ValueError as e:
                    print(f"{e}", file=sys.stderr)
                    return 2
                payload = c.tool(verbo, **argomenti)
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0

        print(f"unknown command '{comando}'\n\n{USO}", file=sys.stderr)
        return 2
    except ErroreTool as e:
        # the server's error is an explanation, not a failure: it is printed
        # as it is, and we exit with 1
        print(f"the server says: {e}", file=sys.stderr)
        return 1
    except ErroreBinario as e:
        print(f"binary: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":                        # pragma: no cover
    sys.exit(main())
