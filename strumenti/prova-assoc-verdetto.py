# -*- coding: utf-8 -*-
"""prova-assoc-verdetto.py — il blocco [P13] si ricontrolla dai bit committati.

Perche' esiste. La tabella `[P13]` di BENCHMARK.md porta il numero che decide
una feature: senza associazione il pacco trova la chiave bersaglio **0 volte su
10**, con l'associazione **10 su 10**, e il modello passa da 0 a 8 risposte
giuste. Un numero cosi' non si scrive a mano e non si lascia senza gate: qui si
committa un estratto piccolo (`verdetti/fase12-assoc.json`: un bit per scena,
per braccio e per modello, piu' un bit per il pacco) e questo file RICALCOLA ogni
cella del testo. Nessuna GPU, nessun modello, nessun file grezzo.

Cosa PROMETTE (soglie numerate; il processo esce != 0 se una salta):

  (1) LA FORMA. L'estratto dichiara 10 scene e 30 note per ogni modello, e i tre
      bracci `sintattico`/`associato`/`contesto-pieno` per tutti. Un estratto
      con un modello in meno e' un estratto che mente per omissione.

  (2) IL PACCO. Per ogni braccio, la somma dei bit del pacco deve essere quella
      stampata in tabella: e' il numero che decide (0/10 contro 10/10).

  (3) LE RISPOSTE. Per ogni braccio e modello, giusti su 10 ricalcolati dai bit
      di `giusto`.

  (4) IL CONTROLLO NEGATIVO. Il braccio sintattico senza grafo deve avere il
      pacco a zero su TUTTE le scene: se il pacco porta il bersaglio anche senza
      associazione, la fixture ha una perdita e nessun numero di questa tabella
      e' leggibile (in locale lo verifica `strumenti/bench/prova-assoc.py`; qui
      si controlla il dato della corsa vera).

Uso:
  python strumenti/prova-assoc-verdetto.py            # controlla BENCHMARK.md
  python strumenti/prova-assoc-verdetto.py --estrai   # riscrive l'estratto dai
                                                      # result di Kaggle (a casa)
"""

import argparse
import glob
import io
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GREZZO = os.path.join(RADICE, "gbench-study", "colab-risultati", "fase12")
VERDETTI = os.path.join(RADICE, "strumenti", "bench", "verdetti")
ESTRATTO = os.path.join(VERDETTI, "fase12-assoc.json")
BENCHMARK = os.path.join(RADICE, "BENCHMARK.md")

BRACCI = ["sintattico", "associato", "contesto-pieno"]
#: le etichette della tabella in BENCHMARK.md (inglese) mappate sui bracci.
ETICHETTE = {"syntactic": "sintattico",
             "associated": "associato",
             "full context": "contesto-pieno"}
SOGLIA_SCENE = 10
SOGLIA_NOTE = 30
SOGLIA_SQUILIBRI = 0
SOGLIA_PACCO_SINTATTICO = 0


def estrai() -> int:
    """Riscrive l'estratto dai due result della corsa (a casa, una volta)."""
    file = sorted(glob.glob(os.path.join(GREZZO, "*", "eval_assoc_*.json")))
    if not file:
        print(f"ROSSO: nessun eval_assoc_*.json in {GREZZO}")
        return 1
    uscita = {"scene": None, "note": None, "modelli": {}}
    for percorso in file:
        with io.open(percorso, encoding="utf-8") as f:
            dato = json.load(f)
        nome = dato.get("modello") or os.path.basename(percorso)
        if uscita["scene"] is None:
            uscita["scene"] = dato.get("scene")
            uscita["note"] = dato.get("note")
        bracci = {}
        for arm, v in (dato.get("bracci") or {}).items():
            esiti = v.get("esiti") or []
            bracci[arm] = {
                "giusto": [1 if e.get("giusto") else 0 for e in esiti],
                "pacco": [1 if e.get("bersaglio_nel_pacco") else 0 for e in esiti],
            }
        uscita["modelli"][nome] = bracci
    os.makedirs(VERDETTI, exist_ok=True)
    with io.open(ESTRATTO, "w", encoding="utf-8", newline="") as f:
        json.dump(uscita, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write(chr(10))
    print(f"estratto: {ESTRATTO} ({os.path.getsize(ESTRATTO)} byte, "
          f"{len(uscita['modelli'])} modelli)")
    return 0


def _righe_tabella(testo: str, intestazione: str):
    righe = testo.splitlines()
    for i, riga in enumerate(righe):
        if riga.strip().startswith("| " + intestazione):
            fuori = []
            for successiva in righe[i + 2:]:
                if not successiva.strip().startswith("|"):
                    break
                fuori.append(successiva)
            return fuori
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="il gate del blocco [P13]")
    ap.add_argument("--estrai", action="store_true",
                    help="riscrive verdetti/fase12-assoc.json dai result grezzi")
    args = ap.parse_args(argv)
    if args.estrai:
        return estrai()

    if not os.path.isfile(ESTRATTO):
        print(f"  [X] manca {ESTRATTO}")
        print("ROSSO: senza estratto non si ricontrolla niente")
        return 1
    with io.open(ESTRATTO, encoding="utf-8") as f:
        dato = json.load(f)
    errori = 0
    modelli = sorted(dato["modelli"])

    # (1) la forma
    squilibrati = [(m, a) for m in modelli for a in BRACCI
                   if len(dato["modelli"][m].get(a, {}).get("giusto") or [])
                   != SOGLIA_SCENE
                   or len(dato["modelli"][m].get(a, {}).get("pacco") or [])
                   != SOGLIA_SCENE]
    if (dato.get("scene") != SOGLIA_SCENE or len(modelli) < 2
            or len(squilibrati) > SOGLIA_SQUILIBRI):
        errori += 1
        print(f"  [X] (1) forma: {dato.get('scene')} scene dichiarate, "
              f"{len(modelli)} modelli, {len(squilibrati)} bracci sbilanciati")
    else:
        print(f"  [ok] (1) forma: {SOGLIA_SCENE} scene, {dato.get('note')} note, "
              f"{len(modelli)} modelli, 3 bracci a testa")

    # (4) il controllo negativo, prima di leggere qualsiasi cosa
    pacchi = [sum(dato["modelli"][m]["sintattico"]["pacco"]) for m in modelli]
    if any(p > SOGLIA_PACCO_SINTATTICO for p in pacchi):
        errori += 1
        print(f"  [X] (4) il pacco sintattico porta il bersaglio "
              f"({pacchi}): la fixture perde, i numeri non si leggono")
    else:
        print(f"  [ok] (4) pacco sintattico a 0 su tutti i modelli {pacchi} "
              f"— nessuna perdita dalla fixture")

    with io.open(BENCHMARK, encoding="utf-8") as f:
        testo = f.read()
    righe = _righe_tabella(testo, "`[P13]`, 10 scenes")
    if righe is None:
        print("  [X] BENCHMARK.md: manca la tabella '`[P13]`, 10 scenes'")
        return 1

    visti = set()
    for riga in righe:
        celle = [c.strip() for c in riga.split("|")[1:-1]]
        if len(celle) != 4:
            errori += 1
            print(f"  [X] riga corta: {riga.strip()[:70]}")
            continue
        etichetta = celle[0].split(" — ")[0].replace("`", "").strip().lower()
        braccio = next((v for k, v in ETICHETTE.items() if etichetta.startswith(k)), None)
        if braccio is None:
            errori += 1
            print(f"  [X] etichetta sconosciuta: {celle[0]!r}")
            continue
        visti.add(braccio)
        # (2) il pacco, uguale per tutti i modelli (stessa fixture, stesso K)
        pacco_testo = celle[1].replace("*", "").strip()
        pacchi_estratto = [sum(dato["modelli"][m][braccio]["pacco"])
                           for m in modelli]
        if len(set(pacchi_estratto)) != 1:
            errori += 1
            print(f"  [X] {braccio}: pacchi diversi fra modelli "
                  f"{pacchi_estratto}")
        elif pacco_testo != f"{pacchi_estratto[0]}/{SOGLIA_SCENE}":
            errori += 1
            print(f"  [X] {braccio}: pacco nel testo {pacco_testo!r}, "
                  f"l'estratto dice {pacchi_estratto[0]}/{SOGLIA_SCENE}")
        else:
            print(f"  [ok] (2) {braccio}: pacco {pacco_testo} in tutti i modelli")
        # (3) le risposte, per modello
        for colonna, modello in ((2, "1.5B"), (3, "3B")):
            nome = next((m for m in modelli if modello in m), None)
            if nome is None:
                errori += 1
                print(f"  [X] {braccio}: nessun modello {modello} in estratto")
                continue
            giusti = sum(dato["modelli"][nome][braccio]["giusto"])
            cella = celle[colonna].replace("*", "").strip()
            if cella != f"{giusti}/{SOGLIA_SCENE}":
                errori += 1
                print(f"  [X] {braccio} {modello}: risposte nel testo "
                      f"{cella!r}, l'estratto dice {giusti}/{SOGLIA_SCENE}")
            else:
                print(f"  [ok] (3) {braccio} {modello}: {cella} risposte giuste")

    for braccio in BRACCI:
        if braccio not in visti:
            errori += 1
            print(f"  [X] {braccio}: misurato ma senza riga in tabella")

    print()
    if errori:
        print(f"ROSSO: {errori} promesse rotte nel blocco [P13]")
        return 1
    print("VERDE: il blocco [P13] si ricontrolla dai bit committati; il pacco "
          "senza associazione resta a zero")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
