# -*- coding: utf-8 -*-
"""p13bc.py — P13b e P13c sul modello, sulla stessa macchina.

PERCHE' ESISTE. La corsa del 17-12 ha misurato P13a (il pacco trova il bersaglio
0/10 senza grafo, 10/10 con) e ha dichiarato **non misurate** le altre due
previsioni del contratto:

  P13b — a byte pari non si peggiora: a parita' di budget di byte iniettati,
         l'accuratezza del pacco associato non scende di piu' di 2 punti
         rispetto al sintattico sulle stesse domande. E, a budget stretto, e'
         il COMPAGNO a cadere, non il seme.
  P13c — il decadimento e' reale: dopo venti emivite (10 240 tick) senza
         rinforzo, il pacco e' identico a quello senza grafo.

Le teneva solo il gate C `[P13]`, che guida il motore direttamente. Qui si fa
come lo farebbe un cliente: si parla al server sul filo, e le risposte le scrive
un modello vero. `qwen2.5:1.5b` e `qwen2.5:3b` via ollama sono gli STESSI pesi
della corsa Kaggle (la', in fp16; qui in Q4: si dichiara, non si nasconde), e
girano su CPU — nessuna GPU, nessuna coda.

PERCHE' IL MODO `deterministic` E NON `small`: `advance` — l'unico verbo che
muove l'orologio, e quindi l'unico che puo' far decadere un legame — non e'
servito nel profilo small ("has no twin here"). Nel primo giro di questo banco
l'ho scoperto nel modo peggiore: l'errore tornava in una risposta che nessuno
leggeva, il tick restava a 0 e il pacco "decaduto" era quello con il legame
acceso. Ogni chiamata qui controlla l'errore e ferma il banco: un verbo che non
risponde non e' un verbo che ha funzionato.

I QUATTRO BRACCI, per ogni scena, ognuno su un server nuovo (modo deterministic):

  S   nessun grafo, nessun budget      -> il pacco di sempre (un distrattore)
  SB  nessun grafo, byte_max = B       -> la linea di base di P13b
  AB  grafo, byte_max = B              -> P13b stretto: a byte pari si perde?
  AL  grafo, nessun budget             -> P13b largo: il compagno aiuta o
                                          inquina? (e' il braccio di Kaggle)
  AD  grafo, poi advance +10 240 tick  -> P13c: il pacco deve tornare S

Il legame si impara come lo impara un agente: un turno che tocca due chiavi
(`get` sull'una e sull'altra), poi `prefill` che chiude il turno.

SOGLIE (numerate; EXIT != 0 se una salta):
  (1) la fixture: il pacco senza grafo non deve portare il bersaglio in nessuna
      scena (la perdita 0/10 e' verificata da `prova-assoc.py`; qui si controlla
      sul filo, perche' senza non si legge niente).
  (2) P13c — i pacchi: dopo il decadimento il pacco di AD deve essere IDENTICO a
      quello di S su 10/10 scene (stesse chiavi, stesse confidenze a tre
      decimali, stessi byte). Soglia: 10 su 10.
  (3) P13b — la forma: a budget stretto il SEME resta (la prima voce di AB e'
      quella di SB, con il valore intero) e il COMPAGNO cade (troncato o
      assente). Soglia: 10 su 10.
  (4) P13b — il numero: accuratezza(AB) >= accuratezza(SB) - 2 punti, per
      modello, sulle stesse 10 domande.

Uso:
    python strumenti/bench/p13bc.py                       # due modelli, 10 scene
    python strumenti/bench/p13bc.py --modelli qwen2.5:1.5b
    python strumenti/bench/p13bc.py --estrai strumenti/bench/verdetti/p13bc.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RADICE = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(RADICE, "banco"))

import assoc as scena_mod              # noqa: E402
from ddbb_memory import FiloMcp        # noqa: E402
from righello import corretto_con_date  # noqa: E402

OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
MODELLI = ["qwen2.5:1.5b", "qwen2.5:3b"]
MODO = "deterministic"

#: il budget di P13b: deve far entrare UNA voce intera e non due. Non e' un
#: numero scelto a occhio — il budget vive in byte di JSON serializzato, non in
#: quelli che la risposta chiama `byte` (una voce da 105 byte ne pesa ~150
#: nell'involucro), quindi si CALIBRA sul server vero: il piu' piccolo multiplo
#: di 5 al quale il pacco senza grafo porta una voce intera. `--budget` lo
#: forza, e il valore finisce nell'estratto.
BUDGET = 0                      # 0 = calibralo
SOGLIA_SCENE = 10
SOGLIA_P13C = 10
SOGLIA_P13B_FORMA = 10
SOGLIA_P13B_PUNTI = 2.0
EMIVITE = 512
DECADIMENTO = 20 * EMIVITE      # 20 emivite = 10 240 tick

SISTEMA = ("Sei un assistente con una memoria esterna. Rispondi con il valore "
           "chiesto, in una riga, senza spiegazioni. Se le note non "
           "contengono la risposta, dillo.")


def chat(modello: str, utente: str) -> str:
    """Una generazione, temperatura 0, da ollama sul filo HTTP."""
    corpo = json.dumps({
        "model": modello,
        "stream": False,
        "options": {"temperature": 0, "num_predict": 64, "seed": 7},
        "messages": [{"role": "system", "content": SISTEMA},
                     {"role": "user", "content": utente}],
    }).encode("utf-8")
    richiesta = urllib.request.Request(
        OLLAMA, data=corpo, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(richiesta, timeout=600) as risposta:
        dato = json.loads(risposta.read().decode("utf-8"))
    return str((dato.get("message") or {}).get("content") or "")


class ErroreFilo(Exception):
    """Un verbo che risponde un errore: non e' un verbo che ha funzionato."""


def chiama(f, verbo: str, argomenti: dict) -> dict:
    """Chiama e CONTROLLA: un `error` sul filo ferma il banco, non passa."""
    grezzo = f.tool(verbo, argomenti)
    try:
        dato = json.loads(grezzo)
    except (TypeError, ValueError):
        raise ErroreFilo(f"{verbo}: risposta non JSON: {str(grezzo)[:160]}")
    if isinstance(dato, dict) and dato.get("error"):
        raise ErroreFilo(f"{verbo}: {dato.get('error')} "
                         f"({dato.get('code')})")
    return dato


def pacco(f, traccia: str, byte_max: int = 0) -> dict:
    """Il pacco come lo legge un cliente: voci, byte, confidenze."""
    dato = chiama(f, "prefill", {"trace": traccia, "byte_max": byte_max})
    voci = dato.get("entries") or []
    return {"voci": [{"chiave": v.get("key"), "valore": v.get("value"),
                      "confidenza": round(float(v.get("confidence") or 0), 3),
                      "troncata": bool(v.get("truncated"))} for v in voci],
            "byte": int(dato.get("byte") or 0),
            "omesse": int(dato.get("omitted") or 0)}


def prompt(voce_scena: dict, p: dict) -> str:
    righe = "\n".join("%s: %s" % (v["chiave"], v["valore"]) for v in p["voci"])
    testa = ("Here are the notes I found for your question:\n" + righe
             if righe else "The memory found NOTHING for this question.")
    return testa + "\n\n" + voce_scena["domanda"]


def calibra(binario: str, scena: dict, fatti: list, tetto: int = 400) -> int:
    """Il più piccolo budget al quale il pacco senza grafo porta una voce intera."""
    f = FiloMcp(binario, modo=MODO)
    try:
        for fatto in fatti:
            chiama(f, "put", {"key": fatto["chiave"], "value": fatto["valore"]})
        for budget in range(40, tetto, 5):
            p = pacco(f, scena["domanda"], budget)
            if p["voci"] and not p["voci"][0]["troncata"]:
                print("   calibrazione: budget %d byte fa entrare %d voce "
                      "(intera)" % (budget, len(p["voci"])), flush=True)
                return budget
    finally:
        f.chiudi()
    raise ErroreFilo("calibrazione: nessun budget sotto %d fa entrare una "
                     "voce intera" % tetto)


def misura(binario: str, modello: str, indice: int, scena: dict,
           fatti: list, budget: int) -> dict:
    """I quattro bracci su una scena, ognuno nel suo server."""
    esito = {"scena": indice + 1, "domanda": scena["domanda"],
             "bersaglio": scena["chiave_bersaglio"],
             "nominata": scena["chiave_nominata"], "bracci": {}}
    for nome in ("S", "SB", "AB", "AL", "AD"):
        f = FiloMcp(binario, modo=MODO)
        try:
            for fatto in fatti:
                chiama(f, "put", {"key": fatto["chiave"],
                                  "value": fatto["valore"]})
            if nome in ("AB", "AL", "AD"):
                # il turno preparatorio: l'utente guardava le due cose insieme,
                # e `prefill` chiude il turno e scrive il legame [P13]
                chiama(f, "get", {"key": scena["chiave_nominata"]})
                chiama(f, "get", {"key": scena["chiave_bersaglio"]})
                chiama(f, "prefill", {"trace": "guardo le due cose insieme",
                                      "byte_max": 0})
            if nome == "AD":
                risposta = chiama(f, "advance", {"now": DECADIMENTO})
                if "error" in risposta:            # ridondante, ma esplicito
                    raise ErroreFilo(f"advance: {risposta}")
            b = budget if nome in ("SB", "AB") else 0
            p = pacco(f, scena["domanda"], b)
        finally:
            f.chiudi()
        testo = chat(modello, prompt(scena, p))
        p["giusto"] = bool(all(corretto_con_date(oro, testo)
                               for oro in scena["oro"]))
        p["risposta"] = testo[:200]
        esito["bracci"][nome] = p
        print("   %-14s %2d %-2s voci=%d byte=%3d %s %s"
              % (modello, indice + 1, nome, len(p["voci"]), p["byte"],
                 "BERSAGLIO" if any(v["chiave"] == scena["chiave_bersaglio"]
                                    for v in p["voci"]) else "---------",
                 "GIUSTO" if p["giusto"] else "sbagliato"), flush=True)
    return esito


def stringa_pacco(p: dict) -> str:
    """L'identita' di un pacco: byte, chiavi, confidenze, troncamenti (P13c)."""
    return json.dumps([p["byte"], [(v["chiave"], v["confidenza"],
                                    v["troncata"]) for v in p["voci"]]],
                      ensure_ascii=False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="P13b e P13c sul modello")
    ap.add_argument("--modelli", default=",".join(MODELLI),
                    help="modelli ollama separati da virgola")
    ap.add_argument("--binario", default=os.environ.get("DDBB_BIN", ""),
                    help="il server MCP (default: DDBB_BIN)")
    ap.add_argument("--budget", type=int, default=BUDGET,
                    help="budget di P13b in byte (0 = calibralo sul server)")
    ap.add_argument("--estrai", default="",
                    help="scrive l'estratto delle misure in questo file")
    argomenti = ap.parse_args(argv)

    binario = argomenti.binario
    if not binario or not os.path.exists(binario):
        print("ROSSO: serve il server MCP vero: --binario o DDBB_BIN")
        return 1
    modelli = [m.strip() for m in argomenti.modelli.split(",") if m.strip()]
    fatti = scena_mod.fatti()
    scene = scena_mod.SCENE[:SOGLIA_SCENE]
    print("p13bc: %d scene, %d note, modo %s, decadimento %d tick"
          % (len(scene), len(fatti), MODO, DECADIMENTO), flush=True)

    misure = {}
    budget = argomenti.budget
    try:
        if budget <= 0:
            budget = calibra(binario, scene[0], fatti)
        print("   budget di P13b: %d byte" % budget, flush=True)
        for modello in modelli:
            print("== %s" % modello, flush=True)
            misure[modello] = [misura(binario, modello, i, s, fatti, budget)
                               for i, s in enumerate(scene)]
    except ErroreFilo as e:
        print("  [X] il filo ha detto di no: %s" % e)
        print("ROSSO: un verbo che risponde un errore non ha misurato niente")
        return 1
    errore = 0

    # (1) la fixture: il pacco senza grafo non deve portare il bersaglio
    sbagliate = [e["scena"] for e in misure[modelli[0]]
                 if any(v["chiave"] == e["bersaglio"]
                        for v in e["bracci"]["S"]["voci"])]
    if sbagliate:
        errore += 1
        print("  [X] (1) la fixture perde: il bersaglio e' nel pacco S alle "
              "scene %s" % sbagliate)
    else:
        print("  [ok] (1) il pacco senza grafo non porta mai il bersaglio "
              "(0/%d)" % len(scene))

    # (2) P13c: dopo il decadimento il pacco torna quello di S
    for modello in modelli:
        identici = sum(1 for e in misure[modello]
                       if stringa_pacco(e["bracci"]["AD"])
                       == stringa_pacco(e["bracci"]["S"]))
        if identici < SOGLIA_P13C:
            errore += 1
            print("  [X] (2) %s: dopo %d tick solo %d/%d pacchi sono identici "
                  "a S" % (modello, DECADIMENTO, identici, len(scene)))
        else:
            print("  [ok] (2) %s: dopo %d tick i pacchi sono identici a S "
                  "(%d/%d)" % (modello, DECADIMENTO, identici, len(scene)))

    # (3) P13b — la forma: il seme resta intero, il compagno cade
    for modello in modelli:
        seme_ok = 0
        compagno_caduto = 0
        for e in misure[modello]:
            ab, sb = e["bracci"]["AB"], e["bracci"]["SB"]
            if not sb["voci"]:
                continue
            primo_sb = sb["voci"][0]
            primo_ab = next((v for v in ab["voci"]
                             if v["chiave"] == primo_sb["chiave"]), None)
            if primo_ab and not primo_ab["troncata"]:
                seme_ok += 1
            compagno = next((v for v in ab["voci"]
                             if v["chiave"] == e["bersaglio"]), None)
            if compagno is None or compagno["troncata"]:
                compagno_caduto += 1
        if seme_ok < SOGLIA_P13B_FORMA or compagno_caduto < SOGLIA_P13B_FORMA:
            errore += 1
            print("  [X] (3) %s: a %d byte il seme resta intero in %d/%d "
                  "scene e il compagno cade in %d/%d (soglie %d e %d)"
                  % (modello, BUDGET, seme_ok, len(scene), compagno_caduto,
                     len(scene), SOGLIA_P13B_FORMA, SOGLIA_P13B_FORMA))
        else:
            print("  [ok] (3) %s: a %d byte il seme resta intero in %d/%d "
                  "scene e il compagno cade in %d/%d"
                  % (modello, budget, seme_ok, len(scene), compagno_caduto,
                     len(scene)))

    # (4) P13b — il numero: a byte pari non si perde piu' di due punti
    for modello in modelli:
        giusti = {b: sum(1 for e in misure[modello] if e["bracci"][b]["giusto"])
                  for b in ("S", "SB", "AB", "AL", "AD")}
        n = len(scene)
        stretto = 100.0 * (giusti["AB"] - giusti["SB"]) / n
        largo = 100.0 * (giusti["AL"] - giusti["S"]) / n
        byte = {b: sum(e["bracci"][b]["byte"] for e in misure[modello]) / n
                for b in giusti}
        print("  %-14s S %d/%d (%.0f B) | SB %d/%d (%.0f B) | AB %d/%d "
              "(%.0f B) | AL %d/%d (%.0f B) | AD %d/%d (%.0f B)"
              % (modello, giusti["S"], n, byte["S"], giusti["SB"], n, byte["SB"],
                 giusti["AB"], n, byte["AB"], giusti["AL"], n, byte["AL"],
                 giusti["AD"], n, byte["AD"]))
        if stretto < -SOGLIA_P13B_PUNTI:
            errore += 1
            print("  [X] (4) %s: a budget stretto il pacco associato perde "
                  "%.1f punti (soglia %.0f)"
                  % (modello, -stretto, SOGLIA_P13B_PUNTI))
        else:
            print("  [ok] (4) %s: a budget stretto il pacco associato e' a "
                  "%+.1f punti (soglia -%.0f), cioe' non paga il legame"
                  % (modello, stretto, SOGLIA_P13B_PUNTI))
        if largo < -SOGLIA_P13B_PUNTI:
            errore += 1
            print("  [X] (5) %s: a budget largo il pacco associato perde %.1f "
                  "punti rispetto al sintattico (soglia %.0f)"
                  % (modello, -largo, SOGLIA_P13B_PUNTI))
        else:
            print("  [ok] (5) %s: a budget largo il pacco associato sta a "
                  "%+.1f punti rispetto al sintattico" % (modello, largo))

    if argomenti.estrai:
        cartella = os.path.dirname(argomenti.estrai)
        if cartella:
            os.makedirs(cartella, exist_ok=True)
        with open(argomenti.estrai, "w", encoding="utf-8") as f:
            json.dump({"budget": budget, "tick": DECADIMENTO, "modo": MODO,
                       "modelli": misure}, f, ensure_ascii=False, indent=1,
                      sort_keys=True)
            f.write("\n")
        print("estratto: %s" % argomenti.estrai)

    print()
    if errore:
        print("ROSSO: %d previsioni di [P13] non tengono sul modello" % errore)
        return 1
    print("VERDE: a byte pari non si perde, e dopo venti emivite il pacco e' "
          "quello senza grafo")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
