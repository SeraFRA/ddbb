# -*- coding: utf-8 -*-
"""censimento-uso.py — quanto e come abbiamo usato la nostra memoria.

I numeri della sezione "How we use it ourselves" del README non sono un
racconto: escono da qui, dal giornale della sessione del client (Vibe) e dal
motore stesso. Questo strumento li rifa', e se non tornano si vede.

Cosa legge (nessuna rete, nessun db aperto: solo file):
  <sessione>/meta.json      durata, titolo, token di contesto
  <sessione>/chunks/*.json  le attivita': ogni chiamata di strumento con i
                            suoi argomenti, i messaggi, le notifiche
  <sessione>/journal/*.jsonl  le azioni e i loro risultati (dedup)

Per il motore, i due numeri che non stanno qui si leggono dal vivo con
`audit` e `prefetch_stat` (MCP): voci vive, byte, colpi del prefetcher.

Uso:
    python strumenti/censimento-uso.py [cartella-sessione]

Senza argomento prende la sessione piu' recente sotto ~/.vibe/logs/session/
unified/. Stampa anche le righe da incollare nel README quando cambiano.
"""

from __future__ import annotations

import collections
import glob
import json
import os
import sys


def cartella_sessione(argomento: str | None) -> str:
    if argomento:
        return argomento
    base = os.path.expanduser("~/.vibe/logs/session/unified")
    candidate = [d for d in glob.glob(base + "/*") if os.path.isdir(d)]
    if not candidate:
        raise SystemExit(f"nessuna sessione sotto {base}")
    return max(candidate, key=lambda d: os.path.getmtime(
        os.path.join(d, "meta.json")) if os.path.isfile(
            os.path.join(d, "meta.json")) else 0)


def leggi_chunks(cartella: str) -> list:
    """Tutte le attivita' della sessione, una volta sola.

    I file si sovrappongono (sono pagine di contesto, non un log): la chiave
    di deduplica e' (istante, tipo, impronta del contenuto). La data da sola
    non basta — due chiamate nello stesso millisecondo esistono."""
    visti, attivita = set(), []
    for f in glob.glob(os.path.join(cartella, "chunks", "*.json")):
        try:
            dato = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(dato, list):
            continue
        for it in dato:
            if not isinstance(it, dict):
                continue
            impronta = json.dumps(it, sort_keys=True, ensure_ascii=False)
            chiave = (it.get("createdAt"), it.get("type"), it.get("role"),
                      hash(impronta))
            if chiave in visti:
                continue
            visti.add(chiave)
            attivita.append(it)
    return attivita


def censimento(attivita: list) -> dict:
    chiamate = collections.Counter()   # strumento -> quante volte
    utenti, assistenti = set(), set()
    scritture, cancellate = collections.Counter(), set()
    istanti = []
    for it in attivita:
        t = it.get("createdAt")
        if isinstance(t, int):
            istanti.append(t)
        if it.get("type") == "message" and it.get("role") == "user":
            utenti.add(it.get("id"))
        if it.get("type") == "message" and it.get("role") == "assistant":
            assistenti.add(it.get("id"))
        det = it.get("detail") or {}
        if not isinstance(det, dict):
            continue
        disp = det.get("display") or {}
        nome = disp.get("message") or disp.get("summary")
        argomenti = det.get("input")
        if nome and isinstance(argomenti, dict):
            chiamate[nome] += 1
            chiave = argomenti.get("chiave")
            if isinstance(chiave, str):
                if nome.endswith("put"):
                    scritture[chiave] += 1
                elif nome.endswith("del"):
                    cancellate.add(chiave)
    memoria = {k: v for k, v in chiamate.items()
               if k.startswith("mcp_motore") or k.split(".")[0] in (
                   "put", "get", "del", "salva", "chiedi", "intervallo",
                   "presente", "audit", "avanza", "prefetch_stat", "sbircia",
                   "tutto_di", "quanti", "cerca", "apri", "ricorda")}
    return {
        "chiamate_totali": sum(chiamate.values()),
        "memoria": memoria,
        "memoria_totale": sum(memoria.values()),
        "turni_umano": len(utenti),
        "messaggi_assistente": len(assistenti),
        "scritture": scritture,
        "cancellate": cancellate,
        "dal": min(istanti) if istanti else None,
        "al": max(istanti) if istanti else None,
    }


def main() -> int:
    sessione = cartella_sessione(sys.argv[1] if len(sys.argv) > 1 else None)
    attivita = leggi_chunks(sessione)
    if not attivita:
        raise SystemExit(f"nessuna attivita' in {sessione}/chunks")
    c = censimento(attivita)

    meta = {}
    percorso_meta = os.path.join(sessione, "meta.json")
    if os.path.isfile(percorso_meta):
        meta = json.load(open(percorso_meta, encoding="utf-8"))

    print(f"sessione: {os.path.basename(sessione)}")
    if c["dal"] and c["al"]:
        import datetime
        a = datetime.datetime.fromtimestamp(c["dal"] / 1000, datetime.UTC)
        b = datetime.datetime.fromtimestamp(c["al"] / 1000, datetime.UTC)
        print(f"  dal {a:%Y-%m-%d %H:%M} al {b:%Y-%m-%d %H:%M} UTC "
              f"({(b - a).total_seconds() / 86400.0:.1f} giorni)")
    print(f"  turni dell'umano: {c['turni_umano']}  "
          f"messaggi assistente: {c['messaggi_assistente']}")
    if "context_tokens" in meta:
        print(f"  contesto dichiarato: {meta['context_tokens']} token")
    print(f"  chiamate di strumento: {c['chiamate_totali']}, "
          f"di cui memoria {c['memoria_totale']} "
          f"({100.0 * c['memoria_totale'] / max(1, c['chiamate_totali']):.1f}%)")
    for k, v in sorted(c["memoria"].items(), key=lambda x: -x[1]):
        print(f"    {v:5d}  {k}")
    scritture = c["scritture"]
    print(f"  chiavi distinte scritte: {len(scritture)} "
          f"({sum(scritture.values())} scritture), "
          f"cancellate: {len(c['cancellate'])}, "
          f"mai cancellate: {len([k for k in scritture if k not in c['cancellate']])}")
    if scritture:
        print("  le piu' riscritte:")
        for k, v in scritture.most_common(5):
            print(f"    {v:3d} volte  {k}")
    print("\nDal motore vivo (MCP): audit -> voci vive e coerenti; "
          "prefetch_stat -> parcheggiate, colpi, byte.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
