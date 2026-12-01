# -*- coding: utf-8 -*-
"""costruisci-kernel-fase3.py — dal copione .py al kernel Kaggle.

Il copione della fase 3 (kaggle_fase3.py) e' scritto per essere letto e
incollato a mano; qui si fa il passo in piu': si spezza in CELLE sui
marcatori `# --- cella ...`, si costruisce un .ipynb valido e si scrive
il kernel-metadata.json che Kaggle vuole accanto.

Il kernel e' NUOVO (`ddbb-fase3`) e non tocca `ddbb-benchmark`, dove
vivono i risultati delle fasi 1 e 2: sovrascrivere quel notebook
significherebbe perdere il confronto.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

QUI = Path(__file__).resolve().parent
COPIONE = QUI / "kaggle_fase3.py"
CARTELLA = QUI / "kernel-fase3"
NOME_KERNEL = "francescoseragni/ddbb-fase3"
TITOLO = "ddbb fase3"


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
    testo = COPIONE.read_text(encoding="utf-8")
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
        "id": NOME_KERNEL,
        "title": TITOLO,
        "code_file": "notebook-fase3.ipynb",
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
    CARTELLA.mkdir(exist_ok=True)
    (CARTELLA / "notebook-fase3.ipynb").write_text(
        json.dumps(notebook, ensure_ascii=False, indent=1), encoding="utf-8")
    (CARTELLA / "kernel-metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(parti)} celle -> {CARTELLA/'notebook-fase3.ipynb'}")
    for i, p in enumerate(parti, 1):
        prima = p.splitlines()[0][:70] if p.splitlines() else "(vuota)"
        print(f"  cella {i}: {len(p.splitlines()):4d} righe | {prima}")
    print(f"metadati: {CARTELLA/'kernel-metadata.json'} (GPU on, Internet on)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
