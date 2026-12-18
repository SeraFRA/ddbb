# -*- coding: utf-8 -*-
"""p13-semantico.py — l'associazione contro un lettore SEMANTICO, su due famiglie.

PERCHE' ESISTE. Il verdetto del 18-12 ha chiuso l'asse *lettore* del confronto
con gli embedding (chi porta l'entry giusta a parita' di byte, §3 di
BENCHMARK.md) e ha lasciato aperto quello che conta per [P13]: **dentro il
pacco**, l'associazione appresa dall'uso batte un retriever semantico? E su
quali domande?

La risposta dipende dalla domanda, ed e' per questo che si misura su due
famiglie di scene:

  A. ``assoc.SCENE`` — realistiche: la risposta e' scritta con le parole della
     domanda ("a che ora era fissato il termine…" contro "il termine era
     fissato alle 14:30"). Il lettore sintattico non la trova (0/10, misurato),
     ma un EMBEDDING la trova benissimo: il contenuto basta, e il legame non
     serve.
  B. ``assoc.SCENA_ARBITRARIA`` — il legame e' l'unica strada: la domanda
     nomina la pratica, il bersaglio dice il numero con parole che nella
     domanda non compaiono (zero parole in comune, verificato). Nessun lettore
     per CONTENUTO puo' indovinare che il foglio ``alfa`` riguarda la pratica di
     Neri: quel nesso esiste solo perche' l'utente li ha guardati insieme.

TRE LETTORI, per ogni scena:
  - ``sintattico``  il server appena nato, `prefill` sulla domanda (grafo vuoto);
  - ``associato``   il turno preparatorio (`get` sulle due chiavi, poi `prefill`
                    che chiude il turno), poi `prefill` sulla domanda;
  - ``semantico``   all-MiniLM-L6-v2 su "chiave: valore" di tutte le note, e il
                    primo per coseno contro la domanda. Nessuna soglia: top-1,
                    che e' il taglio che il pacco usa anche lui (una voce).

Misura anche la SOVRAPPOSIZIONE fra domanda e bersaglio (parole contenuto): e'
il numero che dice perche' la famiglia B e' diversa, e non e' un'opinione.

SOGLIE (numerate; EXIT != 0 se una salta):
  (1) famiglia A: il bersaglio NON entra nel pacco sintattico (0/10) e ENTRA con
      il legame (10/10) — le stesse due promesse di `prova-assoc.py`, qui perche'
      senza di loro il confronto non e' lo stesso esperimento;
  (2) famiglia B: le stesse due, piu' ZERO parole della domanda nel bersaglio
      (chiave compresa) su 10/10 scene;
  (3) il semantico NON deve essere sabotato: la sua prima scelta deve essere
      una chiave viva e pertinente — la chiave NOMINATA dalla domanda, cioe'
      l'entita' che la domanda nomina — in almeno 8/10 scene di ciascuna
      famiglia. Non si pretende che trovi il BERSAGLIO: non lo trova, ed e' il
      risultato (misurato: 0/10 e 1/10; la domanda pesa sull'entita', non sulla
      risposta). Se nemmeno la nominata esce, il guasto e' del banco.

Uso:
    python strumenti/bench/p13-semantico.py [--binario mcp_server.exe]
    python strumenti/bench/p13-semantico.py --estrai .../verdetti/p13-semantico.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(os.path.dirname(QUI))
sys.path.insert(0, os.path.join(RADICE, "banco"))
sys.path.insert(0, QUI)

import assoc as fixture                       # noqa: E402
from ddbb_memory import FiloMcp               # noqa: E402
from lettori import termini_di                # noqa: E402
from semantica import vettori                 # noqa: E402

#: I lettori per contenuto che il banco schiera, e perche' due. Il primo e' il
#: modello di embedding piu' piccolo che il mondo considera serio, ed e'
#: inglese; il corpus di questo repo e' italiano. Con quello solo, ogni
#: sconfitta dell'embedding avrebbe la scusa pronta — "non conosce la lingua" —
#: e il confronto non varrebbe la carta su cui e' scritto. Il secondo e' lo
#: stesso tipo di modello in 50 lingue: se cade anche lui, non e' la lingua.
LETTORI = (
    ("en", "sentence-transformers/all-MiniLM-L6-v2"),
    ("ml", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"),
)

MODO = "deterministic"
SOGLIA_SCENE = 10
SOGLIA_LEAK = 0
SOGLIA_SEME = 10
SOGLIA_COMPAGNI = 10
SOGLIA_NOMINATA = 8


class ErroreFilo(Exception):
    pass


def chiama(f, verbo: str, argomenti: dict) -> dict:
    grezzo = f.tool(verbo, argomenti)
    try:
        dato = json.loads(grezzo)
    except (TypeError, ValueError):
        raise ErroreFilo(f"{verbo}: risposta non JSON: {str(grezzo)[:160]}")
    if isinstance(dato, dict) and dato.get("error"):
        raise ErroreFilo(f"{verbo}: {dato.get('error')}")
    return dato


def pacco(f, traccia: str) -> list:
    dato = chiama(f, "prefill", {"trace": traccia, "byte_max": 0})
    return [v.get("key") for v in (dato.get("entries") or [])]


def scene_della_famiglia(nome: str) -> dict:
    """Le scene della famiglia, indicizzate per domanda."""
    return dict((scena["domanda"], scena)
                for scena in (fixture.SCENE if nome == "A"
                              else fixture.SCENA_ARBITRARIA))


def sovrapposizione(scena: dict) -> int:
    """Quante PAROLE DI CONTENUTO della domanda vivono nel bersaglio.

    Il filtro e' meccanico e dichiarato: sotto quattro lettere una parola non e'
    contenuto (``il``, ``del``, ``che``, ``e``), e contarla farebbe sembrare una
    sovrapposizione quella che e' grammatica. Sopra, il numero e' vero: nella
    famiglia A sono quattro parole per scena, nella B zero.
    """
    domanda = {t for t in termini_di(scena["domanda"]) if len(t) > 3}
    bersaglio = {t for t in termini_di(scena["chiave_bersaglio"] + " " +
                                       scena["risposta"]) if len(t) > 3}
    return len(domanda & bersaglio)


def semantico_top1(fatti: list, domanda: str, modello: str) -> str:
    """La chiave che l'embedding mette prima, senza soglia."""
    documenti = ["%s: %s" % (f["chiave"], f["valore"]) for f in fatti]
    matrice = vettori(documenti, modello=modello)
    q = vettori([domanda], modello=modello)
    punteggi = (q @ matrice.T)[0]
    migliore = max(range(len(documenti)), key=lambda i: (float(punteggi[i]), -i))
    return fatti[migliore]["chiave"]


def misura_famiglia(binario: str, scene: list, fatti: list) -> list:
    esiti = []
    for indice, scena in enumerate(scene, 1):
        # sintattico: server nuovo, nessun legame
        f = FiloMcp(binario, modo=MODO)
        try:
            for fatto in fatti:
                chiama(f, "put", {"key": fatto["chiave"],
                                  "value": fatto["valore"]})
            sintattico = pacco(f, scena["domanda"])
        finally:
            f.chiudi()
        # associato: il turno preparatorio scrive il legame
        f = FiloMcp(binario, modo=MODO)
        try:
            for fatto in fatti:
                chiama(f, "put", {"key": fatto["chiave"],
                                  "value": fatto["valore"]})
            chiama(f, "get", {"key": scena["chiave_nominata"]})
            chiama(f, "get", {"key": scena["chiave_bersaglio"]})
            chiama(f, "prefill", {"trace": "guardo le due cose insieme",
                                  "byte_max": 0})
            associato = pacco(f, scena["domanda"])
        finally:
            f.chiudi()
        semantico = dict((nome, semantico_top1(fatti, scena["domanda"],
                                               modello))
                         for nome, modello in LETTORI)
        esiti.append({
            "scena": indice, "domanda": scena["domanda"],
            "bersaglio": scena["chiave_bersaglio"],
            "nominata": scena["chiave_nominata"],
            "sovrapposizione": sovrapposizione(scena),
            "sintattico": scena["chiave_bersaglio"] in sintattico,
            "associato": scena["chiave_bersaglio"] in associato,
            "semantico": semantico,
            "sintattico_voci": len(sintattico),
        })
        print("   %2d. %-44s sovrapp=%d  sint=%-3s assoc=%-3s en=%-3s "
              "ml=%-3s"
              % (indice, scena["domanda"][:44], esiti[-1]["sovrapposizione"],
                 "si" if esiti[-1]["sintattico"] else "NO",
                 "si" if esiti[-1]["associato"] else "NO",
                 "si" if semantico["en"] == scena["chiave_bersaglio"] else "NO",
                 "si" if semantico["ml"] == scena["chiave_bersaglio"] else "NO"),
              flush=True)
    return esiti


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="associazione contro embeddings")
    ap.add_argument("--binario", default=os.environ.get(
        "DDBB_BIN", os.path.join(RADICE, "mcp_server.exe" if os.name == "nt"
                                 else "mcp_server")))
    ap.add_argument("--estrai", default="", help="scrive l'estratto in questo file")
    argomenti = ap.parse_args(argv)

    famiglie = [("A", fixture.SCENE, fixture.fatti()),
                ("B", fixture.SCENA_ARBITRARIA, fixture.fatti_arbitrari())]
    print("p13-semantico: %d scene per famiglia x %d lettori "
          "(sintattico, associato, %s)"
          % (SOGLIA_SCENE, 2 + len(LETTORI),
             " e ".join(nome for nome, _ in LETTORI)), flush=True)
    misure = {}
    try:
        for nome, scene, fatti in famiglie:
            print("== famiglia %s (%d note)" % (nome, len(fatti)), flush=True)
            misure[nome] = misura_famiglia(argomenti.binario, scene, fatti)
    except ErroreFilo as e:
        print("  [X] il filo ha detto di no: %s" % e)
        print("ROSSO: senza server non si misura niente")
        return 1

    errore = 0
    for nome in ("A", "B"):
        esiti = misure[nome]
        leak = sum(1 for e in esiti if e["sintattico"])
        seme = sum(1 for e in esiti if e["sintattico_voci"] > 0)
        compagni = sum(1 for e in esiti if e["associato"])
        if leak > SOGLIA_LEAK:
            errore += 1
            print("  [X] (1/%s) leak: %d bersagli nel pacco sintattico"
                  % (nome, leak))
        elif seme < SOGLIA_SEME:
            errore += 1
            print("  [X] (1/%s) seme: pacco sintattico vuoto su %d scene"
                  % (nome, SOGLIA_SCENE - seme))
        elif compagni < SOGLIA_COMPAGNI:
            errore += 1
            print("  [X] (1/%s) compagni: %d/%d bersagli col legame"
                  % (nome, compagni, SOGLIA_SCENE))
        else:
            print("  [ok] (1/%s) sintattico 0/%d, col legame %d/%d"
                  % (nome, SOGLIA_SCENE, compagni, SOGLIA_SCENE))

    sovrapp_b = [e["sovrapposizione"] for e in misure["B"]]
    if max(sovrapp_b) > 0:
        errore += 1
        print("  [X] (2) famiglia B: una scena condivide %d parole con la "
              "domanda (attese 0)" % max(sovrapp_b))
    else:
        print("  [ok] (2) famiglia B: zero parole della domanda nei bersagli "
              "(10/10 scene)")

    for nome in ("A", "B"):
        for lettore, _ in LETTORI:
            nominata = sum(1 for e in misure[nome]
                           if e["semantico"][lettore] == e["nominata"])
            bersaglio = sum(1 for e in misure[nome]
                            if e["semantico"][lettore] == e["bersaglio"])
            if nominata < SOGLIA_NOMINATA:
                errore += 1
                print("  [X] (3/%s/%s) il semantico sceglie la chiave "
                      "nominata in %d/%d scene (soglia %d): il banco lo sta "
                      "sabotando"
                      % (nome, lettore, nominata, SOGLIA_SCENE,
                         SOGLIA_NOMINATA))
            else:
                print("  [ok] (3/%s/%s) il semantico sceglie la nominata in "
                      "%d/%d scene, e il bersaglio in %d/%d (non lo trova: e' "
                      "il risultato, non un guasto)"
                      % (nome, lettore, nominata, SOGLIA_SCENE, bersaglio,
                         SOGLIA_SCENE))

    print()
    for nome in ("A", "B"):
        esiti = misure[nome]
        print("famiglia %s: sintattico %d/%d | associato %d/%d | "
              "sovrapposizione media %.1f parole"
              % (nome,
                 sum(1 for e in esiti if e["sintattico"]), SOGLIA_SCENE,
                 sum(1 for e in esiti if e["associato"]), SOGLIA_SCENE,
                 sum(e["sovrapposizione"] for e in esiti) / max(1, len(esiti))))
        for lettore, modello in LETTORI:
            print("  %-2s (%s): bersaglio %d/%d | entita' nominata %d/%d"
                  % (lettore, modello.split("/")[-1],
                     sum(1 for e in esiti
                         if e["semantico"][lettore] == e["bersaglio"]),
                     SOGLIA_SCENE,
                     sum(1 for e in esiti
                         if e["semantico"][lettore] == e["nominata"]),
                     SOGLIA_SCENE))

    if argomenti.estrai:
        cartella = os.path.dirname(argomenti.estrai)
        if cartella:
            os.makedirs(cartella, exist_ok=True)
        with open(argomenti.estrai, "w", encoding="utf-8") as f:
            json.dump({"scene": SOGLIA_SCENE, "famiglie": misure,
                       "lettori": dict(LETTORI)}, f,
                      ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        print("estratto: %s" % argomenti.estrai)

    if errore:
        print("ROSSO: %d promesse rotte nel confronto con il semantico" % errore)
        return 1
    def conta(bit):
        return sum(1 for nome in ("A", "B") for e in misure[nome] if bit(e))

    print("VERDE: il bersaglio lo trova solo il legame (%d/%d)"
          % (conta(lambda e: e["associato"]), 2 * SOGLIA_SCENE))
    for lettore, _ in LETTORI:
        print("      %-2s: bersaglio %d/%d, entita' nominata %d/%d"
              % (lettore,
                 conta(lambda e, l=lettore: e["semantico"][l] == e["bersaglio"]),
                 2 * SOGLIA_SCENE,
                 conta(lambda e, l=lettore: e["semantico"][l] == e["nominata"]),
                 2 * SOGLIA_SCENE))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
