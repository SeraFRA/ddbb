#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fase13.py — i verdetti della FASE 13 (500 task, tre modelli): dal grezzo
ai numeri di BENCHMARK.md, con l'estratto committato e il gate che li ricalcola.

PERCHE' ESISTE. La regola del repo (AGENTS.md): «un numero scritto a mano e'
un derivato senza gate». La fase 13 ha prodotto 7500 generazioni su Kaggle;
i grezzi (~48 MB) stanno in `gbench-study/`, gitignorato. Qui si estrae il
minimo che basta a *ricontrollare ogni numero pubblicato*: per ogni modello,
ogni domanda, ogni braccio, UN bit di correctness (giusto/sbagliato), UN bit
di rifiuto e un TERZO bit «giusto ma rifiutato» (correctness E rifiuto: i
rifiuti che il righello gold-in-risposta ha contato come giusti) —
3 modelli x 500 task x 5 bracci x 3 bit. Da quei bit si ricalcolano
l'accuratezza come la conta il banco e quella senza i giusti-ma-rifiutati,
le coppie discordanti, il p esatto di McNemar e il conto dei rifiuti; il
gate li confronta con le tabelle di BENCHMARK.md, soglia per soglia, ed esce
1 se anche una sola cella diverge.

USO
  python strumenti/bench/fase13.py estrai       # grezzo -> verdetti/fase13.json
  python strumenti/bench/fase13.py controlla    # estratto + BENCHMARK.md -> verdetto
  python strumenti/bench/fase13.py controlla --estratto /tmp/copia.json
      # il giro del mutants: il gate deve diventare ROSSO su una copia
      # dell'estratto con un bit flippato, fuori dall'albero.

CONTRATTI VERIFICATI IN estrai (si fallisce ad alta voce, non si indovina)
  - il braccio di un campione e' `source_sample_idx % 5` NELL'ORDINE di
    BRACCI qui sotto (context-full, ddbb, bm25, fts5, ddbb-prefill): e' il
    contratto della preregistrazione §1, qui si VERIFICA su ogni campione;
  - la domanda e' `source_sample_idx // 5`: 500 gruppi, ognuno con tutti e
    cinque i bracci e la STESSA gold_answer;
  - 2500 campioni per modello, 500 per braccio (H7 della preregistrazione).

UNA FONTE SOLA. Il bit di rifiuto e' `verdetti.e_rifiuto` (la regex dichiarata
in verdetti.py, la stessa della colonna «of which apologies» della fase 12);
il TERZO bit e' la congiunzione dei primi due (correctness E rifiuto) e il
gate ne verifica la coerenza su OGNI campione; il p esatto di McNemar e'
`verdetti.mcnemar_esatto`; il parsing delle celle e' quello di verdetti.py.
Qui non si ridefinisce niente.

GLI AGGREGATI NELL'ESTRATTO (rigenerati dal medesimo comando, non a mano)
  - failed_requests, campioni: da testa del run grezzo (H7);
  - rifiuti_con_gold_nel_prompt[braccio]: quanti rifiuti hanno la gold_answer
    GIA' nel prompt utente — la misura dell'onesta' («il modello aveva la
    nota giusta davanti e ha risposto scusa»);
  - rifiuti_senza_scusa[braccio]: quanti rifiuti della regex dichiarata NON
    contengono alcuna parola di scusa («sorry»): sono i falsi positivi del
    pattern (non-risposte verbose che matchano "cannot provide"), contati
    perche' la nota onesta pubblicata su di loro sia un numero con il gate,
    non un'affermazione a occhio;
  - giusti_ma_rifiutati_con_gold[braccio]: quanti dei campioni «giusto ma
    rifiutato» (terzo bit) citano la gold_answer nel response_text — la
    misura del righello gold-in-risposta che li ha contati come giusti,
    distinta da rifiuti_con_gold_nel_prompt (gold gia' nel prompt).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(os.path.dirname(QUI))
if QUI not in sys.path:
    sys.path.insert(0, QUI)

import verdetti  # una fonte sola: e_rifiuto, mcnemar_esatto, coppie, numero...

#: l'ordine dei bracci E' il contratto idx % 5: non si cambia senza rigenerare
#: l'estratto e riscrivere la preregistrazione.
BRACCI = ["context-full", "ddbb", "bm25", "fts5", "ddbb-prefill"]

GREZZO = os.path.join(RADICE, "gbench-study", "colab-risultati",
                      "fase13", "results-fase13")
ESTRATTO = os.path.join(QUI, "verdetti", "fase13.json")
BENCHMARK = os.path.join(RADICE, "BENCHMARK.md")

#: le taglie dei tre modelli, nell'ordine delle colonne delle tabelle
TAGLIE = ("0.5B", "1.5B", "3B")

#: le Soglie, numerate e dichiarate in testa (AGENTS.md: il confronto senza
#: soglia non e' un gate).
TOLLERANZA_ACC = 0.05        # punti percentuali: la cella pubblica 1 decimale
TOLLERANZA_DELTA = 0.05      # punti: il delta pubblicato ha 1 decimale
SOGLIA_H5_PUNTI = 5.0        # preregistrazione §5 H5: differenza reale solo se
SOGLIA_H5_P = 0.05           #   >= 5 punti E p esatto di McNemar < 0,05
SOGLIA_H6_RIFIUTI = 10.0     # preregistrazione §5 H6: rifiuti <= 10% dovunque
ATTESI_CAMPIONI = 2500       # H7: 500 task x 5 bracci per modello
ATTESO_FAILED = 0            # H7: failed_requests = 0 su tutti e tre

#: le parole di scusa: cio' che distingue uno scusa vera da un falso positivo
#: del pattern dichiarato (vedi rifiuti_senza_scusa sopra).
SCUSA = re.compile(r"sorry", re.I)

#: i confronti pubblicati nella tabella dei delta, nell'ordine delle righe:
#: (braccio della riga, braccio di riferimento). La cella e' «vince il primo /
#: vince il secondo».
CONFRONTI = [("bm25", "ddbb"), ("fts5", "ddbb"), ("ddbb-prefill", "ddbb"),
             ("context-full", "ddbb"), ("ddbb-prefill", "bm25")]


# ---------------------------------------------------------------- estrazione

def _oro_nel_prompt(traccia) -> bool:
    """1 se la gold_answer compare in un messaggio utente del campione."""
    gold = str(traccia.get("gold_answer") or "")
    if not gold:
        return False
    for m in (traccia.get("messages") or []):
        if isinstance(m, dict) and m.get("role") == "user":
            if gold in str(m.get("content") or ""):
                return True
    return False


def _oro_nella_risposta(traccia) -> bool:
    """1 se la gold_answer compare nel response_text del campione: e' la
    misura del righello gold-in-risposta («un rifiuto che cita la gold viene
    contato giusto»), distinta da _oro_nel_prompt (gold gia' nel prompt)."""
    gold = str(traccia.get("gold_answer") or "")
    if not gold:
        return False
    return gold in str(traccia.get("response_text") or "")


def estrai_modello(percorso):
    """Un run grezzo -> il blocco del modello per l'estratto.

    Ogni contratto strutturale si VERIFICA: se il motore dei run cambiasse
    l'ordine dei bracci o mescolasse le domande, qui si fermo' invece di
    produrre coppie inventate.
    """
    with open(percorso, encoding="utf-8") as f:
        j = json.load(f)
    tracce = j.get("sample_traces") or []
    if not tracce:
        raise SystemExit(f"ROSSO: {percorso}: nessun sample_traces")
    modello = j.get("model_name") or verdetti.modello_del_file(percorso)

    # contratto del braccio: idx % 5 nell'ordine di BRACCI, su OGNI campione
    for t in tracce:
        idx = t.get("source_sample_idx")
        if not isinstance(idx, int) or not 0 <= idx < len(tracce):
            raise SystemExit(f"ROSSO: {percorso}: source_sample_idx "
                             f"{idx!r} fuori range")
        if t.get("category") != BRACCI[idx % len(BRACCI)]:
            raise SystemExit(
                f"ROSSO: {percorso}: all'indice {idx} il braccio e' "
                f"{t.get('category')!r} e non {BRACCI[idx % len(BRACCI)]!r}: "
                f"il contratto idx % 5 non regge, non si estrae nulla")

    # contratto della domanda: idx // 5, gruppi completi, stessa gold
    gruppi = {}
    for t in tracce:
        gruppi.setdefault(t["source_sample_idx"] // len(BRACCI), {})[
            t["category"]] = t
    if len(gruppi) * len(BRACCI) != len(tracce):
        raise SystemExit(f"ROSSO: {percorso}: {len(tracce)} campioni non "
                         f"formano gruppi completi da {len(BRACCI)}")
    domande, rifiuti, giusti_ma_rifiutati = [], [], []
    gold_nel_prompt = {b: 0 for b in BRACCI}
    senza_scusa = {b: 0 for b in BRACCI}
    gm_r_con_gold = {b: 0 for b in BRACCI}
    for q in sorted(gruppi):
        gruppo = gruppi[q]
        if set(gruppo) != set(BRACCI):
            raise SystemExit(f"ROSSO: {percorso}: la domanda {q} non ha tutti "
                             f"i bracci ({sorted(gruppo)})")
        ori = {str(t.get("gold_answer")) for t in gruppo.values()}
        if len(ori) != 1:
            raise SystemExit(f"ROSSO: {percorso}: la domanda {q} ha gold "
                             f"diverse {sorted(ori)}: non e' la stessa domanda")
        riga_domande = [1 if gruppo[b].get("is_correct") else 0
                        for b in BRACCI]
        domande.append(riga_domande)
        riga_rifiuti = []
        riga_gm_r = []
        for i, b in enumerate(BRACCI):
            t = gruppo[b]
            r = verdetti.e_rifiuto(t)
            riga_rifiuti.append(r)
            # il TERZO bit: giusto E rifiuto — il rifiuto che il righello
            # gold-in-risposta ha contato come giusto
            gm = 1 if (riga_domande[i] and r) else 0
            riga_gm_r.append(gm)
            if gm and _oro_nella_risposta(t):
                gm_r_con_gold[b] += 1
            if r:
                if _oro_nel_prompt(t):
                    gold_nel_prompt[b] += 1
                if not SCUSA.search(str(t.get("response_text") or "")):
                    senza_scusa[b] += 1
        rifiuti.append(riga_rifiuti)
        giusti_ma_rifiutati.append(riga_gm_r)

    return modello, {
        "failed_requests": j.get("failed_requests"),
        "campioni": len(tracce),
        "domande": domande,
        "rifiuti": rifiuti,
        "giusti_ma_rifiutati": giusti_ma_rifiutati,
        "rifiuti_con_gold_nel_prompt": gold_nel_prompt,
        "rifiuti_senza_scusa": senza_scusa,
        "giusti_ma_rifiutati_con_gold": gm_r_con_gold,
    }


def estrai() -> int:
    if not os.path.isdir(GREZZO):
        raise SystemExit(
            f"ROSSO: manca {GREZZO}: i run grezzi non ci sono su questa "
            f"macchina.\n       L'estratto committato basta al gate; "
            f"rigenerarlo vuole i risultati di Kaggle.")
    modelli = {}
    for nome in sorted(os.listdir(GREZZO)):
        cartella = os.path.join(GREZZO, nome)
        if not os.path.isdir(cartella):
            continue
        run = sorted(f for f in os.listdir(cartella)
                     if re.match(r"eval_ddbb_baseline_.+_remote-endpoint\.json$", f))
        if len(run) != 1:
            raise SystemExit(f"ROSSO: {cartella}: attesi 1 run grezzo, "
                             f"trovati {len(run)}")
        modello, dati = estrai_modello(os.path.join(cartella, run[0]))
        if modello in modelli:
            raise SystemExit(f"ROSSO: due run per lo stesso modello {modello}")
        modelli[modello] = dati
        giuste = {b: sum(r[i] for r in dati["domande"])
                  for i, b in enumerate(BRACCI)}
        print(f"[ok] {modello}: {dati['campioni']} campioni, "
              f"failed_requests={dati['failed_requests']}, "
              f"giuste {giuste}")
    if not modelli:
        raise SystemExit("ROSSO: nessun run estratto")
    uscita = {
        "fase": "fase13",
        "descrizione": "verdetti della fase 13: 500 task x 5 bracci x 3 "
                       "modelli; tre bit per domanda e braccio (correctness, "
                       "rifiuto, giusto-ma-rifiutato), piu' gli aggregati "
                       "dichiarati in testa a fase13.py",
        "bracci": BRACCI,
        "accoppiamento": "domanda = source_sample_idx // 5; braccio = "
                         "source_sample_idx % 5 nell'ordine di 'bracci' "
                         "(verificato su ogni campione in estrai)",
        "modelli": modelli,
    }
    os.makedirs(os.path.dirname(ESTRATTO), exist_ok=True)
    with open(ESTRATTO, "w", encoding="utf-8") as f:
        json.dump(uscita, f, separators=(",", ":"))
        f.write("\n")
    print(f"[ok] estratto: {ESTRATTO} ({os.path.getsize(ESTRATTO)} byte, "
          f"{len(modelli)} modelli)")
    return 0


# ------------------------------------------------------------------ il gate

def formato_p(p):
    """Come si pubblica una p: soglia quando e'tiny, due decimali altrimenti.

    La regola e' qui (una fonte sola): il gate parse la cella con _parse_p e
    applica la stessa tolleranza (mezzo unita' dell'ultima cifra stampata).
    """
    if p < 1e-10:
        return "p < 1e−10"
    if p < 0.001:
        return "p < 0.001"
    if p >= 0.995:
        return "p = 1"
    return f"p = {p:.2f}"


def _meno(s):
    """Il meno tipografico, come il resto di BENCHMARK.md."""
    return s.replace("-", "−")


def tabelle(estratto):
    """Le tre tabelle della sezione, stampate dai bit committati.

    Il testo che si committa in BENCHMARK.md e' QUESTO output: il gate
    `controlla` lo rilegge e lo confronta con gli stessi bit, cosi' una
    cella non si scrive a mano nemmeno la prima volta.
    """
    modelli = {taglia: _modello_per_taglia(estratto, taglia)
               for taglia in TAGLIE}
    etichette = {
        "context-full": "`context-full` — the 501 notes in the prompt",
        "ddbb": "`ddbb` — two verbs, the model asks",
        "bm25": "`bm25` — Okapi, injected",
        "fts5": "`fts5` — SQLite, injected",
        "ddbb-prefill": "`ddbb-prefill` — the engine injected, no tools",
    }
    righe = []
    righe.append("| phase 13, 500 tasks, one corpus | " +
                 " | ".join(f"{t} acc | {t} solved" for t in TAGLIE) + " |")
    righe.append("|---|" + "---|" * (2 * len(TAGLIE)))
    for b in BRACCI:
        celle = []
        for t in TAGLIE:
            giuste, n = _giuste(estratto, modelli[t])
            celle.append(f"{verdetti.percentuale(giuste[b], n):.1f}%")
            celle.append(f"{giuste[b]}/{n}")
        righe.append(f"| {etichette[b]} | " + " | ".join(celle) + " |")
    righe.append("")
    righe.append("| phase 13, paired comparisons, 500 tasks | " +
                 " | ".join(TAGLIE) + " |")
    righe.append("|---|" + "---|" * len(TAGLIE))
    for a, b in CONFRONTI:
        celle = []
        for t in TAGLIE:
            modello = modelli[t]
            v = estratto["modelli"][modello]
            giuste, n = _giuste(estratto, modello)
            va, vb = verdetti.coppie(v["domande"], BRACCI, a, b)
            p = verdetti.mcnemar_esatto(va, vb)
            delta = 100.0 * (giuste[a] - giuste[b]) / n
            verdetto = _verdetto_h5(delta, p)
            celle.append(f"{va} / {vb}, {_meno(f'{delta:+.1f}')} pt, "
                         f"{formato_p(p)}, {verdetto}")
        righe.append(f"| `{a}` vs `{b}` | " + " | ".join(celle) + " |")
    righe.append("")
    righe.append("| phase 13, refusals, 500 tasks | " +
                 " | ".join(TAGLIE) + " |")
    righe.append("|---|" + "---|" * len(TAGLIE))
    for b in BRACCI:
        celle = [str(_rifiuti(estratto, modelli[t])[b]) for t in TAGLIE]
        righe.append(f"| {etichette[b]} | " + " | ".join(celle) + " |")
    righe.append("")
    righe.append("| phase 13, two rulers on the same bits, 500 tasks | " +
                 " | ".join(f"{t} bench | {t} without" for t in TAGLIE) + " |")
    righe.append("|---|" + "---|" * (2 * len(TAGLIE)))
    for b in BRACCI:
        celle = []
        for t in TAGLIE:
            giuste, n = _giuste(estratto, modelli[t])
            gm = _giusti_ma_rifiutati(estratto, modelli[t])
            celle.append(f"{verdetti.percentuale(giuste[b], n):.1f}%")
            celle.append(f"{verdetti.percentuale(giuste[b] - gm[b], n):.1f}%")
        righe.append(f"| {etichette[b]} | " + " | ".join(celle) + " |")
    return "\n".join(righe)


def _modello_per_taglia(estratto, taglia):
    for nome in estratto["modelli"]:
        if taglia in nome:
            return nome
    return None


def _giuste(estratto, modello):
    """{braccio: quante giuste} e n domande, dai bit committati."""
    v = estratto["modelli"][modello]
    domande = v["domande"]
    return ({b: sum(r[i] for r in domande) for i, b in enumerate(BRACCI)},
            len(domande))


def _rifiuti(estratto, modello):
    v = estratto["modelli"][modello]
    return {b: sum(r[i] for r in v["rifiuti"]) for i, b in enumerate(BRACCI)}


def _giusti_ma_rifiutati(estratto, modello):
    """{braccio: quanti campioni sono giusti E rifiuti}, dal terzo bit."""
    v = estratto["modelli"][modello]
    return {b: sum(r[i] for r in v["giusti_ma_rifiutati"])
            for i, b in enumerate(BRACCI)}


def _verdetto_h5(delta_punti, p):
    """La regola di lettura preregistrata (H5), applicata ai numeri."""
    if abs(delta_punti) >= SOGLIA_H5_PUNTI and p < SOGLIA_H5_P:
        return "real"
    return "not relevant"


def _parse_delta(cella):
    """'−19.2 pt' / '+18.2 pt' -> -19.2 / 18.2; None se non leggibile."""
    m = re.match(r"^\s*([+\-\u2212])\s*(\d+(?:\.\d+)?)\s*pt\s*$", cella)
    if not m:
        return None
    segno = -1.0 if m.group(1) in ("-", "\u2212") else 1.0
    return segno * float(m.group(2))


def _parse_p(cella):
    """'p < 1e−10' -> ('<', 1e-10, 0); 'p = 0.60' -> ('=', 0.60, 2).

    Il terzo valore e' quanti decimali ha la base pubblicata: la tolleranza
    del confronto e' mezzo unita' dell'ultima cifra stampata, non un margine
    che assorbe divergenze vere.
    """
    m = re.search(r"p\s*(<|=)\s*(\d+(?:\.(\d+))?)\s*(?:e\s*([−-]?\s*\d+))?",
                  cella)
    if not m:
        return None
    segno = m.group(1)
    base = m.group(2)
    decimali = len(m.group(3) or "")
    valore = float(base)
    if m.group(4):
        esponente = m.group(4).replace(" ", "").replace("−", "-")
        valore = float(f"{base}e{esponente}")
    return segno, valore, decimali


def _controlla_struttura(estratto, problemi):
    """L'estratto stesso deve essere quello che dichiara di essere."""
    if estratto.get("bracci") != BRACCI:
        problemi.append(f"fase13: l'estratto dichiara i bracci "
                        f"{estratto.get('bracci')}, attesi {BRACCI}")
    for taglia in TAGLIE:
        modello = _modello_per_taglia(estratto, taglia)
        if modello is None:
            problemi.append(f"fase13: nessun modello {taglia} nell'estratto")
            continue
        v = estratto["modelli"][modello]
        for campo in ("domande", "rifiuti", "giusti_ma_rifiutati"):
            righe = v.get(campo) or []
            if len(righe) != 500:
                problemi.append(f"fase13 {modello}: {campo} ha {len(righe)} "
                                f"righe, attese 500")
            for i, r in enumerate(righe):
                if len(r) != len(BRACCI) or any(x not in (0, 1) for x in r):
                    problemi.append(f"fase13 {modello}: {campo}[{i}] non e' "
                                    f"una riga di {len(BRACCI)} bit")
                    break
        # il terzo bit deve essere la congiunzione dei primi due, campione
        # per campione: un estratto che la viola non e' coerente con se stesso
        d = v.get("domande") or []
        r = v.get("rifiuti") or []
        g = v.get("giusti_ma_rifiutati") or []
        for i, (rd, rr, rg) in enumerate(zip(d, r, g)):
            if min(len(rd), len(rr), len(rg)) < len(BRACCI):
                break  # riga malformata: gia' segnalata dal giro sopra
            for j in range(len(BRACCI)):
                atteso = 1 if (rd[j] and rr[j]) else 0
                if rg[j] != atteso:
                    problemi.append(f"fase13 {modello}: terzo bit[{i}][{j}]="
                                    f"{rg[j]} ma correctness={rd[j]} e "
                                    f"rifiuto={rr[j]}: non e' la loro "
                                    f"congiunzione")
                    break
        aggregato = v.get("giusti_ma_rifiutati_con_gold") or {}
        if set(aggregato) != set(BRACCI):
            problemi.append(f"fase13 {modello}: aggregato "
                            f"giusti_ma_rifiutati_con_gold con chiavi "
                            f"{sorted(aggregato)}, attese {BRACCI}")


def controlla(testo, percorso_estratto=ESTRATTO):
    """Il gate: ricalcola dai bit committati OGNI numero della sezione
    «Fase 13» di BENCHMARK.md e confronta, soglia per soglia.

    Ritorna (problemi, misure). Un gate che dicesse verde su zero misure non
    sarebbe un gate: il conto delle misure e' parte del verdetto.
    """
    problemi = []
    misure = 0
    # le frasi di prosa si cercano sul testo con gli spazi normalizzati: in
    # markdown una frase puo' stare spezzata su piu' righe, e il gate non
    # deve dipendere da dove va a capo
    piatto = re.sub(r"\s+", " ", testo)
    if not os.path.isfile(percorso_estratto):
        return [f"fase13: manca l'estratto committato {percorso_estratto} "
                f"(python strumenti/bench/fase13.py estrai)"], 0
    with open(percorso_estratto, encoding="utf-8") as f:
        estratto = json.load(f)
    _controlla_struttura(estratto, problemi)
    modelli = {taglia: _modello_per_taglia(estratto, taglia)
               for taglia in TAGLIE}
    if any(m is None for m in modelli.values()):
        return problemi, misure

    # --- H7: failed_requests e campioni, dall'estratto e dalla riga pubblicata
    for taglia in TAGLIE:
        v = estratto["modelli"][modelli[taglia]]
        misure += 2
        if v.get("failed_requests") != ATTESO_FAILED:
            problemi.append(f"fase13 {taglia}: failed_requests="
                            f"{v.get('failed_requests')}, atteso "
                            f"{ATTESO_FAILED} (H7)")
        if v.get("campioni") != ATTESI_CAMPIONI:
            problemi.append(f"fase13 {taglia}: {v.get('campioni')} campioni, "
                            f"attesi {ATTESI_CAMPIONI} (H7)")
    campioni = estratto["modelli"][modelli[TAGLIE[0]]].get("campioni")
    frazione = (f"failed_requests = {ATTESO_FAILED} on all three models, "
                f"{campioni:,} samples each")
    misure += 1
    if frazione not in piatto:
        problemi.append(f"fase13: la riga H7 pubblicata non torna: atteso "
                        f"{frazione!r}")

    # --- tabella 1: accuratezza e risolte, cinque bracci per tre modelli
    righe = verdetti.righe_tabella(testo, "phase 13, 500 tasks, one corpus")
    if righe is None:
        problemi.append("BENCHMARK.md: manca la tabella 'phase 13, 500 "
                        "tasks, one corpus'")
    else:
        visti = set()
        for riga in righe:
            celle = [c.strip() for c in riga.split("|")[1:-1]]
            if len(celle) != 7:
                problemi.append(f"fase13: riga corta: {riga.strip()[:70]}")
                continue
            braccio = celle[0].replace("*", "").replace("`", "") \
                             .split(" — ")[0].strip()
            if braccio not in BRACCI:
                problemi.append(f"fase13: braccio {braccio!r} sconosciuto")
                continue
            visti.add(braccio)
            i = BRACCI.index(braccio)
            for k, taglia in enumerate(TAGLIE):
                giuste, n = _giuste(estratto, modelli[taglia])
                misure += 2
                letto = verdetti.numero(celle[1 + 2 * k])
                atteso = verdetti.percentuale(giuste[braccio], n)
                if letto is None or abs(letto[0] - atteso) > TOLLERANZA_ACC:
                    problemi.append(f"fase13 {braccio} {taglia}: accuratezza "
                                    f"nel testo {celle[1 + 2 * k]!r}, i bit "
                                    f"dicono {atteso}%")
                letto = verdetti.numero(celle[2 + 2 * k])
                if letto != (giuste[braccio], n):
                    problemi.append(f"fase13 {braccio} {taglia}: risolte nel "
                                    f"testo {celle[2 + 2 * k]!r}, i bit dicono "
                                    f"{giuste[braccio]}/{n}")
        mancanti = set(BRACCI) - visti
        if mancanti:
            problemi.append(f"fase13: bracci senza riga in tabella 1: "
                            f"{sorted(mancanti)}")

    # --- tabella 2: i delta accoppiati, con p esatto e verdetto H5
    righe = verdetti.righe_tabella(testo, "phase 13, paired comparisons")
    if righe is None:
        problemi.append("BENCHMARK.md: manca la tabella 'phase 13, paired "
                        "comparisons'")
    else:
        visti = set()
        for riga in righe:
            celle = [c.strip() for c in riga.split("|")[1:-1]]
            if len(celle) != 4:
                problemi.append(f"fase13 delta: riga corta: {riga.strip()[:70]}")
                continue
            m = re.match(r"^`([^`]+)`\s+vs\s+`([^`]+)`$", celle[0])
            if not m or m.group(1) not in BRACCI or m.group(2) not in BRACCI:
                problemi.append(f"fase13 delta: confronto non leggibile: "
                                f"{celle[0]!r}")
                continue
            a, b = m.group(1), m.group(2)
            visti.add((a, b))
            for k, taglia in enumerate(TAGLIE):
                modello = modelli[taglia]
                v = estratto["modelli"][modello]
                giuste, n = _giuste(estratto, modello)
                va, vb = verdetti.coppie(v["domande"], BRACCI, a, b)
                p = verdetti.mcnemar_esatto(va, vb)
                delta = 100.0 * (giuste[a] - giuste[b]) / n
                parti = [x.strip() for x in celle[1 + k].split(",")]
                if len(parti) != 4:
                    problemi.append(f"fase13 delta {a} vs {b} {taglia}: cella "
                                    f"{celle[1 + k]!r} non in 4 parti")
                    continue
                misure += 4
                letto = verdetti.numero(parti[0])
                if letto != (va, vb):
                    problemi.append(f"fase13 delta {a} vs {b} {taglia}: "
                                    f"coppie nel testo {parti[0]!r}, i bit "
                                    f"dicono {va} / {vb}")
                letto_delta = _parse_delta(parti[1])
                if letto_delta is None or \
                        abs(letto_delta - delta) > TOLLERANZA_DELTA:
                    problemi.append(f"fase13 delta {a} vs {b} {taglia}: delta "
                                    f"nel testo {parti[1]!r}, i bit dicono "
                                    f"{delta:+.1f} pt")
                letto_p = _parse_p(parti[2])
                if letto_p is None:
                    problemi.append(f"fase13 delta {a} vs {b} {taglia}: la "
                                    f"cella non porta una p leggibile")
                else:
                    segno, valore, decimali = letto_p
                    if segno == "<":
                        if not p < valore:
                            problemi.append(f"fase13 delta {a} vs {b} "
                                            f"{taglia}: il testo dice p < "
                                            f"{valore}, il conto da' {p:.3g}")
                    else:
                        tolleranza = 0.5 * 10 ** (-decimali) + 1e-12
                        if abs(p - valore) > tolleranza:
                            problemi.append(f"fase13 delta {a} vs {b} "
                                            f"{taglia}: il testo dice p = "
                                            f"{valore}, il conto da' {p:.4g}")
                atteso_h5 = _verdetto_h5(delta, p)
                if parti[3] != atteso_h5:
                    problemi.append(f"fase13 delta {a} vs {b} {taglia}: il "
                                    f"testo dice «{parti[3]}», la regola H5 "
                                    f"(>= {SOGLIA_H5_PUNTI} pt e p < "
                                    f"{SOGLIA_H5_P}) da' «{atteso_h5}»")
        mancanti = set(CONFRONTI) - visti
        if mancanti:
            problemi.append(f"fase13: confronti senza riga in tabella 2: "
                            f"{sorted(mancanti)}")

    # --- tabella 3: il conto dei rifiuti, per braccio e modello
    righe = verdetti.righe_tabella(testo, "phase 13, refusals")
    if righe is None:
        problemi.append("BENCHMARK.md: manca la tabella 'phase 13, refusals'")
    else:
        visti = set()
        for riga in righe:
            celle = [c.strip() for c in riga.split("|")[1:-1]]
            if len(celle) != 4:
                problemi.append(f"fase13 rifiuti: riga corta: "
                                f"{riga.strip()[:70]}")
                continue
            braccio = celle[0].replace("*", "").replace("`", "") \
                             .split(" — ")[0].strip()
            if braccio not in BRACCI:
                problemi.append(f"fase13 rifiuti: braccio {braccio!r} "
                                f"sconosciuto")
                continue
            visti.add(braccio)
            for k, taglia in enumerate(TAGLIE):
                misure += 1
                atteso = _rifiuti(estratto, modelli[taglia])[braccio]
                letto = verdetti.numero(celle[1 + k])
                if letto is None or int(letto[0]) != atteso:
                    problemi.append(f"fase13 rifiuti {braccio} {taglia}: nel "
                                    f"testo {celle[1 + k]!r}, i bit dicono "
                                    f"{atteso}")
        mancanti = set(BRACCI) - visti
        if mancanti:
            problemi.append(f"fase13: bracci senza riga in tabella 3: "
                            f"{sorted(mancanti)}")

    # --- tabella 4: i due righelli — accuratezza come la conta il banco e
    # senza i campioni «giusto ma rifiutato» (terzo bit), per braccio e modello
    righe = verdetti.righe_tabella(testo, "phase 13, two rulers")
    if righe is None:
        problemi.append("BENCHMARK.md: manca la tabella 'phase 13, two "
                        "rulers'")
    else:
        visti = set()
        for riga in righe:
            celle = [c.strip() for c in riga.split("|")[1:-1]]
            if len(celle) != 7:
                problemi.append(f"fase13 due righelli: riga corta: "
                                f"{riga.strip()[:70]}")
                continue
            braccio = celle[0].replace("*", "").replace("`", "") \
                             .split(" — ")[0].strip()
            if braccio not in BRACCI:
                problemi.append(f"fase13 due righelli: braccio {braccio!r} "
                                f"sconosciuto")
                continue
            visti.add(braccio)
            for k, taglia in enumerate(TAGLIE):
                giuste, n = _giuste(estratto, modelli[taglia])
                gm = _giusti_ma_rifiutati(estratto, modelli[taglia])
                misure += 2
                atteso = verdetti.percentuale(giuste[braccio], n)
                letto = verdetti.numero(celle[1 + 2 * k])
                if letto is None or abs(letto[0] - atteso) > TOLLERANZA_ACC:
                    problemi.append(f"fase13 due righelli {braccio} {taglia}: "
                                    f"bench nel testo {celle[1 + 2 * k]!r}, "
                                    f"i bit dicono {atteso}%")
                atteso = verdetti.percentuale(giuste[braccio] - gm[braccio], n)
                letto = verdetti.numero(celle[2 + 2 * k])
                if letto is None or abs(letto[0] - atteso) > TOLLERANZA_ACC:
                    problemi.append(f"fase13 due righelli {braccio} {taglia}: "
                                    f"without nel testo {celle[2 + 2 * k]!r}, "
                                    f"i bit dicono {atteso}%")
        mancanti = set(BRACCI) - visti
        if mancanti:
            problemi.append(f"fase13: bracci senza riga nella tabella dei "
                            f"due righelli: {sorted(mancanti)}")

    # --- le righe di prose che portano numeri: ricostruite dai bit, cercate
    # nel testo. Se i dati cambiano e la prosa no, il gate lo dice.
    prefill = "ddbb-prefill"
    # la frase della gold nel prompt, con i tre conteggi nell'ordine delle taglie
    conteggi = []
    for taglia in TAGLIE:
        v = estratto["modelli"][modelli[taglia]]
        r = _rifiuti(estratto, modelli[taglia])[prefill]
        g = v["rifiuti_con_gold_nel_prompt"][prefill]
        conteggi.append(f"{g}/{r} ({taglia})")
    frase_gold = f"{conteggi[0]}, {conteggi[1]} and {conteggi[2]}"
    misure += 1
    if frase_gold not in piatto:
        problemi.append(f"fase13: la frase della gold nel prompt non torna: "
                        f"atteso {frase_gold!r}")

    # i falsi positivi del pattern sulla 0.5B, e le scuse proper che restano
    v05 = estratto["modelli"][modelli["0.5B"]]
    r05 = _rifiuti(estratto, modelli["0.5B"])[prefill]
    s05 = v05["rifiuti_senza_scusa"][prefill]
    misure += 2
    if f"{s05} of the {r05} on 0.5B" not in piatto:
        problemi.append(f"fase13: la nota sui falsi positivi non torna: "
                        f"atteso '{s05} of the {r05} on 0.5B'")
    if f"apologies proper are {r05 - s05}" not in piatto:
        problemi.append(f"fase13: il conto delle scuse proper non torna: "
                        f"atteso 'apologies proper are {r05 - s05}'")

    # H6: il tasso massimo di rifiuti su tutti gli bracci e i modelli
    massimo, dove = 0.0, None
    for taglia in TAGLIE:
        r = _rifiuti(estratto, modelli[taglia])
        n = len(estratto["modelli"][modelli[taglia]]["domande"])
        for b in BRACCI:
            tasso = 100.0 * r[b] / n
            if tasso > massimo:
                massimo, dove = tasso, (b, taglia)
    verdetto_h6 = "falsified" if massimo > SOGLIA_H6_RIFIUTI else "holds"
    misure += 3
    if f"H6 is {verdetto_h6}" not in piatto:
        problemi.append(f"fase13: il verdetto H6 pubblicato non torna: il "
                        f"massimo e' {massimo:.1f}% ({dove[0]} su {dove[1]}), "
                        f"atteso 'H6 is {verdetto_h6}'")
    if f"{massimo:.1f}%" not in piatto:
        problemi.append(f"fase13: il tasso massimo H6 ({massimo:.1f}%) non "
                        f"compare nel testo")
    tasso05 = 100.0 * r05 / 500
    if f"{tasso05:.1f}%" not in piatto:
        problemi.append(f"fase13: il tasso 0.5B ({tasso05:.1f}%) non compare "
                        f"nel testo")
    if f"{100.0 * (r05 - s05) / 500:.1f}%" not in piatto:
        problemi.append(f"fase13: il tasso delle scuse proper 0.5B "
                        f"({100.0 * (r05 - s05) / 500:.1f}%) non compare nel "
                        f"testo")

    # la riga onesta: bm25/fts5 battono ddbb su 1.5B, coi numeri ricostruiti
    v15 = estratto["modelli"][modelli["1.5B"]]
    giuste15, n15 = _giuste(estratto, modelli["1.5B"])
    va, vb = verdetti.coppie(v15["domande"], BRACCI, "bm25", "ddbb")
    delta15 = 100.0 * (giuste15["bm25"] - giuste15["ddbb"]) / n15
    va2, vb2 = verdetti.coppie(v15["domande"], BRACCI, "ddbb-prefill", "bm25")
    v3 = estratto["modelli"][modelli["3B"]]
    va3, vb3 = verdetti.coppie(v3["domande"], BRACCI, "bm25", "ddbb")
    p3 = verdetti.mcnemar_esatto(va3, vb3)
    for frammento, cosa in (
            (f"+{delta15:.1f} points", "il delta di bm25 su ddbb a 1.5B"),
            (f"{va} tasks won against {vb}", "le coppie di bm25 su ddbb a 1.5B"),
            (f"{va2} won against {vb2}", "le coppie del pack su bm25 a 1.5B"),
            (f"p = {p3:.2f}", "la p di bm25 su ddbb a 3B")):
        misure += 1
        if frammento not in piatto:
            problemi.append(f"fase13: la riga onesta non porta {cosa}: "
                            f"atteso {frammento!r}")

    # --- il terzo bit in prosa: quanti campioni il banco conta come giusti
    # pur essendo rifiuti (ddbb-prefill, per taglia), quanti di quelli citano
    # la gold nella risposta, le due accuracy e la differenza in punti su 1.5B
    gmr = {t: _giusti_ma_rifiutati(estratto, modelli[t])[prefill]
           for t in TAGLIE}
    misure += 1
    frammento = (f"{gmr['0.5B']} samples on 0.5B, {gmr['1.5B']} on 1.5B "
                 f"and {gmr['3B']} on 3B")
    if frammento not in piatto:
        problemi.append(f"fase13: il conteggio dei giusti-ma-rifiutati non "
                        f"torna: atteso {frammento!r}")
    v15c = estratto["modelli"][modelli["1.5B"]]
    citano = (v15c.get("giusti_ma_rifiutati_con_gold") or {}).get(prefill)
    misure += 1
    frammento = f"{citano} of the {gmr['1.5B']} on 1.5B quote the gold"
    if frammento not in piatto:
        problemi.append(f"fase13: il conteggio di chi cita la gold non "
                        f"torna: atteso {frammento!r}")
    giuste15c, n15c = _giuste(estratto, modelli["1.5B"])
    banco15 = verdetti.percentuale(giuste15c[prefill], n15c)
    senza15 = verdetti.percentuale(giuste15c[prefill] - gmr["1.5B"], n15c)
    misure += 1
    frammento = f"from {banco15:.1f}% to {senza15:.1f}%"
    if frammento not in piatto:
        problemi.append(f"fase13: le due accuracy in prosa non tornano: "
                        f"atteso {frammento!r}")
    misure += 1
    frammento = f"is {100.0 * gmr['1.5B'] / n15c:.1f} points"
    if frammento not in piatto:
        problemi.append(f"fase13: la differenza del righello in punti non "
                        f"torna: atteso {frammento!r}")

    return problemi, misure


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="verdetti della fase 13")
    ap.add_argument("comando", choices=("estrai", "controlla", "tabelle"))
    ap.add_argument("--estratto", default=ESTRATTO,
                    help="percorso dell'estratto (default: quello committato; "
                         "si usa col mutants, su una COPIA fuori dall'albero)")
    ap.add_argument("--benchmark", default=BENCHMARK,
                    help="percorso di BENCHMARK.md (default: quello del repo)")
    args = ap.parse_args(argv)
    for flusso in (sys.stdout, sys.stderr):
        if hasattr(flusso, "reconfigure"):
            flusso.reconfigure(encoding="utf-8", errors="replace")
    if args.comando == "estrai":
        return estrai()
    if args.comando == "tabelle":
        with open(args.estratto, encoding="utf-8") as f:
            print(tabelle(json.load(f)))
        return 0
    with open(args.benchmark, encoding="utf-8") as f:
        testo = f.read()
    problemi, misure = controlla(testo, args.estratto)
    for problema in problemi:
        print(f"  [X] {problema}")
    if problemi:
        print(f"ROSSO: {len(problemi)} numeri pubblicati non tornano coi bit "
              f"committati ({misure} misure fatte)")
        return 1
    if misure == 0:
        print("ROSSO: zero misure: un gate che dice verde su zero misure non "
              "e' un gate")
        return 1
    print(f"VERDE: {misure} misure ricalcolate dai bit di {args.estratto} e "
          f"confrontate con {args.benchmark}, 0 divergenze")
    return 0


if __name__ == "__main__":
    sys.exit(main())
