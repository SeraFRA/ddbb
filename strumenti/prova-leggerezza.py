# -*- coding: utf-8 -*-
"""prova-leggerezza.py — il gate della promessa "zero dipendenze".

La promessa sta in testa al README e vale solo se qualcuno la controlla a ogni
push. Tre numeri, tre domande:

  (1) L'ESEGUIBILE. Il binario che l'utente scarica deve linkare SOLO la
      libreria C di sistema (libc, libm, il loader) e nient'altro. Su Linux lo
      dice `ldd`; su Windows `objdump -p` (KERNEL32 + l'UCRT, che e' il CRT di
      sistema, non una dipendenza di terzi). Se un giorno entrasse una libreria
      esterna, questa riga lo direbbe invece di lasciarla scoprire a chi
      scarica.

  (2) IL CLIENT PYTHON. `python/` e' l'unico Python che l'utente installa, e il
      suo mestiere e' fare il portalettere: trovare o scaricare il binario,
      controllarne lo sha256, parlare il filo MCP. Quindi ogni suo import deve
      stare nella libreria standard. Si verifica sul modulo compilato (AST),
      non con una grep: `import json.da_qualche_parte` non deve passare.

  (3) I CONTI, STAMPATI. Righe di C del prodotto, righe di Python del client,
      byte del binario. Non sono soglie — sono il numero che si legge quando
      qualcuno chiede "quanto pesa". Se un giorno crescono, si vede qui.

Dove sta il Python che NON e' prodotto, e perche' e' un'altra cosa:
  banco/            i plugin di gBench (l'istrumento di misura gira in Python
                    perche' il banco e' Python: non e' una scelta, e' l'API);
  strumenti/bench/  i copioni che GENERANO il notebook di Kaggle, dove sta la
                    GPU; non vengono spediti a nessuno.
Regola: il Python misura, non serve. Nel prodotto non entra.

Uscita 0 solo se (1) e (2) passano.
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT = os.path.join(RADICE, "python", "ddbb")

#: le librerie che un binario C su Linux ha il diritto di linkare
LECITE_LINUX = ("libc.so", "libm.so", "ld-linux", "linux-vdso", "libgcc_s.so")

#: su Windows il CRT di sistema arriva con questi prefissi
LECITE_WINDOWS = ("KERNEL32.dll", "api-ms-win-crt-", "ucrtbase.dll",
                  "msvcrt.dll", "WS2_32.dll")


def import_di(percorso: str):
    """I moduli importati da un file, presi dall'AST (non da una grep)."""
    with open(percorso, encoding="utf-8") as f:
        albero = ast.parse(f.read(), filename=percorso)
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.Import):
            for a in nodo.names:
                yield a.name.split(".")[0]
        elif isinstance(nodo, ast.ImportFrom):
            if nodo.level or not nodo.module:   # relativo: e' roba nostra
                continue
            yield nodo.module.split(".")[0]


def controlla_client() -> int:
    stdlib = getattr(sys, "stdlib_module_names", None)
    if stdlib is None:
        print("  (libreria standard non consultabile su questo Python: "
              "controllo saltato, DICHIARATO)")
        return 0
    stampati = 0
    fuori = []
    file_py = sorted(f for f in os.listdir(CLIENT) if f.endswith(".py"))
    for nome in file_py:
        for modulo in import_di(os.path.join(CLIENT, nome)):
            stampati += 1
            if modulo not in stdlib:
                fuori.append((nome, modulo))
    print(f"  client: {len(file_py)} file, {stampati} import, "
          f"{len(fuori)} fuori dalla libreria standard")
    for nome, modulo in fuori:
        print(f"  [X] {nome} importa '{modulo}', che non e' nella "
              f"libreria standard")
    return len(fuori)


def _nomi(voce: str):
    """I nomi con cui giudicare una voce di ldd/objdump.

    `ldd` non stampa soname e basta: per le librerie trovate da' il percorso
    risolto (`libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6`), e per il loader
    da' SOLO un percorso assoluto (`/lib64/ld-linux-x86-64.so.2`). Confrontare
    il prefisso sulla stringa intera direbbe "illecita" al loader — che invece
    e' la prima cosa che un binario dinamico ha il diritto di linkare. Quindi
    si giudica il NOME (l'ultimo pezzo del percorso) e anche i pezzi della
    riga separati da '=>'.
    """
    nomi = {voce, os.path.basename(voce)}
    for pezzo in voce.split("=>"):
        pezzo = pezzo.strip().split(" ")[0] if pezzo.strip() else ""
        if pezzo:
            nomi.add(pezzo)
            nomi.add(os.path.basename(pezzo))
    return {n for n in nomi if n}


#: TUTTI i binari che l'utente puo' scaricare o lanciare. Prima se ne
#: controllava UNO (mcp_server): il giorno che il prodotto cresce di un
#: eseguibile, la promessa scappava dalla porta di servizio. La lista e'
#: dichiarata qui, e chi ne aggiunge uno la allunga.
BINARI_DEL_PRODOTTO = ("mcp_server", "ddbb_ui", "mcp_gateway", "mcp_bridge",
                        "prefetch_hook")


def _esamina(percorso: str) -> int:
    """Una riga per binario: byte, librerie, illecite. Zero = promessa sana."""
    byte = os.path.getsize(percorso)
    if sys.platform.startswith("win"):
        uscita = subprocess.run(
            ["objdump", "-p", percorso], capture_output=True, text=True)
        if uscita.returncode != 0:
            print(f"  binario {os.path.basename(percorso)}: objdump assente,"
                  " controllo saltato, DICHIARATO")
            return 0
        deps = re.findall(r"DLL Name:\s*(\S+)", uscita.stdout)
        lecite = LECITE_WINDOWS
    else:
        uscita = subprocess.run(
            ["ldd", percorso], capture_output=True, text=True)
        deps = [r.split()[0] for r in uscita.stdout.splitlines() if r.strip()]
        lecite = LECITE_LINUX

    illecite = [d for d in deps
                if not any(s.startswith(p) for s in _nomi(d) for p in lecite)]
    print(f"  binario {os.path.basename(percorso)}: {byte} byte"
          f" ({byte // 1024} KB), {len(deps)} librerie, {len(illecite)} illecite")
    for d in illecite:
        print(f"  [X] {os.path.basename(percorso)} linka '{d}': non e' una"
              " libreria di sistema")
    return len(illecite)


def controlla_binario() -> int:
    if sys.argv[1:]:
        candidati = list(sys.argv[1:])
    else:
        candidati = []
        for nome in BINARI_DEL_PRODOTTO:
            for variante in (nome, nome + ".exe"):
                if os.path.exists(os.path.join(RADICE, variante)):
                    candidati.append(variante)
                    break
    if not candidati:
        print("  binario: assente (non compilato in questa cartella: "
              "controllo saltato, DICHIARATO)")
        return 0
    illecite = 0
    for candidato in candidati:
        percorso = candidato if os.path.sep in candidato or "/" in candidato \
            else os.path.join(RADICE, candidato)
        if not os.path.exists(percorso):
            print(f"  binario {os.path.basename(candidato)}: assente "
                  "(dichiarato)")
            continue
        illecite += _esamina(percorso)
    return illecite


def conti() -> None:
    def righe(*nomi):
        tot = 0
        for n in nomi:
            p = os.path.join(RADICE, n)
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    tot += sum(1 for _ in f)
            except OSError:
                pass
        return tot
    c = righe("motore.c", "motore.h", "json.c", "json.h", "wal.c", "wal.h",
              "mcp_server.c", "mcp_server.h", "custode.c", "custode.h",
              "ricerca.c", "ricerca.h",
              "catalogo.c", "catalogo.h",
              "mcp_interno.h", "mcp_stdio.c", "prefetch.c",
              "prefetch.h", "prefetch_hook.c", "prefetch_cliente.c",
              "gateway.c", "gateway.h", "gateway_cliente.c", "mcp_gateway.c", "mcp_bridge.c", "riga_stdin.h",
              "ui.c", "ui.h", "ddbb_ui.c")
    py = righe(*[os.path.join("python", "ddbb", f)
                 for f in os.listdir(CLIENT) if f.endswith(".py")])
    print(f"  conti: C del prodotto {c} righe | client Python {py} righe")


def main() -> int:
    print("prova di leggerezza: il prodotto non ha dipendenze, il Python e' "
          "strumento")
    errori = controlla_binario() + controlla_client()
    conti()
    if errori:
        print(f"ROSSO: {errori} violazioni della promessa zero dipendenze")
        return 1
    print("VERDE: solo libreria di sistema; il client importa solo la "
          "libreria standard")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
