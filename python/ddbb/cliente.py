"""ddbb.cliente -- the bridge to the server, one JSON object per line.

The wire is the one of `mcp_stdio.c`: JSON-RPC 2.0, one request per line on
stdin, one response per line on stdout, and EVERYTHING else (the engine's
thoughts) on stderr. Nothing of the protocol is reimplemented here: we send,
we read, we return.

Honesty as an API, on this side too:
  * if the server declares a tool error (`isError`), an `ErroreTool` is
    raised with the server's own message inside -- an error that teaches is
    not flattened to "500";
  * if the server closes, we say with which code and with the last stderr
    line, not with an empty traceback;
  * `chiudi()` is idempotent, and the `with` always calls it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any

from . import filo
from .binario import percorso_eseguibile

#: the three wire modes [S7], canonical spelling. The Italian names of the
#: previous releases stay accepted HERE, as input aliases of the client: the
#: environment of the server knows only the canonical ones
#: (MOTORE_MCP_MODO=deterministic|trained|small), and an unknown value would
#: quietly fall back to deterministic -- which is exactly the silent lie this
#: table prevents.
MODI = {"deterministic": "deterministic", "trained": "trained",
        "small": "small",
        "deterministico": "deterministic", "addestrata": "trained"}

#: The 0.1 names, on INPUT: verbs and arguments, one table each. The wire
#: announces the English ones, and the client translates before it speaks --
#: in both directions it matters. The verb, because the catalog is indexed by
#: the canonical name (`schemi()[verbo]` would miss, and every argument would
#: fall back to the honest guess); the arguments, because their TYPE comes
#: from the catalog too, and `value=0123456789` without the schema comes back
#: the number 123456789, which the server refuses. An alias is the same verb
#: with another name, not a second path through the product.
VERBI = {"cerca": "search", "chiedi": "ask", "sbircia": "peek",
         "tutto_di": "describe", "intervallo": "range", "presente": "exists",
         "del": "delete", "avanza": "advance", "salva": "save",
         "metriche": "metrics", "come_vive": "encoding",
         "dimentica": "forget", "giudica": "judge", "apri": "open",
         "ricorda": "remember"}

ARGOMENTI = {"chiave": "key", "chiavi": "keys", "valore": "value",
             "valore_max": "value_max", "con_valori": "with_values",
             "da": "from", "a": "to", "adesso": "now", "traccia": "trace",
             "risolvi": "resolve", "utile": "useful", "modo": "mode",
             "nome": "name"}


def modo_canonico(modo: str) -> str:
    """The mode the server knows, or a ValueError that names the three."""
    canonico = MODI.get(modo)
    if canonico is None:
        raise ValueError(
            f"mode '{modo}' does not exist: deterministic | trained "
            "| small (the three modes of [S7])")
    return canonico


def verbo_canonico(nome: str) -> str:
    """The name the wire announces, from either spelling."""
    return VERBI.get(nome, nome)


def argomento_canonico(nome: str) -> str:
    """The name the schema declares, from either spelling."""
    return ARGOMENTI.get(nome, nome)


class ErroreTool(RuntimeError):
    """The server answered `isError`: its message is the explanation."""

    def __init__(self, verbo: str, messaggio: str):
        super().__init__(f"{verbo}: {messaggio}")
        self.verbo = verbo
        self.messaggio = messaggio


class Cliente:
    """A synchronous client. One process, one db, one conversation.

    Declared parameters:
      binario  path of the executable (default: it is found/downloaded);
      db       PDB1 file to open (None = engine in RAM);
      tick     initial tick of the engine clock (default 0) [I8];
      modo     "deterministic" | "trained" | "small" (None = let the
               environment decide: the server is the one that reads
               MOTORE_MCP_MODO).
    """

    def __init__(self, binario: str | None = None, db: str | None = None,
                 tick: int | None = None, modo: str | None = None,
                 env: dict[str, str] | None = None):
        eseguibile = binario or percorso_eseguibile()
        argomenti = [eseguibile]
        if db:
            argomenti.append(db)
            if tick is not None:
                argomenti.append(str(tick))
        ambiente = dict(os.environ if env is None else env)
        if modo:
            ambiente["MOTORE_MCP_MODO"] = modo_canonico(modo)
        self._proc = subprocess.Popen(
            argomenti,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=ambiente,
        )
        self._id = 0
        self.modello: dict[str, Any] = {}
        self._benvenuto = self.chiama("initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "ddbb-python", "version": "0.4.1"},
        })

    # ------------------------------------------------------- the wire
    def chiama(self, metodo: str, params: dict[str, Any] | None = None):
        """One JSON-RPC request. Returns the `result` field."""
        self._id += 1
        richiesta: dict[str, Any] = {"jsonrpc": "2.0", "id": self._id,
                                     "method": metodo}
        if params is not None:
            richiesta["params"] = params
        riga = json.dumps(richiesta, ensure_ascii=False)
        assert self._proc.stdin and self._proc.stdout
        try:
            self._proc.stdin.write(riga + "\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            raise RuntimeError(
                f"the server no longer reads (method {metodo}): {e}. "
                f"stderr: {self._coda_stderr()}") from e
        risposta = self._proc.stdout.readline()
        if not risposta:
            # the server is dead: we wait for it to REALLY exit, otherwise
            # _coda_stderr finds it still alive and returns "(empty)" -- and
            # the message that matters (for example [I11], "already owned")
            # lives exactly on that stderr
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            raise RuntimeError(
                f"the server closed without answering (method {metodo}, "
                f"code {self._proc.poll()}). stderr: {self._coda_stderr()}")
        dato = json.loads(risposta)
        if filo.K_ERROR in dato:
            err = dato[filo.K_ERROR]
            raise ErroreTool(metodo, f"[{err.get(filo.K_CODE)}] "
                                     f"{err.get('message')}")
        return dato.get("result")

    # ------------------------------------------------------ the verbs
    def tool(self, nome: str, **argomenti: Any):
        """Calls a catalog verb and returns the DECODED payload.

        The layer answers with the payload inside `content[0].text` [M2]:
        here it is reopened once, and if the server declared `isError` an
        `ErroreTool` is raised with its message.

        The 0.1 spelling of the verb and of the arguments is translated here,
        once: whoever writes `cerca` or `chiave=` reaches the same verb, on
        the canonical path, and the server sees only one name.
        """
        nome = verbo_canonico(nome)
        argomenti = {argomento_canonico(k): v for k, v in argomenti.items()}
        risultato = self.chiama("tools/call", {"name": nome,
                                              "arguments": argomenti})
        testi = [c.get("text", "") for c in (risultato or {}).get("content",
                                                                 [])]
        testo = "".join(testi)
        try:
            payload = json.loads(testo)
        except json.JSONDecodeError:
            payload = testo
        if (risultato or {}).get("isError"):
            messaggio = payload.get(filo.K_ERROR) \
                if isinstance(payload, dict) else str(payload)
            raise ErroreTool(nome, messaggio or testo or "error with no text")
        return payload

    def schemi(self) -> dict[str, dict[str, Any]]:
        """The catalog with the types: `tools/list` -> {verb: inputSchema}.

        It serves whoever converts hand-written arguments (the command line
        and the repl): the types are declared by the server, not by the
        client.
        """
        risultato = self.chiama("tools/list")
        fuori: dict[str, dict[str, Any]] = {}
        for t in (risultato or {}).get("tools", []):
            nome = t.get("name")
            if nome:
                fuori[nome] = t.get("inputSchema") or {}
        return fuori

    def catalogo(self) -> list[str]:
        """The verbs served in THIS mode (tools/list never lies)."""
        risultato = self.chiama("tools/list")
        return [t["name"] for t in (risultato or {}).get("tools", [])]

    # ------------------------------------------------------- the life
    @property
    def versione(self) -> str:
        """The version the SERVER declared in its greeting.

        The doctor compares it with the client's one: two different versions
        on the same wire explain a missing verb better than any guess.
        """
        info = (self._benvenuto or {}).get("serverInfo", {})
        return str(info.get("version", "?"))

    @property
    def modo(self) -> str:
        """The mode the server declared in its greeting [S7]."""
        info = (self._benvenuto or {}).get("serverInfo", {})
        return info.get(filo.K_MODE, "deterministic")

    def _coda_stderr(self, righe: int = 5) -> str:
        """The last stderr lines, if the process is already dead.

        stderr is not read while the server lives: nobody consumes it, and a
        full buffer would block the child. It is read only at the end.
        """
        if self._proc.poll() is None or not self._proc.stderr:
            return "(empty)"
        testo = self._proc.stderr.read() or ""
        return " | ".join(testo.strip().splitlines()[-righe:]) or "(empty)"

    def chiudi(self) -> None:
        if self._proc.poll() is None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
            except OSError:
                pass
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.terminate()
                self._proc.wait(timeout=5)
        for flusso in (self._proc.stdout, self._proc.stderr):
            if flusso:
                flusso.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.chiudi()
        return False

    def __del__(self):                            # pragma: no cover
        try:
            self.chiudi()
        except Exception:                         # noqa: BLE001
            pass


def valore_di_testo(testo: str):
    """The value of a hand-written argument: true/false, integer, string.

    One source for the command line and for the repl: two parsers diverged
    at the first `k=0`, and the package gate would see it late.
    """
    if testo == "true":
        return True
    if testo == "false":
        return False
    try:
        return int(testo)
    except ValueError:
        return testo


def argomenti_tipizzati(pezzi: list[str],
                        schema: dict[str, Any] | None) -> dict[str, Any]:
    """The arguments with the type the CATALOG declares, not with a guess.

    The defect it cures, seen at the first repl round: `value=0123456789`
    became the number 123456789, and the server refused it ("value must be a
    string") because of the CLIENT. The catalog of `tools/list` declares the
    types, so they are read from there [M8]: a string stays a string, an
    integer becomes an integer, a boolean becomes a boolean, an array tries
    JSON. Without a schema (the service verbs are not in tools/list) we fall
    back to the honest guess of `valore_di_testo`.
    """
    proprieta = (schema or {}).get("properties") or {}
    fuori: dict[str, Any] = {}
    for pezzo in pezzi:
        if "=" not in pezzo:
            raise ValueError(f"argument '{pezzo}': I need key=value")
        k, v = pezzo.split("=", 1)
        # [M21] the 0.1 argument name reaches the same declaration: without
        # this, `valore=0123456789` finds no schema and comes back an integer
        k = argomento_canonico(k)
        tipo = (proprieta.get(k) or {}).get("type")
        if tipo == "string":
            fuori[k] = v
        elif tipo == "integer":
            try:
                fuori[k] = int(v)
            except ValueError:
                fuori[k] = v          # the server will say it with its error
        elif tipo == "boolean":
            fuori[k] = True if v == "true" else False if v == "false" else v
        elif tipo == "array":
            try:
                fuori[k] = json.loads(v)
            except json.JSONDecodeError:
                fuori[k] = [p for p in v.split(",") if p]
        else:
            fuori[k] = valore_di_testo(v)
    return fuori


def argomenti_da_pezzi(pezzi: list[str]) -> dict[str, Any]:
    """`["key=nota/x", "k=3"]` -> `{"key": "nota/x", "k": 3}`.

    Raises ValueError on a piece without `=`: the caller decides whether that
    is a terminal error (the command line) or a prompt error (the repl).
    """
    fuori: dict[str, Any] = {}
    for pezzo in pezzi:
        if "=" not in pezzo:
            raise ValueError(f"argument '{pezzo}': I need key=value")
        k, v = pezzo.split("=", 1)
        fuori[k] = valore_di_testo(v)
    return fuori


def servi(argv: list[str], modo: str | None = None) -> int:
    """Replaces this process with the server, for real MCP clients.

    It serves one purpose: putting a line
    `python -m ddbb serve --mode small --db memoria.db` in an MCP
    configuration instead of the absolute path of the binary. The stdio
    handles are inherited, so the wire stays the usual one. The mode travels
    in MOTORE_MCP_MODO, like everywhere else.
    """
    if modo:
        os.environ["MOTORE_MCP_MODO"] = modo_canonico(modo)
    eseguibile = percorso_eseguibile()
    comando = [eseguibile] + argv
    if os.name == "nt":
        return subprocess.call(comando, stdin=None, stdout=None,
                               stderr=None)
    os.execv(eseguibile, comando)                 # pragma: no cover
    print("execv failed", file=sys.stderr)        # pragma: no cover
    return 1                                      # pragma: no cover
