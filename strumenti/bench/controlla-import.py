#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""controlla-import.py — OGNI import di un plugin deve risolversi, differiti inclusi.

PERCHE' ESISTE. La corsa Kaggle della fase 14 (20-12-2026) e' partita e morta
con zero generazioni: `banco/ddbb_fase14.py` importava
`gbench.runners.eval_suite` (al SINGOLARE) dentro `_run_eval_suite`, ma il
modulo esiste solo al PLURALE (`gbench/runners/eval_suites/base.py`, la forma
che i plugin della fase 13 usano). Importare il modulo del plugin NON fa
scattare gli import scritti dentro le funzioni: la preflight vedeva verde e
Kaggle se n'e' accorto dopo sei minuti di GPU. Questo strumento legge il
SORGENTE del plugin e risolve OGNI istruzione di import — in cima al file e
dentro le funzioni, a qualsiasi profondita' — verificando che il modulo
esista nell'interprete in cui gira (quello della corsa: su Kaggle il python
del kernel, con gbench installato dal pip di cella 1; in locale il venv di
gbench-study, che ha lo stesso pin gbench==0.5.0.post1).

COSA VERIFICA E COSA NO (dichiarato). Verifica che ogni modulo importato
ESISTA: e' la classe ModuleNotFoundError, quella del typo del 20-12. Non
esegue il codice dei moduli: non verifica gli attributi dei
`from ... import ...` ne' che un modulo si importi senza errori — classi
diverse, e dipendenti dalla piattaforma (su Windows `gbench.runners` non si
importa nemmeno, per `socketserver.UnixStreamServer` in quality.py; su
Kaggle Linux si importa). Per questo la ricerca e' solo filesystem:
find_spec sul primo componente (per un nome semplice non esegue nulla) e
poi cammino a piedi nelle cartelle dei pacchetti intermedi, saltando gli
`__init__` che su Windows morirebbero.

USO
  python controlla-import.py <plugin.py> [<plugin.py> ...]

va chiamato CON l'interprete della corsa. Esce 0 se ogni modulo importato
esiste, 1 se ne manca anche uno solo (e dice quale, con file:riga). La
preflight di `kaggle_fase14.py` lo chiama da sola con l'interprete giusto
(DDBB_GBENCH_PY, poi sys.executable, poi il venv di gbench-study).
"""
import ast
import importlib.util
import os
import sys


def modulo_esiste(nome):
    """Esiste il modulo `nome` (forma puntata a.b.c) in questo interprete?

    Solo filesystem: non importa ne' esegue alcun codice. find_spec del
    primo componente e poi cammino nelle cartelle: <componente>.py (foglia),
    <componente>/ con o senza __init__.py (pacchetto o namespace package,
    PEP 420). Una foglia .py non puo' avere sottomoduli.
    """
    parti = nome.split(".")
    try:
        spec = importlib.util.find_spec(parti[0])
    except Exception:
        return False
    if spec is None:
        return False
    if len(parti) == 1:
        return True
    if not spec.submodule_search_locations:
        return False                      # modulo foglia: non ha figli
    cartelle = list(spec.submodule_search_locations)
    for i, parte in enumerate(parti[1:]):
        ultima = i == len(parti) - 2
        trovato = None
        for base in cartelle:
            foglia = os.path.join(base, parte + ".py")
            pacco = os.path.join(base, parte)
            if os.path.isfile(foglia):
                trovato = ("foglia", [foglia])
                break
            if os.path.isdir(pacco):
                trovato = ("pacco", [pacco])
                break
        if trovato is None:
            return False
        tipo, percorsi = trovato
        if tipo == "foglia":
            return ultima                 # una foglia .py non ha figli
        cartelle = percorsi
    return True


def importi_del_sorgente(percorso):
    """Tutti i moduli importati dal file, a qualsiasi profondita'.

    Rende (riga, nome_modulo); nome_modulo None per gli import relativi
    (qui non ce ne sono: si dichiarano e si saltano).
    """
    with open(percorso, encoding="utf-8") as f:
        albero = ast.parse(f.read(), filename=percorso)
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                yield nodo.lineno, alias.name
        elif isinstance(nodo, ast.ImportFrom):
            if nodo.level or not nodo.module:
                yield nodo.lineno, None
            else:
                yield nodo.lineno, nodo.module


def main(argv):
    if len(argv) < 2:
        print("uso: controlla-import.py <plugin.py> [...]", file=sys.stderr)
        return 2
    errori = 0
    for percorso in argv[1:]:
        # come il plugin fa con se stesso: i moduli vicini (banco/) si
        # risolvono dalla cartella del plugin, non dalla cwd.
        cartella = os.path.dirname(os.path.abspath(percorso))
        if cartella not in sys.path:
            sys.path.insert(0, cartella)
        totale = 0
        for riga, nome in importi_del_sorgente(percorso):
            if nome is None:
                print(f"  {percorso}:{riga}: import relativo saltato "
                      f"(dichiarato)")
                continue
            totale += 1
            if not modulo_esiste(nome):
                errori += 1
                print(f"ROSSO {percorso}:{riga}: il modulo {nome!r} non "
                      f"esiste in questo interprete ({sys.executable})")
        print(f"{percorso}: {totale} moduli importati verificati")
    if errori:
        print(f"FALLITO: {errori} moduli non risolvibili")
        return 1
    print("VERDE: ogni modulo importato esiste in questo interprete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
