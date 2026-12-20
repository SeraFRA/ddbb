# -*- coding: utf-8 -*-
"""mcpb.py — il bundle MCPB di un binario gia' compilato, con il suo gate.

PERCHE' ESISTE
  Il registry MCP ufficiale prende un server C a zero dipendenze come
  pacchetto `mcpb`: uno zip con `manifest.json` + il binario, allegato a una
  release GitHub il cui URL contiene la stringa "mcp", con `fileSha256`
  obbligatorio in server.json. Questo script produce quel bundle DA DATI
  VERI — nome, versione letta da VERSION, descrizione passata da chi chiama
  (nel workflow di rilascio e' generata da BENCHMARK.md da
  `genera-server-json.py descrizione`, non digitata) e comando di avvio del
  server stdio derivato dal nome reale del binario — e sa VERIFICARLO
  (`verifica`): zip illeggibile, manifest senza i campi richiesti, comando
  che punta a una voce assente, nome di file senza "mcp", versione del nome
  in disaccordo col manifest: ognuna e' un'uscita != 0 col difetto nominato.

DUE REGOLE DEL REPO QUI DENTRO
  - lo zip e' DETERMINISTICO (timestamp fissi, voci ordinate, modi fissi):
    a parita' di input l'hash del bundle non cambia, cosi' il gate di
    server.json non impazzisce a ogni ricostruzione;
  - nessun campo e' inventato: `manifest_version` e `server.type` vengono
    dalla specifica MCPB ufficiale (MANIFEST.md, manifest 0.3: per un
    binario nativo il type e' "binary" e il comando stdio vive in
    `mcp_config`), la versione da VERSION, il comando dal file vero.

Uso:
  python strumenti/mcpb.py pack --binario PATH --sistema S --arch A
      [--versione V] [--nome ddbb] [--nome-binario mcp_server]
      --descrizione TESTO [--out DIR]        (out di default: dist/mcpb)
  python strumenti/mcpb.py verifica FILE.mcpb [FILE.mcpb ...]

Esiti: 0 tutto verde; 1 il gate rifiuta un artefatto non conforme (difetto
nominato); 2 uso o ambiente sbagliato (argomenti mancanti, binario assente).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent

#: versione della specifica del manifest MCPB ufficiale (MANIFEST.md del
#: repo modelcontextprotocol/mcpb): per un binario nativo `server.type` e'
#: "binary" e il comando di avvio stdio sta in `server.mcp_config`.
MANIFEST_VERSION = "0.3"

#: cap applicato qui alla descrizione del manifest: allineato, per scelta
#: conservativa dichiarata, al cap di 100 caratteri che lo schema server.json
#: del registry impone al campo `description` (non e' un requisito MCPB
#: verificato: la specifica del manifest va riverificata in fase 4).
DESCRIZIONE_MAX = 100

#: timestamp fisso dello zip deterministico (epoca DOS, il minimo che zip
#: ammette): due ricostruzioni dello stesso input danno lo stesso hash.
DATA_FISSA = (1980, 1, 1, 0, 0, 0)


def sha256_del_file(percorso: Path) -> str:
    return hashlib.sha256(percorso.read_bytes()).hexdigest()


def versione_da_version() -> str:
    return (RADICE / "VERSION").read_text(encoding="utf-8").strip()


def costruisci_manifest(nome: str, versione: str, descrizione: str,
                        comando: str) -> dict:
    """Il manifest compilato da dati veri: niente segnaposto, niente campi
    inventati. `comando` e' la via del binario DENTRO lo zip."""
    return {
        "manifest_version": MANIFEST_VERSION,
        "name": nome,
        "version": versione,
        "description": descrizione,
        "server": {
            "type": "binary",
            "entry_point": comando,
            "mcp_config": {"command": comando, "args": []},
        },
    }


def scrivi_zip_deterministico(percorso: Path, voci: list) -> None:
    """voci: lista di (nome_nello_zip, contenuto bytes, modo ottale)."""
    with zipfile.ZipFile(percorso, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=9) as z:
        for nome, dati, modo in sorted(voci, key=lambda v: v[0]):
            info = zipfile.ZipInfo(nome, date_time=DATA_FISSA)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (modo & 0xFFFF) << 16
            z.writestr(info, dati)


def cmd_pack(args: argparse.Namespace) -> int:
    binario = Path(args.binario)
    if not binario.is_file():
        print(f"ROSSO: binario non trovato: {binario}", file=sys.stderr)
        return 2
    versione = args.versione or versione_da_version()
    descrizione = args.descrizione
    if not (1 <= len(descrizione) <= DESCRIZIONE_MAX):
        print(f"ROSSO: descrizione di {len(descrizione)} caratteri, fuori "
              f"dal cap {DESCRIZIONE_MAX} (1..{DESCRIZIONE_MAX})",
              file=sys.stderr)
        return 1

    # il nome dentro lo zip e' quello del rilascio, derivato dal file vero:
    # l'estensione (.exe su Windows, nulla altrove) la porta il binario.
    # Path.suffix NON basta: in un nome senza estensione i punti della
    # versione (mcp_server-0.3.0-linux-x86_64) gli fanno credere che
    # l'estensione sia ".0-linux-x86_64", e la voce dello zip veniva
    # raddoppiata — visto rosso in pack prima del fix, con entry
    # "server/mcp_server-0.3.0-linux-x86_64.0-linux-x86_64"; il workflow di
    # rilascio battezza i binari col nome versionato, quindi il difetto
    # sarebbe entrato negli asset linux/macos del prossimo tag. L'unica
    # estensione che i binari di questo progetto portano e' .exe.
    estensione = ".exe" if binario.name.lower().endswith(".exe") else ""
    interno = (f"{args.nome_binario}-{versione}-{args.sistema}-"
               f"{args.arch}{estensione}")
    comando = f"server/{interno}"
    manifest = costruisci_manifest(args.nome, versione, descrizione, comando)
    testo_manifest = (json.dumps(manifest, indent=2, ensure_ascii=True)
                      + "\n").encode("utf-8")

    nome_file = f"{args.nome}-mcp-{versione}-{args.sistema}-{args.arch}.mcpb"
    if "mcp" not in nome_file:
        # gate: il registry richiede la stringa "mcp" nell'URL dell'asset
        print(f"ROSSO: il nome {nome_file} non contiene 'mcp'", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    percorso = out_dir / nome_file
    scrivi_zip_deterministico(percorso, [
        ("manifest.json", testo_manifest, 0o644),
        (comando, binario.read_bytes(), 0o755),
    ])
    print(f"bundle: {percorso}")
    print(f"  voci: manifest.json, {comando}")
    print(f"  byte: {percorso.stat().st_size}")
    print(f"  sha256: {sha256_del_file(percorso)}")
    return 0


def verifica_un_file(percorso: Path) -> list:
    """Ritorna la lista dei difetti trovati (vuota = verde)."""
    errori = []
    nome = percorso.name
    if not nome.endswith(".mcpb"):
        errori.append("il nome non finisce in .mcpb")
    if "mcp" not in nome:
        errori.append("il nome non contiene la stringa 'mcp' "
                      "(il registry la richiede nell'URL dell'asset)")
    if not percorso.is_file():
        return errori + ["file assente"]
    if not zipfile.is_zipfile(percorso):
        return errori + ["non e' uno zip leggibile"]

    with zipfile.ZipFile(percorso) as z:
        nomi = z.namelist()
        if "manifest.json" not in nomi:
            errori.append("manifest.json assente nello zip")
            manifest = None
        else:
            try:
                manifest = json.loads(z.read("manifest.json").decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                errori.append(f"manifest.json non e' JSON valido: {e}")
                manifest = None
        binari = [n for n in nomi if n != "manifest.json"]
        if len(binari) != 1:
            errori.append(f"atteso esattamente 1 binario nello zip, "
                          f"trovati {len(binari)}: {binari}")

    if manifest is not None:
        for campo in ("manifest_version", "name", "version", "description",
                      "server"):
            if campo not in manifest:
                errori.append(f"manifest senza il campo '{campo}'")
        desc = manifest.get("description", "")
        if not (1 <= len(desc) <= DESCRIZIONE_MAX):
            errori.append(f"description di {len(desc)} caratteri, fuori dal "
                          f"cap 1..{DESCRIZIONE_MAX}")
        server = manifest.get("server", {})
        for campo in ("type", "entry_point", "mcp_config"):
            if campo not in server:
                errori.append(f"server senza il campo '{campo}'")
        comando = server.get("mcp_config", {}).get("command", "")
        entry = server.get("entry_point", "")
        if entry and entry not in nomi:
            errori.append(f"entry_point '{entry}' non e' una voce dello zip")
        if comando and comando not in nomi:
            errori.append(f"mcp_config.command '{comando}' non e' una voce "
                          f"dello zip")
        m = re.search(r"-mcp-([^-]+)-", nome)
        if m and manifest.get("version") and m.group(1) != manifest["version"]:
            errori.append(f"la versione nel nome del file ({m.group(1)}) "
                          f"non coincide col manifest "
                          f"({manifest['version']})")
    return errori


def cmd_verifica(args: argparse.Namespace) -> int:
    rossi = 0
    for nome in args.file:
        percorso = Path(nome)
        errori = verifica_un_file(percorso)
        if errori:
            rossi += 1
            print(f"ROSSO {percorso}:")
            for e in errori:
                print(f"  - {e}")
        else:
            print(f"OK {percorso} ({percorso.stat().st_size} byte, "
                  f"sha256 {sha256_del_file(percorso)})")
    if rossi:
        print(f"\n{rossi} bundle non conformi", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Bundle MCPB di un binario compilato, con gate.")
    sotto = parser.add_subparsers(dest="comando", required=True)

    p_pack = sotto.add_parser("pack", help="produce il bundle .mcpb")
    p_pack.add_argument("--binario", required=True)
    p_pack.add_argument("--sistema", required=True)
    p_pack.add_argument("--arch", required=True)
    p_pack.add_argument("--versione", default=None,
                        help="default: il contenuto di VERSION")
    p_pack.add_argument("--nome", default="ddbb")
    p_pack.add_argument("--nome-binario", default="mcp_server")
    p_pack.add_argument("--descrizione", required=True)
    p_pack.add_argument("--out", default=str(RADICE / "dist" / "mcpb"))
    p_pack.set_defaults(funzione=cmd_pack)

    p_ver = sotto.add_parser("verifica", help="gate su bundle gia' fatti")
    p_ver.add_argument("file", nargs="+")
    p_ver.set_defaults(funzione=cmd_verifica)

    args = parser.parse_args()
    return args.funzione(args)


if __name__ == "__main__":
    sys.exit(main())
