#!/usr/bin/env python3
"""prova-dory.py: le tabelle sugli stati interni di Dory dicono l'estratto.

Gli esperimenti M7a, M7b, M7c e M7d vivono in wwrr; qui c'e' la copia dei loro
estratti (`bench/verdetti/dory-m7a.txt` ... `dory-m7d.txt`, col commit di
provenienza in testa). Le stesse tabelle stanno in tre testi: BENCHMARK.md, didattica/README.md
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
IT_C = {"dory": "Dory tradotto", "qwen": "Qwen tradotto",
        "dory scrive": "Dory che scrive", "e5": "e5-small"}
IT_D = {"prefetch": "prefetch di ddbb", "e5": "e5-small da solo",
        "dory scrive": "Dory che scrive, poi e5",
        "e5 + e5 tradotto": "e5 + e5 tradotto", "e5 tradotto": "e5 tradotto",
        "qwen": "Qwen tradotto",
        "dory scrive + e5 tradotto": "Dory che scrive + e5 tradotto",
        "qwen + e5 tradotto": "Qwen + e5 tradotto", "dory": "Dory tradotto",
        "dory + e5 tradotto": "Dory + e5 tradotto"}
EN_D = {"prefetch": "ddbb prefetch", "e5": "e5-small alone",
        "dory scrive": "Dory writes a query, e5 reads it",
        "e5 + e5 tradotto": "e5 + e5 translated", "e5 tradotto": "e5 translated",
        "qwen": "Qwen translated",
        "dory scrive + e5 tradotto": "Dory writes + e5 translated",
        "qwen + e5 tradotto": "Qwen + e5 translated",
        "dory": "Dory, translated",
        "dory + e5 tradotto": "Dory + e5 translated"}
# La tabella di M7c (i controlli facili) sta solo nel libro.
TESTI = [("BENCHMARK.md", EN_A, EN_B, {}, EN_D, "not a valid measurement"),
         ("didattica/README.md", IT_A, IT_B, {}, IT_D, "misura NON VALIDA"),
         ("didattica/libro/capitoli/19-tradurre-il-pensiero.tex", IT_A, IT_B,
          IT_C, IT_D, "NON VALIDA")]


def estratto(nome, quante, ordine):
    testo = (QUI / "bench" / "verdetti" / nome).read_text(encoding="utf-8")
    righe = {}
    for r in testo.splitlines():
        m = re.match(r"([a-z0-9]+(?: (?:\+ )?[a-z0-9]+)*) {2,}"
                     r"((?:\d+\.\d%%?(?: +|$)){%d})(?!\d+\.\d)" % quante, r)
        if m and m[1] not in righe:
            numeri = [float(x.rstrip("%")) for x in m[2].split()]
            righe[m[1]] = [numeri[i] for i in ordine]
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
    a, _ = estratto("dory-m7a.txt", 4, (0, 1, 2))
    b, testo_b = estratto("dory-m7b.txt", 4, (0, 1))
    # nel libro la nota giusta e' l'ultima colonna, nell'estratto la prima
    c, _ = estratto("dory-m7c.txt", 4, (3, 1, 2, 0))
    d, _ = estratto("dory-m7d.txt", 3, (0, 1, 2))
    guai, confronti = [], 0
    for nome, eti_a, eti_b, eti_c, eti_d, avviso in TESTI:
        testo = (RADICE / nome).read_text(encoding="utf-8")
        trovate = list(righe_tabella(testo))
        for dati, eti, colonne in ((a, eti_a, 3), (b, eti_b, 2),
                                    (c, eti_c, 4), (d, eti_d, 3)):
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
