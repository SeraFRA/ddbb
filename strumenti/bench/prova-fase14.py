#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prova-fase14.py — la meccanica dei bracci della FASE 14 sul motore VERO.

PERCHE' ESISTE. La preregistrazione (`didattica/preregistrazione-fase14.md`
§1-§2) dichiara le meccaniche dei cinque bracci CON NUMERI misurati in
locale prima della corsa; questo gate le RIVERIFICA sul motore compilato,
cosi' un numero dichiarato non resta una promessa. Gira in locale prima
della corsa GPU e nella preflight del kernel (`kaggle_fase14.py` lo
richiama col binario della corsa): se la meccanica diverge, la corsa non
parte.

I GATE (numerati, ognuno con la sua soglia; EXIT != 0 se uno salta)
  [F1] derivazione da template: tutti i 500 task matchano uno dei tre
       template della fixture e la chiave piena derivata porta il fatto
       giusto — soglia 500/500 (solo stringhe, senza motore).
  [F2] cataloghi ristretti lato client: `catalogo(["open"])` torna
       esattamente 1 tool di nome "open", `catalogo(["search"])` 1 di nome
       "search", `catalogo(["search","open"])` 2 — soglie 1/1/2.
  [F3] responding `open`: open con la chiave piena derivata dal template
       torna il valore gold — soglia N/N sui task sonda.
  [F4] responding `search` a un token: search con la sola entita' ha la
       chiave gold fra gli hit — soglia N/N.
  [F5] lettore controllo (fase 13, riusato): la gold e' nel pacchetto
       iniettato — soglia N/N; si stampa la distribuzione del numero di
       note (atteso: quasi sempre 1, come in fase 13).
  [F6] lettore k3: il pacchetto ha ESATTAMENTE K note — soglia N/N; la
       gold e' presente — N/N; si contano i task "corti" (atteso 0) e la
       posizione della gold nel pacchetto.
  [F7] identita' dei controlli e contratto di costruzione: i prompt del
       braccio `ddbb` ricostruiti da `ddbb_fase14` sono byte-identici a
       quelli di `ddbb_baseline` su TUTTI i 500 task (solo stringhe); i
       prompt del braccio `ddbb-prefill` sono byte-identici sui task sonda
       (stesse scelte del lettore date a entrambi i costruttori); e i
       campioni sono 5 per task, nelle categorie nell'ordine di BRACCI,
       coi tools solo nei tre bracci a tool (2/1/1).

USO
  python strumenti/bench/prova-fase14.py [--task-per-famiglia N]

  DDBB_BIN indica il binario (default: mcp_server compilato in radice).
  La taglia e' quella della fase 13/14 (DDBB_TASK_PER_TIPO=167,
  DDBB_TASK_TOTALI=500, default di questo strumento): il corpus deve
  essere quello dell'estratto committato, lo verifica la preflight.
  N default = 30 task per famiglia (90 task sonda sul motore vero).
"""

from __future__ import annotations

import argparse
import os
import random
import sys

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.dirname(os.path.dirname(QUI))
sys.path.insert(0, os.path.join(RADICE, "banco"))
sys.path.insert(0, QUI)

# la taglia va nell'ambiente PRIMA che la fixture la legga (TASK_PER_TIPO
# e' una costante di modulo): default della fase 13/14, dichiarati.
os.environ.setdefault("DDBB_TASK_PER_TIPO", "167")
os.environ.setdefault("DDBB_TASK_TOTALI", "500")

import ddbb_memory as fixture      # noqa: E402
import ddbb_baseline as fase13     # noqa: E402
import ddbb_fase14 as fase14       # noqa: E402


def _binario() -> str:
    """Il motore vero. Nessun download silenzioso: se manca, si dice."""
    for candidato in (os.environ.get("DDBB_BIN"),
                      os.path.join(RADICE, "mcp_server.exe"),
                      os.path.join(RADICE, "mcp_server")):
        if candidato and os.path.exists(candidato):
            return candidato
    raise SystemExit("ROSSO: nessun motore. Compila `make mcp_server` o punta "
                     "DDBB_BIN al binario: la meccanica si misura sul "
                     "prodotto vero, non su una imitazione.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="meccanica dei bracci fase 14")
    ap.add_argument("--task-per-famiglia", type=int, default=30,
                    help="task sonda per famiglia sul motore vero "
                         "(default 30 -> 90 task)")
    args = ap.parse_args(argv)
    n_fam = max(1, args.task_per_famiglia)

    problemi: list[str] = []
    fatti = [(k, v) for k, v in fixture._genera_fatti()]
    valori = dict(fatti)
    task = fixture._genera_task(fatti, random.Random(fixture.SEME))
    print(f"[prova-fase14] {len(task)} task, {len(fatti)} fatti, "
          f"K={fase14.K}, sonda {n_fam} per famiglia", flush=True)

    # ---- [F1] derivazione da template, su TUTTI i task (solo stringhe) --
    ok_template = 0
    per_famiglia: dict[str, list] = {}
    for t in task:
        fam, ent = fase14.famiglia_e_entita(t["q"])
        chiave = fase14.chiave_piena(fam, ent)
        if fam is not None and chiave is not None \
                and valori.get(chiave) == t["gold"]:
            ok_template += 1
            per_famiglia.setdefault(fam, []).append(t)
    print(f"[F1] template+chiave derivata giusta: {ok_template}/{len(task)}",
          flush=True)
    if ok_template != len(task):
        problemi.append(f"[F1] derivazione da template: {ok_template}/"
                        f"{len(task)}, attesa {len(task)}/{len(task)}")

    # i task sonda: i primi N per famiglia, nell'ordine della fixture
    sonda = [t for fam in ("password", "renewal", "contact")
             for t in per_famiglia.get(fam, [])[:n_fam]]
    n_sonda = len(sonda)
    conteggi_fam = {f: len(v) for f, v in per_famiglia.items()}
    print(f"[prova-fase14] task sonda sul motore: {n_sonda} "
          f"(per famiglia: {conteggi_fam})", flush=True)

    filo = fixture.FiloMcp(_binario(), modo="small")
    try:
        for chiave, valore in fatti:
            filo.tool(fase14.VERBO_SCRITTURA, {"key": chiave,
                                               "value": valore})
        print(f"[prova-fase14] {len(fatti)} note scritte nel modo small",
              flush=True)

        # ---- [F2] cataloghi ristretti lato client ----------------------
        cat_open = filo.catalogo(fase14.CATALOGO_OPEN)
        cat_1tok = filo.catalogo(fase14.CATALOGO_1TOK)
        cat_ddbb = filo.catalogo(fase14.CATALOGO_DDBB)
        nomi = lambda c: sorted(t["function"]["name"] for t in c)  # noqa: E731
        print(f"[F2] cataloghi: open={nomi(cat_open)} 1tok={nomi(cat_1tok)} "
              f"ddbb={nomi(cat_ddbb)}", flush=True)
        if nomi(cat_open) != ["open"]:
            problemi.append(f"[F2] catalogo [open]: {nomi(cat_open)}")
        if nomi(cat_1tok) != ["search"]:
            problemi.append(f"[F2] catalogo [search]: {nomi(cat_1tok)}")
        if nomi(cat_ddbb) != ["open", "search"]:
            problemi.append(f"[F2] catalogo [search, open]: {nomi(cat_ddbb)}")
        cataloghi = {"ddbb": cat_ddbb, "ddbb-open": cat_open,
                     "ddbb-1tok": cat_1tok}

        # ---- [F3] responding open con la chiave piena -------------------
        ok_open = 0
        for t in sonda:
            fam, ent = fase14.famiglia_e_entita(t["q"])
            testo = filo.tool("open",
                              {"key": fase14.chiave_piena(fam, ent)})
            if t["gold"] in testo:
                ok_open += 1
        print(f"[F3] open(chiave piena) torna la gold: {ok_open}/{n_sonda}",
              flush=True)
        if ok_open != n_sonda:
            problemi.append(f"[F3] open con chiave piena: {ok_open}/{n_sonda}")

        # ---- [F4] responding search con la sola entita' -----------------
        ok_1tok = 0
        for t in sonda:
            fam, ent = fase14.famiglia_e_entita(t["q"])
            chiave = fase14.chiave_piena(fam, ent)
            voci = fase14._voci_dal_filo(
                filo.tool("search", {"query": ent, "k": fase14.K}))
            if chiave in [c for c, _v, _tr in voci]:
                ok_1tok += 1
        print(f"[F4] search(sola entita') ha la gold fra gli hit: "
              f"{ok_1tok}/{n_sonda}", flush=True)
        if ok_1tok != n_sonda:
            problemi.append(f"[F4] search a un token: {ok_1tok}/{n_sonda}")

        # ---- [F5] lettore controllo (fase 13 riusato) -------------------
        conteggio_ctrl: dict = {}
        scelte_ctrl: list = []
        ok_ctrl = 0
        distribuzione: dict = {}
        for t in sonda:
            fam, ent = fase14.famiglia_e_entita(t["q"])
            chiave = fase14.chiave_piena(fam, ent)
            scelte = fase13._leggi_ddbb(filo, t["q"], fase14.K, conteggio_ctrl)
            scelte_ctrl.append(scelte)
            distribuzione[len(scelte)] = distribuzione.get(len(scelte), 0) + 1
            if chiave in [c for c, _v in scelte]:
                ok_ctrl += 1
        print(f"[F5] lettore controllo: gold nel pacchetto {ok_ctrl}/{n_sonda};"
              f" note per task {dict(sorted(distribuzione.items()))}; "
              f"voci {conteggio_ctrl.get('voci', 0)}, silenzi "
              f"{conteggio_ctrl.get('silenzi', 0)}", flush=True)
        if ok_ctrl != n_sonda:
            problemi.append(f"[F5] lettore controllo: {ok_ctrl}/{n_sonda}")

        # ---- [F6] lettore k3: esattamente K note, gold presente ----------
        conteggio_k3: dict = {}
        scelte_k3: list = []
        ok_k3_n = ok_k3_gold = 0
        posizioni: dict = {}
        for t in sonda:
            fam, ent = fase14.famiglia_e_entita(t["q"])
            chiave = fase14.chiave_piena(fam, ent)
            scelte = fase14._leggi_ddbb_k3(filo, t["q"], fase14.K, conteggio_k3)
            scelte_k3.append(scelte)
            chiavi = [c for c, _v in scelte]
            if len(scelte) == fase14.K:
                ok_k3_n += 1
            if chiave in chiavi:
                ok_k3_gold += 1
                pos = chiavi.index(chiave)
                posizioni[pos] = posizioni.get(pos, 0) + 1
        print(f"[F6] lettore k3: pacchetti da {fase14.K} note "
              f"{ok_k3_n}/{n_sonda}, gold presente {ok_k3_gold}/{n_sonda}, "
              f"posizione della gold {dict(sorted(posizioni.items()))}; "
              f"corti {conteggio_k3.get('corti', 0)}, silenzi "
              f"{conteggio_k3.get('silenzi', 0)}, senza_template "
              f"{conteggio_k3.get('senza_template', 0)}", flush=True)
        if ok_k3_n != n_sonda:
            problemi.append(f"[F6] k3 pacchetti da K note: {ok_k3_n}/{n_sonda}")
        if ok_k3_gold != n_sonda:
            problemi.append(f"[F6] k3 gold presente: {ok_k3_gold}/{n_sonda}")

        # ---- [F7] identita' dei controlli e contratto di costruzione -----
        # (a) braccio ddbb su TUTTI i task: solo stringhe, nessun motore.
        #     phase13._campioni mette ddbb all'indice 1 di ogni gruppo di 5,
        #     fase14._campioni all'indice 0: si confrontano i content.
        finti = lambda _d, _k: []  # noqa: E731  i lettori non servono qui
        camp13 = fase13._campioni(fatti, task, cat_ddbb, finti)
        camp14 = fase14._campioni(fatti, task, cataloghi, finti, finti)
        ok_ddbb = 0
        for i in range(len(task)):
            c13 = camp13[i * len(fase13.BRACCI) + 1]
            c14 = camp14[i * len(fase14.BRACCI) + 0]
            if c13[0][0]["content"] == c14[0][0]["content"] \
                    and c13[2].get("category") == "ddbb" \
                    and c14[2].get("category") == "ddbb":
                ok_ddbb += 1
        print(f"[F7a] prompt ddbb byte-identici alla fase 13: "
              f"{ok_ddbb}/{len(task)}", flush=True)
        if ok_ddbb != len(task):
            problemi.append(f"[F7a] identita' braccio ddbb: {ok_ddbb}/"
                            f"{len(task)}")

        # (b) braccio ddbb-prefill sui task sonda: STESSE scelte del
        #     lettore date a entrambi i costruttori (lookup, come fa
        #     caching.py col gate di equivalenza). Un iteratore PER
        #     costruzione: lo stesso iter consumato due volte darebbe
        #     StopIteration, non un confronto.
        def lookup_da(scelte_list):
            it = iter(scelte_list)
            return lambda _d, _k: next(it)

        camp13s = fase13._campioni(fatti, sonda, cat_ddbb,
                                   lookup_da(scelte_ctrl))
        camp14s = fase14._campioni(fatti, sonda, cataloghi,
                                   lookup_da(scelte_ctrl),
                                   lookup_da(scelte_k3))
        ok_prefill = 0
        for i in range(n_sonda):
            c13 = camp13s[i * len(fase13.BRACCI) + 4]   # ddbb-prefill in fase 13
            c14 = camp14s[i * len(fase14.BRACCI) + 3]   # ddbb-prefill in fase 14
            if c13[0][0]["content"] == c14[0][0]["content"]:
                ok_prefill += 1
        print(f"[F7b] prompt ddbb-prefill byte-identici alla fase 13: "
              f"{ok_prefill}/{n_sonda}", flush=True)
        if ok_prefill != n_sonda:
            problemi.append(f"[F7b] identita' braccio ddbb-prefill: "
                            f"{ok_prefill}/{n_sonda}")

        # (c) contratto di costruzione: 5 campioni per task, categorie
        #     nell'ordine di BRACCI, tools solo nei bracci a tool (2/1/1).
        ok_costruzione = 0
        attesi_tools = {"ddbb": ["open", "search"], "ddbb-open": ["open"],
                        "ddbb-1tok": ["search"]}
        for i in range(n_sonda):
            gruppo = camp14s[i * len(fase14.BRACCI):(i + 1) * len(fase14.BRACCI)]
            categorie = [c[2].get("category") for c in gruppo]
            if categorie != fase14.BRACCI:
                continue
            bene = True
            for c in gruppo:
                categoria = c[2].get("category")
                tools = c[2].get("tools")
                if categoria in attesi_tools:
                    if sorted(t["function"]["name"] for t in (tools or [])) \
                            != attesi_tools[categoria]:
                        bene = False
                elif tools:
                    bene = False
            if bene and len({str(c[1]) for c in gruppo}) == 1:
                ok_costruzione += 1
        print(f"[F7c] costruzione campioni (ordine BRACCI, tools 2/1/1, "
              f"stessa gold): {ok_costruzione}/{n_sonda}", flush=True)
        if ok_costruzione != n_sonda:
            problemi.append(f"[F7c] costruzione: {ok_costruzione}/{n_sonda}")
    finally:
        filo.chiudi()

    print(f"\n[prova-fase14] campioni: {n_sonda} task sonda sul motore vero "
          f"({n_fam} per famiglia) + {len(task)} task per l'identita' del "
          f"braccio ddbb (solo stringhe)", flush=True)
    if problemi:
        for p in problemi:
            print(f"  [X] {p}")
        print(f"ROSSO: gate non superati: {len(problemi)}")
        return 1
    print("VERDE: tutti i gate [F1]-[F7] passano sul motore vero")
    return 0


if __name__ == "__main__":
    sys.exit(main())
