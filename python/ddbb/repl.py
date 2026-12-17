"""ddbb.repl - the place where a curious person writes the first key in 20 s.

Why it exists (the redis-cli lesson): the bottleneck is no longer the engine,
it is how long it takes someone to understand they need it. The client is
half of adoption, and a prompt that shows the mode, the db and the real verbs
does more than a page of README.

CONTRACT:
  * the completion catalog is read from `tools/list` on every help command:
    there is no list written inside this file, so it cannot lie about what
    the server serves in this mode [M17];
  * the TYPES of the arguments come from the same catalog [M8]: `value=42`
    stays the string "42" if the schema says string, and becomes an integer
    only where the server declares an integer;
  * the error is printed WHOLE, with the server's message: an error that
    teaches is the point of the product, not a detail to summarise;
  * no dependency beyond the stdlib. `readline` exists only on POSIX: where
    it is missing, completion is not faked - it is lost, and the prompt works
    all the same;
  * it reads stdin line by line, so it works WITHOUT a terminal too:
    `printf` plus a pipe is a test, and also a way to use it.

SUBSTANCE NOTE: the commands are written with a BACKSLASH plus a name, and
the backslash is a built character (`chr(92)`), not an escape inside a
literal. The first version of this file wrote the commands as literals with
the backslash, and a double escaping pass had turned them into `\\help`: the
prompt asked for two backslashes. This way the defect cannot come back.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from . import filo
from .cliente import (Cliente, ErroreTool, argomenti_tipizzati,
                      verbo_canonico)

BARRA = chr(92)

# readline exists on POSIX and not on Windows: completion is a bonus, not a
# promise (stdlib only, and there is no stand-in in the stdlib)
try:                                             # pragma: no cover
    import readline                              # noqa: F401
    _HAVE_READLINE = True
except ImportError:                              # pragma: no cover
    _HAVE_READLINE = False


def _comando(nome: str) -> str:
    return BARRA + nome


def _n(valore: Any) -> str:
    """A number from the payload, or '?' if the field is missing (never invented)."""
    if isinstance(valore, bool):
        return "yes" if valore else "no"
    if isinstance(valore, (int, float)):
        if isinstance(valore, float) and valore.is_integer():
            return str(int(valore))
        return f"{valore:.3f}" if isinstance(valore, float) else str(valore)
    return "?"


def render_carta(carta: dict) -> str:
    """The identity card of a key, in human form.

    It is the `OBJECT ENCODING` of a terminal: where the record lives, how
    much it really weighs, what share of the arena it takes. The payload stays
    the truth - here only the shape changes, and a missing field says '?'
    instead of inventing a number.
    """
    if not isinstance(carta, dict) or filo.K_STATE not in carta:
        if isinstance(carta, dict) and filo.K_ERROR in carta:
            return str(carta[filo.K_ERROR])
        return json.dumps(carta, indent=2, ensure_ascii=False)

    stato = carta.get(filo.K_STATE)
    righe = [f"{carta.get(filo.K_KEY, '?')}"]
    if stato == "absent":
        righe.append(f"  state      absent (tick {_n(carta.get(filo.K_TICK))})")
        if carta.get(filo.K_NOTE):
            righe.append(f"  note       {carta[filo.K_NOTE]}")
        return "\n".join(righe)

    dove = carta.get(filo.K_REGION, "?")
    righe.append(f"  state      {stato}, in region {dove}"
                 f" (tick {_n(carta.get(filo.K_TICK))})")
    # `ttl` ha due ruoli e due costanti: qui e' il CAMPO che la carta porta
    # (K_TTL), non l'argomento che `put` accetta (A_TTL). Sono due contratti
    # distinti per costruzione, e un giorno possono divergere.
    ttl = carta.get(filo.K_TTL)
    nato = carta.get(filo.K_BORN)
    if ttl in (0, None):
        righe.append(f"  ttl        0 = forever (born {_n(nato)})")
    else:
        righe.append(f"  ttl        {_n(ttl)} ticks: born {_n(nato)}"
                     f" -> expires {_n(carta.get(filo.K_EXPIRES))}")
    b = carta.get(filo.K_BYTE) or {}
    if isinstance(b, dict) and filo.K_RECORD in b:
        righe.append(f"  byte       {_n(b.get(filo.K_RECORD))} = header"
                     f" {_n(b.get(filo.K_HEADER))} + key"
                     f" {_n(b.get(filo.K_KEY))}"
                     f" + value {_n(b.get(filo.K_VALUE))}")
        firma = b.get(filo.K_SIGNATURE) or 0
        righe.append(
            f"  signature  {_n(firma)} bytes of semantic derivative"
            if firma else "  signature  none")
        righe.append(f"  arena      {_n(b.get(filo.K_ARENA_PER_MILLE))} per"
                     " thousand of the live arena")
    righe.append("  bloom      " + ("would say present"
                                    if carta.get(filo.K_BLOOM)
                                    else "would say absent"))
    if carta.get(filo.K_TOUCHES) is not None:
        righe.append(f"  heat       {_n(carta.get(filo.K_TOUCHES))} touches,"
                     f" last at tick {_n(carta.get(filo.K_LAST))}")
    if carta.get(filo.K_NOTE):
        righe.append(f"  note       {carta[filo.K_NOTE]}")
    return "\n".join(righe)


def _stampa(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _aiuto(verbi: list[str]) -> str:
    completion = ("TAB completes the verbs (readline)" if _HAVE_READLINE
                  else "no TAB here: readline is missing on this platform -"
                       " type the verb name")
    elenco = ", ".join(verbi) if verbi else "(catalog not read)"
    return (
        "commands:\n"
        "  <verb> k=v ...       call a verb of the catalog\n"
        f"  {_comando('verbs')}               the catalog served in THIS mode,"
        " with the types\n"
        f"  {_comando('stat')}                metrics + prefetcher measurement\n"
        f"  {_comando('encoding')} <key>   how that key lives (its card)\n"
        f"  {_comando('help')}                this list\n"
        f"  {_comando('q')}                   quit\n"
        f"\ncompletion: {completion}\n"
        f"verbs here: {elenco}"
    )


def _completa(verbi: list[str]):
    """The completer: verb names, taken from the server's catalog."""

    def completer(testo: str, stato: int):
        if testo.startswith(BARRA):
            return [c for c in (_comando("verbs"), _comando("stat"),
                                _comando("encoding"), _comando("help"),
                                _comando("q")) if c.startswith(testo)]
        return [v for v in verbi if v.startswith(testo)]

    try:                                          # pragma: no cover
        import readline
        readline.set_completer(completer)
        readline.parse_and_bind("tab: complete")
    except ImportError:                           # pragma: no cover
        pass


def _stat(c: Cliente) -> None:
    for verbo in (filo.V_METRICS, filo.V_PREFETCH_STAT):
        print(f"{verbo}:")
        try:
            _stampa(c.tool(verbo))
        except ErroreTool as e:
            print(f"  {e}")


def repl(c: Cliente, db: str | None) -> int:
    """The loop. It reads from stdin: it works without a terminal too."""
    interattivo = sys.stdin.isatty()
    etichetta = db or "memory"
    prompt = f"ddbb[{c.modo} {etichetta}]> "
    try:
        schemi = c.schemi()
    except ErroreTool:
        schemi = {}
    verbi = list(schemi)
    if _HAVE_READLINE:                            # pragma: no cover
        _completa(verbi)
    if interattivo:
        print(f"ddbb - {c.modo}, db {etichetta}, {len(verbi)} verbs."
              f" {_comando('help')} for the commands,"
              f" {_comando('q')} to quit.")

    while True:
        try:
            riga = input(prompt if interattivo else "")
        except EOFError:
            break
        except KeyboardInterrupt:
            print()
            continue
        riga = riga.strip()
        if not riga:
            continue
        if riga in (_comando("q"), _comando("quit"), _comando("exit"),
                    "quit", "exit"):
            break
        if riga in (_comando("help"), _comando("h"), _comando("?"), "?"):
            try:
                schemi = c.schemi()
                verbi = list(schemi)
            except ErroreTool:
                pass
            print(_aiuto(verbi))
            continue
        # [M21] il nome del contratto e il nome della 0.1 -- "\verbs" e
        # "\verbi" -- sono lo stesso comando: l'alias si accetta e non si
        # annuncia
        if riga in (_comando("verbs"), _comando("verbi")):
            try:
                schemi = c.schemi()
                verbi = list(schemi)
                print(f"mode: {c.modo}, {len(verbi)} verbs")
                for nome, schema in schemi.items():
                    argomenti = list((schema.get("properties") or {}))
                    print(f"  {nome}" + (f" ({', '.join(argomenti)})"
                                          if argomenti else ""))
            except ErroreTool as e:
                print(f"  {e}")
            continue
        if riga == _comando("stat"):
            _stat(c)
            continue
        if (riga.startswith(_comando("encoding"))
                or riga.startswith(_comando("key"))):
            pezzi = riga.split()
            if len(pezzi) < 2:
                print(f"I need a key: {_comando('encoding')} <key>")
                continue
            try:
                print(render_carta(c.tool(filo.V_ENCODING, key=pezzi[1])))
            except ErroreTool as e:
                print(f"  {e}")
            continue
        if riga.startswith(BARRA):
            print(f"unknown command '{riga}':"
                  f" {_comando('help')} for the list")
            continue

        parti = riga.split()
        verbo = parti[0]
        try:
            argomenti = argomenti_tipizzati(
                parti[1:], schemi.get(verbo_canonico(verbo)))
        except ValueError as e:
            print(f"  {e}")
            continue
        try:
            _stampa(c.tool(verbo, **argomenti))
        except ErroreTool as e:
            # the error that teaches is printed WHOLE: it is the product
            print(f"  {e}")
    if interattivo:
        print("bye")
    return 0
