# -*- coding: utf-8 -*-
"""ddbb_fase14: il plugin gBench della FASE 14 — la FORMA DELL'INTERAZIONE.

PERCHE' QUESTA FASE ESISTE. La diagnosi della fase 13
(`didattica/diagnosi-fase13.md`) ha misurato che il collo di bottiglia non
e' la retrieval (la gold era rango 1 a confidenza 0,95 in 69/95 dei task
che l'1.5B sbagliava) ma la forma dell'interazione: l'1.5B chiede
`password-<E>` e inonda i k=5 di 4 distrattori same-namespace a 0,36,
mentre lo 0.5B chiede solo-entita' (2,16 hit, conversione 96,6%) e il 3B
usa `open` con la chiave piena (471 open, 99,0%); e i rifiuti di
`ddbb-prefill` sono tutti in famiglia password, con la gold nel prompt
142/142, al tasso dell'88,7% su prompt da 1 nota contro l'1,2% di bm25
con 3 note. Questa fase misura le contromisure, preregistrate in
`didattica/preregistrazione-fase14.md` PRIMA della corsa.

I CINQUE BRACCI (accoppiati: ogni domanda corre in tutti e cinque;
l'ordine e' il contratto `source_sample_idx % 5`, dichiarato in
preregistrazione §1)

- "ddbb"           controllo, IDENTICO alla fase 13: stessa lezione di
                   layout, stesso catalogo [search, open]. Le funzioni sono
                   RIUSATE da `ddbb_baseline` (import qui sotto), non
                   copiate: l'identita' e' strutturale e la prova
                   `strumenti/bench/prova-fase14.py` [F7] la verifica byte
                   per byte.
- "ddbb-open"      catalogo vincolato a `open` solo, con una lezione che
                   documenta le STESSE chiavi piene e dice di aprire la
                   chiave piena dell'entita' nominata (LEZIONE_OPEN).
- "ddbb-1tok"      catalogo vincolato a `search` solo, con una lezione che
                   impone la query di UN token (la sola entita';
                   LEZIONE_1TOK). La compliance si misura dai transcript.
- "ddbb-prefill"   controllo, IDENTICO alla fase 13: il lettore
                   `_leggi_ddbb` riusato com'e'.
- "ddbb-prefill-k3"  stesso lettore, pacchetto RIEMPITO a K note con la
                   politica dichiarata in preregistrazione §2: tre query in
                   ordine (parole di contenuto, sola entita', parola di
                   famiglia), merge con dedup per chiave, tetto a K.

IL LAYER (dichiarato in preregistrazione §1). Tutto vive qui, nel layer
banco/plugin: cataloghi ristretti e lezioni lato client. NESSUN knob di
prodotto e' necessario — il K=3 forzato si ottiene con query di `search`
aggiuntive fatte dal client sul verbo pubblico, misurate sul motore vero
prima della preregistrazione. Nessun file C del prodotto viene toccato.

ATTENZIONE AL NOME. "ddbb-prefill" qui e' il braccio della fase 13
(lettura `search` sul filo + iniezione nel prompt), NON il tool `prefill`
del prodotto [M18] che le fasi 2-9 misuravano.

LIMITI (in testa, non scoperti dopo)
- Un modello per corsa, come le fasi 9-13; K=3, modo small, righello di
  sempre, lessico del chiamante (MOTORE_LESSICO): tutto fermo dalla
  fase 13.
- I lettori non guardano MAI il gold: famiglia ed entita' si derivano dal
  template della domanda (`famiglia_e_entita`). `chiave_piena` esiste solo
  per gli strumenti di PROVA, che la usano per verificare la retrieval —
  mai dentro i lettori.
- Se una domanda non matcha nessun template, il lettore k3 fa solo la
  query di contenuto e il pacchetto puo' restare corto: si conta
  (`senza_template`, `corti`), non si inventa.
- La quota di query conformi all'istruzione «un token» non si puo'
  verificare senza modello: si misura dai transcript dopo la corsa
  (metrica dichiarata in preregistrazione §5).
"""

import json
import os
import random
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

# gbench si importa DOVE SERVE (dentro la corsa), non in cima al file: la
# costruzione dei campioni la riusa anche `strumenti/bench/prova-fase14.py`,
# che gira in locale senza gbench installato. Stesso motivo di
# `ddbb_baseline.py` e `ddbb_memory.py`.
def _run_eval_suite(*args, **kwargs):
    from gbench.runners.eval_suites.base import run_eval_suite
    return run_eval_suite(*args, **kwargs)

# la fixture, i lettori e il righello vivono dove stanno sempre; il plugin
# della FASE 13 si importa qui perche' i due bracci controllo devono essere
# IDENTICI a quelli della fase 13: si riusano le sue funzioni, non si
# riscrivono (una fonte sola).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ddbb_memory as fixture  # noqa: E402
import ddbb_baseline as fase13  # noqa: E402
import lettori  # noqa: E402
import righello  # noqa: E402

PILLAR = "7. DDBB EXTERNAL MEMORY (custom)"

#: i cinque bracci, NELL'ORDINE contratto (idx % 5): dichiarato in
#: preregistrazione §1, non si cambia senza rigenerare tutto.
BRACCI = ["ddbb", "ddbb-open", "ddbb-1tok", "ddbb-prefill", "ddbb-prefill-k3"]

#: quante note inietta un lettore. Lo stesso K del banco offline e della
#: fase 13: e' la manopola del confronto, non un valore trovato dopo.
K = int(os.environ.get("DDBB_BASELINE_K", "3"))

#: i cataloghi ristretti, SCELTI LATO CLIENT: quali verbi il modello vede
#: in ogni braccio a tool. Il controllo usa lo stesso catalogo della
#: fase 13 (riusato, non ricopiato).
CATALOGO_DDBB = fase13.TOOL_LETTURA_SMALL          # ["search", "open"]
CATALOGO_OPEN = ["open"]
CATALOGO_1TOK = ["search"]

#: il verbo di scrittura del modo small (riusato dalla fase 13).
VERBO_SCRITTURA = fase13.VERBO_SCRITTURA

#: la lezione del braccio `ddbb-open`: le STESSE chiavi documentate della
#: fase 13 (frase invariata), ma il verbo e' solo `open` sulla chiave
#: piena. Dichiarata in preregistrazione §2.
LEZIONE_OPEN = (
    "You have an external memory you can query with the provided tool: "
    "`open` takes a key and returns its value. The memory layout is "
    "documented: keys look like secrets/password-<service>, "
    "subscriptions/<service>-renewal and contacts/<person>-email (all "
    "lowercase, hyphens). Open the full key of the entity the question "
    "names — the namespace is part of the key — and the value comes back. "
    "If a key returns nothing, check the spelling. ")

#: la lezione del braccio `ddbb-1tok`: `search` con query di UN token (la
#: sola entita'), con l'avvertenza misurata in diagnosi (le parole di
#: famiglia matchano il namespace e inondano i risultati). Dichiarata in
#: preregistrazione §2.
LEZIONE_1TOK = (
    "You have an external memory you can query with the provided tool: "
    "`search` takes a query and returns the matching keys with their "
    "values. The memory layout is documented: keys look like "
    "secrets/password-<service>, subscriptions/<service>-renewal and "
    "contacts/<person>-email (all lowercase, hyphens). The query must be "
    "ONE token: the entity the question names and nothing else — for a "
    "person, their full name as written in the question. Adding family "
    "words like 'password' or 'subscription' matches the namespace of "
    "every key of that family and floods the results with distractors. "
    "The search matches on form, not on meaning: case and '-', '_', '/' "
    "are ignored, and one typo is tolerated — but a synonym will not be "
    "found. If a query returns nothing, try another spelling. ")

#: i tre template della fixture (`ddbb_memory._genera_task`): da essi si
#: derivano famiglia ed entita' SENZA guardare il gold.
TEMPLATE_PASSWORD = re.compile(r"^What is the password for my (.+) account\?$")
TEMPLATE_RINNOVO = re.compile(r"^When does my (.+) subscription renew\?$")
TEMPLATE_CONTATTO = re.compile(r"^What is (.+)'s email address\?$")

#: la parola di famiglia della domanda, per la query di riempimento k3
#: (misurata sul motore vero: conf 0,93 / 0,82 / 0,95, sopra la soglia
#: 0,35 — vedi preregistrazione §2).
PAROLA_FAMIGLIA = {"password": "password", "renewal": "subscription",
                   "contact": "email"}


def famiglia_e_entita(domanda: str) -> Tuple[Optional[str], Optional[str]]:
    """(famiglia, entita') dalla domanda, coi tre template della fixture.

    Ritorna (None, None) se la domanda non matcha nessun template: in quel
    caso il lettore k3 fa solo la query di contenuto (politica dichiarata)
    e la prova lo conta invece di indovinare.
    """
    m = TEMPLATE_PASSWORD.match(domanda)
    if m:
        return "password", m.group(1)
    m = TEMPLATE_RINNOVO.match(domanda)
    if m:
        return "renewal", m.group(1)
    m = TEMPLATE_CONTATTO.match(domanda)
    if m:
        return "contact", m.group(1)
    return None, None


def chiave_piena(famiglia: Optional[str], entita: Optional[str]) -> Optional[str]:
    """La chiave piena documentata per (famiglia, entita').

    SOLO PER GLI STRUMENTI DI PROVA (`prova-fase14.py`), che la usano per
    VERIFICARE che i lettori trovano la gold: dentro i lettori il gold non
    si guarda mai. Deriva dai template della fixture, non dal gold.
    """
    if famiglia == "password" and entita:
        return f"secrets/password-{entita}"
    if famiglia == "renewal" and entita:
        return f"subscriptions/{entita}-renewal"
    if famiglia == "contact" and entita:
        return f"contacts/{entita.replace(' ', '-')}-email"
    return None


def _voci_dal_filo(grezzo: str) -> List[Tuple[str, str, bool]]:
    """Le voci di una risposta `search` del filo: (chiave, valore, troncata).

    Stessa forma che `ddbb_baseline._leggi_ddbb` si aspetta (lista, o dict
    con "matches"): una derivazione sola per tutti i lettori di qui.
    """
    try:
        dato = json.loads(grezzo)
    except (TypeError, ValueError):
        return []
    voci = dato if isinstance(dato, list) else dato.get("matches", [])
    scelte: List[Tuple[str, str, bool]] = []
    for voce in voci if isinstance(voci, list) else []:
        if isinstance(voce, dict) and "key" in voce and "value" in voce:
            scelte.append((str(voce["key"]), str(voce["value"]),
                           bool(voce.get("truncated"))))
    return scelte


def _leggi_ddbb_k3(filo, domanda: str, k: int,
                   conteggio: Optional[Dict[str, int]] = None
                   ) -> List[Tuple[str, str]]:
    """Il lettore del braccio `ddbb-prefill-k3`: pacchetto RIEMPITO a k note.

    Politica dichiarata in preregistrazione §2, tutta lato client sul verbo
    pubblico `search`: tre query in ordine — (1) le parole di contenuto
    (la stessa query del controllo, riusata dalla fase 13), (2) la sola
    entita', (3) la parola di famiglia della domanda — merge nell'ordine
    delle query, dedup per chiave, tetto a k note. Se il motore non torna
    k note neppure con le tre query, il pacchetto resta corto e si CONTA
    (`corti`), non si inventa niente.
    """
    famiglia, entita = famiglia_e_entita(domanda)
    query = [fase13._parole_di_contenuto(domanda)]
    if famiglia is not None:
        query.append(entita or "")
        query.append(PAROLA_FAMIGLIA[famiglia])
    elif conteggio is not None:
        conteggio["senza_template"] = conteggio.get("senza_template", 0) + 1
    scelte: List[Tuple[str, str]] = []
    viste = set()
    for q in query:
        if len(scelte) >= k:
            break
        for chiave, valore, troncata in _voci_dal_filo(
                filo.tool("search", {"query": q, "k": k})):
            if chiave in viste:
                continue
            viste.add(chiave)
            scelte.append((chiave, valore))
            if conteggio is not None:
                conteggio["voci"] = conteggio.get("voci", 0) + 1
                if troncata:
                    conteggio["troncate"] = conteggio.get("troncate", 0) + 1
            if len(scelte) >= k:
                break
    if conteggio is not None:
        if not scelte:
            conteggio["silenzi"] = conteggio.get("silenzi", 0) + 1
        elif len(scelte) < k:
            conteggio["corti"] = conteggio.get("corti", 0) + 1
    return scelte[:k]


def _campioni(fatti: List[Tuple[str, str]], task: List[Dict[str, Any]],
              cataloghi: Dict[str, List[Dict[str, Any]]],
              lettore_prefill, lettore_k3) -> List[Tuple[Any, Any, Dict]]:
    """I campioni, braccio per braccio, accoppiati per domanda.

    I due controlli sono costruiti con le STESSE funzioni della fase 13
    (lezione, testa del lettore, `lettori.rendi`): a parita' di scelte del
    lettore i prompt sono byte-identici, e `prova-fase14.py` [F7] lo
    verifica.
    """
    campioni = []
    for t in task:
        domanda = fixture._domanda(t["q"])
        # 1. ddbb: il controllo della fase 13, riusato com'e'
        campioni.append((
            [{"role": "user", "content": fase13.LEZIONE_LAYOUT + domanda}],
            t["gold"], {"category": "ddbb",
                        "tools": cataloghi["ddbb"]}))
        # 2. ddbb-open: solo `open`, lezione che documenta le chiavi piene
        campioni.append((
            [{"role": "user", "content": LEZIONE_OPEN + domanda}],
            t["gold"], {"category": "ddbb-open",
                        "tools": cataloghi["ddbb-open"]}))
        # 3. ddbb-1tok: solo `search`, lezione che impone la query di un token
        campioni.append((
            [{"role": "user", "content": LEZIONE_1TOK + domanda}],
            t["gold"], {"category": "ddbb-1tok",
                        "tools": cataloghi["ddbb-1tok"]}))
        # 4. ddbb-prefill: il controllo della fase 13 (lettore riusato)
        scelte = lettore_prefill(t["q"], K)
        campioni.append((
            [{"role": "user", "content":
              fase13.TESTA_LETTORE + lettori.rendi(scelte) + "\n" + domanda}],
            t["gold"], {"category": "ddbb-prefill"}))
        # 5. ddbb-prefill-k3: stesso protocollo, pacchetto riempito a K note
        scelte = lettore_k3(t["q"], K)
        campioni.append((
            [{"role": "user", "content":
              fase13.TESTA_LETTORE + lettori.rendi(scelte) + "\n" + domanda}],
            t["gold"], {"category": "ddbb-prefill-k3"}))
    return campioni


def run_ddbb_fase14(model_name: str, base_url: str, concurrency: int,
                    enable_thinking: bool = False, **kwargs) -> Dict[str, Any]:
    binario = os.environ.get("DDBB_MCP_BIN", "mcp_server")
    fatti = fixture._genera_fatti()
    task = fixture._genera_task(fatti, random.Random(fixture.SEME))

    limit = kwargs.get("limit")
    if limit is not None:
        task = task[:max(1, int(limit) // len(BRACCI))]
    print(f"[ddbb_fase14] {len(task)} task x {len(BRACCI)} bracci "
          f"({', '.join(BRACCI)}) = {len(BRACCI) * len(task)} generazioni; "
          f"{len(fatti)} fatti; K={K}")

    filo = fixture.FiloMcp(binario, modo="small")
    for chiave, valore in fatti:
        filo.tool(VERBO_SCRITTURA, {"key": chiave, "value": valore})
    cataloghi = {
        "ddbb": filo.catalogo(CATALOGO_DDBB),
        "ddbb-open": filo.catalogo(CATALOGO_OPEN),
        "ddbb-1tok": filo.catalogo(CATALOGO_1TOK),
    }
    print(f"[ddbb_fase14] {len(fatti)} note scritte, cataloghi lato client: "
          + " ".join(f"{b}={[t['function']['name'] for t in c]}"
                      for b, c in cataloghi.items()), flush=True)
    for braccio, catal in cataloghi.items():
        if not catal:
            raise SystemExit(f"ROSSO: il catalogo del braccio {braccio} e' "
                             "vuoto: quel braccio misurerebbe il nulla")

    # le sonde, come nella fase 13: cosa torna il motore sulle FORME delle
    # query di questa fase, scritto nel result non ricordato.
    t0 = task[0]
    fam0, ent0 = famiglia_e_entita(t0["q"])
    sonda = {
        "contenuto": filo.tool("search", {
            "query": fase13._parole_di_contenuto(t0["q"]), "k": K})[:200],
        "entita": (filo.tool("search", {"query": ent0, "k": K})[:200]
                   if ent0 else ""),
        "famiglia": (filo.tool("search", {
            "query": PAROLA_FAMIGLIA.get(fam0, ""), "k": K})[:200]
                    if fam0 else ""),
        "open_chiave_piena": (filo.tool("open", {
            "key": chiave_piena(fam0, ent0)})[:200] if fam0 else ""),
    }
    print(f"[ddbb_fase14] sonde sul task 0 ({fam0}): "
          f"contenuto -> {sonda['contenuto'][:60]!r} | "
          f"entita' -> {sonda['entita'][:60]!r}", flush=True)

    conteggio_prefill: Dict[str, int] = {}
    conteggio_k3: Dict[str, int] = {}
    lettore_prefill = lambda domanda, k: fase13._leggi_ddbb(  # noqa: E731
        filo, domanda, k, conteggio_prefill)
    lettore_k3 = lambda domanda, k: _leggi_ddbb_k3(  # noqa: E731
        filo, domanda, k, conteggio_k3)
    campioni = _campioni(fatti, task, cataloghi, lettore_prefill, lettore_k3)
    print(f"[ddbb_fase14] ddbb-prefill: {conteggio_prefill.get('voci', 0)} "
          f"voci iniettate, {conteggio_prefill.get('troncate', 0)} troncate,"
          f" {conteggio_prefill.get('silenzi', 0)} silenzi", flush=True)
    print(f"[ddbb_fase14] ddbb-prefill-k3: {conteggio_k3.get('voci', 0)} "
          f"voci iniettate, {conteggio_k3.get('troncate', 0)} troncate, "
          f"{conteggio_k3.get('silenzi', 0)} silenzi, "
          f"{conteggio_k3.get('corti', 0)} task con meno di {K} note, "
          f"{conteggio_k3.get('senza_template', 0)} senza template",
          flush=True)

    def _eval(risposta: str, gold: str) -> bool:
        return righello.corretto_con_date(gold, risposta)

    async def _executor(nome: str, args: Dict[str, Any]) -> str:
        return filo.tool(nome, args)

    risultato = _run_eval_suite(
        eval_name="ddbb_fase14",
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
    risultato["ddbb_fase14"] = {
        "task": len(task),
        "fatti_nel_motore": len(fatti),
        "bracci": list(BRACCI),
        "k_lettori": K,
        "cataloghi": {b: [t["function"]["name"] for t in c]
                      for b, c in cataloghi.items()},
        "modo": "small",
        "controlli": "ddbb e ddbb-prefill identici alla fase 13: funzioni "
                     "riusate da banco/ddbb_baseline.py (gate [F7] di "
                     "prova-fase14.py)",
        "prefill": {
            "lettore": "ddbb_baseline._leggi_ddbb riusato (fase 13)",
            "voci": conteggio_prefill.get("voci", 0),
            "troncate": conteggio_prefill.get("troncate", 0),
            "silenzi": conteggio_prefill.get("silenzi", 0),
        },
        "prefill_k3": {
            "lettore": "ddbb_fase14._leggi_ddbb_k3",
            "politica": "tre query in ordine (contenuto, entita', parola "
                        "di famiglia), merge con dedup per chiave, tetto K",
            "voci": conteggio_k3.get("voci", 0),
            "troncate": conteggio_k3.get("troncate", 0),
            "silenzi": conteggio_k3.get("silenzi", 0),
            "corti": conteggio_k3.get("corti", 0),
            "senza_template": conteggio_k3.get("senza_template", 0),
        },
        "sonde": sonda,
    }
    return risultato


run_ddbb_fase14.requires_tool_calling = True
