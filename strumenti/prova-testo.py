# -*- coding: utf-8 -*-
"""prova-testo.py — la ricerca nel testo delle note, misurata contro BM25.

Il contratto [I17] e le soglie T1..T5 stanno in
`didattica/preregistrazione-testo.md`, scritte prima del codice. Qui si
misurano sul server vero, sul filo MCP, con i corpora gia' committati
(`strumenti/bench/verdetti/baseline*.json`): nessun modello, nessuna rete.

Quattro lettori, k = 1, 3, 5:

  search        i nomi delle note, con la domanda intera
  search_text   nomi e testo, con la domanda intera
  bm25          `banco/lettori.py`: il concorrente pubblicato, che toglie le
                stopword inglesi prima di cercare
  bm25-intera   la stessa formula senza la lista di stopword: e' il
                RIFERIMENTO di [T1], scritto a parte, in Python

Due forme dello stesso corpus: `nomi` (com'e') e `opachi` (la nota si chiama
`n/0001` e il vecchio nome sta in testa al testo: `nome: valore`). La seconda
e' il caso per cui il verbo esiste, ed e' derivata con una regola sola.

LIMITI: corpora sintetici, domande in inglese, e il righello e' «la nota giusta
e' fra le prime k», non «il modello risponde bene».

Uso:
    DDBB_BIN=./mcp_server python strumenti/prova-testo.py              # il gate
    DDBB_BIN=./mcp_server python strumenti/prova-testo.py --estrai     # riscrive l'estratto
    DDBB_BIN=./mcp_server python strumenti/prova-testo.py --tempi      # [T5]
"""

import argparse
import json
import math
import os
import random
import re
import sys
import tempfile
import time

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RADICE, "python"))
sys.path.insert(0, os.path.join(RADICE, "banco"))

from lettori import bm25_topk, byte_entry  # noqa: E402

VERDETTI = os.path.join(RADICE, "strumenti", "bench", "verdetti")
ESTRATTO = os.path.join(VERDETTI, "testo.json")
CORPORA = ("baseline", "baseline-120", "baseline-500")
LARGHEZZE = (1, 3, 5)
LETTORI = ("search", "search_text", "bm25", "bm25-intera")


def binario():
    b = os.environ.get("DDBB_BIN")
    if not b or not os.path.exists(b):
        raise SystemExit("ROSSO: DDBB_BIN non punta a un mcp_server")
    return os.path.abspath(b)


# ------------------------------------------------------------ il riferimento

def parole(testo):
    """Le parole di [I17](b), scritte una seconda volta apposta."""
    testo = re.sub("[\u0080-\u00bf\u2000-\u2fff]", " ", testo)
    testo = "".join(c.lower() if c < "\u0080" or "\u00c0" <= c <= "\u00de"
                    else c for c in testo)
    return re.findall("[a-z0-9\u0080-\U0010ffff]+", testo)


def riferimento(entrate, domanda, k):
    """[(chiave, confidenza)]: BM25 su tutte le parole della domanda."""
    k1, b = 1.2, 0.75
    documenti = [parole(c) + parole(v) for c, v in entrate]
    media = sum(map(len, documenti)) / len(documenti)
    termini = set(parole(domanda))
    df = {t: sum(1 for d in documenti if t in d) for t in termini}
    idf = {t: math.log(1 + (len(documenti) - n + 0.5) / (n + 0.5))
           for t, n in df.items()}
    massimo = sum(idf.values()) * (k1 + 1)
    esito = []
    for (chiave, _v), d in zip(entrate, documenti):
        punti = 0.0
        for t in termini:
            f = d.count(t)
            if f:
                punti += idf[t] * f * (k1 + 1) / (
                    f + k1 * (1 - b + b * len(d) / media))
        if punti > 0:
            esito.append((chiave, punti / massimo))
    esito.sort(key=lambda p: (-p[1], p[0].encode("utf-8")))
    return esito[:k]


# ---------------------------------------------------------------- la misura

def corpus(nome, forma):
    with open(os.path.join(VERDETTI, nome + ".json"), encoding="utf-8") as f:
        dato = json.load(f)
    entrate = [(c, v) for c, v in dato["corpus"]]
    giuste = []
    for d in dato["domande"]:
        giuste.append([i for i, (_c, v) in enumerate(entrate)
                       if v.strip() == d["gold"]])
    if forma == "opachi":
        entrate = [(f"n/{i:04d}", f"{c}: {v}")
                   for i, (c, v) in enumerate(entrate)]
    return entrate, [d["domanda"] for d in dato["domande"]], giuste


def misura(nome, forma, errori):
    from ddbb.cliente import Cliente
    entrate, domande, giuste = corpus(nome, forma)
    valore = dict(entrate)
    conto = {str(k): {x: {"trovato": [], "byte": 0} for x in LETTORI}
             for k in LARGHEZZE}
    largo = max(LARGHEZZE)
    divergenze = 0
    with tempfile.TemporaryDirectory() as cartella:
        with Cliente(binario=binario(),
                     db=os.path.join(cartella, "t.db")) as cliente:
            for c, v in entrate:
                cliente.tool("put", key=c, value=v)
            for domanda, giusta in zip(domande, giuste):
                r = cliente.tool("search_text", query=domanda, k=largo,
                                 value_max=0)
                testo = [(m["key"], m["confidence"]) for m in r["matches"]]
                atteso = riferimento(entrate, domanda, largo)
                uguale = [c for c, _ in testo] == [c for c, _ in atteso] and \
                    all(abs(x - max(0.001, min(0.999, y))) < 0.00051
                        for (_, x), (_, y) in zip(testo, atteso))
                if not uguale:
                    divergenze += 1
                    if divergenze <= 3:
                        print(f"  [X] {nome}/{forma} {domanda!r}\n"
                              f"      server      {testo}\n"
                              f"      riferimento {atteso}")
                r = cliente.tool("search", query=domanda, k=largo)
                nomi = [m["key"] for m in (r if isinstance(r, list) else r["matches"])]
                scelte = {"search": nomi,
                          "search_text": [c for c, _ in testo],
                          "bm25": [c for c, _ in
                                   bm25_topk(entrate, domanda, largo)],
                          "bm25-intera": [c for c, _ in atteso]}
                buone = {entrate[i][0] for i in giusta}
                for k in LARGHEZZE:
                    for lettore, chiavi in scelte.items():
                        cella = conto[str(k)][lettore]
                        cella["trovato"].append(
                            int(any(c in buone for c in chiavi[:k])))
                        cella["byte"] += sum(byte_entry(c, valore[c])
                                             for c in chiavi[:k])
    if divergenze:
        errori.append(f"[T1] {nome}/{forma}: {divergenze} domande su "
                      f"{len(domande)} diverse dal riferimento (soglia 0)")
    return conto


def tabella(misure):
    for nome in CORPORA:
        for forma in ("nomi", "opachi"):
            m = misure[f"{nome}/{forma}"]
            n = len(m["3"]["search"]["trovato"])
            print(f"\n{nome}, {forma}: {n} domande")
            for x in LETTORI:
                celle = "  ".join(
                    f"k={k} {sum(m[str(k)][x]['trovato']):>3}/{n}"
                    f" {m[str(k)][x]['byte'] / n:>5.0f} B" for k in LARGHEZZE)
                print(f"  {x:<12} {celle}")


def soglie(misure, errori):
    def presi(forma, lettore):
        return sum(misure[f"baseline/{forma}"]["3"][lettore]["trovato"])
    if presi("nomi", "search_text") < 46:
        errori.append(f"[T2] {presi('nomi', 'search_text')}/48, soglia 46")
    if presi("opachi", "search_text") < 46:
        errori.append(f"[T3] {presi('opachi', 'search_text')}/48, soglia 46")
    if presi("opachi", "search") >= 5:
        errori.append(f"[T3] search sui nomi opachi {presi('opachi', 'search')}"
                      "/48, attesi meno di 5: il corpus opaco non e' opaco")
    for forma in ("nomi", "opachi"):
        scarto = presi(forma, "bm25") - presi(forma, "search_text")
        if scarto > 2:
            errori.append(f"[T4] {forma}: bm25 avanti di {scarto} (soglia 2)")


def tempi(errori):
    from ddbb.cliente import Cliente
    rng = random.Random(1712)
    lessico = ["".join(rng.choice("abcdefghilmnoprstuvz")
                       for _ in range(rng.randint(3, 10)))
               for _ in range(5000)]
    with tempfile.TemporaryDirectory() as cartella:
        with Cliente(binario=binario(),
                     db=os.path.join(cartella, "t.db")) as cliente:
            peso = 0
            for i in range(10000):
                v = " ".join(rng.choices(lessico, k=40))[:300]
                peso += len(v)
                cliente.tool("put", key=f"nota/{i:05d}", value=v)
            durate = []
            for _ in range(200):
                q = " ".join(rng.choices(lessico, k=6))
                t = time.perf_counter()
                cliente.tool("search_text", query=q)
                durate.append((time.perf_counter() - t) * 1000)
    durate.sort()
    p50, p95 = durate[100], durate[190]
    print(f"[T5] 10000 note, {peso} byte di testo: p50 {p50:.1f} ms, "
          f"p95 {p95:.1f} ms (filo e JSON compresi)")
    if p95 >= 50:
        errori.append(f"[T5] p95 {p95:.1f} ms, soglia 50")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--estrai", action="store_true")
    ap.add_argument("--tempi", action="store_true")
    args = ap.parse_args()
    errori = []
    if args.tempi:
        tempi(errori)
    else:
        misure = {f"{n}/{f}": misura(n, f, errori)
                  for n in CORPORA for f in ("nomi", "opachi")}
        tabella(misure)
        soglie(misure, errori)
        if args.estrai and not errori:
            with open(ESTRATTO, "w", encoding="utf-8", newline="\n") as f:
                json.dump({"larghezze": LARGHEZZE, "misure": misure}, f,
                          separators=(",", ":"), sort_keys=True)
                f.write("\n")
            print(f"\nestratto: {ESTRATTO}")
        elif not args.estrai:
            with open(ESTRATTO, encoding="utf-8") as f:
                if json.load(f)["misure"] != misure:
                    errori.append("la misura di oggi non e' quella committata "
                                  "in verdetti/testo.json")
    for e in errori:
        print("ROSSO:", e)
    if not errori:
        print("\nVERDE")
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main())
