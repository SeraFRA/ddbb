# -*- coding: utf-8 -*-
"""costruisci-kernel.py — dal copione .py al kernel Kaggle, per una fase.

I copioni (kaggle_fase3.py, kaggle_fase4.py...) sono scritti per essere letti
e incollati a mano; qui si fa il passo in piu': si spezzano in CELLE sui
marcatori `# --- cella ...`, si costruisce un .ipynb valido e si scrive il
kernel-metadata.json che Kaggle vuole accanto.

Una fase, un kernel NUOVO: `ddbb-faseN` non tocca `ddbb-benchmark`, dove
vivono i risultati delle fasi 1 e 2 — sovrascrivere quel notebook
significherebbe perdere il confronto.

Uso (dalla cartella del repo):
    python strumenti/bench/costruisci-kernel.py            # fase 4
    python strumenti/bench/costruisci-kernel.py fase3      # la fase 3
Poi, per spingerlo (serve il CLI kaggle nel PATH e le credenziali):
    kaggle kernels push -p strumenti/bench/kernel-fase4
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

QUI = Path(__file__).resolve().parent

#: una voce per fase: il copione, la cartella del kernel, l'id e il titolo.
FASI = {
    "fase3": {"copione": "kaggle_fase3.py", "cartella": "kernel-fase3",
              "id": "francescoseragni/ddbb-fase3", "titolo": "ddbb fase3"},
    "fase4": {"copione": "kaggle_fase4.py", "cartella": "kernel-fase4",
              "id": "francescoseragni/ddbb-fase4", "titolo": "ddbb fase4"},
    "fase5": {"copione": "kaggle_fase5.py", "cartella": "kernel-fase5",
              "id": "francescoseragni/ddbb-fase5", "titolo": "ddbb fase5"},
    "fase6": {"copione": "kaggle_fase6.py", "cartella": "kernel-fase6",
              "id": "francescoseragni/ddbb-fase6", "titolo": "ddbb fase6"},
    "fase7": {"copione": "kaggle_fase7.py", "cartella": "kernel-fase7",
              "id": "francescoseragni/ddbb-fase7", "titolo": "ddbb fase7"},
    "fase8": {"copione": "kaggle_fase8.py", "cartella": "kernel-fase8",
              "id": "francescoseragni/ddbb-fase8", "titolo": "ddbb fase8"},
    "fase9": {"copione": "kaggle_fase9.py", "cartella": "kernel-fase9",
              "id": "francescoseragni/ddbb-fase9", "titolo": "ddbb fase9"},
    "fase10": {"copione": "kaggle_fase10.py", "cartella": "kernel-fase10",
               "id": "francescoseragni/ddbb-fase10", "titolo": "ddbb fase10"},
    "fase11": {"copione": "kaggle_fase11.py", "cartella": "kernel-fase11",
               "id": "francescoseragni/ddbb-fase11", "titolo": "ddbb fase11"},
    "fase12": {"copione": "kaggle_fase12.py", "cartella": "kernel-fase12",
               "id": "francescoseragni/ddbb-fase12", "titolo": "ddbb fase12"},
    "fase13": {"copione": "kaggle_fase13.py", "cartella": "kernel-fase13",
               "id": "francescoseragni/ddbb-fase13", "titolo": "ddbb fase13"},
    "fase14": {"copione": "kaggle_fase14.py", "cartella": "kernel-fase14",
               "id": "francescoseragni/ddbb-fase14", "titolo": "ddbb fase14"},
    "fase15": {"copione": "kaggle_fase15.py", "cartella": "kernel-fase15",
               "id": "francescoseragni/ddbb-fase15", "titolo": "ddbb fase15"},
}


def celle(testo: str) -> list[str]:
    """Le celle: testo prima del primo marcatore + una per marcatore."""
    righe = testo.splitlines(keepends=True)
    pezzi: list[list[str]] = [[]]
    for riga in righe:
        if re.match(r"^# --- cella \d", riga):
            pezzi.append([])
        pezzi[-1].append(riga)
    return ["".join(p).strip("\n") for p in pezzi if "".join(p).strip()]


def cella_ipynb(sorgente: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": sorgente.splitlines(keepends=True),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("fase", nargs="?", default="fase5", choices=sorted(FASI),
                    help="quale fase impacchettare (default: fase5)")
    argomenti = ap.parse_args()
    fase = argomenti.fase
    scelte = FASI[fase]

    copione = QUI / scelte["copione"]
    cartella = QUI / scelte["cartella"]
    notebook_nome = f"notebook-{fase}.ipynb"

    testo = copione.read_text(encoding="utf-8")
    parti = celle(testo)
    if len(parti) < 2:
        print("nessun marcatore '# --- cella' nel copione: niente da spezzare")
        return 1
    notebook = {
        "cells": [cella_ipynb(p) for p in parti],
        "metadata": {
            "kernelspec": {"display_name": "Python 3",
                           "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.11"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    meta = {
        "id": scelte["id"],
        "title": scelte["titolo"],
        "code_file": notebook_nome,
        "language": "python",
        "kernel_type": "notebook",
        "is_private": True,
        "enable_gpu": True,
        "enable_tpu": False,
        "enable_internet": True,
        "dataset_sources": [],
        "kernel_sources": [],
        "competition_sources": [],
        "model_sources": [],
    }
    cartella.mkdir(exist_ok=True)
    (cartella / notebook_nome).write_text(
        json.dumps(notebook, ensure_ascii=False, indent=1), encoding="utf-8")
    (cartella / "kernel-metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{fase}: {len(parti)} celle -> {cartella/notebook_nome}")
    for i, p in enumerate(parti, 1):
        prima = p.splitlines()[0][:70] if p.splitlines() else "(vuota)"
        print(f"  cella {i}: {len(p.splitlines()):4d} righe | {prima}")
    print(f"metadati: {cartella/'kernel-metadata.json'} (GPU on, Internet on)")
    print(f"per spingerlo: kaggle kernels push -p {cartella}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
