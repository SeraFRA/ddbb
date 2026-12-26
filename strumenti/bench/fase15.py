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

Legge il grezzo della corsa (gitignorato) e scrive l'estratto piccolo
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
verdetti.mcnemar_esatto; le percentuali sono verdetti.percentuale.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(os.path.dirname(QUI))
if QUI not in sys.path:
    sys.path.insert(0, QUI)
sys.path.insert(0, os.path.join(RADICE, "banco"))

#: la taglia della corsa RIDOTTA va nell'ambiente PRIMA che la fixture la
#: legga (TASK_PER_TIPO e' una costante di modulo letta all'import).
os.environ["DDBB_TASK_PER_TIPO"] = "50"
os.environ["DDBB_TASK_TOTALI"] = "150"

import verdetti  # noqa: E402  una fonte sola: e_rifiuto, coppie, mcnemar...
import ddbb_fase15 as plugin  # noqa: E402  una fonte sola: BRACCI e template

#: l'ordine dei bracci E' il contratto idx % 5: importato dal plugin.
BRACCI = list(plugin.BRACCI)
FAMIGLIE = ("password", "renewal", "contact")

GREZZO_DEFAULT = os.path.join(
    RADICE, "gbench-study", "colab-risultati", "fase15-ridotta",
    "12-24-173954", "eval_ddbb_fase15_Nanbeige4.3-3B_remote-endpoint.json")
ESTRATTO_DEFAULT = os.path.join(QUI, "verdetti", "fase15-ridotta.json")

#: i due confronti preregistrati (P1/P3): (braccio nuovo, controllo)
CONFRONTI = [("ddbb-open", "ddbb"), ("ddbb-1tok", "ddbb")]

#: le soglie preregistrate che questo strumento STAMPA a fianco dei numeri
#: (giudicare spetta al registro, non allo strumento)
SOGLIA_H5_PUNTI = 5.0
SOGLIA_H5_P = 0.05
SOGLIA_P2_RIF_PASSWORD = 5.0


def famiglie_della_corsa():
    """La famiglia di OGNI task della corsa, dalla fixture rigenerata alla
    taglia della corsa coi template del plugin (una fonte sola).

    Ritorna la lista delle famiglie in ordine di task; le domande che non
    matchano nessun template restano None e si contano, non si inventano.
    """
    fixture = plugin.fixture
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ri-punteggio della fase 15 "
                                            "ridotta (due righelli)")
    ap.add_argument("comando", choices=("ripunteggia",))
    ap.add_argument("--grezzo", default=GREZZO_DEFAULT,
                    help="il JSON grezzo della corsa (default: quello della "
                         "corsa 12-24-173954)")
    ap.add_argument("--estratto", default=ESTRATTO_DEFAULT,
                    help="dove scrivere l'estratto (default: "
                         "verdetti/fase15-ridotta.json)")
    args = ap.parse_args(argv)
    for flusso in (sys.stdout, sys.stderr):
        if hasattr(flusso, "reconfigure"):
            flusso.reconfigure(encoding="utf-8", errors="replace")
    return ripunteggia(args.grezzo, args.estratto)


if __name__ == "__main__":
    sys.exit(main())
