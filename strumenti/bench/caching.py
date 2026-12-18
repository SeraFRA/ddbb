#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""caching.py — la baseline del PROMPT CACHING della fase 13: MISURATA, non stimata.

PERCHE' ESISTE. La fase 13 (500 task, tre modelli) aggiunge una baseline che
nessuna fase aveva: quanto costa il prompt, e quando il prompt caching la
ripaga. Non si stima: si misura sui prompt che il banco costruisce Davvero,
riusando le STESSE funzioni del plugin di corsa (`banco/ddbb_baseline.py`).
Un gate interno prova che la costruzione qui e' identica a quella del plugin
per OGNI task e OGNI braccio, cosi' i byte misurati qui sono i byte che il
modello legge la'.

LE TRE MISURE (dichiarate in didattica/preregistrazione-fase13.md §4)
  (a) byte iniettati per task, per braccio: i byte UTF-8 del messaggio utente
      (testa + note + domanda). Per `ddbb` le note non sono iniettate: il
      prompt e' la sola lezione di layout.
  (b) frazione di domande consecutive il cui prefisso e' DAVVERO identico:
      il prompt e' `testa + domanda`, e due task consecutivi contano come
      «prefisso identico» se le loro TESTE sono byte-identiche. Si misura in
      due condizioni: ordine FISSO (quello che la fixture e i lettori
      producono) e ordine MESCOLATO (una permutazione diversa per ogni task,
      seme dichiarato) — perche' se il banco mescola la cache non prende.
      Insieme alla frazione si pubblica il prefisso comune (LCP) in byte fra
      prompt consecutivi: e' la grandezza che una cache reale riuserebbe.
  (c) costo per task, DUE colonne: prezzo pieno e prezzo cachato, con la
      formula qui sotto e i parametri IN TESTA AL FILE.

I PARAMETRI SONO IN TESTA AL FILE, non stimati a posteriori:
  PREZZO_1M      USD per 1M token di input. Parametro di SCENARIO, non la
                 tariffa di un provider specifico.
  SCONTO_CACHE   sconto sui token in cache (0.50 = 50%).
  BYTE_PER_TOKEN convenzione per stimare i token dai byte: i BYTE si misurano,
                 i token sono una stima dichiarata.
  formula:  token = byte / BYTE_PER_TOKEN
            costo_pieno   = token x PREZZO_1M / 1e6
            costo_cachato = (token - token_in_cache) x PREZZO_1M / 1e6
                            + token_in_cache x PREZZO_1M x (1 - SCONTO_CACHE) / 1e6
            con token_in_cache = LCP col prompt precedente / BYTE_PER_TOKEN.

RISERVA ONESTA (dichiarata prima): (b) e (c) misurano il PRESUPPOSTO del
prompt caching sui prompt del banco, non l'hit rate effettivo di vllm, che
lavora a blocchi di token con una politica LRU tutta sua.

USO
  python strumenti/bench/caching.py --estrai      # scrive verdetti/fase13-caching.json
  python strumenti/bench/caching.py --confronta   # ricalcola col motore vero e confronta
  python strumenti/bench/caching.py               # stampa la tabella e basta

Serve il motore vero per il braccio `ddbb-prefill` (DDBB_BIN, o mcp_server
compilato in radice): le sue scelte si committano nell'estratto, cosi' il
gate in `verdetti.py` puo' ricalcolare tutto SENZA motore, come gia' si fa
per il lettore semantico. La taglia e' quella della fase 13:
DDBB_TASK_PER_TIPO=167 DDBB_TASK_TOTALI=500 (default di questo strumento).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(os.path.dirname(QUI))
sys.path.insert(0, os.path.join(RADICE, "banco"))
sys.path.insert(0, QUI)

# ----------------------------------------------------- i parametri, in testa
#: USD per 1M token di input: parametro di scenario, NON una tariffa reale.
PREZZO_1M = 0.15
#: sconto sui token in cache: parametro dichiarato in preregistrazione §4.
SCONTO_CACHE = 0.50
#: convenzione byte->token: i byte si misurano, i token si stimano cosi'.
BYTE_PER_TOKEN = 4
#: il seme della condizione «ordine mescolato»: SEME della fixture + 1.
SEME_MESCOLANZA_OFFSET = 1

#: i cinque bracci, NELLO STESSO ORDINE del plugin e della fase 12.
BRACCI = ["context-full", "ddbb", "bm25", "fts5", "ddbb-prefill"]

#: la taglia della fase 13, dichiarata in preregistrazione §2.
TASK_PER_TIPO_FASE13 = "167"
TASK_TOTALI_FASE13 = "500"

ESTRATTO = os.path.join(QUI, "verdetti", "fase13-caching.json")

#: tolleranza sui float ricalcolati (somme IEEE nello stesso ordine: e' una
#: assurance, non un margine che assorbe divergenze vere).
TOLLERANZA_FLOAT = 1e-12


def _binario() -> str:
    """Il motore vero. Nessun download silenzioso: se manca, si dice."""
    for candidato in (os.environ.get("DDBB_BIN"),
                      os.path.join(RADICE, "mcp_server.exe"),
                      os.path.join(RADICE, "mcp_server")):
        if candidato and os.path.exists(candidato):
            return candidato
    raise SystemExit("ROSSO: nessun motore. Compila `make mcp_server` o punta "
                     "DDBB_BIN al binario: le scelte di ddbb-prefill si "
                     "misurano sul prodotto vero, non su una imitazione.")


def _lcp_byte(a: str, b: str) -> int:
    """Il prefisso comune piu' lungo fra due stringhe, misurato in BYTE."""
    ba, bb = a.encode("utf-8"), b.encode("utf-8")
    n = min(len(ba), len(bb))
    i = 0
    while i < n and ba[i] == bb[i]:
        i += 1
    return i


def _testa_da_note(braccio, note, plugin, lettori):
    """La testa del prompt (tutto prima della domanda) data la lista delle
    note iniettate. UNA fonte dentro questo strumento; il gate
    `verifica_equivalenza` prova che e' la stessa del plugin."""
    if braccio == "context-full":
        return ("Here are my notes:\n"
                + "\n".join(f"{k}: {v}" for k, v in note) + "\n\n")
    if braccio == "ddbb":
        return plugin.LEZIONE_LAYOUT
    return plugin.TESTA_LETTORE + lettori.rendi(note) + "\n"


def _importa():
    """La fixture, il plugin e i lettori: una fonte sola per tutto."""
    import ddbb_memory as fixture
    import ddbb_baseline as plugin
    import lettori
    return fixture, plugin, lettori


def _scelte_prefill_dal_filo(fixture, plugin, fatti, task):
    """Le scelte del braccio ddbb-prefill sul filo VERO (modo small, lessico
    del banco: lo imposta FiloMcp da banco/lessico-bench.tsv)."""
    filo = fixture.FiloMcp(_binario(), modo="small")
    try:
        for chiave, valore in fatti:
            filo.tool(plugin.VERBO_SCRITTURA, {"key": chiave, "value": valore})
        conteggio: dict = {}
        scelte = [plugin._leggi_ddbb(filo, t["q"], plugin.K, conteggio)
                  for t in task]
        print(f"[caching] ddbb-prefill dal filo: {conteggio.get('voci', 0)} "
              f"voci, {conteggio.get('troncate', 0)} troncate, "
              f"{conteggio.get('silenzi', 0)} silenzi", flush=True)
        return scelte
    finally:
        filo.chiudi()


def _scelte_prefill_da_estratto(estratto, fatti):
    """Le scelte committate, riscoperte sul corpus: il gate senza motore."""
    valori = dict(fatti)
    scelte = []
    for chiavi in estratto["scelte_ddbb_prefill"]:
        riga = []
        for chiave in chiavi:
            if chiave not in valori:
                raise SystemExit(f"ROSSO: l'estratto committato una chiave "
                                 f"{chiave!r} che il corpus non ha")
            riga.append((chiave, valori[chiave]))
        scelte.append(riga)
    return scelte


def _costruzione(fixture, plugin, lettori, fatti, task, scelte_prefill):
    """Per ogni task, per ogni braccio: (note, testa, domanda) nell'ordine
    FISSO. Le note di bm25/fts5 si calcolano qui una volta sola."""
    per_task = []
    for i, t in enumerate(task):
        domanda = fixture._domanda(t["q"])
        per = {}
        for braccio in BRACCI:
            if braccio == "context-full":
                note = list(fatti)
            elif braccio == "ddbb":
                note = []
            elif braccio == "bm25":
                note = lettori.bm25_topk(fatti, t["q"], plugin.K)
            elif braccio == "fts5":
                note = lettori.fts5_topk(fatti, t["q"], plugin.K)
            else:
                note = list(scelte_prefill[i])
            per[braccio] = (note, _testa_da_note(braccio, note, plugin,
                                                 lettori), domanda)
        per_task.append(per)
    return per_task


def verifica_equivalenza(fixture, plugin, fatti, task, per_task,
                         scelte_prefill):
    """IL GATE: la costruzione di caching.py deve essere la STESSA di
    `plugin._campioni`, per OGNI task e OGNI braccio. Se un separatore
    divergesse, i byte misurati qui non sarebbero quelli della corsa — e
    questo gate si ferma invece di pubblicare un'illusione."""
    chiamate = iter(scelte_prefill)

    def lettore_lookup(domanda, k):
        return next(chiamate)

    campioni = plugin._campioni(fatti, task, [], lettore_lookup)
    attesi = len(task) * len(BRACCI)
    if len(campioni) != attesi:
        raise SystemExit(f"ROSSO: il plugin ha costruito {len(campioni)} "
                         f"campioni, attesi {attesi}")
    controllati = 0
    for i, per in enumerate(per_task):
        for j, braccio in enumerate(BRACCI):
            messages, _gold, meta = campioni[i * len(BRACCI) + j]
            if meta.get("category") != braccio:
                raise SystemExit(f"ROSSO: all'indice {i * len(BRACCI) + j} il "
                                 f"plugin mette {meta.get('category')!r} e non "
                                 f"{braccio!r}: l'ordine dei bracci e' un "
                                 f"contratto, non un gusto")
            content_plugin = messages[0]["content"]
            _note, testa, domanda = per[braccio]
            if testa + domanda != content_plugin:
                raise SystemExit(f"ROSSO: task {i} braccio {braccio}: il "
                                 f"prompt ricostruito qui diverge da quello "
                                 f"del plugin. I byte misurati non sarebbero "
                                 f"quelli della corsa.")
            controllati += 1
    return controllati


def _misure_sequenza(content, teste, con_lista_byte):
    """(a)(b)(c) su una sequenza di prompt, nell'ordine di sottomissione."""
    n = len(content)
    byte_task = [len(c.encode("utf-8")) for c in content]
    lcp = [_lcp_byte(content[i - 1], content[i]) for i in range(1, n)]
    identiche = sum(1 for i in range(1, n) if teste[i - 1] == teste[i])
    coppie = n - 1
    pieno, cachato = [], []
    for i in range(n):
        token = byte_task[i] / BYTE_PER_TOKEN
        token_cache = (lcp[i - 1] if i else 0) / BYTE_PER_TOKEN
        pieno.append(token * PREZZO_1M / 1e6)
        cachato.append((token - token_cache) * PREZZO_1M / 1e6
                       + token_cache * PREZZO_1M * (1 - SCONTO_CACHE) / 1e6)
    misure = {
        "task": n,
        "byte_medi_per_task": sum(byte_task) / n,
        "byte_min_per_task": min(byte_task),
        "byte_max_per_task": max(byte_task),
        "coppie_consecutive": coppie,
        "coppie_prefisso_identico": identiche,
        "frazione_prefisso_identico": (identiche / coppie) if coppie else 0.0,
        "lcp_medio_byte": (sum(lcp) / len(lcp)) if lcp else 0.0,
        "lcp_byte_per_coppia": lcp,
        "costo_pieno_medio_usd": sum(pieno) / n,
        "costo_cachato_medio_usd": sum(cachato) / n,
    }
    if con_lista_byte:
        misure["byte_per_task"] = byte_task
    return misure


def misura(fixture, plugin, lettori, fatti, task, scelte_prefill):
    """L'estratto intero: costruzione, gate di equivalenza, (a)(b)(c)."""
    per_task = _costruzione(fixture, plugin, lettori, fatti, task,
                            scelte_prefill)
    controllati = verifica_equivalenza(fixture, plugin, fatti, task, per_task,
                                       scelte_prefill)
    print(f"[caching] gate di equivalenza col plugin: {controllati} prompt "
          f"identici su {controllati}", flush=True)

    seme_mesc = fixture.SEME + SEME_MESCOLANZA_OFFSET
    bracci = {}
    for braccio in BRACCI:
        # condizione FISSA: l'ordine che la fixture e i lettori producono
        content_f = [per[braccio][1] + per[braccio][2] for per in per_task]
        teste_f = [per[braccio][1] for per in per_task]
        # condizione MESCOLATA: una permutazione diversa per OGNI task, seme
        # dichiarato — se il banco mescola le note la cache non prende.
        rng = random.Random(seme_mesc)
        content_m, teste_m = [], []
        for per in per_task:
            note, testa, domanda = per[braccio]
            note_m = list(note)
            rng.shuffle(note_m)
            testa_m = _testa_da_note(braccio, note_m, plugin, lettori)
            teste_m.append(testa_m)
            content_m.append(testa_m + domanda)
        fisso = _misure_sequenza(content_f, teste_f, con_lista_byte=True)
        mescolato = _misure_sequenza(content_m, teste_m, con_lista_byte=False)
        # i byte per task non dipendono dall'ordine delle note: lo si verifica
        # invece di supporlo (stesse righe, altro ordine = stessi byte).
        if fisso["byte_per_task"] != [
                len(c.encode("utf-8")) for c in content_m]:
            raise SystemExit(f"ROSSO: {braccio}: i byte per task cambiano "
                             f"fra ordine fissato e mescolato: la misura (a) "
                             f"non sarebbe unica")
        bracci[braccio] = {"fissato": fisso, "mescolato": mescolato}

    return {
        "fase": "fase13-caching",
        "descrizione": "baseline del prompt caching della fase 13: byte "
                       "iniettati, prefissi identici (ordine fissato e "
                       "mescolato), costo pieno e cachato per task",
        "parametri": {"PREZZO_1M": PREZZO_1M, "SCONTO_CACHE": SCONTO_CACHE,
                      "BYTE_PER_TOKEN": BYTE_PER_TOKEN,
                      "SEME_MESCOLANZA": seme_mesc},
        "seme": fixture.SEME,
        "taglia": {"TASK_PER_TIPO": int(TASK_PER_TIPO_FASE13),
                   "DDBB_TASK_TOTALI": int(TASK_TOTALI_FASE13),
                   "task": len(task), "fatti": len(fatti), "K": plugin.K},
        "gate_equivalenza_plugin": controllati,
        "bracci": bracci,
        "scelte_ddbb_prefill": [[k for k, _v in scelte] for scelte
                                in scelte_prefill],
    }


def confronta(oggi, committato):
    """Il verdetto: la misura di oggi e' quella committata, numero per numero.

    Deterministica per costruzione (stesso corpus, stessi lettori, stesso
    motore), quindi non c'e' tolleranza sulle liste e sui conteggi; sui float
    c'e' la sola assurance di TOLLERANZA_FLOAT, dichiarata in testa.
    Ritorna (messaggi_dei_problemi, controlli_effectuati).
    """
    messaggi = []
    controllati = 0

    def confronta_val(percorso, a, b):
        nonlocal controllati
        controllati += 1
        if isinstance(a, float) or isinstance(b, float):
            if abs(float(a) - float(b)) > TOLLERANZA_FLOAT:
                messaggi.append(f"{percorso}: oggi {a!r}, committato {b!r}")
        elif a != b:
            messaggi.append(f"{percorso}: oggi {a!r}, committato {b!r}")

    for campo in ("parametri", "seme", "taglia", "gate_equivalenza_plugin"):
        confronta_val(campo, oggi.get(campo), committato.get(campo))
    controllati += 1
    if oggi.get("scelte_ddbb_prefill") != committato.get("scelte_ddbb_prefill"):
        messaggi.append("scelte_ddbb_prefill: le scelte del motore di oggi "
                        "divergono da quelle committate")
    for braccio in BRACCI:
        for condizione in ("fissato", "mescolato"):
            a = (oggi.get("bracci") or {}).get(braccio, {}).get(condizione)
            b = (committato.get("bracci") or {}).get(braccio, {}).get(condizione)
            if a is None or b is None:
                messaggi.append(f"{braccio}/{condizione}: assente oggi o "
                                f"nell'estratto")
                continue
            for campo in b:
                if campo not in a:
                    messaggi.append(f"{braccio}/{condizione}/{campo}: "
                                    f"manca oggi")
                    continue
                confronta_val(f"{braccio}/{condizione}/{campo}", a[campo],
                              b[campo])
    return messaggi, controllati


def stampa_tabella(dato):
    """La tabella che si legge: (a) byte, (b) prefissi, (c) due prezzi."""
    p = dato["parametri"]
    print(f"\nparametri dichiarati: PREZZO_1M={p['PREZZO_1M']} USD, "
          f"SCONTO_CACHE={p['SCONTO_CACHE']}, BYTE_PER_TOKEN="
          f"{p['BYTE_PER_TOKEN']}, SEME_MESCOLANZA={p['SEME_MESCOLANZA']}")
    print(f"taglia: {dato['taglia']['task']} task, "
          f"{dato['taglia']['fatti']} fatti, K={dato['taglia']['K']}\n")
    for braccio in BRACCI:
        f = dato["bracci"][braccio]["fissato"]
        m = dato["bracci"][braccio]["mescolato"]
        print(f"{braccio:<14} byte/task={f['byte_medi_per_task']:>8.1f}  "
              f"prefisso identico: fisso {f['coppie_prefisso_identico']}/"
              f"{f['coppie_consecutive']} ({f['frazione_prefisso_identico']:.3f})"
              f"  mescolato {m['coppie_prefisso_identico']}/"
              f"{m['coppie_consecutive']} ({m['frazione_prefisso_identico']:.3f})"
              f"  LCP medio fisso {f['lcp_medio_byte']:.0f} B")
        print(f"{'':<14} costo/task pieno {f['costo_pieno_medio_usd']:.6f} USD"
              f"  cachato (fisso) {f['costo_cachato_medio_usd']:.6f} USD"
              f"  cachato (mescolato) {m['costo_cachato_medio_usd']:.6f} USD")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="baseline del prompt caching")
    ap.add_argument("--estrai", action="store_true",
                    help="scrive verdetti/fase13-caching.json (col motore vero)")
    ap.add_argument("--confronta", action="store_true",
                    help="ricalcola col motore vero e confronta coll'estratto")
    ap.add_argument("--senza-motore", dest="senza_motore",
                    action="store_true",
                    help="ricalcola dalle scelte committate (il giro del gate "
                         "in verdetti.py): senza il filo, senza GPU")
    args = ap.parse_args(argv)

    os.environ.setdefault("DDBB_TASK_PER_TIPO", TASK_PER_TIPO_FASE13)
    os.environ.setdefault("DDBB_TASK_TOTALI", TASK_TOTALI_FASE13)
    fixture, plugin, lettori = _importa()
    fatti = [(k, v) for k, v in fixture._genera_fatti()]
    task = fixture._genera_task(fatti, random.Random(fixture.SEME))
    print(f"[caching] {len(task)} task x {len(BRACCI)} bracci, "
          f"{len(fatti)} fatti, K={plugin.K}, seme {fixture.SEME}", flush=True)

    if args.senza_motore:
        if not os.path.isfile(ESTRATTO):
            raise SystemExit(f"ROSSO: manca {ESTRATTO}: il giro senza motore "
                             f"legge le scelte committate")
        with open(ESTRATTO, encoding="utf-8") as f:
            committato = json.load(f)
        scelte = _scelte_prefill_da_estratto(committato, fatti)
    else:
        scelte = _scelte_prefill_dal_filo(fixture, plugin, fatti, task)

    oggi = misura(fixture, plugin, lettori, fatti, task, scelte)
    stampa_tabella(oggi)

    if args.estrai:
        os.makedirs(os.path.dirname(ESTRATTO), exist_ok=True)
        with open(ESTRATTO, "w", encoding="utf-8") as f:
            json.dump(oggi, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        print(f"\nestratto: {ESTRATTO} ({os.path.getsize(ESTRATTO)} byte)")
    if args.confronta:
        if not os.path.isfile(ESTRATTO):
            raise SystemExit(f"ROSSO: manca {ESTRATTO}: prima si estrae")
        with open(ESTRATTO, encoding="utf-8") as f:
            committato = json.load(f)
        messaggi, _controllati = confronta(oggi, committato)
        for messaggio in messaggi:
            print(f"  [X] {messaggio}")
        if messaggi:
            print(f"\nROSSO: {len(messaggi)} divergenze coll'estratto "
                  f"committato")
            return 1
        print("\nVERDE: la misura di oggi e' quella committata, numero per "
              "numero")
    return 0


if __name__ == "__main__":
    sys.exit(main())
