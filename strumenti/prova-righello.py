# -*- coding: utf-8 -*-
"""prova-righello.py — il gate del righello: 16 casi, soglia 16/16.

Perche' esiste. Fino al 2 dicembre il banco decideva "corretto" col confronto
letterale (`gold in risposta`), e in fase 5 su 50 campioni sbagliati 32 avevano
il valore esatto gia' nella risposta-tool: avevano scritto la data in prosa
("January 14, 2027") contro un gold ISO ("2027-01-14") e il righello li ha
contati sbagliati. Il numero era del righello, non del modello. Un righello
non si corregge una volta e si spera: si prova, a ogni push, in un secondo.

Il gate inchioda tre cose:
  (1) LA REGOLA — i casi qui sotto, ognuno col suo esito atteso (16/16), con
      la severita' che deve restare: un refuso in una password resta sbagliato;
  (2) LA FONTE SOLA — banco/righello.py e strumenti/bench/ripunteggia.py
      devono usare la STESSA funzione: identita' dell'oggetto, non uguaglianza
      di testo (due copie d'accordo per caso non sono una fonte sola);
  (3) LA CUCITURA — banco/ddbb_memory.py deve chiamare il modulo condiviso.
      Questo e' un controllo di FORMA (cerco il testo nel sorgente), perche'
      in CI gbench non c'e' e il plugin non e' importabile: lo dichiaro qui
      invece di far finta che sia una prova di sostanza.

Uscita 0 solo se tutto passa; altrimenti il conteggio dice quante sono rotte.
"""

from __future__ import annotations

import os
import sys

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RADICE, "banco"))
sys.path.insert(0, os.path.join(RADICE, "strumenti", "bench"))

import righello  # noqa: E402
import ripunteggia  # noqa: E402

#: (gold, risposta, atteso, perche')
CASI = [
    ("bvfkgdha", "Your password is bvfkgdha.",
     True, "una password si confronta letteralmente"),
    ("bvfkgdha", "Your password is bvkfgdha.",
     False, "un refuso in una password resta sbagliato"),
    ("john.smith@example.com", "It is john.smith@example.com",
     True, "una email si confronta letteralmente"),
    ("john.smith@example.com", "It is jon.smith@example.com",
     False, "una email con un refuso resta sbagliata"),
    ("2027-01-14", "It renews on 2027-01-14.",
     True, "la data ISO letterale: la regola di sempre"),
    ("2027-01-14", "The asana subscription will renew on January 14, 2027.",
     True, "IL CASO DEI 32: la data in prosa contro un gold ISO"),
    ("2027-01-14", "It renews on 14 January 2027.",
     True, "giorno prima del mese"),
    ("2027-01-14", "It renews on Jan 14, 2027.",
     True, "mese abbreviato"),
    ("2027-01-14", "It renews on January 14th, 2027.",
     True, "ordinale inglese"),
    ("2027-01-14", "It renews on 01/14/2027.",
     True, "numerica mese/giorno"),
    ("2027-01-14", "It renews on 14/01/2027.",
     True, "numerica giorno/mese (ambiguita' dichiarata: si accettano entrambe)"),
    ("2027-01-14", "It renews on January 15, 2027.",
     False, "un giorno di scarto resta sbagliato"),
    ("2027-01-14", "It renews on January 14, 2026.",
     False, "un anno di scarto resta sbagliato"),
    ("2027-01-14", "I could not find that key.",
     False, "nessuna data in risposta: sbagliato, non 'forse'"),
    ("2027-01-14", "",
     False, "risposta vuota"),
    ("", "2027-01-14",
     False, "gold vuoto: non si regala un punto"),
]


def main() -> int:
    errori = 0
    print(f"prova del righello: {len(CASI)} casi")

    for n, (gold, risposta, atteso, perche) in enumerate(CASI, 1):
        ottenuto = righello.corretto_con_date(gold, risposta)
        if ottenuto != atteso:
            errori += 1
            print(f"  [X] caso {n:2d}: atteso {atteso} ottenuto {ottenuto} "
                  f"({perche})")
    print(f"  regola: {len(CASI) - errori}/{len(CASI)} casi col verdetto "
          f"atteso")
    if errori:
        print(f"  FALLITO: {errori} casi su {len(CASI)} sbagliati")

    # (2) la fonte sola: due lettori, la STESSA funzione
    if (ripunteggia.corretto_con_date is righello.corretto_con_date
            and ripunteggia.corretto_a_mano is righello.corretto_a_mano):
        print("  fonte sola: banco e ripunteggia usano la stessa funzione")
    else:
        errori += 1
        print("  [X] fonte sola: ripunteggia.py ha una COPIA del righello")

    # (3) la cucitura del banco: controllo di forma, dichiarato
    with open(os.path.join(RADICE, "banco", "ddbb_memory.py"),
              encoding="utf-8") as f:
        banco = f.read()
    if "import righello" in banco and "righello.corretto_con_date(" in banco:
        print("  cucitura: banco/ddbb_memory.py chiama il righello condiviso")
    else:
        errori += 1
        print("  [X] cucitura: banco/ddbb_memory.py non usa il righello "
              "condiviso")

    if errori:
        print("ROSSO: il righello non tiene")
        return 1
    print("VERDE: il righello tiene (16 casi, una fonte sola)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
