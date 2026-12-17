#!/usr/bin/env python3
"""Verdetti delle fasi su modello: dal grezzo ai numeri, in un file che si committa.

Perche' esiste (BENCHMARK era bugiardo): BENCHMARK.md prometteva che ogni numero
si potesse tracciare a un JSON committato. Non era vero: `gbench-study/` e'
gitignorato, e i risultati grezzi (222 MB) restano fuori dal repo. Qui si
estrae dai run grezzi il minimo che serve a *ricontrollare ogni numero*: per
ogni fase, ogni modello, ogni domanda, un bit per braccio (giusto / sbagliato).
Da quei bit si ricalcolano accuratezza, coppie discordanti e p esatto di McNemar.

    python strumenti/bench/verdetti.py estrai     # grezzo -> verdetti/*.json
    python strumenti/bench/verdetti.py controlla  # verdetti + BENCHMARK.md vs se stesso

Il grezzo non entra nel repo, l'estratto si': l'estratto e' piccolo, e' un
derivato di una funzione sola (questa), e senza readme-che-lo-dice non si puo'
falsificare.

Legge:  gbench-study/colab-risultati/**/eval_ddbb_memory_*_remote-endpoint.json
Scrive: strumenti/bench/verdetti/faseN.json
"""
import glob
import json
import os
import re
import sys
from math import comb

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(os.path.dirname(QUI))
GREZZO = os.path.join(RADICE, "gbench-study", "colab-risultati")
DESTINAZIONE = os.path.join(QUI, "verdetti")
BENCHMARK = os.path.join(RADICE, "BENCHMARK.md")

# l'ordine dei bracci e' il contratto dei file: non si cambia senza rigenerare
BRACCI = ["context-full", "ddbb", "ddbb-mini", "prefill", "prefill+tools"]
FASI = ["fase3", "fase4", "fase5", "fase6", "fase7", "fase8", "fase9"]


# ---------------------------------------------------------------- estrazione

def modello_del_file(percorso):
    """eval_ddbb_memory_Qwen2.5-0.5B-Instruct_remote-endpoint.json -> Qwen2.5-0.5B-Instruct"""
    nome = os.path.basename(percorso)
    m = re.match(r"eval_ddbb_memory_(.+)_remote-endpoint\.json$", nome)
    return m.group(1) if m else None


def estrai_modello(percorso):
    """Ritorna (bracci, domande) con domande[i] = lista di 1/0 nell'ordine dei bracci.

    Fallisce ad alta voce se il raggruppamento non regge: i campioni dei run
    sono 5 per domanda in ordine di braccio (source_sample_idx // n_bracci), e
    lo si verifica invece di fidarsi — se un giorno il motore dei run mescola
    l'ordine, questo script deve dire di no, non produrre coppie inventate.
    """
    with open(percorso, encoding="utf-8") as f:
        j = json.load(f)
    tracce = j.get("sample_traces") or []
    if not tracce:
        raise SystemExit(f"ROSSO: {percorso}: nessun sample_traces")

    presenti = {t["category"] for t in tracce}
    bracci = [b for b in BRACCI if b in presenti]
    ignoti = presenti - set(BRACCI)
    if ignoti:
        raise SystemExit(f"ROSSO: {percorso}: bracci sconosciuti {sorted(ignoti)}")
    n = len(bracci)
    if n == 0:
        raise SystemExit(f"ROSSO: {percorso}: zero bracci")

    per_domanda = {}
    for t in tracce:
        q = t["source_sample_idx"] // n
        per_domanda.setdefault(q, {})[t["category"]] = t

    domande = []
    for q in sorted(per_domanda):
        gruppo = per_domanda[q]
        if set(gruppo) != set(bracci):
            raise SystemExit(
                f"ROSSO: {percorso}: la domanda {q} non ha tutti i bracci "
                f"({sorted(gruppo)}) — il raggruppamento per source_sample_idx "
                f"// {n} non regge, non si estrae nulla")
        ori = {str(t.get("gold_answer")) for t in gruppo.values()}
        if len(ori) != 1:
            raise SystemExit(
                f"ROSSO: {percorso}: la domanda {q} ha risposte d'oro diverse "
                f"{sorted(ori)} — i bracci non sono la stessa domanda")
        domande.append([1 if gruppo[b]["is_correct"] else 0 for b in bracci])

    # i buchi nella numerazione non si nascondono
    if len(domande) != len(per_domanda):
        raise SystemExit(f"ROSSO: {percorso}: numerazione delle domande non compatta")
    return bracci, domande


def estrai():
    if not os.path.isdir(GREZZO):
        raise SystemExit(
            f"ROSSO: manca {GREZZO}: il grezzo dei run non c'e' su questa macchina.\n"
            "       I verdetti committati bastano a controllare i numeri; "
            "estrarli di nuovo vuole i run di Kaggle.")
    os.makedirs(DESTINAZIONE, exist_ok=True)
    fatto = 0
    for fase in FASI:
        cartella = os.path.join(GREZZO, fase)
        if not os.path.isdir(cartella):
            print(f"[salto] {fase}: nessun run su questa macchina")
            continue
        file_run = sorted(glob.glob(os.path.join(cartella, "**", "eval_ddbb_memory_*_remote-endpoint.json"),
                                     recursive=True))
        if not file_run:
            print(f"[salto] {fase}: nessun eval_*.json")
            continue
        uscita = {"fase": fase, "bracci": None, "modelli": {}}
        for percorso in file_run:
            modello = modello_del_file(percorso)
            if modello is None:
                raise SystemExit(f"ROSSO: nome di file inatteso: {percorso}")
            bracci, domande = estrai_modello(percorso)
            if uscita["bracci"] is None:
                uscita["bracci"] = bracci
            elif uscita["bracci"] != bracci:
                raise SystemExit(
                    f"ROSSO: {fase}: bracci diversi fra modelli "
                    f"({uscita['bracci']} contro {bracci}): la fase va spezzata")
            uscita["modelli"][modello] = {"domande": domande}
        with open(os.path.join(DESTINAZIONE, f"{fase}.json"), "w", encoding="utf-8") as f:
            json.dump(uscita, f, separators=(",", ":"))
            f.write("\n")
        print(f"[ok] {fase}: {len(uscita['modelli'])} modelli, "
              f"{len(next(iter(uscita['modelli'].values()))['domande'])} domande, "
              f"bracci {uscita['bracci']}")
        fatto += 1
    if fatto == 0:
        raise SystemExit("ROSSO: nessuna fase estratta")
    return 0


# ------------------------------------------------------------------ conti

def carica_verdetti(fase):
    percorso = os.path.join(DESTINAZIONE, f"{fase}.json")
    if not os.path.isfile(percorso):
        raise SystemExit(f"ROSSO: manca il verdetto committato {percorso}")
    with open(percorso, encoding="utf-8") as f:
        return json.load(f)


def conti(verdetto, modello):
    bracci = verdetto["bracci"]
    domande = verdetto["modelli"][modello]["domande"]
    n = len(domande)
    giuste = {b: sum(r[i] for r in domande) for i, b in enumerate(bracci)}
    return bracci, domande, n, giuste


def mcnemar_esatto(vittorie, sconfitte):
    """p esatto a due code del test di McNemar, binomiale(0.5)."""
    n = vittorie + sconfitte
    if n == 0:
        return 1.0
    k = min(vittorie, sconfitte)
    coda = sum(comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2 * coda)


def coppie(domande, bracci, a, b):
    """(vince a, vince b) sulle domande in cui i due bracci discordano."""
    ia, ib = bracci.index(a), bracci.index(b)
    va = vb = 0
    for r in domande:
        if r[ia] and not r[ib]:
            va += 1
        elif r[ib] and not r[ia]:
            vb += 1
    return va, vb


# ---------------------------------------------------------------- controllo

def percentuale(giuste, n):
    return round(100.0 * giuste / n, 1)


ETICHETTE = {
    "full context": "context-full",
    "`ddbb`": "ddbb",
    "`ddbb-mini`": "ddbb-mini",
    "`prefill+tools`": "prefill+tools",
}
RIC_PREFILL = re.compile(r"\*\*`prefill`")


def braccio_da_riga(riga):
    """Dalla prima cella di una riga di tabella al nome del braccio."""
    cella = riga.split("|")[1].strip()
    if RIC_PREFILL.search(riga.split("|")[1]):
        return "prefill"
    for etichetta, braccio in ETICHETTE.items():
        if cella.startswith(etichetta) or cella.startswith("**" + etichetta):
            return braccio
    return None


def p_leggibile(testo):
    """'p < 1e−5' -> ('<', 1e-5); 'p = 0.00004' -> ('=', 0.00004); None se assente."""
    m = re.search(r"p\s*(<|=)\s*([0-9.]+)\s*(?:e\s*[−-]\s*([0-9]+)|e([−-]?[0-9]+))?", testo)
    if not m:
        return None
    segno, base, e1, e2 = m.group(1), m.group(2), m.group(3), m.group(4)
    valore = float(base)
    esponente = e1 if e1 is not None else e2
    if esponente is not None:
        valore = float(f"{base}e{esponente.replace('−', '-')}")
    return segno, valore


def numero(cella):
    """'**113/120**' -> (113, 120); '50.8%' -> ('50.8',); '**56 / 4**' -> (56, 4)."""
    pulito = cella.replace("*", "").replace(",", "").strip()
    m = re.match(r"^(-?\d+(?:\.\d+)?)%?$", pulito)
    if m:
        return (float(m.group(1)),)
    m = re.match(r"^(\d+)\s*/\s*(\d+)$", pulito)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    return None


def righe_tabella(testo, intestazione):
    """Le righe della tabella che comincia con la riga di intestazione data."""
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


def controlla_baseline(testo):
    """I numeri del confronto con i lettori classici (baseline.py).

    L'estratto `verdetti/baseline.json` porta, per ogni braccio, ogni larghezza
    e ogni domanda: se la verita' e' stata portata (un bit), quanti byte sono
    stati iniettati e quante voci. Da quei tre elenchi si ricalcolano le celle
    della tabella qui sotto, senza modello, senza GPU e senza binario: e' la
    ragione per cui l'estratto esiste.
    """
    problemi = []
    misure = 0
    percorso = os.path.join(DESTINAZIONE, "baseline.json")
    if not os.path.isfile(percorso):
        return ["manca l'estratto committato verdetti/baseline.json "
                "(python strumenti/bench/baseline.py --estrai)"], 0
    with open(percorso, encoding="utf-8") as f:
        estratto = json.load(f)
    cose = estratto["cose"]
    righe = righe_tabella(testo, "arm (baseline)")
    if righe is None:
        return ["BENCHMARK.md: manca la tabella 'arm (baseline)'"], 0

    visti = set()
    for riga in righe:
        # qui la PRIMA colonna e' il nome del braccio, quindi si prendono tutte
        # le celle: `[2:-1]` (lo scarto usato dalle tabelle delle fasi, dove la
        # prima colonna e' l'etichetta e non un numero) mangerebbe il braccio.
        celle = [c.strip() for c in riga.split("|")[1:-1]]
        if len(celle) < 5:
            problemi.append(f"baseline: riga corta: {riga.strip()[:70]}")
            continue
        braccio = celle[0].replace("*", "").replace("`", "").strip()
        larghezza = numero(celle[1])
        if larghezza is None:
            problemi.append(f"baseline {braccio}: la larghezza {celle[1]!r} non "
                            f"e' un numero")
            continue
        k = str(int(larghezza[0]))
        if k not in estratto["misure"] and braccio == "dump":
            # il dump non dipende da k: nell'estratto c'e' per ogni larghezza
            # perche' il conto e' uniforme, e qui si controlla che lo dica.
            problemi.append(f"baseline: k={k} non misurato nell'estratto")
            continue
        if k not in estratto["misure"]:
            problemi.append(f"baseline: k={k} non misurato nell'estratto")
            continue
        if braccio not in estratto["misure"][k]:
            problemi.append(f"baseline: braccio {braccio!r} assente "
                            f"dall'estratto (k={k})")
            continue
        dato = estratto["misure"][k][braccio]
        visti.add((braccio, k))
        task = len(dato["trovato"])
        trovati = sum(dato["trovato"])
        byte = sum(dato["byte"]) / max(1, task)
        voci = sum(dato["voci"]) / max(1, task)

        misure += 1
        if numero(celle[2]) != (trovati, task):
            problemi.append(f"baseline {braccio} k={k}: trovati nel testo "
                            f"{celle[2].strip()!r}, l'estratto dice "
                            f"{trovati}/{task}")
        misure += 1
        letto = numero(celle[3])
        if letto is None or abs(letto[0] - byte) > 0.5:
            problemi.append(f"baseline {braccio} k={k}: byte/task nel testo "
                            f"{celle[3].strip()!r}, l'estratto dice {byte:.0f}")
        misure += 1
        letto = numero(celle[4])
        if letto is None or abs(letto[0] - voci) > 0.005:
            problemi.append(f"baseline {braccio} k={k}: voci medie nel testo "
                            f"{celle[4].strip()!r}, l'estratto dice {voci:.2f}")

    for k in sorted(estratto["misure"], key=int):
        for braccio in estratto["misure"][k]:
            if (braccio, k) not in visti:
                problemi.append(f"baseline: {braccio} k={k} misurato ma senza "
                                f"riga in tabella")
    if cose.get("task") and any(len(estratto["misure"][k]["dump"]["trovato"])
                                != cose["task"]
                                for k in estratto["misure"]):
        problemi.append("baseline: l'estratto non ha un bit per ogni domanda")
    return problemi, misure


def controlla_readme(estratto):
    """La riga della faccia: anche il README ha un numero, e paga lo stesso dazio.

    La frase cercata e' quella che parla del confronto con l'indice lessicale
    (`At equal recall ...`). Se un giorno sparisce, questo gate lo dice invece
    di lasciare la faccia senza il suo numero.
    """
    problemi = []
    misure = 0
    percorso = os.path.join(RADICE, "README.md")
    if not os.path.isfile(percorso):
        return ["manca README.md"], 0
    with open(percorso, encoding="utf-8") as f:
        righe = f.read().splitlines()
    inizio = next((i for i, r in enumerate(righe)
                   if r.startswith("- **At equal recall")), None)
    if inizio is None:
        return ["README.md: manca la riga '- **At equal recall ...'"], 0
    frase = righe[inizio]
    for successiva in righe[inizio + 1:]:
        if not successiva.strip():
            break
        frase += " " + successiva.strip()

    misure_k = estratto["misure"]["3"]
    byte_bm25 = sum(misure_k["bm25"]["byte"]) / len(misure_k["bm25"]["byte"])
    byte_ddbb = sum(misure_k["ddbb-termini"]["byte"]) / len(misure_k["ddbb-termini"]["byte"])
    voci_bm25 = sum(misure_k["bm25"]["voci"]) / len(misure_k["bm25"]["voci"])
    voci_ddbb = sum(misure_k["ddbb-termini"]["voci"]) / len(misure_k["ddbb-termini"]["voci"])
    task = len(misure_k["dump"]["trovato"])
    trovati_bm25 = sum(misure_k["bm25"]["trovato"])
    trovati_domanda = sum(misure_k["ddbb-domanda"]["trovato"])

    attese = [
        (r"(\d+\.\d)× fewer bytes", round(byte_bm25 / byte_ddbb, 1),
         "il fattore sui byte"),
        (r"(\d+) bytes per task", round(byte_bm25), "i byte di BM25/FTS5"),
        (r"`ddbb` at (\d+)", round(byte_ddbb), "i byte di ddbb"),
        (r"need (\d+\.\d)", round(voci_bm25 / voci_ddbb, 1),
         "il fattore sulle voci"),
        (r"reach (\d+)/(\d+)", (trovati_bm25, task), "le vittorie di BM25/FTS5"),
        (r"delivers (\d+)/(\d+)", (trovati_domanda, task),
         "le vittorie di ddbb con la domanda intera"),
    ]
    for schema, atteso, etichetta in attese:
        m = re.search(schema, frase)
        misure += 1
        if m is None:
            problemi.append(f"README: nella riga della baseline non trovo "
                            f"{etichetta} (schema {schema!r})")
            continue
        if schema.startswith("reach") or schema.startswith("delivers"):
            letto = (int(m.group(1)), int(m.group(2)))
        else:
            letto = float(m.group(1))
        if letto != atteso:
            problemi.append(f"README: {etichetta} nel testo e' {letto}, "
                            f"l'estratto dice {atteso}")
    return problemi, misure


def controlla():
    problemi = []
    misure = 0

    with open(BENCHMARK, encoding="utf-8") as f:
        testo = f.read()

    # --- tabella della fase 9: accuratezza, risolte, coppie contro prefill ---
    righe = righe_tabella(testo, "0.5B, 120 tasks")
    if righe is None:
        problemi.append("BENCHMARK.md: manca la tabella '0.5B, 120 tasks'")
    else:
        verdetto = carica_verdetti("fase9")
        modelli = [m for m in verdetto["modelli"] if "0.5B" in m]
        if not modelli:
            problemi.append("verdetti/fase9.json: nessun modello 0.5B")
            modelli = []
        for modello in modelli[:1]:
            bracci, domande, n, giuste = conti(verdetto, modello)
            visti = set()
            for riga in righe:
                braccio = braccio_da_riga(riga)
                if braccio is None:
                    if "prefill" in riga or "context" in riga or "ddbb" in riga:
                        problemi.append(f"fase9: riga non riconosciuta: {riga.strip()[:70]}")
                    continue
                visti.add(braccio)
                celle = riga.split("|")[2:-1]
                if len(celle) < 3:
                    problemi.append(f"fase9: riga corta per {braccio}: {riga.strip()[:70]}")
                    continue
                atteso_pct = percentuale(giuste[braccio], n)
                dato_pct = numero(celle[0])
                misure += 1
                if not dato_pct or abs(dato_pct[0] - atteso_pct) > 0.05:
                    problemi.append(
                        f"fase9 {braccio}: accuratezza nel testo {celle[0].strip()!r}, "
                        f"i verdetti dicono {atto(atteso_pct)}")
                dato_risolte = numero(celle[1])
                misure += 1
                if dato_risolte != (giuste[braccio], n):
                    problemi.append(
                        f"fase9 {braccio}: risolte nel testo {celle[1].strip()!r}, "
                        f"i verdetti dicono {giuste[braccio]}/{n}")
                if braccio == "prefill":
                    if "—" not in celle[2] and "-" not in celle[2]:
                        problemi.append("fase9 prefill: la cella delle coppie dovrebbe essere '—'")
                    continue
                va, vb = coppie(domande, bracci, "prefill", braccio)
                dato = numero(celle[2].split(",")[0])
                misure += 1
                if dato != (va, vb):
                    problemi.append(
                        f"fase9 vs {braccio}: coppie nel testo {celle[2].strip()!r}, "
                        f"i verdetti dicono {va} / {vb}")
                p = mcnemar_esatto(va, vb)
                letto = p_leggibile(celle[2])
                misure += 1
                if letto is None:
                    problemi.append(f"fase9 vs {braccio}: la riga non porta una p")
                else:
                    segno, valore = letto
                    if segno == "<":
                        if not p < valore:
                            problemi.append(
                                f"fase9 vs {braccio}: il testo dice p < {valore}, "
                                f"il conto da' {p:.3g}")
                    elif abs(p - valore) > max(1e-5, valore * 0.02):
                        problemi.append(
                            f"fase9 vs {braccio}: il testo dice p = {valore}, "
                            f"il conto da' {p:.3g}")
            mancanti = set(bracci) - visti
            if mancanti:
                problemi.append(f"fase9: bracci senza riga in tabella: {sorted(mancanti)}")

    # --- tabella della fase 8: sola accuratezza, tre modelli ---
    righe = righe_tabella(testo, "phase 8, 48 tasks")
    if righe is None:
        problemi.append("BENCHMARK.md: manca la tabella 'phase 8, 48 tasks'")
    else:
        verdetto = carica_verdetti("fase8")
        colonne = []
        for cella in testo.splitlines()[[i for i, r in enumerate(testo.splitlines())
                                          if r.strip().startswith("| phase 8, 48 tasks")][0]].split("|")[2:-1]:
            colonne.append(cella.strip())
        if len(colonne) != len(verdetto["modelli"]):
            problemi.append(
                f"fase8: il testo ha {len(colonne)} colonne di modello, "
                f"i verdetti {len(verdetto['modelli'])} modelli")
        for riga in righe:
            braccio = braccio_da_riga(riga)
            if braccio is None:
                continue
            celle = riga.split("|")[2:-1]
            for indice, colonna in enumerate(colonne):
                modelli = [m for m in verdetto["modelli"] if colonna in m]
                if len(modelli) != 1:
                    problemi.append(f"fase8: colonna {colonna!r} non identifica un modello")
                    continue
                bracci, domande, n, giuste = conti(verdetto, modelli[0])
                atteso = percentuale(giuste[braccio], n)
                dato = numero(celle[indice])
                misure += 1
                if not dato or abs(dato[0] - atteso) > 0.05:
                    problemi.append(
                        f"fase8 {modelli[0]} {braccio}: testo {celle[indice].strip()!r}, "
                        f"i verdetti dicono {atto(atteso)}")

    # --- il confronto con i lettori classici (baseline.py) ---
    altri, contate = controlla_baseline(testo)
    problemi.extend(altri)
    misure += contate

    # --- e la riga della faccia, che porta lo stesso numero ---
    with open(os.path.join(DESTINAZIONE, "baseline.json"), encoding="utf-8") as f:
        estratto_baseline = json.load(f)
    altri, contate = controlla_readme(estratto_baseline)
    problemi.extend(altri)
    misure += contate

    if misure == 0:
        problemi.append("zero misure: un gate che dice verde su zero misure non e' un gate")

    for problema in problemi:
        print(f"  [X] {problema}")
    if problemi:
        print(f"ROSSO: {len(problemi)} numeri pubblicati non tornano coi verdetti")
        return 1
    print(f"VERDE: {misure} numeri (BENCHMARK.md e README) ricalcolati dai verdetti, 0 divergenze")
    return 0


def atto(valore):
    return f"{valore:.1f}%"


def main(argv):
    # il registro e' italiano e le celle di BENCHMARK portano il meno tipografico:
    # su una console cp1252 la stampa morirebbe proprio sul numero da correggere
    for flusso in (sys.stdout, sys.stderr):
        if hasattr(flusso, "reconfigure"):
            flusso.reconfigure(encoding="utf-8", errors="replace")
    if len(argv) != 2 or argv[1] not in ("estrai", "controlla"):
        print(__doc__)
        print("uso: verdetti.py estrai | controlla")
        return 2
    return estrai() if argv[1] == "estrai" else controlla()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
