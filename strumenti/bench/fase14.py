#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fase14.py — i verdetti della FASE 14 (500 task, tre modelli, cinque bracci):
dal grezzo ai numeri di BENCHMARK.md, con l'estratto committato e il gate che
li ricalcola.

PERCHE' ESISTE. La regola del repo (AGENTS.md): «un numero scritto a mano e'
un derivato senza gate». La fase 14 ha prodotto 7500 generazioni su Kaggle
(500 task x 5 bracci x 3 modelli); i grezzi (~26 MB) stanno in
`gbench-study/`, gitignorato. Qui si estrae il minimo che basta a
*ricontrollare ogni numero pubblicato*: per ogni modello, ogni domanda, ogni
braccio, UN bit di correctness (giusto/sbagliato), UN bit di rifiuto e un
TERZO bit «giusto ma rifiutato» (correctness E rifiuto) — 3 modelli x 500
task x 5 bracci x 3 bit. Da quei bit si ricalcolano l'accuracy come la conta
il banco e quella senza i giusti-ma-rifiutati (i due righelli), le coppie
discordanti, il p esatto di McNemar, il conto dei rifiuti per famiglia e i
verdetti preregistrati P1-P3; il gate li confronta con le tabelle e le frasi
di BENCHMARK.md, soglia per soglia, ed esce 1 se anche una sola cella diverge.

USO
  python strumenti/bench/fase14.py estrai       # grezzo -> verdetti/fase14.json
  python strumenti/bench/fase14.py controlla    # estratto + BENCHMARK.md -> verdetto
  python strumenti/bench/fase14.py tabelle      # le tabelle stampate dai bit
  python strumenti/bench/fase14.py controlla --estratto /tmp/copia.json
      # il giro del mutants: il gate deve diventare ROSSO su una copia
      # dell'estratto con un bit flippato, fuori dall'albero.

CONTRATTI VERIFICATI IN estrai (si fallisce ad alta voce, non si indovina)
  - lo status del run deve essere "success": un run con status=error non si
    estrae — si riporta la riga d'errore del JSON e ci si ferma;
  - il braccio di un campione e' `source_sample_idx % 5` NELL'ORDINE di
    BRACCI (ddbb, ddbb-open, ddbb-1tok, ddbb-prefill, ddbb-prefill-k3):
    e' il contratto della preregistrazione §1, qui si VERIFICA su ogni
    campione;
  - la domanda e' `source_sample_idx // 5`: 500 gruppi, ognuno con tutti e
    cinque i bracci e la STESSA gold_answer;
  - il corpus e' quello committato, RIGA PER RIGA: il prompt utente di OGNI
    campione deve finire con la domanda committata e la gold_answer deve
    essere quella committata (`verdetti/baseline-500.json`);
  - 2500 campioni per modello, 500 per braccio, failed_requests = 0.

UNA FONTE SOLA. L'ordine dei bracci e i template di famiglia si importano dal
plugin della corsa (`banco/ddbb_fase14.py`, lo stesso che ha girato su
Kaggle); il bit di rifiuto e' `verdetti.e_rifiuto` (la regex dichiarata in
verdetti.py); il p esatto di McNemar e' `verdetti.mcnemar_esatto`; il parsing
delle celle e' quello di verdetti.py; i formati di cella (p, delta, meno
tipografico) sono quelli di fase13.py, qui rideclariati. Qui non si ridefinisce
niente che abbia gia' una casa.

LE SOGLIE (preregistrazione §5, non si cambiano dopo aver visto i numeri)
  P1: su 1.5B, `ddbb-open` OPPURE `ddbb-1tok` >= 95% di accuracy (475/500)
      col righello del banco — falsificata se entrambe sotto;
  P2: su 1.5B `ddbb-prefill-k3`, (a) tasso di rifiuto nei task password
      <= 5% (pattern `verdetti.RIFIUTO`) E (b) accuracy col secondo righello
      > 71,4% — falsificata se (a) > 5% oppure (b) <= 71,4%;
  P3: la regola H5 (>= 5 punti E p esatto di McNemar < 0,05) ai due confronti
      accoppiati su 1.5B (`ddbb-open` vs `ddbb`, `ddbb-1tok` vs `ddbb`); se
      NESSUNO dei due bracci nuovi BATTE `ddbb` oltre la soglia, l'ipotesi
      della forma dell'interazione e' falsificata. Nella tabella dei delta il
      verdetto H5 e' quello della fase 13, invariato (|delta| >= 5 e p < 0,05);
      nel verdetto P3 conta la direzione «batte» (delta >= +5).

GLI AGGREGATI NELL'ESTRATTO (rigenerati dal medesimo comando, non a mano)
  - failed_requests, campioni, status: da testa del run grezzo;
  - famiglie: la famiglia di OGNI domanda, derivata dai template del plugin
    sulla domanda committata (167 password + 167 rinnovi + 166 contatti);
  - rifiuti_con_gold_nel_prompt[braccio]: quanti rifiuti hanno la gold_answer
    GIA' nel prompt utente;
  - rifiuti_senza_scusa[braccio]: quanti rifiuti della regex dichiarata NON
    contengono alcuna parola di scusa («sorry»): i falsi positivi del pattern;
  - giusti_ma_rifiutati_con_gold[braccio]: quanti dei campioni «giusto ma
    rifiutato» citano la gold_answer nel response_text.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(os.path.dirname(QUI))
if QUI not in sys.path:
    sys.path.insert(0, QUI)
sys.path.insert(0, os.path.join(RADICE, "banco"))

import verdetti  # una fonte sola: e_rifiuto, mcnemar_esatto, coppie, numero...
import ddbb_fase14 as plugin  # noqa: E402  una fonte sola: BRACCI e template

#: l'ordine dei bracci E' il contratto idx % 5: importato dal plugin della
#: corsa, non rideclarato qui.
BRACCI = list(plugin.BRACCI)
TEMPLATE_PASSWORD = plugin.TEMPLATE_PASSWORD
TEMPLATE_RINNOVO = plugin.TEMPLATE_RINNOVO
TEMPLATE_CONTATTO = plugin.TEMPLATE_CONTATTO

GREZZO = os.path.join(RADICE, "gbench-study", "colab-risultati",
                      "fase14", "results-fase14")
ESTRATTO = os.path.join(QUI, "verdetti", "fase14.json")
ESTRATTO13 = os.path.join(QUI, "verdetti", "fase13.json")
CORPUS = os.path.join(QUI, "verdetti", "baseline-500.json")
BENCHMARK = os.path.join(RADICE, "BENCHMARK.md")

#: le taglie dei tre modelli, nell'ordine delle colonne delle tabelle
TAGLIE = ("0.5B", "1.5B", "3B")

#: le ipotesi P1-P3 si giudicano su 1.5B (preregistrazione §5)
TAGLIA_IPOTESI = "1.5B"

#: le Soglie, numerate e dichiarate in testa (AGENTS.md: il confronto senza
#: soglia non e' un gate). Valori della preregistrazione §5, non si cambiano.
TOLLERANZA_ACC = 0.05        # punti percentuali: la cella pubblica 1 decimale
TOLLERANZA_DELTA = 0.05      # punti: il delta pubblicato ha 1 decimale
SOGLIA_P1_ACC = 95.0         # P1: accuracy (righello banco) su 1.5B
SOGLIA_P2_RIF_PASSWORD = 5.0   # P2(a): rifiuti % nei task password, k3 su 1.5B
SOGLIA_P2_ACC_SENZA = 71.4     # P2(b): secondo righello, k3 su 1.5B
SOGLIA_H5_PUNTI = 5.0        # H5: differenza reale solo se
SOGLIA_H5_P = 0.05           #   >= 5 punti E p esatto di McNemar < 0,05
ATTESI_CAMPIONI = 2500       # 500 task x 5 bracci per modello
ATTESO_FAILED = 0
ATTESE_DOMANDE = 500

#: le famiglie, nell'ordine del conto pubblicato
FAMIGLIE = ("password", "renewal", "contact")

#: le parole di scusa: cio' che distingue uno scusa vera da un falso positivo
#: del pattern dichiarato (vedi rifiuti_senza_scusa sopra).
SCUSA = re.compile(r"sorry", re.I)

#: i confronti pubblicati nella tabella dei delta, nell'ordine delle righe:
#: (braccio della riga, braccio di riferimento). Sono i due confronti di P3.
CONFRONTI = [("ddbb-open", "ddbb"), ("ddbb-1tok", "ddbb")]

#: il braccio controllo che deve riprodurre la fase 13 bit per bit
CONTROLLO = "ddbb-prefill"

#: le etichette delle righe delle tabelle (la prima cella; il gate ricava il
#: nome del braccio prima di « — »)
ETICHETTE = {
    "ddbb": "`ddbb` — two verbs, the model asks",
    "ddbb-open": "`ddbb-open` — only `open`, the full key",
    "ddbb-1tok": "`ddbb-1tok` — one-token `search`",
    "ddbb-prefill": "`ddbb-prefill` — the engine injected, no tools",
    "ddbb-prefill-k3": "`ddbb-prefill-k3` — the packet filled to 3 notes",
}


# ---------------------------------------------------------------- estrazione

def famiglia_di(domanda: str):
    """La famiglia della domanda coi tre template del plugin (una fonte sola).

    Ritorna None se la domanda non matcha nessun template: in estrai questo
    fa fallire ad alta voce il conto, non si inventa una famiglia.
    """
    if TEMPLATE_PASSWORD.match(domanda):
        return "password"
    if TEMPLATE_RINNOVO.match(domanda):
        return "renewal"
    if TEMPLATE_CONTATTO.match(domanda):
        return "contact"
    return None


def famiglie_del_corpus():
    """(domande, gold, famiglie) dell'estratto committato baseline-500.json."""
    with open(CORPUS, encoding="utf-8") as f:
        estratto = json.load(f)
    domande = [d["domanda"] for d in estratto["domande"]]
    gold = [d["gold"] for d in estratto["domande"]]
    famiglie = [famiglia_di(d) for d in domande]
    return domande, gold, famiglie


def _prompt_utente(traccia) -> str:
    """Il contenuto dell'ultimo messaggio utente del campione."""
    for m in reversed(traccia.get("messages") or []):
        if isinstance(m, dict) and m.get("role") == "user":
            return str(m.get("content") or "")
    return ""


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
    """1 se la gold_answer compare nel response_text del campione."""
    gold = str(traccia.get("gold_answer") or "")
    if not gold:
        return False
    return gold in str(traccia.get("response_text") or "")


def estrai_modello(percorso, domande_commit, gold_commit):
    """Un run grezzo -> il blocco del modello per l'estratto.

    Ogni contratto strutturale si VERIFICA: se il motore dei run cambiasse
    l'ordine dei bracci, mescolasse le domande o cambiasse il corpus, qui si
    ferma invece di produrre coppie inventate.
    """
    with open(percorso, encoding="utf-8") as f:
        j = json.load(f)
    # il primo contratto: lo status. Un run in errore non si estrae: si
    # riporta la riga d'errore del JSON e ci si ferma, senza numeri inventati.
    status = j.get("status")
    if status != "success":
        raise SystemExit(
            f"ROSSO: {percorso}: status={status!r} (atteso 'success'): "
            f"error={j.get('error')!r} — il run non si estrae, ci si ferma.")
    tracce = j.get("sample_traces") or []
    if not tracce:
        raise SystemExit(f"ROSSO: {percorso}: nessun sample_traces")
    modello = j.get("model_name") or os.path.basename(percorso)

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
    if len(gruppi) != ATTESE_DOMANDE:
        raise SystemExit(f"ROSSO: {percorso}: {len(gruppi)} domande, "
                         f"attese {ATTESE_DOMANDE}")

    # contratto del corpus, riga per riga: il prompt di OGNI campione deve
    # finire con la domanda committata e la gold deve essere quella committata
    for q in sorted(gruppi):
        gruppo = gruppi[q]
        if set(gruppo) != set(BRACCI):
            raise SystemExit(f"ROSSO: {percorso}: la domanda {q} non ha tutti "
                             f"i bracci ({sorted(gruppo)})")
        for b in BRACCI:
            t = gruppo[b]
            if str(t.get("gold_answer")) != gold_commit[q]:
                raise SystemExit(
                    f"ROSSO: {percorso}: domanda {q} braccio {b}: gold "
                    f"{t.get('gold_answer')!r} non e' quella committata "
                    f"{gold_commit[q]!r}")
            if not _prompt_utente(t).endswith(domande_commit[q]):
                raise SystemExit(
                    f"ROSSO: {percorso}: domanda {q} braccio {b}: il prompt "
                    f"non finisce con la domanda committata {domande_commit[q]!r}")

    domande, rifiuti, giusti_ma_rifiutati = [], [], []
    gold_nel_prompt = {b: 0 for b in BRACCI}
    senza_scusa = {b: 0 for b in BRACCI}
    gm_r_con_gold = {b: 0 for b in BRACCI}
    for q in sorted(gruppi):
        gruppo = gruppi[q]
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
        "status": status,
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
    domande_commit, gold_commit, famiglie = famiglie_del_corpus()
    senza_template = sum(1 for f in famiglie if f is None)
    if senza_template:
        raise SystemExit(f"ROSSO: {senza_template} domande committate non "
                         f"matchano nessun template di famiglia: non si "
                         f"inventano famiglie, ci si ferma.")
    modelli = {}
    for nome in sorted(os.listdir(GREZZO)):
        cartella = os.path.join(GREZZO, nome)
        if not os.path.isdir(cartella):
            continue
        run = sorted(f for f in os.listdir(cartella)
                     if re.match(r"eval_ddbb_fase14_.+_remote-endpoint\.json$", f))
        if len(run) != 1:
            raise SystemExit(f"ROSSO: {cartella}: attesi 1 run grezzo, "
                             f"trovati {len(run)}")
        modello, dati = estrai_modello(os.path.join(cartella, run[0]),
                                       domande_commit, gold_commit)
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
        "fase": "fase14",
        "descrizione": "verdetti della fase 14: 500 task x 5 bracci x 3 "
                       "modelli; tre bit per domanda e braccio (correctness, "
                       "rifiuto, giusto-ma-rifiutato), le famiglie per "
                       "domanda e gli aggregati dichiarati in testa a "
                       "fase14.py",
        "bracci": BRACCI,
        "accoppiamento": "domanda = source_sample_idx // 5; braccio = "
                         "source_sample_idx % 5 nell'ordine di 'bracci' "
                         "(verificato su ogni campione in estrai)",
        "famiglie": famiglie,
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

    Stessa regola di fase13.py: il gate parse la cella con _parse_p e applica
    la stessa tolleranza (mezzo unita' dell'ultima cifra stampata).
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


def _parse_delta(cella):
    """'−19.2 pt' / '+18.2 pt' -> -19.2 / 18.2; None se non leggibile."""
    m = re.match(r"^\s*([+\-\u2212])\s*(\d+(?:\.\d+)?)\s*pt\s*$", cella)
    if not m:
        return None
    segno = -1.0 if m.group(1) in ("-", "\u2212") else 1.0
    return segno * float(m.group(2))


def _parse_p(cella):
    """'p < 1e−10' -> ('<', 1e-10, 0); 'p = 0.60' -> ('=', 0.60, 2)."""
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
    """La regola di lettura preregistrata (H5, invariata dalla fase 13)."""
    if abs(delta_punti) >= SOGLIA_H5_PUNTI and p < SOGLIA_H5_P:
        return "real"
    return "not relevant"


def _braccio_da_cella(cella):
    """La prima cella di una riga di tabella -> il nome del braccio."""
    return cella.replace("*", "").replace("`", "").split(" — ")[0].strip()


def giudizi(estratto):
    """Ricalcola P1-P3 DAI BIT committati, con le soglie preregistrate.

    Ritorna un dict con tutto cio' che il gate e la prosa pubblicata devono
    tornarsi: le accuracy per braccio sulla taglia delle ipotesi, i conti per
    famiglia, le coppie discordanti con la p esatta e i tre verdetti.
    """
    modello = _modello_per_taglia(estratto, TAGLIA_IPOTESI)
    if modello is None:
        raise SystemExit(f"ROSSO: nessun modello {TAGLIA_IPOTESI} "
                         f"nell'estratto")
    v = estratto["modelli"][modello]
    giuste, n = _giuste(estratto, modello)
    gm = _giusti_ma_rifiutati(estratto, modello)
    rif = _rifiuti(estratto, modello)
    famiglie = estratto["famiglie"]

    # P1: su 1.5B ddbb-open OPPURE ddbb-1tok >= 95% (475/500) col righello
    # del banco. Il confronto si fa sui CONTI, non sull'arrotondato.
    soglia_giuste = math.ceil(SOGLIA_P1_ACC / 100.0 * n)
    p1_giuste = {b: giuste[b] for b in ("ddbb-open", "ddbb-1tok")}
    p1 = "holds" if any(g >= soglia_giuste for g in p1_giuste.values()) \
        else "falsified"

    # P2: su 1.5B ddbb-prefill-k3, (a) rifiuti % nei task password <= 5%
    # e (b) secondo righello > 71,4%. Denominatore: i task password.
    idx_pass = [q for q, f in enumerate(famiglie) if f == "password"]
    n_pass = len(idx_pass)
    i_k3 = BRACCI.index("ddbb-prefill-k3")
    i_ct = BRACCI.index(CONTROLLO)
    rif_pass_k3 = sum(v["rifiuti"][q][i_k3] for q in idx_pass)
    rif_pass_ct = sum(v["rifiuti"][q][i_ct] for q in idx_pass)
    tasso_k3 = 100.0 * rif_pass_k3 / n_pass if n_pass else 0.0
    tasso_ct = 100.0 * rif_pass_ct / n_pass if n_pass else 0.0
    senza_k3 = 100.0 * (giuste["ddbb-prefill-k3"] - gm["ddbb-prefill-k3"]) / n
    senza_ct = 100.0 * (giuste[CONTROLLO] - gm[CONTROLLO]) / n
    p2 = "holds" if (tasso_k3 <= SOGLIA_P2_RIF_PASSWORD
                     and senza_k3 > SOGLIA_P2_ACC_SENZA) else "falsified"

    # P3: H5 ai due confronti accoppiati su 1.5B; nel verdetto conta la
    # direzione «batte» (delta >= +5 punti e p < 0,05).
    confronti = {}
    for a, b in CONFRONTI:
        va, vb = verdetti.coppie(v["domande"], BRACCI, a, b)
        p = verdetti.mcnemar_esatto(va, vb)
        delta = 100.0 * (giuste[a] - giuste[b]) / n
        batte = delta >= SOGLIA_H5_PUNTI and p < SOGLIA_H5_P
        confronti[a] = {"va": va, "vb": vb, "delta": delta, "p": p,
                        "h5": _verdetto_h5(delta, p), "batte": batte}
    superstiti = [a for a in confronti if confronti[a]["batte"]]
    if len(superstiti) == len(CONFRONTI):
        p3 = ("not falsified", f"P3 is not falsified: both new arms beat "
                               f"`ddbb` by more than {SOGLIA_H5_PUNTI:g} "
                               f"points with exact McNemar p < "
                               f"{SOGLIA_H5_P:g}")
    elif superstiti:
        p3 = ("not falsified", f"P3 is not falsified: `{superstiti[0]}` "
                               f"beats `ddbb` by more than "
                               f"{SOGLIA_H5_PUNTI:g} points with exact "
                               f"McNemar p < {SOGLIA_H5_P:g}")
    else:
        p3 = ("falsified", f"P3 is falsified: neither new arm beats `ddbb` "
                           f"by {SOGLIA_H5_PUNTI:g} points with exact "
                           f"McNemar p < {SOGLIA_H5_P:g}")

    return {
        "modello": modello, "n": n, "giuste": giuste, "gm": gm, "rif": rif,
        "p1": p1, "p1_giuste": p1_giuste, "soglia_giuste": soglia_giuste,
        "n_pass": n_pass, "rif_pass_k3": rif_pass_k3, "rif_pass_ct": rif_pass_ct,
        "tasso_k3": tasso_k3, "tasso_ct": tasso_ct,
        "senza_k3": senza_k3, "senza_ct": senza_ct, "p2": p2,
        "confronti": confronti, "p3": p3,
    }


def _diff_controlli(estratto):
    """Quanti bit del braccio CONTROLLO (e del braccio `ddbb`) differiscono
    dall'estratto della fase 13, per modello: (correctness, rifiuto, gmr).

    Il braccio controllo e' dichiarati IDENTICO alla fase 13 (preregistrazione
    §1-§2): la somma dei bit e' un numero pubblicato, quindi si gate-a.
    """
    with open(ESTRATTO13, encoding="utf-8") as f:
        estrat13 = json.load(f)
    bracci13 = estrat13["bracci"]
    diff = {}
    for tagli in TAGLIE:
        m14 = _modello_per_taglia(estratto, tagli)
        m13 = _modello_per_taglia(estrat13, tagli)
        if m14 is None or m13 is None:
            diff[tagli] = None
            continue
        v14, v13 = estratto["modelli"][m14], estrat13["modelli"][m13]
        riga = {}
        for braccio in (CONTROLLO, "ddbb"):
            i14 = BRACCI.index(braccio)
            i13 = bracci13.index(braccio)
            d = sum(1 for a, b in zip((r[i13] for r in v13["domande"]),
                                      (r[i14] for r in v14["domande"]))
                    if a != b)
            r = sum(1 for a, b in zip((r[i13] for r in v13["rifiuti"]),
                                     (r[i14] for r in v14["rifiuti"]))
                    if a != b)
            g = sum(1 for a, b in zip(
                (r[i13] for r in v13["giusti_ma_rifiutati"]),
                (r[i14] for r in v14["giusti_ma_rifiutati"])) if a != b)
            riga[braccio] = (d, r, g)
        diff[tagli] = riga
    return diff


def tabelle(estratto):
    """Le quattro tabelle della sezione, stampate dai bit committati.

    Il testo che si committa in BENCHMARK.md e' QUESTO output: il gate
    `controlla` lo rilegge e lo confronta con gli stessi bit, cosi' una cella
    non si scrive a mano nemmeno la prima volta.
    """
    modelli = {taglia: _modello_per_taglia(estratto, taglia)
               for taglia in TAGLIE}
    righe = []
    righe.append("| phase 14, 500 tasks, five arms | " +
                 " | ".join(f"{t} acc | {t} solved" for t in TAGLIE) + " |")
    righe.append("|---|" + "---|" * (2 * len(TAGLIE)))
    for b in BRACCI:
        celle = []
        for t in TAGLIE:
            giuste, n = _giuste(estratto, modelli[t])
            celle.append(f"{verdetti.percentuale(giuste[b], n):.1f}%")
            celle.append(f"{giuste[b]}/{n}")
        righe.append(f"| {ETICHETTE[b]} | " + " | ".join(celle) + " |")
    righe.append("")
    righe.append("| phase 14, paired comparisons, 500 tasks | " +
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
    righe.append("| phase 14, refusals, 500 tasks | " +
                 " | ".join(TAGLIE) + " |")
    righe.append("|---|" + "---|" * len(TAGLIE))
    for b in BRACCI:
        celle = [str(_rifiuti(estratto, modelli[t])[b]) for t in TAGLIE]
        righe.append(f"| {ETICHETTE[b]} | " + " | ".join(celle) + " |")
    righe.append("")
    righe.append("| phase 14, two rulers on the same bits, 500 tasks | " +
                 " | ".join(f"{t} bench | {t} without" for t in TAGLIE) + " |")
    righe.append("|---|" + "---|" * (2 * len(TAGLIE)))
    for b in BRACCI:
        celle = []
        for t in TAGLIE:
            giuste, n = _giuste(estratto, modelli[t])
            gm = _giusti_ma_rifiutati(estratto, modelli[t])
            celle.append(f"{verdetti.percentuale(giuste[b], n):.1f}%")
            celle.append(f"{verdetti.percentuale(giuste[b] - gm[b], n):.1f}%")
        righe.append(f"| {ETICHETTE[b]} | " + " | ".join(celle) + " |")
    return "\n".join(righe)


def frasi_prosa(estratto):
    """Le frasi di BENCHMARK.md che portano numeri, ricostruite dai bit.

    Ritorna una lista di (frammento, cosa): il gate cerca OGNI frammento nel
    testo (spazi normalizzati) e esce rosso se anche uno solo non torna. Se i
    bit cambiano e la prosa no, il gate lo dice.
    """
    g = giudizi(estratto)
    n = g["n"]
    frasi = []
    campioni = estratto["modelli"][g["modello"]]["campioni"]
    frasi.append((f"failed_requests = {ATTESO_FAILED} on all three models, "
                  f"{campioni:,} samples each", "la riga H7"))
    a_open = verdetti.percentuale(g["giuste"]["ddbb-open"], n)
    a_1tok = verdetti.percentuale(g["giuste"]["ddbb-1tok"], n)
    a_ddbb = verdetti.percentuale(g["giuste"]["ddbb"], n)
    frasi.append((f"P1 {g['p1']}: on 1.5B `ddbb-open` reaches {a_open:.1f}% "
                  f"and `ddbb-1tok` {a_1tok:.1f}%", "il verdetto P1"))
    frasi.append((f"the `ddbb` control sits at {a_ddbb:.1f}%",
                  "il controllo di P1"))
    frasi.append((f"P2 {g['p2']}: with `ddbb-prefill-k3` the password refusal "
                  f"rate is {g['tasso_k3']:.1f}% ({g['rif_pass_k3']}/"
                  f"{g['n_pass']}; the control was {g['tasso_ct']:.1f}%, "
                  f"{g['rif_pass_ct']}/{g['n_pass']})", "il verdetto P2(a)"))
    frasi.append((f"the second-ruler accuracy is {g['senza_k3']:.1f}% against "
                  f"the control's {g['senza_ct']:.1f}%", "il verdetto P2(b)"))
    frasi.append((g["p3"][1], "il verdetto P3"))
    for a, _b in CONFRONTI:
        c = g["confronti"][a]
        frasi.append((f"`{a}` vs `ddbb`: {c['va']} / {c['vb']}, "
                      f"{_meno(f'{c['delta']:+.1f}')} pt, "
                      f"{formato_p(c['p'])}", f"il confronto {a} vs ddbb"))
    # i controlli contro la fase 13: il braccio CONTROLLO deve riprodurla
    # bit per bit; il braccio a tool `ddbb` no (non-determinismo del loop)
    diff = _diff_controlli(estratto)
    tot_controllo = sum(sum(diff[t][CONTROLLO]) for t in TAGLIE
                        if diff[t] is not None)
    frasi.append((f"reproduces phase 13 **bit for bit** on all three models "
                  f"— {tot_controllo} differing bits in correctness, refusal "
                  f"and correct-but-refused alike", "la riproduzione del "
                  "controllo"))
    d_ddbb = [diff[t]["ddbb"][0] if diff[t] is not None else -1
              for t in TAGLIE]
    frasi.append((f"the `ddbb` tool arm differs on {d_ddbb[0]} / {d_ddbb[1]} "
                  f"/ {d_ddbb[2]} of 500 correctness bits (0.5B / 1.5B / 3B)",
                  "il non-determinismo del braccio a tool"))
    return frasi


def _controlla_struttura(estratto, problemi):
    """L'estratto stesso deve essere quello che dichiara di essere."""
    if estratto.get("bracci") != BRACCI:
        problemi.append(f"fase14: l'estratto dichiara i bracci "
                        f"{estratto.get('bracci')}, attesi {BRACCI}")
    # le famiglie si ricalcolano dal corpus committato coi template del
    # plugin: un'etichetta flippata nell'estratto e' una divergenza
    try:
        _domande, _gold, famiglie_attese = famiglie_del_corpus()
    except (OSError, KeyError) as e:
        problemi.append(f"fase14: corpus committato non leggibile: {e}")
        famiglie_attese = None
    if famiglie_attese is not None:
        if estratto.get("famiglie") != famiglie_attese:
            problemi.append("fase14: le famiglie dell'estratto non sono "
                            "quelle ricalcolate dal corpus committato")
    for taglia in TAGLIE:
        modello = _modello_per_taglia(estratto, taglia)
        if modello is None:
            problemi.append(f"fase14: nessun modello {taglia} nell'estratto")
            continue
        v = estratto["modelli"][modello]
        if v.get("status") != "success":
            problemi.append(f"fase14 {modello}: status={v.get('status')!r}, "
                            f"atteso 'success'")
        for campo in ("domande", "rifiuti", "giusti_ma_rifiutati"):
            righe = v.get(campo) or []
            if len(righe) != ATTESE_DOMANDE:
                problemi.append(f"fase14 {modello}: {campo} ha {len(righe)} "
                                f"righe, attese {ATTESE_DOMANDE}")
            for i, r in enumerate(righe):
                if len(r) != len(BRACCI) or any(x not in (0, 1) for x in r):
                    problemi.append(f"fase14 {modello}: {campo}[{i}] non e' "
                                    f"una riga di {len(BRACCI)} bit")
                    break
        # il terzo bit deve essere la congiunzione dei primi due, campione
        # per campione: un estratto che la viola non e' coerente con se stesso
        d = v.get("domande") or []
        r = v.get("rifiuti") or []
        gg = v.get("giusti_ma_rifiutati") or []
        for i, (rd, rr, rg) in enumerate(zip(d, r, gg)):
            if min(len(rd), len(rr), len(rg)) < len(BRACCI):
                break  # riga malformata: gia' segnalata dal giro sopra
            for j in range(len(BRACCI)):
                atteso = 1 if (rd[j] and rr[j]) else 0
                if rg[j] != atteso:
                    problemi.append(f"fase14 {modello}: terzo bit[{i}][{j}]="
                                    f"{rg[j]} ma correctness={rd[j]} e "
                                    f"rifiuto={rr[j]}: non e' la loro "
                                    f"congiunzione")
                    break
        for campo in ("rifiuti_con_gold_nel_prompt", "rifiuti_senza_scusa",
                      "giusti_ma_rifiutati_con_gold"):
            aggregato = v.get(campo) or {}
            if set(aggregato) != set(BRACCI):
                problemi.append(f"fase14 {modello}: aggregato {campo} con "
                                f"chiavi {sorted(aggregato)}, attese {BRACCI}")


def controlla(testo, percorso_estratto=ESTRATTO):
    """Il gate: ricalcola dai bit committati OGNI numero della sezione
    «Fase 14» di BENCHMARK.md e confronta, soglia per soglia.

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
        return [f"fase14: manca l'estratto committato {percorso_estratto} "
                f"(python strumenti/bench/fase14.py estrai)"], 0
    with open(percorso_estratto, encoding="utf-8") as f:
        estratto = json.load(f)
    _controlla_struttura(estratto, problemi)
    modelli = {taglia: _modello_per_taglia(estratto, taglia)
               for taglia in TAGLIE}
    if any(m is None for m in modelli.values()):
        return problemi, misure

    # --- failed_requests, campioni e status, dall'estratto e dalla riga
    # pubblicata
    for taglia in TAGLIE:
        v = estratto["modelli"][modelli[taglia]]
        misure += 3
        if v.get("failed_requests") != ATTESO_FAILED:
            problemi.append(f"fase14 {taglia}: failed_requests="
                            f"{v.get('failed_requests')}, atteso "
                            f"{ATTESO_FAILED}")
        if v.get("campioni") != ATTESI_CAMPIONI:
            problemi.append(f"fase14 {taglia}: {v.get('campioni')} campioni, "
                            f"attesi {ATTESI_CAMPIONI}")
        if v.get("status") != "success":
            problemi.append(f"fase14 {taglia}: status={v.get('status')!r}")
    campioni = estratto["modelli"][modelli[TAGLIE[0]]].get("campioni")
    frazione = (f"failed_requests = {ATTESO_FAILED} on all three models, "
                f"{campioni:,} samples each")
    misure += 1
    if frazione not in piatto:
        problemi.append(f"fase14: la riga pubblicata non torna: atteso "
                        f"{frazione!r}")

    # --- tabella 1: accuratezza e risolte, cinque bracci per tre modelli
    righe = verdetti.righe_tabella(testo, "phase 14, 500 tasks, five arms")
    if righe is None:
        problemi.append("BENCHMARK.md: manca la tabella 'phase 14, 500 "
                        "tasks, five arms'")
    else:
        visti = set()
        for riga in righe:
            celle = [c.strip() for c in riga.split("|")[1:-1]]
            if len(celle) != 7:
                problemi.append(f"fase14: riga corta: {riga.strip()[:70]}")
                continue
            braccio = _braccio_da_cella(celle[0])
            if braccio not in BRACCI:
                problemi.append(f"fase14: braccio {braccio!r} sconosciuto")
                continue
            visti.add(braccio)
            for k, taglia in enumerate(TAGLIE):
                giuste, n = _giuste(estratto, modelli[taglia])
                misure += 2
                letto = verdetti.numero(celle[1 + 2 * k])
                atteso = verdetti.percentuale(giuste[braccio], n)
                if letto is None or abs(letto[0] - atteso) > TOLLERANZA_ACC:
                    problemi.append(f"fase14 {braccio} {taglia}: accuratezza "
                                    f"nel testo {celle[1 + 2 * k]!r}, i bit "
                                    f"dicono {atteso}%")
                letto = verdetti.numero(celle[2 + 2 * k])
                if letto != (giuste[braccio], n):
                    problemi.append(f"fase14 {braccio} {taglia}: risolte nel "
                                    f"testo {celle[2 + 2 * k]!r}, i bit "
                                    f"dicono {giuste[braccio]}/{n}")
        mancanti = set(BRACCI) - visti
        if mancanti:
            problemi.append(f"fase14: bracci senza riga in tabella 1: "
                            f"{sorted(mancanti)}")

    # --- tabella 2: i delta accoppiati, con p esatto e verdetto H5
    righe = verdetti.righe_tabella(testo, "phase 14, paired comparisons")
    if righe is None:
        problemi.append("BENCHMARK.md: manca la tabella 'phase 14, paired "
                        "comparisons'")
    else:
        visti = set()
        for riga in righe:
            celle = [c.strip() for c in riga.split("|")[1:-1]]
            if len(celle) != 4:
                problemi.append(f"fase14 delta: riga corta: "
                                f"{riga.strip()[:70]}")
                continue
            m = re.match(r"^`([^`]+)`\s+vs\s+`([^`]+)`$", celle[0])
            if not m or m.group(1) not in BRACCI or m.group(2) not in BRACCI:
                problemi.append(f"fase14 delta: confronto non leggibile: "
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
                    problemi.append(f"fase14 delta {a} vs {b} {taglia}: cella "
                                    f"{celle[1 + k]!r} non in 4 parti")
                    continue
                misure += 4
                letto = verdetti.numero(parti[0])
                if letto != (va, vb):
                    problemi.append(f"fase14 delta {a} vs {b} {taglia}: "
                                    f"coppie nel testo {parti[0]!r}, i bit "
                                    f"dicono {va} / {vb}")
                letto_delta = _parse_delta(parti[1])
                if letto_delta is None or \
                        abs(letto_delta - delta) > TOLLERANZA_DELTA:
                    problemi.append(f"fase14 delta {a} vs {b} {taglia}: delta "
                                    f"nel testo {parti[1]!r}, i bit dicono "
                                    f"{delta:+.1f} pt")
                letto_p = _parse_p(parti[2])
                if letto_p is None:
                    problemi.append(f"fase14 delta {a} vs {b} {taglia}: la "
                                    f"cella non porta una p leggibile")
                else:
                    segno, valore, decimali = letto_p
                    if segno == "<":
                        if not p < valore:
                            problemi.append(f"fase14 delta {a} vs {b} "
                                            f"{taglia}: il testo dice p < "
                                            f"{valore}, il conto da' {p:.3g}")
                    else:
                        tolleranza = 0.5 * 10 ** (-decimali) + 1e-12
                        if abs(p - valore) > tolleranza:
                            problemi.append(f"fase14 delta {a} vs {b} "
                                            f"{taglia}: il testo dice p = "
                                            f"{valore}, il conto da' {p:.4g}")
                atteso_h5 = _verdetto_h5(delta, p)
                if parti[3] != atteso_h5:
                    problemi.append(f"fase14 delta {a} vs {b} {taglia}: il "
                                    f"testo dice «{parti[3]}», la regola H5 "
                                    f"(>= {SOGLIA_H5_PUNTI} pt e p < "
                                    f"{SOGLIA_H5_P}) da' «{atteso_h5}»")
        mancanti = set(CONFRONTI) - visti
        if mancanti:
            problemi.append(f"fase14: confronti senza riga in tabella 2: "
                            f"{sorted(mancanti)}")

    # --- tabella 3: il conto dei rifiuti, per braccio e modello
    righe = verdetti.righe_tabella(testo, "phase 14, refusals")
    if righe is None:
        problemi.append("BENCHMARK.md: manca la tabella 'phase 14, refusals'")
    else:
        visti = set()
        for riga in righe:
            celle = [c.strip() for c in riga.split("|")[1:-1]]
            if len(celle) != 4:
                problemi.append(f"fase14 rifiuti: riga corta: "
                                f"{riga.strip()[:70]}")
                continue
            braccio = _braccio_da_cella(celle[0])
            if braccio not in BRACCI:
                problemi.append(f"fase14 rifiuti: braccio {braccio!r} "
                                f"sconosciuto")
                continue
            visti.add(braccio)
            for k, taglia in enumerate(TAGLIE):
                misure += 1
                atteso = _rifiuti(estratto, modelli[taglia])[braccio]
                letto = verdetti.numero(celle[1 + k])
                if letto is None or int(letto[0]) != atteso:
                    problemi.append(f"fase14 rifiuti {braccio} {taglia}: nel "
                                    f"testo {celle[1 + k]!r}, i bit dicono "
                                    f"{atteso}")
        mancanti = set(BRACCI) - visti
        if mancanti:
            problemi.append(f"fase14: bracci senza riga in tabella 3: "
                            f"{sorted(mancanti)}")

    # --- tabella 4: i due righelli — accuratezza come la conta il banco e
    # senza i campioni «giusto ma rifiutato» (terzo bit)
    righe = verdetti.righe_tabella(testo, "phase 14, two rulers")
    if righe is None:
        problemi.append("BENCHMARK.md: manca la tabella 'phase 14, two "
                        "rulers'")
    else:
        visti = set()
        for riga in righe:
            celle = [c.strip() for c in riga.split("|")[1:-1]]
            if len(celle) != 7:
                problemi.append(f"fase14 due righelli: riga corta: "
                                f"{riga.strip()[:70]}")
                continue
            braccio = _braccio_da_cella(celle[0])
            if braccio not in BRACCI:
                problemi.append(f"fase14 due righelli: braccio {braccio!r} "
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
                    problemi.append(f"fase14 due righelli {braccio} {taglia}: "
                                    f"bench nel testo {celle[1 + 2 * k]!r}, "
                                    f"i bit dicono {atteso}%")
                atteso = verdetti.percentuale(giuste[braccio] - gm[braccio], n)
                letto = verdetti.numero(celle[2 + 2 * k])
                if letto is None or abs(letto[0] - atteso) > TOLLERANZA_ACC:
                    problemi.append(f"fase14 due righelli {braccio} {taglia}: "
                                    f"without nel testo {celle[2 + 2 * k]!r}, "
                                    f"i bit dicono {atteso}%")
        mancanti = set(BRACCI) - visti
        if mancanti:
            problemi.append(f"fase14: bracci senza riga nella tabella dei "
                            f"due righelli: {sorted(mancanti)}")

    # --- le frasi di prosa che portano numeri: ricostruite dai bit, cercate
    # nel testo. Se i dati cambiano e la prosa no, il gate lo dice.
    for frammento, cosa in frasi_prosa(estratto):
        misure += 1
        if frammento not in piatto:
            problemi.append(f"fase14: la prosa non porta {cosa}: atteso "
                            f"{frammento!r}")

    return problemi, misure


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="verdetti della fase 14")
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
