# -*- coding: utf-8 -*-
"""semantica.py — il lettore SEMANTICO del banco: embeddings, non grammi.

PERCHE' ESISTE. Il prefill di ddbb ha due motori: la similarita' sintattica
(grammi posizionali, `prefetch.c`) e, da [P13], un'associazione appresa
dall'uso. Nessuno dei due e' **semantico**: "password di grafana" somiglia a
`secrets/password-grafana` perche' condivide lettere, e il ponte lingua-utente /
lingua-del-db lo fa `PONTE_TIPI`, scritto a mano. Finche' il banco non schiera
anche un lettore che capisce il significato, la frase "basta l'associazione
appresa dall'uso" e' un'opinione nostra: questo file e' il lettore che la
misura, e vive FUORI dal prodotto (`strumenti/bench/`, come tutto cio' che
misura).

IL MODELLO, PINNATO. `sentence-transformers/all-MiniLM-L6-v2`: 22.713.216
parametri, 384 dimensioni, mean pooling + normalizzazione L2 — la ricetta del
model card, non una variante nostra. E' il piu' piccolo lettore semantico che
il mondo considera serio: se nemmeno lui batte ddbb sui byte, il confronto e'
onesto; se lo batte, si scrive e si tiene.

COSA COSTA (e perche' conta piu' dei byte del prompt). Il nostro confronto
abituale e' a parita' di byte iniettati, e anche qui si contano quelli
(`byte_di(rendi(...))`, la stessa forma per tutti i lettori). Ma un lettore ha
anche un prezzo fisso che il prompt non vede: questo e' ~87 MB di pesi piu'
torch, e 120 entry x 384 float occupano 184 KB di vettori; ddbb e' un binario
da 135 KB che tiene tutto nell'arena. Il banco stampa i due numeri di fianco:
chi legge decide con che cosa sta comprando.

LIMITI, DETTI IN TESTA. Il documento da cercare e' `chiave + " " + valore`
(come bm25: stesso testo, stesso righello); il vettore delle entry e delle
domande si calcola una volta e si mette in cache fuori dal repo
(`gbench-study/vettori/`, gitignored) — la cache e' indicizzata dallo sha256 di
modello+testi, quindi non puo' mentire su quale testo ha vettorizzato. Un
pareggio di similarita' si rompe per indice, cosi' due giri danno la stessa
classifica. Non c'e' nessuna GPU: CPU, float32.
"""

from __future__ import annotations

import hashlib
import os
import sys

RADICE = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(RADICE, "banco"))

from lettori import byte_di, rendi  # noqa: E402

MODELLO = "sentence-transformers/all-MiniLM-L6-v2"
DIMENSIONI = 384
PARAMETRI = 22_713_216
CARTELLA_CACHE = os.path.join(RADICE, "gbench-study", "vettori")

#: il lotto di codifica: 32 testi per passata tiene la RAM piatta e non
#: cambia il risultato (le vettorizzazioni sono indipendenti fra loro).
LOTTO = 32


def _encoder():
    """(tokenizer, modello) in eval, CPU. Import qui: la CI non li ha."""
    from transformers import AutoModel, AutoTokenizer

    tokenizzatore = AutoTokenizer.from_pretrained(MODELLO)
    modello = AutoModel.from_pretrained(MODELLO)
    modello.eval()
    return tokenizzatore, modello


def _sha(testi) -> str:
    digest = hashlib.sha256(MODELLO.encode("utf-8"))
    for testo in testi:
        digest.update(b"\x00")
        digest.update(str(testo).encode("utf-8"))
    return digest.hexdigest()[:32]


def vettori(testi, usa_cache: bool = True, cartella: str = ""):
    """La matrice (n, 384) dei vettori L2-normalizzati, con cache su disco.

    La cache e' un `.npz` il cui nome e' lo sha256 di modello + testi: se il
    testo cambia, cambia il file, e non c'e' modo di leggere vettori di un
    testo che non e' quello di oggi.
    """
    import numpy as np

    testi = [str(t) for t in testi]
    cartella = cartella or CARTELLA_CACHE
    os.makedirs(cartella, exist_ok=True)
    percorso = os.path.join(cartella, _sha(testi) + ".npz")
    if usa_cache and os.path.isfile(percorso):
        with np.load(percorso) as dato:
            matrice = dato["v"]
        if matrice.shape == (len(testi), DIMENSIONI):
            return matrice

    import torch

    tokenizzatore, modello = _encoder()
    pezzi = []
    with torch.no_grad():
        for inizio in range(0, len(testi), LOTTO):
            lotto = testi[inizio:inizio + LOTTO]
            presi = tokenizzatore(lotto, padding=True, truncation=True,
                                  max_length=256, return_tensors="pt")
            uscita = modello(**presi)
            # mean pooling sulla maschera: la ricetta di all-MiniLM
            maschera = presi["attention_mask"].unsqueeze(-1).to(
                uscita.last_hidden_state.dtype)
            somma = (uscita.last_hidden_state * maschera).sum(dim=1)
            conta = maschera.sum(dim=1).clamp(min=1e-9)
            pezzi.append((somma / conta).numpy())
    matrice = np.concatenate(pezzi, axis=0).astype("float32")
    norme = np.linalg.norm(matrice, axis=1, keepdims=True)
    matrice = matrice / np.maximum(norme, 1e-12)
    with open(percorso + ".tmp", "wb") as f:
        np.savez(f, v=matrice, modello=np.array([MODELLO]))
    os.replace(percorso + ".tmp", percorso)
    return matrice


def classifica(entrate, domande, vettori_entrate=None):
    """Per ogni domanda, gli indici delle entry in ordine di similarita'.

    Una matrice di similarita' (domande x entry) calcolata una volta: poi ogni
    k legge la stessa classifica, ed e' per questo che k=1, 3, 5 costano una
    codifica sola.
    """
    entrate = list(entrate)
    domande = list(domande)
    if vettori_entrate is None:
        vettori_entrate = vettori([f"{c} {v}" for c, v in entrate])
    vettori_domande = vettori(domande)
    similarita = vettori_domande @ vettori_entrate.T      # gia' normalizzati
    ordini = []
    for riga in similarita:
        ordini.append(sorted(range(len(entrate)),
                             key=lambda i: (-float(riga[i]), i)))
    return ordini


def braccio_embedding(entrate, domande, k):
    """Il braccio nel contratto del banco: (scelte, byte) per ogni domanda.

    Stessa forma degli altri lettori: `[(chiave, valore), ...]` e i byte della
    riga iniettata. Nessuna soglia: si prendono i primi k, come bm25 e fts5.
    """
    entrate = list(entrate)
    ordini = classifica(entrate, domande)
    risultati = [[entrate[i] for i in ordine[:k]] for ordine in ordini]
    return risultati, [byte_di(rendi(r)) for r in risultati]
