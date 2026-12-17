#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prova-assoc: la fixture [P13] si VERIFICA prima di spendere GPU.

PERCHE' ESISTE. Una scena in cui il bersaglio entra gia' nel pacco sintattico
non misura l'associazione: misura che due stringhe si somigliano, e il numero
che ne esce sarebbe una bugia comoda. Questo strumento fa tre conti, e se il
primo e' rosso la fixture e' sbagliata — non il motore:

  1. LEAK      il bersaglio NON deve stare nel pacco senza associazioni
               (soglia: 0 scene su 10);
  2. SEED      la chiave nominata DEVE stare nel pacco sintattico
               (soglia: 10 su 10, altrimenti non c'e' nessun seme da accendere);
  3. COMPAGNO  col legame imparato, il bersaglio DEVE entrare nel pacco
               (soglia: 10 su 10 — e' il motore, non un modello).

    python strumenti/bench/prova-assoc.py [--binario mcp_server.exe]

EXIT: 0 verde, 1 rosso. Non stampa soltanto: un banco che stampa e non
fallisce non e' un banco (AGENTS.md).
"""

import argparse
import os
import sys

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(os.path.dirname(QUI))
sys.path.insert(0, os.path.join(RADICE, "banco"))

import assoc as fixture          # noqa: E402
import ddbb_memory as memoria    # noqa: E402

SENZA_LEAK = 0
SEED_MIN = len(fixture.SCENE)
COMPAGNI_MIN = len(fixture.SCENE)


def apri(binario):
    filo = memoria.FiloMcp(binario, modo="small")
    for fatto in fixture.fatti():
        filo.tool("remember", {"key": fatto["chiave"], "value": fatto["valore"]})
    return filo


def pacco(filo, domanda, byte_max=0):
    """Le voci del pacco per una domanda: la stessa porta del banco vero."""
    import json
    risposta = json.loads(filo.tool("prefill", {"trace": domanda,
                                               "byte_max": byte_max}))
    voci = risposta.get("entries")
    if voci is None:
        voci = risposta.get("voci", [])
    return [(str(v.get("key")), str(v.get("value", ""))) for v in voci or []]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binario", default=os.environ.get(
        "DDBB_BIN",
        os.path.join(RADICE, "mcp_server.exe")
        if os.name == "nt" else os.path.join(RADICE, "mcp_server")))
    argomenti = ap.parse_args()

    print("prova-assoc: %d scene, %d voci nel db"
          % (len(fixture.SCENE), len(fixture.fatti())))

    # ---- 1 e 2: il pacco SENZA associazioni (server appena nato: grafo vuoto)
    perdi = []
    seed_mancati = []
    filo = apri(argomenti.binario)
    try:
        for numero, scena in enumerate(fixture.SCENE, 1):
            voci = pacco(filo, scena["domanda"])
            chiavi = [c for c, _ in voci]
            bersaglio = scena["chiave_bersaglio"] in chiavi
            seme = scena["chiave_nominata"] in chiavi
            print("  %2d. %-32s pacco=%d  seme=%-3s bersaglio=%-3s"
                  % (numero, scena["domanda"][:32], len(voci),
                     "si" if seme else "NO", "PRESENTE" if bersaglio else "no"))
            if bersaglio:
                perdi.append(scena["chiave_bersaglio"])
            if not seme:
                seed_mancati.append(scena["chiave_nominata"])
    finally:
        filo.chiudi()

    # ---- 3: il pacco CON il legame, imparato dal turno preparatorio
    raggiunti = []
    filo = apri(argomenti.binario)
    try:
        for scena in fixture.SCENE:
            # il turno preparatorio: l'utente guarda le due cose insieme
            filo.tool("open", {"key": scena["chiave_nominata"]})
            filo.tool("open", {"key": scena["chiave_bersaglio"]})
            # il prefill chiude il turno: qui il legame si scrive
            pacco(filo, "guardo la pratica e il verbale")
            voci = pacco(filo, scena["domanda"])
            chiavi = [c for c, _ in voci]
            print("  compagno %-30s -> %s"
                  % (scena["chiave_bersaglio"],
                     "nel pacco" if scena["chiave_bersaglio"] in chiavi
                     else "ASSENTE"))
            if scena["chiave_bersaglio"] in chiavi:
                raggiunti.append(scena["chiave_bersaglio"])
    finally:
        filo.chiudi()

    errori = 0
    print()
    if len(perdi) > SENZA_LEAK:
        print("[X] LEAK: %d bersagli entrano nel pacco SENZA associazioni "
              "(soglia %d): %s" % (len(perdi), SENZA_LEAK, ", ".join(perdi)))
        errori += 1
    else:
        print("[ok] leak: 0 bersagli nel pacco sintattico (soglia 0)")
    if len(seed_mancati):
        print("[X] SEED: %d chiavi nominate mancano dal pacco sintattico: %s"
              % (len(seed_mancati), ", ".join(seed_mancati)))
        errori += 1
    else:
        print("[ok] seed: %d/%d chiavi nominate nel pacco sintattico"
              % (len(fixture.SCENE), len(fixture.SCENE)))
    if len(raggiunti) < COMPAGNI_MIN:
        print("[X] COMPAGNI: %d/%d bersagli raggiunti con il legame (soglia %d)"
              % (len(raggiunti), len(fixture.SCENE), COMPAGNI_MIN))
        errori += 1
    else:
        print("[ok] compagni: %d/%d bersagli raggiunti con il legame"
              % (len(raggiunti), len(fixture.SCENE)))

    print("ROSSO" if errori else "VERDE")
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main())
