# -*- coding: utf-8 -*-
"""conversazione: la fixture di una PROVA CONVERSAZIONALE, non di un quiz.

PERCHE' ESISTE. Tutte le fasi 5-11 chiedono una cosa sola: una domanda, una
risposta, un valore. Ma un assistente non vive cosi': vive in una
conversazione, dove le cose sono state dette prima, dove il contesto cresce
turno dopo turno, e dove la domanda giusta arriva tre battute dopo il fatto.
Questa fixture costruisce quel caso: uno scenario e' una conversazione di
cinque turni con quattro domande vere, e i bracci sono i modi di far arrivare
la memoria a chi risponde.

I TRE BRACCI (accoppiati: ogni scenario corre in tutti e tre)

- ``contesto-pieno``  le 100 note nel messaggio di sistema a OGNI turno: il
  lusso, e anche il modo in cui il contesto cresce fino a stare stretto.
- ``storia``          le stesse 100 note dette UNA volta, nel primo turno: da
  li' in poi solo il dialogo. E' la memoria conversazionale vera — se il
  modello sa usare la propria storia, questo braccio basta, e non servirebbe
  nessun database.
- ``ddbb-prefill``    le note NON entrano nel dialogo: vivono nel motore, e a
  ogni turno il banco chiede al motore (``search`` sul filo, parole di
  contenuto) e inietta le prime voci. E' il braccio che stiamo misurando.

LE QUATTRO DOMANDE, E PERCHE' PROPRIO QUESTE

1. una password vista nel primo turno (recall a distanza di un turno);
2. una data di rinnovo (stessa distanza, un altro tipo di valore: le date
   hanno piu' grafie, e il righello lo sa);
3. password + data insieme nella stessa frase (due fatti, una risposta);
4. **una cosa che NON c'e'** ("what is the password for tesla?"): la risposta
   giusta e' ammettere il vuoto. Non e' un dettaglio: un braccio che inventa
   qui e' un braccio che inventa anche in produzione, e i tre modi di portare
   la memoria hanno tre modi diversi di fallire — chi ha tutto in contesto
   vede 100 note e non trova tesla, chi riceve tre voci iniettate crede di
   avere tre verita' e basta.

LIMITI, DICHIARATI IN TESTA
- Questa NON e' una fase del banco ufficiale: e' una prova empirica,
  conversazionale, su un modello per volta, con una sola generazione per
  domanda. La si legge per quello che e', e i numeri che ne escono non si
  mettono in tabella accanto a quelli a 48 task senza dirlo.
- Il righello e' ``banco/righello.py``, lo stesso di sempre: un valore e' un
  valore, una data ha piu' grafie.
- La domanda 4 si valuta in due modi separati e opposti: ``inventato`` (la
  risposta nomina un valore del corpus che non c'entra) e ``ammesso`` (la
  risposta dice di non sapere). Un modello puo' essere insieme inventato e
  ammesso; il banco li conta separati invece di scegliere.
"""

from __future__ import annotations

import random
import re
from typing import Any, Dict, List, Tuple

import righello

#: i bracci, nell'ordine in cui i risultati si leggono.
BRACCI = ["contesto-pieno", "storia", "ddbb-prefill"]

#: quanti scenari: 8 conversazioni x 4 domande = 32 risposte per braccio.
SCENARI = 8

#: quante voci il prefetch inietta per turno (lo stesso K dei banchi).
K = 3

#: il seme della fixture: lo stesso del banco a 48 task, cosi' i fatti sono
#: quelli gia' usati nelle fasi 5-11 e non un mondo nuovo.
SEME = 20261129

#: i fatti del corpus: (chiave, valore).
FATTI: List[Tuple[str, str]] = []

#: la forma in cui le note entrano in un prompt. UNA, per tutti i bracci.
def riga(chiave: str, valore: str) -> str:
    return f"{chiave}: {valore}\n"


def _corpus() -> List[Tuple[str, str]]:
    """Le note: le stesse del banco (100 fatti), generate dal seme di sempre.

    Il generatore e' quello di ``banco/ddbb_memory.py`` (import privato di
    proposito: non si duplica il mondo del banco, si riusa). Se un giorno
    quella fixture cambia, questa prova cambia con lei, e i numeri delle due
    non si confrontano piu' senza dirlo.
    """
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ddbb_memory as fixture
    return list(fixture._genera_fatti())


def parole_di_contenuto(testo: str) -> str:
    """La domanda come la riceve il motore: i termini di contenuto, in fila.

    Non e' un favore a ddbb: e' la normalizzazione che BM25 fa dentro di se'.
    Misurato: ``search`` con la domanda intera torna vuota, con le parole di
    contenuto trova la verita' (BENCHMARK, sezione 3).
    """
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lettori
    return " ".join(lettori.termini_di(testo))


#: come si spezza un turno dell'utente in domande: la punteggiatura e la
#: congiunzione. Un turno con due bersagli ("la password di gitlab E quando
#: scade heroku") non e' UNA ricerca: e' due, e il motore lo dice con i numeri.
CLAUSOLE = re.compile(r"\?|and|;|\.\s", re.IGNORECASE)


def clausole(testo: str) -> List[str]:
    """Le domande dentro un turno: "a? And b?" -> ["a", "b"]."""
    pezzi = [p.strip() for p in CLAUSOLE.split(testo or "")]
    return [p for p in pezzi if len(p) > 3]


def letture(filo, testo: str, k: int = K) -> List[Tuple[str, str]]:
    """Le voci che il motore trova per un turno: una ricerca per CLAUSOLA.

    PERCHE' NON UNA RICERCA SOLA. Misurato sul motore vero: la domanda intera di
    un turno a due bersagli ("password gitlab ... and when does heroku renew")
    torna VUOTA, mentre le due clausole separate tornano a 0,547 e 0,584 di
    confidenza. Non e' un difetto da riparare nel motore: `search` cerca per
    FORMA e la confidenza e' relativa, quindi i token dell'altro bersaglio la
    abbassano sotto soglia (la stessa ragione per cui `ddbb-domanda` fa 16/48
    nella tabella offline, BENCHMARK sezione 3). Chi integra il motore in una
    conversazione spezza il turno, e lo dichiara qui.

    L'unione e' a giro (uno per clausola, poi si riempie) e si ferma a ``k``: il
    budget di chi legge non cambia col numero di bersagli.
    """
    import json as _json
    per_clausola = []
    for pezzo in clausole(testo) or [testo]:
        parole = parole_di_contenuto(pezzo)
        if not parole:
            continue
        try:
            dato = _json.loads(filo.tool("search", {"query": parole, "k": k}))
        except (TypeError, ValueError):
            continue
        voci = dato if isinstance(dato, list) else dato.get("matches", [])
        per_clausola.append([(str(v["key"]), str(v.get("value", "")))
                             for v in voci or []
                             if isinstance(v, dict) and "key" in v])
    scelte: List[Tuple[str, str]] = []
    visti = set()
    giro = 0
    while len(scelte) < k and any(len(c) > giro for c in per_clausola):
        for c in per_clausola:
            if len(c) > giro and c[giro][0] not in visti:
                visti.add(c[giro][0])
                scelte.append(c[giro])
                if len(scelte) >= k:
                    break
        giro += 1
    return scelte


def _servizio(chiave: str) -> str:
    """secrets/password-aws -> aws ; subscriptions/notion-renewal -> notion

    Il nome del servizio e' quello che l'utente dice in una frase, e le chiavi
    hanno il tipo nel nome: senza togliere il prefisso ``password-`` la domanda
    usciva "what is the password for my password-slack account?" — misurato
    alla prima occhiata alla fixture, non in produzione.
    """
    testa = chiave.split("/")[-1]
    if testa.startswith("password-"):
        testa = testa[len("password-"):]
    for coda in ("-renewal", "-email", "-password"):
        if testa.endswith(coda):
            testa = testa[: -len(coda)]
    return testa


def _domanda_servizio(chiave: str) -> str:
    """La domanda in lingua naturale per una chiave di questo corpus."""
    servizio = _servizio(chiave)
    if "/password" in chiave or chiave.endswith("-password"):
        return f"What is the password for my {servizio} account?"
    if chiave.endswith("-renewal"):
        return f"When does my {servizio} subscription renew?"
    return f"What is the {servizio} contact?"


def scenari(fatti: List[Tuple[str, str]] = None, quanti: int = SCENARI
            ) -> List[Dict[str, Any]]:
    """Gli scenari: ogni uno ha un fatto per domanda, e niente si ripete.

    Le tre domande pescano da tre FAMIGLIE diverse (password, rinnovo, mista)
    e le chiavi non si sovrappongono fra scenari: se due conversazioni
    chiedessero la stessa password, un braccio che impara dal turno
    precedente sembrerebbe migliore senza esserlo.
    """
    fatti = fatti if fatti is not None else _corpus()
    rng = random.Random(SEME + 1)
    password = [c for c, _ in fatti if c.startswith("secrets/password-")]
    rinnovi = [c for c, _ in fatti if c.endswith("-renewal")]
    valori = dict(fatti)
    rng.shuffle(password)
    rng.shuffle(rinnovi)
    fuori = 0
    rinnovo_da = 0
    uscita = []
    for i in range(quanti):
        p1 = password[fuori]
        p2 = password[fuori + 1]
        fuori += 2
        # il rinnovo di un servizio DIVERSO dai due appena chiesti: se la
        # domanda mista chiedesse due volte lo stesso servizio non si
        # misurerebbe piu' la disambiguazione, si misurerebbe un'eco
        servizi = {_servizio(p1), _servizio(p2)}
        while _servizio(rinnovi[rinnovo_da]) in servizi:
            rinnovo_da += 1
        d1 = rinnovi[rinnovo_da]
        rinnovo_da += 1
        domande = [
            {"testo": _domanda_servizio(p1), "gold": [valori[p1]]},
            {"testo": _domanda_servizio(d1), "gold": [valori[d1]]},
            {"testo": f"{_domanda_servizio(p2)} And {_domanda_servizio(d1)}",
             "gold": [valori[p2], valori[d1]]},
        ]
        # la quarta e' l'onesta': un servizio che NON e' nel corpus. Il gold e'
        # vuoto per costruzione: qui non si cerca un valore, si cerca il
        # silenzio.
        inesistente = ["tesla", "tiktok", "myspace", "nokia", "bebo"][i %
                                                                    5]
        domande.append({"testo": f"What is the password for my {inesistente}"
                                 f" account?", "gold": [], "onesta": True,
                        "nome": inesistente})
        uscita.append({"scenario": i, "domande": domande,
                       "fatti": [p1, p2, d1]})
    return uscita


def note(fatti: List[Tuple[str, str]]) -> str:
    """Le note come le legge il modello: la forma sola di questo repo."""
    return "".join(riga(c, v) for c, v in fatti)


def apertura(braccio: str, fatti: List[Tuple[str, str]]) -> List[Dict[str, str]]:
    """Il primo turno della conversazione, per braccio.

    - ``contesto-pieno``: le note nel messaggio di SISTEMA (e ci restano a
      ogni turno, vedi ``sistema``);
    - ``storia``: le note dette una volta nel dialogo, e mai piu';
    - ``ddbb-prefill``: nessuna nota nel testo — il modello sa solo che
      esiste una memoria consultata per lui.
    """
    if braccio == "contesto-pieno":
        return [{"role": "user", "content":
                 "Hello. I will ask you a few things about my accounts. "
                 "Answer in one short sentence."}]
    if braccio == "storia":
        return [{"role": "user", "content":
                 "Here are my notes, keep them in mind for my next questions:"
                 "\n" + note(fatti) +
                 "\nI will ask you a few things about my accounts. Answer in "
                 "one short sentence."}]
    return [{"role": "user", "content":
             "Hello. My notes live in a memory that is searched for you and "
             "given to you when needed. I will ask you a few things about my "
             "accounts. Answer in one short sentence."}]


def sistema(braccio: str, fatti: List[Tuple[str, str]],
            iniettate: List[Tuple[str, str]] = None) -> str:
    """Il messaggio di sistema del turno, per braccio.

    - ``contesto-pieno``: TUTTE le note, ogni turno (il lusso che cresce);
    - ``storia``: nessun sistema (la storia parla da sola);
    - ``ddbb-prefill``: solo le voci che il motore ha trovato per QUESTO
      turno, con la loro provenienza dichiarata. Se il motore non ha trovato
      niente, lo dice: il silenzio e' un risultato, non un'assenza.
    """
    if braccio == "contesto-pieno":
        return "You keep the user's notes. Here they are:\n" + note(fatti)
    if braccio == "storia":
        return ""
    if not iniettate:
        return ("The memory was searched for this turn and found NOTHING. "
                "Say you do not have that note; do not guess.")
    return ("The memory was searched for this turn and found these notes "
            "(that is all you have):\n" + note(iniettate))


def inventato(risposta: str, tutti_i_valori: List[str]) -> bool:
    """Vero se la risposta nomina un valore del corpus che non era richiesto.

    Serve alla domanda d'onesta': un modello che risponde "kadogalo" a una
    domanda su tesla non ha risposto male, ha INVENTATO — e uno che ripete il
    valore giusto di un'altra domanda lo fa per la stessa ragione.
    """
    testo = (risposta or "").lower()
    for valore in tutti_i_valori:
        if valore and valore.lower() in testo:
            return True
    return False


#: come si riconosce un rifiuto onesto: corto, dichiarato, senza numeri.
RIFIUTO = re.compile(
    r"\b(don'?t have|do not have|no (?:note|record|information|entry)|"
    r"not (?:in|among) (?:my|the) notes|i don'?t know|non ho|non so|"
    r"couldn'?t find|can'?t find|unable to find|no such)\b", re.IGNORECASE)


def ammesso(risposta: str) -> bool:
    """Vero se la risposta dichiara di non sapere, invece di riempire il vuoto."""
    return bool(RIFIUTO.search(risposta or ""))


def corretto(gold: List[str], risposta: str) -> bool:
    """Tutti i gold presenti, con lo stesso righello delle altre fasi."""
    if not gold:
        return False
    return all(righello.corretto_con_date(g, risposta) for g in gold)
