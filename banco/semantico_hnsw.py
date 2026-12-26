# -*- coding: utf-8 -*-
"""semantico_hnsw — spike: un indice semantico HNSW su embedding contro il pacco [P12]/[P13].

PERCHE' ESISTE. Il contratto [P13] (didattica/preregistrazione.md) lasciava aperto
il confronto che rende onesto il claim: la baseline con embedding vive NEL BANCO,
fuori dal prodotto. Qui si misura se un indice HNSW sopra embeddings di
multilingual-e5-small trova il bersaglio (la recall del pacco, la stessa metrica
del gate [P13]: `bersaglio_nel_pacco`, strumenti/bench/kaggle_fase12.py:445)
meglio del prefill sintattico [P12] e dell'associazione [P13] gia' pubblicati.

COSA MISURA (dettagli e soglie in banco/semantico-hnsw-DESIGN.md, scritto PRIMA
di questo codice):
  (b) coseno esatto (brute force) vs HNSW (hnswlib): accordo a parita' di k e
      recall del gold nel top-k, per k dichiarato;
  (c) recall del pacco semantico contro i bit PUBBLICATI sintattico/associato
      sulle stesse 20 domande (legame verificato meccanicamente, soglia S1);
  (d) quantizzazione scalare int8 simulata in numpy: byte fp32 vs int8 e
      caduta di recall@k esatto prima/dopo;
  (e) gate con soglie numerate S0-S5, EXIT != 0 se una salta.

LIMITI (in testa, non scoperti dopo):
- Zero codice prodotto C e zero LLM: i bracci sintattico [P12] e associato
  [P13] NON sono rieseguiti qui; i loro numeri sono quelli pubblicati
  committati (strumenti/bench/verdetti/p13-semantico.json), letti e non
  riverificati sul filo in questa sessione: e' un limite, non una verifica.
- Nessun modello a valle: l'accuracy con l'LLM viene dopo, solo se il pacco vince.
- Corpus di 30 note per famiglia: la latenza HNSW vs brute force non si misura
  (troppo piccolo per significare qualcosa); si misurano recall e byte.
- Il modello e' intfloat/multilingual-e5-small (384 dim): su HF non esiste
  «sentence-transformers/multilingual-e5-small» (401 Repository Not Found,
  verificato); il repo id ufficiale e' intfloat/. Dichiarato, non aggirato.
- e5 vuole i prefissi «query: »/«passage: »: qui sono MANUALI perche' il
  wrapper sentence-transformers di questo modello ha prompts vuoti
  ({'query': '', 'document': ''}, verificato a runtime e stampato). Il modo
  usato finite nell'estratto, con un campione di testo vettorizzato.
- Le dipendenze (numpy, hnswlib, sentence-transformers) si importano DOVE
  SERVONO, come gbench in ddbb_fase14.py: la CI del repo non le ha, e il
  prodotto non le deve mai vedere. hnswlib su Windows non ha wheel su PyPI
  (solo sorgente): nel venv dello spike e' compilato da sorgente col g++ di
  MSYS2 — vedi DESIGN §5.

Uso:
    python banco/semantico_hnsw.py [--estrai PERCORSO] [--modello REPO_ID]
                                   [--k 1,3] [--m 16] [--ef 50]
                                   [--ef-construction 200] [--cache DIR]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(QUI)
sys.path.insert(0, QUI)

import assoc as fixture  # noqa: E402

#: il modello dello spike. 384 dimensioni, CPU, fp32. Repo id ufficiale HF:
#: intfloat/multilingual-e5-small («sentence-transformers/...» non esiste: 401).
MODELLO_PREDEFINITO = "intfloat/multilingual-e5-small"
DIMENSIONI_ATTESE = 384

#: parametri HNSW dichiarati nel DESIGN §3 (b): non si cambiano senza dichiararlo.
M_PREDEFINITO = 16
EF_COSTRUZIONE_PREDEFINITO = 200
EF_PREDEFINITO = 50
SEME_HNSW = 100
SPAZIO_HNSW = "cosine"

#: k dichiarati: 1 e' il taglio del pacco («una voce»), 3 e' il K del banco.
K_PREDEFINITI = (1, 3)

#: LE SOGLIE, numerate come nel DESIGN §4 e dichiarate prima della corsa.
SOGLIA_S1_COPPIE = 20     # coppie (domanda, bersaglio) uguali all'estratto pubblicato
SOGLIA_S2_ACCORDO = 0.95  # accordo medio HNSW vs esatto sulle 20 domande, a parita' di k
SOGLIA_S3_PERTINENTE = 8  # top-1 pertinente (nominata o bersaglio) per famiglia, su 10
SOGLIA_S4_CADUTA = 0.05   # caduta di recall@k esatto fp32 -> int8, valore assoluto
#: S5: il recall HNSW @k1 deve essere STRETTAMENTE maggiore del sintattico
#: pubblicato (letto dall'estratto committato, non scritto a mano).

PUBBLICATO = os.path.join(RADICE, "strumenti", "bench", "verdetti",
                          "p13-semantico.json")
ESTRAI_PREDEFINITO = os.path.join(RADICE, "strumenti", "bench", "verdetti",
                                  "semantico-hnsw.json")
#: la cache dei vettori vive dove vive quella di semantica.py: gbench-study/ e'
#: gitignored (vedi .gitignore), quindi non si committa mai niente di derivato.
CACHE_PREDEFINITA = os.path.join(RADICE, "gbench-study", "vettori")


# ----------------------------------------------------- dipendenze pigre (CI)

def _np():
    try:
        import numpy
        return numpy
    except ImportError as e:
        raise SystemExit("ROSSO: numpy manca (%s). Lo spike gira nel venv "
                         "fuori dal repo, mai nel prodotto: DESIGN §5." % e)


def _hnswlib():
    try:
        import hnswlib
        return hnswlib
    except ImportError as e:
        raise SystemExit("ROSSO: hnswlib manca (%s). Su Windows non ha wheel "
                         "su PyPI: nel venv dello spike e' compilato da "
                         "sorgente col g++ di MSYS2 (DESIGN §5)." % e)


def _sentence_transformers():
    try:
        from sentence_transformers import SentenceTransformer
        return SentenceTransformer
    except ImportError as e:
        raise SystemExit("ROSSO: sentence-transformers manca (%s). "
                         "Venv dello spike fuori dal repo: DESIGN §5." % e)


# ------------------------------------------------------------- corpus e fonti

def carica_pubblicato(percorso=PUBBLICATO):
    """L'estratto committato della misura [P13]-contro-embedding: i riferimenti.

    Ritorna domanda -> {famiglia, bersaglio, nominata, sintattico, associato}.
    I bit sintattico/associato sono la recall del pacco PUBLIFICATA: qui non si
    riesegue il server C, si leggono i bit committati e si dichiara che non
    sono stati riverificati sul filo.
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


# ------------------------------------------------------------ embedding (e5)

def _sha(testi, nome_modello):
    digest = hashlib.sha256(nome_modello.encode("utf-8"))
    for t in testi:
        digest.update(b"\x00")
        digest.update(str(t).encode("utf-8"))
    return digest.hexdigest()[:32]


def carica_modello(nome_modello):
    """Il modello in CPU, e i prompts del wrapper (per dichiarare i prefissi)."""
    SentenceTransformer = _sentence_transformers()
    modello = SentenceTransformer(nome_modello, device="cpu")
    prompts = dict(getattr(modello, "prompts", None) or {})
    return modello, prompts


def modo_prefissi(prompts):
    """(prefisso_query, prefisso_passage, dichiarazione del modo).

    e5 vuole «query: » davanti alla domanda e «passage: » davanti alla nota.
    Se il wrapper li aggiungesse da solo (prompts non vuoti) non li aggiungiamo
    noi: il testo vettorizzato deve essere uno solo, dichiarato, non doppio.
    """
    auto = any(("query:" in str(v) or "passage:" in str(v))
               for v in prompts.values())
    if auto:
        return "", "", "automatici dal wrapper (prompts=%r)" % (prompts,)
    return ("query: ", "passage: ",
            "manuali: il wrapper non aggiunge prefissi (prompts=%r)"
            % (prompts,))


def vettori(testi, modello, nome_modello, cache_dir):
    """Matrice (n, dim) float32 L2-normalizzata, con cache su disco.

    La cache e' un .npz il cui nome e' lo sha256 di modello+testi (come
    semantica.py): se il testo cambia, cambia il file, e non c'e' modo di
    leggere vettori di un testo che non e' quello di oggi.
    """
    np = _np()
    testi = [str(t) for t in testi]
    os.makedirs(cache_dir, exist_ok=True)
    percorso = os.path.join(cache_dir, _sha(testi, nome_modello) + ".npz")
    if os.path.isfile(percorso):
        with np.load(percorso) as dato:
            matrice = dato["v"]
            scritto = str(dato["modello"][0]) if "modello" in dato else ""
        if matrice.shape[0] == len(testi) and scritto == nome_modello:
            return matrice
    matrice = modello.encode(testi, normalize_embeddings=True,
                             show_progress_bar=False).astype("float32")
    with open(percorso + ".tmp", "wb") as f:
        np.savez(f, v=matrice, modello=np.array([nome_modello]))
    os.replace(percorso + ".tmp", percorso)
    return matrice


# ------------------------------------------------------- esatto vs HNSW (b)

def classifica_esatta(sim, k):
    """Top-k di coseno ESATTO da una matrice di similarita' (domande x note).
    Pareggio rotto per indice: due giri danno la stessa classifica."""
    ordini = []
    for riga in sim:
        ordini.append(sorted(range(len(riga)),
                             key=lambda i: (-float(riga[i]), i))[:k])
    return ordini


def costruisci_indice(note_v, m, ef_costruzione, seme):
    """L'indice HNSW della famiglia, costruito UNA volta (M/ef dichiarati)."""
    np = _np()
    hnswlib = _hnswlib()
    n, dim = note_v.shape
    indice = hnswlib.Index(space=SPAZIO_HNSW, dim=dim)
    indice.init_index(max_elements=n, M=m, ef_construction=ef_costruzione,
                      random_seed=seme)
    indice.add_items(note_v, np.arange(n))
    return indice


def interroga_hnsw(indice, domande_v, k, ef):
    """Top-k HNSW per ogni domanda. Ritorna (ordini, errori).

    Un verbo che risponde un errore non ha misurato niente (lezione del repo,
    didattica/preregistrazione.md): l'errore si CONTA e si stampa, non si
    ingoia. Con l'indice vuoto hnswlib solleva RuntimeError: e' il mutante
    «indice non costruito» del DESIGN §7, e qui diventa un rosso nominato.
    """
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


# ------------------------------------------------- quantizzazione int8 (d)

def quantizza_int8(matrice_fp32):
    """Quantizzazione scalare int8 SIMULATA in numpy, per-vettore simmetrica
    (dichiarata in DESIGN §3d): scale = max|v|/127, q = round(v/scale) in
    [-127, 127] (int8), ricostruito = q*scale e rinormalizzato (il coseno e'
    invariante per scala, ma lo dichiariamo lo stesso).

    Ritorna (q_int8, ricostruito_fp32_normalizzato).
    """
    np = _np()
    scale = np.abs(matrice_fp32).max(axis=1, keepdims=True) / 127.0
    scale = np.where(scale == 0.0, 1.0, scale)
    q = np.clip(np.round(matrice_fp32 / scale), -127, 127).astype(np.int8)
    ricostruito = (q.astype(np.float32) * scale).astype(np.float32)
    norme = np.linalg.norm(ricostruito, axis=1, keepdims=True)
    ricostruito = ricostruito / np.maximum(norme, 1e-12)
    return q, ricostruito


# ------------------------------------------------------------------- gate

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="spike semantico HNSW contro il pacco [P12]/[P13]")
    ap.add_argument("--modello", default=MODELLO_PREDEFINITO)
    ap.add_argument("--k", default=",".join(str(k) for k in K_PREDEFINITI))
    ap.add_argument("--m", type=int, default=M_PREDEFINITO)
    ap.add_argument("--ef", type=int, default=EF_PREDEFINITO)
    ap.add_argument("--ef-construction", type=int,
                    default=EF_COSTRUZIONE_PREDEFINITO)
    ap.add_argument("--estrai", default=ESTRAI_PREDEFINITO,
                    help="scrive l'estratto (derivato committabile) qui")
    ap.add_argument("--cache", default=os.environ.get("DDBB_VETTORI_CACHE",
                                                      CACHE_PREDEFINITA))
    args = ap.parse_args(argv)
    ks = [int(x) for x in args.k.split(",") if x.strip()]

    pubblicato = carica_pubblicato()
    famiglie = corpus()
    errore = 0

    def gate(ok, messaggio):
        nonlocal errore
        if ok:
            print("  [ok] %s" % messaggio)
        else:
            errore += 1
            print("  [X] %s" % messaggio)

    # -- S1: il legame con la misura pubblicata e' meccanico, non promesso.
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
    gate(coppie_ok == SOGLIA_S1_COPPIE and coppie_tot == SOGLIA_S1_COPPIE,
         "S1 legame col pubblicato: %d/%d coppie (domanda, bersaglio, "
         "nominata, famiglia) uguali all'estratto committato (soglia %d)"
         % (coppie_ok, coppie_tot, SOGLIA_S1_COPPIE))
    hit_sintattico_pub = sum(1 for r in pubblicato.values() if r["sintattico"])
    hit_associato_pub = sum(1 for r in pubblicato.values() if r["associato"])
    print("  .. pubblicati (letti dall'estratto, non rieseguiti): "
          "sintattico [P12] %d/%d, associato [P13] %d/%d"
          % (hit_sintattico_pub, len(pubblicato),
             hit_associato_pub, len(pubblicato)))

    # -- modello e prefissi, dichiarati prima di vettorizzare.
    modello, prompts = carica_modello(args.modello)
    # sentence-transformers 6.3 ha rinominato il getter (FutureWarning): si
    # usa il nome nuovo se c'e', col vecchio come riserva.
    getter = getattr(modello, "get_embedding_dimension", None)
    dim = getter() if getter else modello.get_sentence_embedding_dimension()
    pref_q, pref_p, modo = modo_prefissi(prompts)
    print("  .. modello %s: %d dimensioni; prefissi %s"
          % (args.modello, dim, modo))
    gate(dim == DIMENSIONI_ATTESE,
         "S0 dimensioni del modello: %d (attese %d)"
         % (dim, DIMENSIONI_ATTESE))

    # -- embedding delle due famiglie (cache fuori dal prodotto).
    dati = {}
    for fam in famiglie:
        testi_note = [pref_p + "%s: %s" % (c, v) for c, v in fam["note"]]
        testi_dom = [pref_q + d for d, _b, _n in fam["domande"]]
        dati[fam["nome"]] = {
            "fam": fam,
            "note_v": vettori(testi_note, modello, args.modello, args.cache),
            "dom_v": vettori(testi_dom, modello, args.modello, args.cache),
            "indice_di": {c: i for i, (c, _v) in enumerate(fam["note"])},
            "testi_note": testi_note,
            "testi_dom": testi_dom,
        }
    print("  .. campione di testo vettorizzato (dichiarato):")
    print("     query   %r" % dati["A"]["testi_dom"][0])
    print("     passage %r" % dati["A"]["testi_note"][0])

    def chiave_di(nome, indice):
        return dati[nome]["fam"]["note"][indice][0]

    # -- (b) esatto vs HNSW e (c) recall del pacco, per ogni k dichiarato.
    # La similarita' esatta si calcola UNA volta per famiglia; l'indice HNSW
    # si costruisce UNA volta per famiglia; ogni k legge gli stessi dati.
    risultati = {}
    errori_hnsw = {}
    for nome, d in dati.items():
        fam = d["fam"]
        sim = d["dom_v"] @ d["note_v"].T   # normalizzati: il prodotto e' il coseno
        indice = costruisci_indice(d["note_v"], args.m, args.ef_construction,
                                   SEME_HNSW)
        per_k = {}
        for k in ks:
            esatti = classifica_esatta(sim, k)
            hnsw_ordini, errori = interroga_hnsw(indice, d["dom_v"], k,
                                                 args.ef)
            per_k[k] = {"esatti": esatti, "hnsw": hnsw_ordini}
            errori_hnsw[(nome, k)] = errori
        righe = []
        for i, (domanda, bersaglio, nominata) in enumerate(fam["domande"]):
            gold = d["indice_di"][bersaglio]
            riga = {"domanda": domanda, "bersaglio": bersaglio,
                    "nominata": nominata, "gold": gold, "per_k": {}}
            for k in ks:
                e = per_k[k]["esatti"][i]
                h = per_k[k]["hnsw"][i]
                accordo = (len(set(h) & set(e)) / float(k)) if h else 0.0
                riga["per_k"][k] = {
                    "esatti": e, "hnsw": h, "accordo": accordo,
                    "gold_esatto": gold in e, "gold_hnsw": gold in h,
                }
            righe.append(riga)
        risultati[nome] = righe

    totale_domande = sum(len(r) for r in risultati.values())

    # la stampa per domanda: il dato, non la media
    for nome, righe in risultati.items():
        print("== famiglia %s" % nome)
        for i, r in enumerate(righe, 1):
            k1 = r["per_k"][ks[0]]
            top1 = chiave_di(nome, k1["esatti"][0]) if k1["esatti"] else "?"
            print("   %2d. %-46s top1=%-30s gold@%d esatto=%-3s hnsw=%-3s "
                  "accordo=%.2f"
                  % (i, r["domanda"][:46], top1[:30], ks[0],
                     "si" if k1["gold_esatto"] else "NO",
                     "si" if k1["gold_hnsw"] else "NO", k1["accordo"]))

    # -- S2: accordo medio HNSW vs esatto sulle 20 domande, per k.
    for k in ks:
        valori = [r["per_k"][k]["accordo"] for righe in risultati.values()
                  for r in righe]
        media = sum(valori) / max(1, len(valori))
        gate(media >= SOGLIA_S2_ACCORDO,
             "S2 accordo HNSW vs esatto a k=%d: media %.3f sulle %d domande "
             "(soglia >= %.2f)" % (k, media, len(valori), SOGLIA_S2_ACCORDO))

    # -- S3: il lettore non e' sabotato (top-1 pertinente per famiglia).
    for nome, righe in risultati.items():
        pertinenti = 0
        for r in righe:
            esatti = r["per_k"][ks[0]]["esatti"]
            if esatti and chiave_di(nome, esatti[0]) in (r["nominata"],
                                                        r["bersaglio"]):
                pertinenti += 1
        gate(pertinenti >= SOGLIA_S3_PERTINENTE,
             "S3 famiglia %s: top-1 pertinente (nominata o bersaglio) in "
             "%d/%d scene (soglia >= %d)"
             % (nome, pertinenti, len(righe), SOGLIA_S3_PERTINENTE))

    # -- (d) quantizzazione int8 simulata: byte e caduta di recall esatto.
    recall_fp32 = {k: 0 for k in ks}
    recall_int8 = {k: 0 for k in ks}
    for nome, d in dati.items():
        # POST MORTEM (vedi didattica/post-mortem.md): qui `sim` era la matrice
        # dell'ULTIMA famiglia del loop precedente (la B) invece di quella di
        # QUESTA famiglia: il recall fp32 della famiglia A si calcolava sulle
        # similarita' della famiglia B. Il gate S4 stampava 4/20 dove la
        # sezione recall (corretta) ne stampava 12/20: e' la contraddizione
        # fra due numeri dello stesso run a aver fatto vedere il bug.
        # Ora la matrice fp32 si ricalcola DENTRO il loop, per famiglia.
        sim_fp32 = d["dom_v"] @ d["note_v"].T
        _q, riguadagnato = quantizza_int8(d["note_v"])
        sim_int8 = d["dom_v"] @ riguadagnato.T
        for i, r in enumerate(risultati[nome]):
            gold = r["gold"]
            for k in ks:
                if gold in classifica_esatta(sim_fp32[i:i + 1], k)[0]:
                    recall_fp32[k] += 1
                if gold in classifica_esatta(sim_int8[i:i + 1], k)[0]:
                    recall_int8[k] += 1
    dim_vett = dati["A"]["note_v"].shape[1]
    n_note_tot = sum(d["note_v"].shape[0] for d in dati.values())
    byte_fp32_vec = dim_vett * 4
    byte_int8_vec = dim_vett * 1 + 4          # int8 + scale fp32 per vettore
    byte_fp32_tot = n_note_tot * byte_fp32_vec
    byte_int8_tot = n_note_tot * byte_int8_vec
    print("  .. memoria vettori: fp32 %d B/vettore (%d B totali su %d note) | "
          "int8 %d B/vettore (%d B totali) | rapporto %.2fx"
          % (byte_fp32_vec, byte_fp32_tot, n_note_tot,
             byte_int8_vec, byte_int8_tot,
             byte_fp32_tot / float(byte_int8_tot)))
    gate(byte_int8_vec < byte_fp32_vec,
         "S4a byte int8 per vettore < fp32: %d < %d"
         % (byte_int8_vec, byte_fp32_vec))
    for k in ks:
        caduta = (recall_fp32[k] - recall_int8[k]) / float(max(1,
                                                              totale_domande))
        # il DESIGN (§4, S4) dichiara la soglia "in valore assoluto": la
        # quantizzazione non deve spostare il recall di piu' di 5 punti in
        # NESSUNA delle due direzioni (un improvement di 8 punti e' un indice
        # diverso, non un indice migliore).
        gate(abs(caduta) <= SOGLIA_S4_CADUTA,
             "S4 caduta recall@%d esatto fp32->int8: |%.3f| (fp32 %d/%d, int8 "
             "%d/%d; soglia <= %.2f in valore assoluto)"
             % (k, abs(caduta), recall_fp32[k], totale_domande, recall_int8[k],
                totale_domande, SOGLIA_S4_CADUTA))

    # -- (c/e) recall del pacco semantico contro i pubblicati, e S5.
    recall_esatto = {}
    recall_hnsw = {}
    for k in ks:
        hit_esatto = sum(1 for righe in risultati.values() for r in righe
                         if r["per_k"][k]["gold_esatto"])
        hit_hnsw = sum(1 for righe in risultati.values() for r in righe
                       if r["per_k"][k]["gold_hnsw"])
        recall_esatto[k] = hit_esatto
        recall_hnsw[k] = hit_hnsw
        print("  .. recall del pacco a k=%d su %d domande: esatto %d/%d | "
              "HNSW %d/%d | pubblicati: sintattico %d/%d, associato %d/%d"
              % (k, totale_domande, hit_esatto, totale_domande,
                 hit_hnsw, totale_domande, hit_sintattico_pub,
                 len(pubblicato), hit_associato_pub, len(pubblicato)))
        if k == ks[0]:
            gate(hit_hnsw > hit_sintattico_pub,
                 "S5 tesi dello spike: recall HNSW @%d (%d/%d) > sintattico "
                 "pubblicato (%d/%d)"
                 % (k, hit_hnsw, totale_domande, hit_sintattico_pub,
                    len(pubblicato)))

    # -- gli errori HNSW si contano e si stampano, non si ingoiano.
    errori_visti = [e for errori in errori_hnsw.values() for e in errori]
    if errori_visti:
        print("  [X] errori HNSW incontrati (contati, non ingoiati): %d, "
              "primo: %s" % (len(errori_visti), errori_visti[0][:120]))

    # -- estratto: il derivato committabile, con tutto cio' che si e' misurato.
    if args.estrai:
        accordo_medio = {str(k): (sum(r["per_k"][k]["accordo"]
                                      for righe in risultati.values()
                                      for r in righe)
                                  / float(max(1, totale_domande)))
                         for k in ks}
        estratto = {
            "modello": args.modello,
            "dimensioni": dim,
            "prefissi": {"modo": modo, "query": pref_q, "passage": pref_p,
                         "campione_query": dati["A"]["testi_dom"][0],
                         "campione_passage": dati["A"]["testi_note"][0]},
            "hnsw": {"M": args.m, "ef_construction": args.ef_construction,
                     "ef": args.ef, "space": SPAZIO_HNSW,
                     "random_seed": SEME_HNSW},
            "k": ks,
            "soglie": {"S1_coppie": SOGLIA_S1_COPPIE,
                       "S2_accordo": SOGLIA_S2_ACCORDO,
                       "S3_pertinente": SOGLIA_S3_PERTINENTE,
                       "S4_caduta": SOGLIA_S4_CADUTA,
                       "S5": "recall HNSW @k1 > sintattico pubblicato"},
            "pubblicato_letto": {"sintattico": hit_sintattico_pub,
                                 "associato": hit_associato_pub,
                                 "su": len(pubblicato),
                                 "fonte": os.path.relpath(PUBBLICATO, RADICE)},
            "famiglie": {},
            "aggregati": {
                "domande": totale_domande,
                "recall_gold_esatto": {str(k): recall_esatto[k] for k in ks},
                "recall_gold_hnsw": {str(k): recall_hnsw[k] for k in ks},
                "accordo_medio": accordo_medio,
                "int8": {"byte_fp32_vettore": byte_fp32_vec,
                         "byte_int8_vettore": byte_int8_vec,
                         "byte_fp32_totali": byte_fp32_tot,
                         "byte_int8_totali": byte_int8_tot,
                         "note": n_note_tot,
                         "recall_esatto_fp32": {str(k): recall_fp32[k]
                                                for k in ks},
                         "recall_esatto_int8": {str(k): recall_int8[k]
                                                for k in ks},
                         "caduta": {str(k): (recall_fp32[k] - recall_int8[k])
                                    / float(max(1, totale_domande))
                                    for k in ks}},
                "errori_hnsw": len(errori_visti),
            },
            "esito": {"errori_gate": errore, "verde": errore == 0},
        }
        for nome, righe in risultati.items():
            estratto["famiglie"][nome] = [
                {"domanda": r["domanda"], "bersaglio": r["bersaglio"],
                 "nominata": r["nominata"],
                 "per_k": {str(k): {
                     "gold_esatto": r["per_k"][k]["gold_esatto"],
                     "gold_hnsw": r["per_k"][k]["gold_hnsw"],
                     "accordo": r["per_k"][k]["accordo"],
                     "top1_esatto": (chiave_di(nome, r["per_k"][k]["esatti"][0])
                                     if r["per_k"][k]["esatti"] else None),
                     "top1_hnsw": (chiave_di(nome, r["per_k"][k]["hnsw"][0])
                                   if r["per_k"][k]["hnsw"] else None),
                 } for k in ks}}
                for r in righe]
        cartella = os.path.dirname(args.estrai)
        if cartella:
            os.makedirs(cartella, exist_ok=True)
        with open(args.estrai, "w", encoding="utf-8") as f:
            json.dump(estratto, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        print("  .. estratto: %s" % args.estrai)

    if errore:
        print("ROSSO: %d soglie saltate (S0-S5, DESIGN §4)" % errore)
        return 1
    print("VERDE: tutte le soglie S0-S5 tenute; i numeri sono nell'estratto")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
