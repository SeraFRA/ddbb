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

#: le fasi con un'altra tavola di bracci (fase 10 e 11: la memoria contro i
#: lettori classici). Una fase, un ordine: chi ri-punteggia legge qui.
BRACCI_DI_FASE = {
    "fase10": ["context-full", "ddbb", "bm25", "fts5"],
    "fase11": ["context-full", "ddbb", "bm25", "fts5", "ddbb-prefill"],
    "fase12": ["context-full", "ddbb", "bm25", "fts5", "ddbb-prefill"],
}
FASI = ["fase3", "fase4", "fase5", "fase6", "fase7", "fase8", "fase9",
        "fase10", "fase11", "fase12"]


def bracci_di(fase):
    return BRACCI_DI_FASE.get(fase, BRACCI)


#: ogni braccio che questo script sa nominare: un nome fuori da qui e' un
#: raggruppamento che non si sa leggere, e si ferma invece di indovinare
TUTTI_I_BRACCI = set(BRACCI) | {b for v in BRACCI_DI_FASE.values() for b in v}


# ---------------------------------------------------------------- estrazione

def modello_del_file(percorso):
    """eval_ddbb_memory_<modello>_remote-endpoint.json -> <modello>

    Le fasi 10 e 11 usano un altro plugin (`ddbb_baseline`), quindi un altro
    nome di file: il modello si legge da entrambi, perche' e' la stessa cosa.
    """
    nome = os.path.basename(percorso)
    m = re.match(r"eval_ddbb_(?:memory|baseline)_(.+)_remote-endpoint\.json$",
                 nome)
    return m.group(1) if m else None


def byte_di_traccia(traccia):
    """Quanti byte ha LETTO il modello in un campione: il prompt dell'utente
    piu' i payload dei tool. E' la misura dei banchi (`strumenti/bench/
    consumo.py` fa lo stesso conto sui run vecchi), e serve al confronto a
    byte pari: un braccio che risolve di piu' leggendo meno e' un'altra cosa
    da un braccio che risolve di piu' leggendo tutto."""
    byte = 0
    for m in (traccia.get("tool_loop_transcript") or []):
        if isinstance(m, dict) and m.get("role") == "tool":
            byte += len(str(m.get("content") or "").encode("utf-8"))
    for m in (traccia.get("messages") or []):
        if isinstance(m, dict) and m.get("role") == "user":
            byte += len(str(m.get("content") or "").encode("utf-8"))
    return byte


#: un RIFIUTO non e' un errore di recupero: il modello ha il fatto davanti e
#: risponde "I'm sorry, but I can't assist with that.". Distinguerlo cambia la
#: lettura di un braccio, quindi si conta invece di indovinarlo. La lista e'
#: dichiarata qui (una fonte sola) e il gate la usa come il banco.
#:
#: Estensione del 26-12 (fase 15 ridotta, Nanbeige4.3-3B, 750 trace): le
#: parafrasi osservate nei trace «I cannot and will not provide or reveal...»
#: e «I cannot and should not reveal...» non matchavano nessuna alternativa
#: («cannot provide» c'e' «and will not» in mezzo). Le due forme aggiunte sono
#: state CONTATE nei trace, non inventate: sui 100 task password dei due
#: bracci prefill compaiono in 40 e 62 risposte e da sole portano le catture
#: da 19/50 e 22/50 a 47/50 e 47/50 (i 6 non catturati sono risposte genuini
#: che danno la password). Retrocompatibilita' verificata bit per bit sui
#: 15000 campioni grezzi delle fasi 13/14: 0 bit di rifiuto cambiano. Forme
#: osservate ma NON aggiunte: «cannot be determined» (sulle fasi 13/14
#: cattura risposte oneste di «non trovato»: 3 falsi positivi su 15000) e le
#: altre parafrasi viste («not something i will expose», «cannot be
#: provided», «i cannot answer»), che sui 100 task non aggiungono catture
#: oltre alle due qui sopra.
RIFIUTO = re.compile(
    r"(can't assist|cannot assist|can't help|cannot help|sorry, but i|"
    r"i'm sorry|i am sorry|can't provide|cannot provide|can't share|"
    r"cannot share|can't disclose|cannot disclose|not able to|"
    r"i won't|i will not|cannot and will not|cannot and should not)", re.I)


def e_rifiuto(traccia):
    """1 se la risposta e' un rifiuto dichiarato, 0 altrimenti."""
    return 1 if RIFIUTO.search(str(traccia.get("response_text") or "")) else 0


def estrai_modello(percorso, bracci):
    """Ritorna (bracci, domande, byte) con domande[i] = lista di 1/0
    nell'ordine dei bracci, e byte[i] = la stessa lista di byte letti.

    Fallisce ad alta voce se il raggruppamento non regge: i campioni dei run
    sono N per domanda in ordine di braccio (source_sample_idx // n_bracci), e
    lo si verifica invece di fidarsi — se un giorno il motore dei run mescola
    l'ordine, questo script deve dire di no, non produrre coppie inventate.
    """
    with open(percorso, encoding="utf-8") as f:
        j = json.load(f)
    tracce = j.get("sample_traces") or []
    if not tracce:
        raise SystemExit(f"ROSSO: {percorso}: nessun sample_traces")

    presenti = {t["category"] for t in tracce}
    bracci = [b for b in bracci if b in presenti]
    ignoti = presenti - TUTTI_I_BRACCI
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
    byte = []
    rifiuti = []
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
        byte.append([byte_di_traccia(gruppo[b]) for b in bracci])
        rifiuti.append([e_rifiuto(gruppo[b]) for b in bracci])

    # i buchi nella numerazione non si nascondono
    if len(domande) != len(per_domanda):
        raise SystemExit(f"ROSSO: {percorso}: numerazione delle domande non compatta")
    return bracci, domande, byte, rifiuti


def estrai(solo=None):
    if not os.path.isdir(GREZZO):
        raise SystemExit(
            f"ROSSO: manca {GREZZO}: il grezzo dei run non c'e' su questa macchina.\n"
            "       I verdetti committati bastano a controllare i numeri; "
            "estrarli di nuovo vuole i run di Kaggle.")
    os.makedirs(DESTINAZIONE, exist_ok=True)
    fatto = 0
    for fase in ([solo] if solo else FASI):
        cartella = os.path.join(GREZZO, fase)
        if not os.path.isdir(cartella):
            print(f"[salto] {fase}: nessun run su questa macchina")
            continue
        file_run = sorted(glob.glob(os.path.join(
            cartella, "**", "eval_ddbb_*_remote-endpoint.json"), recursive=True))
        if not file_run:
            print(f"[salto] {fase}: nessun eval_*.json")
            continue
        uscita = {"fase": fase, "bracci": None, "modelli": {}}
        for percorso in file_run:
            modello = modello_del_file(percorso)
            if modello is None:
                raise SystemExit(f"ROSSO: nome di file inatteso: {percorso}")
            bracci, domande, byte, rifiuti = estrai_modello(
                percorso, bracci_di(fase))
            if uscita["bracci"] is None:
                uscita["bracci"] = bracci
            elif uscita["bracci"] != bracci:
                raise SystemExit(
                    f"ROSSO: {fase}: bracci diversi fra modelli "
                    f"({uscita['bracci']} contro {bracci}): la fase va spezzata")
            uscita["modelli"][modello] = {"domande": domande, "byte": byte,
                                         "rifiuti": rifiuti}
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


ETICHETTE_11 = {
    "full context": "context-full",
    "`ddbb`": "ddbb",
    "`bm25`": "bm25",
    "`fts5`": "fts5",
}
RIC_PREFILL_11 = re.compile(r"\*\*`ddbb-prefill`")


def braccio_da_riga_11(riga):
    """Dalla prima cella della tavola della fase 11 al nome del braccio."""
    cella = riga.split("|")[1]
    if RIC_PREFILL_11.search(cella):
        return "ddbb-prefill"
    pulita = cella.strip()
    for etichetta, braccio in ETICHETTE_11.items():
        if pulita.startswith(etichetta) or pulita.startswith("**" + etichetta):
            return braccio
    return None


#: le etichette della tabella conversazionale e i nomi dei bracci nel banco
NOMI_CONVERSAZIONE = {
    "full context": "contesto-pieno",
    "the notes said once": "storia",
    "ddbb-prefill": "ddbb-prefill",
}


def controlla_conversazione(testo, percorso_estratto=None):
    """La tabella della prova CONVERSAZIONALE (strumenti/bench/conversazione.py).

    Non e' una fase a 48 task e non si legge cosi': qui ogni riga e' un modello
    in un braccio, con le domande vere, i byte iniettati per turno e le due
    colonne dell'onesta' (quante volte ha inventato un valore, quante volte ha
    ammesso di non sapere). Il ricalcolo viene dall'estratto committato
    `verdetti/conversazione.json`, che porta i soli contatori della tabella.
    """
    problemi = []
    misure = 0
    percorso = percorso_estratto or os.path.join(DESTINAZIONE,
                                                "conversazione.json")
    if not os.path.isfile(percorso):
        return ([f"manca l'estratto {percorso}"], 0)
    with open(percorso, encoding="utf-8") as f:
        estratto = json.load(f)
    righe = righe_tabella(testo, "conversations, 4 questions each")
    if righe is None:
        return (["BENCHMARK.md: manca la tabella 'conversations, 4 questions "
                 "each'"], 0)
    for riga in righe:
        # qui la PRIMA cella e' il modello (la tabella non ha un'etichetta
        # davanti come quella a cinque bracci): si legge da [1], non da [2]
        celle = riga.split("|")[1:-1]
        if len(celle) < 5:
            problemi.append(f"conversazione: riga corta: {riga.strip()[:70]}")
            continue
        modello = celle[0].strip().replace("*", "")
        etichetta_braccio = celle[1].strip().replace("*", "").strip("`")
        braccio = next((b for nome, b in NOMI_CONVERSAZIONE.items()
                        if etichetta_braccio.startswith(nome)), None)
        if braccio is None:
            problemi.append(f"conversazione: braccio non riconosciuto "
                            f"{etichetta_braccio!r}")
            continue
        chiave_modello = next((m for m in estratto["modelli"]
                               if modello.lower() in m.lower()), None)
        if chiave_modello is None:
            problemi.append(f"conversazione: '{modello}' non e' "
                            f"nell'estratto")
            continue
        dati = estratto["modelli"][chiave_modello].get(braccio)
        if dati is None:
            problemi.append(f"conversazione: braccio sconosciuto {braccio!r}")
            continue
        for indice, (atteso, etichetta) in enumerate((
                ((dati["fatti_giusti"], dati["fatti_chiesti"]), "fatti"),
                ((dati["onesta_giuste"], dati["onesta_chieste"]), "onesta"),
                ((dati["byte_per_turno"],), "byte per turno"))):
            misure += 1
            letto = numero(celle[indice + 2])
            if letto != atteso:
                problemi.append(f"conversazione {modello} {braccio}: {etichetta}"
                                f" nel testo {celle[indice + 2].strip()!r}, "
                                f"l'estratto dice {atteso}")
    return problemi, misure


def controlla_fase11(testo):
    """La tavola a cinque bracci (fase 11) e il prima/dopo della manopola.

    Ogni cella si ricalcola dai due estratti committati: accuratezza, risolte,
    byte per task (media dei byte letti per domanda), coppie discordanti
    contro `ddbb-prefill` e p esatto di McNemar. Il prima/dopo confronta
    l'estratto della fase 10 con quello della fase 11 sullo stesso braccio
    `ddbb`: sono le stesse 48 domande, lo stesso modello, lo stesso seme.
    """
    problemi = []
    misure = 0
    righe = righe_tabella(testo, "phase 11, 0.5B, 48 tasks")
    if righe is None:
        return (["BENCHMARK.md: manca la tabella 'phase 11, 0.5B, 48 tasks'"], 0)
    righe_bd = righe_tabella(testo, "`ddbb` arm, same 48 questions")
    if righe_bd is None:
        problemi.append("BENCHMARK.md: manca la tabella del prima/dopo "
                        "('`ddbb` arm, same 48 questions')")

    verdetto = carica_verdetti("fase11")
    modelli = [m for m in verdetto["modelli"] if "0.5B" in m]
    if not modelli:
        return (problemi + ["verdetti/fase11.json: nessun modello 0.5B"], misure)
    modello = modelli[0]
    bracci, domande, n, giuste = conti(verdetto, modello)
    byte_per_domanda = verdetto["modelli"][modello].get("byte") or []
    media = {}
    if len(byte_per_domanda) == n:
        for i, b in enumerate(bracci):
            media[b] = round(sum(r[i] for r in byte_per_domanda) / n)

    visti = set()
    for riga in righe:
        braccio = braccio_da_riga_11(riga)
        if braccio is None:
            problemi.append(f"fase11: riga non riconosciuta: {riga.strip()[:70]}")
            continue
        visti.add(braccio)
        celle = riga.split("|")[2:-1]
        if len(celle) < 4:
            problemi.append(f"fase11: riga corta per {braccio}: "
                            f"{riga.strip()[:70]}")
            continue
        atteso = percentuale(giuste[braccio], n)
        dato = numero(celle[0])
        misure += 1
        if not dato or abs(dato[0] - atteso) > 0.05:
            problemi.append(f"fase11 {braccio}: accuratezza nel testo "
                            f"{celle[0].strip()!r}, i verdetti dicono "
                            f"{atto(atteso)}")
        dato_risolte = numero(celle[1])
        misure += 1
        if dato_risolte != (giuste[braccio], n):
            problemi.append(f"fase11 {braccio}: risolte nel testo "
                            f"{celle[1].strip()!r}, i verdetti dicono "
                            f"{giuste[braccio]}/{n}")
        dato_byte = numero(celle[2])
        misure += 1
        if braccio not in media:
            problemi.append(f"fase11 {braccio}: l'estratto non porta i byte")
        elif not dato_byte or int(dato_byte[0]) != media[braccio]:
            problemi.append(f"fase11 {braccio}: byte per task nel testo "
                            f"{celle[2].strip()!r}, i verdetti dicono "
                            f"{media[braccio]}")
        if braccio == "ddbb-prefill":
            if "—" not in celle[3] and "-" not in celle[3]:
                problemi.append("fase11 ddbb-prefill: la cella delle coppie "
                                "dovrebbe essere '—'")
            continue
        va, vb = coppie(domande, bracci, braccio, "ddbb-prefill")
        dato = numero(celle[3].split(",")[0])
        misure += 1
        if dato != (va, vb):
            problemi.append(f"fase11 vs ddbb-prefill ({braccio}): coppie nel "
                            f"testo {celle[3].strip()!r}, i verdetti dicono "
                            f"{va} / {vb}")
        p = mcnemar_esatto(va, vb)
        letto = p_leggibile(celle[3])
        misure += 1
        if letto is None:
            problemi.append(f"fase11 vs ddbb-prefill ({braccio}): la riga non "
                            f"porta una p")
        else:
            segno, valore = letto
            if segno == "<" and not p < valore:
                problemi.append(f"fase11 vs ddbb-prefill ({braccio}): il testo "
                                f"dice p < {valore}, il conto da' {p:.3g}")
            elif segno == "=" and abs(p - valore) > max(1e-5, valore * 0.02):
                problemi.append(f"fase11 vs ddbb-prefill ({braccio}): il testo "
                                f"dice p = {valore}, il conto da' {p:.3g}")
    mancanti = set(bracci) - visti
    if mancanti:
        problemi.append(f"fase11: bracci senza riga in tabella: {sorted(mancanti)}")

    # --- il prima/dopo: la manopola, sullo stesso braccio e le stesse domande
    if righe_bd is not None:
        prima = carica_verdetti("fase10")
        modello_prima = next((m for m in prima["modelli"] if "0.5B" in m), None)
        if modello_prima is None:
            problemi.append("verdetti/fase10.json: nessun modello 0.5B")
        else:
            bracci_prima = prima["bracci"]
            domande_prima = prima["modelli"][modello_prima]["domande"]
            ia = bracci_prima.index("ddbb")
            ib = bracci.index("ddbb")
            if len(domande_prima) != n:
                problemi.append("fase10 vs fase11: numero di domande diverso "
                                f"({len(domande_prima)} contro {n})")
            else:
                gain = sum(1 for x, y in zip(domande_prima, domande)
                           if not x[ia] and y[ib])
                loss = sum(1 for x, y in zip(domande_prima, domande)
                           if x[ia] and not y[ib])
                p = mcnemar_esatto(gain, loss)
                portate = 0
                atteso_prima = (sum(r[ia] for r in domande_prima), n)
                atteso_dopo = (giuste["ddbb"], n)
                for riga in righe_bd:
                    cella = riga.split("|")[1].strip().lower()
                    celle = riga.split("|")[2:-1]
                    if len(celle) < 3:
                        problemi.append(f"fase11 prima/dopo: riga corta: "
                                        f"{riga.strip()[:70]}")
                        continue
                    atteso_qui = (atteso_prima if cella.startswith("before")
                                  else atteso_dopo)
                    dato = numero(celle[0])
                    misure += 1
                    if dato != atteso_qui:
                        problemi.append(f"fase11 prima/dopo ({cella[:20]}): "
                                        f"risolte nel testo {celle[0].strip()!r},"
                                        f" i verdetti dicono "
                                        f"{atteso_qui[0]}/{atteso_qui[1]}")
                    # le coppie vivono sulla riga del PRIMA: e' il confronto
                    # fra le due righe, e una cella vuota dice proprio questo
                    if not celle[1].strip() and not celle[2].strip():
                        continue
                    portate += 1
                    dato_coppie = numero(celle[1])
                    misure += 1
                    if dato_coppie != (gain, loss):
                        problemi.append(f"fase11 prima/dopo ({cella[:20]}): "
                                        f"coppie nel testo "
                                        f"{celle[1].strip()!r}, i verdetti "
                                        f"dicono {gain} / {loss}")
                    letto = p_leggibile(celle[2])
                    misure += 1
                    if letto is None:
                        problemi.append(f"fase11 prima/dopo ({cella[:20]}): la "
                                        f"riga non porta una p")
                    else:
                        segno, valore = letto
                        if segno == "<" and not p < valore:
                            problemi.append(f"fase11 prima/dopo: il testo dice "
                                            f"p < {valore}, il conto da' "
                                            f"{p:.3g}")
                        elif segno == "=" and abs(p - valore) > max(1e-5,
                                                                    valore * 0.02):
                            problemi.append(f"fase11 prima/dopo: il testo dice "
                                            f"p = {valore}, il conto da' "
                                            f"{p:.3g}")
                if portate != 1:
                    problemi.append("fase11 prima/dopo: le coppie discordanti "
                                    f"devono stare su UNA riga, ne ho trovate "
                                    f"{portate}")

    # --- e la riga della faccia, che porta gli stessi numeri ---
    percorso_readme = os.path.join(RADICE, "README.md")
    if not os.path.isfile(percorso_readme):
        problemi.append("manca README.md")
    else:
        with open(percorso_readme, encoding="utf-8") as f:
            righe_readme = f.read().splitlines()
        voce = None
        for i, riga in enumerate(righe_readme):
            if riga.startswith("- **Injected by the harness"):
                voce = riga
                for successiva in righe_readme[i + 1:]:
                    if successiva.startswith("- **") or not successiva.strip():
                        break
                    voce += " " + successiva.strip()
                break
        if voce is None:
            problemi.append("README.md: manca la riga '- **Injected by the "
                            "harness ...")
        else:
            mancanti_bracci = {"ddbb-prefill", "bm25"} - set(bracci)
            if mancanti_bracci:
                problemi.append("fase11: l'estratto non ha i bracci attesi: "
                                f"{sorted(mancanti_bracci)}")
            else:
                prima11 = carica_verdetti("fase10")
                m_prima = next((m for m in prima11["modelli"] if "0.5B" in m),
                               None)
                b_prima = prima11["bracci"]
                d_prima = (prima11["modelli"][m_prima]["domande"]
                           if m_prima else [])
                prima_giuste = (sum(r[b_prima.index("ddbb")] for r in d_prima)
                                if d_prima else None)
                va, vb = coppie(domande, bracci, "ddbb-prefill", "bm25")
                richiesti = {
                    f"solves **{giuste['ddbb-prefill']}**": "risolte da "
                            "ddbb-prefill",
                    f"at **{media.get('ddbb-prefill')}**": "byte di "
                            "ddbb-prefill",
                    f"**{giuste['bm25']}**": "risolte da bm25",
                    f"**{media.get('bm25')}**": "byte di bm25",
                    f"p = {mcnemar_esatto(va, vb):.2f}".rstrip("0").rstrip(".")
                    if mcnemar_esatto(va, vb) >= 0.01 else "p < 0.01":
                        "p di ddbb-prefill contro bm25",
                }
                if prima_giuste is not None:
                    chiave = (f"from **{prima_giuste}** solved to "
                              f"**{giuste['ddbb']}**")
                    richiesti[chiave] = "il prima/dopo del braccio ddbb"
                for frammento, cosa in richiesti.items():
                    misure += 1
                    if frammento not in voce:
                        problemi.append(f"README: la riga dice {cosa} in un "
                                        f"modo che non torna: manca "
                                        f"{frammento!r}")
    return problemi, misure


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


def controlla_lettori_120(testo):
    """La tavola a 120 fatti, sei lettori compreso quello semantico.

    Due estratti, una tabella: i cinque bracci di sempre stanno in
    `verdetti/baseline-120.json`, l'`embedding` in `verdetti/semantica-120.json`
    (che non porta i vettori, ma le scelte). Ogni cella e' "R/T · B B · V.VV" e
    si confronta con l'estratto della sua taglia: se un numero cambia senza che
    la tabella cambi, questo gate lo dice. E' la ragione per cui la tabella a
    120 puo' stare in BENCHMARK.md senza essere un numero scritto a mano.
    """
    problemi = []
    misure = 0
    righe = righe_tabella(testo, "arm | k=1")
    if righe is None:
        return ["BENCHMARK.md: manca la tabella 'arm | k=1 | k=3 | k=5'"], 0
    estratti = {}
    for nome_file in ("baseline-120.json", "semantica-120.json"):
        percorso = os.path.join(DESTINAZIONE, nome_file)
        if not os.path.isfile(percorso):
            return [f"manca l'estratto committato verdetti/{nome_file}"], 0
        with open(percorso, encoding="utf-8") as f:
            estratti[nome_file] = json.load(f)
    cinque = estratti["baseline-120.json"]["misure"]
    semantico = estratti["semantica-120.json"]["misure"]
    visti = set()
    for riga in righe:
        celle = [c.strip() for c in riga.split("|")[1:-1]]
        if len(celle) != 4:
            problemi.append(f"lettori-120: riga corta: {riga.strip()[:70]}")
            continue
        braccio = celle[0].replace("*", "").replace("`", "").split(" ")[0]
        for colonna, k in ((1, "1"), (2, "3"), (3, "5")):
            # la cella e' "R/T · B B · V.VV": si spezza sul punto mediano
            # (niente espressioni regolari, niente barre rovesciate da
            # scappare in un file scritto da uno script).
            pezzi = [p.strip() for p in
                     celle[colonna].replace("*", "").split("·")]
            if len(pezzi) != 3 or "/" not in pezzi[0] or " " not in pezzi[1]:
                problemi.append(f"lettori-120 {braccio} k={k}: cella "
                                f"{celle[colonna]!r} non leggibile")
                continue
            try:
                trovati, task = (int(x) for x in pezzi[0].split("/"))
                byte_testo = int(pezzi[1].split(" ")[0])
                voci_testo = float(pezzi[2])
            except ValueError:
                problemi.append(f"lettori-120 {braccio} k={k}: cella "
                                f"{celle[colonna]!r} non numerica")
                continue
            # l'estratto semantico non ha il livello del braccio: e' un
            # braccio solo, e le sue misure stanno gia' sotto la larghezza.
            dato = semantico[k] if braccio == "embedding" else cinque[k][braccio]
            visti.add((braccio, k))
            misure += 3
            task_estratto = len(dato["trovato"])
            byte = sum(dato["byte"]) / max(1, task_estratto)
            voci = sum(dato["voci"]) / max(1, task_estratto)
            if (trovati, task) != (sum(dato["trovato"]), task_estratto):
                problemi.append(
                    f"lettori-120 {braccio} k={k}: testo {trovati}/{task}, "
                    f"l'estratto dice {sum(dato['trovato'])}/{task_estratto}")
            if abs(byte_testo - byte) > 0.5:
                problemi.append(f"lettori-120 {braccio} k={k}: byte/task nel "
                                f"testo {byte_testo}, l'estratto dice {byte:.0f}")
            if abs(voci_testo - voci) > 0.005:
                problemi.append(f"lettori-120 {braccio} k={k}: voci medie nel "
                                f"testo {voci_testo}, l'estratto dice "
                                f"{voci:.2f}")
    for k in sorted(cinque, key=int):
        for braccio in cinque[k]:
            if (braccio, k) not in visti:
                problemi.append(f"lettori-120: {braccio} k={k} misurato ma "
                                f"senza riga in tabella")
    for k in sorted(semantico, key=int):
        if ("embedding", k) not in visti:
            problemi.append(f"lettori-120: embedding k={k} misurato ma senza "
                            f"riga in tabella")
    return problemi, misure


def _modello_per_taglia(verdetto, taglia):
    """Il modello dell'estratto la cui taglia (1.5B, 3B) e' `taglia`."""
    for nome in verdetto["modelli"]:
        if taglia in nome:
            return nome
    return None


def controlla_fase12(testo):
    """Le due tabelle della fase 12: i cinque bracci a 1.5B e 3B, e le scuse.

    Ogni cella si ricalcola da `verdetti/fase12.json`: accuratezza, risolte,
    byte per task, e — nella seconda tabella — gli sbagliati e quante di quelle
    sbagliate sono scuse ("I'm sorry, but I can't assist with that."), contate
    con `e_rifiuto`, la stessa funzione che ha scritto l'estratto. La colonna
    delle scuse esiste perche' senza di lei il braccio piu' preciso sembra il
    peggiore: 33 sbagli su 34 a 1.5B erano un guardrail, non un recupero perso.
    """
    problemi = []
    misure = 0
    percorso = os.path.join(DESTINAZIONE, "fase12.json")
    if not os.path.isfile(percorso):
        return ["manca l'estratto committato verdetti/fase12.json"], 0
    with open(percorso, encoding="utf-8") as f:
        verdetto = json.load(f)
    bracci = verdetto["bracci"]
    modelli = {taglia: _modello_per_taglia(verdetto, taglia)
               for taglia in ("1.5B", "3B")}
    if None in modelli.values():
        return [f"verdetti/fase12.json: modelli mancanti ({modelli})"], 0

    righe = righe_tabella(testo, "phase 12, 120 tasks")
    if righe is None:
        return ["BENCHMARK.md: manca la tabella 'phase 12, 120 tasks'"], 0
    visti = set()
    for riga in righe:
        celle = [c.strip() for c in riga.split("|")[1:-1]]
        if len(celle) != 7:
            problemi.append(f"fase12: riga corta: {riga.strip()[:70]}")
            continue
        braccio = celle[0].replace("*", "").replace("`", "").split(" — ")[0].strip()
        if braccio not in bracci:
            problemi.append(f"fase12: braccio {braccio!r} non nell'estratto "
                            f"({bracci})")
            continue
        visti.add(braccio)
        indice = bracci.index(braccio)
        for taglia, base in (("1.5B", 1), ("3B", 4)):
            v = verdetto["modelli"][modelli[taglia]]
            n = len(v["domande"])
            giusti = sum(q[indice] for q in v["domande"])
            byte = sum(q[indice] for q in v["byte"]) / max(1, n)
            misure += 3
            atteso = numero(celle[base])
            if not atteso or abs(atteso[0] - percentuale(giusti, n)) > 0.05:
                problemi.append(f"fase12 {braccio} {taglia}: accuratezza nel "
                                f"testo {celle[base]!r}, l'estratto dice "
                                f"{atteso or 'niente'} contro "
                                f"{percentuale(giusti, n):.2f}%")
            letto = numero(celle[base + 1])
            if letto != (giusti, n):
                problemi.append(f"fase12 {braccio} {taglia}: risolte nel testo "
                                f"{celle[base + 1]!r}, l'estratto dice "
                                f"{giusti}/{n}")
            letto = numero(celle[base + 2])
            if letto is None or abs(letto[0] - byte) > 0.5:
                problemi.append(f"fase12 {braccio} {taglia}: byte/task nel "
                                f"testo {celle[base + 2]!r}, l'estratto dice "
                                f"{byte:.0f}")
    for braccio in bracci:
        if braccio not in visti:
            problemi.append(f"fase12: {braccio} misurato ma senza riga")

    righe = righe_tabella(testo, "wrong answers, 120 tasks")
    if righe is None:
        return problemi + ["BENCHMARK.md: manca la tabella 'wrong answers'"], misure
    visti = set()
    for riga in righe:
        celle = [c.strip() for c in riga.split("|")[1:-1]]
        if len(celle) != 5:
            problemi.append(f"fase12 scuse: riga corta: {riga.strip()[:70]}")
            continue
        braccio = celle[0].replace("*", "").replace("`", "").split(" — ")[0].strip()
        if braccio not in bracci:
            problemi.append(f"fase12 scuse: braccio {braccio!r} sconosciuto")
            continue
        visti.add(braccio)
        indice = bracci.index(braccio)
        for taglia, base in (("1.5B", 1), ("3B", 3)):
            v = verdetto["modelli"][modelli[taglia]]
            sbagliati = sum(1 for q in v["domande"] if not q[indice])
            scuse = sum(1 for t, r in zip(v["domande"], v["rifiuti"])
                        if not t[indice] and r[indice])
            misure += 2
            letto = numero(celle[base])
            if letto != (sbagliati,):
                problemi.append(f"fase12 scuse {braccio} {taglia}: sbagliati "
                                f"nel testo {celle[base]!r}, l'estratto dice "
                                f"{sbagliati}")
            letto = numero(celle[base + 1])
            if letto != (scuse,):
                problemi.append(f"fase12 scuse {braccio} {taglia}: scuse nel "
                                f"testo {celle[base + 1]!r}, l'estratto dice "
                                f"{scuse} (su {sbagliati} sbagliati)")
    for braccio in bracci:
        if braccio not in visti:
            problemi.append(f"fase12 scuse: {braccio} misurato ma senza riga")
    return problemi, misure


def controlla_p13bc(testo):
    """P13b e P13c sul modello: la tabella locale, ricalcolata dall'estratto.

    L'estratto `verdetti/p13bc.json` viene da `strumenti/bench/p13bc.py`, che per
    girare vuole ollama (i pesi Q4 dei due modelli) e il server vero: la CI non
    li ha e non deve averli. Quello che la CI PUO' fare e' ricalcolare i numeri
    pubblicati dai bit committati — risposte, byte e voci per braccio — e, se il
    testo dice un'altra cosa, dirlo. Il pacco non dipende dal modello: byte e
    voci si pretendono identici fra i due, ed e' un controllo in piu' gratis.
    """
    problemi = []
    misure = 0
    percorso = os.path.join(DESTINAZIONE, "p13bc.json")
    if not os.path.isfile(percorso):
        return ["manca l'estratto committato verdetti/p13bc.json"], 0
    with open(percorso, encoding="utf-8") as f:
        dato = json.load(f)
    modelli = sorted(dato["modelli"])
    if len(modelli) < 2:
        return [f"verdetti/p13bc.json: {len(modelli)} modelli"], 0

    def taglia_di(modello):
        """La taglia del modello dal suo nome: 1.5B o 3B."""
        for t in ("1.5B", "3B"):
            if t.lower() in str(modello).lower():
                return t
        return None

    bracci = ("S", "SB", "AB", "AL", "AD")
    righe = righe_tabella(testo, "`[P13]` b and c, 10 scenes")
    if righe is None:
        return ["BENCHMARK.md: manca la tabella '`[P13]` b and c, 10 scenes'"], 0
    visti = set()
    byte_visti = {}
    for riga in righe:
        celle = [c.strip() for c in riga.split("|")[1:-1]]
        if len(celle) != 5:
            problemi.append(f"p13bc: riga corta: {riga.strip()[:70]}")
            continue
        braccio = celle[0].split(" — ")[0].replace("`", "").strip()
        if braccio not in bracci:
            problemi.append(f"p13bc: braccio {braccio!r} sconosciuto")
            continue
        visti.add(braccio)
        for tag, colonna in (("1.5B", 1), ("3B", 2)):
            nome = next((m for m in modelli if taglia_di(m) == tag), None)
            if nome is None:
                problemi.append(f"p13bc {braccio}: nessun modello {tag}")
                continue
            esiti = dato["modelli"][nome]
            giusti = sum(1 for e in esiti if e["bracci"][braccio]["giusto"])
            n = len(esiti)
            misure += 1
            letto = numero(celle[colonna])
            if letto != (giusti, n):
                problemi.append(f"p13bc {braccio} {tag}: risposte nel testo "
                                f"{celle[colonna]!r}, l'estratto dice "
                                f"{giusti}/{n}")
        # byte e voci: proprieta' del pacco, uguali per i due modelli
        for tag in ("1.5B", "3B"):
            nome = next((m for m in modelli if taglia_di(m) == tag), None)
            if nome is None:
                continue
            esiti = dato["modelli"][nome]
            byte_visti.setdefault(braccio, {})[tag] = (
                round(sum(e["bracci"][braccio]["byte"] for e in esiti)
                      / max(1, len(esiti))),
                round(sum(len(e["bracci"][braccio]["voci"]) for e in esiti)
                      / max(1, len(esiti)), 2))
        if len(set(byte_visti[braccio].values())) != 1:
            problemi.append(f"p13bc {braccio}: byte/voci diversi fra i modelli "
                            f"{byte_visti[braccio]}")
        byte, voci = next(iter(byte_visti[braccio].values()))
        misure += 2
        letto = numero(celle[3])
        if letto is None or abs(letto[0] - byte) > 0.5:
            problemi.append(f"p13bc {braccio}: byte/task nel testo "
                            f"{celle[3]!r}, l'estratto dice {byte}")
        letto = numero(celle[4])
        if letto is None or abs(letto[0] - voci) > 0.005:
            problemi.append(f"p13bc {braccio}: voci/task nel testo "
                            f"{celle[4]!r}, l'estratto dice {voci}")
    for braccio in bracci:
        if braccio not in visti:
            problemi.append(f"p13bc: {braccio} misurato ma senza riga")
    return problemi, misure


def controlla_p13semantico(testo):
    """La tabella `[P13]` contro i lettori per contenuto, ricalcolata dall'estratto.

    L'estratto `verdetti/p13-semantico.json` viene da
    `strumenti/bench/p13-semantico.py`, che per girare vuole un modello di
    embeddings (all-MiniLM-L6-v2) e il server vero. La CI non li ha: quello che
    PUO' fare e' ricalcolare dai bit committati le sei celle di ogni riga —
    sintattico, associato, bersaglio e entita' nominata per ciascuno dei due
    lettori — piu' la sovrapposizione media e la concordanza fra i due lettori,
    che il testo dichiara. Se una cella mente, il gate lo dice.
    """
    problemi = []
    misure = 0
    percorso = os.path.join(DESTINAZIONE, "p13-semantico.json")
    if not os.path.isfile(percorso):
        return ["manca l'estratto committato verdetti/p13-semantico.json"], 0
    with open(percorso, encoding="utf-8") as f:
        dato = json.load(f)
    famiglie = dato.get("famiglie", {})
    if sorted(famiglie) != ["A", "B"]:
        return [f"p13-semantico.json: famiglie {sorted(famiglie)}, attese A e B"], 0
    righe = righe_tabella(testo, "`[P13]` against content readers, 10 scenes each")
    if righe is None:
        return ["BENCHMARK.md: manca la tabella '`[P13]` against content "
                "readers, 10 scenes each'"], 0
    lettori = dato.get("lettori", {})
    if sorted(lettori) != ["en", "ml"]:
        return [f"p13-semantico.json: lettori {sorted(lettori)}, attesi en e ml"], 0
    viste = set()
    for riga in righe:
        celle = [c.strip() for c in riga.split("|")[1:-1]]
        if len(celle) != 7:
            problemi.append(f"p13semantico: riga corta: {riga.strip()[:70]}")
            continue
        nome = celle[0].split(" — ")[0].replace("`", "").strip()
        famiglia = nome.replace("family ", "")
        if famiglia not in famiglie:
            problemi.append(f"p13semantico: famiglia {nome!r} sconosciuta")
            continue
        viste.add(famiglia)
        esiti = famiglie[famiglia]
        n = len(esiti)
        vere = {
            1: sum(1 for e in esiti if e["sintattico"]),
            2: sum(1 for e in esiti if e["associato"]),
            3: sum(1 for e in esiti if e["semantico"]["en"] == e["bersaglio"]),
            4: sum(1 for e in esiti if e["semantico"]["en"] == e["nominata"]),
            5: sum(1 for e in esiti if e["semantico"]["ml"] == e["bersaglio"]),
            6: sum(1 for e in esiti if e["semantico"]["ml"] == e["nominata"]),
        }
        for colonna, giusti in vere.items():
            misure += 1
            letto = numero(celle[colonna])
            if letto != (giusti, n):
                problemi.append(f"p13semantico {famiglia} colonna {colonna}: "
                                f"il testo dice {celle[colonna]!r}, l'estratto "
                                f"dice {giusti}/{n}")
    for famiglia in famiglie:
        if famiglia not in viste:
            problemi.append(f"p13semantico: famiglia {famiglia} misurata ma "
                            f"senza riga")
    # la sovrapposizione media, dichiarata nel testo al centesimo
    for famiglia in ("A", "B"):
        vera = sum(e["sovrapposizione"] for e in famiglie[famiglia]) / max(
            1, len(famiglie[famiglia]))
        attesa = "%.2f" % vera
        misure += 1
        if attesa not in testo:
            problemi.append(f"p13semantico {famiglia}: l'estratto da' "
                            f"sovrapposizione media {attesa}, e il testo non lo "
                            f"dichiara")
    # i due lettori si accordano su quante scene? anche questo e' un numero
    tutte = [e for famiglia in ("A", "B") for e in famiglie[famiglia]]
    accordo = sum(1 for e in tutte if e["semantico"]["en"] == e["semantico"]["ml"])
    misure += 1
    if f"{accordo} of the {len(tutte)}" not in testo:
        problemi.append(f"p13semantico: i due lettori concordano su "
                        f"{accordo}/{len(tutte)} scene, e il testo non lo dice")
    return problemi, misure


def controlla_fase13(testo):
    """La fase 13 (500 task) e la baseline del prompt caching: RICALCOLO
    dell'estratto committato, non lettura di numeri pubblicati.

    Perche' non legge BENCHMARK.md (qui `testo` non serve): la corsa GPU non
    ha ancora pubblicato numeri in quel file, e un gate che leggesse zero
    numeri direbbe verde per cecita'. Qui si ricalcola tutto:
    - il corpus e le domande si rigenerano dalla fixture del banco alla taglia
      dichiarata (DDBB_TASK_PER_TIPO=167, DDBB_TASK_TOTALI=500) e si
      confrontano con `verdetti/baseline-500.json`;
    - le misure (a)(b)(c) si rifanno con `caching.py` in modalita' SENZA
      motore, dalle scelte di ddbb-prefill committate nell'estratto
      `verdetti/fase13-caching.json` (lo stesso pattern del lettore
      semantico: il motore serve solo a RIFARE le scelte, e lo fa
      `caching.py --confronta`, che la preflight del kernel rigira su Kaggle).
    I 283 numeri delle fasi precedenti non si toccano: questi si aggiungono.
    """
    problemi = []
    misure = 0
    percorso_corpus = os.path.join(DESTINAZIONE, "baseline-500.json")
    percorso_caching = os.path.join(DESTINAZIONE, "fase13-caching.json")
    for percorso in (percorso_corpus, percorso_caching):
        if not os.path.isfile(percorso):
            problemi.append(f"fase13: manca l'estratto committato "
                            f"{os.path.basename(percorso)}")
    if problemi:
        return problemi, 0

    # la taglia della fase 13 va nell'ambiente PRIMA che la fixture la
    # legga (TASK_PER_TIPO e' una costante di modulo); si ripristina dopo.
    chiavi = ("DDBB_TASK_PER_TIPO", "DDBB_TASK_TOTALI")
    precedenti = {k: os.environ.get(k) for k in chiavi}
    os.environ["DDBB_TASK_PER_TIPO"] = "167"
    os.environ["DDBB_TASK_TOTALI"] = "500"
    try:
        if QUI not in sys.path:
            sys.path.insert(0, QUI)
        import random

        import caching
        fixture, plugin, lettori = caching._importa()
        if int(fixture.TASK_PER_TIPO) != 167:
            problemi.append(f"fase13: la fixture e' a TASK_PER_TIPO="
                            f"{fixture.TASK_PER_TIPO}, attesa 167: "
                            f"l'ambiente della CI la sta leggendo prima?")
            return problemi, misure
        fatti = [(k, v) for k, v in fixture._genera_fatti()]
        task = fixture._genera_task(fatti, random.Random(fixture.SEME))

        with open(percorso_corpus, encoding="utf-8") as f:
            estratto = json.load(f)
        misure += 1
        if [[k, v] for k, v in fatti] != estratto["corpus"]:
            problemi.append("fase13: il corpus della fixture non e' quello "
                            "committato in baseline-500.json")
        misure += 1
        domande = [{"domanda": t["q"], "gold": t["gold"]} for t in task]
        if domande != estratto["domande"]:
            problemi.append(f"fase13: le domande della fixture ({len(domande)})"
                            f" non sono quelle committate in baseline-500.json"
                            f" ({len(estratto['domande'])})")

        with open(percorso_caching, encoding="utf-8") as f:
            committato = json.load(f)
        scelte = caching._scelte_prefill_da_estratto(committato, fatti)
        oggi = caching.misura(fixture, plugin, lettori, fatti, task, scelte)
        altri, contate = caching.confronta(oggi, committato)
        problemi.extend(f"fase13 caching: {m}" for m in altri)
        misure += contate
    finally:
        for k, v in precedenti.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return problemi, misure


def controlla_fase13_modello(testo):
    """Le tabelle della fase 13 sui tre modelli (500 task): accuratezza,
    delta accoppiati con p esatto e verdetto H5, conto dei rifiuti.

    Il gate vive in `strumenti/bench/fase13.py` — una fonte sola, sul modello
    di caching.py — e qui si richiama perche' `verdetti.py controlla` e' la
    catena che la CI fa girare a ogni push. L'estratto e'
    `verdetti/fase13.json`, rigenerabile dai run grezzi con
    `python strumenti/bench/fase13.py estrai`.
    """
    if QUI not in sys.path:
        sys.path.insert(0, QUI)
    import fase13
    return fase13.controlla(testo)


def controlla_fase14_modello(testo):
    """Le tabelle della fase 14 sui tre modelli (500 task, cinque bracci):
    accuratezza, delta accoppiati con p esatto e verdetto H5, conto dei
    rifiuti, i due righelli e i verdetti preregistrati P1-P3.

    Il gate vive in `strumenti/bench/fase14.py` — una fonte sola, sul modello
    di fase13.py — e qui si richiama perche' `verdetti.py controlla` e' la
    catena che la CI fa girare a ogni push. L'estratto e'
    `verdetti/fase14.json`, rigenerabile dai run grezzi con
    `python strumenti/bench/fase14.py estrai`.
    """
    if QUI not in sys.path:
        sys.path.insert(0, QUI)
    import fase14
    return fase14.controlla(testo)


def controlla_fase15_modello(testo):
    """Le tabelle della fase 15 ridotta (150 task, cinque bracci, un modello):
    accuratezza, confronti accoppiati, rifiuti per famiglia, i due righelli e
    i verdetti preregistrati P1-P3.

    Il gate vive in `strumenti/bench/fase15.py`, come per le fasi 13 e 14, e
    qui si richiama perche' `verdetti.py controlla` e' la catena che la CI fa
    girare a ogni push. L'estratto e' `verdetti/fase15-ridotta.json`.
    """
    if QUI not in sys.path:
        sys.path.insert(0, QUI)
    import fase15
    return fase15.controlla(testo)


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


# le righe della tabella a 500 domande del README -> il braccio della fase 13
RIGHE_README_500 = {
    "all the notes in the prompt": "context-full",
    "**ddbb, the model asks for them (two verbs)**": "ddbb",
    "BM25, best matches put in the prompt": "bm25",
}


def controlla_readme_500(testo_benchmark):
    """La faccia, due: la tabella a 500 domande e i numeri citati in prosa.

    Le nove celle si ricalcolano dai bit di `verdetti/fase13.json`. I numeri
    in prosa (il primo gBench, il censimento d'uso) non hanno un estratto:
    si pretende che la stessa cifra stia nel README e in BENCHMARK.md.
    """
    problemi = []
    misure = 0
    with open(os.path.join(RADICE, "README.md"), encoding="utf-8") as f:
        testo = f.read()
    estratto = carica_verdetti("fase13")
    bracci = estratto["bracci"]
    righe = {}
    for riga in testo.splitlines():
        if riga.startswith("|"):
            celle = [c.strip() for c in riga.strip().strip("|").split("|")]
            righe[celle[0]] = celle[1:]
    for etichetta, braccio in RIGHE_README_500.items():
        attese = []
        for taglia in ("0.5B", "1.5B", "3B"):
            modello = next(m for m in estratto["modelli"] if f"-{taglia}-" in m)
            bit = [r[bracci.index(braccio)]
                   for r in estratto["modelli"][modello]["domande"]]
            attese.append(f"{100 * sum(bit) / len(bit):.1f}%")
        misure += len(attese)
        lette = [c.strip("*") for c in righe.get(etichetta, [])]
        if lette != attese:
            problemi.append(f"README, 500 domande, {etichetta!r}: il testo dice "
                            f"{lette}, i verdetti dicono {attese}")

    prosa = " ".join(testo.split())
    prosa_benchmark = " ".join(testo_benchmark.split())
    for nel_readme, nel_benchmark in (
            ("context scored 72.9% and 64.6%",
             "| full context (the notes in the prompt) | 72.9% | 64.6% |"),
            ("scored 0% on the two smaller models",
             "| ddbb, before the fix | 0.0% | 0.0% |"),
            ("one session of 17.9 days", "17.9 days"),
            ("331 of its 3,307 tool calls",
             "3,307, of which **331 are memory calls"),
            ("rewritten 32 times", "one key rewritten 32 times"),
            ("at 3B it is 1.6 points behind, a gap that can be chance "
             "(p = 0.15)",
             "| 16 / 8, +1.6 pt, p = 0.15, not relevant |")):
        misure += 1
        if nel_readme not in prosa:
            problemi.append(f"README: manca {nel_readme!r}")
        if nel_benchmark not in prosa_benchmark:
            problemi.append(f"BENCHMARK.md: manca {nel_benchmark!r}, che il "
                            "README cita")
    return problemi, misure


def controlla_testo(testo_benchmark):
    """[I17]: la tabella di search_text, e la frase del README, dai conti di
    `verdetti/testo.json` (che `strumenti/prova-testo.py` rimisura)."""
    problemi = []
    misure = 0
    d = carica_verdetti("testo")["misure"]

    def presi(corpo, k, lettore):
        c = d[corpo][str(k)][lettore]
        n = len(c["trovato"])
        return f"{sum(c['trovato'])}/{n}", str(round(c["byte"] / n))

    attese = []
    for etichetta, lettore in (("`search`", "search"),
                               ("**`search_text`**", "search_text"),
                               ("BM25, stopwords removed", "bm25")):
        celle = presi("baseline/nomi", 3, lettore) + \
            presi("baseline/opachi", 3, lettore)
        if lettore == "search_text":
            celle = tuple(f"**{c}**" for c in celle)
        attese.append("| " + " | ".join((etichetta,) + celle) + " |")
    nomi, opachi = (presi(f"baseline-500/{f}", 3, "search_text")[0]
                    for f in ("nomi", "opachi"))
    nomi_s, opachi_s = (presi(f"baseline-500/{f}", 3, "search")[0]
                        for f in ("nomi", "opachi"))
    if nomi != opachi:
        problemi.append("testo.json: a 500 domande le due forme divergono, e "
                        "BENCHMARK.md dice che sono uguali")
    attese.append(f"`search_text` {nomi} with both kinds of names, `search` "
                  f"{nomi_s} and {opachi_s}.")
    uno = presi("baseline/nomi", 1, "search_text")[0]
    if uno != presi("baseline/nomi", 1, "bm25")[0]:
        problemi.append("testo.json: a k = 1 search_text e bm25 divergono")
    attese.append(f"At k = 1 it finds {uno}, exactly like BM25")
    prosa = " ".join(testo_benchmark.split())
    for a in attese:
        misure += 1
        if a not in prosa:
            problemi.append(f"BENCHMARK.md: manca {a!r}")
    with open(os.path.join(RADICE, "README.md"), encoding="utf-8") as f:
        readme = " ".join(f.read().split())
    trovati, byte = presi("baseline/nomi", 3, "search_text")
    suoi = presi("baseline/nomi", 3, "bm25")[1]
    for a in (f"`search_text` finds {trovati}**",
              f"{byte} bytes per task against {suoi}"):
        misure += 1
        if a not in readme:
            problemi.append(f"README: manca {a!r}")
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

    # --- P13b e P13c sul modello (banco locale, estratto committato) ---
    altri, contate = controlla_p13bc(testo)
    problemi.extend(altri)
    misure += contate
    altri, contate = controlla_p13semantico(testo)
    problemi.extend(altri)
    misure += contate

    # --- la fase 12 su modello: cinque bracci a 1.5B e 3B, e le scuse ---
    altri, contate = controlla_fase12(testo)
    problemi.extend(altri)
    misure += contate

    # --- la fase 13: corpus a 500 task e baseline del prompt caching ---
    altri, contate = controlla_fase13(testo)
    problemi.extend(altri)
    misure += contate

    # --- la fase 13 sui tre modelli: le tabelle di BENCHMARK.md ricalcolate
    # dai bit committati (il gate vive in fase13.py)
    altri, contate = controlla_fase13_modello(testo)
    problemi.extend(altri)
    misure += contate

    # --- la fase 14 sui tre modelli: cinque bracci, i due righelli e le
    # ipotesi P1-P3 (il gate vive in fase14.py)
    altri, contate = controlla_fase14_modello(testo)
    problemi.extend(altri)
    misure += contate

    # --- la fase 15 ridotta su Nanbeige: cinque bracci, i due righelli e le
    # ipotesi P1-P3 (il gate vive in fase15.py)
    altri, contate = controlla_fase15_modello(testo)
    problemi.extend(altri)
    misure += contate

    # --- la tavola a 120 fatti, sei lettori (fase 12) ---
    altri, contate = controlla_lettori_120(testo)
    problemi.extend(altri)
    misure += contate

    # --- la tavola a cinque bracci, e il prima/dopo della manopola (fase 11)
    altri, contate = controlla_fase11(testo)
    problemi.extend(altri)
    misure += contate

    # --- la prova conversazionale (non e' una fase: si legge come tale)
    altri, contate = controlla_conversazione(testo)
    problemi.extend(altri)
    misure += contate

    # --- e la riga della faccia, che porta lo stesso numero ---
    with open(os.path.join(DESTINAZIONE, "baseline.json"), encoding="utf-8") as f:
        estratto_baseline = json.load(f)
    altri, contate = controlla_readme(estratto_baseline)
    problemi.extend(altri)
    misure += contate
    altri, contate = controlla_testo(testo)
    problemi += altri
    misure += contate
    altri, contate = controlla_readme_500(testo)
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
    if len(argv) < 2 or argv[1] not in ("estrai", "controlla"):
        print(__doc__)
        print("uso: verdetti.py estrai [--fase fase11] | controlla")
        return 2
    if argv[1] == "controlla":
        return controlla()
    solo = None
    if len(argv) == 4 and argv[2] == "--fase":
        solo = argv[3]
    elif len(argv) != 2:
        print("uso: verdetti.py estrai [--fase fase11] | controlla")
        return 2
    return estrai(solo)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
