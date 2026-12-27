#!/usr/bin/env python3
"""prova-dory.py: le tabelle sugli stati interni di Dory dicono l'estratto.

Gli esperimenti M7a e M7b vivono in wwrr; qui c'e' la copia dei loro estratti
(`bench/verdetti/dory-m7a.txt` e `dory-m7b.txt`, col commit di provenienza in
testa). Le stesse tabelle stanno in tre testi: BENCHMARK.md, didattica/README.md
e il capitolo 19 del libro. Ogni riga si rilegge e si confronta, numero per
numero. Soglia: 0 divergenze, e ogni riga attesa trovata una volta sola.

Un controllo a parte: finche' l'estratto di M7b dice NON VALIDA, i tre testi
devono dirlo anche loro. NON prova che gli esperimenti siano giusti: quello
sta in wwrr.
"""
import re
import sys
from pathlib import Path

QUI = Path(__file__).resolve().parent
RADICE = QUI.parent
IT_A = {"prefetch": "prefetch di ddbb (solo nomi)",
        "qwen": "Qwen2.5-0.5B, stato grezzo",
        "dory1": "Dory, un giro, stato grezzo",
        "dory4": "Dory, quattro giri, stato grezzo", "e5": "e5-small"}
IT_B = {"prefetch": "prefetch di ddbb", "dory grezzo": "Dory, stato grezzo",
        "e5": "e5-small", "dory scrive": "Dory che scrive, poi e5",
        "qwen": "Qwen2.5-0.5B-Instruct tradotto", "dory": "Dory tradotto"}
EN_A = {"prefetch": "ddbb prefetch (names only)",
        "qwen": "Qwen2.5-0.5B, raw state",
        "dory1": "Dory, one loop, raw state",
        "dory4": "Dory, four loops, raw state", "e5": "e5-small"}
EN_B = {"prefetch": "ddbb prefetch", "dory grezzo": "Dory, raw state",
        "e5": "e5-small", "dory scrive": "Dory writes a query, e5 reads it",
        "qwen": "Qwen2.5-0.5B-Instruct, translated", "dory": "Dory, translated"}
TESTI = [("BENCHMARK.md", EN_A, EN_B, "not a valid measurement"),
         ("didattica/README.md", IT_A, IT_B, "misura NON VALIDA"),
         ("didattica/libro/capitoli/19-tradurre-il-pensiero.tex", IT_A, IT_B,
          "NON VALIDA")]


def estratto(nome, colonne):
    testo = (QUI / "bench" / "verdetti" / nome).read_text(encoding="utf-8")
    righe = {}
    for r in testo.splitlines():
        m = re.match(r"([a-z0-9]+(?: [a-z]+)?) {2,}((?:\d+\.\d(?: +|$)){4})", r)
        if m:
            righe[m[1]] = [float(x) for x in m[2].split()[:colonne]]
    return righe, testo


def righe_tabella(testo):
    """(etichetta, numeri) di ogni riga di tabella, Markdown o LaTeX."""
    for r in testo.splitlines():
        r = r.replace("\\%", "%").rstrip("\\ ")
        celle = [c.strip() for c in
                 (r.strip("| ").split("|") if r.startswith("|")
                  else r.split(" & "))]
        if len(celle) > 1 and all(re.fullmatch(r"\d+[.,]\d%", c)
                                  for c in celle[1:]):
            yield celle[0], [float(c[:-1].replace(",", ".")) for c in celle[1:]]


def main():
    a, _ = estratto("dory-m7a.txt", 3)
    b, testo_b = estratto("dory-m7b.txt", 2)
    guai, confronti = [], 0
    for nome, eti_a, eti_b, avviso in TESTI:
        testo = (RADICE / nome).read_text(encoding="utf-8")
        trovate = list(righe_tabella(testo))
        for dati, eti, colonne in ((a, eti_a, 3), (b, eti_b, 2)):
            for chiave, etichetta in eti.items():
                visti = [n for e, n in trovate
                         if e == etichetta and len(n) == colonne]
                confronti += colonne
                if visti != [dati[chiave]]:
                    guai.append(f"{nome}: «{etichetta}» dice {visti},"
                                f" l'estratto {dati[chiave]}")
        if "NON VALIDA" in testo_b and avviso not in testo:
            guai.append(f"{nome}: non dice che M7b non e' valida")
    for g in guai:
        print("  [ROSSO]", g)
    print(f"{'ROSSO' if guai else 'VERDE'}: {confronti} numeri confrontati,"
          f" {len(guai)} divergenze")
    return 1 if guai else 0


if __name__ == "__main__":
    sys.exit(main())
