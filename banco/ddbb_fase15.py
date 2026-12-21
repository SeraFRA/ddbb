# -*- coding: utf-8 -*-
"""ddbb_fase15: il plugin gBench della FASE 15 — la forma dell'interazione
OLTRE Qwen2.5, su UN solo modello (Nanbeige/Nanbeige4.3-3B).

PERCHE' QUESTA FASE ESISTE. La fase 14 ha verificato su Qwen2.5-1.5B che la
forma dell'interazione e' il collo di bottiglia del braccio a tool (P1:
`ddbb-open` 96,2% e `ddbb-1tok` 96,6% contro il controllo `ddbb` 79,0%) e
che il rifiuto del prefill e' indotto dalla forma del prompt da 1 nota (P2:
rifiuti password 85,0% del controllo contro 1,8% del k3). La fase 15 chiede
se il risultato SI GENERALIZZA oltre la famiglia Qwen2.5: stesso corpus,
stessi cinque bracci accoppiati, stesso ordine contratto, UN modello mai
misurato dal banco. Preregistrata in
`didattica/preregistrazione-fase15.md` PRIMA della corsa.

COSA CAMBIA RISPETTO ALLA FASE 14 (dichiarato in preregistrazione §1 e §6)
- Il modello: `Nanbeige/Nanbeige4.3-3B` servito con vllm 0.34.0 col parser
  che il README del modello prescrive (`--tool-call-parser qwen3_coder
  --reasoning-parser qwen3 --enable-auto-tool-choice`; la fase 14 usava
  `hermes` per Qwen2.5). Il formato XML dei tool call e' normalizzato lato
  server da vLLM nel `tool_calls` OpenAI che gbench consuma: la meccanica
  del banco non cambia.
- Il modo di generazione: `enable_thinking=False` (modo «non-thinking»
  documentato dal README del modello). Il template di Nanbeige ha il
  thinking acceso di default; gbench invia `enable_thinking=False` col flag
  `thinking=False` di questa funzione (verificato in
  `gbench/runners/eval_suites/base.py`: `effective_chat_template_kwargs` e
  `_send_single_request` mandano `chat_template_kwargs` nel body di
  chat/completions). Nessun altro kwarg del template si tocca: il
  `tool_call_format` resta il default `'xml'`, quello che il parser
  `qwen3_coder` sa leggere.

COSA NON CAMBIA (riuso strutturale, non copia)
- I CINQUE BRACCI, nell'ordine contratto `idx % 5`, sono `fase14.BRACCI`;
  i cataloghi ristretti sono `fase14.CATALOGO_*`; le lezioni sono
  `fase14.LEZIONE_OPEN` / `fase14.LEZIONE_1TOK` e la `LEZIONE_LAYOUT` di
  `ddbb_baseline`; i campioni sono costruiti da `fase14._campioni` (la
  STESSA funzione della fase 14: i prompt sono byte-identici per
  costruzione); i lettori sono `fase13._leggi_ddbb` (controllo) e
  `fase14._leggi_ddbb_k3` (k3); famiglia, entita' e chiave piena si derivano
  con `fase14.famiglia_e_entita` / `fase14.chiave_piena`. La meccanica e'
  quella gia' gated da `strumenti/bench/prova-fase14.py` [F1]-[F7], che la
  preflight della fase 15 rigira sul motore della corsa.
- Il layer: tutto vive qui, nel layer banco/plugin. Nessun file C del
  prodotto viene toccato.

PERCHE' LA FUNZIONE DI CORSA E' QUI E NON IMPORTATA. Il loader di gbench
(`gbench/runners/eval_suites/loader.py`) registra una `run_*` solo se e'
DEFINITA nel modulo del plugin (`fn.__module__ == module.__name__`): una
funzione importata da `ddbb_fase14` non verrebbe registrata come
`ddbb_fase15`. La funzione di corsa e' quindi qui, sottile: ogni meccanica
dentro di lei e' importata dalla fase 14, non ricopiata.

LIMITI (in testa, non scoperti dopo)
- Un modello per corsa, come le fasi 9-14; K=3, modo small, righello di
  sempre, lessico del chiamante (MOTORE_LESSICO): tutto fermo dalla
  fase 13/14.
- I lettori non guardano MAI il gold: famiglia ed entita' si derivano dal
  template della domanda. Se una domanda non matcha nessun template, il
  lettore k3 fa solo la query di contenuto e il pacchetto puo' restare
  corto: si conta (`senza_template`, `corti`), non si inventa.
- Il template di Nanbeige inserisce un prompt di sistema di default in
  cinese quando non c'e' un messaggio di sistema (i campioni del banco
  hanno un solo messaggio user): e' una proprieta' del modello sotto
  misura, dichiarata in preregistrazione §6, non un bug del banco.
- Quanti tool call il modello fa per braccio si misura dai transcript dopo
  la corsa (metrica dichiarata in preregistrazione §5): se nei bracci a
  tool sono zero, quel braccio misura il template e non la forma della
  query.
"""

import os
import random
import sys
from typing import Any, Dict

# gbench si importa DOVE SERVE (dentro la corsa), non in cima al file: la
# costruzione dei campioni la riusa anche la preflight, che gira in locale
# senza gbench installato. Stesso motivo di `ddbb_fase14.py`.
def _run_eval_suite(*args, **kwargs):
    from gbench.runners.eval_suites.base import run_eval_suite
    return run_eval_suite(*args, **kwargs)

# il plugin della FASE 14 si importa qui perche' OGNI meccanica dei bracci
# deve essere quella della fase 14: si riusano le sue funzioni, non si
# riscrivono (una fonte sola). Come lei importa la fixture, i lettori e il
# righello da dove stanno sempre.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ddbb_fase14 as fase14  # noqa: E402
import ddbb_memory as fixture  # noqa: E402
import righello  # noqa: E402

PILLAR = "7. DDBB EXTERNAL MEMORY (custom)"

#: i cinque bracci, NELL'ORDINE contratto (idx % 5): RIUSATI dalla fase 14.
BRACCI = fase14.BRACCI

#: quante note inietta un lettore: lo stesso K della fase 14.
K = fase14.K

#: i cataloghi ristretti, RIUSATI dalla fase 14 (scelti lato client).
CATALOGO_DDBB = fase14.CATALOGO_DDBB
CATALOGO_OPEN = fase14.CATALOGO_OPEN
CATALOGO_1TOK = fase14.CATALOGO_1TOK

#: il verbo di scrittura del modo small (riusato dalla fase 14).
VERBO_SCRITTURA = fase14.VERBO_SCRITTURA


def run_ddbb_fase15(model_name: str, base_url: str, concurrency: int,
                    enable_thinking: bool = False, **kwargs) -> Dict[str, Any]:
    """La corsa della fase 15: STESSO protocollo della fase 14, UN modello.

    `enable_thinking=False` (default) e' il modo non-thinking dichiarato in
    preregistrazione §1: gbench lo traduce in `enable_thinking=False` nel
    `chat_template_kwargs` della richiesta, che il template di Nanbeige
    conosce (riga 185 del template: blocco `<think>` vuoto).
    """
    binario = os.environ.get("DDBB_MCP_BIN", "mcp_server")
    fatti = fixture._genera_fatti()
    task = fixture._genera_task(fatti, random.Random(fixture.SEME))

    limit = kwargs.get("limit")
    if limit is not None:
        task = task[:max(1, int(limit) // len(BRACCI))]
    print(f"[ddbb_fase15] {len(task)} task x {len(BRACCI)} bracci "
          f"({', '.join(BRACCI)}) = {len(BRACCI) * len(task)} generazioni; "
          f"{len(fatti)} fatti; K={K}; modello {model_name}; "
          f"enable_thinking={enable_thinking}", flush=True)

    filo = fixture.FiloMcp(binario, modo="small")
    for chiave, valore in fatti:
        filo.tool(VERBO_SCRITTURA, {"key": chiave, "value": valore})
    # i cataloghi ristretti: le STESSE liste della fase 14, costruite sul
    # filo di questa corsa con la stessa funzione.
    cataloghi = {
        "ddbb": filo.catalogo(CATALOGO_DDBB),
        "ddbb-open": filo.catalogo(CATALOGO_OPEN),
        "ddbb-1tok": filo.catalogo(CATALOGO_1TOK),
    }
    print(f"[ddbb_fase15] {len(fatti)} note scritte, cataloghi lato client: "
          + " ".join(f"{b}={[t['function']['name'] for t in c]}"
                      for b, c in cataloghi.items()), flush=True)
    for braccio, catal in cataloghi.items():
        if not catal:
            raise SystemExit(f"ROSSO: il catalogo del braccio {braccio} e' "
                             "vuoto: quel braccio misurerebbe il nulla")

    # le sonde, come nella fase 14: cosa torna il motore sulle FORME delle
    # query di questa fase, scritto nel result non ricordato.
    t0 = task[0]
    fam0, ent0 = fase14.famiglia_e_entita(t0["q"])
    sonda = {
        "contenuto": filo.tool("search", {
            "query": fase14.fase13._parole_di_contenuto(t0["q"]), "k": K})[:200],
        "entita": (filo.tool("search", {"query": ent0, "k": K})[:200]
                   if ent0 else ""),
        "famiglia": (filo.tool("search", {
            "query": fase14.PAROLA_FAMIGLIA.get(fam0, ""), "k": K})[:200]
                    if fam0 else ""),
        "open_chiave_piena": (filo.tool("open", {
            "key": fase14.chiave_piena(fam0, ent0)})[:200] if fam0 else ""),
    }
    print(f"[ddbb_fase15] sonde sul task 0 ({fam0}): "
          f"contenuto -> {sonda['contenuto'][:60]!r} | "
          f"entita' -> {sonda['entita'][:60]!r}", flush=True)

    conteggio_prefill: Dict[str, int] = {}
    conteggio_k3: Dict[str, int] = {}
    # i lettori: il controllo e' il `_leggi_ddbb` della fase 13 riusato com'e'
    # (attraverso il riferimento che il plugin della fase 14 ne tiene), il k3
    # e' il `_leggi_ddbb_k3` della fase 14. Nessuno dei due e' ricopiato qui.
    lettore_prefill = lambda domanda, k: fase14.fase13._leggi_ddbb(  # noqa: E731
        filo, domanda, k, conteggio_prefill)
    lettore_k3 = lambda domanda, k: fase14._leggi_ddbb_k3(  # noqa: E731
        filo, domanda, k, conteggio_k3)
    # i campioni: costruiti dalla STESSA funzione della fase 14
    # (`_campioni`), con le stesse lezioni e gli stessi cataloghi: i prompt
    # sono byte-identici per costruzione, non per promessa.
    campioni = fase14._campioni(fatti, task, cataloghi,
                                lettore_prefill, lettore_k3)
    print(f"[ddbb_fase15] ddbb-prefill: {conteggio_prefill.get('voci', 0)} "
          f"voci iniettate, {conteggio_prefill.get('troncate', 0)} troncate,"
          f" {conteggio_prefill.get('silenzi', 0)} silenzi", flush=True)
    print(f"[ddbb_fase15] ddbb-prefill-k3: {conteggio_k3.get('voci', 0)} "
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
        eval_name="ddbb_fase15",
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
    risultato["ddbb_fase15"] = {
        "task": len(task),
        "fatti_nel_motore": len(fatti),
        "bracci": list(BRACCI),
        "k_lettori": K,
        "cataloghi": {b: [t["function"]["name"] for t in c]
                      for b, c in cataloghi.items()},
        "modo": "small",
        "modello": model_name,
        "enable_thinking": enable_thinking,
        "tool_call_parser": "qwen3_coder (prescritto dal README del modello; "
                            "la fase 14 usava hermes per Qwen2.5)",
        "controlli": "ddbb e ddbb-prefill identici alla fase 13/14: funzioni "
                     "riusate (ddbb_fase15 importa ddbb_fase14, che importa "
                     "ddbb_baseline; gate [F7] di prova-fase14.py)",
        "meccanica": "campioni costruiti da ddbb_fase14._campioni, lettori "
                     "ddbb_fase14._leggi_ddbb_k3 e ddbb_baseline._leggi_ddbb: "
                     "riuso strutturale, non copia",
        "prefill": {
            "lettore": "ddbb_baseline._leggi_ddbb riusato (fase 13)",
            "voci": conteggio_prefill.get("voci", 0),
            "troncate": conteggio_prefill.get("troncate", 0),
            "silenzi": conteggio_prefill.get("silenzi", 0),
        },
        "prefill_k3": {
            "lettore": "ddbb_fase14._leggi_ddbb_k3 riusato",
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


run_ddbb_fase15.requires_tool_calling = True
