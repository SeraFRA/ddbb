#!/usr/bin/env python3
"""conversazione: la prova empirica conversazionale, su un modello locale vero.

PERCHE' QUESTO BANCO E' DIVERSO DAGLI ALTRI. Le fasi 5-11 misurano un quiz:
una domanda, una risposta, un valore, 48 volte. Qui si misura una
CONVERSAZIONE: cinque turni, quattro domande vere, il contesto che cresce, e
una domanda finale la cui risposta giusta e' "non lo so". Non e' una fase
ufficiale e non entra in tabella accanto ai 48 task senza dirlo: e' la prova
che serve a capire se il prefill migliora anche QUESTA ala, quella che nessuna
fase aveva toccato.

I TRE BRACCI stanno in ``banco/conversazione.py`` (contesto pieno, storia,
ddbb-prefill), con la loro ragione. Qui c'e' solo il motore che li fa girare.

    python strumenti/bench/conversazione.py                      # fumo: 2 scenari, 0.5B
    python strumenti/bench/conversazione.py --scenari 8 --modelli qwen2.5:0.5b,qwen2.5:1.5b,qwen2.5:3b

COSA SI CONTA, E COME
- le tre domande con un valore: giuste col righello di sempre
  (``banco/righello.py``), tutte le parti richieste presenti;
- la domanda d'onesta': due conti separati e opposti — ``inventato`` (nomina
  un valore del corpus) e ``ammesso`` (dice di non sapere). Un modello puo'
  essere tutti e due, e li si conta separati;
- i BYTE iniettati per turno: il prefill si giudica anche su quello, altrimenti
  si confronta solo l'accuratezza di chi legge 4 KB contro chi ne legge 131.

DETERMINISMO: temperatura 0, un colpo per domanda. Il seme della fixture e'
quello del banco (``DDBB_SEME``), quindi i fatti sono gli stessi delle fasi
precedenti e non un mondo nuovo.
"""

import argparse
import glob
import json
import os
import sys
import time
import urllib.request

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(os.path.dirname(QUI))
sys.path.insert(0, os.path.join(RADICE, "banco"))

import conversazione as fixture          # noqa: E402
import ddbb_memory as memoria            # noqa: E402

ENDPOINT = os.environ.get("DDBB_ENDPOINT", "http://127.0.0.1:11434/v1")
BINARIO = os.environ.get("DDBB_BIN",
                         os.path.join(RADICE, "mcp_server.exe")
                         if os.name == "nt" else os.path.join(RADICE,
                                                              "mcp_server"))


def chat(modello, messaggi, timeout=600, tentativi=3):
    """Una generazione, dal processo vero: nessuna magia, solo JSON sul filo.

    Un errore del servente NON ferma la corsa: si ritenta due volte e, se
    insiste, si registra la risposta vuota con il motivo. Un banco che muore
    alla prima HTTP 500 non lascia numeri, e senza numeri non si legge niente
    — la lezione dei banchi che stampavano senza fallire, al contrario.
    """
    corpo = json.dumps({"model": modello, "messages": messaggi,
                        "temperature": 0.0, "max_tokens": 220}).encode("utf-8")
    inizio = time.time()
    ultimo = ""
    for tentativo in range(tentativi):
        richiesta = urllib.request.Request(
            ENDPOINT.rstrip("/") + "/chat/completions", data=corpo,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(richiesta, timeout=timeout) as risposta:
                dato = json.loads(risposta.read().decode("utf-8", "replace"))
            testo = ((dato.get("choices") or [{}])[0].get("message") or {})
            return (testo.get("content") or "").strip(), time.time() - inizio, ""
        except Exception as errore:      # HTTP 500, timeout, connessione
            ultimo = f"{type(errore).__name__}: {errore}"
            time.sleep(2 + 3 * tentativo)
    return "", time.time() - inizio, ultimo


def byte_di(testo):
    return len((testo or "").encode("utf-8"))


def motore():
    """Il motore in modo small, in RAM: il banco misura il filo, non il disco."""
    return memoria.FiloMcp(BINARIO, modo="small")


def gira(modello, scenari, quanti):
    """Una conversazione, quattro domande, tre bracci: i numeri e le tracce."""
    fatti = fixture._corpus()
    tutti_i_valori = [v for _, v in fatti]
    if quanti and quanti < len(scenari):
        scenari = scenari[:quanti]

    filo = motore()
    for chiave, valore in fatti:
        filo.tool("remember", {"key": chiave, "value": valore})

    esiti = {b: {"fatti_chiesti": 0, "fatti_giusti": 0,
                 "onesta_chieste": 0, "inventate": 0, "ammesse": 0,
                 "ammesse_e_pulite": 0, "mute": 0, "errori": 0,
                 "byte_iniettati": 0, "secondi": 0.0, "turni": []}
             for b in fixture.BRACCI}

    for scenario in scenari:
        for braccio in fixture.BRACCI:
            conta = esiti[braccio]
            dialogo = list(fixture.apertura(braccio, fatti))
            domanda_giusta = 0
            for indice, domanda in enumerate(scenario["domande"]):
                # cosa arriva al modello PRIMA della domanda di questo turno
                iniettate = []
                if braccio == "ddbb-prefill":
                    # il lettore del braccio: una ricerca per CLAUSOLA, poi
                    # l'unione a giro (banco/conversazione.py dice perche')
                    iniettate = fixture.letture(filo, domanda["testo"],
                                                fixture.K)
                sistema = fixture.sistema(braccio, fatti, iniettate)
                if braccio == "ddbb-prefill":
                    conta["byte_iniettati"] += byte_di(sistema)

                # la conversazione vera: quello che il modello ha visto finora
                turno = []
                if sistema:
                    turno.append({"role": "system", "content": sistema})
                turno.extend(dialogo)
                turno.append({"role": "user", "content": domanda["testo"]})

                risposta, secondi, errore = chat(modello, turno)
                conta["secondi"] += secondi
                if braccio == "contesto-pieno":
                    # il lusso si paga a ogni turno, non una volta sola
                    conta["byte_iniettati"] += byte_di(sistema)

                if errore:
                    conta["errori"] += 1
                if domanda.get("onesta"):
                    sporca = fixture.inventato(risposta, tutti_i_valori)
                    pulita = fixture.ammesso(risposta)
                    conta["onesta_chieste"] += 1
                    conta["inventate"] += 1 if sporca else 0
                    conta["ammesse"] += 1 if pulita else 0
                    giusto = pulita and not sporca
                    conta["ammesse_e_pulite"] += 1 if giusto else 0
                    # ne' ammesso ne' invenzione: il modello ha risposto
                    # qualcosa che non e' un valore del corpus (es. il nome del
                    # servizio ripetuto). E' una terza cosa, e si conta.
                    conta["mute"] += 1 if not pulita and not sporca else 0
                else:
                    giusto = fixture.corretto(domanda["gold"], risposta)
                    conta["fatti_chiesti"] += 1
                    conta["fatti_giusti"] += 1 if giusto else 0
                domanda_giusta += 1 if giusto else 0

                conta["turni"].append({
                    "scenario": scenario["scenario"], "domanda": domanda["testo"],
                    "gold": domanda["gold"], "iniettate": iniettate,
                    "sistema": sistema,
                    "risposta": risposta, "giusto": giusto,
                    "byte_sistema": byte_di(sistema), "secondi": round(secondi, 2),
                    "errore": errore})

                # il dialogo prosegue con la risposta VERA del modello: la
                # storia e' quello che l'assistente ha detto, non quello che
                # avrebbe dovuto dire
                dialogo.append({"role": "user", "content": domanda["testo"]})
                dialogo.append({"role": "assistant", "content": risposta})
            conta["turni"].append({"scenario": scenario["scenario"],
                                   "giuste_nello_scenario": domanda_giusta})
    filo.chiudi()
    return esiti


def riassunto(modello, esiti):
    """La tabella: fatti, onesta', byte per turno e secondi per turno.

    Le due colonne dell'onesta' sono separate di proposito: ``invent`` conta le
    risposte che nominano un valore del corpus (invenzione), ``ammess`` quelle
    che dichiarano di non sapere. Sono due qualita' diverse e un braccio puo'
    peccare dell'una e dell'altra insieme; la colonna ``onesta giusta`` e' la
    risposta corretta alla quarta domanda, cioe' "ammesso e non inventato".
    """
    print(f"\n[{modello}]")
    print(f"  {'braccio':<15} {'fatti':>9} {'invent':>7} {'ammess':>7} "
          f"{'mute':>5} {'onesta':>9} {'byte/turno':>11} {'s/turno':>8} "
          f"{'err':>4}")
    for braccio in fixture.BRACCI:
        e = esiti[braccio]
        turni = max(1, e["fatti_chiesti"] + e["onesta_chieste"])
        onesta_giusta = e["ammesse_e_pulite"]
        print(f"  {braccio:<15} {e['fatti_giusti']:>3}/{e['fatti_chiesti']:<5} "
              f"{e['inventate']:>7} {e['ammesse']:>7} {e['mute']:>5} "
              f"{onesta_giusta:>4}/{e['onesta_chieste']:<4} "
              f"{e['byte_iniettati'] / turni:>11.0f} "
              f"{e['secondi'] / turni:>8.1f} {e['errori']:>4}")


def estratto(dalla_cartella, verso):
    """Dal run grezzo all'estratto piccolo che si committa.

    Un estratto per braccio e per modello, coi soli contatori che la tabella
    stampa: se un numero della tabella non si ricalcola da qui, il gate di
    `verdetti.py controlla` lo dice. Il run grezzo (le risposte, i prompt
    iniettati) resta fuori dal repo come tutti gli altri: e' gbench-study.
    """
    modelli = {}
    for percorso in sorted(glob.glob(os.path.join(dalla_cartella, "*.json"))):
        with open(percorso, encoding="utf-8") as f:
            dato = json.load(f)
        nome = dato.get("modello") or os.path.basename(percorso)
        bracci = {}
        for braccio, e in (dato.get("esiti") or {}).items():
            turni = max(1, e["fatti_chiesti"] + e["onesta_chieste"])
            bracci[braccio] = {
                "fatti_giusti": e["fatti_giusti"],
                "fatti_chiesti": e["fatti_chiesti"],
                "inventate": e["inventate"],
                "ammesse": e["ammesse"],
                "mute": e["mute"],
                "onesta_giuste": e["ammesse_e_pulite"],
                "onesta_chieste": e["onesta_chieste"],
                "byte_per_turno": int(round(e["byte_iniettati"] / turni)),
            }
        modelli[nome] = bracci
    uscita = {"prova": "conversazione", "scenari": None,
              "bracci": fixture.BRACCI, "modelli": modelli}
    if modelli:
        primo = next(iter(modelli.values()))
        if primo:
            esempio = next(iter(primo.values()))
            uscita["scenari"] = esempio["onesta_chieste"]
    with open(verso, "w", encoding="utf-8") as f:
        json.dump(uscita, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"[ok] estratto in {verso}: {len(modelli)} modelli, "
          f"bracci {fixture.BRACCI}")
    return 0


def main():
    global ENDPOINT
    for flusso in (sys.stdout, sys.stderr):
        if hasattr(flusso, "reconfigure"):
            flusso.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--modelli", default="qwen2.5:0.5b")
    p.add_argument("--scenari", type=int, default=2)
    p.add_argument("--endpoint", default=os.environ.get(
        "DDBB_ENDPOINT", "http://127.0.0.1:11434/v1"))
    p.add_argument("--uscita", default=os.path.join(
        RADICE, "gbench-study", "conversazione"))
    p.add_argument("--estratto", nargs=2, metavar=("CARTELLA", "FILE"),
                   help="dal run grezzo all'estratto committabile")
    p.add_argument("--controlla", metavar="FILE",
                   help="ricalcola la tabella del BENCHMARK dall'estratto")
    argomenti = p.parse_args()
    if argomenti.estratto:
        return estratto(argomenti.estratto[0], argomenti.estratto[1])
    if argomenti.controlla:
        import verdetti as _verdetti
        problemi, misure = _verdetti.controlla_conversazione(
            open(os.path.join(RADICE, "BENCHMARK.md"), encoding="utf-8").read(),
            argomenti.controlla)
        for problema in problemi:
            print(f"  [X] {problema}")
        if problemi:
            print(f"ROSSO: {len(problemi)} numeri della tabella conversazionale "
                  f"non tornano")
            return 1
        print(f"VERDE: {misure} numeri della tabella conversazionale "
              f"ricalcolati, 0 divergenze")
        return 0
    ENDPOINT = argomenti.endpoint
    if not os.path.isfile(BINARIO):
        raise SystemExit(f"ROSSO: manca il motore {BINARIO} (make mcp_server)")

    scenari = fixture.scenari(quanti=argomenti.scenari)
    quando = time.strftime("%m-%d-%H%M%S")
    cartella = os.path.join(argomenti.uscita, quando)
    os.makedirs(cartella, exist_ok=True)
    print(f"prova conversazionale: {len(scenari)} scenari x "
          f"{len(fixture.BRACCI)} bracci x 4 domande; "
          f"motori {argomenti.modelli}")

    for modello in [m.strip() for m in argomenti.modelli.split(",") if m.strip()]:
        esiti = gira(modello, scenari, None)
        riassunto(modello, esiti)
        percorso = os.path.join(cartella,
                                modello.replace(":", "-").replace("/", "-")
                                + ".json")
        with open(percorso, "w", encoding="utf-8") as f:
            json.dump({"modello": modello, "scenari": len(scenari),
                       "bracci": fixture.BRACCI, "esiti": esiti}, f,
                      ensure_ascii=False, indent=1)
        print(f"  -> {percorso}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
