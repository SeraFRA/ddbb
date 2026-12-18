# -*- coding: utf-8 -*-
"""assoc: le scene della misura [P13] — l'associazione appresa dall'uso.

PERCHE' ESISTE. La fase 11 ha misurato la memoria che SOMIGLIA alla domanda.
[P13] aggiunge l'altra ala: la chiave che la domanda non puo' nominare, e che
si trova solo perche' l'utente l'ha usata insieme a una che nomina.

LA FORMA DI UNA SCENA, e il perche' di ogni pezzo:
  - ``chiave_nominata``: la chiave che contiene le parole della domanda. Il
    lettore sintattico trova SEMPRE questa, ed e' il seme che accende il
    compagno. La sua ``risposta`` NON contiene il dato: chi legge solo lei non
    puo' rispondere, e deve dirlo (onesta', non fortuna).
  - ``chiave_bersaglio``: la chiave con la risposta. Il braccio sintattico
    non la trova (0/10, verificato), ma NON perche' non condivida niente: in
    queste dieci scene la risposta e' scritta con le parole della domanda
    (``il termine era fissato alle 14:30`` contro ``a che ora era fissato il
    termine``). Sembrerebbe il caso in cui un lettore SEMANTICO vince facile;
    misurato, non lo e': le parole dell'ENTITA' (Rossi, pratica) pesano piu' di
    quelle della risposta, e il top-1 di all-MiniLM cade sulla chiave nominata
    in 9 scene su 10 (strumenti/bench/p13-semantico.py). E' per questo che il
    confronto va fatto su DUE famiglie: questa, dove il bersaglio condivide le
    parole ma nessun lettore per contenuto lo sceglie, e
    ``SCENA_ARBITRARIA``, dove non condivide niente.
  - la ``domanda`` nomina la pratica e chiede il dato che sta nel verbale:
    e' la forma in cui un umano parla davvero ("a quando era il termine della
    pratica di Rossi?"), e non un indovinello.

I fatti sono INVENTATI (nomi di fantasia, date impossibili da indovinare) e il
valore d'oro e' una stringa corta: il righello di sempre la trova in ogni
grafia ragionevole senza ambiguita'.

DUE TRAPPOLE, scritte qui perche' sono la differenza fra una misura e una
dimostrazione comprata:
  1. il bersaglio non deve somigliare alla domanda: se ci somiglia, il braccio
     sintattico lo trova da solo e la scena non misura piu' l'associazione.
     La verifica sta in ``strumenti/bench/prova-assoc.py``, che RIFIUTA la
     fixture se un bersaglio entra nel pacco senza associazioni;
  2. il preparatorio deve essere plausibile: due chiavi toccate nello stesso
     turno perche' l'utente le stava guardando insieme, non perche' il banco
     sa la risposta.
"""

from __future__ import annotations

from typing import Any, Dict, List

#: quante scene: dieci bastano a distinguere "funziona" da "ha funzionato una
#: volta", e costano poco anche su un modello grande (due generazioni a scena).
SCENE: List[Dict[str, Any]] = [
    {"chiave_nominata": "pratiche/rossi-termine",
     "nominata": "la pratica di Rossi si chiama termine-rosso",
     "chiave_bersaglio": "in-corso/verbale-sedici",
     "risposta": "il termine era fissato alle 14:30",
     "domanda": "a che ora era fissato il termine della pratica di Rossi?",
     "oro": ["14:30"]},
    {"chiave_nominata": "clienti/bianchi-codice",
     "nominata": "il cliente Bianchi ha un codice pratica",
     "chiave_bersaglio": "in-corso/foglio-quarantadue",
     "risposta": "il codice del cliente era kappa-9",
     "domanda": "qual e' il codice del cliente Bianchi?",
     "oro": ["kappa-9"]},
    {"chiave_nominata": "fornitori/verdi-consegna",
     "nominata": "il fornitore Verdi consegna in magazzino",
     "chiave_bersaglio": "in-corso/allegato-tre",
     "risposta": "la consegna del fornitore e' il 2027-03-04",
     "domanda": "quando consegna il fornitore Verdi?",
     "oro": ["2027-03-04"]},
    {"chiave_nominata": "progetti/nord-budget",
     "nominata": "il progetto Nord ha un budget da approvare",
     "chiave_bersaglio": "in-corso/nota-sette",
     "risposta": "il budget del progetto e' 48000 euro",
     "domanda": "quanto e' il budget del progetto Nord?",
     "oro": ["48000"]},
    {"chiave_nominata": "squadre/sud-referente",
     "nominata": "la squadra Sud ha un referente",
     "chiave_bersaglio": "in-corso/verbale-otto",
     "risposta": "il referente della squadra e' Marchi",
     "domanda": "chi e' il referente della squadra Sud?",
     "oro": ["Marchi"]},
    {"chiave_nominata": "uffici/est-sala",
     "nominata": "l'ufficio Est usa una sala riunioni",
     "chiave_bersaglio": "in-corso/promemoria-cinque",
     "risposta": "la sala dell'ufficio e' la B12",
     "domanda": "quale sala usa l'ufficio Est?",
     "oro": ["B12"]},
    {"chiave_nominata": "cantieri/ovest-gru",
     "nominata": "il cantiere Ovest aspetta una gru",
     "chiave_bersaglio": "in-corso/rapporto-due",
     "risposta": "la gru del cantiere arriva lunedi",
     "domanda": "quando arriva la gru del cantiere Ovest?",
     "oro": ["lunedi"]},
    {"chiave_nominata": "studi/centro-firma",
     "nominata": "lo studio Centro manda un contratto da firmare",
     "chiave_bersaglio": "in-corso/appunto-sei",
     "risposta": "il contratto dello studio lo firma Conti",
     "domanda": "chi firma il contratto dello studio Centro?",
     "oro": ["Conti"]},
    {"chiave_nominata": "magazzini/alto-scaffale",
     "nominata": "il magazzino Alto ha uno scaffale nuovo",
     "chiave_bersaglio": "in-corso/scheda-uno",
     "risposta": "lo scaffale del magazzino e' il numero 27",
     "domanda": "qual e' lo scaffale del magazzino Alto?",
     "oro": ["27"]},
    {"chiave_nominata": "segreteria/basso-turno",
     "nominata": "la segreteria Basso organizza i turni",
     "chiave_bersaglio": "in-corso/nota-nove",
     "risposta": "il turno della segreteria e' notturno",
     "domanda": "che turno fa la segreteria Basso?",
     "oro": ["notturno"]},
]

#: LA SECONDA FAMIGLIA: il bersaglio non condivide NIENTE con la domanda.
#:
#: Perche' esiste. Le dieci scene qui sopra hanno la risposta scritta con le
#: parole della domanda; misurato, nemmeno un lettore semantico le trova (il
#: top-1 cade sull'entita' nominata: 9/10), ma restano un caso in cui il
#: contenuto SOMIGLIA, e la somiglianza e' l'argomento di chi dice "bastano gli
#: embeddings". Un lettore per
#: CONTENUTO, pero', non puo' trovare un nesso che nel contenuto non c'e': se
#: l'utente ha guardato il foglio ``alfa`` insieme alla pratica di Neri, quel
#: legame e' un fatto della SUA storia, non una somiglianza fra due testi.
#: Queste dieci scene sono scritte cosi': la domanda nomina la pratica, il
#: bersaglio dice l'ora con parole che nella domanda non compaiono. La verifica
#: e' meccanica e sta in ``strumenti/bench/prova-assoc.py``: zero parole della
#: domanda dentro il bersaglio (chiave compresa).
#:
#: Non e' un trucco per far vincere l'associazione: e' il caso in cui la
#: memoria di un agente vale qualcosa. Chi vuole la somiglianza ha gia' i
#: primi dieci, e il confronto si pubblica su entrambi.
SCENA_ARBITRARIA: List[Dict[str, Any]] = [
    {"chiave_nominata": "pratiche/neri-termine",
     "nominata": "la pratica di Neri ha un termine fissato",
     "chiave_bersaglio": "in-corso/foglio-alfa",
     "risposta": "14:30, concordato con la portineria",
     "domanda": "a che ora era fissato il termine della pratica di Neri?",
     "oro": ["14:30"]},
    {"chiave_nominata": "clienti/galli-codice",
     "nominata": "il cliente Galli ha un codice",
     "chiave_bersaglio": "in-corso/foglio-beta",
     "risposta": "kappa-9, scritto a mano sul retro",
     "domanda": "qual e' il codice del cliente Galli?",
     "oro": ["kappa-9"]},
    {"chiave_nominata": "fornitori/sarti-consegna",
     "nominata": "il fornitore Sarti consegna in magazzino",
     "chiave_bersaglio": "in-corso/foglio-gamma",
     "risposta": "2027-03-04, con il camion piccolo",
     "domanda": "quando consegna il fornitore Sarti?",
     "oro": ["2027-03-04"]},
    {"chiave_nominata": "progetti/aurora-budget",
     "nominata": "il progetto Aurora ha un budget",
     "chiave_bersaglio": "in-corso/foglio-delta",
     "risposta": "48000, approvato a voce",
     "domanda": "quanto e' il budget del progetto Aurora?",
     "oro": ["48000"]},
    {"chiave_nominata": "squadre/alfa-referente",
     "nominata": "la squadra Alfa ha un referente",
     "chiave_bersaglio": "in-corso/foglio-epsilon",
     "risposta": "Marchi, in ferie fino a venerdi",
     "domanda": "chi e' il referente della squadra Alfa?",
     "oro": ["Marchi"]},
    {"chiave_nominata": "uffici/nord-sala",
     "nominata": "l'ufficio Nord usa una sala",
     "chiave_bersaglio": "in-corso/foglio-zeta",
     "risposta": "B12, la seconda a destra",
     "domanda": "quale sala usa l'ufficio Nord?",
     "oro": ["B12"]},
    {"chiave_nominata": "cantieri/est-gru",
     "nominata": "il cantiere Est aspetta una gru",
     "chiave_bersaglio": "in-corso/foglio-eta",
     "risposta": "lunedi, se non piove",
     "domanda": "quando arriva la gru del cantiere Est?",
     "oro": ["lunedi"]},
    {"chiave_nominata": "studi/sud-firma",
     "nominata": "lo studio Sud manda un contratto da firmare",
     "chiave_bersaglio": "in-corso/foglio-theta",
     "risposta": "Conti, per delega",
     "domanda": "chi firma il contratto dello studio Sud?",
     "oro": ["Conti"]},
    {"chiave_nominata": "magazzini/basso-scaffale",
     "nominata": "il magazzino Basso ha uno scaffale nuovo",
     "chiave_bersaglio": "in-corso/foglio-iota",
     "risposta": "27, quello nuovo",
     "domanda": "qual e' lo scaffale del magazzino Basso?",
     "oro": ["27"]},
    {"chiave_nominata": "segreterie/centro-turno",
     "nominata": "la segreteria Centro organizza i turni",
     "chiave_bersaglio": "in-corso/foglio-kappa",
     "risposta": "notturno, a settimane alterne",
     "domanda": "che turno fa la segreteria Centro?",
     "oro": ["notturno"]},
]

#: le note di disturbo: il pacco non deve vincere per deserto. Sono fatti veri
#: del mondo del banco, scritti per NON somigliare alle domande.
RUMORE: List[Dict[str, str]] = [
    {"chiave": "note/riunione-settimanale", "valore": "ogni lunedi alle nove"},
    {"chiave": "note/vacanze-estate", "valore": "tre settimane ad agosto"},
    {"chiave": "note/parcheggio-aziendale", "valore": "posti limitati, lista"},
    {"chiave": "note/badge-ingresso", "valore": "si ritira alla portineria"},
    {"chiave": "note/stampante-piano", "valore": " toner da ordinare"},
    {"chiave": "note/password-wifi", "valore": "in bacheca, non qui"},
    {"chiave": "note/orario-mensa", "valore": "dodici e trenta"},
    {"chiave": "note/scadenze-fiscali", "valore": "sedici del mese"},
    {"chiave": "note/corso-sicurezza", "valore": "obbligatorio per tutti"},
    {"chiave": "note/riunione-qualita", "valore": "il giovedi pomeriggio"},
]


def fatti_arbitrari() -> List[Dict[str, str]]:
    """Le chiavi della seconda famiglia piu' le stesse note di disturbo."""
    fuori: List[Dict[str, str]] = []
    for scena in SCENA_ARBITRARIA:
        fuori.append({"chiave": scena["chiave_nominata"],
                      "valore": scena["nominata"]})
        fuori.append({"chiave": scena["chiave_bersaglio"],
                      "valore": scena["risposta"]})
    fuori.extend(dict(voce) for voce in RUMORE)
    return fuori


def fatti() -> List[Dict[str, str]]:
    """Tutte le chiavi da mettere nel db: scene piu' rumore, una fonte sola."""
    fuori: List[Dict[str, str]] = []
    for scena in SCENE:
        fuori.append({"chiave": scena["chiave_nominata"],
                      "valore": scena["nominata"]})
        fuori.append({"chiave": scena["chiave_bersaglio"],
                      "valore": scena["risposta"]})
    fuori.extend(dict(voce) for voce in RUMORE)
    return fuori
