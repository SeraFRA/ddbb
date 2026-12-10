"""ddbb.repl - il posto dove un curioso scrive la prima chiave in 20 secondi.

Perche' esiste (la lezione di redis-cli): il collo di bottiglia non e' piu'
il motore - e' quanto ci mette uno a capire che gli serve. Il client e' meta'
dell'adozione, e un prompt che mostra il modo, il db e i verbi veri fa piu'
di una pagina di README.

CONTRATTO:
  * il catalogo della completion si legge da `tools/list` a ogni comando di
    aiuto: non c'e' una lista scritta qui dentro, quindi non puo' mentire su
    cosa il server serve in questo modo [M17];
  * i TIPI degli argomenti vengono dallo stesso catalogo [M8]: `valore=42`
    resta la stringa "42" se lo schema dice stringa, e diventa intero solo
    dove il server dichiara intero;
  * l'errore si stampa INTERO, col messaggio del server: l'errore che
    insegna e' il punto del prodotto, non un dettaglio da riassumere;
  * nessuna dipendenza oltre la stdlib. `readline` esiste solo su POSIX:
    dove non c'e', la completion non si finge - si perde, e il prompt
    funziona lo stesso;
  * si legge da stdin riga per riga, quindi funziona anche SENZA terminale:
    `printf` + pipe e' un test, ed e' anche un modo di usarlo.

NOTA DI SOSTANZA: i comandi si scrivono con BARRA + nome, e la barra e' un
carattere costruito (`chr(92)`), non un escape dentro un literal. La prima
versione di questo file scriveva i comandi come literal con la barra, e un
doppio passaggio di escape li aveva trasformati in `\\help`: il prompt
chiedeva due barre. Cosi' il difetto non puo' tornare.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from .cliente import Cliente, ErroreTool, argomenti_tipizzati

BARRA = chr(92)

# readline c'e' su POSIX e non su Windows: la completion e' un di piu',
# non una promessa (stdlib only, e non c'e' un surrogato in stdlib)
try:                                             # pragma: no cover
    import readline                              # noqa: F401
    _HAVE_READLINE = True
except ImportError:                              # pragma: no cover
    _HAVE_READLINE = False


def _comando(nome: str) -> str:
    return BARRA + nome


def _n(valore: Any) -> str:
    """Un numero del payload, o '?' se il campo non c'e' (mai inventato)."""
    if isinstance(valore, bool):
        return "si'" if valore else "no"
    if isinstance(valore, (int, float)):
        if isinstance(valore, float) and valore.is_integer():
            return str(int(valore))
        return f"{valore:.3f}" if isinstance(valore, float) else str(valore)
    return "?"


def render_carta(carta: dict) -> str:
    """La carta d'identita' di una chiave, in forma umana.

    E' l'`OBJECT ENCODING` da terminale: dove vive il record, quanto pesa
    davvero, che quota d'arena occupa. Il payload resta la verita' - qui si
    cambia solo la forma, e un campo che manca dice '?' invece di inventare
    un numero.
    """
    if not isinstance(carta, dict) or "stato" not in carta:
        if isinstance(carta, dict) and "errore" in carta:
            return str(carta["errore"])
        return json.dumps(carta, indent=2, ensure_ascii=False)

    stato = carta.get("stato")
    righe = [f"{carta.get('chiave', '?')}"]
    if stato == "assente":
        righe.append(f"  stato      assente (tick {_n(carta.get('tick'))})")
        if carta.get("nota"):
            righe.append(f"  nota       {carta['nota']}")
        return "\n".join(righe)

    dove = carta.get("dove", "?")
    righe.append(f"  stato      {stato}, in regione {dove}"
                 f" (tick {_n(carta.get('tick'))})")
    ttl = carta.get("ttl")
    nato = carta.get("nato")
    if ttl in (0, None):
        righe.append(f"  ttl        0 = per sempre (nato {_n(nato)})")
    else:
        righe.append(f"  ttl        {_n(ttl)} tick: nato {_n(nato)}"
                     f" -> scadenza {_n(carta.get('scadenza'))}")
    b = carta.get("byte") or {}
    if isinstance(b, dict) and "record" in b:
        righe.append(f"  byte       {_n(b.get('record'))} = header"
                     f" {_n(b.get('header'))} + chiave {_n(b.get('chiave'))}"
                     f" + valore {_n(b.get('valore'))}")
        firma = b.get("firma") or 0
        righe.append(
            f"  firma      {_n(firma)} byte di derivato semantico"
            if firma else "  firma      nessuna")
        righe.append(f"  arena      {_n(b.get('arena_mille'))} per mille"
                     " dell'arena viva")
    righe.append("  bloom      " + ("direbbe presente" if carta.get("bloom")
                                    else "direbbe assente"))
    if carta.get("nota"):
        righe.append(f"  nota       {carta['nota']}")
    return "\n".join(righe)


def _stampa(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _aiuto(verbi: list[str]) -> str:
    completion = ("TAB completa i verbi (readline)" if _HAVE_READLINE
                  else "niente TAB qui: readline non c'e' su questa"
                       " piattaforma - scrivi il nome del verbo")
    elenco = ", ".join(verbi) if verbi else "(catalogo non letto)"
    return (
        "comandi:\n"
        "  <verbo> k=v ...      chiama un verbo del catalogo\n"
        f"  {_comando('verbi')}               il catalogo servito in QUESTO"
        " modo, coi tipi\n"
        f"  {_comando('stat')}                metriche + misura del"
        " prefetcher\n"
        f"  {_comando('encoding')} <chiave>   come vive quella chiave (la sua"
        " carta)\n"
        f"  {_comando('help')}                questo elenco\n"
        f"  {_comando('q')}                   esci\n"
        f"\ncompletion: {completion}\n"
        f"verbi qui: {elenco}"
    )


def _completa(verbi: list[str]):
    """Il completatore: nomi dei verbi, presi dal catalogo del server."""

    def completer(testo: str, stato: int):
        if testo.startswith(BARRA):
            return [c for c in (_comando("verbi"), _comando("stat"),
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
    for verbo in ("metriche", "prefetch_stat"):
        print(f"{verbo}:")
        try:
            _stampa(c.tool(verbo))
        except ErroreTool as e:
            print(f"  {e}")


def repl(c: Cliente, db: str | None) -> int:
    """Il ciclo. Legge da stdin: funziona anche senza terminale."""
    interattivo = sys.stdin.isatty()
    etichetta = db or "memoria"
    prompt = f"ddbb[{c.modo} {etichetta}]> "
    try:
        schemi = c.schemi()
    except ErroreTool:
        schemi = {}
    verbi = list(schemi)
    if _HAVE_READLINE:                            # pragma: no cover
        _completa(verbi)
    if interattivo:
        print(f"ddbb - {c.modo}, db {etichetta}, {len(verbi)} verbi."
              f" {_comando('help')} per i comandi,"
              f" {_comando('q')} per uscire.")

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
        if riga == _comando("verbi"):
            try:
                schemi = c.schemi()
                verbi = list(schemi)
                print(f"modo: {c.modo}, {len(verbi)} verbi")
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
                print(f"mi serve una chiave: {_comando('encoding')} <chiave>")
                continue
            try:
                print(render_carta(c.tool("come_vive", chiave=pezzi[1])))
            except ErroreTool as e:
                print(f"  {e}")
            continue
        if riga.startswith(BARRA):
            print(f"comando '{riga}' sconosciuto:"
                  f" {_comando('help')} per l'elenco")
            continue

        parti = riga.split()
        verbo = parti[0]
        try:
            argomenti = argomenti_tipizzati(parti[1:], schemi.get(verbo))
        except ValueError as e:
            print(f"  {e}")
            continue
        try:
            _stampa(c.tool(verbo, **argomenti))
        except ErroreTool as e:
            # l'errore che insegna si stampa INTERO: e' il prodotto
            print(f"  {e}")
    if interattivo:
        print("ciao")
    return 0
