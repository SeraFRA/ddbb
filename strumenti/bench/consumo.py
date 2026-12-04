# -*- coding: utf-8 -*-
"""consumo.py — B1/K3: quanti byte di contesto costa un task, nei due bracci.

La domanda della preregistrazione (B4, "non ancora letta" fino a oggi) e' una
sola: **ddbb consuma meno contesto del braccio pieno, a parita' di cosa?** La
risposta comoda sarebbe "meno byte per task", che pero' e' una truffa: il
braccio che tace consuma zero e sbaglia tutto. Qui si misura tre volte, e la
seconda e' quella che conta.

  (1) BYTE PER TASK — quanto contesto il modello deve leggere per un task.
  (2) BYTE PER TASK RISOLTO — quanto costa un successo (costo / vittorie).
  (3) A PARITA' DI TASK — sui SOLI task che ddbb risolve, quanto spendono i due
      bracci. Il contesto pieno paga lo stesso prezzo anche quando sbaglia,
      quindi questo e' l'unico confronto onesto: la stessa domanda, gli stessi
      successi, il prezzo di ciascuno.

Cosa si conta, esattamente. Nei result di gBench ogni campione porta i
`messages` spediti e il `tool_loop_transcript` (i giri del loop, coi risultati
dei tool). Il contesto di una chiamata e':

    iniziale + tutto il transcript che la precede

e il costo vero di un task e' la SOMMA di quei contesti su tutti i giri, perche'
un'API rispedisce il contesto a ogni giro (e' il costo che il banco paga). Il
"byte_finale" e' invece la finestra che serve, l'altra domanda utile a chi ha
4k di contesto e vuole sapere se ci sta.

LIMITI DICHIARATI, in testa e non scoperti dopo:
- La moneta sono i BYTE, non i token: gBench non salva i prompt token per
  campione, e i byte sono l'unica cosa riproducibile senza il tokenizer del
  modello. Sono un proxy onesto (stesso testo, stesso modello) ma non sono la
  fattura.
- Il conto NON include gli schemi dei tool, che viaggiano a ogni richiesta ma
  non finiscono nei result: il braccio ddbb paga qualche centinaio di byte in
  piu' di quanto stampato, quindi il suo risparmio vero e' un po' MINORE.
- "Risolto" usa il righello riparato (banco/righello.py, date in qualunque
  grafia): e' lo stesso dei numeri in faccia, non un secondo giudice.
- Si misura quello che e' stato registrato: se un campo manca, la riga dice
  "assente" invece di essere riempita col buon senso.

Uso:
    python strumenti/bench/consumo.py                 # fase 4 e 5
    python strumenti/bench/consumo.py cartella [...]  # altro
"""

from __future__ import annotations

import glob
import json
import os
import sys

RADICE = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(RADICE, "banco"))
from righello import corretto_con_date  # noqa: E402


def byte_di(testo) -> int:
    return len(str(testo or "").encode("utf-8"))


def contexti(campione):
    """(cumulato, picco, finale, giri) — i byte di contesto di una corsa-campione.

    I giri sono le CHIAMATE al modello, non le voci del transcript. Una chiamata
    parte con l'iniziale piu' tutto cio' che la precede; e ce n'e' sempre una in
    piu' delle voci `assistant`, perche' l'ultima e' quella che legge l'ultimo
    risultato dei tool e scrive la risposta — ed e' proprio quella che, se non
    la conti, ti fa credere che il braccio con i tool costi zero. (Prima
    versione di questo script: contava solo i giri con un turno `assistant`
    dentro, e stampava 669 byte per task su un braccio che aveva appena letto
    una password da 8 byte e un payload da 300. Il numero era bello e falso.)
    """
    iniziale = sum(byte_di(m.get("content"))
                   for m in campione.get("messages") or [])
    contesti = []
    prima = iniziale
    for voce in campione.get("tool_loop_transcript") or []:
        if voce.get("role") == "assistant":
            contesti.append(prima)      # il contesto con cui parte quel giro
        prima += byte_di(voce.get("content"))
        for tc in voce.get("tool_calls") or []:
            prima += byte_di(json.dumps(tc.get("function") or {},
                                        ensure_ascii=False))
    contesti.append(prima)              # l'ultima chiamata: quella che risponde
    return sum(contesti), max(contesti), prima, len(contesti)


def raccogli(percorso):
    with open(percorso, encoding="utf-8") as f:
        dato = json.load(f)
    righe = []
    for c in sorted(dato.get("sample_traces") or [],
                    key=lambda x: x.get("sample_idx") or 0):
        cum, picco, fin, giri = contexti(c)
        risposta = c.get("response_text") or ""
        gold = c.get("gold_answer") or ""
        righe.append({
            "idx": c.get("sample_idx"),
            "gold": gold,
            "braccio": c.get("category"),
            "risolto": corretto_con_date(gold, risposta),
            "cum": cum,
            "picco": picco,
            "fin": fin,
            "giri": giri,
            "chiamate": c.get("tool_calls_executed") or 0,
            "uscita": byte_di(risposta),
        })
    return dato, righe


def mostra(nome, dato, righe):
    modello = dato.get("model_name") or os.path.basename(nome)
    print(f"\n{nome} / {modello}")
    print(f"  {'braccio':14s} {'n':>3s} {'risolti':>7s} {'media':>9s} "
          f"{'cumulati':>9s} {'picco':>8s} {'per task':>9s} {'per risolto':>11s}")
    tabella = {}
    for braccio in ("context-full", "ddbb"):
        gruppo = [r for r in righe if r["braccio"] == braccio]
        if not gruppo:
            continue
        n = len(gruppo)
        risolti = sum(1 for r in gruppo if r["risolto"])
        media = sum(r["cum"] for r in gruppo) // n
        picco = max(r["picco"] for r in gruppo)
        per_task = media
        per_risolto = (media * n // risolti) if risolti else -1
        tabella[braccio] = {"righe": gruppo, "n": n, "risolti": risolti,
                            "cum": sum(r["cum"] for r in gruppo),
                            "picco": picco}
        print(f"  {braccio:14s} {n:3d} {risolti:3d}/{n:<3d} {media:9,d} "
              f"{sum(r['cum'] for r in gruppo):9,d} {picco:8,d} "
              f"{per_task:9,d} {per_risolto:11,d}")

    # (3) a parita' di task: i soli task che il braccio ddbb risolve.
    # Le coppie sono adiacenti (2i = contesto pieno, 2i+1 = ddbb) e il gold
    # deve coincidere: senza il controllo sul gold, un accoppiamento per
    # indice sbagliato confronterebbe due task diversi e nessuno se ne
    # accorgerebbe — la prima versione di questo script lo faceva, e la riga
    # semplicemente non compariva.
    if "ddbb" in tabella and "context-full" in tabella:
        cont = {r["idx"]: r for r in tabella["context-full"]["righe"]}
        coppie = []
        for r in tabella["ddbb"]["righe"]:
            gemello = cont.get(r["idx"] - 1)
            if gemello is not None and gemello["gold"] == r["gold"]:
                coppie.append((gemello, r))
        print(f"  coppie accoppiate (gold identico): {len(coppie)}/48")
        risolti_ddbb = [(a, b) for a, b in coppie if b["risolto"]]
        if risolti_ddbb:
            a = sum(b["cum"] for _, b in risolti_ddbb)
            b = sum(g["cum"] for g, _ in risolti_ddbb)
            risparmio = 100.0 * (b - a) / b if b else 0.0
            print(f"  a parita' di compito ({len(risolti_ddbb)} task risolti da "
                  f"ddbb): ddbb {a:,d} byte | contesto {b:,d} byte | risparmio "
                  f"{risparmio:+.1f}%")
        perditempo = [r for r in tabella["ddbb"]["righe"]
                      if not r["risolto"] and r["cum"]]
        if perditempo:
            print(f"  sui {len(perditempo)} task che ddbb NON risolve butta "
                  f"comunque {sum(r['cum'] for r in perditempo):,d} byte")


def main(argv) -> int:
    cartelle = argv[1:] or [
        "gbench-study/colab-risultati/fase4/results-fase4",
        "gbench-study/colab-risultati/fase5/results-fase5",
    ]
    trovati = 0
    for cartella in cartelle:
        for percorso in sorted(glob.glob(
                os.path.join(RADICE, cartella, "*", "eval_ddbb_memory_*.json"))):
            dato, righe = raccogli(percorso)
            if not righe:
                continue
            mostra(f"{os.path.basename(cartella)}", dato, righe)
            trovati += 1
    if not trovati:
        print("nessun result trovato: le cartelle non contengono "
              "eval_ddbb_memory_*.json")
        return 1
    print("\nmoneta: BYTE utf-8 del contesto spedito (non token: vedi i limiti "
          "in testa). Il braccio ddbb paga in piu' gli schemi dei tool, che non "
          "sono nei result.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
