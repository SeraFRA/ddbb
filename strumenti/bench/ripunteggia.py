# -*- coding: utf-8 -*-
"""ripunteggia.py — rimisura l'accuracy con un confronto giusto per le date.

Il banco (banco/ddbb_memory.py, `_eval`) decide "corretto" con
`gold.lower() in risposta.lower()`: un confronto letterale. Va bene per una
password, non per una data — un modello che risponde "The Asana subscription
will renew on January 14, 2027" ha risposto GIUSTO contro il gold
"2027-01-14", e il confronto letterale lo conta sbagliato.

Che differenza fa, misurata (fase 5): su 50 campioni sbagliati in tre modelli,
32 avevano il valore esatto gia' nella risposta-tool e hanno risposto in prosa.
Quindi il numero che si legge non e' (solo) il modello: e' il righello.

Questo strumento NON tocca il banco (i punteggi ufficiali restano quelli) e non
ricorre a nessun modello: rilegge i result JSON gia' salvati e ricalcola
"corretto" con una regola piu' onesta, SOLO per le date:

  corretto  =  il gold compare letteralmente nella risposta      (regola di
               sempre, invariata per password, chiavi, nomi),  OPPURE
               il gold e' una data (YYYY-MM-DD) e la risposta nomina
               lo stesso giorno in un'altra forma ("January 14, 2027",
               "14 January 2027", "01/14/2027", "14/01/2027").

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
import re
import sys

MESI = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"])}
MESI.update({m[:3]: i + 1 for m, i in zip(MESI, list(MESI.values()))})

ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
MESE_PRIMA = re.compile(r"\b(" + "|".join(MESI) + r")\.?\s+(\d{1,2})"
                        r"(?:st|nd|rd|th)?,?\s+(\d{4})")
GIORNO_PRIMA = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" +
                          "|".join(MESI) + r")\.?,?\s+(\d{4})")
NUMERICA = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")


def date_nella_risposta(testo: str) -> set:
    """Tutte le date nominate, come terne (anno, mese, giorno)."""
    t = testo.lower()
    trovate = set()
    for a, m, g in ISO.findall(t):
        trovate.add((int(a), int(m), int(g)))
    for nome, giorno, anno in MESE_PRIMA.findall(t):
        trovate.add((int(anno), MESI[nome], int(giorno)))
    for giorno, nome, anno in GIORNO_PRIMA.findall(t):
        trovate.add((int(anno), MESI[nome], int(giorno)))
    for a, b, anno in NUMERICA.findall(t):
        uno, due = int(a), int(b)
        # mese/giorno o giorno/mese: la grafia e' ambigua, si accettano
        # entrambe le letture — il banco non sa in che paese e' nato il gold
        trovate.add((int(anno), uno, due))
        trovate.add((int(anno), due, uno))
    return trovate


def corretto_a_mano(gold: str, risposta: str) -> bool:
    """La regola di sempre: il gold compare letteralmente."""
    g = (gold or "").strip().lower()
    return bool(g) and g in (risposta or "").strip().lower()


def corretto_con_date(gold: str, risposta: str) -> bool:
    """La regola di sempre, piu' la data letta in qualunque grafia."""
    if corretto_a_mano(gold, risposta):
        return True
    g = (gold or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", g)
    if not m:
        return False
    attesa = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return attesa in date_nella_risposta(risposta or "")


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
    print(f"\n{ nome }")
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
