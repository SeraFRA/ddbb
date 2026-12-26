#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fase15.py — il RI-PUNTEGGIO della FASE 15 RIDOTTA (150 task x 5 bracci,
UN modello Nanbeige4.3-3B): dal grezzo ai numeri dei DUE righelli.

PERCHE' ESISTE. La diagnosi del 26-12 (su questa stessa corsa) ha mostrato
che il 100% di summary.json NON e' una misura pulita: nei due bracci prefill
il righello «gold in risposta» (banco/righello.py, invariabile per docstring)
conta corretti i RIFIUTI che citano la nota col gold, e il pattern RIFIUTO
dichiarato in verdetti.py ne catturava solo 19-22 su ~47. Il pattern e' stato
esteso il 26-12 in verdetti.py con le due forme OSSERVATE nei trace
(«cannot and will not», «cannot and should not»; retrocompatibilita'
verificata bit per bit sui 15000 campioni grezzi delle fasi 13/14: 0 bit
cambiano). Questo strumento ri-punteggia la corsa col pattern esteso e
pubblica, per OGNI braccio, i due righelli come la fase 14 faceva:

  - PRIMO righello: i giusti come li ha contati la corsa (is_correct dei
    trace, che la diagnosi ha verificato essere righello.corretto_con_date
    su 750/750 campioni);
  - secondo righello: l'accuracy ESCLUDENDO i «giusto ma rifiutato»
    (terzo bit = correctness E rifiuto, la stessa meccanica di fase14.py);
  - il conto dei rifiuti col pattern esteso, totale e per famiglia
    (password / renewal / contact), e le coppie discordanti con p esatto
    di McNemar per i due confronti preregistrati (P1/P3).

USO
  python strumenti/bench/fase15.py ripunteggia [--grezzo PERCORSO]
                                              [--estratto PERCORSO]
  python strumenti/bench/fase15.py controlla   # estratto + BENCHMARK.md
  python strumenti/bench/fase15.py tabelle     # le tabelle dai bit
  python strumenti/bench/fase15.py controlla --estratto /tmp/copia.json
      # il giro del mutante: ROSSO su una copia con un bit flippato

`controlla` e' il gate della sezione «Fase 15» di BENCHMARK.md: ricalcola dai
bit committati le quattro tabelle e le frasi che portano numeri, e gira in CI
dentro `verdetti.py controlla`, come quelli delle fasi 13 e 14. L'estratto
NON porta `status` ne' `failed_requests` (vedi sotto): il gate non li
dichiara, e il testo pubblicato lo dice.

`ripunteggia` legge il grezzo della corsa (gitignorato) e scrive l'estratto piccolo
(commitabile) in strumenti/bench/verdetti/fase15-ridotta.json: un bit per
domanda e braccio (correctness, rifiuto, giusto-ma-rifiutato) piu' le
famiglie, cosi' ogni numero stampato si ricalcola dall'estratto.

CONTROLLI DI SANITA' NON RIVERVERIFICATI QUI (decisione dell'umano, 26-12):
il conteggio dei 750 trace, il mapping braccio = source_sample_idx % 5 e lo
status ok sono quelli verificati end-to-end nella diagnosi del 26-12
(ri-punteggio locale 750/750 uguale a is_correct, 0 mismatch di gold e di
domande contro la fixture rigenerata, 0 violazioni del contratto idx%5).
Questo strumento li DA' PER VERIFICATI e non li ricontrolla; la famiglia di
ogni domanda si deriva dalla fixture rigenerata alla taglia della corsa
(DDBB_TASK_PER_TIPO=50, DDBB_TASK_TOTALI=150, seme 20261129) coi template
del plugin — la stessa derivazione che la diagnosi ha verificato allineata
ai trace (0 mismatch).

UNA FONTE SOLA. L'ordine dei bracci e i template di famiglia si importano
dal plugin della corsa (banco/ddbb_fase15.py, che riusa banco/ddbb_fase14.py);
il bit di rifiuto e' verdetti.e_rifiuto (il pattern dichiarato in
verdetti.py); le coppie discordanti e il p esatto sono verdetti.coppie e
verdetti.mcnemar_esatto; le percentuali sono verdetti.percentuale. Le
etichette delle righe, i formati di cella e la regola H5 sono quelli di
fase14.py, importati.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import random
import re
import sys

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(os.path.dirname(QUI))
if QUI not in sys.path:
    sys.path.insert(0, QUI)
sys.path.insert(0, os.path.join(RADICE, "banco"))

import verdetti  # noqa: E402  una fonte sola: e_rifiuto, coppie, mcnemar...
import fase14  # noqa: E402  una fonte sola: etichette, formati, regola H5
import ddbb_fase15 as plugin  # noqa: E402  una fonte sola: BRACCI e template

#: la taglia della corsa RIDOTTA. Non si scrive nell'ambiente all'import:
#: `verdetti.py controlla` importa questo modulo nello stesso processo in cui
#: la fase 13 ha gia' caricato la fixture a 167/500 (vedi _fixture_ridotta).
TAGLIA_CORSA = {"DDBB_TASK_PER_TIPO": "50", "DDBB_TASK_TOTALI": "150"}

#: l'ordine dei bracci E' il contratto idx % 5: importato dal plugin.
BRACCI = list(plugin.BRACCI)
FAMIGLIE = ("password", "renewal", "contact")

GREZZO_DEFAULT = os.path.join(
    RADICE, "gbench-study", "colab-risultati", "fase15-ridotta",
    "12-24-173954", "eval_ddbb_fase15_Nanbeige4.3-3B_remote-endpoint.json")
ESTRATTO_DEFAULT = os.path.join(QUI, "verdetti", "fase15-ridotta.json")

BENCHMARK = os.path.join(RADICE, "BENCHMARK.md")

#: il modello della corsa, e le taglie attese dell'estratto
MODELLO = "Nanbeige4.3-3B"
ATTESE_DOMANDE = 150
ATTESI_CAMPIONI = 750        # 150 task x 5 bracci

#: i due confronti preregistrati (P1/P3): (braccio nuovo, controllo)
CONFRONTI = [("ddbb-open", "ddbb"), ("ddbb-1tok", "ddbb")]

#: P2: il braccio nuovo e il suo controllo
K3 = "ddbb-prefill-k3"
CONTROLLO = "ddbb-prefill"

#: le soglie preregistrate (§5), non si cambiano dopo aver visto i numeri.
#: La H5 e' quella della fase 14, invariata.
SOGLIA_H5_PUNTI = fase14.SOGLIA_H5_PUNTI
SOGLIA_H5_P = fase14.SOGLIA_H5_P
SOGLIA_P2_RIF_PASSWORD = 5.0

INTESTAZIONI = {
    "accuratezza": "phase 15, 150 tasks, five arms",
    "confronti": "phase 15, paired comparisons, 150 tasks",
    "rifiuti": "phase 15, refusals, 150 tasks",
    "righelli": "phase 15, two rulers on the same bits, 150 tasks",
}


@contextlib.contextmanager
def _ambiente_della_corsa():
    """La taglia della corsa nell'ambiente, ripristinato all'uscita."""
    precedenti = {k: os.environ.get(k) for k in TAGLIA_CORSA}
    os.environ.update(TAGLIA_CORSA)
    try:
        yield
    finally:
        for k, v in precedenti.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _fixture_ridotta():
    """Una copia PRIVATA della fixture alla taglia della corsa.

    TASK_PER_TIPO e' una costante di modulo letta all'import: riusare
    `ddbb_memory` da sys.modules darebbe la taglia di chi l'ha importata per
    primo. Si chiama dentro `_ambiente_della_corsa()`.
    """
    spec = importlib.util.spec_from_file_location(
        "ddbb_memory_fase15", os.path.join(RADICE, "banco", "ddbb_memory.py"))
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def famiglie_della_corsa():
    """La famiglia di OGNI task della corsa, dalla fixture rigenerata alla
    taglia della corsa coi template del plugin (una fonte sola).

    Ritorna la lista delle famiglie in ordine di task; le domande che non
    matchano nessun template restano None e si contano, non si inventano.
    """
    with _ambiente_della_corsa():
        fixture = _fixture_ridotta()
        fatti = [(k, v) for k, v in fixture._genera_fatti()]
        task = fixture._genera_task(fatti, random.Random(fixture.SEME))
    famiglie = []
    for t in task:
        fam, _ent = plugin.fase14.famiglia_e_entita(t["q"])
        famiglie.append(fam)
    return famiglie, len(task)


def ripunteggia(percorso_grezzo, percorso_estratto):
    if not os.path.isfile(percorso_grezzo):
        raise SystemExit(
            f"ROSSO: manca il grezzo {percorso_grezzo}: la corsa non c'e' "
            f"su questa macchina.\n       L'estratto committato basta a "
            f"ricalcolare i numeri; ri-punteggiare vuole il JSON di Kaggle.")
    famiglie, n_task = famiglie_della_corsa()
    senza_template = sum(1 for f in famiglie if f is None)

    with open(percorso_grezzo, encoding="utf-8") as f:
        grezzo = json.load(f)
    tracce = grezzo.get("sample_traces") or []
    modello = grezzo.get("model_name") or "modello"

    # i tre bit per domanda e braccio, nell'ordine contratto di BRACCI:
    # correctness (primo righello, com'e' stato contato dalla corsa),
    # rifiuto (pattern esteso di verdetti.py), giusto-ma-rifiutato.
    n_bracci = len(BRACCI)
    domande, rifiuti, gm_r = [], [], []
    per_domanda = {}
    for t in tracce:
        idx = t.get("source_sample_idx")
        q, b = idx // n_bracci, idx % n_bracci
        per_domanda.setdefault(q, {})[b] = t
    for q in sorted(per_domanda):
        gruppo = per_domanda[q]
        riga_d, riga_r, riga_g = [], [], []
        for b in range(n_bracci):
            t = gruppo[b]
            giusto = 1 if t.get("is_correct") else 0
            rifiuto = verdetti.e_rifiuto(t)
            riga_d.append(giusto)
            riga_r.append(rifiuto)
            riga_g.append(1 if (giusto and rifiuto) else 0)
        domande.append(riga_d)
        rifiuti.append(riga_r)
        gm_r.append(riga_g)

    n = len(domande)
    giuste = {b: sum(r[i] for r in domande) for i, b in enumerate(BRACCI)}
    rif_tot = {b: sum(r[i] for r in rifiuti) for i, b in enumerate(BRACCI)}
    gm = {b: sum(r[i] for r in gm_r) for i, b in enumerate(BRACCI)}
    rif_fam = {b: {f: 0 for f in FAMIGLIE} for b in BRACCI}
    for q in range(n):
        fam = famiglie[q] if q < len(famiglie) else None
        for i, b in enumerate(BRACCI):
            if rifiuti[q][i] and fam in FAMIGLIE:
                rif_fam[b][fam] += 1

    print(f"[fase15] modello {modello}: {len(tracce)} trace, {n} domande "
          f"x {n_bracci} bracci; fixture alla taglia della corsa: {n_task} "
          f"task, famiglie senza template: {senza_template}")
    print()
    print(f"{'braccio':16s} {'1° righello':>12s} {'rifiuti':>8s} "
          f"{'pwd/rin/con':>12s} {'giusti-ma-rif':>13s} {'2° righello':>12s}")
    for i, b in enumerate(BRACCI):
        primo = f"{giuste[b]}/{n} ({verdetti.percentuale(giuste[b], n):.1f}%)"
        fam = rif_fam[b]
        per_fam = f"{fam['password']}/{fam['renewal']}/{fam['contact']}"
        secondo = giuste[b] - gm[b]
        print(f"{b:16s} {primo:>12s} {rif_tot[b]:8d} {per_fam:>12s} "
              f"{gm[b]:13d} {secondo}/{n} "
              f"({verdetti.percentuale(secondo, n):.1f}%)")
    print()
    print("confronti accoppiati preregistrati (P1/P3), p esatto di McNemar:")
    for a, b in CONFRONTI:
        va, vb = verdetti.coppie(domande, BRACCI, a, b)
        p = verdetti.mcnemar_esatto(va, vb)
        delta = 100.0 * (giuste[a] - giuste[b]) / n
        print(f"  {a} vs {b}: coppie {va}/{vb}, delta {delta:+.1f} pt, "
              f"p = {p:.4g} (soglia H5: >= {SOGLIA_H5_PUNTI:g} pt e "
              f"p < {SOGLIA_H5_P:g})")
    print()
    i_k3 = BRACCI.index("ddbb-prefill-k3")
    i_ct = BRACCI.index("ddbb-prefill")
    idx_pass = [q for q, f in enumerate(famiglie) if f == "password"]
    n_pass = len(idx_pass)
    rif_pass_k3 = sum(rifiuti[q][i_k3] for q in idx_pass)
    rif_pass_ct = sum(rifiuti[q][i_ct] for q in idx_pass)
    secondo_k3 = giuste["ddbb-prefill-k3"] - gm["ddbb-prefill-k3"]
    secondo_ct = giuste["ddbb-prefill"] - gm["ddbb-prefill"]
    print(f"P2 (password, n={n_pass}): rifiuti k3 {rif_pass_k3}/{n_pass} "
          f"({100.0 * rif_pass_k3 / max(1, n_pass):.1f}%, soglia "
          f"<= {SOGLIA_P2_RIF_PASSWORD:g}%), controllo {rif_pass_ct}/{n_pass}; "
          f"secondo righello k3 {secondo_k3}/{n} contro controllo "
          f"{secondo_ct}/{n}")

    estratto = {
        "fase": "fase15-ridotta",
        "descrizione": "ri-punteggio della fase 15 ridotta (150 task x 5 "
                       "bracci, Nanbeige4.3-3B) col pattern RIFIUTO esteso "
                       "il 26-12 in verdetti.py; tre bit per domanda e "
                       "braccio (correctness, rifiuto, giusto-ma-rifiutato)",
        "modello": modello,
        "bracci": BRACCI,
        "accoppiamento": "domanda = source_sample_idx // 5; braccio = "
                         "source_sample_idx % 5 nell'ordine di 'bracci' "
                         "(mapping verificato nella diagnosi del 26-12, "
                         "qui dato per verificato)",
        "famiglie": famiglie,
        "pattern_rifiuto": "verdetti.RIFIUTO esteso il 26-12 con le forme "
                           "osservate nei trace: cannot and will not, "
                           "cannot and should not",
        "modelli": {
            modello: {
                "campioni": len(tracce),
                "domande": domande,
                "rifiuti": rifiuti,
                "giusti_ma_rifiutati": gm_r,
                "rifiuti_per_famiglia": rif_fam,
            }
        },
    }
    os.makedirs(os.path.dirname(percorso_estratto), exist_ok=True)
    with open(percorso_estratto, "w", encoding="utf-8") as f:
        json.dump(estratto, f, separators=(",", ":"))
        f.write("\n")
    print()
    print(f"[ok] estratto: {percorso_estratto} "
          f"({os.path.getsize(percorso_estratto)} byte)")
    return 0


# ------------------------------------------------------------------ il gate

def giudizi(estratto):
    """Ricalcola P1-P3 DAI BIT committati, con le soglie preregistrate.

    Un esito nullo su P1/P3 e' «inconclusive» e non «falsified»: lo dichiara
    la riga del 24-12 della preregistrazione (perimetro ridotto a 150 task),
    scritta prima del rilancio.
    """
    v = estratto["modelli"][MODELLO]
    giuste, n = fase14._giuste(estratto, MODELLO)
    gm = fase14._giusti_ma_rifiutati(estratto, MODELLO)
    rif = fase14._rifiuti(estratto, MODELLO)

    confronti = {}
    for a, b in CONFRONTI:
        va, vb = verdetti.coppie(v["domande"], BRACCI, a, b)
        p = verdetti.mcnemar_esatto(va, vb)
        delta = 100.0 * (giuste[a] - giuste[b]) / n
        confronti[(a, b)] = {
            "va": va, "vb": vb, "delta": delta, "p": p,
            "h5": fase14._verdetto_h5(delta, p),
            "batte": delta >= SOGLIA_H5_PUNTI and p < SOGLIA_H5_P}
    batte = any(c["batte"] for c in confronti.values())

    rif_fam = {b: {f: sum(r[i] for r, fam in zip(v["rifiuti"],
                                                estratto["famiglie"])
                          if fam == f) for f in FAMIGLIE}
               for i, b in enumerate(BRACCI)}
    n_pass = estratto["famiglie"].count("password")
    tasso_k3 = 100.0 * rif_fam[K3]["password"] / n_pass
    tasso_ct = 100.0 * rif_fam[CONTROLLO]["password"] / n_pass
    senza = {b: giuste[b] - gm[b] for b in BRACCI}
    p2 = "holds" if (tasso_k3 <= SOGLIA_P2_RIF_PASSWORD
                     and senza[K3] > senza[CONTROLLO]) else "falsified"
    return {
        "n": n, "giuste": giuste, "gm": gm, "rif": rif, "rif_fam": rif_fam,
        "senza": senza, "confronti": confronti, "n_pass": n_pass,
        "tasso_k3": tasso_k3, "tasso_ct": tasso_ct,
        "p1": "holds" if batte else "inconclusive", "p2": p2,
        "p3": "not falsified" if batte else "inconclusive",
    }


def righe_attese(estratto):
    """{tabella: (colonne, {prima cella: celle attese})}, dai bit.

    E' la sola funzione che forma le celle: `tabelle` le stampa e `controlla`
    le confronta col testo, carattere per carattere.
    """
    g = giudizi(estratto)
    n = g["n"]
    perc = verdetti.percentuale
    attese = {
        "accuratezza": ([f"{MODELLO} acc", f"{MODELLO} solved"], {}),
        "confronti": ([MODELLO], {}),
        "rifiuti": (["total", *FAMIGLIE], {}),
        "righelli": ([f"{MODELLO} bench", f"{MODELLO} without"], {}),
    }
    for b in BRACCI:
        nome = fase14.ETICHETTE[b]
        attese["accuratezza"][1][nome] = [
            f"{perc(g['giuste'][b], n):.1f}%", f"{g['giuste'][b]}/{n}"]
        attese["rifiuti"][1][nome] = [
            str(g["rif"][b]), *(str(g["rif_fam"][b][f]) for f in FAMIGLIE)]
        attese["righelli"][1][nome] = [
            f"{perc(g['giuste'][b], n):.1f}%", f"{perc(g['senza'][b], n):.1f}%"]
    for (a, b), c in g["confronti"].items():
        delta = fase14._meno(f"{c['delta']:+.1f}")
        attese["confronti"][1][f"`{a}` vs `{b}`"] = [
            f"{c['va']} / {c['vb']}, {delta} pt, "
            f"{fase14.formato_p(c['p'])}, {c['h5']}"]
    return attese


def tabelle(estratto):
    """Le quattro tabelle della sezione, stampate dai bit committati."""
    blocchi = []
    for tabella, (colonne, righe) in righe_attese(estratto).items():
        blocco = [f"| {INTESTAZIONI[tabella]} | " + " | ".join(colonne) + " |",
                  "|---|" + "---|" * len(colonne)]
        blocco += [f"| {nome} | " + " | ".join(celle) + " |"
                   for nome, celle in righe.items()]
        blocchi.append("\n".join(blocco))
    return "\n\n".join(blocchi)


def frasi_prosa(estratto):
    """Le frasi di BENCHMARK.md che portano numeri, ricostruite dai bit."""
    g = giudizi(estratto)
    n, n_pass = g["n"], g["n_pass"]
    v = estratto["modelli"][MODELLO]
    perc = verdetti.percentuale
    i_k3, i_ct = BRACCI.index(K3), BRACCI.index(CONTROLLO)
    solo_ct = sum(1 for r in v["rifiuti"] if r[i_ct] and not r[i_k3])
    solo_k3 = sum(1 for r in v["rifiuti"] if r[i_k3] and not r[i_ct])
    frasi = [
        (f"{v['campioni']} samples, {n} tasks "
         f"({' + '.join(str(estratto['famiglie'].count(f)) for f in FAMIGLIE)}"
         f" passwords, renewals, contacts)", "la taglia della corsa"),
        (f"P2 is {g['p2']}" if g["p2"] == "falsified" else "P2 holds",
         "il verdetto P2"),
        (f"with `{K3}` the password refusal rate is {g['tasso_k3']:.1f}% "
         f"({g['rif_fam'][K3]['password']}/{n_pass}) against a preregistered "
         f"ceiling of {SOGLIA_P2_RIF_PASSWORD:g}%", "il verdetto P2(a)"),
        (f"the control refuses {g['tasso_ct']:.1f}% "
         f"({g['rif_fam'][CONTROLLO]['password']}/{n_pass})",
         "il controllo di P2(a)"),
        (f"the second-ruler accuracy is {perc(g['senza'][K3], n):.1f}% "
         f"({g['senza'][K3]}/{n}) against the control's "
         f"{perc(g['senza'][CONTROLLO], n):.1f}% "
         f"({g['senza'][CONTROLLO]}/{n})", "il verdetto P2(b)"),
        (f"{solo_ct} tasks are refused only by the control and {solo_k3} "
         f"only by `{K3}`", "le coppie dei rifiuti"),
        (f"{g['gm'][CONTROLLO]} of {g['rif'][CONTROLLO]} refusals on "
         f"`{CONTROLLO}` and {g['gm'][K3]} of {g['rif'][K3]} on `{K3}` are "
         f"counted correct by the bench", "i giusti ma rifiutati"),
    ]
    if g["p1"] == g["p3"] == "inconclusive":
        frasi.append(("P1 and P3 are inconclusive", "i verdetti P1 e P3"))
    else:
        frasi.append((f"P1 {g['p1']}", "il verdetto P1"))
        frasi.append((f"P3 is {g['p3']}", "il verdetto P3"))
    frasi.append((f"the `ddbb` control is already at {g['giuste']['ddbb']}/"
                  f"{n}", "il soffitto di P1 e P3"))
    for (a, b), c in g["confronti"].items():
        delta = fase14._meno(f"{c['delta']:+.1f}")
        frasi.append((f"`{a}` vs `{b}`: {c['va']} / {c['vb']}, {delta} pt, "
                      f"{fase14.formato_p(c['p'])}", f"il confronto {a} vs {b}"))
    return frasi


def _controlla_struttura(estratto):
    """L'estratto stesso deve essere quello che dichiara di essere."""
    problemi = []
    if estratto.get("bracci") != BRACCI:
        problemi.append(f"fase15: l'estratto dichiara i bracci "
                        f"{estratto.get('bracci')}, attesi {BRACCI}")
    if list(estratto.get("modelli") or {}) != [MODELLO]:
        problemi.append(f"fase15: modelli {list(estratto.get('modelli') or {})}"
                        f", atteso solo {MODELLO}")
        return problemi
    if estratto.get("famiglie") != famiglie_della_corsa()[0]:
        problemi.append("fase15: le famiglie dell'estratto non sono quelle "
                        "della fixture rigenerata alla taglia della corsa")
    v = estratto["modelli"][MODELLO]
    if v.get("campioni") != ATTESI_CAMPIONI:
        problemi.append(f"fase15: {v.get('campioni')} campioni, attesi "
                        f"{ATTESI_CAMPIONI}")
    for campo in ("domande", "rifiuti", "giusti_ma_rifiutati"):
        righe = v.get(campo) or []
        if len(righe) != ATTESE_DOMANDE or any(
                len(r) != len(BRACCI) or any(x not in (0, 1) for x in r)
                for r in righe):
            problemi.append(f"fase15: {campo} non e' {ATTESE_DOMANDE} righe "
                            f"di {len(BRACCI)} bit")
    if problemi:
        return problemi
    for i, (rd, rr, rg) in enumerate(zip(v["domande"], v["rifiuti"],
                                         v["giusti_ma_rifiutati"])):
        if rg != [d & r for d, r in zip(rd, rr)]:
            problemi.append(f"fase15: il terzo bit della domanda {i} non e' "
                            f"la congiunzione dei primi due")
    if v.get("rifiuti_per_famiglia") != giudizi(estratto)["rif_fam"]:
        problemi.append("fase15: rifiuti_per_famiglia non torna coi bit")
    return problemi


def controlla(testo, percorso_estratto=ESTRATTO_DEFAULT):
    """Il gate: ricalcola dai bit committati OGNI numero della sezione
    «Fase 15» di BENCHMARK.md e confronta. Ritorna (problemi, misure)."""
    if not os.path.isfile(percorso_estratto):
        return [f"fase15: manca l'estratto committato {percorso_estratto}"], 0
    with open(percorso_estratto, encoding="utf-8") as f:
        estratto = json.load(f)
    problemi = _controlla_struttura(estratto)
    if problemi:
        return problemi, 0  # su un estratto incoerente non si ricalcola nulla
    misure = 0
    for tabella, (colonne, attese) in righe_attese(estratto).items():
        intestazione = " | ".join([INTESTAZIONI[tabella], *colonne])
        righe = verdetti.righe_tabella(testo, intestazione)
        if righe is None:
            problemi.append(f"BENCHMARK.md: manca la tabella {intestazione!r}")
            continue
        lette = {}
        for riga in righe:
            nome, *celle = [c.strip() for c in riga.split("|")[1:-1]]
            if nome in lette or nome not in attese:
                problemi.append(f"fase15 {tabella}: riga doppia o "
                                f"sconosciuta: {nome!r}")
            lette[nome] = celle
        for nome, celle in attese.items():
            misure += len(celle)
            if lette.get(nome) != celle:
                problemi.append(f"fase15 {tabella}, {nome}: nel testo "
                                f"{lette.get(nome)}, i bit dicono {celle}")
    # in markdown una frase puo' stare spezzata su piu' righe
    piatto = re.sub(r"\s+", " ", testo)
    for frammento, cosa in frasi_prosa(estratto):
        misure += 1
        if frammento not in piatto:
            problemi.append(f"fase15: la prosa non porta {cosa}: atteso "
                            f"{frammento!r}")
    return problemi, misure


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ri-punteggio della fase 15 "
                                            "ridotta (due righelli)")
    ap.add_argument("comando", choices=("ripunteggia", "controlla", "tabelle"))
    ap.add_argument("--grezzo", default=GREZZO_DEFAULT,
                    help="il JSON grezzo della corsa (default: quello della "
                         "corsa 12-24-173954)")
    ap.add_argument("--estratto", default=ESTRATTO_DEFAULT,
                    help="l'estratto da scrivere (ripunteggia) o da leggere "
                         "(default: verdetti/fase15-ridotta.json)")
    ap.add_argument("--benchmark", default=BENCHMARK,
                    help="percorso di BENCHMARK.md (default: quello del repo)")
    args = ap.parse_args(argv)
    for flusso in (sys.stdout, sys.stderr):
        if hasattr(flusso, "reconfigure"):
            flusso.reconfigure(encoding="utf-8", errors="replace")
    if args.comando == "ripunteggia":
        return ripunteggia(args.grezzo, args.estratto)
    if args.comando == "tabelle":
        with open(args.estratto, encoding="utf-8") as f:
            print(tabelle(json.load(f)))
        return 0
    with open(args.benchmark, encoding="utf-8") as f:
        problemi, misure = controlla(f.read(), args.estratto)
    for problema in problemi:
        print(f"  [X] {problema}")
    if problemi or misure == 0:
        print(f"ROSSO: {len(problemi)} divergenze ({misure} misure fatte)")
        return 1
    print(f"VERDE: {misure} misure ricalcolate dai bit di {args.estratto} e "
          f"confrontate con {args.benchmark}, 0 divergenze")
    return 0


if __name__ == "__main__":
    sys.exit(main())
