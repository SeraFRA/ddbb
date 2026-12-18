# -*- coding: utf-8 -*-
"""prova-indice.py — cosa l'indice grande o piccolo PUO' cambiare, e cosa no.

PERCHE' ESISTE. Il 18-12 la tabella LSH e' passata da 32 x 2^17 bucket fissi
(16 MiB allocati a ogni apertura) a una taglia dedotta dalla capacita'
dell'arena (2^10 = 128 KiB per una memoria da tre chiavi, fino a 2^17 quando i
dati crescono).

COSA HA PESCATO, il primo giro di questo gate: con l'indice piccolo le
risposte di `ask`/`search` contenevano chiavi con confidenza 0,000 — candidate
entrate nel bucket per COLLISIONE, senza un gramma in comune con la domanda.
Erano 22 su 80. Non era il layout che decideva l'ordine: era il layout che
INVENTAVA un risultato, contro [M4] ("senza candidati si torna vuoto").

COSA ASSERISCE ORA, e perche' non di piu'. L'indice e' un'APPROSSIMAZIONE:
la taglia compra recall sui vicini deboli, e un vicino debole puo' comparire a
2^10 e non a 2^17 senza che nessuno abbia sbagliato. Pretendere risposte
identiche a ogni taglia sarebbe una promessa che l'algoritmo non fa. Le due
promesse che invece FA, e che qui si controllano:

  (1) nessun risultato inventato: ogni voce restituita ha confidenza > 0, a
      ogni taglia (la collisione di bucket non e' una somiglianza);
  (2) sui vicini FORTI (confidenza >= 0,5) la taglia non parla: la prima
      risposta e' la stessa alle due taglie.

Uso: python strumenti/prova-indice.py   (DDBB_BIN per scegliere il binario)
"""

import json
import os
import sys

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RADICE, "banco"))

from ddbb_memory import FiloMcp               # noqa: E402

#: le due taglie forzate: il pavimento e il tetto (128 KiB contro 16,8 MB).
PICCOLO = 10
GRANDE = 17

#: il corpus: chiavi volutamente SIMILI fra loro (condividono i grammi), cosi'
#: le collisioni di bucket nascono davvero e non per fortuna.
N_CHIAVI = 60
N_DOMANDE = 40

#: sotto questa confidenza il vicino e' debole, e l'approssimazione puo' dire
#: cose diverse alle due taglie. Sopra, la risposta e' un dovere.
SOGLIA_FORTE = 0.5


def corpus():
    return [("prova/chiave-%03d" % i, "valore numero %d" % i)
            for i in range(N_CHIAVI)]


def domande():
    base = ["valore numero", "chiave 0", "prova chiave", "numero 1",
            "valore 2", "chiave 3 valore", "numero 4", "prova 5"]
    return ["%s %d" % (base[i % len(base)], i) for i in range(N_DOMANDE)]


def leggi(risposta):
    """Le voci di `ask`/`search`, qualunque sia la forma della risposta."""
    dato = json.loads(risposta) if isinstance(risposta, str) else risposta
    if isinstance(dato, list):
        return dato
    return dato.get("matches") or []


def misura(binario, bn):
    os.environ["MOTORE_INDICE_BN"] = str(bn)
    f = FiloMcp(binario, modo="deterministic")
    try:
        for chiave, valore in corpus():
            risposta = json.loads(f.tool("put", {"key": chiave,
                                                 "value": valore}))
            if "error" in risposta:
                return None, "put: %s" % risposta["error"]
        metriche = json.loads(f.tool("metrics", {}))
        indice = metriche.get("index") or {}
        if indice.get("banks_bn") != bn:
            return None, ("metrics dice banks_bn=%r, atteso %d"
                          % (indice.get("banks_bn"), bn))
        risposte = []
        for d in domande():
            for verbo in ("ask", "search"):
                risposte.append((verbo, d, leggi(f.tool(verbo, {"query": d}))))
        return (indice.get("banks_bytes"), risposte), ""
    finally:
        f.chiudi()
        os.environ.pop("MOTORE_INDICE_BN", None)


def prima(voce):
    return voce[0].get("key") if voce else None


def confidenza_massima(voce):
    return max([v.get("confidence", 0.0) for v in voce] or [0.0])


def main():
    binario = os.environ.get("DDBB_BIN", os.path.join(
        RADICE, "mcp_server.exe" if os.name == "nt" else "mcp_server"))
    if not os.path.isfile(binario):
        print("manca il binario: %s (DDBB_BIN per indicarlo)" % binario)
        return 1
    piccolo, errore = misura(binario, PICCOLO)
    if piccolo is None:
        print("ROSSO: indice piccolo: %s" % errore)
        return 1
    grande, errore = misura(binario, GRANDE)
    if grande is None:
        print("ROSSO: indice grande: %s" % errore)
        return 1

    byte_p, risposte_p = piccolo
    byte_g, risposte_g = grande
    if byte_g <= byte_p:
        print("ROSSO: il gate non ha forzato due taglie diverse (%d, %d)"
              % (byte_p, byte_g))
        return 1
    print("indice 2^%d = %d byte, indice 2^%d = %d byte, %d domande x 2 verbi"
          % (PICCOLO, byte_p, GRANDE, byte_g, N_DOMANDE))

    errori = 0
    inventate = 0
    for taglia, risposte in ((PICCOLO, risposte_p), (GRANDE, risposte_g)):
        for verbo, domanda, voce in risposte:
            for v in voce:
                if v.get("confidence", 0.0) <= 0.0:
                    inventate += 1
                    if inventate <= 3:
                        print("  [X] (1) 2^%d, %s su %r: %r con confidenza"
                              " %.3f — una collisione non e' una somiglianza"
                              % (taglia, verbo, domanda, v.get("key"),
                                 v.get("confidence", 0.0)))
    if inventate:
        errori += 1
    else:
        print("  [ok] (1) nessun risultato a confidenza zero, a nessuna delle"
              " due taglie")

    forti = 0
    diverse = 0
    for (verbo, domanda, a), (_, _, b) in zip(risposte_p, risposte_g):
        if max(confidenza_massima(a), confidenza_massima(b)) < SOGLIA_FORTE:
            continue
        forti += 1
        if prima(a) != prima(b):
            diverse += 1
            if diverse <= 3:
                print("  [X] (2) %s su %r: prima voce %r a 2^%d, %r a 2^%d"
                      % (verbo, domanda, prima(a), PICCOLO, prima(b), GRANDE))
    if diverse:
        errori += 1
    else:
        print("  [ok] (2) sui vicini forti (>= %.1f) la prima risposta e' la"
              " stessa alle due taglie (%d domande forti)" % (SOGLIA_FORTE,
                                                              forti))

    if errori:
        print("ROSSO: %d promesse rotte — l'indice e' un derivato e non deve"
              " ne' inventare ne' decidere" % errori)
        return 1
    print("VERDE: l'indice non inventa e non decide i vicini forti; puo'"
          " cambiare la coda debole, ed e' dichiarato")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
