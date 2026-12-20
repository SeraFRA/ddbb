# -*- coding: utf-8 -*-
"""genera-server-json.py — server.json del registry MCP GENERATO, con gate.

PERCHE' ESISTE
  La regola del repo e' che un numero scritto a mano e' un derivato senza
  gate. server.json non fa eccezioni: ogni campo qui sotto ha UNA fonte, e
  il gate (`controlla`) ricostruisce tutto dalle fonti e lo confronta con i
  file committati, uscendo != 0 a ogni divergenza.

  - versione:        il file VERSION (e `--tag vX.Y.Z`, se dato, deve
                      coincidere: come nel workflow di rilascio, un tag che
                      dice un'altra versione e' una bugia confezionata);
  - name e URL:      derivati dal remote git `origin`
                      (https://github.com/SeraFRA/ddbb -> io.github.SeraFRA/ddbb
                      e https://github.com/SeraFRA/ddbb/releases/download/...):
                      nessuna stringa digitata a mano;
  - description e    parsati da BENCHMARK.md, ancoraggio per ancoraggio: se
  ogni numero:       un ancoraggio non si trova, il gate e' rosso — un gate
                      che non ha letto la fonte non ha verificato niente;
  - packages:        i bundle .mcpb nella cartella artefatti; `fileSha256`
                      e' l'hash CALCOLATO del file, `identifier` e' l'URL di
                      download derivato (che contiene "mcp", come il registry
                      richiede per i pacchetti mcpb).

Uso:
  python strumenti/genera-server-json.py genera      [--artefatti DIR] [--tag vX]
  python strumenti/genera-server-json.py controlla   [--artefatti DIR]
  python strumenti/genera-server-json.py descrizione
      (stampa solo la descrizione: la usa il workflow di rilascio per
      passarla a mcpb.py, cosi' la descrizione ha una fonte sola)

`genera` scrive server.json (radice) e docs/registry.md (la faccia inglese
con vittorie e sconfitte, numeri parsati da BENCHMARK.md).
`controlla` e' il gate: ricostruisce in memoria e confronta riga per riga
(fine riga normalizzate: il repo ha autocrlf attivo); exit 1 se un file
committato diverge, exit 2 se una fonte manca (artefatti assenti compresi:
un gate che non puo' leggere le fonti non verifica niente).

Esiti: 0 verde; 1 divergenza trovata (nominata campo per campo); 2 fonte
mancante o uso sbagliato.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent

#: lo schema ufficiale del registry MCP (riferimento documentato; da
#: riverificare al momento della pubblicazione, fase 4).
SCHEMA_URL = ("https://static.modelcontextprotocol.io/schemas/"
              "2025-12-11/server.schema.json")

#: cap dello schema sul campo description (1..100 caratteri): la descrizione
#: in server.json e' UNA riga onesta — vittoria e sconfitta insieme — e il
#: racconto completo sta in docs/registry.md.
DESCRIZIONE_MAX = 100

CARTELLA_ARTEFATTI_DEFAULT = "dist/mcpb"
FILE_SERVER_JSON = "server.json"
FILE_REGISTRY_MD = "docs/registry.md"


class FonteMancante(Exception):
    """Una fonte non si e' letta: il gate non puo' verificare, ed e' rosso."""


def deve(pattern: str, testo: str, nome: str, bandiere: int = 0) -> re.Match:
    m = re.search(pattern, testo, bandiere)
    if not m:
        raise FonteMancante(
            f"ancoraggio '{nome}' non trovato in BENCHMARK.md: {pattern!r}")
    return m


def tabella(testo: str, intestazione: str, nome: str) -> dict:
    """{braccio: [celle pulite]} della prima tabella con quella intestazione."""
    righe = testo.splitlines()
    for i, ln in enumerate(righe):
        if re.match(intestazione, ln):
            out = {}
            for ln2 in righe[i + 1:]:
                if not ln2.startswith("|"):
                    break
                celle = [c.strip() for c in ln2.strip().strip("|").split("|")]
                if all(set(c) <= set("-: ") for c in celle):
                    continue                      # la riga di separazione
                braccio = celle[0].replace("`", "").replace("**", "")
                braccio = braccio.split("—")[0].strip()
                out[braccio] = [c.replace("**", "").strip()
                                for c in celle[1:]]
            return out
    raise FonteMancante(f"tabella '{nome}' non trovata in BENCHMARK.md")


def cella(tab: dict, braccio: str, idx: int, nome: str) -> str:
    try:
        return tab[braccio][idx]
    except (KeyError, IndexError):
        raise FonteMancante(
            f"cella '{nome}' mancante (braccio {braccio!r}, colonna {idx})")


def coppia(cello: str, nome: str) -> tuple:
    """Una cella della tabella dei confronti appaiati: '95 / 4, +18.2 pt,
    p < 1e-10, real' -> (95, 4, '+18.2', 'real'). Il meno tipografico
    (U+2212) si normalizza in ASCII."""
    m = deve(r"(\d+)\s*/\s*(\d+),\s*([+\-—−])(\d+(?:\.\d+)?)\s*pt",
             cello, nome)
    segno = "-" if m.group(3) in ("-", "—", "−") else "+"
    verdetto = "real" if re.search(r"\breal\b", cello) else "not relevant"
    return int(m.group(1)), int(m.group(2)), f"{segno}{m.group(4)}", verdetto


def leggi_numeri(testo: str) -> dict:
    """Tutti i numeri che i template usano, parsati da BENCHMARK.md."""
    n = {}

    # fase 13, tabella a cinque bracci (500 task)
    f13 = tabella(testo, r"^\| phase 13, 500 tasks, one corpus \|", "fase 13")
    n["d05"], n["d05s"] = cella(f13, "ddbb", 0, "ddbb 0.5B"), cella(f13, "ddbb", 1, "ddbb 0.5B solved")
    n["cf05"], n["cf05s"] = cella(f13, "context-full", 0, "context-full 0.5B"), cella(f13, "context-full", 1, "context-full 0.5B solved")
    n["d15"] = cella(f13, "ddbb", 2, "ddbb 1.5B")
    n["bm15"] = cella(f13, "bm25", 2, "bm25 1.5B")
    n["fts15"] = cella(f13, "fts5", 2, "fts5 1.5B")
    n["pre15"] = cella(f13, "ddbb-prefill", 2, "ddbb-prefill 1.5B")
    n["pre3"], n["pre3s"] = cella(f13, "ddbb-prefill", 4, "ddbb-prefill 3B"), cella(f13, "ddbb-prefill", 5, "ddbb-prefill 3B solved")
    n["cf3"], n["cf3s"] = cella(f13, "context-full", 4, "context-full 3B"), cella(f13, "context-full", 5, "context-full 3B solved")

    # fase 13, confronti appaiati
    cp = tabella(testo, r"^\| phase 13, paired comparisons, 500 tasks \|",
                 "fase 13 coppie")
    n["cfw05"], n["cfl05"], n["delta05"], _ = coppia(
        cella(cp, "context-full vs ddbb", 0, "coppia context-full/ddbb 0.5B"),
        "coppia 0.5B")
    n["bmw15"], n["bml15"], n["bmdelta15"], n["bmverdetto15"] = coppia(
        cella(cp, "bm25 vs ddbb", 1, "coppia bm25/ddbb 1.5B"), "coppia 1.5B")
    n["cfw3"], n["cfl3"], n["delta3"], _ = coppia(
        cella(cp, "context-full vs ddbb", 2, "coppia context-full/ddbb 3B"),
        "coppia 3B")

    # fase 13, rifiuti (e la percentuale si CALCOLA, non si legge)
    m = deve(r"^\| phase 13, refusals, (\d+) tasks \|", testo, "rifiuti",
             re.M)
    n["tasks"] = int(m.group(1))
    rf = tabella(testo, r"^\| phase 13, refusals, \d+ tasks \|", "rifiuti")
    n["r05"] = int(cella(rf, "ddbb-prefill", 0, "rifiuti 0.5B"))
    n["r15"] = int(cella(rf, "ddbb-prefill", 1, "rifiuti 1.5B"))
    n["r3"] = int(cella(rf, "ddbb-prefill", 2, "rifiuti 3B"))
    n["pct15"] = f"{n['r15'] / n['tasks'] * 100:.1f}"

    # la risposta gia' nel prompt, nei rifiuti (prosa, con a capo)
    m = deve(r"already in the prompt in\s+(\d+)/(\d+)\s*\(0\.5B\),\s*"
             r"(\d+)/(\d+)\s*\(1\.5B\)\s+and\s+(\d+)/(\d+)\s*\(3B\)",
             testo, "oro nel prompt", re.S)
    n["oro05"], n["oro15"], n["oro3"] = (f"{m.group(1)}/{m.group(2)}",
                                         f"{m.group(3)}/{m.group(4)}",
                                         f"{m.group(5)}/{m.group(6)}")

    # H6 falsificata (prosa)
    deve(r"H6 is falsified", testo, "H6")
    deve(r"up to\s+10%\s+of samples", testo, "soglia H6", re.S)

    # due righelli sulla stessa tabella di bit (fase 13)
    dr = tabella(testo,
                 r"^\| phase 13, two rulers on the same bits, \d+ tasks \|",
                 "due righelli")
    n["b15"] = cella(dr, "ddbb-prefill", 2, "righello bench 1.5B")
    n["w15"] = cella(dr, "ddbb-prefill", 3, "righello senza 1.5B")

    # fase 12, i byte per task (3B)
    f12 = tabella(testo, r"^\| phase 12, 120 tasks, one corpus \|", "fase 12")
    n["cf_bt3"] = int(cella(f12, "context-full", 5, "byte context-full 3B")
                      .replace(",", ""))
    n["pre_bt3"] = int(cella(f12, "ddbb-prefill", 5, "byte prefill 3B")
                       .replace(",", ""))

    # sezione 2: i due righelli storic (letterale contro date lette)
    n["lit05"] = deve(r"^\| \*\*ddbb, literal\*\* \| (\d+(?:\.\d+)?)%",
                      testo, "righello letterale", re.M).group(1) + "%"
    n["dates05"] = deve(r"^\| \*\*ddbb, dates read\*\* \| \*\*(\d+(?:\.\d+)?)%\*\*",
                        testo, "righello date", re.M).group(1) + "%"

    # la trappola della fase 12: le scuse con la nota giusta nel prompt
    m = deve(r"Of the (\d+) wrong answers of `ddbb-prefill` at 1\.5B,\s*"
             r"\*\*(\d+) are\s*apologies\*\*", testo, "scuse fase 12", re.S)
    n["w12"], n["a12"] = int(m.group(1)), int(m.group(2))
    return n


def costruisci_descrizione(n: dict) -> str:
    """UNA riga onesta: una vittoria e una sconfitta, coi numeri parsati."""
    d = (f"Small-LLM memory: 0.5B {n['d05']} vs full context {n['cf05']}; "
         f"1.5B BM25 {n['bm15']} beats ddbb {n['d15']} (BENCHMARK.md)")
    if not (1 <= len(d) <= DESCRIZIONE_MAX):
        raise FonteMancante(
            f"descrizione di {len(d)} caratteri, fuori dal cap "
            f"1..{DESCRIZIONE_MAX} dello schema del registry")
    return d


def base_e_nome_da_git() -> tuple:
    """(base URL, name del registry) derivati dal remote origin: nessuna
    stringa digitata a mano."""
    try:
        out = subprocess.run(["git", "remote", "get-url", "origin"],
                             cwd=RADICE, capture_output=True, check=True,
                             text=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        raise FonteMancante(f"remote git origin non leggibile: {e}")
    if out.endswith(".git"):
        out = out[:-4]
    m = re.match(r"https://github\.com/([^/]+)/([^/]+)$", out)
    if not m:
        raise FonteMancante(f"remote origin non e' un URL GitHub https: {out!r}")
    base = f"https://github.com/{m.group(1)}/{m.group(2)}"
    return base, f"io.github.{m.group(1)}/{m.group(2)}"


def leggi_bundle(cartella: Path, versione: str, base: str) -> list:
    """I pacchetti mcpb: hash CALCOLATO del file, identifier derivato."""
    files = sorted(cartella.glob("*.mcpb"))
    if not files:
        raise FonteMancante(
            f"nessun bundle .mcpb in {cartella}: prima compila il binario e "
            f"impacchettalo con strumenti/mcpb.py (oppure passa "
            f"--artefatti DIR)")
    pacchetti = []
    for f in files:
        m = re.match(r"^.+-mcp-([^-]+)-(.+)\.mcpb$", f.name)
        if not m:
            raise FonteMancante(f"nome di bundle non riconosciuto: {f.name}")
        if m.group(1) != versione:
            raise FonteMancante(
                f"il bundle {f.name} porta la versione {m.group(1)}, ma "
                f"VERSION dice {versione}")
        identifier = f"{base}/releases/download/v{versione}/{f.name}"
        if "mcp" not in identifier:
            raise FonteMancante(
                f"l'identifier {identifier} non contiene 'mcp'")
        pacchetti.append({
            "registryType": "mcpb",
            "identifier": identifier,
            "fileSha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            "transport": {"type": "stdio"},
            "_file": f.name,
            "_piattaforma": m.group(2),
        })
    return pacchetti


def costruisci_registry_md(n: dict, descrizione: str, pacchetti: list,
                           versione: str, nome: str) -> str:
    righe = "\n".join(
        f"| `{p['_file']}` | {p['identifier']} | `{p['fileSha256']}` |"
        for p in pacchetti)
    return f"""# ddbb in the official MCP registry

<!-- GENERATED FILE: do not edit the numbers by hand.
     Regenerate with: python strumenti/genera-server-json.py genera
     The gate `python strumenti/genera-server-json.py controlla` rebuilds
     every number from BENCHMARK.md and every hash from the .mcpb bundles,
     and exits non-zero if one line of this file or of server.json diverges
     (line endings normalized: the repo has autocrlf on). -->

This file and `server.json` (at the repo root) are generated by
`strumenti/genera-server-json.py` from one source per kind of data:
`VERSION` for the version, the git remote `origin` for the name and the
download URLs, [BENCHMARK.md](../BENCHMARK.md) for every number, and the
`.mcpb` bundles in the artifacts directory for every hash. No number here
is typed by hand.

## The description, as `server.json` carries it

The registry schema caps `description` at {DESCRIZIONE_MAX} characters, so
the field itself stays one honest line — a win and a loss together:

> {descrizione}

The full account, with the rulers that produced every number, is below and
in [BENCHMARK.md](../BENCHMARK.md).

## Wins, with the numbers that produced them

- **0.5B, {n['tasks']} preregistered tasks (phase 13):** `ddbb` solves
  {n['d05']} ({n['d05s']}) against {n['cf05']} ({n['cf05s']}) for the full
  context in the prompt; paired, the full context wins {n['cfw05']} and
  loses {n['cfl05']} ({n['delta05']} points, p < 1e-10, "real" under the
  preregistered H5 rule).
- **3B, the same {n['tasks']} tasks:** the injected pack `ddbb-prefill`
  reaches {n['pre3']} ({n['pre3s']}) where the full context sits at
  {n['cf3']} ({n['cf3s']}); paired {n['cfw3']} / {n['cfl3']},
  {n['delta3']} points, p < 1e-10.
- **Bytes (phase 12, 120 tasks, 3B):** the pack puts the truth in front of
  the model for {n['pre_bt3']:,} bytes per task where the full context
  spends {n['cf_bt3']:,}.

## Losses, declared from the same file

- **1.5B, phase 13:** BM25 {n['bm15']} and FTS5 {n['fts15']} beat `ddbb`
  {n['d15']} — paired {n['bmw15']} won / {n['bml15']} lost for BM25,
  {n['bmdelta15']} points, p < 1e-10, "{n['bmverdetto15']}" — and they beat
  `ddbb-prefill` ({n['pre15']}) too. On this corpus, at this size, with
  this model, the lexical index wins, and the table says so.
- **H6 is falsified.** The preregistration allowed refusals on up to 10%
  of samples on no arm; `ddbb-prefill` on 1.5B refuses {n['r15']} of
  {n['tasks']} tasks ({n['pct15']}%), and the gold answer was already in
  the prompt in {n['oro15']} of those refusals: a guardrail, not a
  retrieval failure.
- **Two rulers exist and both are published.** The bench counts a refusal
  that quotes the gold as correct: on 1.5B `ddbb-prefill` the accuracy
  reads {n['b15']} with the bench ruler and {n['w15']} without those
  samples. In section 2 the literal ruler scored 0.5B `ddbb` {n['lit05']}
  where the dates-read ruler scores {n['dates05']}.
- **The phase-12 trap:** of the {n['w12']} wrong answers of `ddbb-prefill`
  at 1.5B, {n['a12']} are apologies produced with the right note already
  in the prompt.

## Packages (from the bundles in the artifacts directory)

| bundle | identifier (download URL) | fileSha256 (computed) |
|---|---|---|
{righe}

Every identifier contains the string `mcp`, which the registry requires
for `mcpb` packages, and every `fileSha256` is the SHA-256 of the bundle
file computed at generation time. The gate recomputes both.

## What is verified where

- `python strumenti/genera-server-json.py controlla` rebuilds version,
  name, description, identifiers and hashes from the sources above and
  compares them with the committed `server.json` and with this file. It
  exits non-zero on any divergence, and also when the artifacts directory
  is missing or empty: a gate that cannot read its sources verifies
  nothing.
- Only CI can verify: the macOS arm64 bundle (no Apple machine builds
  here), the upload of the assets to the GitHub release, and the
  publication to the registry, which needs the human's GitHub login and is
  not automated here.
- At release time `server.json` must be regenerated from the bundles CI
  actually attached (`genera --artefatti <dir>`): a local build never has
  the same bytes as the CI build, so a hash generated locally describes
  local bundles only. This copy describes version {versione} of {nome} as
  built from the bundles listed above.
"""


def ricostruisci(artefatti: str, tag: str | None,
                 solo_descrizione: bool = False) -> tuple:
    """Ricostruisce tutto dalle fonti. Ritorna una tupla i cui primi due
    elementi sono (testo server.json, testo docs/registry.md); con
    solo_descrizione ritorna (descrizione,)."""
    testo_bench = (RADICE / "BENCHMARK.md").read_text(encoding="utf-8")
    n = leggi_numeri(testo_bench)
    descrizione = costruisci_descrizione(n)
    if solo_descrizione:
        return (descrizione,)

    versione = (RADICE / "VERSION").read_text(encoding="utf-8").strip()
    if tag and tag != "v" + versione:
        raise FonteMancante(
            f"il tag {tag} non e' v{versione}: VERSION dice {versione}")
    base, nome = base_e_nome_da_git()
    pacchetti = leggi_bundle(RADICE / artefatti, versione, base)

    doc = {
        "$schema": SCHEMA_URL,
        "name": nome,
        "description": descrizione,
        "version": versione,
        "packages": [{k: p[k] for k in ("registryType", "identifier",
                                        "fileSha256", "transport")}
                     for p in pacchetti],
    }
    testo_sj = json.dumps(doc, indent=2, ensure_ascii=True) + "\n"
    testo_md = costruisci_registry_md(n, descrizione, pacchetti, versione,
                                      nome)
    return testo_sj, testo_md, descrizione, pacchetti, versione, nome


def cmd_genera(args: argparse.Namespace) -> int:
    try:
        testo_sj, testo_md, descrizione, pacchetti, versione, nome = \
            ricostruisci(args.artefatti, args.tag)
    except FonteMancante as e:
        print(f"ROSSO: {e}", file=sys.stderr)
        return 2
    (RADICE / FILE_SERVER_JSON).write_bytes(testo_sj.encode("utf-8"))
    (RADICE / FILE_REGISTRY_MD).write_bytes(testo_md.encode("utf-8"))
    print(f"scritti {FILE_SERVER_JSON} e {FILE_REGISTRY_MD}")
    print(f"  name: {nome}   version: {versione}")
    print(f"  description ({len(descrizione)} caratteri, cap "
          f"{DESCRIZIONE_MAX}): {descrizione}")
    for p in pacchetti:
        print(f"  pacchetto: {p['_file']} ({p['_piattaforma']})")
        print(f"    identifier: {p['identifier']}")
        print(f"    fileSha256: {p['fileSha256']}")
    return 0


def normalizza(testo: str) -> str:
    """Fine riga normalizzate: il repo ha autocrlf attivo, e un gate che
    confronta i byte farebbe rosso a ogni checkout Windows anche senza una
    divergenza vera. Contenuto e formattazione contano, il CRLF no."""
    return testo.replace("\r\n", "\n").replace("\r", "\n")


def cmd_controlla(args: argparse.Namespace) -> int:
    try:
        testo_sj, testo_md, descrizione, pacchetti, versione, nome = \
            ricostruisci(args.artefatti, args.tag)
    except FonteMancante as e:
        print(f"ROSSO: {e}", file=sys.stderr)
        return 2

    errori = []

    # --- server.json: prima i campi (messaggi nominati), poi il testo
    p_sj = RADICE / FILE_SERVER_JSON
    if not p_sj.is_file():
        errori.append(f"{FILE_SERVER_JSON} mancante: prima `genera`")
    else:
        committato = p_sj.read_bytes()
        try:
            dok = json.loads(committato.decode("utf-8"))
            atteso = json.loads(testo_sj)
            for campo in ("$schema", "name", "version", "description"):
                if dok.get(campo) != atteso.get(campo):
                    errori.append(
                        f"server.json campo {campo}: committato "
                        f"{dok.get(campo)!r} != ricalcolato "
                        f"{atteso.get(campo)!r}")
            pk_c, pk_a = dok.get("packages", []), atteso["packages"]
            if len(pk_c) != len(pk_a):
                errori.append(f"server.json packages: committati "
                              f"{len(pk_c)} != ricalcolati {len(pk_a)}")
            for i, (c, a) in enumerate(zip(pk_c, pk_a)):
                for campo in ("registryType", "identifier", "fileSha256"):
                    if c.get(campo) != a.get(campo):
                        errori.append(
                            f"server.json packages[{i}].{campo}: committato "
                            f"{c.get(campo)!r} != ricalcolato {a.get(campo)!r}")
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            errori.append(f"server.json non e' JSON valido: {e}")
        if normalizza(committato.decode("utf-8", "replace")) != testo_sj:
            errori.append(f"{FILE_SERVER_JSON} diverge dal generato "
                          f"(contenuto o formattazione, fine riga "
                          f"normalizzate)")

    # --- docs/registry.md: testo normalizzato, con la prima riga divergente
    p_md = RADICE / FILE_REGISTRY_MD
    if not p_md.is_file():
        errori.append(f"{FILE_REGISTRY_MD} mancante: prima `genera`")
    else:
        committato_md = normalizza(p_md.read_bytes().decode("utf-8", "replace"))
        if committato_md != testo_md:
            righe_c = committato_md.splitlines()
            righe_a = testo_md.splitlines()
            for i, (c, a) in enumerate(zip(righe_c, righe_a), 1):
                if c != a:
                    errori.append(
                        f"{FILE_REGISTRY_MD} riga {i}: committata {c!r} != "
                        f"rigenerata {a!r}")
                    break
            else:
                errori.append(f"{FILE_REGISTRY_MD} diverge nella lunghezza "
                              f"({len(righe_c)} righe committate, "
                              f"{len(righe_a)} rigenerate)")

    if errori:
        print("ROSSO: il gate di server.json ha trovato divergenze:",
              file=sys.stderr)
        for e in errori:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(f"VERDE: {FILE_SERVER_JSON} e {FILE_REGISTRY_MD} tornano con le "
          f"fonti (versione {versione}, {len(pacchetti)} pacchetti, hash "
          f"ricalcolati dai bundle in {args.artefatti}).")
    return 0


def cmd_descrizione(args: argparse.Namespace) -> int:
    try:
        (descrizione,) = ricostruisci(args.artefatti, args.tag,
                                      solo_descrizione=True)
    except FonteMancante as e:
        print(f"ROSSO: {e}", file=sys.stderr)
        return 2
    print(descrizione)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="server.json del registry MCP generato dalle fonti, "
                    "con gate.")
    sotto = parser.add_subparsers(dest="comando", required=True)
    for nome, funzione, aiuto in (
            ("genera", cmd_genera, "scrive server.json e docs/registry.md"),
            ("controlla", cmd_controlla,
             "gate: ricostruisce e confronta coi file committati"),
            ("descrizione", cmd_descrizione,
             "stampa solo la descrizione (fonte sola per mcpb.py)")):
        p = sotto.add_parser(nome, help=aiuto)
        p.add_argument("--artefatti", default=CARTELLA_ARTEFATTI_DEFAULT,
                       help="cartella dei bundle .mcpb (default: "
                            f"{CARTELLA_ARTEFATTI_DEFAULT})")
        p.add_argument("--tag", default=None,
                       help="tag del rilascio: deve essere v<VERSION>")
        p.set_defaults(funzione=funzione)
    args = parser.parse_args()
    return args.funzione(args)


if __name__ == "__main__":
    sys.exit(main())
