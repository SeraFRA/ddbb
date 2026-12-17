# -*- coding: utf-8 -*-
"""lettori: i due lettori classici — BM25 e SQLite FTS5 — in un posto solo.

PERCHE' UN MODULO E NON DUE COPIE. Questi due lettori servono a due banchi che
devono dire la stessa cosa in due lingue diverse:

  * `strumenti/bench/baseline.py`, che misura i BYTE iniettati a parita' di
    recall (nessun modello, deterministico, gate in CI);
  * `banco/ddbb_baseline.py`, il plugin che porta gli stessi due lettori su un
    modello vero (fase 10 su Kaggle), dove quello che conta e' l'accuratezza.

Se le due copie divergessero anche di un separatore, i byte misurati offline
non sarebbero i byte che il modello legge davvero, e il confronto fra i due
banchi sarebbe un'illusione. Quindi: una derivazione sola, come per ogni altro
derivato di questo repo.

COSA SONO, ONESTAMENTE.
- `bm25` e' Okapi BM25 scritto a mano (k1=1.2, b=0.75), ~40 righe di libreria
  standard: e' il RAG lessicale che chiunque scriverebbe in un pomeriggio.
- `fts5` e' l'indice lessicale VERO di SQLite (`rank`, che e' bm25), cioe' il
  database che c'e' gia' su ogni macchina. Che i due diano gli stessi byte e'
  una controprova, non una coincidenza: misurato, 111 byte per task entrambi.

LIMITI DICHIARATI:
- la tokenizzazione e' `[a-z0-9]+` (minuscole): spacca anche su `-`, `/`, `.`,
  `@`, che sono i separatori delle chiavi. Senza questo BM25 non trova niente
  (misurato: 0/48 con i token interi). FTS5 fa la stessa cosa da solo;
- le stopword sono una lista corta e dichiarata, non uno stopword set serio;
- nessun embedding, nessuno stemming: sono lettori lessicali, ed e' esattamente
  il confronto che serve (il sinonimo non lo trova nessuno dei tre).
"""

from __future__ import annotations

import math
import re
import sqlite3
from typing import Iterable, List, Sequence, Tuple

Entrata = Tuple[str, str]

#: le parole che non portano segnale in una domanda inglese di questo banco.
#: Corta di proposito: si dichiara, non si finge che sia completa.
STOPWORD = frozenset({
    "a", "an", "the", "of", "for", "to", "in", "on", "at", "is", "are", "was",
    "what", "which", "who", "whom", "whose", "my", "me", "i", "you", "your",
    "it", "its", "and", "or", "do", "does", "did", "be", "been", "with",
    "from", "by", "that", "this", "these", "those", "s", "please", "tell",
    "give", "there", "any", "have", "has", "had",
})


def gettoni(testo: str) -> List[str]:
    """I termini di una stringa: minuscole, alfanumerici (via `-`, `/`, `.`, `@`)."""
    return re.findall(r"[a-z0-9]+", str(testo or "").lower())


def termini_di(testo: str) -> List[str]:
    """I termini che portano segnale: i gettoni senza le stopword."""
    return [g for g in gettoni(testo) if g not in STOPWORD]


def riga_entry(chiave: str, valore: str) -> str:
    """La forma in cui una entry finisce nel prompt. Una, per tutti i lettori."""
    return f"{chiave}: {valore}\n"


def byte_di(testo: str) -> int:
    return len(str(testo or "").encode("utf-8"))


def byte_entry(chiave: str, valore: str) -> int:
    return byte_di(riga_entry(chiave, valore))


def rendi(scelte: Sequence[Entrata]) -> str:
    """Le entry scelte come le legge il modello: la stessa forma, sempre."""
    return "".join(riga_entry(c, v) for c, v in scelte)


def bm25_topk(entrate: Sequence[Entrata], domanda: str, k: int) -> List[Entrata]:
    """Okapi BM25 sui documenti `chiave + valore`, primi k con punteggio > 0."""
    k1, b = 1.2, 0.75
    documenti = [gettoni(f"{c} {v}") for c, v in entrate]
    lunghezze = [len(d) for d in documenti]
    media = sum(lunghezze) / len(lunghezze) if lunghezze else 0.0
    df: dict = {}
    for d in documenti:
        for termine in set(d):
            df[termine] = df.get(termine, 0) + 1
    n = len(documenti)

    def idf(termine: str) -> float:
        frequenza = df.get(termine, 0)
        return math.log(1 + (n - frequenza + 0.5) / (frequenza + 0.5))

    termini = set(termini_di(domanda))
    punteggi: List[Tuple[float, int]] = []
    for i, d in enumerate(documenti):
        conta: dict = {}
        for termine in d:
            if termine in termini:
                conta[termine] = conta.get(termine, 0) + 1
        if not conta:
            punteggi.append((0.0, i))
            continue
        somma = 0.0
        for termine, frequenza in conta.items():
            somma += idf(termine) * (
                frequenza * (k1 + 1) /
                (frequenza + k1 * (1 - b + b * lunghezze[i] / media)))
        punteggi.append((somma, i))
    punteggi.sort(key=lambda p: (-p[0], p[1]))
    return [entrate[i] for punteggio, i in punteggi[:k] if punteggio > 0]


def fts5_topk(entrate: Iterable[Entrata], domanda: str, k: int) -> List[Entrata]:
    """SQLite FTS5: i primi k secondo `rank` (bm25), in un db in memoria."""
    entrate = list(entrate)
    con = sqlite3.connect(":memory:")
    try:
        con.execute("CREATE VIRTUAL TABLE note USING fts5(chiave, valore)")
        con.executemany("INSERT INTO note(chiave, valore) VALUES (?, ?)", entrate)
        termini = [t.replace('"', " ") for t in termini_di(domanda)]
        espressione = " OR ".join(f'"{t}"' for t in termini) or '""'
        try:
            righe = con.execute(
                "SELECT chiave, valore FROM note WHERE note MATCH ? "
                "ORDER BY rank LIMIT ?", (espressione, k)).fetchall()
        except sqlite3.OperationalError:
            righe = []
        return [(c, v) for c, v in righe]
    finally:
        con.close()
