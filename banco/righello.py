# -*- coding: utf-8 -*-
"""righello.py — come si decide se una risposta e' giusta. UNA fonte sola.

Il confronto nasce letterale: `gold in risposta`. Va bene per una password,
non per una data — un modello che risponde "The Asana subscription will renew
on January 14, 2027" ha risposto GIUSTO contro il gold "2027-01-14", e il
confronto letterale lo conta sbagliato. Misurato in fase 5: su 50 campioni
sbagliati in tre modelli, 32 avevano il valore esatto gia' nella risposta-tool
e hanno risposto in prosa. Quindi il numero che si leggeva non era (solo) il
modello: era il righello.

LA REGOLA (una, e questa):

  corretto  =  il gold compare letteralmente nella risposta      (regola di
               sempre, invariata per password, chiavi, nomi),  OPPURE
               il gold e' una data (YYYY-MM-DD) e la risposta nomina
               lo stesso giorno in un'altra forma ("January 14, 2027",
               "14 January 2027", "01/14/2027", "14/01/2027").

Le date sono l'unico caso in cui la parafrasi e' legittima: un valore e' un
valore, ma una data ha piu' grafie. Tutto il resto resta severo — un refuso in
una password resta sbagliato.

QUESTA FUNZIONE NON SI MIGLIORA QUI. E' la regola con cui sono stati
ri-punteggiati e pubblicati i numeri di fase 4 e 5 (43,75 / 87,50 / 91,67
contro 79,17 / 83,33 / 91,67). Cambiarla cambia la storia pubblicata: se
serve una regola nuova, si aggiunge una funzione nuova e ogni tabella dice
da quale righello viene.

DUE LETTORI, UNA REGOLA:
  - banco/ddbb_memory.py            `_eval` del banco (il punteggio che si
                                    stampa nella corsa);
  - strumenti/bench/ripunteggia.py  il ri-punteggio dei result gia' salvati.
Il gate strumenti/prova-righello.py inchioda che sia la STESSA funzione.
"""

from __future__ import annotations

import re

MESI = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"])}
# Le abbreviazioni si DERIVANO dai nomi interi: il valore e' quello, non un
# secondo conteggio. La prima versione (2 dicembre) faceva `i + 1` sul valore
# gia' numerato, e cosi' "jan" finiva su FEBBRAIO: un "Jan 14, 2027" poteva
# far passare per corretto un gold del 14 febbraio, e un "Jan" vero non
# passava mai. Trovato dal gate strumenti/prova-righello.py, non in
# produzione: e' la ragione per cui il gate esiste.
MESI.update({m[:3]: v for m, v in list(MESI.items())})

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
