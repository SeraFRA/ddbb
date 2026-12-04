# -*- coding: utf-8 -*-
"""ripunteggia.py — rilegge i result GIA' salvati e rifa' il conto delle date.

Dal 2 dicembre il righello vive in banco/righello.py e il banco lo usa DENTRO
la corsa (`_eval`): i punteggi nuovi nascono gia' giusti per le date. Questo
strumento serve al passato — a rimisurare le corse fatte PRIMA, senza costare
un token di GPU: riapre i result JSON, ricalcola "corretto" con la stessa
regola e mette i due numeri uno accanto all'altro, col test del segno contro
il braccio del contesto pieno.

  corretto  =  il gold compare letteralmente nella risposta   (regola di
               sempre, invariata per password, chiavi, nomi),  OPPURE
               il gold e' una data (YYYY-MM-DD) e la risposta nomina
               lo stesso giorno in un'altra forma ("January 14, 2027",
               "14 January 2027", "01/14/2027", "14/01/2027").

Perche' conta: su 50 campioni sbagliati in tre modelli (fase 5), 32 avevano il
valore esatto gia' nella risposta-tool e hanno risposto in prosa. La "vittoria"
del 3B in fase 4 (41/48 contro 32/48, p=0,006) diventa un pareggio (44/48
contro 44/48).

Le date sono l'unico caso in cui la parafrasi e' legittima: un valore e' un
valore, ma una data ha piu' grafie. Tutto il resto resta severo — un refuso in
una password resta sbagliato.

Uso:
    python strumenti/bench/ripunteggia.py                       # fase 4 e 5
    python strumenti/bench/ripunteggia.py cartella1 cartella2    # altro
Stampa, per ogni modello: i due punteggi, i discordanti e il test del segno
contro il braccio del contesto pieno (che non ha date da parafrasare: li' il
gold sta nel prompt, e il modello fa la stessa cosa).
"""

from __future__ import annotations

import glob
import json
import math
import os
import sys

# Il righello NON vive piu' qui: vive in banco/righello.py, e questo file ne e'
# il secondo lettore (il primo e' `_eval` del banco). Una regola sola, due
# lettori — il gate strumenti/prova-righello.py inchioda che sia la STESSA
# funzione e non due copie d'accordo per caso.
_RADICE = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(_RADICE, "banco"))
from righello import corretto_a_mano, corretto_con_date  # noqa: E402


def _segno(solo_a: int, solo_b: int) -> float:
    n = solo_a + solo_b
    if not n:
        return 1.0
    coda = sum(math.comb(n, i) for i in range(max(solo_a, solo_b), n + 1))
    return coda / 2 ** n


def punteggia(percorso: str) -> dict:
    with open(percorso, encoding="utf-8") as f:
        dato = json.load(f)
    campi = sorted((dato.get("sample_traces") or []),
                   key=lambda c: c.get("sample_idx"))
    esito = {}
    for c in campi:
        gold = c.get("gold_answer") or ""
        risposta = c.get("response_text") or ""
        esito[c.get("sample_idx")] = {
            "categoria": c.get("category"),
            "gold": gold,
            "ufficiale": bool(c.get("is_correct")),
            "date": corretto_con_date(gold, risposta),
            "parola": corretto_a_mano(gold, risposta),
        }
    return esito


def confronta(percorso: str, nome: str) -> None:
    e = punteggia(percorso)
    ddbb = {k: v for k, v in e.items() if v["categoria"] == "ddbb"}
    pieno = {k: v for k, v in e.items() if v["categoria"] == "context-full"}
    # le coppie sono adiacenti: (2i) = contesto pieno, (2i+1) = ddbb
    coppie = []
    for i in sorted(e):
        if i % 2 == 1 and (i - 1) in e:
            coppie.append((e[i - 1], e[i]))
    print()
    print(f"{ nome }")
    for chiave, etichetta in (("ufficiale", "ufficiale (letterale)"),
                              ("date", "con le date")):
        a = sum(1 for v in ddbb.values() if v[chiave])
        b = sum(1 for v in pieno.values() if v[chiave])
        solo_a = sum(1 for x, y in coppie
                     if y[chiave] and not x[chiave])
        solo_b = sum(1 for x, y in coppie
                     if x[chiave] and not y[chiave])
        p = _segno(solo_a, solo_b)
        print(f"  {etichetta:22s} ddbb {a:2d}/{len(ddbb)} "
              f"({100.0*a/max(1,len(ddbb)):5.2f}%)  |  contesto "
              f"{b:2d}/{len(pieno)} ({100.0*b/max(1,len(pieno)):5.2f}%)  |  "
              f"discordanti ddbb-solo={solo_a:2d} contesto-solo={solo_b:2d}  "
              f"p={p:.4f}")
    recuperati = sum(1 for v in ddbb.values()
                     if v["date"] and not v["ufficiale"])
    print(f"  risposte giuste contate sbagliate dal righello letterale: "
          f"{recuperati} su {sum(1 for v in ddbb.values() if not v['ufficiale'])}"
          f" sbagliate")


def main(argv: list[str]) -> int:
    cartelle = argv[1:] or [
        "gbench-study/colab-risultati/fase4/results-fase4",
        "gbench-study/colab-risultati/fase5/results-fase5",
    ]
    for cartella in cartelle:
        for percorso in sorted(glob.glob(
                os.path.join(cartella, "*", "eval_ddbb_memory_*.json"))):
            nome = os.path.basename(percorso).split("_")[3]
            nome = f"{os.path.basename(cartella)} / {nome}"
            confronta(percorso, nome)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
