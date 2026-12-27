# -*- coding: utf-8 -*-
"""prova-filo.py — il gate del vocabolario del filo, una fonte sola.

Perche' esiste. Il 10-12-2026 il rinomina dall'italiano all'inglese ha
toccato tre file di prodotto su quattro: `prefetch_cliente.c` continuava a
leggere `trovate`/`chiave` contro un server che rispondeva `matches`/`key`,
e il cliente della lavagna e' restato CIECO — nessun errore sul filo, zero
voci lette, il cursore fermo. Fail-open: il caso peggiore, quello che nessuno
vede finche' non lo dice un gate. Il vocabolario vive ora in `filo.h`, con tre
prefissi che dicono il RUOLO (FILO_V_ verbo, FILO_A_ argomento, FILO_K_ chiave
di payload), e questo file e' il cane da guardia di quella regola.

Cosa PROMETTE (ogni riga e' una soglia numerata, e il processo esce != 0 se
una sola salta):

  (1) LA MAPPA. `filo.h` si legge davvero: costante -> valore letterale, per
      tutti e tre i prefissi. Se una costante non si legge, il gate e' rosso:
      un gate che non ha letto la fonte non ha verificato niente.

  (1b) IL GATE PROVA SE STESSO. Due sorgenti finti (uno C, uno Python) con una
      violazione certa e due esche vengono dati in pasto ai rilevatori, e si
      pretende il colpo esatto: il commento tace, l'involucro si dichiara, il
      nome sbagliato si accusa. Un gate che non trova niente perche' non
      guarda e' verde per il motivo sbagliato.

  (1c) LA GENERAZIONE DEL MODULO PYTHON. Il client Python si spedisce da solo
      (`pip install ./python`) e non vedra' mai `filo.h`: le sue costanti
      stanno in `python/ddbb/filo.py`, che `strumenti/genera-filo.py` RICAVA
      da `filo.h`. Qui il modulo si rigenera IN MEMORIA e si confronta riga
      per riga con quello nel repo: se differiscono si stampa la prima riga
      divergente. E' il rinomina del 10-12 in un'altra veste — un nome che
      cambia in `filo.h` e non nel client lo lascerebbe cieco in silenzio.
      Soglie: 0 righe diverse, e sotto N righe il modulo e' vuoto.

  (2) I LETTERALI ILLECITI. Nei consumatori di prodotto — `ui.c`, `ddbb_ui.c`,
      `prefetch_cliente.c` e i tre moduli Python del client — un letterale
      dove serve una costante e' una violazione: `json_get(x, "campo")`,
      `num_da`, `num_zero`, `vero`, `arg_stringa(out, arg, "campo")`,
      `arg_intero(...)`, `filo_chiama(cl, "verbo")`, e per il Python ogni
      `d.get("campo")` / `r["campo"]` / `"campo" in d`. Due accuse, non una:
      il letterale che la costante ce l'ha (e il gate la nomina) e il
      letterale che `filo.h` NON dichiara, cioe' il residuo di un rinomina:
      e' il modo esatto in cui `trovate` e' sopravvissuto al 10-12. Esente, e
      contata a parte, solo l'involucro JSON-RPC/MCP (`result`, `content`,
      `text`, `serverInfo`...): non e' vocabolario del motore. Soglia: 0.

  (3) I CAMPI LETTI ESISTONO DAVVERO. Il server MCP si compila (o si usa
      quello di DDBB_BIN), si apre un db TEMPORANEO e gli si CHIEDONO le
      risposte vere: `initialize`, `tools/list`, e poi `metrics`,
      `prefetch_stat`, `encoding`, `put`, `get`, `peek`, `describe`, `range`,
      `search`, `exists`, `audit`, `save`, `judge`, `forget` in due sessioni
      (deterministic e trained: il giudizio vive solo la'). Per ogni nome che
      un consumatore LEGGE si verifica che compaia nelle risposte vere di OGNI
      modo: un campo emesso in un modo solo lascerebbe il cliente cieco
      nell'altro, che e' il silenzio del 10-12 in un'altra veste. Rosso se un
      consumatore legge un campo che il server non emette piu', con nome,
      file e riga. La stessa prova si fa per gli ARGOMENTI (contro le
      `inputSchema` annunciate) e per i VERBI (annunciati o serviti).

  (4) IL CATALOGO ANNUNCIA SOLO I VERBI DI filo.h, e MAI i verbi di servizio
      (`prefill`, `metrics`, `encoding`): e' l'invariante [M18] scritta in
      testa a `mcp_server.c`. Soglie: 0 nomi fuori da FILO_V_*, 0 verbi di
      servizio annunciati, 0 doppioni.

  (5) IL GIRO E' COMPLETO. Ogni chiamata del giro deve avere una risposta e
      nessun `isError`: un gate verde sul silenzio sarebbe verde per il
      motivo sbagliato. Soglia: 0 chiamate mute, 0 chiavi raccolte.

Cosa NON copre (dichiarato, perche' un limite taciuto si scopre in produzione):

  * I BANCHI (`prove/*.c`) restano a letterali DI PROPOSITO: sono il cliente
    esterno, e il loro mestiere e' rompersi se il contratto cambia. Non sono
    controllati, e non devono esserlo.
  * `mcp_server.c` — chi SCRIVE il filo — non e' scansionato: il suo
    vocabolario si vede solo di riflesso, dalle risposte vere. Il gate non
    dice "il server usa i letterali al posto delle costanti".
  * Il gate non lega una lettura al VERBO giusto: verifica che il nome esista
    in una risposta di OGNI modo, non che sia nella risposta di quel verbo
    (un `matches` pescato dal `range` coprirebbe anche il `search`). Dove un
    nome compare in una risposta sola, il gate lo stampa: la differenza fra
    il dire e il nascondere e' quella riga.
  * Legge solo le FORME di lettura dichiarate (`json_get` e i suoi fratelli
    per il C, `.get`/`[]`/`in` per il Python): un nome costruito in una
    variabile, in una `#define` locale o in una tabella non si vede; e un
    nome che non comincia con una minuscola non e' un campo, quindi non si
    giudica.
  * Il Python non ha la mappa (non puo' includere un header C): delle sue
    letture il gate confronta i LETTERALI con la mappa e ne verifica i nomi.
    I quattro nomi che appartengono anche all'involucro JSON-RPC/MCP
    (`name`, `mode`, `error`, `code`) sono dichiarati esenti e CONTATI A
    PARTE — non nascosti, e non accusati a torto.
  * Il guscio sul filo (una riga per messaggio, `content[0].text`) e' quello
    di `mcp_stdio.c`: se cambia la forma della busta, questo file va con lei.

Solo libreria standard. Si lancia dalla radice del repo:
    python strumenti/prova-filo.py
Variabili d'ambiente: DDBB_BIN (usa un binario gia' compilato: in CI non si
compila due volte), CC (compilatore di riserva; default `cc`, su Windows
`gcc`).
"""

from __future__ import annotations

import ast
import bisect
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILO_H = os.path.join(RADICE, "filo.h")

#: il ponte verso il client Python: il generatore, e il modulo che ne esce
GENERATORE = os.path.join(RADICE, "strumenti", "genera-filo.py")
FILO_PY = os.path.join(RADICE, "python", "ddbb", "filo.py")

#: i consumatori di PRODOTTO di cui si controlla il vocabolario
CONSUMATORI_C = ("ui.c", "ddbb_ui.c", "prefetch_cliente.c")
CONSUMATORI_PY = (os.path.join("python", "ddbb", "cliente.py"),
                  os.path.join("python", "ddbb", "repl.py"),
                  os.path.join("python", "ddbb", "dottore.py"))

#: le funzioni che LEGGONO il filo, con l'indice dell'argomento che e' un nome
#: del vocabolario e il ruolo atteso: K = chiave di payload, A = argomento,
#: V = verbo. Il ruolo serve a suggerire la costante giusta (`key` ne ha due).
LETTURE_C = {
    "json_get": (1, "K"),
    "num_da": (1, "K"),
    "num_zero": (1, "K"),
    "vero": (1, "K"),
    "arg_stringa": (2, "A"),
    "arg_intero": (2, "A"),
    "filo_chiama": (1, "V"),
}

#: i metodi Python che leggono una chiave di un dizionario
LETTURE_PY = ("get",)

#: LA CONVENZIONE DEL FILO: un nome di campo comincia con una minuscola, e il
#: resto puo' essere minuscolo o MAIUSCOLO: `serverInfo` e `protocolVersion`
#: sono nomi veri del filo, e una convenzione di sole minuscole lascerebbe
#: scivolare in silenzio proprio i nomi misti (misurato: un `loadFactorX10`
#: iniettato in ui.c non veniva ne' accusato ne' visto). Cio' che non rispetta
#: la convenzione (`pezzo.split("=")`, un percorso) non si giudica — ma si
#: CONTA e si stampa: invisibile no, esente si'.
NOME_DI_CAMPO = re.compile(r"[a-z][A-Za-z0-9_]*")

#: I VERBI DI SERVIZIO [M18]: rispondono in ogni modo e NON stanno in
#: `tools/list`. Sono nominati per costante, non per letterale: la mappa li
#: risolve, e se un giorno uno sparisce da `filo.h` il gate lo dice (1).
SERVIZIO = ("FILO_V_PREFILL", "FILO_V_METRICS", "FILO_V_ENCODING")

#: I NOMI DELL'INVOLUCRO JSON-RPC/MCP: appartengono al protocollo, non al
#: filo. Quattro di loro (`name`, `mode`, `error`, `code`) sono ANCHE nel
#: vocabolario: il gate li dichiara esenti e li conta a parte — visibili, mai
#: silenziosi, mai accusati (in Python non c'e' il tipo: l'involucro e il
#: payload si assomigliano).
INVOLUCRO = {
    "jsonrpc", "id", "method", "params", "result", "content", "text", "type",
    "tools", "inputSchema", "properties", "required", "description",
    "protocolVersion", "capabilities", "clientInfo", "serverInfo", "version",
    "arguments", "isError", "message", "data", "name", "mode", "error",
    "code",
}

#: L'ESENZIONE STRETTA per i nomi a DOPPIO RUOLO: il nome e' involucro di
#: protocollo in QUESTO file e in nessun altro. Prima era un'esenzione per
#: nome, quindi un `"mode"` scritto a mano in ddbb_ui.c finiva in "esenti" e il
#: gate restava verde (trovato dal revisore, non da un run). La coppia
#: (file, nome) si legge qui e si conta nel riepilogo: non si sposta, non si
#: allarga, e chi aggiunge un esente lo scrive con il suo motivo accanto.
ESENTI_PROTOCOLLO = {
    # `clientInfo.name` e `tools[].name` sono il protocollo che parla di se':
    # il client si presenta e il catalogo nomina gli strumenti.
    ("cliente.py", "name"),
}

#: le soglie, numerate come le vuole la regola di casa: ogni confronto ha il
#: suo numero, e il verdetto si legge da qui.
SOGLIA_LETTERALI = 0        # (2) letterali illeciti nei consumatori
SOGLIA_CAMPI_MUTI = 0       # (3) campi letti e mai emessi dal server
SOGLIA_ARGOMENTI = 0        # (3) argomenti usati e mai dichiarati
SOGLIA_VERBI = 0            # (3) verbi usati e mai serviti
SOGLIA_CATALOGO = 0         # (4) nomi annunciati fuori da filo.h
SOGLIA_SERVIZIO = 0         # (4) verbi di servizio annunciati
SOGLIA_MUTE = 0             # (5) chiamate del giro senza risposta o in errore
SOGLIA_CHIAVI_MIN = 20      # (5) sotto questo numero non si e' verificato nulla
SOGLIA_LETTURE_MIN = 10     # (2) sotto questo numero la scansione e' cieca
SOGLIA_CAMPI_MIN = 20       # (3) campi di filo.h confrontati col server vero
SOGLIA_DIVERSE = 0          # (1c) righe di filo.py diverse da filo.h rigenerato
SOGLIA_RIGHE_MIN = 30       # (1c) sotto questo numero il modulo generato e' vuoto


# --------------------------------------------------------------------- filo.h
def leggi_filo() -> dict:
    """La mappa costante -> valore, letta da filo.h (una fonte sola).

    Tre prefissi, tre ruoli. Il dizionario ha in piu' la costante e il valore:
    chi legge il gate deve poter dire "questo letterale e' FILO_K_ARENA".
    """
    with open(FILO_H, encoding="utf-8") as f:
        testo = f.read()
    mappa = {"verbi": {}, "argomenti": {}, "chiavi": {}}
    ruoli = {"V": "verbi", "A": "argomenti", "K": "chiavi"}
    for m in re.finditer(r'^#define[ \t]+(FILO_([VAK])_[A-Z0-9_]+)[ \t]+'
                         r'"([^"]*)"', testo, re.MULTILINE):
        costante, ruolo, valore = m.group(1), m.group(2), m.group(3)
        mappa[ruoli[ruolo]][costante] = valore
    return mappa


def indici(mappa: dict) -> dict:
    """L'indice derivato dalla mappa: valore -> [(costante, ruolo)].

    Il ruolo si tiene a UNA lettera (V/A/K), la stessa dei prefissi: cosi' chi
    confronta un letterale sa quale costante nominare, e chi legge l'output sa
    se `key` era un argomento o una chiave di payload.
    """
    ruoli = {"verbi": "V", "argomenti": "A", "chiavi": "K"}
    per_valore = {}
    for gruppo, coppie in mappa.items():
        for costante, valore in coppie.items():
            per_valore.setdefault(valore, []).append((costante, ruoli[gruppo]))
    return per_valore


# ------------------------------------------------------------ scansione del C
def senza_commenti(testo: str) -> str:
    """Il sorgente senza commenti, con le righe al loro posto.

    Serve perche' un commento non e' codice: `/* json_get(x, "arena") */` non
    e' una lettura. I caratteri si sostituiscono con spazi (mai con "\\n"),
    cosi' i numeri di riga restano quelli veri.
    """
    fuori = list(testo)
    i, n = 0, len(testo)
    while i < n:
        c = testo[i]
        if c in "\"'":
            q, i = c, i + 1
            while i < n:
                if testo[i] == "\\":
                    i += 2
                    continue
                if testo[i] == q:
                    i += 1
                    break
                i += 1
            continue
        if c == "/" and i + 1 < n and testo[i + 1] == "*":
            j = testo.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if fuori[k] != "\n":
                    fuori[k] = " "
            i = j
            continue
        if c == "/" and i + 1 < n and testo[i + 1] == "/":
            j = testo.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                fuori[k] = " "
            i = j
            continue
        i += 1
    return "".join(fuori)


def argomenti_chiamata(testo: str, inizio: int):
    """Gli argomenti di una chiamata, dall'indice della sua '('.

    Il taglio e' a VIRGOLE di primo livello, e le stringhe si saltano: dentro
    `json_get(x, FILO_K_KEY)` la virgola conta, dentro `"a,b"` no.
    """
    argomenti, corrente, profondita, i, n = [], [], 0, inizio, len(testo)
    while i < n:
        c = testo[i]
        if c in "\"'":
            q, j = c, i + 1
            while j < n:
                if testo[j] == "\\":
                    j += 2
                    continue
                if testo[j] == q:
                    j += 1
                    break
                j += 1
            corrente.append(testo[i:j])
            i = j
            continue
        if c in "([{":
            profondita += 1
            corrente.append(c)
            i += 1
            continue
        if c in ")]}":
            profondita -= 1
            if profondita == 0:
                argomenti.append("".join(corrente))
                return argomenti
            corrente.append(c)
            i += 1
            continue
        if c == "," and profondita == 1:
            argomenti.append("".join(corrente))
            corrente = []
            i += 1
            continue
        corrente.append(c)
        i += 1
    return None


def solo_letterale(argomento: str):
    """Il testo di un argomento se e' UN SOLO letterale, altrimenti None."""
    argomento = argomento.strip()
    m = re.fullmatch(r'"([^"\\]*)"', argomento)
    return m.group(1) if m else None


def scansiona_c(percorso: str, mappa: dict, valori: dict) -> dict:
    """Le costanti usate e i letterali illeciti di un file C.

    `costanti_usate` e' l'elenco dei FILO_* che il file nomina (se uno non sta
    in filo.h e' rosso: il compilatore lo direbbe, ma il gate lo dice prima).
    `letture` sono le coppie (costante, ruolo) lette davvero, per la prova
    contro le risposte del server.
    """
    with open(percorso, encoding="utf-8", errors="replace") as f:
        grezzo = f.read()
    testo = senza_commenti(grezzo)
    avvii = [0] + [i + 1 for i, c in enumerate(testo) if c == "\n"]
    esito = {"nome": os.path.basename(percorso), "costanti_usate": [],
             "assenti": [], "letture": [], "illeciti": [], "esenti": []}

    for m in re.finditer(r"\bFILO_[VAK]_[A-Z0-9_]+", testo):
        costante = m.group(0)
        if costante not in esito["costanti_usate"]:
            esito["costanti_usate"].append(costante)
            tutta = {k for ruolo in mappa.values() for k in ruolo}
            if costante not in tutta:
                esito["assenti"].append((bisect.bisect_right(avvii, m.start()),
                                         costante))

    for m in re.finditer(r"\b([a-z_][a-z0-9_]*)[ \t]*\(", testo):
        funzione = m.group(1)
        if funzione not in LETTURE_C:
            continue
        posizione, ruolo_atteso = LETTURE_C[funzione]
        argomenti = argomenti_chiamata(testo, m.end() - 1)
        if not argomenti or len(argomenti) <= posizione:
            continue
        riga = bisect.bisect_right(avvii, m.start())
        argomento = argomenti[posizione].strip()
        if re.fullmatch(r"FILO_[VAK]_[A-Z0-9_]+", argomento):
            # una costante: e' la forma giusta. La si annota per la prova (3),
            # con il VALORE: la costante e' il nome, il filo porta il valore.
            ruolo = argomento.split("_")[1]
            tavola = {"V": mappa["verbi"], "A": mappa["argomenti"],
                      "K": mappa["chiavi"]}[ruolo]
            if argomento in tavola:
                esito["letture"].append((riga, tavola[argomento], ruolo,
                                         argomento))
            continue
        letterale = solo_letterale(argomento)
        if letterale is None:
            continue
        if letterale in INVOLUCRO and (
                letterale not in valori
                or (esito["nome"], letterale) in ESENTI_PROTOCOLLO):
            # una lettura dell'involucro MCP, non del filo: dichiarata e
            # contata, non accusata (chi riapre `content[0].text` lo fa con
            # questi nomi). L'esenzione NON vale per un nome che filo.h
            # dichiara: `mode`, `name`, `error`, `code` appartengono anche al
            # protocollo, ed esentarle per NOME rendeva impossibile accusare
            # un letterale proprio su quei quattro — misurato: un "mode"
            # scritto a mano in ddbb_ui.c finiva in "esenti" e il gate
            # restava verde, con la costante che esisteva a un passo.
            esito["esenti"].append((riga, letterale,
                                    valori.get(letterale, [])))
            continue
        if not NOME_DI_CAMPO.fullmatch(letterale):
            # "=" o un nome che campo non e': non si giudica, ma si CONTA e
            # si stampa — un gate che tace su cio' che salta non e' un gate
            esito.setdefault("ignorati", []).append((riga, letterale))
            continue              # "=" o un nome che campo non e': non si giudica
        if letterale in valori:
            esito["illeciti"].append((riga, funzione, letterale,
                                      valori[letterale], ruolo_atteso))
        else:
            # il buco del 10-12: un nome che filo.h non dichiara, letto lo
            # stesso. E' cosi' che `trovate` e' sopravvissuto al rinomina —
            # nessuna costante, nessun errore, nessuna voce.
            esito["illeciti"].append((riga, funzione, letterale, None,
                                      ruolo_atteso))

    # le letture con il letterale giusto per sbaglio: si annotano come
    # letture (servono alla prova (3)), ma il letterale resta illecito
    for riga, funzione, letterale, candidate, ruolo_atteso in list(
            esito["illeciti"]):
        if candidate is not None and letterale in valori:
            esito["letture"].append((riga, letterale,
                                     ruolo_atteso if ruolo_atteso in "VAK"
                                     else "K", f'"{letterale}"'))
    return esito


# -------------------------------------------------------- scansione del Python
def scansiona_py(percorso: str, mappa: dict, valori: dict) -> dict:
    """Le chiavi lette e le costanti nominate da un modulo Python (dall'AST).

    Quattro forme di lettura: `d.get("x")`, `d["x"]`, `"x" in d`, e la forma
    buona `d.get(filo.K_STATE)`. Le altre — le tabelle di alias, i valori dei
    dizionari — non sono letture e non si accusano: il gate giudica cio' che
    si LEGGE dal filo.

    Le due liste non sono decorazione: il confronto con il server vero passa
    da li'. Prima del 15-12 questo lato lasciava `costanti_usate` vuota e
    annotava solo le letture con letterale, quindi dopo la migrazione alle
    costanti il client Python risultava "0 costanti, 0 letture" e la prova
    (3) era verde su un cliente che non aveva visto: un falso verde perfetto
    (trovato dal revisore, con una costante iniettata che il server non
    emette e il gate ancora verde).
    """
    with open(percorso, encoding="utf-8") as f:
        albero = ast.parse(f.read(), filename=percorso)
    esito = {"nome": os.path.basename(percorso), "costanti_usate": [],
             "assenti": [], "letture": [], "illeciti": [], "esenti": [],
             "ignorati": []}
    tutta = {k for ruolo in mappa.values() for k in ruolo}

    def costante_di(nodo):
        """`filo.K_STATE` -> `FILO_K_STATE`; None se non e' una costante."""
        if (isinstance(nodo, ast.Attribute) and isinstance(nodo.value, ast.Name)
                and nodo.value.id == "filo"):
            return "FILO_" + nodo.attr
        return None

    def annota_lettura(riga, costante):
        ruolo = costante.split("_")[1]
        tavola = {"V": mappa["verbi"], "A": mappa["argomenti"],
                  "K": mappa["chiavi"]}[ruolo]
        if costante in tavola:
            esito["letture"].append((riga, tavola[costante], ruolo, costante))

    for nodo in ast.walk(albero):
        # le costanti nominate: senza questo elenco la prova (3) non sa cosa
        # un consumatore Python legge, e ogni verifica e' verde a vuoto
        costante = costante_di(nodo)
        if costante:
            if costante not in tutta:
                esito["assenti"].append((nodo.lineno, costante))
            elif costante not in esito["costanti_usate"]:
                esito["costanti_usate"].append(costante)
        lette = []            # (riga, chiave) di QUESTO nodo
        if (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute)
                and nodo.func.attr in LETTURE_PY and nodo.args):
            primo = nodo.args[0]
            if isinstance(primo, ast.Constant) and isinstance(primo.value, str):
                lette.append((nodo.lineno, primo.value))
            elif costante_di(primo) in tutta:
                annota_lettura(nodo.lineno, costante_di(primo))
        elif isinstance(nodo, ast.Subscript):
            fetta = nodo.slice
            if isinstance(fetta, ast.Constant) and isinstance(fetta.value, str):
                lette.append((nodo.lineno, fetta.value))
            elif costante_di(fetta) in tutta:
                annota_lettura(nodo.lineno, costante_di(fetta))
        elif isinstance(nodo, ast.Compare):
            # `"chiave" in d` / `"chiave" not in d`: la chiave e' l'operando
            # SINISTRO (in `a in b` il comparatore e' b, il dizionario)
            sinistro = nodo.left
            if (isinstance(sinistro, ast.Constant)
                    and isinstance(sinistro.value, str)
                    and any(isinstance(op, (ast.In, ast.NotIn))
                            for op in nodo.ops)):
                lette.append((sinistro.lineno, sinistro.value))
        for riga, chiave in lette:
            if chiave in INVOLUCRO and (
                    chiave not in valori
                    or (esito["nome"], chiave) in ESENTI_PROTOCOLLO):
                esito["esenti"].append((riga, chiave,
                                        valori.get(chiave, [])))
                continue
            if not NOME_DI_CAMPO.fullmatch(chiave):
                esito.setdefault("ignorati", []).append((riga, chiave))
                continue          # "=" non e' un campo: non si giudica
            if chiave in valori:
                esito["illeciti"].append((riga, "chiave di payload", chiave,
                                          valori[chiave], "K"))
                esito["letture"].append((riga, chiave, "K", f'"{chiave}"'))
            else:
                esito["illeciti"].append((riga, "chiave di payload", chiave,
                                          None, "K"))
    return esito


# ------------------------------------------------------------- il server vero
def compila(destinazione: str):
    """Compila il server come lo vuole la casa: -Werror, C11, zero dipendenze."""
    sorgenti = ("mcp_stdio.c", "mcp_server.c", "custode.c", "ricerca.c", "catalogo.c", "json.c", "motore.c",
                "prefetch.c", "wal.c")
    cc = os.environ.get("CC") or ("gcc" if os.name == "nt" else "cc")
    comando = [cc, "-Wall", "-Wextra", "-Wpedantic", "-Werror", "-std=c11",
               "-O2", "-I" + RADICE, "-o", destinazione]
    if os.name != "nt":
        comando.append("-D_POSIX_C_SOURCE=200809L")
    comando += [os.path.join(RADICE, s) for s in sorgenti]
    comando.append("-lm")
    return subprocess.run(comando, capture_output=True, text=True)


def avvia(binario: str, db: str, modo: str):
    """Un server, una pipe. Un ritentativo: su Windows il Device Guard puo'
    bloccare un exe appena nato (exit 126), e il ritardo lo lascia passare."""
    ambiente = dict(os.environ)
    ambiente["MOTORE_MCP_MODO"] = modo
    argomenti = [binario, db]
    for tentativo in range(2):
        try:
            return subprocess.Popen(
                argomenti, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, encoding="utf-8",
                bufsize=1, env=ambiente)
        except OSError:
            if tentativo:
                raise
            import time
            time.sleep(3)
    raise AssertionError("irraggiungibile")


class Sessione:
    """Il filo come lo parla `python/ddbb/cliente.py`: una riga, un oggetto."""

    def __init__(self, processo, modo: str):
        self.proc = processo
        self.modo = modo
        self.id = 0
        self.chiamate = 0

    def chiama(self, metodo: str, parametri=None):
        self.id += 1
        richiesta = {"jsonrpc": "2.0", "id": self.id, "method": metodo}
        if parametri is not None:
            richiesta["params"] = parametri
        self.chiamate += 1
        self.proc.stdin.write(json.dumps(richiesta, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        riga = self.proc.stdout.readline()
        if not riga:
            # il server e' morto: lo si aspetta per avere il codice VERO
            # (`poll()` su un figlio non ancora raccolto direbbe None)
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            raise RuntimeError(f"il server ha chiuso senza risposta "
                               f"({metodo}, codice {self.proc.poll()})")
        return json.loads(riga)

    def tool(self, verbo: str, argomenti: dict):
        """(payload, errore): l'errore e' il testo, non un'eccezione.

        Un verbo che rifiuta e' un dato per questo gate: il giro deve dire
        quali chiamate non hanno risposto, non morire alla prima.
        """
        risposta = self.chiama("tools/call", {"name": verbo,
                                             "arguments": argomenti})
        if "error" in risposta:
            return None, str((risposta["error"] or {}).get("message"))
        risultato = risposta.get("result") or {}
        testo = "".join(c.get("text", "") for c in risultato.get("content")
                        or [])
        try:
            payload = json.loads(testo) if testo else None
        except json.JSONDecodeError:
            payload = testo
        if risultato.get("isError"):
            messaggio = (payload.get("error") if isinstance(payload, dict)
                         else testo)
            return payload, str(messaggio or testo or "errore senza testo")
        return payload, None

    def chiudi(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait(timeout=10)
        for flusso in (self.proc.stdout, self.proc.stderr):
            if flusso:
                flusso.close()


def nomi_di(payload) -> set:
    """Tutti i nomi di campo di un payload, ricorsivamente (le liste comprese)."""
    trovati = set()
    if isinstance(payload, dict):
        for chiave, valore in payload.items():
            trovati.add(chiave)
            trovati |= nomi_di(valore)
    elif isinstance(payload, list):
        for voce in payload:
            trovati |= nomi_di(voce)
    return trovati


#: il giro comune alle due sessioni: chi mette e chi legge, poi le misure
GIRO_BASE = [
    ("put", {"key": "nota/gate-filo", "ttl": 0,
             "value": "il gate del filo interroga il server vero"}),
    ("put", {"key": "nota/gate-filo-2",
             "value": "seconda voce, perche' la ricerca abbia da trovare"}),
    ("get", {"key": "nota/gate-filo"}),
    ("peek", {"key": "nota/gate-filo", "byte_max": 8}),
    ("describe", {"key": "nota/gate-filo", "byte_max": 64, "neighbours": 1}),
    ("encoding", {"key": "nota/gate-filo"}),
    ("range", {"from": "", "to": "nota/\u00ff", "k": 8}),
    ("search", {"query": "nota gate filo", "k": 4}),
    ("search_text", {"query": "interroga il server", "k": 4}),
    ("exists", {"keys": ["nota/gate-filo", "nota/assente"]}),
    ("metrics", {}),
    ("audit", {}),
    ("prefetch_stat", {}),
    # `prefill` e' un verbo di servizio [M18] e il suo vocabolario (`byte`,
    # `truncated`, `entries`) era verificato a vuoto: nessuna chiamata lo
    # chiedeva, quindi il gate diceva verde su un pacco che nessuno aveva
    # costruito.
    ("prefill", {"trace": "il gate del filo interroga il server vero",
                 "byte_max": 512}),
    # una `delete` su chiave assente NON e' un errore di protocollo: torna il
    # payload che spiega (`error`, `code`). E' l'unico modo di vedere quei due
    # campi in una risposta che non sia isError (le risposte d'errore il giro
    # le salta, quindi non entrano nei nomi emessi).
    ("delete", {"key": "nota/gate-assente"}),
    # una chiave che SCADE: `encoding` emette `note` solo su una voce
    # scaduta o assente, e un campo condizionale mai chiesto sarebbe rosso
    # per il motivo sbagliato (il campo c'e', nessuno gliel'ha domandato)
    ("put", {"key": "nota/gate-scaduta", "ttl": 1,
             "value": "vive un tick solo"}),
    ("advance", {"now": 50}),
    ("encoding", {"key": "nota/gate-scaduta"}),
    ("save", {}),
]

#: le chiamate che DEVONO rispondere con `isError`, perche' il payload d'errore
#: e' parte del contratto: i suoi nomi si raccolgono lo stesso, ma la chiamata
#: non e' "muta" (senza questa lista `delete` su chiave assente faceva fallire
#: il giro, e i campi `error`/`code` non entravano nei nomi emessi)
ATTESI_ERRORE = {"delete"}

#: il giro del modo `small`: tre verbi e niente passato (`put`/`get` non ci
#: sono). Serve perche' il catalogo di `small` e' DIVERSO, e un invariante del
#: catalogo ([M18]: mai i verbi di servizio) provato su una modalita' sola e'
#: provato a meta'.
GIRO_SMALL = [
    ("remember", {"key": "nota/gate-filo",
                  "value": "il gate del filo interroga il server vero"}),
    ("search", {"query": "gate filo", "k": 4}),
    # niente `byte_max`: in `small` la manopola e' vietata per contratto (il
    # layer decide il tetto), e chiederla era una chiamata d'errore
    ("open", {"key": "nota/gate-filo"}),
]

#: il giro proprio di ogni modo: `judge` vive solo nel modo addestrata [S7].
#: I modi col giro COMPLETO sono quelli su cui si pretende che ogni campo
#: letto da un consumatore compaia da qualche parte (in `small` il giro e'
#: corto per costruzione, e non potrebbe emettere i campi di `metrics`).
#: [PA] pack e unpack stanno in coda ai modi completi, con nomi DIVERSI per
#: modo: unpack RIFIUTA una destinazione esistente [PA4], quindi due modi
#: non possono condividere il file di destinazione (e pack sovrascrive
#: atomicamente, ma i nomi distinti tengono il giro leggibile). Sono le
#: uniche chiamate del giro che scrivono file oltre al db: vivono nella
#: cartella temporanea del gate, che si cancella in coda.
GIRO_PER_MODO = {
    "deterministic": GIRO_BASE + [("forget", {}),
                                  ("pack", {"name": "giro-deterministic.ddbp"}),
                                  ("unpack", {"archive": "giro-deterministic.ddbp",
                                              "name": "giro-deterministic-riaperto.db"})],
    "trained": GIRO_BASE + [("judge", {"key": "nota/gate-filo", "useful": True,
                                       "query": "nota gate"}),
                            ("forget", {}),
                            ("pack", {"name": "giro-trained.ddbp"}),
                            ("unpack", {"archive": "giro-trained.ddbp",
                                        "name": "giro-trained-riaperto.db"})],
    "small": GIRO_SMALL,
}
MODI_COMPLETI = ("deterministic", "trained")


def interroga(binario: str, cartella: str) -> dict:
    """Le risposte vere del server: nomi emessi, catalogo, chiamate mute."""
    emessi = {}           # nome -> insieme di "modo/verbo" che lo hanno scritto
    cataloghi = {}        # modo -> i nomi annunciati da tools/list
    annunciati = []       # l'unione dei cataloghi (per i verbi "usati")
    argomenti_annunciati = set()
    serviti = set()       # verbi che hanno risposto senza isError
    mute = []             # (modo, verbo, motivo)
    modi = []
    chiamate = 0

    for modo in GIRO_PER_MODO:
        # un db PER MODO, non uno condiviso: dal formato PDB2 [I13] il tempo
        # viaggia col file, quindi la seconda sessione si apre gia' oltre
        # l'`advance(50)` della prima e la chiave con ttl 1 non muore piu'.
        # Il giro assumeva che l'orologio ripartisse da capo a ogni avvio —
        # cioe' assumeva proprio il bug che [I13] ripara. Il vocabolario non
        # c'entra con la persistenza: qui si guarda che nomi escono.
        db_modo = os.path.join(cartella, f"prova-filo-{modo}.db")
        processo = avvia(binario, db_modo, modo)
        sessione = Sessione(processo, modo)
        modi.append(modo)
        try:
            saluto = sessione.chiama("initialize", {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "prova-filo", "version": "0.1.1"}})
            for nome in nomi_di(saluto.get("result")):
                emessi.setdefault(nome, set()).add(f"{modo}/initialize")

            catalogo = sessione.chiama("tools/list")
            # OGNI modo ha il suo catalogo e va guardato: il deterministico
            # non annuncia `judge`, `small` ne annuncia tre, e gli argomenti
            # non sono gli stessi (in `trained` compare `useful`). Guardare
            # solo il primo catalogo vuol dire non aver guardato gli altri due
            # — e l'argomento `useful`, che vive in un modo solo, diventava un
            # rosso falso per chiunque lo usasse.
            nomi_del_modo = []
            for strumento in (catalogo.get("result") or {}).get("tools", []):
                nome = strumento.get("name")
                if nome:
                    nomi_del_modo.append(nome)
                    if nome not in annunciati:
                        annunciati.append(nome)
                proprieta = (strumento.get("inputSchema")
                             or {}).get("properties") or {}
                argomenti_annunciati.update(proprieta.keys())
            cataloghi[modo] = nomi_del_modo

            for verbo, argomenti in GIRO_PER_MODO[modo]:
                payload, errore = sessione.tool(verbo, argomenti)
                if errore:
                    if isinstance(payload, dict):
                        # il payload d'errore e' una risposta: i suoi nomi
                        # contano (e' li' che vivono `error`, `code`, `hint`)
                        for nome in nomi_di(payload):
                            emessi.setdefault(nome, set()).add(
                                f"{modo}/{verbo}!")
                    if verbo not in ATTESI_ERRORE:
                        mute.append((modo, verbo, errore))
                    continue
                serviti.add(verbo)
                for nome in nomi_di(payload):
                    emessi.setdefault(nome, set()).add(f"{modo}/{verbo}")
        finally:
            sessione.chiudi()
            chiamate += sessione.chiamate
    return {"emessi": emessi, "annunciati": annunciati,
            "cataloghi": cataloghi,
            "argomenti_annunciati": argomenti_annunciati, "serviti": serviti,
            "mute": mute, "modi": modi, "chiamate": chiamate}


# ------------------------------------------------------------- il gate si prova
def autoprova(mappa: dict, valori: dict) -> int:
    """Il gate prova SE STESSO: i due rilevatori devono fare fuoco.

    Un gate che non trova niente perche' non guarda e' verde per il motivo
    sbagliato — il difetto che questo file esiste per impedire. Qui si danno
    in pasto alla scansione due sorgenti FINTI, con una violazione certa e una
    esca (un commento, un nome che in filo.h non c'e'), e si pretende il colpo
    esatto: il letterale trovato, il commento ignorato, l'esente dichiarato.
    """
    cartella = tempfile.mkdtemp(prefix="prova-filo-auto-")
    errori = 0
    try:
        finto_c = os.path.join(cartella, "finto.c")
        with open(finto_c, "w", encoding="utf-8") as f:
            f.write('/* un commento non e\' codice: json_get(x, "arena") */\n'
                    "static void f(const jval_t *x, jbuf_t *o)\n"
                    "{\n"
                    '    (void)json_get(x, "arena");\n'
                    '    (void)json_get(x, "trovate");   /* il residuo 0.1 */\n'
                    '    (void)json_get(x, "result");    /* involucro MCP */\n'
                    "    (void)num_da(x, FILO_K_LIVE);\n"
                    "}\n")
        esito_c = scansiona_c(finto_c, mappa, valori)
        trovati = sorted(i[2] for i in esito_c["illeciti"])
        if trovati != ["arena", "trovate"] or len(esito_c["letture"]) != 2 \
                or len(esito_c["esenti"]) != 1:
            errori += 1
            print(f"  [X] autoprova C: atteso ['arena', 'trovate'], 2 letture "
                  f"e 1 esente; ottenuto {trovati}, "
                  f"{len(esito_c['letture'])} letture, "
                  f"{len(esito_c['esenti'])} esenti")

        finto_py = os.path.join(cartella, "finto.py")
        with open(finto_py, "w", encoding="utf-8") as f:
            f.write("def f(d):\n"
                    '    if "content" in d:         # involucro: esente\n'
                    '        return d.get("matches"), d["arena"], d.get("boh")\n'
                    '    return "" in d             # non e\' un campo\n')
        esito_py = scansiona_py(finto_py, mappa, valori)
        trovati_py = sorted(i[2] for i in esito_py["illeciti"])
        if trovati_py != ["arena", "boh", "matches"] \
                or len(esito_py["esenti"]) != 1:
            errori += 1
            print(f"  [X] autoprova Python: atteso ['arena', 'boh', 'matches'] "
                  f"e 1 esente, ottenuto {trovati_py} e "
                  f"{len(esito_py['esenti'])} esenti")
        if not errori:
            print("  [ok] autoprova: i due rilevatori fanno fuoco (il "
                  "commento tace, il nome fuori vocabolario si accusa, "
                  "l'involucro si dichiara)")
    finally:
        shutil.rmtree(cartella, ignore_errors=True)
    return errori


def controlla_generazione() -> int:
    """(1c) il modulo Python del client si RICAVA da filo.h, non si scrive a mano.

    Il client si spedisce da solo e `filo.h` non lo vedra' mai: le costanti
    arrivano da `python/ddbb/filo.py`, generato da `strumenti/genera-filo.py`.
    Qui il generatore si chiama con `--stdout` — si rigenera IN MEMORIA, il
    gate guarda e non scrive — e il testo si confronta riga per riga con il
    file che sta nel repo. Se differiscono, la PRIMA riga divergente si
    stampa: senza questo passo un nome cambiato in `filo.h` lascerebbe il
    client cieco in silenzio, che e' il difetto del 10-12 in un'altra veste.
    """
    for percorso in (GENERATORE, FILO_PY):
        if not os.path.exists(percorso):
            print(f"  [X] generazione: assente {percorso}")
            return 1
    esito = subprocess.run([sys.executable, GENERATORE, "--stdout"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
    if esito.returncode != 0 or esito.stdout is None:
        print(f"  [X] generazione: il generatore e' fallito (codice "
              f"{esito.returncode})")
        for riga in ((esito.stderr or esito.stdout or "").strip()
                     .splitlines()[-4:]):
            print(f"      {riga}")
        return 1
    atteso = esito.stdout.splitlines()
    with open(FILO_PY, encoding="utf-8") as f:
        presente = f.read().splitlines()

    errori = 0
    if len(presente) < SOGLIA_RIGHE_MIN:
        errori += 1
        print(f"  [X] generazione: {os.path.relpath(FILO_PY, RADICE)} ha "
              f"{len(presente)} righe, sotto la soglia {SOGLIA_RIGHE_MIN}: "
              f"un modulo vuoto non porta nessuna costante al client")
    diverse = []
    for numero in range(1, max(len(atteso), len(presente)) + 1):
        rigenerata = atteso[numero - 1] if numero <= len(atteso) else "(fine)"
        nel_file = (presente[numero - 1] if numero <= len(presente)
                    else "(fine)")
        if rigenerata != nel_file:
            diverse.append((numero, rigenerata, nel_file))
    if len(diverse) > SOGLIA_DIVERSE:
        errori += len(diverse)
        numero, rigenerata, nel_file = diverse[0]
        print(f"  [X] generazione: {os.path.relpath(FILO_PY, RADICE)} diverge "
              f"da filo.h in {len(diverse)} righe (soglia {SOGLIA_DIVERSE}); "
              f"la prima e' la {numero}:")
        print(f"      rigenerata da filo.h: {rigenerata}")
        print(f"      nel file:             {nel_file}")
    elif not errori:
        print(f"  [ok] generazione: {os.path.relpath(FILO_PY, RADICE)} e' "
              f"identico a filo.h rigenerato ({len(atteso)} righe, soglia "
              f"{SOGLIA_DIVERSE} righe diverse)")
    return errori


def _esente(riga: int, nome: str, candidate: list) -> str:
    """Una lettura esente, con la costante accanto quando filo.h la dichiara."""
    costanti = sorted({c for c, _ in candidate})
    return (f'r.{riga} "{nome}"'
            + (f" ({', '.join(costanti)})" if costanti else ""))


# ---------------------------------------------------------------------- main
def main() -> int:
    errori = 0
    print("prova del filo: il vocabolario non diverge fra chi scrive e chi "
          "legge")

    # (1) la mappa
    if not os.path.exists(FILO_H):
        print(f"  [X] filo.h assente: {FILO_H}")
        print("ROSSO: senza la fonte non c'e' niente da verificare")
        return 1
    mappa = leggi_filo()
    valori = indici(mappa)
    totale_costanti = sum(len(c) for c in mappa.values())
    print(f"  [ok] filo.h: {len(mappa['verbi'])} verbi, "
          f"{len(mappa['argomenti'])} argomenti, {len(mappa['chiavi'])} "
          f"chiavi di payload ({totale_costanti} costanti, "
          f"{len(valori)} valori distinti)")
    if not (mappa["verbi"] and mappa["argomenti"] and mappa["chiavi"]):
        errori += 1
        print("  [X] filo.h: uno dei tre prefissi non ha nemmeno una costante")

    # (1b) il gate prova se stesso prima di giudicare gli altri
    errori += autoprova(mappa, valori)

    # (1c) il modulo Python del client e' uscito da filo.h, non da una mano
    errori += controlla_generazione()

    # (2) i consumatori: costanti usate e letterali illeciti
    esiti = []
    for nome in CONSUMATORI_C:
        percorso = os.path.join(RADICE, nome)
        if not os.path.exists(percorso):
            errori += 1
            print(f"  [X] {nome}: consumatore dichiarato e assente")
            continue
        esiti.append(scansiona_c(percorso, mappa, valori))
    for nome in CONSUMATORI_PY:
        percorso = os.path.join(RADICE, nome)
        if not os.path.exists(percorso):
            errori += 1
            print(f"  [X] {nome}: consumatore dichiarato e assente")
            continue
        esiti.append(scansiona_py(percorso, mappa, valori))

    illeciti = esenti = 0
    letture = {}          # valore letto -> [(file, riga, etichetta, ruolo)]
    costanti_usate = set()
    nomi_ruolo = {"V": "verbo", "A": "argomento", "K": "chiave di payload"}
    for esito in esiti:
        costanti_usate |= set(esito["costanti_usate"])
        esenti += len(esito["esenti"])
        print(f"  [{'ok' if not esito['illeciti'] else 'X'}] {esito['nome']}: "
              f"{len(esito['costanti_usate'])} costanti del filo, "
              f"{len(esito['letture'])} letture, {len(esito['illeciti'])} "
              f"letterali illeciti")
        if esito["esenti"]:
            print("      esenti dichiarati (involucro MCP): "
                  + ", ".join(_esente(*voce) for voce in esito["esenti"][:8])
                  + (f" (+{len(esito['esenti']) - 8} altri)"
                     if len(esito["esenti"]) > 8 else ""))
        if esito.get("ignorati"):
            # non giudicati, ma non invisibili: chi legge il log sa che il
            # gate ha VISTO questi letterali e ha deciso di non giudicarli
            print("      non giudicati (fuori dalla convenzione dei campi): "
                  + ", ".join(f'r.{r} "{n}"' for r, n in
                              esito["ignorati"][:8])
                  + (f" (+{len(esito['ignorati']) - 8} altri)"
                     if len(esito["ignorati"]) > 8 else ""))
        for riga, costante in esito["assenti"]:
            errori += 1
            print(f"  [X] {esito['nome']}:{riga}: '{costante}' non esiste in "
                  f"filo.h")
        for riga, funzione, letterale, candidate, ruolo in esito["illeciti"]:
            illeciti += 1
            if candidate is None:
                print(f"  [X] {esito['nome']}:{riga}: {funzione} usa il "
                      f"letterale \"{letterale}\": filo.h non lo dichiara "
                      f"(nome fuori vocabolario, o residuo di un rinomina)")
                continue
            attese = [c for c, r in candidate if r == ruolo] or \
                     [c for c, _ in candidate]
            nota = ""
            if ruolo not in {r for _, r in candidate}:
                altro = sorted({nomi_ruolo[r] for _, r in candidate})
                nota = (f" (in filo.h e' un {'/'.join(altro)}: qui lo si "
                        f"legge come {nomi_ruolo[ruolo]})")
            print(f"  [X] {esito['nome']}:{riga}: {funzione} usa il letterale "
                  f"\"{letterale}\": la costante e' "
                  f"{', '.join(sorted(attese))}{nota}")
        for riga, valore, ruolo, etichetta in esito["letture"]:
            letture.setdefault(valore, []).append(
                (esito["nome"], riga, etichetta, ruolo))
    if illeciti > SOGLIA_LETTERALI:
        errori += illeciti
    print(f"  [{'ok' if illeciti == SOGLIA_LETTERALI else 'X'}] letterali: "
          f"{illeciti} illeciti (soglia {SOGLIA_LETTERALI}), {esenti} esenti "
          f"dichiarati (involucro MCP), {len(costanti_usate)} costanti del "
          f"filo nominate dai consumatori")
    if len(letture) < SOGLIA_LETTURE_MIN:
        errori += 1
        print(f"  [X] letture: {len(letture)} nomi letti, sotto la soglia "
              f"{SOGLIA_LETTURE_MIN}: la scansione non ha visto il filo")
    else:
        print(f"  [ok] letture: {len(letture)} nomi del filo letti dai "
              f"consumatori (soglia {SOGLIA_LETTURE_MIN})")

    # (3)(4)(5) il server vero
    cartella = tempfile.mkdtemp(prefix="prova-filo-")
    binario = os.environ.get("DDBB_BIN") or ""
    try:
        if binario and os.path.exists(binario):
            print(f"  [ok] server: uso DDBB_BIN={binario}")
        else:
            if binario:
                print(f"  [ ] server: DDBB_BIN={binario} non esiste, compilo")
            binario = os.path.join(
                cartella, "srv.exe" if os.name == "nt" else "srv")
            esito = compila(binario)
            if esito.returncode != 0:
                print("  [X] server: la compilazione e' fallita")
                for riga in (esito.stderr or esito.stdout).strip().splitlines()[-8:]:
                    print(f"      {riga}")
                print("ROSSO: senza server non si verifica niente")
                return 1
            print(f"  [ok] server: compilato in {cartella} "
                  f"({os.path.getsize(binario)} byte)")

        try:
            esito = interroga(binario, cartella)
        except (OSError, RuntimeError) as e:
            print(f"  [X] server: non risponde ({e})")
            print("ROSSO: il filo non si e' potuto interrogare")
            return 1

        emessi = esito["emessi"]
        print(f"  [ok] sessioni: {', '.join(esito['modi'])}; "
              f"{esito['chiamate']} chiamate, {len(esito['serviti'])} verbi "
              f"hanno risposto, {len(emessi)} nomi di campo raccolti dalle "
              f"risposte vere")

        # (5) il giro deve essere completo: verde sul silenzio e' verde per
        # il motivo sbagliato
        mute = len(esito["mute"])
        if mute > SOGLIA_MUTE:
            errori += mute
            print(f"  [X] giro: {mute} chiamate senza risposta o in errore "
                  f"(soglia {SOGLIA_MUTE})")
            for modo, verbo, motivo in esito["mute"]:
                print(f"      {modo}/{verbo}: {motivo}")
        else:
            print(f"  [ok] giro: ogni chiamata ha risposto senza isError "
                  f"(soglia {SOGLIA_MUTE})")
        if len(emessi) < SOGLIA_CHIAVI_MIN:
            errori += 1
            print(f"  [X] giro: {len(emessi)} nomi raccolti, sotto la soglia "
                  f"{SOGLIA_CHIAVI_MIN}: il server ha detto troppo poco per "
                  f"verificare qualcosa")

        # (4) il catalogo: solo verbi di filo.h, mai quelli di servizio — e per
        # OGNI modo, perche' i cataloghi sono tre e non uno
        legali = set(mappa["verbi"].values())
        servizio_valori = {mappa["verbi"][c] for c in SERVIZIO
                           if c in mappa["verbi"]}
        for costante in [c for c in SERVIZIO if c not in mappa["verbi"]]:
            errori += 1
            print(f"  [X] filo.h: il verbo di servizio {costante} non c'e' "
                  f"piu'")
        for modo in sorted(esito["cataloghi"]):
            nomi = esito["cataloghi"][modo]
            fuori = [n for n in nomi if n not in legali]
            if not nomi:
                fuori.append("(nessun verbo annunciato)")
            doppioni = sorted({n for n in nomi if nomi.count(n) > 1})
            di_servizio = sorted(servizio_valori & set(nomi))
            if fuori or doppioni or di_servizio:
                errori += len(fuori) + len(doppioni) + len(di_servizio)
                if fuori:
                    print(f"  [X] catalogo [{modo}]: non sono verbi di "
                          f"filo.h (soglia {SOGLIA_CATALOGO}): "
                          f"{', '.join(fuori)}")
                if doppioni:
                    print(f"  [X] catalogo [{modo}]: annunciati due volte: "
                          f"{', '.join(doppioni)}")
                if di_servizio:
                    print(f"  [X] catalogo [{modo}]: i verbi di servizio "
                          f"[M18] non si annunciano (soglia "
                          f"{SOGLIA_SERVIZIO}): {', '.join(di_servizio)}")
            else:
                print(f"  [ok] catalogo [{modo}]: {len(nomi)} verbi, nessun "
                      f"verbo di servizio: {', '.join(nomi)}")

        # (3) ogni costante che un consumatore LEGGE deve esistere in una
        # risposta vera; ogni ARGOMENTO nel catalogo; ogni VERBO servito.
        # La prova e' per MODO: il cliente di prodotto parla a un db
        # deterministico o addestrato, e un campo emesso in un modo solo (per
        # esempio `judged`, che vive solo in `judge`) lascerebbe il cliente
        # cieco nell'altro — la cecità del 10-12, in un'altra veste.
        chiavi_lette = sorted(v for v, voci in letture.items()
                              if any(voce[3] == "K" for voce in voci))
        tutti_i_modi = set(MODI_COMPLETI) & set(esito["modi"])
        muti = []
        for valore in chiavi_lette:
            visti = emessi.get(valore, set())
            i_modi = {voce.split("/")[0] for voce in visti}
            if not visti:
                muti.append((valore, letture[valore][0], None))
            elif tutti_i_modi - i_modi:
                muti.append((valore, letture[valore][0], sorted(i_modi)))
        for valore, (nome_file, riga, etichetta, _), visti_modi in muti:
            errori += 1
            se = ("in nessuna risposta" if visti_modi is None else
                  f"lo emette solo in {'/'.join(visti_modi)}")
            print(f"  [X] {nome_file}:{riga}: il consumatore legge "
                  f"\"{valore}\" ({etichetta}) e il server {se}")
        if len(muti) == SOGLIA_CAMPI_MUTI:
            print(f"  [ok] campi letti: {len(chiavi_lette)}/"
                  f"{len(chiavi_lette)} esistono nelle risposte vere di ogni "
                  f"modo ({'/'.join(sorted(tutti_i_modi))}), soglia "
                  f"{SOGLIA_CAMPI_MUTI}")
        # ...e il confronto deve aver toccato un numero minimo di campi:
        # "0/0 campi, verde" e' la frase peggiore che un gate possa dire —
        # misurato: azzerando le letture di tipo K il gate restava verde
        if len(chiavi_lette) < SOGLIA_CAMPI_MIN:
            errori += 1
            print(f"  [X] campi letti: {len(chiavi_lette)} campi confrontati "
                  f"col server, sotto la soglia {SOGLIA_CAMPI_MIN}: la prova "
                  f"(3) sarebbe verde senza aver misurato")

        argomenti_usati = sorted({c for c in costanti_usate
                                 if c.startswith("FILO_A_")})
        argomenti_muti = [c for c in argomenti_usati
                          if mappa["argomenti"].get(c)
                          not in esito["argomenti_annunciati"]]
        for costante in argomenti_muti:
            errori += 1
            print(f"  [X] {costante} (\"{mappa['argomenti'][costante]}\"): un "
                  f"consumatore manda questo argomento e nessuna inputSchema "
                  f"lo dichiara")
        if len(argomenti_muti) == SOGLIA_ARGOMENTI:
            print(f"  [ok] argomenti: {len(argomenti_usati)}/"
                  f"{len(argomenti_usati)} dichiarati dal catalogo "
                  f"(soglia {SOGLIA_ARGOMENTI})")

        verbi_usati = sorted({c for c in costanti_usate
                             if c.startswith("FILO_V_")})
        verbi_muti = [c for c in verbi_usati
                      if mappa["verbi"].get(c) not in esito["serviti"]
                      and mappa["verbi"].get(c) not in esito["annunciati"]]
        for costante in verbi_muti:
            errori += 1
            print(f"  [X] {costante} (\"{mappa['verbi'][costante]}\"): un "
                  f"consumatore chiama questo verbo e il server non lo serve")
        if len(verbi_muti) == SOGLIA_VERBI:
            print(f"  [ok] verbi: {len(verbi_usati)}/{len(verbi_usati)} usati "
                  f"dai consumatori sono annunciati o hanno risposto "
                  f"(soglia {SOGLIA_VERBI})")

        # il conto, stampato: dove sono stati visti i nomi che si leggono. Il
        # gate non lega la lettura al verbo giusto (lo dichiara in testa);
        # questa riga e' la differenza fra il dire e il nascondere.
        una_sola = [f'"{valore}" in {sorted(emessi.get(valore, ()))[0]}'
                    for valore in chiavi_lette
                    if len(emessi.get(valore, ())) == 1]
        if una_sola:
            print("  [ ] visti in una sola risposta: " + "; ".join(una_sola))
    finally:
        shutil.rmtree(cartella, ignore_errors=True)

    print(f"  conti: {len(costanti_usate)} costanti nominate, "
          f"{len(letture)} nomi letti dai consumatori, {illeciti} letterali "
          f"illeciti")
    if errori:
        print(f"ROSSO: {errori} violazioni del vocabolario del filo")
        return 1
    print("VERDE: un vocabolario, una fonte; i consumatori leggono campi che "
          "il server emette davvero")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
