# -*- coding: utf-8 -*-
"""semantico_hiddenstates — spike 2: gli hidden states dello STESSO LM causale come lettore.

PERCHE' ESISTE. Lo spike 1 (banco/semantico_hnsw.py) ha misurato un modello di
embedding DEDICATO (intfloat/multilingual-e5-small) contro il pacco [P12]/[P13]:
recall gold 0/20 a k=1 (pari al sintattico pubblicato 0/20), 12/20 a k=3,
top-1 sempre sull'entita' nominata (20/20). L'idea dell'umano per lo spike 2:
il «lettore» semantico non e' un modello di embedding esterno ma gli HIDDEN
STATES dello STESSO LM causale che risponderebbe. Stessa fixture, stessa
metrica (recall del pacco, `bersaglio_nel_pacco`), stesso corpus dello spike 1,
testi byte-identici: l'unica variabile e' il lettore.

COSA MISURA (dettagli e soglie in banco/semantico-hnsw-DESIGN.md, sezione
«SPIKE 2 PREREGISTRATO», scritta e committata PRIMA della corsa):
  6 varianti di pooling (last-token / mean / echo x2; layer ultimo e layer
  medio 12), coseno esatto, recall del gold a k=1 e k=3 per famiglia (A e B
  separati), top-1 sulla chiave nominata (la metrica che allo spike 1 ha dato
  20/20); gate numerati H0-H6 con EXIT != 0; mutanti fuori albero dichiarati
  (M1 vettori azzerati -> H4a, M2 pooling sbagliato -> H4b).

LIMITI (in testa, non scoperti dopo):
- NESSUNA generazione: il LM non risponde alle domande, si leggono solo gli
  hidden states (output_hidden_states=True). Accuracy a valle con LLM: non
  misurata.
- Un solo LM causale (Qwen/Qwen2.5-0.5B, fp32, CPU): il risultato non si
  generalizza a «gli hidden states dei LM».
- Un solo layer intermedio (indice 12); testi con i prefissi e5 per controllo
  (non e' il prompt ottimale per un LM causale: dichiarato nel DESIGN §1).
- I bracci sintattico [P12] e associato [P13] NON sono rieseguiti: i loro
  numeri sono letti dagli estratti committati, non riverificati sul filo.
- HNSW su hidden states: opzionale, solo variante primaria, SENZA soglia
  (DESIGN spike 2 §3); se hnswlib manca si dichiara saltato.
- Le dipendenze (torch, transformers, numpy, hnswlib) si importano DOVE
  SERVONO, come in semantico_hnsw.py: la CI del repo non le ha e il prodotto
  non le deve mai vedere.

Uso:
    python banco/semantico_hiddenstates.py [--modello REPO_ID] [--k 1,3]
        [--estrai PERCORSO] [--pubblicato PERCORSO] [--spike1 PERCORSO]
        [--hnsw 0|1]

I mutanti fuori albero (DESIGN spike 2 §6) copiano questo file e assoc.py in
/c/tmp/mutante-hiddenstates/, iniettano il difetto in `pool()` e passano
--pubblicato/--spike1/--estrai espliciti: il gate deve andare ROSSO li'.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(QUI)
sys.path.insert(0, QUI)

import assoc as fixture  # noqa: E402

#: il modello dello spike 2. Struttura attesa (gate H0): hidden size 896,
#: 24 layer -> 25 tensori hidden states (embedding + 24 layer).
MODELLO_PREDEFINITO = "Qwen/Qwen2.5-0.5B"
HIDDEN_ATTESO = 896
LAYER_ATTESI = 24
TENSORI_HIDDEN_ATTESI = 25
LAYER_MEDIO = 12          # hidden_states[12]: output del layer 12 di 24
SEPARATORE_ECHO = "\n"    # echo = testo ripetuto 2 volte con questo separatore

#: k dichiarati: 1 e' il taglio del pacco, 3 e' il K del banco.
K_PREDEFINITI = (1, 3)

#: LE SOGLIE, numerate come nel DESIGN (sezione SPIKE 2 §4), dichiarate prima.
SOGLIA_H1_COPPIE = 20        # coppie (domanda, bersaglio, nominata, famiglia) uguali all'estratto
SOGLIA_H2_NOTE = 60          # 30 note per famiglia x 2
SOGLIA_H2_DOMANDE = 20       # 10 domande per famiglia x 2
SOGLIA_H2_FORWARD = 160      # 80 testi x 2 condizioni (normale + echo)
SOGLIA_H3_PERTINENTE = 8     # top-1 pertinente (nominata o bersaglio) per famiglia, su 10
SOGLIA_H4A_TOLLERANZA = 1e-4  # norma post-normalizzazione 1 +- tolleranza
SOGLIA_H4B_COSENO = 0.9999   # coseno medio mean-vs-lasttoken deve essere < soglia

PUBBLICATO_PREDEFINITO = os.path.join(RADICE, "strumenti", "bench", "verdetti",
                                      "p13-semantico.json")
SPIKE1_PREDEFINITO = os.path.join(RADICE, "strumenti", "bench", "verdetti",
                                  "semantico-hnsw.json")
ESTRAI_PREDEFINITO = os.path.join(RADICE, "strumenti", "bench", "verdetti",
                                  "semantico-hiddenstates.json")

#: le 6 varianti dichiarate (DESIGN spike 2 §2). «sorgente» base = forward del
#: testo; echo = forward del testo ripetuto 2 volte. «layer» e' l'indice nella
#: tupla hidden_states (-1 = ultimo). La primaria e' dichiarata prima: e' il
#: letto naturale di un LM causale (stato dell'ultimo token).
VARIANTI = [
    {"nome": "last-lasttoken",       "sorgente": "base", "layer": -1,
     "pooling": "lasttoken", "primaria": True},
    {"nome": "last-mean",            "sorgente": "base", "layer": -1,
     "pooling": "mean", "primaria": False},
    {"nome": "last-echo2-lasttoken", "sorgente": "echo", "layer": -1,
     "pooling": "lasttoken", "primaria": False},
    {"nome": "last-echo2-mean",      "sorgente": "echo", "layer": -1,
     "pooling": "mean", "primaria": False},
    {"nome": "mid12-lasttoken",      "sorgente": "base", "layer": LAYER_MEDIO,
     "pooling": "lasttoken", "primaria": False},
    {"nome": "mid12-mean",           "sorgente": "base", "layer": LAYER_MEDIO,
     "pooling": "mean", "primaria": False},
]
PRIMARIA = next(v["nome"] for v in VARIANTI if v["primaria"])
LAYER_ICONE = sorted({v["layer"] for v in VARIANTI})

#: parametri HNSW identici allo spike 1 (opzionale, solo primaria, senza soglia).
HNSW_M = 16
HNSW_EF_COSTRUZIONE = 200
HNSW_EF = 50
HNSW_SEME = 100


# ----------------------------------------------------- dipendenze pigre (CI)

def _np():
    try:
        import numpy
        return numpy
    except ImportError as e:
        raise SystemExit("ROSSO: numpy manca (%s). Lo spike gira nel venv "
                         "fuori dal repo, mai nel prodotto: DESIGN §5." % e)


def _torch():
    try:
        import torch
        return torch
    except ImportError as e:
        raise SystemExit("ROSSO: torch manca (%s). Venv dello spike fuori "
                         "dal repo: DESIGN §5." % e)


def _transformers():
    try:
        from transformers import AutoModelForCausalLM, AutoTokenizer
        return AutoModelForCausalLM, AutoTokenizer
    except ImportError as e:
        raise SystemExit("ROSSO: transformers manca (%s). Venv dello spike "
                         "fuori dal repo: DESIGN §5." % e)


def _hnswlib():
    """None se manca: HNSW e' opzionale in questo spike, si dichiara saltato."""
    try:
        import hnswlib
        return hnswlib
    except ImportError:
        return None


# ------------------------------------------------------------- corpus e fonti

def carica_pubblicato(percorso):
    """L'estratto committato della misura [P13]-contro-embedding: i riferimenti.

    Come in semantico_hnsw.py: domanda -> {famiglia, bersaglio, nominata,
    sintattico, associato}. I bit sintattico/associato sono la recall del pacco
    PUBLICATA: qui non si riesegue il server C, si leggono i bit committati.
    """
    with open(percorso, encoding="utf-8") as f:
        dato = json.load(f)
    righe = {}
    for famiglia in ("A", "B"):
        for e in dato["famiglie"][famiglia]:
            righe[e["domanda"]] = {
                "famiglia": famiglia,
                "bersaglio": e["bersaglio"],
                "nominata": e["nominata"],
                "sintattico": bool(e["sintattico"]),
                "associato": bool(e["associato"]),
            }
    return righe


def carica_spike1(percorso):
    """I recall dello spike 1 (e5-small) LETTI dall'estratto committato.

    Un numero scritto a mano e' un derivato senza gate: la soglia H6 confronta
    col valore letto dal file, non con un letterale in questo sorgente.
    """
    with open(percorso, encoding="utf-8") as f:
        dato = json.load(f)
    recall = {int(k): int(v)
              for k, v in dato["aggregati"]["recall_gold_esatto"].items()}
    return {"modello": dato.get("modello", "?"), "recall_esatto": recall}


def corpus():
    """Le due famiglie della fixture [P13], da una fonte sola (banco/assoc.py)."""
    famiglie = []
    for nome, scene, fatti in (("A", fixture.SCENE, fixture.fatti()),
                               ("B", fixture.SCENA_ARBITRARIA,
                                fixture.fatti_arbitrari())):
        note = [(f["chiave"], f["valore"]) for f in fatti]
        domande = [(s["domanda"], s["chiave_bersaglio"], s["chiave_nominata"])
                   for s in scene]
        famiglie.append({"nome": nome, "note": note, "domande": domande})
    return famiglie


# ------------------------------------------------------------ forward e pooling

def forward_hidden(testo, tok, modello, conti):
    """UN forward del modello su UN testo (nessuna padding: il mean e' sui
    token veri). Ritorna {indice_layer: matrice (token, dim) float32} per i
    layer dichiarati. I tempi misurano la SOLA chiamata al modello
    (tokenizzazione esclusa, dichiarato). I forward si contano in `conti`.
    """
    torch = _torch()
    inputs = tok(testo, return_tensors="pt")
    with torch.no_grad():
        t0 = time.perf_counter()
        out = modello(**inputs, output_hidden_states=True)
        conti["secondi_forward"] += time.perf_counter() - t0
    conti["forward"] += 1
    hs = out.hidden_states
    conti["tensors_visti"].add(len(hs))
    return {l: hs[l][0].detach().cpu().numpy().astype("float32")
            for l in LAYER_ICONE}


def pool(sequenza, modo):
    """Pooling DICHIARATO (DESIGN spike 2 §2). `sequenza` e' (token, dim).

    E' il choke point dei mutanti fuori albero (DESIGN spike 2 §6): M1 azzera
    il risultato («vettori azzerati» -> H4a rosso), M2 ignora `modo` e
    restituisce sempre l'ultimo token («pooling sbagliato» -> H4b rosso).
    """
    if modo == "lasttoken":
        ris = sequenza[-1]
    elif modo == "mean":
        ris = sequenza.mean(axis=0)
    else:
        raise ValueError("pooling sconosciuto: %r" % (modo,))
    return ris


def normalizza(v):
    """L2-normalizza e ritorna (vettore, norma_grezza, norma_post, finita).

    La norma grezza e' il dato del gate H4a: se e' 0 o non finita il pooling
    e' rotto (mutante M1), non «scarsa".
    """
    np = _np()
    norma_grezza = float(np.linalg.norm(v))
    normalizzato = v / max(norma_grezza, 1e-12)
    norma_post = float(np.linalg.norm(normalizzato))
    finita = bool(np.all(np.isfinite(normalizzato)))
    return normalizzato, norma_grezza, norma_post, finita


def classifica_esatta(sim, k):
    """Top-k di coseno ESATTO da una matrice di similarita' (domande x note).
    Pareggio rotto per indice: due giri danno la stessa classifica."""
    ordini = []
    for riga in sim:
        ordini.append(sorted(range(len(riga)),
                             key=lambda i: (-float(riga[i]), i))[:k])
    return ordini


# ------------------------------------------------------- HNSW (opzionale, V1)

def costruisci_indice(note_v, m, ef_costruzione, seme):
    """L'indice HNSW della famiglia, costruito UNA volta (parametri dello
    spike 1, dichiarati). Chiamato solo se hnswlib e' disponibile."""
    np = _np()
    hnswlib = _hnswlib()
    n, dim = note_v.shape
    indice = hnswlib.Index(space="cosine", dim=dim)
    indice.init_index(max_elements=n, M=m, ef_construction=ef_costruzione,
                      random_seed=seme)
    indice.add_items(note_v, np.arange(n))
    return indice


def interroga_hnsw(indice, domande_v, k, ef):
    """Top-k HNSW per ogni domanda. Ritorna (ordini, errori): l'errore si
    CONTA e si stampa, non si ingoia (lezione del repo)."""
    indice.set_ef(ef)
    ordini, errori = [], []
    for q in domande_v:
        try:
            etichette, _distanze = indice.knn_query(q, k=k)
            ordini.append([int(x) for x in etichette[0]])
        except RuntimeError as e:
            ordini.append([])
            errori.append(str(e))
    return ordini, errori


# ------------------------------------------------------------------- gate

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="spike 2: hidden states del LM causale contro il pacco "
                    "[P12]/[P13]")
    ap.add_argument("--modello", default=MODELLO_PREDEFINITO)
    ap.add_argument("--k", default=",".join(str(k) for k in K_PREDEFINITI))
    ap.add_argument("--estrai", default=ESTRAI_PREDEFINITO,
                    help="scrive l'estratto (derivato committabile) qui")
    ap.add_argument("--pubblicato", default=PUBBLICATO_PREDEFINITO)
    ap.add_argument("--spike1", default=SPIKE1_PREDEFINITO)
    ap.add_argument("--hnsw", default="1",
                    help="1 = accordo HNSW vs esatto sulla variante primaria "
                         "(opzionale, senza soglia)")
    args = ap.parse_args(argv)
    ks = [int(x) for x in args.k.split(",") if x.strip()]
    hnsw_vuole = args.hnsw not in ("0", "no", "false")

    pubblicato = carica_pubblicato(args.pubblicato)
    spike1 = carica_spike1(args.spike1)
    famiglie = corpus()
    errore = 0
    saltate = []

    def gate(ok, nome, messaggio):
        nonlocal errore
        if ok:
            print("  [ok] %s" % messaggio)
        else:
            errore += 1
            saltate.append(nome)
            print("  [X] %s" % messaggio)

    # -- H1: il legame con la misura pubblicata e' meccanico, non promesso.
    coppie_ok = 0
    coppie_tot = 0
    for fam in famiglie:
        for domanda, bersaglio, nominata in fam["domande"]:
            coppie_tot += 1
            rif = pubblicato.get(domanda)
            if (rif and rif["bersaglio"] == bersaglio
                    and rif["nominata"] == nominata
                    and rif["famiglia"] == fam["nome"]):
                coppie_ok += 1
    gate(coppie_ok == SOGLIA_H1_COPPIE and coppie_tot == SOGLIA_H1_COPPIE,
         "H1",
         "H1 legame col pubblicato: %d/%d coppie (domanda, bersaglio, "
         "nominata, famiglia) uguali all'estratto committato (soglia %d)"
         % (coppie_ok, coppie_tot, SOGLIA_H1_COPPIE))
    hit_sintattico_pub = sum(1 for r in pubblicato.values() if r["sintattico"])
    hit_associato_pub = sum(1 for r in pubblicato.values() if r["associato"])
    print("  .. pubblicati (letti da %s, non rieseguiti): sintattico [P12] "
          "%d/%d, associato [P13] %d/%d"
          % (os.path.basename(args.pubblicato), hit_sintattico_pub,
             len(pubblicato), hit_associato_pub, len(pubblicato)))
    print("  .. spike 1 (letto da %s): modello %s, recall gold esatto %s"
          % (os.path.basename(args.spike1), spike1["modello"],
             spike1["recall_esatto"]))

    # -- modello: fp32, CPU, eval, nessuna generazione.
    AutoModelForCausalLM, AutoTokenizer = _transformers()
    torch = _torch()
    tok = AutoTokenizer.from_pretrained(args.modello)
    try:
        modello = AutoModelForCausalLM.from_pretrained(args.modello,
                                                       dtype=torch.float32)
    except TypeError:
        # transformers meno recente: il kwarg si chiamava torch_dtype.
        modello = AutoModelForCausalLM.from_pretrained(
            args.modello, torch_dtype=torch.float32)
    modello.eval()
    print("  .. modello %s caricato (fp32, CPU, eval; nessuna generazione)"
          % args.modello)

    # -- testi byte-identici allo spike 1 e forward (contati, cronometrati).
    conti = {"forward": 0, "secondi_forward": 0.0, "tensors_visti": set()}
    dati = {}
    n_note_tot = 0
    n_dom_tot = 0
    for fam in famiglie:
        testi_note = ["passage: %s: %s" % (c, v) for c, v in fam["note"]]
        testi_dom = ["query: " + d for d, _b, _n in fam["domande"]]
        n_note_tot += len(testi_note)
        n_dom_tot += len(testi_dom)
        base_note = [forward_hidden(t, tok, modello, conti) for t in testi_note]
        base_dom = [forward_hidden(t, tok, modello, conti) for t in testi_dom]
        echo_note = [forward_hidden(t + SEPARATORE_ECHO + t, tok, modello, conti)
                     for t in testi_note]
        echo_dom = [forward_hidden(t + SEPARATORE_ECHO + t, tok, modello, conti)
                    for t in testi_dom]
        dati[fam["nome"]] = {
            "fam": fam, "testi_note": testi_note, "testi_dom": testi_dom,
            "base": {"note": base_note, "dom": base_dom},
            "echo": {"note": echo_note, "dom": echo_dom},
            "indice_di": {c: i for i, (c, _v) in enumerate(fam["note"])},
        }
    print("  .. forward conteggiati: %d (previsti %d); tempo forward totale "
          "%.1fs (%.3fs per forward, tokenizzazione esclusa)"
          % (conti["forward"], SOGLIA_H2_FORWARD, conti["secondi_forward"],
             conti["secondi_forward"] / max(1, conti["forward"])))
    print("  .. campioni di testo (byte-identici allo spike 1):")
    print("     query   %r" % dati["A"]["testi_dom"][0])
    print("     passage %r" % dati["A"]["testi_note"][0])
    print("     echo    %r" % (dati["A"]["testi_dom"][0] + SEPARATORE_ECHO
                               + dati["A"]["testi_dom"][0]))

    # -- H0: struttura del modello, verificata a runtime.
    hidden_size = int(modello.config.hidden_size)
    n_layer = int(modello.config.num_hidden_layers)
    tensori_visti = sorted(conti["tensors_visti"])
    gate(hidden_size == HIDDEN_ATTESO and n_layer == LAYER_ATTESI
         and tensori_visti == [TENSORI_HIDDEN_ATTESI], "H0",
         "H0 struttura del modello: hidden size %d (atteso %d), layer %d "
         "(attesi %d), tensori hidden visti %s (atteso [%d])"
         % (hidden_size, HIDDEN_ATTESO, n_layer, LAYER_ATTESI, tensori_visti,
            TENSORI_HIDDEN_ATTESI))

    # -- H2: conteggi veri stampati, non promessi.
    gate(n_note_tot == SOGLIA_H2_NOTE and n_dom_tot == SOGLIA_H2_DOMANDE
         and conti["forward"] == SOGLIA_H2_FORWARD, "H2",
         "H2 conteggi: %d note (attese %d), %d domande (attese %d), %d "
         "forward (attesi %d)"
         % (n_note_tot, SOGLIA_H2_NOTE, n_dom_tot, SOGLIA_H2_DOMANDE,
            conti["forward"], SOGLIA_H2_FORWARD))

    # -- vettori per variante: pooling + normalizzazione (norme per H4a).
    np = _np()
    vettori = {}
    norme = []
    for v in VARIANTI:
        vettori[v["nome"]] = {}
        for nome, d in dati.items():
            sorg = d[v["sorgente"]]
            matte = {}
            for tipo in ("note", "dom"):
                righe = []
                for i, hid in enumerate(sorg[tipo]):
                    grezzo = pool(hid[v["layer"]], v["pooling"])
                    normalizzato, n_grezza, n_post, finita = normalizza(grezzo)
                    norme.append({"variante": v["nome"], "famiglia": nome,
                                  "tipo": tipo, "indice": i,
                                  "grezza": n_grezza, "post": n_post,
                                  "finita": finita})
                    righe.append(normalizzato)
                matte[tipo] = np.stack(righe)
            vettori[v["nome"]][nome] = matte

    # -- H4a: pooling sane (acciuga il mutante M1, vettori azzerati).
    h4a_rotti = [r for r in norme
                 if not (math.isfinite(r["grezza"]) and r["grezza"] > 0.0
                         and r["finita"]
                         and abs(r["post"] - 1.0) <= SOGLIA_H4A_TOLLERANZA)]
    gate(not h4a_rotti, "H4a",
         "H4a pooling sane: %d/%d vettori con norma grezza finita > 0 e norma "
         "post-normalizzazione 1+-%g%s"
         % (len(norme) - len(h4a_rotti), len(norme), SOGLIA_H4A_TOLLERANZA,
            ("; primo rotto: %s" % h4a_rotti[0]) if h4a_rotti else ""))

    # -- H4b: le varianti non sono la stessa misura travestita (M2).
    # Confronto V1 (last-token) contro V2 (mean) sullo stesso layer ultimo,
    # sugli 80 testi (note + domande delle due famiglie).
    v_mean = "last-mean"
    coseni = []
    for nome in dati:
        for tipo in ("note", "dom"):
            a = vettori[PRIMARIA][nome][tipo]
            b = vettori[v_mean][nome][tipo]
            coseni.extend(float(x) for x in np.sum(a * b, axis=1))
    cos_medio = sum(coseni) / max(1, len(coseni))
    gate(math.isfinite(cos_medio) and cos_medio < SOGLIA_H4B_COSENO, "H4b",
         "H4b mean-vs-lasttoken non identici: coseno medio a coppie su %d "
         "testi (layer ultimo) %.4f (soglia < %.4f, finito)"
         % (len(coseni), cos_medio, SOGLIA_H4B_COSENO))

    # -- metriche per variante, famiglia, domanda: coseno ESATTO.
    risultati = {}
    for v in VARIANTI:
        risultati[v["nome"]] = {}
        for nome, d in dati.items():
            fam = d["fam"]
            sim = (vettori[v["nome"]][nome]["dom"]
                   @ vettori[v["nome"]][nome]["note"].T)
            per_k = {k: classifica_esatta(sim, k) for k in ks}
            righe = []
            for i, (domanda, bersaglio, nominata) in enumerate(fam["domande"]):
                gold = d["indice_di"][bersaglio]
                top1_idx = per_k[ks[0]][i][0] if per_k[ks[0]][i] else None
                top1 = fam["note"][top1_idx][0] if top1_idx is not None else None
                righe.append({
                    "domanda": domanda, "bersaglio": bersaglio,
                    "nominata": nominata, "gold": gold, "top1": top1,
                    "top1_nominata": top1 == nominata,
                    "top1_pertinente": top1 in (nominata, bersaglio),
                    "per_k": {k: {"gold": gold in per_k[k][i]} for k in ks},
                })
            risultati[v["nome"]][nome] = righe

    aggregati = {}
    for v in VARIANTI:
        agg = {"recall": {k: {"A": 0, "B": 0, "tot": 0} for k in ks},
               "top1_nominata": {"A": 0, "B": 0, "tot": 0},
               "top1_pertinente": {"A": 0, "B": 0, "tot": 0}}
        for nome, righe in risultati[v["nome"]].items():
            for r in righe:
                for k in ks:
                    if r["per_k"][k]["gold"]:
                        agg["recall"][k][nome] += 1
                        agg["recall"][k]["tot"] += 1
                for campo in ("top1_nominata", "top1_pertinente"):
                    if r[campo]:
                        agg[campo][nome] += 1
                        agg[campo]["tot"] += 1
        aggregati[v["nome"]] = agg

    # -- H3: il lettore primario non e' sabotato (top-1 pertinente).
    for nome in ("A", "B"):
        pert = aggregati[PRIMARIA]["top1_pertinente"][nome]
        gate(pert >= SOGLIA_H3_PERTINENTE, "H3",
             "H3 famiglia %s (primaria %s): top-1 pertinente (nominata o "
             "bersaglio) in %d/10 scene (soglia >= %d)"
             % (nome, PRIMARIA, pert, SOGLIA_H3_PERTINENTE))

    # -- la stampa per domanda (il dato, non la media) sulla primaria.
    print("== variante primaria %s: dettaglio per domanda (coseno esatto)"
          % PRIMARIA)
    for nome in ("A", "B"):
        print("-- famiglia %s" % nome)
        for i, r in enumerate(risultati[PRIMARIA][nome], 1):
            bits = " ".join("gold@%d=%s" % (k, "si" if r["per_k"][k]["gold"]
                                             else "NO") for k in ks)
            print("   %2d. %-46s top1=%-28s %s nominata=%s"
                  % (i, r["domanda"][:46], str(r["top1"])[:28], bits,
                     "si" if r["top1_nominata"] else "NO"))

    print("== aggregati per variante (coseno esatto; recall gold e top-1)")
    for v in VARIANTI:
        a = aggregati[v["nome"]]
        parti = []
        for k in ks:
            r = a["recall"][k]
            parti.append("r@%d A %d/10 B %d/10 tot %d/%d"
                         % (k, r["A"], r["B"], r["tot"], n_dom_tot))
        print("   %-22s %s | top1 nominata %d/%d | pertinente %d/%d%s"
              % (v["nome"], " | ".join(parti),
                 a["top1_nominata"]["tot"], n_dom_tot,
                 a["top1_pertinente"]["tot"], n_dom_tot,
                 "  <- PRIMARIA" if v["primaria"] else ""))

    # -- HNSW opzionale sulla sola primaria, SENZA soglia (DESIGN spike 2 §3).
    hnsw_info = {"eseguito": False,
                 "nota": "opzionale, solo variante primaria, senza soglia"}
    if hnsw_vuole:
        if _hnswlib() is None:
            hnsw_info["nota"] += "; hnswlib non disponibile: saltato"
            print("  .. HNSW saltato: hnswlib non disponibile (dichiarato)")
        else:
            hnsw_info.update({"eseguito": True, "variante": PRIMARIA,
                              "M": HNSW_M, "ef_construction": HNSW_EF_COSTRUZIONE,
                              "ef": HNSW_EF, "random_seed": HNSW_SEME,
                              "space": "cosine", "per_k": {}})
            for nome, d in dati.items():
                note_v = vettori[PRIMARIA][nome]["note"]
                dom_v = vettori[PRIMARIA][nome]["dom"]
                indice = costruisci_indice(note_v, HNSW_M,
                                           HNSW_EF_COSTRUZIONE, HNSW_SEME)
                sim = dom_v @ note_v.T
                for k in ks:
                    esatti = classifica_esatta(sim, k)
                    ordini, errori = interroga_hnsw(indice, dom_v, k, HNSW_EF)
                    accordo = sum(
                        (len(set(ordini[i]) & set(esatti[i])) / float(k))
                        if ordini[i] else 0.0
                        for i in range(len(esatti))) / max(1, len(esatti))
                    gold_hit = sum(1 for i, r in
                                   enumerate(risultati[PRIMARIA][nome])
                                   if r["gold"] in ordini[i])
                    hnsw_info["per_k"]["%s@k%d" % (nome, k)] = {
                        "accordo_medio": round(accordo, 4),
                        "recall_gold": gold_hit, "errori": len(errori)}
                    print("  .. HNSW (%s) famiglia %s k=%d: accordo vs "
                          "esatto %.3f, recall gold %d/10, errori %d "
                          "(senza soglia)"
                          % (PRIMARIA, nome, k, accordo, gold_hit,
                             len(errori)))

    # -- H5/H6: le tesi direzionali, sulla sola variante primaria.
    if 1 in ks:
        r1 = aggregati[PRIMARIA]["recall"][1]["tot"]
        gate(r1 > hit_sintattico_pub, "H5",
             "H5 tesi vs pubblicato: recall gold @k=1 esatto di %s = %d/%d, "
             "deve essere > sintattico pubblicato %d/%d"
             % (PRIMARIA, r1, n_dom_tot, hit_sintattico_pub, len(pubblicato)))
    if 3 in ks:
        r3 = aggregati[PRIMARIA]["recall"][3]["tot"]
        spike1_r3 = spike1["recall_esatto"].get(3, 0)
        gate(r3 > spike1_r3, "H6",
             "H6 tesi vs spike 1: recall gold @k=3 esatto di %s = %d/%d, "
             "deve essere > spike 1 (%s) %d/%d"
             % (PRIMARIA, r3, n_dom_tot, spike1["modello"], spike1_r3,
                n_dom_tot))

    # -- estratto: il derivato committabile, con un bit per domanda x variante.
    if args.estrai:
        estratto = {
            "spike": 2,
            "modello": args.modello,
            "dtype": "float32",
            "device": "cpu",
            "hidden_size": hidden_size,
            "num_hidden_layers": n_layer,
            "tensori_hidden_visti": tensori_visti,
            "layer_medio": LAYER_MEDIO,
            "separatore_echo": SEPARATORE_ECHO,
            "testi": {
                "modo": "byte-identici allo spike 1 (prefissi manuali "
                        "«passage: » / «query: »)",
                "campione_query": dati["A"]["testi_dom"][0],
                "campione_passage": dati["A"]["testi_note"][0],
            },
            "varianti": [{chiave: v[chiave] for chiave in
                          ("nome", "sorgente", "layer", "pooling", "primaria")}
                         for v in VARIANTI],
            "primaria": PRIMARIA,
            "k": ks,
            "forward": {
                "previsti": SOGLIA_H2_FORWARD,
                "contati": conti["forward"],
                "secondi_totali": round(conti["secondi_forward"], 3),
                "secondi_per_forward": round(
                    conti["secondi_forward"] / max(1, conti["forward"]), 4),
                "nota": "solo chiamata al modello, tokenizzazione esclusa; "
                        "un forward per testo, nessuna padding",
            },
            "soglie": {
                "H0": "hidden size %d, %d layer, %d tensori hidden"
                      % (HIDDEN_ATTESO, LAYER_ATTESI, TENSORI_HIDDEN_ATTESI),
                "H1_coppie": SOGLIA_H1_COPPIE,
                "H2": {"note": SOGLIA_H2_NOTE, "domande": SOGLIA_H2_DOMANDE,
                       "forward": SOGLIA_H2_FORWARD},
                "H3_pertinente_per_famiglia": SOGLIA_H3_PERTINENTE,
                "H4a": "norma grezza finita > 0; post 1+-%g"
                       % SOGLIA_H4A_TOLLERANZA,
                "H4b_coseno_medio": SOGLIA_H4B_COSENO,
                "H5": "recall@1 primaria > sintattico pubblicato",
                "H6": "recall@3 primaria > recall@3 spike 1",
            },
            "pubblicato_letto": {
                "sintattico": hit_sintattico_pub,
                "associato": hit_associato_pub,
                "su": len(pubblicato),
                "fonte": args.pubblicato,
            },
            "spike1_letto": {
                "modello": spike1["modello"],
                "recall_esatto": {str(k): v for k, v in
                                  spike1["recall_esatto"].items()},
                "fonte": args.spike1,
            },
            "h4b_coseno_medio_mean_vs_lasttoken": round(cos_medio, 6),
            "hnsw": hnsw_info,
            "famiglie": {},
            "aggregati": {
                "note": n_note_tot,
                "domande": n_dom_tot,
                "per_variante": {
                    v["nome"]: {
                        "recall_gold": {str(k): dict(aggregati[v["nome"]]
                                                     ["recall"][k])
                                        for k in ks},
                        "top1_nominata": dict(aggregati[v["nome"]]
                                              ["top1_nominata"]),
                        "top1_pertinente": dict(aggregati[v["nome"]]
                                                ["top1_pertinente"]),
                    } for v in VARIANTI
                },
            },
            "esito": {"errori_gate": errore, "soglie_saltate": saltate,
                      "verde": errore == 0},
        }
        for nome in ("A", "B"):
            righe = []
            for i, (domanda, bersaglio, nominata) in enumerate(
                    dati[nome]["fam"]["domande"]):
                riga = {"domanda": domanda, "bersaglio": bersaglio,
                        "nominata": nominata, "varianti": {}}
                for v in VARIANTI:
                    r = risultati[v["nome"]][nome][i]
                    bits = {"top1": r["top1"],
                            "top1_nominata": int(r["top1_nominata"]),
                            "top1_pertinente": int(r["top1_pertinente"])}
                    for k in ks:
                        bits["gold%d" % k] = int(r["per_k"][k]["gold"])
                    riga["varianti"][v["nome"]] = bits
                righe.append(riga)
            estratto["famiglie"][nome] = righe
        cartella = os.path.dirname(args.estrai)
        if cartella:
            os.makedirs(cartella, exist_ok=True)
        with open(args.estrai, "w", encoding="utf-8") as f:
            json.dump(estratto, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        print("  .. estratto: %s" % args.estrai)

    if errore:
        print("ROSSO: %d soglie saltate (%s)" % (errore, ", ".join(saltate)))
        return 1
    print("VERDE: tutte le soglie H0-H6 tenute; i numeri sono nell'estratto")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
