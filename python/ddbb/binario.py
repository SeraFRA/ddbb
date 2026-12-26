"""ddbb.binario -- where the executable is, and what to do when it is not there.

Three doors, in declared order:
  1. DDBB_BIN (an environment variable): whoever sets it knows what they do;
  2. the PATH (mcp_server / mcp_server.exe): whoever installed it system-wide;
  3. the cache of this package, where `download` puts the binary of the
     release, with the SHA256 check of the release's own SHA256SUMS.

No binary is packaged inside the wheel: a blob inside a .whl is a blob nobody
recompiles. The declared defect: without a network and without DDBB_BIN,
`download` fails -- and it says so, with the exact address.
"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import sys
import urllib.request
from pathlib import Path

VERSIONE = "0.4.1"

BASE_RILASCI = ("https://github.com/SeraFRA/ddbb/releases/download/"
                "v{versione}/{nome}")


class ErroreBinario(RuntimeError):
    """The binary is not there, or it is not what it claims to be."""


def _sistema() -> tuple[str, str]:
    """(system, architecture) with the names our attachments use."""
    s = platform.system().lower()
    if s.startswith("win"):
        return "windows", "x86_64"
    if s == "linux":
        m = platform.machine().lower()
        return "linux", ("x86_64" if m in ("x86_64", "amd64") else m)
    if s == "darwin":
        return "macos", platform.machine().lower()
    return s, platform.machine().lower()


#: the platforms the release covers, with the spelling of the attachments.
#: The key is the normalised platform.machine(); the value is the name the
#: `rilascio` job (GitHub Actions, macos-latest included) really attaches.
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
        # the Apple Silicon binary: until yesterday it was missing, and the
        # README said so
        return f"mcp_server-{versione}-macos-arm64"
    raise ErroreBinario(
        f"no prebuilt binary for '{sistema}-{macchina}': the releases cover "
        "windows-x86_64, linux-x86_64 and macos-arm64. From here you compile "
        "from the sources: make mcp_server (one line, no dependency beyond "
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
    """The path of the executable, or ErroreBinario with the way out."""
    da_env = os.environ.get("DDBB_BIN")
    if da_env:
        if not Path(da_env).is_file():
            raise ErroreBinario(
                f"DDBB_BIN points to '{da_env}', which does not exist: fix "
                "the variable or unset it to let the package search")
        # ABSOLUTE, always: the client launches this path as a child process,
        # and a relative path is a promise about the CURRENT directory — which
        # the child is free to change. Seen for real: `DDBB_BIN=./mcp_server`
        # with the bench started from `python/` answered "does not exist",
        # which reads like a missing binary and is only a relative path.
        return os.path.abspath(da_env)
    nel_path = shutil.which("mcp_server")
    if nel_path:
        return nel_path
    # The cache counts on EVERY platform that has an attachment, macOS
    # included: earlier the name was asked for only on windows/linux, and on
    # macOS the cache was never consulted (whoever had just run `download` was
    # told the binary was not there). On a platform without an attachment
    # `nome_allegato` raises the error that explains how to compile: here it
    # becomes a `None` and we end in the generic message, which lists all
    # three ways.
    try:
        nome = nome_allegato(versione)
    except ErroreBinario:
        nome = None
    if nome:
        candidato = _cache() / nome
        if candidato.is_file():
            return str(candidato)
    raise ErroreBinario(
        "engine binary not found. Three ways, in order of annoyance: "
        "(a) DDBB_BIN=/path/to/mcp_server; (b) put it in the PATH; "
        "(c) `python -m ddbb download` fetches the attachment of release "
        f"v{versione}; (d) or `make mcp_server` in the repo (one line, "
        "gcc, zero dependencies)")


def _testo(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as r:      # noqa: S310
        return r.read().decode("utf-8", "replace")


def scarica(versione: str = VERSIONE, forza: bool = False) -> str:
    """Downloads the right attachment and verifies its fingerprint.

    The verification is not an ornament: `SHA256SUMS-<version>.txt` is
    downloaded from the same release, the line of our file is looked up, and
    the two are compared. If the file is not listed, nothing is installed.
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
            f"cannot read {url_somme} ({e}). Does release v{versione} "
            "exist? If you are working in the repo, `make mcp_server` is "
            "simpler than this function") from e
    atteso = None
    for riga in righe:
        pezzi = riga.split()
        if len(pezzi) != 2:
            continue
        # sha256sum marks the files as binary with a '*' before the name
        # (`*mcp_server-...`): without stripping it the comparison never
        # finds the file, and the release looks broken when it is not
        candidato = Path(pezzi[1].lstrip("*")).name
        if candidato == nome:
            atteso = pezzi[0]
            break
    if not atteso:
        raise ErroreBinario(
            f"'{nome}' is not listed in SHA256SUMS-{versione}.txt: I do not "
            "download a file whose fingerprint I do not know")

    url = BASE_RILASCI.format(versione=versione, nome=nome)
    temporaneo = destinazione.with_suffix(destinazione.suffix + ".parte")
    try:
        with urllib.request.urlopen(url, timeout=300) as r:  # noqa: S310
            dati = r.read()
    except Exception as e:                                  # noqa: BLE001
        raise ErroreBinario(f"download failed from {url}: {e}") from e
    impronta = hashlib.sha256(dati).hexdigest()
    if impronta != atteso:
        raise ErroreBinario(
            f"the fingerprint does not match for '{nome}': expected {atteso}"
            f", got {impronta}. I install nothing")
    temporaneo.write_bytes(dati)
    if os.name != "nt":
        temporaneo.chmod(0o755)
    temporaneo.replace(destinazione)
    return str(destinazione)


def percorso_eseguibile(versione: str = VERSIONE) -> str:
    """Convenience for the CLI: find it, and if it is missing, download it."""
    try:
        return trova_binario(versione)
    except ErroreBinario:
        if os.environ.get("DDBB_NO_DOWNLOAD"):
            raise
        return scarica(versione)


if __name__ == "__main__":                        # pragma: no cover
    print(percorso_eseguibile())
    sys.exit(0)
