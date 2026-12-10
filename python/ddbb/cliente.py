"""ddbb.cliente — il ponte verso il server, un oggetto JSON per riga.

Il filo e' quello di `mcp_stdio.c`: JSON-RPC 2.0, una richiesta per riga
su stdin, una risposta per riga su stdout, e TUTTO il resto (i pensieri
del motore) su stderr. Qui non si reimplementa niente del protocollo:
si manda, si legge, si restituisce.

Onesta' come API, anche di qua:
  * se il server dichiara un errore di tool (`isError`), si solleva
    `ErroreTool` col messaggio ITALIANO del server dentro — l'errore che
    insegna non si appiattisce a "500";
  * se il server chiude, si dice con che codice e con l'ultima riga di
    stderr, non con un traceback vuoto;
  * `chiudi()` e' idempotente, e il `with` la chiama sempre.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any

from .binario import percorso_eseguibile


class ErroreTool(RuntimeError):
    """Il server ha risposto `isError`: il suo messaggio e' la spiegazione."""

    def __init__(self, verbo: str, messaggio: str):
        super().__init__(f"{verbo}: {messaggio}")
        self.verbo = verbo
        self.messaggio = messaggio


class Cliente:
    """Un client sincrono. Un processo, un db, una conversazione.

    Parametri dichiarati:
      binario  percorso dell'eseguibile (default: lo trova/scarica);
      db       file PDB1 da aprire (None = motore in RAM);
      tick     tick iniziale dell'orologio del motore (default 0) [I8];
      modo     "deterministico" | "addestrata" | "small" (None = lascia
               decidere l'ambiente: e' il server a leggere MOTORE_MCP_MODO).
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
            if modo not in ("deterministico", "addestrata", "small"):
                raise ValueError(
                    f"modo '{modo}' non esiste: deterministico | addestrata "
                    "| small (i tre modi di [S7])")
            ambiente["MOTORE_MCP_MODO"] = modo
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
            "clientInfo": {"name": "ddbb-python", "version": "0.1.1"},
        })

    # ------------------------------------------------------- il filo
    def chiama(self, metodo: str, params: dict[str, Any] | None = None):
        """Una richiesta JSON-RPC. Ritorna il campo `result`."""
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
                f"il server non legge piu' (metodo {metodo}): {e}. "
                f"stderr: {self._coda_stderr()}") from e
        risposta = self._proc.stdout.readline()
        if not risposta:
            # il server e' morto: si aspetta che esca DAVVERO, altrimenti
            # _coda_stderr lo trova ancora vivo e restituisce "(vuoto)" —
            # e il messaggio che serve (per esempio [I11], "gia' posseduto")
            # e' proprio su quello stderr
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            raise RuntimeError(
                f"il server ha chiuso senza risposta (metodo {metodo}, "
                f"codice {self._proc.poll()}). stderr: {self._coda_stderr()}")
        dato = json.loads(risposta)
        if "error" in dato:
            err = dato["error"]
            raise ErroreTool(metodo, f"[{err.get('code')}] "
                                     f"{err.get('message')}")
        return dato.get("result")

    # ------------------------------------------------------ i verbi
    def tool(self, nome: str, **argomenti: Any):
        """Chiama un verbo del catalogo e ritorna il payload DECODIFICATO.

        Il layer risponde col payload dentro `content[0].text` [M2]: qui si
        riapre una volta sola, e se il server ha dichiarato `isError` si
        solleva `ErroreTool` col suo messaggio.
        """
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
            messaggio = payload.get("errore") if isinstance(payload, dict) \
                else str(payload)
            raise ErroreTool(nome, messaggio or testo or "errore senza testo")
        return payload

    def schemi(self) -> dict[str, dict[str, Any]]:
        """Il catalogo coi tipi: `tools/list` -> {verbo: inputSchema}.

        Serve a chi converte gli argomenti scritti a mano (la riga di
        comando e il repl): i tipi li dichiara il server, non il client.
        """
        risultato = self.chiama("tools/list")
        fuori: dict[str, dict[str, Any]] = {}
        for t in (risultato or {}).get("tools", []):
            nome = t.get("name")
            if nome:
                fuori[nome] = t.get("inputSchema") or {}
        return fuori

    def catalogo(self) -> list[str]:
        """I verbi serviti in QUESTO modo (tools/list non mente mai)."""
        risultato = self.chiama("tools/list")
        return [t["name"] for t in (risultato or {}).get("tools", [])]

    # ------------------------------------------------------- la vita
    @property
    def versione(self) -> str:
        """La versione che il SERVER ha dichiarato nel saluto.

        Il dottore la confronta con quella del client: due versioni diverse
        sullo stesso filo spiegano un verbo mancante meglio di qualunque
        ipotesi.
        """
        info = (self._benvenuto or {}).get("serverInfo", {})
        return str(info.get("version", "?"))

    @property
    def modo(self) -> str:
        """Il modo che il server ha dichiarato nel saluto [S7]."""
        info = (self._benvenuto or {}).get("serverInfo", {})
        return info.get("modo", "deterministico")

    def _coda_stderr(self, righe: int = 5) -> str:
        """Le ultime righe di stderr, se il processo e' gia' morto.

        Non si legge stderr mentre il server vive: nessuno lo consuma, e un
        buffer pieno bloccherebbe il figlio. Si legge solo alla fine.
        """
        if self._proc.poll() is None or not self._proc.stderr:
            return "(vuoto)"
        testo = self._proc.stderr.read() or ""
        return " | ".join(testo.strip().splitlines()[-righe:]) or "(vuoto)"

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
    """Il valore di un argomento scritto a mano: true/false, intero, stringa.

    Una fonte sola per la riga di comando e per il repl: due parser
    divergevano al primo `k=0`, e il gate del pacchetto lo vedrebbe tardi.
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
    """Gli argomenti col tipo che il CATALOGO dichiara, non con un'euristica.

    Il difetto che cura, visto al primo giro del repl: `valore=0123456789`
    diventava il numero 123456789, e il server lo rifiutava ("valore deve
    essere una stringa") per colpa del CLIENT. Il catalogo di `tools/list`
    dichiara i tipi, quindi si legge da li' [M8]: stringa resta stringa,
    intero diventa intero, booleano diventa booleano, array prova il JSON.
    Senza schema (i verbi di servizio non sono in tools/list) si torna
    all'euristica onesta di `valore_di_testo`.
    """
    proprieta = (schema or {}).get("properties") or {}
    fuori: dict[str, Any] = {}
    for pezzo in pezzi:
        if "=" not in pezzo:
            raise ValueError(f"argomento '{pezzo}': mi serve chiave=valore")
        k, v = pezzo.split("=", 1)
        tipo = (proprieta.get(k) or {}).get("type")
        if tipo == "string":
            fuori[k] = v
        elif tipo == "integer":
            try:
                fuori[k] = int(v)
            except ValueError:
                fuori[k] = v          # il server dira' col suo errore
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
    """`["chiave=nota/x", "k=3"]` -> `{"chiave": "nota/x", "k": 3}`.

    Solleva ValueError su un pezzo senza `=`: chi chiama decide se e' un
    errore da terminale (la riga di comando) o da prompt (il repl).
    """
    fuori: dict[str, Any] = {}
    for pezzo in pezzi:
        if "=" not in pezzo:
            raise ValueError(f"argomento '{pezzo}': mi serve chiave=valore")
        k, v = pezzo.split("=", 1)
        fuori[k] = valore_di_testo(v)
    return fuori


def servi(argv: list[str]) -> int:
    """Sostituisce questo processo col server, per i client MCP veri.

    Serve a una cosa sola: mettere in una configurazione MCP una riga
    `python -m ddbb serve --modo small --db memoria.db` invece del
    percorso assoluto del binario. Gli stdio si ereditano, quindi il filo
    resta quello di sempre.
    """
    eseguibile = percorso_eseguibile()
    comando = [eseguibile] + argv
    if os.name == "nt":
        return subprocess.call(comando, stdin=None, stdout=None,
                               stderr=None)
    os.execv(eseguibile, comando)                 # pragma: no cover
    print("execv fallito", file=sys.stderr)       # pragma: no cover
    return 1                                      # pragma: no cover
