# -*- coding: utf-8 -*-
"""prova-semantica.py — il lettore semantico si ricontrolla SENZA il modello.

Perche' esiste. `verdetti/semantica-120.json` e' l'estratto del braccio
`embedding`: le chiavi scelte e i byte iniettati, non i 384 numeri. La CI non
ha `torch` ne' un modello da 87 MB, e non deve averli: qui si RICALCOLANO
recall e byte dal corpus committato (`verdetti/baseline-120.json`) e dalle
risposte giuste, e se il ricalcolo non torna il processo esce != 0. Il modello
serve solo a rifare la *classifica*, e chi la vuole la rifa' con
`baseline.py --da-bank --semantica`.

Cosa PROMETTE (ogni riga e' una soglia numerata):

  (1) LA FORMA. L'estratto dichiara modello, dimensioni, parametri, 120
      domande e le tre larghezze 1/3/5; il corpus committato ha 120 entry. Se
      la taglia dichiarata non e' quella del corpus, il gate e' rosso: un
      confronto fra due taglie diverse e' un'illusione, non un numero.

  (2) LE LISTE ALLINEATE. Per ogni k: `trovato`, `byte` e `scelte` hanno una
      voce per domanda (soglia: 0 squilibri).

  (3) I BYTE, RICOSTRUITI DAL CORPUS. Per ogni domanda e ogni k, i byte
      dichiarati devono essere esattamente `sum(riga_entry(chiave, valore))`
      delle chiavi scelte — la STESSA funzione che usa il banco (`banco/
      lettori.py`). E' qui che un estratto inventato si sgretola: i byte non
      si possono aggiustare a occhio.

  (4) IL RECALL, RICOSTRUITO DALLE RISPOSTE. `trovato[i] == 1` deve valere
      esattamente quando una delle chiavi scelte porta il valore `gold` della
      domanda i (soglia: 0 incoerenze).

  (5) IL CONTROLLO NEGATIVO. Ogni `gold` deve esistere nel corpus (soglia:
      0 mancanti). Se una risposta giusta non e' nel corpus, il righello e'
      rotto e nessun recall e' leggibile.

  (6) I NUMERI CHE SI PUBBLICANO. La tabella in `docs/` e `BENCHMARK.md` cita
      recall e byte/task di questo braccio: qui sono costanti con il numero
      atteso, e il gate vuole quelli esatti. Cambia la fixture, cambia il
      numero: allora si aggiorna la tabella, e il gate lo impone invece di
      sperarlo.

Uso: python strumenti/prova-semantica.py
"""

import json
import os
import sys

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RADICE, "banco"))

from lettori import byte_di, riga_entry  # noqa: E402

VERDETTI = os.path.join(RADICE, "strumenti", "bench", "verdetti")
SEMANTICA = os.path.join(VERDETTI, "semantica-120.json")
CORPUS = os.path.join(VERDETTI, "baseline-120.json")

#: (6) i numeri pubblicati per il lettore semantico, a questa taglia.
PUBBLICATI = {
    "1": {"trovati": 120, "byte_task": 43},
    "3": {"trovati": 120, "byte_task": 130},
    "5": {"trovati": 120, "byte_task": 216},
}
SOGLIA_TASK = 120
SOGLIA_SQUILIBRI = 0
SOGLIA_BYTE_DIVERSI = 0
SOGLIA_RECALL_INCOERENTI = 0
SOGLIA_GOLD_MANCANTI = 0


def main() -> int:
    errori = 0
    for percorso in (SEMANTICA, CORPUS):
        if not os.path.isfile(percorso):
            print(f"  [X] manca {percorso}")
            print("ROSSO: senza estratti non si ricontrolla niente")
            return 1

    try:
        semantica = json.load(open(SEMANTICA, encoding="utf-8"))
        corpus = json.load(open(CORPUS, encoding="utf-8"))
    except (ValueError, OSError) as e:
        print(f"  [X] (0) un estratto non si legge: {e}")
        print("ROSSO: un estratto rotto non e' un numero, e' un guasto")
        return 1
    entrate = {c: v for c, v in corpus["corpus"]}
    domande = corpus["domande"]
    misure = semantica["misure"]

    # (1) la forma
    if not (semantica["task"] == len(domande) == SOGLIA_TASK
            and semantica["entry"] == len(entrate)
            and sorted(int(k) for k in misure) == [1, 3, 5]):
        errori += 1
        print(f"  [X] (1) forma: {semantica['task']} domande dichiarate, "
              f"{len(domande)} nel corpus, {len(entrate)} entry, "
              f"larghezze {sorted(misure)}")
    else:
        print(f"  [ok] (1) forma: {semantica['task']} domande, "
              f"{len(entrate)} entry, {semantica['modello']} "
              f"({semantica['dimensioni']} d, {semantica['parametri']} "
              f"parametri), larghezze 1/3/5")

    for k in sorted(misure, key=int):
        dato = misure[k]
        trovato, byte, scelte = dato["trovato"], dato["byte"], dato["scelte"]

        # (2) le liste allineate
        lunghezze = {len(trovato), len(byte), len(scelte), len(domande)}
        if len(lunghezze) != 1:
            errori += 1
            print(f"  [X] (2) k={k}: liste sbilanciate {sorted(lunghezze)}")
            continue

        # (3) i byte, ricostruiti dal corpus
        diversi = [i for i, chiavi in enumerate(scelte)
                   if byte[i] != sum(byte_di(riga_entry(c, entrate[c]))
                                     for c in chiavi)]
        if len(diversi) > SOGLIA_BYTE_DIVERSI:
            errori += 1
            print(f"  [X] (3) k={k}: {len(diversi)} domande con byte "
                  f"dichiarati diversi da quelli del corpus "
                  f"(la prima: {diversi[0] + 1})")
        else:
            print(f"  [ok] (3) k={k}: {len(byte)} byte list ricostruite dal "
                  f"corpus, 0 diverse")

        # (4) il recall, ricostruito dalle risposte
        incoerenti = []
        for i, chiavi in enumerate(scelte):
            valore = domande[i]["gold"]
            atteso = 1 if any(entrate[c].strip() == valore for c in chiavi) else 0
            if atteso != trovato[i]:
                incoerenti.append(i + 1)
        if len(incoerenti) > SOGLIA_RECALL_INCOERENTI:
            errori += 1
            print(f"  [X] (4) k={k}: {len(incoerenti)} domande con recall "
                  f"incoerente (la prima: {incoerenti[0]})")
        else:
            print(f"  [ok] (4) k={k}: recall ricostruito da {len(scelte)} "
                  f"liste di chiavi, 0 incoerenze")

        # (5) il controllo negativo: la risposta giusta esiste
        mancanti = [i + 1 for i, d in enumerate(domande)
                    if d["gold"] not in {v.strip() for v in entrate.values()}]
        if len(mancanti) > SOGLIA_GOLD_MANCANTI:
            errori += 1
            print(f"  [X] (5) k={k}: {len(mancanti)} risposte giuste non sono "
                  f"nel corpus")
        else:
            print(f"  [ok] (5) k={k}: ogni risposta giusta e' nel corpus")

        # (6) i numeri pubblicati
        trovati = sum(trovato)
        byte_task = round(sum(byte) / max(1, len(byte)))
        atteso = PUBBLICATI[k]
        if trovati != atteso["trovati"] or byte_task != atteso["byte_task"]:
            errori += 1
            print(f"  [X] (6) k={k}: misurato {trovati}/{len(byte)} a "
                  f"{byte_task} byte/task, pubblicato {atteso['trovati']}/"
                  f"{len(byte)} a {atteso['byte_task']} — la tabella va "
                  f"aggiornata o l'estratto e' di un'altra corsa")
        else:
            print(f"  [ok] (6) k={k}: {trovati}/{len(byte)} a {byte_task} "
                  f"byte/task, come pubblicato")

    print()
    if errori:
        print(f"ROSSO: {errori} promesse rotte nell'estratto semantico")
        return 1
    print("VERDE: il braccio semantico si ricontrolla dal corpus, senza "
          "modello: recall e byte sono un derivato, non un racconto")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
