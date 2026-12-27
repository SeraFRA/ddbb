#!/usr/bin/env python3
"""conta-prefetch.py: il prefetch serve, sul lavoro vero? [P16]

Legge le trascrizioni che Claude Code tiene in locale e conta, messaggio per
messaggio, le note che l'hook ha messo davanti al modello e quelle che il
modello ha poi aperto con `get` o `open`. Le note portate dall'associazione
imparata [P13] (`learned`) si contano a parte: sono il numero che interessa.

COSA NON DICE, e va letto prima dei numeri:
- «aperta» non vuol dire utile, e «non aperta» non vuol dire inutile: una nota
  corta arriva intera e non c'e' motivo di aprirla;
- l'associazione impara solo dai turni con almeno DUE note diverse lette: la
  prima riga da guardare e' quella, perche' senza quei turni non c'e' niente
  da misurare;
- una nota aperta che l'hook non aveva proposto e' un'occasione mancata.

Sola lettura, tutto in locale, e stampa solo conteggi: mai il testo dei
messaggi. Le chiavi si vedono soltanto con --chiavi.

Uso: python strumenti/conta-prefetch.py [cartella-o-file.jsonl ...] [--chiavi]
     senza argomenti: le trascrizioni della cartella da cui lo si lancia
"""
import argparse
import json
import re
import sys
from pathlib import Path

MARCA = "ddbb prefetch: "


def testo(contenuto):
    if isinstance(contenuto, str):
        return contenuto
    return "".join(p.get("text", "") for p in contenuto or []
                   if isinstance(p, dict) and p.get("type") == "text")


def turni(righe):
    """Un turno per messaggio scritto: le proposte e le letture."""
    turno = None
    for riga in righe:
        try:
            d = json.loads(riga)
        except ValueError:
            continue                     # l'ultima riga puo' essere a meta'
        if d.get("isSidechain"):
            continue
        if d.get("type") == "user" and not d.get("isMeta") and \
                testo(d.get("message", {}).get("content")).strip():
            if turno:
                yield turno
            turno = {"proposte": {}, "lette": []}
        if turno is None:
            continue
        allegato = d.get("attachment") or {}
        if allegato.get("type") == "hook_additional_context":
            pezzi = allegato.get("content") or []
            for pezzo in [pezzi] if isinstance(pezzi, str) else pezzi:
                if not pezzo.startswith(MARCA):
                    continue
                pacco, _ = json.JSONDecoder().raw_decode(
                    pezzo, pezzo.index("{"))
                for voce in pacco["entries"]:
                    turno["proposte"][voce["key"]] = bool(voce.get("learned"))
        if d.get("type") == "assistant":
            for p in d["message"].get("content") or []:
                if isinstance(p, dict) and p.get("type") == "tool_use" and \
                        re.fullmatch(r"mcp__.*ddbb.*__(get|open)", p["name"]):
                    chiave = (p.get("input") or {}).get("key")
                    if chiave:
                        turno["lette"].append(chiave)
    if turno:
        yield turno


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("dove", nargs="*")
    ap.add_argument("--chiavi", action="store_true")
    a = ap.parse_args(argv)
    if a.dove:
        radici = [Path(d) for d in a.dove]
    else:
        nome = re.sub(r"[^A-Za-z0-9]", "-", str(Path.cwd()))
        radici = [Path.home() / ".claude" / "projects" / nome]
    file = [f for r in radici
            for f in (sorted(r.glob("*.jsonl")) if r.is_dir() else [r])]
    if not file:
        print("nessuna trascrizione trovata", file=sys.stderr)
        return 1

    c = dict.fromkeys(("messaggi", "con_note", "nome", "nome_aperte",
                       "imparate", "imparate_aperte", "lette", "mancate",
                       "insegnano"), 0)
    for f in file:
        with open(f, encoding="utf-8") as righe:
            for t in turni(righe):
                lette = set(t["lette"])
                c["messaggi"] += 1
                c["con_note"] += bool(t["proposte"])
                c["insegnano"] += len(lette) >= 2
                c["lette"] += len(lette)
                c["mancate"] += len(lette - set(t["proposte"]))
                for chiave, imparata in t["proposte"].items():
                    tipo = "imparate" if imparata else "nome"
                    c[tipo] += 1
                    c[tipo + "_aperte"] += chiave in lette
                    if a.chiavi:
                        print(f"  {'+' if chiave in lette else ' '} "
                              f"{tipo:<8} {chiave}")
    print(f"messaggi                              {c['messaggi']}")
    print(f"  con almeno una nota proposta        {c['con_note']}")
    print(f"  con due o piu' note lette           {c['insegnano']}"
          "   <- da qui impara l'associazione")
    print(f"note proposte per il nome             {c['nome']},"
          f" aperte {c['nome_aperte']}")
    print(f"note proposte per associazione        {c['imparate']},"
          f" aperte {c['imparate_aperte']}")
    print(f"note aperte dal modello               {c['lette']},"
          f" di cui non proposte {c['mancate']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
