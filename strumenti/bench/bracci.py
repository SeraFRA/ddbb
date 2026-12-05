# -*- coding: utf-8 -*-
"""bracci.py — l'accoppiamento campione -> braccio. UNA fonte sola.

Il problema in una riga: un result di gBench e' una LISTA PIATTA di campioni, e
nessun campo dice "questo e' il task 7 nel braccio ddbb". L'unico modo di
saperlo e' l'ORDINE — che e' una convenzione del banco, non un dato. Finche'
quella convenzione vive in due copie (consumo.py e ripunteggia.py), la fase che
cambia il numero di bracci ne rompe una sola e il numero sbagliato esce lo
stesso. Quindi: la convenzione sta qui, una volta, e i due strumenti la leggono.

IL CONTRATTO (numerato: chi legge il codice trova questi numeri nei commenti).

  [B1] I BRACCI SI DERIVANO DAI DATI. G = quante categorie distinte compaiono
       nei sample_traces, nell'ordine in cui compaiono (la prima vista e' il
       primo braccio). Nessuna opzione, nessun elenco da tenere aggiornato a
       mano: la fase 5 aveva due bracci, la fase 6 ne avra' quattro nell'ordine
       context-full, ddbb, prefill, prefill+tools, e lo STESSO comando deve
       funzionare su entrambe senza che nessuno ricordi un flag.

  [B2] IL TASK k OCCUPA I CAMPIONI [k*G, (k+1)*G) della sequenza ordinata per
       sample_idx. E' la generalizzazione esatta di "2i = contesto pieno,
       2i+1 = ddbb": con G=2 ridiventa quella riga per riga.

  [B3] DENTRO OGNI GRUPPO LE CATEGORIE SONO TUTTE DIVERSE. Se non lo sono
       l'accoppiamento e' rotto: si solleva AccoppiamentoRotto e chi chiama
       esce con EXIT != 0. NON si indovina e non si "salta il campione strano":
       un confronto fra due campioni dello stesso braccio produrrebbe un numero
       verosimile e falso, che e' il peggior esito possibile qui.
       (G categorie distinte in un gruppo di G campioni implicano che il gruppo
       contiene ogni braccio esattamente una volta: la copertura non e' un
       secondo controllo, e' la stessa cosa.)

  [B4] SONO ERRORI ANCHE, e sempre con EXIT != 0: la sequenza vuota; un
       campione senza categoria (None o stringa vuota); un numero di campioni
       non multiplo di G. Il messaggio porta i numeri in chiaro — un errore che
       non dice dove, non si ripara.

  [B5] QUI NON SI GUARDA IL GOLD. Che i G campioni di un gruppo siano lo STESSO
       task e' un fatto del dato, e ciascuno strumento lo dichiara a modo suo
       (consumo.py scarta il gruppo e lo conta; ripunteggia.py confronta e
       basta). Questo modulo accoppia e nient'altro: mescolare le due
       responsabilita' e' esattamente il difetto della prima versione di
       consumo.py, che senza il controllo sul gold confrontava due task diversi
       e stampava una riga semplicemente assente.

CHI LO USA: strumenti/bench/consumo.py e strumenti/bench/ripunteggia.py.
Il righello (banco/righello.py) e' un'altra cosa e resta un'altra fonte: qui
non si decide se una risposta e' giusta, solo CHI va confrontato con CHI.
"""

from __future__ import annotations

#: il braccio che fa da misura: tutti gli altri si confrontano con lui.
RIFERIMENTO = "context-full"


class AccoppiamentoRotto(Exception):
    """[B3][B4] I campioni non si accoppiano: chi chiama deve uscire != 0."""


def accoppia(categorie):
    """[B1][B2] (bracci, gruppi) da una sequenza di categorie in ordine di idx.

    `categorie[i]` e' la categoria dell'i-esimo campione nell'ordine di
    sample_idx. Ritorna:

      bracci  — le categorie distinte, nell'ordine di prima comparsa [B1];
      gruppi  — un elenco per task, ognuno coi G indici (posizioni in
                `categorie`) dei suoi campioni, in ordine di braccio [B2].

    Solleva AccoppiamentoRotto nei casi [B3] e [B4]: sono errori dichiarati,
    non cose da aggiustare col buon senso.
    """
    # [B4] la sequenza vuota non ha bracci da derivare.
    if not categorie:
        raise AccoppiamentoRotto(
            "nessun campione: non c'e' niente da accoppiare")

    bracci = []
    for i, categoria in enumerate(categorie):
        # [B4] un campione senza categoria non si indovina.
        if categoria is None or categoria == "":
            raise AccoppiamentoRotto(
                f"campione {i} senza categoria: l'accoppiamento si deriva "
                f"dalle categorie, quindi una che manca e' un errore")
        # [B1] ordine di prima comparsa, non ordine alfabetico.
        if categoria not in bracci:
            bracci.append(categoria)
    g = len(bracci)

    # [B4] se non si divide in gruppi uguali, la coda non e' un task completo.
    if len(categorie) % g:
        raise AccoppiamentoRotto(
            f"{len(categorie)} campioni non si dividono in gruppi di {g} "
            f"bracci {bracci}: resto {len(categorie) % g}")

    gruppi = []
    for k in range(len(categorie) // g):
        gruppo = list(range(k * g, (k + 1) * g))
        viste = [categorie[i] for i in gruppo]
        # [B3] tutte diverse, o non e' un accoppiamento.
        if len(set(viste)) != g:
            raise AccoppiamentoRotto(
                f"task {k} (campioni {k * g}..{(k + 1) * g - 1}): categorie "
                f"ripetute {viste}: i campioni non sono accoppiati a "
                f"bracci diversi, e non lo indovino")
        gruppi.append(gruppo)
    return bracci, gruppi


def posto(categorie, gruppo, braccio):
    """[B2] La posizione del campione di `braccio` dentro `gruppo`, o None.

    None vuol dire "questo braccio non c'e' in questo task": chi chiama lo
    salta e lo dice, non lo sostituisce con un altro campione.
    """
    for i in gruppo:
        if categorie[i] == braccio:
            return i
    return None
