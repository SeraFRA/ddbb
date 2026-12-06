"""ddbb.binario — dove sta l'eseguibile, e cosa fare se non c'e'.

Tre porte, in ordine dichiarato:
  1. DDBB_BIN (una variabile d'ambiente): chi la mette sa quel che fa;
  2. il PATH (mcp_server / mcp_server.exe): chi l'ha installato di sistema;
  3. la cache di questo pacchetto, dove `scarica` mette il binario del
     rilascio, col controllo SHA256 dei SHA256SUMS del rilascio stesso.

Nessun binario e' impacchettato dentro la ruota: un blob dentro un .whl
e' un blob che nessuno ricompila. Il difetto dichiarato: senza rete e
senza DDBB_BIN, `scarica` fallisce — e lo dice, con l'indirizzo esatto.
"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import sys
import urllib.request
from pathlib import Path

VERSIONE = "0.1.1"

BASE_RILASCI = ("https://github.com/SeraFRA/ddbb/releases/download/"
                "v{versione}/{nome}")


class ErroreBinario(RuntimeError):
    """Il binario non c'e', o non e' quello che dice di essere."""


def _sistema() -> tuple[str, str]:
    """(sistema, architettura) coi nomi che usano i nostri allegati."""
    s = platform.system().lower()
    if s.startswith("win"):
        return "windows", "x86_64"
    if s == "linux":
        m = platform.machine().lower()
        return "linux", ("x86_64" if m in ("x86_64", "amd64") else m)
    if s == "darwin":
        return "macos", platform.machine().lower()
    return s, platform.machine().lower()


#: le piattaforme che il rilascio copre, con la grafia degli allegati.
#: La chiave e' platform.machine() normalizzata; il valore e' il nome che il
#: job `rilascio` (GitHub Actions, anche macos-latest) allega davvero.
ARCHI = {"x86_64": "x86_64", "amd64": "x86_64", "arm64": "arm64",
         "aarch64": "arm64"}

def nome_allegato(versione: str = VERSIONE) -> str:
    sistema, macchina = _sistema()
    arch = ARCHI.get(macchina.lower())
    if sistema == "windows" and arch == "x86_64":
        return f"mcp_server-{versione}-windows-x86_64.exe"
    if sistema == "linux" and arch == "x86_64":
        return f"mcp_server-{versione}-linux-x86_64"
    if sistema == "macos" and arch == "arm64":
        # il binario Apple Silicon: fino a ieri mancava, e il README lo diceva
        return f"mcp_server-{versione}-macos-arm64"
    raise ErroreBinario(
        f"nessun binario precompilato per '{sistema}-{macchina}': i rilasci "
        "coprono windows-x86_64, linux-x86_64 e macos-arm64. Da qui si compila "
        "dai sorgenti: make mcp_server (una riga, nessuna dipendenza oltre "
        "gcc/clang)")


def _cache() -> Path:
    if os.environ.get("DDBB_CACHE"):
        return Path(os.environ["DDBB_CACHE"])
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" /
                                                  "Local")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")
    return Path(base) / "ddbb" / "bin"


def trova_binario(versione: str = VERSIONE) -> str:
    """Il percorso dell'eseguibile, o ErroreBinario con la via d'uscita."""
    da_env = os.environ.get("DDBB_BIN")
    if da_env:
        if not Path(da_env).is_file():
            raise ErroreBinario(
                f"DDBB_BIN punta a '{da_env}', che non esiste: correggi la "
                "variabile o toglila per lasciar cercare il pacchetto")
        return da_env
    nel_path = shutil.which("mcp_server")
    if nel_path:
        return nel_path
    # La cache vale su OGNI piattaforma che ha un allegato, macOS compreso:
    # prima si chiedeva il nome solo su windows/linux, e su macOS la cache
    # non veniva mai consultata (chi aveva appena fatto `scarica` sentiva
    # dire che il binario non c'era). Su una piattaforma senza allegato
    # `nome_allegato` alza l'errore che spiega come compilare: qui diventa
    # un `None` e si finisce nel messaggio generico, che le tre vie le
    # elenca tutte.
    try:
        nome = nome_allegato(versione)
    except ErroreBinario:
        nome = None
    if nome:
        candidato = _cache() / nome
        if candidato.is_file():
            return str(candidato)
    raise ErroreBinario(
        "binario del motore non trovato. Tre vie, in ordine di noia: "
        "(a) DDBB_BIN=/percorso/mcp_server; (b) mettilo nel PATH; "
        "(c) `python -m ddbb scarica` prende l'allegato del rilascio "
        f"v{versione}; (d) oppure `make mcp_server` nel repo (una riga, "
        "gcc, zero dipendenze)")


def _testo(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as r:      # noqa: S310
        return r.read().decode("utf-8", "replace")


def scarica(versione: str = VERSIONE, forza: bool = False) -> str:
    """Scarica l'allegato giusto e ne verifica l'impronta. Ritorna il path.

    La verifica non e' un ornamento: si scarica `SHA256SUMS-<versione>.txt`
    dallo stesso rilascio, si cerca la riga del nostro file, e si confronta.
    Se il file non e' elencato, non si installa niente.
    """
    nome = nome_allegato(versione)
    destinazione = _cache() / nome
    if destinazione.is_file() and not forza:
        return str(destinazione)
    destinazione.parent.mkdir(parents=True, exist_ok=True)

    url_somme = BASE_RILASCI.format(versione=versione,
                                    nome=f"SHA256SUMS-{versione}.txt")
    try:
        righe = _testo(url_somme).splitlines()
    except Exception as e:                                  # noqa: BLE001
        raise ErroreBinario(
            f"non riesco a leggere {url_somme} ({e}). Il rilascio v{versione}"
            " esiste? Se stai lavorando nel repo, `make mcp_server` e' piu' "
            "semplice di questa funzione") from e
    atteso = None
    for riga in righe:
        pezzi = riga.split()
        if len(pezzi) != 2:
            continue
        # sha256sum marca i file in modo binario con un '*' davanti al
        # nome (`*mcp_server-...`): senza toglierlo il confronto non
        # trova mai il file, e la release sembra rotta quando non lo e'
        candidato = Path(pezzi[1].lstrip("*")).name
        if candidato == nome:
            atteso = pezzi[0]
            break
    if not atteso:
        raise ErroreBinario(
            f"'{nome}' non e' elencato in SHA256SUMS-{versione}.txt: non "
            "scarico un file di cui non conosco l'impronta")

    url = BASE_RILASCI.format(versione=versione, nome=nome)
    temporaneo = destinazione.with_suffix(destinazione.suffix + ".parte")
    try:
        with urllib.request.urlopen(url, timeout=300) as r:  # noqa: S310
            dati = r.read()
    except Exception as e:                                  # noqa: BLE001
        raise ErroreBinario(f"download fallito da {url}: {e}") from e
    impronta = hashlib.sha256(dati).hexdigest()
    if impronta != atteso:
        raise ErroreBinario(
            f"l'impronta non torna per '{nome}': attesa {atteso}, ottenuta "
            f"{impronta}. Non installo niente")
    temporaneo.write_bytes(dati)
    if os.name != "nt":
        temporaneo.chmod(0o755)
    temporaneo.replace(destinazione)
    return str(destinazione)


def percorso_eseguibile(versione: str = VERSIONE) -> str:
    """Comodita' per la CLI: trova, e se non c'e' prova a scaricare."""
    try:
        return trova_binario(versione)
    except ErroreBinario:
        if os.environ.get("DDBB_NO_DOWNLOAD"):
            raise
        return scarica(versione)


if __name__ == "__main__":                        # pragma: no cover
    print(percorso_eseguibile())
    sys.exit(0)
