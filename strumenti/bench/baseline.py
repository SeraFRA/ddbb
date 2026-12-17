# -*- coding: utf-8 -*-
"""baseline.py — il confronto che mancava: chi porta l'entry giusta, e a che prezzo.

LA DOMANDA. Fino a oggi ddbb era confrontato con il **contesto pieno** (B4/K3:
+62 / +54 / +48% di byte risparmiati in fase 5, `consumo.py`). Ma il contesto
pieno non e' il concorrente: e' il lusso. Il concorrente e' il lettore classico
che chiunque metterebbe al suo posto — un indice lessicale su un database
normale. Qui si misura **a parita' di byte**, e a parita' di domanda:

  braccio       cosa inietta nel prompt
  ----------    ---------------------------------------------------------
  `dump`        tutte le 100 entry (e' il contesto pieno: recall 100% per
                costruzione, e paga sempre tutto)
  `bm25`        le prime k entry di Okapi BM25 (k1=1.2, b=0.75) — il RAG
                classico, scritto a mano in ~40 righe di libreria standard
  `fts5`        le prime k di SQLite FTS5 (indice lessicale vero, `rank`)
  `ddbb-ask`    le prime k della similarita' sintattica del MOTORE VERO,
                chiamato sul filo MCP come lo chiama un agente

La moneta sono i BYTE del testo iniettato (stessa convenzione di `consumo.py`:
stesso testo, stesso modello), e il righello e' uno solo: la entry giusta e'
presente fra quelle iniettate? Si chiama **recall**, non accuratezza: qui non
c'e' nessun modello che risponde, quindi non si dichiara nessuna risposta.

PERCHE' QUESTE TRE E NON ALTRE. `bm25` e `fts5` sono i due modi in cui il mondo
risolve "trova la nota giusta" senza embeddings: uno in libreria standard
pura, uno in un database che nessuno considera una dipendenza. Sono i
concorrenti onesti di un motore da 135 KB. Redis resta fuori e lo dichiara:
come chiave-valore fa la stessa cosa di ddbb (ricerca esatta), quindi non
aggiunge un lettore — aggiunge un server da installare, che e' il contrario
della promessa. L'obitorio, non l'oblio.

COSA NON E' QUESTO BANCO, detto in testa come i limiti del motore:
- non e' una corsa di modello: nessuna GPU, nessuna risposta, nessuna
  accuratezza. Il numero che esce e' il *costo minimo* per mettere la verita'
  davanti al modello, e il modello puo' comunque sbagliare a leggerla;
- il corpus e' uno solo (le 100 entry della memoria di fase 5, 4185 byte) e le
  domande sono le 48 di quella fase: un corpus, non una distribuzione;
- k e' fissato a 3 per tutti (la manopola giusta, ma una sola);
- i byte sono byte, non token: e' l'unica cosa riproducibile senza il
  tokenizer del modello (stessa riserva di `consumo.py`);
- `ddbb-ask` restituisce anche la `confidence`, che qui NON si conta: si
  contano i byte delle entry, quello che il client inietta davvero.

I GATE (EXIT != 0 se uno cade) sono contratti, non la gara:
  G1  il corpus si parsa: la risposta giusta di ognuno dei 48 task e' un
      valore presente nel dump (soglia: 48 su 48). Se salta, il righello e'
      rotto, non i bracci;
  G2  ogni braccio risponde su ogni task (soglia: almeno 1 entry, 48/48);
  G3  il dump trova sempre (soglia: 48 su 48): e' la definizione di dump;
  G4  nessun braccio costa piu' del dump su nessun task (soglia: 0
      violazioni) — un lettore che spende piu' del contesto pieno non e' un
      lettore, e' un errore.

Uso:
    python strumenti/bench/baseline.py                    # fase 5, k=3
    python strumenti/bench/baseline.py --k 5
    python strumenti/bench/baseline.py --risultati <dir>
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import sqlite3
import sys
import tempfile

RADICE = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(RADICE, "python"))

DEFAULT_RISULTATI = os.path.join(RADICE, "gbench-study", "colab-risultati",
                                 "fase5", "results-fase5")

#: le parole che non portano segnale in una domanda inglese di questo banco.
#: Nessuna pretesa di essere uno stopword set completo: si dichiara corto.
STOPWORD = {
    "a", "an", "the", "of", "for", "to", "in", "on", "at", "is", "are", "was",
    "what", "which", "who", "whom", "whose", "my", "me", "i", "you", "your",
    "it", "its", "and", "or", "do", "does", "did", "be", "been", "with",
    "from", "by", "that", "this", "these", "those", "s", "please", "tell",
    "give", "there", "any", "have", "has", "had",
}


def byte_di(testo: str) -> int:
    return len(str(testo or "").encode("utf-8"))


def gettoni(testo: str) -> list[str]:
    """I termini di una stringa: minuscole, alfanumerici.

    Si spacca anche su `-`, `/`, `.` e `@` — che sono i separatori delle chiavi
    di questo banco (`secrets/password-aws`). Non e' un dettaglio: e' la stessa
    tokenizzazione che FTS5 fa da sola, e senza di essa BM25 non trova niente
    (misurato: 0/48 con i token interi, prima di questa riga).
    """
    return re.findall(r"[a-z0-9]+", str(testo or "").lower())


def termini_di(testo: str) -> list[str]:
    """I termini che portano segnale: i gettoni senza le stopword."""
    return [g for g in gettoni(testo) if g not in STOPWORD]


def riga_entry(chiave: str, valore: str) -> str:
    """La forma in cui una entry finisce nel prompt. Una, per tutti i bracci."""
    return f"{chiave}: {valore}\n"


def byte_entry(chiave: str, valore: str) -> int:
    return byte_di(riga_entry(chiave, valore))


# ----------------------------------------------------------------- il corpus

def leggi_corpus_e_task(cartella: str):
    """(entrate, task) dai result di gBench gia' salvati.

    Il corpus non e' un file a parte: e' il messaggio del braccio `context-full`,
    cioe' la stessa memoria che il modello ha davvero visto. Prenderlo da li' e'
    l'unico modo per non misurare un corpus inventato. Il grezzo pero' non entra
    nel repo (gbench-study/ e' gitignored), quindi la stessa cosa si rilegge
    dall'estratto committato: vedi `leggi_estratto`.
    """
    file = sorted(glob.glob(os.path.join(cartella, "*", "eval_*.json")))
    if not file:
        file = sorted(glob.glob(os.path.join(cartella, "eval_*.json")))
    if not file:
        raise SystemExit(f"ROSSO: nessun eval_*.json in {cartella}")

    entrate = None
    task = []
    visti = set()
    for percorso in file:
        with open(percorso, encoding="utf-8") as f:
            dato = json.load(f)
        for c in dato.get("sample_traces") or []:
            if c.get("category") != "context-full":
                continue
            testo = (c.get("messages") or [{}])[0].get("content") or ""
            testa, domanda = testo.rsplit("\n\n", 1)
            if entrate is None:
                entrate = []
                for riga in testa.split("\n")[1:]:      # la prima e' "Here are my notes:"
                    if not riga.strip():
                        continue
                    chiave, _, valore = riga.partition(": ")
                    entrate.append((chiave.strip(), valore.strip()))
            chiave_task = (domanda.strip(), (c.get("gold_answer") or "").strip())
            if chiave_task in visti:
                continue
            visti.add(chiave_task)
            task.append({"domanda": chiave_task[0], "gold": chiave_task[1],
                         "file": os.path.basename(percorso)})

    if entrate is None or not task:
        raise SystemExit("ROSSO: i result non contengono un braccio context-full")
    return entrate, task


# ---------------------------------------------------------------- i lettori

def braccio_dump(entrate, domande, k):
    """Il contesto pieno: tutte le entry, sempre. Recall 100% per costruzione."""
    testo = "".join(riga_entry(c, v) for c, v in entrate)
    return [[(c, v) for c, v in entrate] for _ in domande], [byte_di(testo)] * len(domande)


def braccio_bm25(entrate, domande, k):
    """Okapi BM25 scritto a mano: e' il RAG classico, senza dipendenze."""
    documenti = [gettoni(f"{c} {v}") for c, v in entrate]
    lunghezze = [len(d) for d in documenti]
    media = sum(lunghezze) / len(lunghezze)
    df: dict[str, int] = {}
    for d in documenti:
        for termine in set(d):
            df[termine] = df.get(termine, 0) + 1
    n = len(documenti)
    k1, b = 1.2, 0.75

    def idf(termine):
        frequenza = df.get(termine, 0)
        return math.log(1 + (n - frequenza + 0.5) / (frequenza + 0.5))

    risultati, byte = [], []
    for domanda in domande:
        termini = [t for t in set(termini_di(domanda))]
        punteggi = []
        for i, d in enumerate(documenti):
            conta: dict[str, int] = {}
            for termine in d:
                if termine in termini:
                    conta[termine] = conta.get(termine, 0) + 1
            if not conta:
                punteggi.append((0.0, i))
                continue
            somma = 0.0
            for termine, frequenza in conta.items():
                somma += idf(termine) * (
                    frequenza * (k1 + 1) /
                    (frequenza + k1 * (1 - b + b * lunghezze[i] / media)))
            punteggi.append((somma, i))
        punteggi.sort(key=lambda p: (-p[0], p[1]))
        scelte = [entrate[i] for punteggio, i in punteggi[:k] if punteggio > 0]
        risultati.append(scelte)
        byte.append(sum(byte_entry(c, v) for c, v in scelte))
    return risultati, byte


def braccio_fts5(entrate, domande, k):
    """SQLite FTS5: l'indice lessicale di un database che c'e' gia' ovunque."""
    con = sqlite3.connect(":memory:")
    con.execute("CREATE VIRTUAL TABLE note USING fts5(chiave, valore)")
    con.executemany("INSERT INTO note(chiave, valore) VALUES (?, ?)", entrate)
    risultati, byte = [], []
    for domanda in domande:
        termini = [t.replace('"', " ") for t in termini_di(domanda)]
        # FTS5 vuole una espressione: si mettono i termini in OR e si lascia
        # che sia il suo rank (bm25) a ordinarli.
        espressione = " OR ".join(f'"{t}"' for t in termini) or '""'
        try:
            righe = con.execute(
                "SELECT chiave, valore FROM note WHERE note MATCH ? "
                "ORDER BY rank LIMIT ?", (espressione, k)).fetchall()
        except sqlite3.OperationalError:
            righe = []
        scelte = [(c, v) for c, v in righe]
        risultati.append(scelte)
        byte.append(sum(byte_entry(c, v) for c, v in scelte))
    con.close()
    return risultati, byte


def _binario() -> str:
    """Il motore vero. Nessun download silenzioso: se manca, si dice."""
    for candidato in (os.environ.get("DDBB_BIN"),
                      os.path.join(RADICE, "mcp_server.exe"),
                      os.path.join(RADICE, "mcp_server")):
        if candidato and os.path.exists(candidato):
            return candidato
    raise SystemExit("ROSSO: nessun motore. Compila `make mcp_server` o punta "
                     "DDBB_BIN al binario: questo banco misura il prodotto vero, "
                     "non una sua imitazione in Python.")


def braccio_ddbb(entrate, domande, k, dai_termini: bool = False):
    """Il motore vero, sul filo MCP, col verbo che il modello usa in fase 5.

    `search` e non `ask`: `ask` e' la similarita' con una soglia (misurata: sulla
    domanda intera restituisce zero voci, perche' una domanda non somiglia a una
    chiave), mentre `search` e' la porta permissiva che il plugin documenta —
    namespace opzionale, maiuscole e separatori ignorati, un refuso tollerato —
    e con `with_values` porta anche il valore, che e' quello che il client
    inietta nel prompt.

    `dai_termini`: manda i termini contenuto invece della domanda intera. Non e'
    un favore a ddbb, e' la stessa riduzione che BM25 e FTS5 fanno da sole
    tokenizzando: senza questa riga si confronterebbe un motore di stringhe con
    due motori di termini, e la differenza sarebbe l'input, non l'architettura.
    Le due righe si stampano entrambe, cosi' si vede il prezzo della domanda
    intera.
    """
    from ddbb.cliente import Cliente            # noqa: E402  (dopo sys.path)

    risultati, byte = [], []
    with tempfile.TemporaryDirectory() as cartella:
        db = os.path.join(cartella, "baseline.db")
        with Cliente(binario=_binario(), db=db) as cliente:
            for chiave, valore in entrate:
                cliente.tool("put", key=chiave, value=valore)
            for domanda in domande:
                query = " ".join(termini_di(domanda)) if dai_termini else domanda
                risposta = cliente.tool("search", query=query, k=k,
                                        with_values=True, value_max=4096,
                                        byte_max=0)
                voci = risposta
                if isinstance(risposta, dict):
                    voci = risposta.get("matches") or risposta.get("risultati") or []
                scelte = [(str(v.get("key")), str(v.get("value") or ""))
                          for v in voci if isinstance(v, dict)]
                risultati.append(scelte)
                byte.append(sum(byte_entry(c, v) for c, v in scelte))
    return risultati, byte


# ------------------------------------------------------------------ il conto

BRACCI = [
    # (nome, funzione, deve rispondere sempre?)
    ("dump", braccio_dump, True),
    ("bm25", braccio_bm25, True),
    ("fts5", braccio_fts5, True),
    ("ddbb-termini", lambda e, d, k: braccio_ddbb(e, d, k, dai_termini=True), True),
    # questa riga NON e' un braccio: e' il prezzo della domanda intera, e che
    # resti senza risposta su meta' dei task e' il risultato (il "secondo
    # salto" che in fase 5 ha prodotto il prefill), non un guasto.
    ("ddbb-domanda", lambda e, d, k: braccio_ddbb(e, d, k, dai_termini=False), False),
]

#: le tre larghezze che si pubblicano: k=1 e' la domanda "basta un colpo?",
#: k=3 il valore di lavoro, k=5 il margine. Un numero che non e' qui non va in
#: BENCHMARK.md senza aggiungere un giro.
LARGHEZZE = (1, 3, 5)


def esegui(entrate, task, larghezze) -> dict:
    """La misura intera: {k: {braccio: {trovato: [0/1], byte: [int], voci: [int]}}}.

    Una sola funzione, cosi' il banco che stampa e l'estratto che si committa
    raccontano la stessa cosa (il difetto opposto — due letture che divergono —
    e' quello che ha reso bugiardo BENCHMARK.md una volta).
    """
    domande = [t["domanda"] for t in task]
    esito = {}
    for k in larghezze:
        esito[k] = {}
        for nome, funzione, _deve in BRACCI:
            risultati, byte = funzione(entrate, domande, k)
            if len(risultati) != len(task):
                raise SystemExit(
                    f"ROSSO: {nome} ha risposto {len(risultati)} volte a "
                    f"{len(task)} domande: il braccio non e' misurabile")
            esito[k][nome] = {
                "trovato": [1 if any(v.strip() == t["gold"] for _, v in scelte)
                            else 0 for scelte, t in zip(risultati, task)],
                "byte": byte,
                "voci": [len(scelte) for scelte in risultati],
            }
    return esito


def riassunto(esito, k, nome) -> dict:
    dato = esito[k][nome]
    task = len(dato["trovato"])
    return {
        "braccio": nome,
        "trovati": sum(dato["trovato"]),
        "task": task,
        "byte": sum(dato["byte"]),
        "byte_task": sum(dato["byte"]) / max(1, task),
        "voci_medie": sum(dato["voci"]) / max(1, task),
        "vuote": sum(1 for v in dato["voci"] if v == 0),
        "byte_per_trovato": (sum(dato["byte"]) / sum(dato["trovato"])
                             if sum(dato["trovato"]) else None),
    }


def estrai(esito, entrate, task, percorso) -> None:
    """L'estratto piccolo che si committa: il corpus, le domande, e i bit.

    Perche' anche il corpus: il grezzo di gBench non entra nel repo
    (`gbench-study/` e' gitignored), quindi senza queste 100 righe e queste 48
    domande — quattro kilobyte in tutto — la tabella di BENCHMARK.md si potrebbe
    ricontrollare nell'aritmetica ma non **rimisurare**, e un numero che non si
    puo' rimisurare e' racconto. Con il corpus dentro, `--da-estratto` rifa' il
    giro intero sul motore vero.
    """
    os.makedirs(os.path.dirname(percorso), exist_ok=True)
    dato = {
        "cose": {
            "entry_del_corpus": len(entrate),
            "byte_del_corpus": byte_di("".join(riga_entry(c, v) for c, v in entrate)),
            "task": len(task),
            "larghezze": list(esito.keys()),
            "bracci": [nome for nome, _, _ in BRACCI],
            "fonte": os.path.relpath(DEFAULT_RISULTATI, RADICE),
        },
        "corpus": [[c, v] for c, v in entrate],
        "domande": [{"domanda": t["domanda"], "gold": t["gold"]} for t in task],
        "misure": {
            str(k): {nome: esito[k][nome] for nome, _, _ in BRACCI}
            for k in esito
        },
    }
    with open(percorso, "w", encoding="utf-8") as f:
        json.dump(dato, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print(f"estratto: {percorso} ({os.path.getsize(percorso)} byte)")


def leggi_estratto(percorso):
    """(entrate, task, estratto) dal file committato: nessun grezzo, nessuna GPU."""
    if not os.path.isfile(percorso):
        raise SystemExit(
            f"ROSSO: manca l'estratto {percorso}. Serve il grezzo di gBench per "
            f"rigenerarlo (python strumenti/bench/baseline.py --estrai).")
    with open(percorso, encoding="utf-8") as f:
        estratto = json.load(f)
    entrate = [(c, v) for c, v in estratto["corpus"]]
    task = [{"domanda": d["domanda"], "gold": d["gold"]} for d in estratto["domande"]]
    if len(entrate) != estratto["cose"]["entry_del_corpus"]:
        raise SystemExit("ROSSO: l'estratto dichiara "
                         f"{estratto['cose']['entry_del_corpus']} entry e ne porta "
                         f"{len(entrate)}")
    return entrate, task, estratto


def confronta(esito, estratto) -> int:
    """Il verdetto vero: la misura di oggi e' quella committata, byte per byte?

    Deterministica per costruzione (stesso corpus, stesso motore, nessun
    modello), quindi non c'e' tolleranza: una divergenza e' un cambiamento del
    prodotto o del banco, e va dichiarata in una riga di BENCHMARK.md, non
    assorbita da un margine.
    """
    problemi = 0
    for k in sorted(estratto["misure"], key=int):
        if str(k) not in {str(x) for x in esito}:
            print(f"  [X] k={k} e' nell'estratto ma non nella misura di oggi")
            problemi += 1
            continue
        for braccio, atteso in estratto["misure"][k].items():
            oggi = esito[int(k)].get(braccio)
            if oggi is None:
                print(f"  [X] {braccio} k={k}: misurato nell'estratto, assente oggi")
                problemi += 1
                continue
            for campo in ("trovato", "byte", "voci"):
                if oggi[campo] != atteso[campo]:
                    diversi = sum(1 for a, b in zip(oggi[campo], atteso[campo])
                                  if a != b) or abs(len(oggi[campo])
                                                    - len(atteso[campo]))
                    print(f"  [X] {braccio} k={k}: {campo} diverso su "
                          f"{diversi}/{len(atteso[campo])} domande")
                    problemi += 1
    return problemi


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="a parita' di byte: chi porta l'entry giusta?")
    ap.add_argument("--risultati", default=DEFAULT_RISULTATI,
                    help="cartella dei result gBench (default: fase 5)")
    ap.add_argument("--k", type=int, default=3, help="entry per braccio (default 3)")
    ap.add_argument("--estrai", action="store_true",
                    help="scrive l'estratto in verdetti/baseline.json (tutte le "
                         "larghezze di LARGHEZZE)")
    ap.add_argument("--da-estratto", action="store_true",
                    help="misura il corpus e le domande COMMITTATI, senza il "
                         "grezzo di gBench (quello che fa la CI)")
    ap.add_argument("--confronta", action="store_true",
                    help="con --da-estratto: la misura di oggi deve coincidere "
                         "col committato, byte per byte")
    args = ap.parse_args(argv)
    if args.k < 1:
        raise SystemExit("ROSSO: --k deve essere almeno 1")

    percorso_estratto = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "verdetti", "baseline.json")
    estratto = None
    if args.da_estratto:
        entrate, task, estratto = leggi_estratto(percorso_estratto)
    else:
        entrate, task = leggi_corpus_e_task(args.risultati)
    valori = {v.strip() for _, v in entrate}

    print(f"corpus: {len(entrate)} entry, "
          f"{byte_di(''.join(riga_entry(c, v) for c, v in entrate))} byte")
    print(f"task:   {len(task)} domande")
    print()

    errori = 0
    # G1 — il righello: la risposta giusta e' un valore del corpus, per tutti.
    mancanti = [t for t in task if t["gold"] not in valori]
    if mancanti:
        errori += 1
        print(f"ROSSO [G1] {len(mancanti)} risposte giuste non sono nel corpus "
              f"(soglia 0 su {len(task)}) — il righello e' rotto, non i bracci")
        for t in mancanti[:3]:
            print(f"     gold={t['gold']!r} domanda={t['domanda']!r}")

    esito = esegui(entrate, task,
                   LARGHEZZE if (args.estrai or args.confronta) else (args.k,))

    # G2 — ogni braccio che deve rispondere, risponde.
    for k, per_braccio in esito.items():
        for nome, _f, deve in BRACCI:
            vuote = sum(1 for v in per_braccio[nome]["voci"] if v == 0)
            if vuote and deve:
                errori += 1
                print(f"ROSSO [G2] {nome} (k={k}): {vuote} domande senza nessuna "
                      f"entry (soglia 0)")
            elif vuote:
                print(f"nota: {nome} (k={k}) resta senza entry su {vuote}/"
                      f"{len(task)} domande — e' il prezzo dichiarato della "
                      f"domanda intera")

    for k in esito:
        # G3 — il dump trova sempre: e' la definizione.
        dump = riassunto(esito, k, "dump")
        if dump["trovati"] != len(task):
            errori += 1
            print(f"ROSSO [G3] il dump trova {dump['trovati']}/{len(task)} "
                  f"(soglia {len(task)}): nel corpus non ci sono tutte le risposte")
        # G4 — nessun braccio costa piu' del dump, su nessun task.
        for i, t in enumerate(task):
            for nome, _f, _d in BRACCI[1:]:
                if esito[k][nome]["byte"][i] > esito[k]["dump"]["byte"][i]:
                    errori += 1
                    print(f"ROSSO [G4] {nome} (k={k}) costa piu' del dump sul "
                          f"task {i + 1} (soglia: mai sopra)")

        print(f"--- k = {k}"
              f"{'  (la riga che si pubblica)' if k == 3 else ''}")
        print(f"{'braccio':<13} {'trovati':>9} {'byte/task':>10} "
              f"{'voci medie':>11} {'byte per trovato':>17}")
        for nome, _f, _d in BRACCI:
            m = riassunto(esito, k, nome)
            per_trovato = ("assente" if m["byte_per_trovato"] is None
                           else f"{m['byte_per_trovato']:.1f}")
            print(f"{nome:<13} {m['trovati']:>5}/{m['task']:<3} "
                  f"{m['byte_task']:>10.0f} {m['voci_medie']:>11.2f} "
                  f"{per_trovato:>17}")
        print()

    # il confronto che conta: a parita' di verita' portate, quanto costa.
    for k in esito:
        dump = riassunto(esito, k, "dump")
        trovati = dump["trovati"]
        for nome, _f, _d in BRACCI[1:]:
            m = riassunto(esito, k, nome)
            if m["trovati"] == trovati and trovati:
                risparmio = 100.0 * (1 - m["byte"] / dump["byte"])
                print(f"k={k}: {nome} porta la verita' in {m['trovati']}/"
                      f"{m['task']} spendendo {m['byte_task']:.0f} byte per task "
                      f"(risparmia il {risparmio:.0f}% dei byte del dump)")

    if args.estrai:
        estrai(esito, entrate, task, percorso_estratto)

    if args.confronta:
        if estratto is None:
            raise SystemExit("ROSSO: --confronta ha senso solo con --da-estratto")
        print("--- la misura di oggi contro il committato")
        diversi = confronta(esito, estratto)
        errori += diversi
        if not diversi:
            print("  [ok] stessa verita', stessi byte, stesse voci: il banco e il "
                  "prodotto dicono ancora quello che BENCHMARK.md pubblica")

    if errori:
        print(f"\nROSSO: {errori} contratti rotti — il numero qui sopra non si "
              f"pubblica")
        return 1
    print("\nVERDE: i quattro contratti tengono; la classifica e' una misura, "
          "non un verdetto")
    return 0


if __name__ == "__main__":
    sys.exit(main())
