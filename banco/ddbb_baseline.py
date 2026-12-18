# -*- coding: utf-8 -*-
"""ddbb_baseline: il plugin gBench della FASE 10 — la memoria contro i suoi pari.

PERCHE' QUESTA FASE ESISTE. Il confronto che il README faceva era sempre lo
stesso: ddbb contro il CONTESTO PIENO. Ma il contesto pieno non e' il
concorrente, e' il lusso: chiunque, davanti a "il modello non trova la nota",
metterebbe un indice lessicale. Questo banco mette i quattro lettori sullo
STESSO modello, sulle STESSE domande, con gli STESSI fatti, e conta due cose
insieme: quante ne risolve e quanti byte ha dovuto leggere.

I CINQUE BRACCI (accoppiati: ogni domanda corre in tutti e cinque)

- "context-full"  tutti i fatti nel prompt, modello nudo. E' il lusso.
- "ddbb"          i fatti nel motore, `search` e `open` nel catalogo (modo
                  small, il catalogo che le fasi 7-9 hanno misurato): il
                  modello deve FARE la domanda giusta.
- "bm25"          le prime K note secondo Okapi BM25, iniettate nel prompt,
                  nessun tool: il RAG lessicale che chiunque scriverebbe.
- "fts5"          le prime K note secondo SQLite FTS5, iniettate, nessun tool:
                  l'indice che c'e' gia' su ogni macchina.
- "ddbb-prefill"  il BANCO chiede al motore (`search` sul filo, stessa
                  domanda, stesso K) e inietta le note: identico protocollo
                  dei due lettori, lettore diverso. E' il quinto braccio della
                  fase 11, e c'e' per una ragione misurata: nella fase 10
                  (0.5B) `ddbb` ha fatto 39,58% contro l'83,33% di BM25 e
                  FTS5, e i transcript hanno detto perche' — il modello
                  dell'errore non era il motore, era il protocollo, cioe' la
                  TASSA di function-calling che solo i bracci con i tool
                  pagano. Senza questo braccio la tabella confronta un
                  modello che deve comporre una chiamata con due che non
                  devono: due cose diverse, non un confronto.

I due lettori NON sono riscritti qui: vivono in `banco/lettori.py`, gli stessi
che usa `strumenti/bench/baseline.py` per misurare i byte senza modello. Se le
due copie divergessero di un separatore, i byte misurati offline non sarebbero
quelli che il modello legge davvero, e il confronto fra i due banchi sarebbe
un'illusione.

COS'E' DICHIARATO E COSA NO

- K=3 come nel banco offline: e' la manopola del confronto, non un valore
  trovato dopo. Con K=3 BM25 trova la verita' in 48/48 casi del corpus di
  fase 5, quindi il braccio non e' sabotato per costruzione.
- Il braccio `ddbb` riceve la lezione sul LAYOUT delle chiavi (come in fase 5):
  e' il contratto vero del prodotto, documentato nel prompt del tool. I bracci
  lessicali non ne hanno bisogno perche' non devono comporre niente.
- Le domande sono quelle della fixture (`ddbb_memory._genera_task`): stesso
  seme, stesso generatore. Una fixture sola per tutte le fasi.
- Il righello e' `banco/righello.py`: lo stesso di sempre, date in qualunque
  grafia comprese.

LIMITI (in testa, non scoperti dopo)
- Un modello solo per corsa, come in fase 9: la GPU si spende dove manca la
  potenza.
- I byte del braccio `ddbb` includono solo cio' che il modello ha letto dal
  filo (il transcript); gli schemi dei tool non sono nei result — stessa
  riserva dichiarata di `strumenti/bench/consumo.py`.
- Il braccio `ddbb-prefill` inietta il valore che il motore consegna nel modo
  small, cioe' con il tetto di 128 byte per voce; i valori di questa fixture
  stanno abbondantemente sotto il tetto, e il conto delle voci troncate si
  stampa a ogni corsa: se un giorno non fosse zero, il braccio leggerebbe
  meno byte degli altri e il confronto andrebbe rifatto, non aggiustato.
- Nessun embedding in nessun braccio: il sinonimo non lo trova nessuno dei
  tre lettori. E' il confronto che serve, non il confronto comodo.
"""

import json
import os
import random
import sys
from typing import Any, Dict, List, Optional, Tuple

# gbench si importa DOVE SERVE (dentro la corsa), non in cima al file: la
# costruzione dei campioni di questo plugin la riusa anche
# `strumenti/bench/caching.py`, che misura i prompt della baseline del
# prompt caching IN LOCALE, senza gbench installato. E' lo stesso motivo per
# cui `ddbb_memory.py` lo importa pigramente: un import in cima farebbe morire
# il banco di misura con ModuleNotFoundError prima di misurare qualunque cosa.
def _run_eval_suite(*args, **kwargs):
    from gbench.runners.eval_suites.base import run_eval_suite
    return run_eval_suite(*args, **kwargs)

# la fixture (fatti, task, seme) e il filo MCP vivono in ddbb_memory.py: UNA
# fonte per tutte le fasi. Import privato di proposito: qui non si duplica il
# mondo del banco, si riusa.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ddbb_memory as fixture  # noqa: E402
import lettori  # noqa: E402
import righello  # noqa: E402

PILLAR = "7. DDBB EXTERNAL MEMORY (custom)"

#: i bracci, NELL'ORDINE in cui i campioni entrano nella corsa. L'ordine e' un
#: contratto per chi ri-punteggia: il braccio si ricava dal numero del campione
#: (k-esimo di ogni gruppo). Cambiarlo senza toccare quel conto significa
#: punteggi attribuiti al braccio sbagliato. Il quinto braccio sta in FONDO
#: per questo: i primi quattro non si spostano.
BRACCI = ["context-full", "ddbb", "bm25", "fts5", "ddbb-prefill"]

#: quante note inietta un lettore lessicale. Lo stesso K del banco offline:
#: con 3, BM25 trova la verita' in 48/48 domande del corpus di fase 5.
K = int(os.environ.get("DDBB_BASELINE_K", "3"))

#: i verbi del modo small, in inglese: il filo di oggi annuncia questi.
TOOL_LETTURA_SMALL = ["search", "open"]

#: il verbo di scrittura del modo small.
VERBO_SCRITTURA = "remember"

#: la lezione sul layout: la stessa di fase 5, perche' e' il contratto vero del
#: prodotto (il motore cerca per FORMA, non per significato).
LEZIONE_LAYOUT = (
    "You have an external memory you can query with the provided tools. The "
    "memory layout is documented: keys look like secrets/password-<service>, "
    "subscriptions/<service>-renewal and contacts/<person>-email (all "
    "lowercase, hyphens). The memory search matches on form, not on meaning: "
    "the namespace is optional, case and '-', '_', '/' are ignored, and one "
    "typo is tolerated — but a synonym will not be found. A search already "
    "comes back with the value of its first hits, and opening a key whose "
    "namespace you forgot resolves it by itself. If a query returns nothing, "
    "try another spelling. ")

#: l'intestazione dei due bracci lessicali: il modello riceve le note scelte
#: dal lettore e nient'altro. Nessuna lezione, nessun tool: e' un RAG.
TESTA_LETTORE = ("Here are the notes I found for your question:\n")


def _parole_di_contenuto(domanda: str) -> str:
    """La domanda come la riceve un lettore: i termini di contenuto, in fila.

    NON e' un trucco a favore di ddbb: e' la stessa normalizzazione che BM25 e
    FTS5 fanno DENTRO di se' (`lettori.termini_di`: minuscole, alfanumerici,
    stopword via), qui resa visibile perche' il motore non la fa. Misurato su
    questa fixture: `search` con la domanda intera ("What is the password for
    my aws account?") torna VUOTA, con "password aws" torna la verita' a 0,95
    di confidenza — il motore cerca per FORMA e i token che non combaciano
    abbassano la confidenza sotto la soglia. E' una nota sul prodotto, non un
    aggiustamento del banco: la si dichiara, e per questo `_leggi_ddbb` conta
    anche i silenzi.
    """
    return " ".join(lettori.termini_di(domanda))


def _leggi_ddbb(filo, domanda: str, k: int,
                conteggio: Optional[Dict[str, int]] = None
                ) -> List[Tuple[str, str]]:
    """Il lettore `ddbb-prefill`: la domanda va al MOTORE, non al modello.

    Il protocollo e' quello dei due lettori classici — una domanda, k note,
    niente tool per il modello — e cambia solo chi risponde. Le voci tornano
    dal filo come `{key, value, total_bytes, truncated, confidence}`: qui si
    tengono chiave e valore, perche' la riga iniettata deve essere la stessa
    che scrivono `lettori.rendi` (una forma sola per tutti i lettori).
    Il conto delle voci troncate e dei silenzi si accumula in `conteggio`,
    perche' un braccio che legge meno byte degli altri va DICHIARATO, non
    corretto a posteriori.
    """
    grezzo = filo.tool("search", {"query": _parole_di_contenuto(domanda),
                                 "k": k})
    try:
        dato = json.loads(grezzo)
    except (TypeError, ValueError):
        return []
    voci = dato if isinstance(dato, list) else dato.get("matches", [])
    scelte: List[Tuple[str, str]] = []
    for voce in voci if isinstance(voci, list) else []:
        if isinstance(voce, dict) and "key" in voce and "value" in voce:
            scelte.append((str(voce["key"]), str(voce["value"])))
            if conteggio is not None:
                conteggio["voci"] = conteggio.get("voci", 0) + 1
                if voce.get("truncated"):
                    conteggio["troncate"] = conteggio.get("troncate", 0) + 1
    if conteggio is not None and not scelte:
        conteggio["silenzi"] = conteggio.get("silenzi", 0) + 1
    return scelte


def _campioni(fatti: List[Tuple[str, str]], task: List[Dict[str, Any]],
              tools: List[Dict[str, Any]], lettore_ddbb=None):
    """I campioni, braccio per braccio, accoppiati per domanda."""
    appunti = "\n".join(f"{k}: {v}" for k, v in fatti)
    campioni = []
    for t in task:
        domanda = fixture._domanda(t["q"])
        # 1. il lusso: tutto in contesto
        campioni.append((
            [{"role": "user", "content":
              f"Here are my notes:\n{appunti}\n\n" + domanda}],
            t["gold"], {"category": "context-full"}))
        # 2. la memoria dietro la porta: il modello deve chiedere
        campioni.append((
            [{"role": "user", "content": LEZIONE_LAYOUT + domanda}],
            t["gold"], {"category": "ddbb", "tools": tools}))
        # 3. i due lettori classici: la nota davanti alla porta, nessun tool
        for nome, lettore in (("bm25", lettori.bm25_topk),
                              ("fts5", lettori.fts5_topk)):
            scelte = lettore(fatti, t["q"], K)
            corpo = lettori.rendi(scelte)
            campioni.append((
                [{"role": "user", "content":
                  TESTA_LETTORE + corpo + "\n" + domanda}],
                t["gold"], {"category": nome}))
        # 4. il terzo lettore, iniettato come i due sopra: stessa porta,
        #    stesso K, stessa forma della riga — cambia solo chi risponde
        if lettore_ddbb is not None:
            scelte = lettore_ddbb(t["q"], K)
            corpo = lettori.rendi(scelte)
            campioni.append((
                [{"role": "user", "content":
                  TESTA_LETTORE + corpo + "\n" + domanda}],
                t["gold"], {"category": "ddbb-prefill"}))
    return campioni


def run_ddbb_baseline(model_name: str, base_url: str, concurrency: int,
                      enable_thinking: bool = False, **kwargs) -> Dict[str, Any]:
    binario = os.environ.get("DDBB_MCP_BIN", "mcp_server")
    fatti = fixture._genera_fatti()
    task = fixture._genera_task(fatti, random.Random(fixture.SEME))

    limit = kwargs.get("limit")
    if limit is not None:
        task = task[:max(1, int(limit) // len(BRACCI))]
    print(f"[ddbb_baseline] {len(task)} task x {len(BRACCI)} bracci "
          f"({', '.join(BRACCI)}) = {len(BRACCI) * len(task)} generazioni; "
          f"{len(fatti)} fatti; K={K}")

    filo = fixture.FiloMcp(binario, modo="small")
    for chiave, valore in fatti:
        filo.tool(VERBO_SCRITTURA, {"key": chiave, "value": valore})
    tools = filo.catalogo(TOOL_LETTURA_SMALL)
    print(f"[ddbb_baseline] {len(fatti)} note scritte, catalogo: "
          f"{[t['function']['name'] for t in tools]}", flush=True)
    if not tools:
        raise SystemExit("ROSSO: il catalogo del modo small e' vuoto: "
                         "il braccio ddbb misurerebbe il nulla")

    # il quinto braccio: il banco interroga il motore sul filo e inietta.
    # Stesso protocollo dei lettori classici (una domanda, K note, nessun
    # tool per il modello), lettore diverso — cosi' la tabella confronta
    # LETTORI e non la pazienza del modello nel comporre una chiamata.
    # La sonda qui sotto dice, in una riga, se la domanda INTERA basta al
    # motore: e' la differenza che la fase 10 non aveva misurato, e va
    # scritta nel result, non ricordata.
    sonda_intera = filo.tool("search", {"query": fixture._domanda(task[0]["q"]),
                                        "k": K})
    sonda_parole = filo.tool("search", {"query": _parole_di_contenuto(
        task[0]["q"]), "k": K})
    print(f"[ddbb_baseline] sonda: domanda intera -> {sonda_intera[:60]!r}"
          f" | parole di contenuto -> {sonda_parole[:60]!r}", flush=True)
    conteggio: Dict[str, int] = {}
    lettore_ddbb = lambda domanda, k: _leggi_ddbb(  # noqa: E731
        filo, domanda, k, conteggio)
    campioni = _campioni(fatti, task, tools, lettore_ddbb)
    print(f"[ddbb_baseline] ddbb-prefill: {conteggio.get('voci', 0)} voci"
          f" iniettate, {conteggio.get('troncate', 0)} troncate,"
          f" {conteggio.get('silenzi', 0)} domande senza risultato",
          flush=True)
    if conteggio.get("troncate", 0):
        print("[ddbb_baseline] ATTENZIONE: il braccio ddbb-prefill inietta"
              " valori tagliati al tetto di 128 byte del modo small: legge"
              " meno byte degli altri due lettori, e il confronto va letto"
              " con questa riserva", flush=True)

    def _eval(risposta: str, gold: str) -> bool:
        return righello.corretto_con_date(gold, risposta)

    async def _executor(nome: str, args: Dict[str, Any]) -> str:
        return filo.tool(nome, args)

    risultato = _run_eval_suite(
        eval_name="ddbb_baseline",
        model_name=model_name,
        base_url=base_url,
        concurrency=concurrency,
        samples=campioni,
        eval_fn=_eval,
        thinking=enable_thinking,
        limit=None,
        max_output_tokens=kwargs.get("max_output_tokens"),
        tool_executor=_executor,
        max_tool_rounds=8,
    )
    filo.chiudi()
    risultato["ddbb_baseline"] = {
        "task": len(task),
        "fatti_nel_motore": len(fatti),
        "bracci": list(BRACCI),
        "k_lettori": K,
        "tool_esposti": [t["function"]["name"] for t in tools],
        "modo": "small",
        "lettori": "banco/lettori.py (bm25 e fts5, gli stessi del banco offline)",
        "prefill": {
            "lettore": "ddbb `search` sul filo (modo small), iniettato",
            "voci": conteggio.get("voci", 0),
            "troncate": conteggio.get("troncate", 0),
            "silenzi": conteggio.get("silenzi", 0),
            "protocollo": "stesso dei lettori classici: una domanda, K note,"
                          " nessun tool per il modello",
            "sonda_domanda_intera": sonda_intera[:200],
            "sonda_parole": sonda_parole[:200],
        },
    }
    return risultato


run_ddbb_baseline.requires_tool_calling = True
