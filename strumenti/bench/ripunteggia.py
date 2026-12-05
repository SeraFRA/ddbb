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
Stampa, per ogni modello: i punteggi braccio per braccio coi discordanti e il
test del segno contro il braccio del contesto pieno (che non ha date da
parafrasare: li' il gold sta nel prompt, e il modello fa la stessa cosa).

QUANTI BRACCI. Non si dichiarano: si derivano dai dati, con la stessa regola di
consumo.py (strumenti/bench/bracci.py, contratto [B1]-[B4]) — G = le categorie
distinte nell'ordine in cui compaiono, il task k occupa i campioni da k*G a
(k+1)*G - 1, e dentro un gruppo le categorie devono essere tutte diverse,
altrimenti e' un errore dichiarato (EXIT != 0). Con G=2 e' l'accoppiamento
"2i = contesto pieno, 2i+1 = ddbb" di sempre; coi quattro bracci della fase 6
(context-full, ddbb, prefill, prefill+tools) il test del segno si rifa' per
ognuno dei tre non-context-full, e un braccio che in quella corsa non c'e' si
salta dicendolo.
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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from righello import corretto_a_mano, corretto_con_date  # noqa: E402
# L'accoppiamento campione -> braccio vive in un posto solo, bracci.py: e' una
# domanda diversa da quella del righello (chi va confrontato con chi, non cosa
# e' giusto) e per questo e' un'altra fonte sola.
from bracci import RIFERIMENTO, AccoppiamentoRotto, accoppia, posto  # noqa: E402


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


def confronta(nome: str, esiti: dict, bracci: list, gruppi: list,
              attesi: list) -> None:
    """[B1][B2] un test del segno per OGNI braccio, contro il contesto pieno."""
    indici = sorted(esiti)
    categorie = [esiti[i]["categoria"] for i in indici]
    print()
    print(nome)
    print(f"  bracci derivati: {', '.join(bracci)} "
          f"(G={len(bracci)}, {len(gruppi)} task)")

    # Le coppie si formano dentro il gruppo del task [B2], non per aritmetica
    # sull'indice: con G bracci l'indice del gemello non e' i-1, e un 2i/2i+1
    # scritto a mano funzionerebbe solo finche' i bracci restano due.
    for braccio in attesi:
        if braccio == RIFERIMENTO:
            continue
        # un braccio che in questa corsa non c'e' si salta, dicendolo: non si
        # sostituisce con un altro campione per far quadrare il conto.
        if braccio not in bracci:
            print(f"  {braccio}: braccio assente in questa corsa, saltato")
            continue
        coppie = []
        for gruppo in gruppi:
            i_rif = posto(categorie, gruppo, RIFERIMENTO)
            i_braccio = posto(categorie, gruppo, braccio)
            if i_rif is None or i_braccio is None:
                continue
            coppie.append((esiti[indici[i_rif]], esiti[indici[i_braccio]]))
        if not coppie:
            print(f"  {braccio}: nessun task accoppiato col contesto pieno, "
                  f"saltato")
            continue
        n_braccio = len([1 for v in esiti.values()
                         if v["categoria"] == braccio])
        n_rif = len([1 for v in esiti.values()
                     if v["categoria"] == RIFERIMENTO])
        for chiave, etichetta in (("ufficiale", "ufficiale (letterale)"),
                                  ("date", "con le date")):
            a = sum(1 for _, y in coppie if y[chiave])
            b = sum(1 for x, _ in coppie if x[chiave])
            solo_a = sum(1 for x, y in coppie
                         if y[chiave] and not x[chiave])
            solo_b = sum(1 for x, y in coppie
                         if x[chiave] and not y[chiave])
            p = _segno(solo_a, solo_b)
            print(f"  {etichetta:22s} {braccio} {a:2d}/{n_braccio} "
                  f"({100.0*a/max(1,n_braccio):5.2f}%)  |  contesto "
                  f"{b:2d}/{n_rif} ({100.0*b/max(1,n_rif):5.2f}%)  |  "
                  f"discordanti {braccio}-solo={solo_a:2d} "
                  f"contesto-solo={solo_b:2d}  p={p:.4f}")

    # La riga del righello letterale resta sulla memoria (ddbb): e' la
    # dichiarazione che accompagna i numeri pubblicati di fase 4 e 5, non un
    # conto nuovo da rifare per ogni braccio.
    memoria = "ddbb"
    if memoria in attesi:
        voci = [v for v in esiti.values() if v["categoria"] == memoria]
        recuperati = sum(1 for v in voci if v["date"] and not v["ufficiale"])
        sbagliate = sum(1 for v in voci if not v["ufficiale"])
        print(f"  risposte giuste contate sbagliate dal righello letterale: "
              f"{recuperati} su {sbagliate} sbagliate")
    else:
        print(f"  braccio {memoria} assente in questa corsa: la riga del "
              f"righello letterale non si stampa")


def main(argv: list[str]) -> int:
    cartelle = argv[1:] or [
        "gbench-study/colab-risultati/fase4/results-fase4",
        "gbench-study/colab-risultati/fase5/results-fase5",
    ]
    corse = []
    for cartella in cartelle:
        for percorso in sorted(glob.glob(
                os.path.join(cartella, "*", "eval_ddbb_memory_*.json"))):
            nome = os.path.basename(percorso).split("_")[3]
            nome = f"{os.path.basename(cartella)} / {nome}"
            corse.append((percorso, nome))
    if not corse:
        print("nessun result trovato: le cartelle non contengono "
              "eval_ddbb_memory_*.json")
        return 1
    # I bracci di ogni corsa si derivano da quella corsa [B1]; l'elenco atteso
    # di QUESTA invocazione e' l'unione, cosi' una fase a quattro bracci puo'
    # stare accanto a una a due senza inventare bracci mancanti.
    tratte = []
    attesi = []
    for percorso, nome in corse:
        try:
            e = punteggia(percorso)
            bracci, gruppi = accoppia(
                [e[i]["categoria"] for i in sorted(e)])
        except AccoppiamentoRotto as errore:
            print(f"\nROSSO: {percorso}\n  {errore}")
            return 1
        for braccio in bracci:
            if braccio not in attesi:
                attesi.append(braccio)
        tratte.append((nome, e, bracci, gruppi))
    for nome, e, bracci, gruppi in tratte:
        confronta(nome, e, bracci, gruppi, attesi)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
