# The Python client

`python/` is a **client**, not the product: standard library only, no binary
inside the wheel. It starts the server, writes one JSON line, reads one line,
and hands you the payload. The idea it protects: *a blob inside a `.whl` is a
blob nobody recompiles*.

```bash
git clone https://github.com/SeraFRA/ddbb && cd ddbb
pip install ./python
```

## Commands

| Command | What it does |
| --- | --- |
| `python -m ddbb dove` | the path of the binary it would use |
| `python -m ddbb scarica [--forza]` | download the release asset, verifying `SHA256SUMS-<versione>` |
| `python -m ddbb validate` | `ping` + list the verbs: "is my setup alive?" |
| `python -m ddbb tools` | the verbs served in this mode |
| `python -m ddbb serve` | replace this process with the server (for real MCP client configs) |
| `python -m ddbb call VERBO k=v …` | call one verb, print the payload as JSON |

Global options come before the command: `--db FILE`, `--modo M`, `--tick N`.
Arguments to `call` are `chiave=valore`, interpreted as boolean, then integer,
then string; anything that needs real JSON goes through the API instead.

```bash
python -m ddbb --modo small --db memoria.db call ricorda chiave=nota/prova valore="ciao"
python -m ddbb --modo small --db memoria.db call cerca query=prova
python -m ddbb --db memoria.db call intervallo da=nota/ a=nota0 k=8
```

`call` prints the payload exactly as the server produced it — no prettying that
could hide a field. `byte_totali`, `troncato`, `omessi`, `modo_db` are part of
the answer and must stay visible.

## From Python

```python
from ddbb import Cliente

with Cliente(db="memoria.db", modo="small") as c:
    print(c.modo)                       # the mode declared in the greeting
    print(c.catalogo())                 # ['cerca', 'apri', 'ricorda']
    c.tool("ricorda", chiave="nota/prova", valore="ciao")
    print(c.tool("cerca", query="prova"))
```

`Cliente` is synchronous: one process, one db, one conversation, and `chiudi()`
is idempotent (`with` always calls it). It reimplements nothing of the
protocol — it sends and returns. Two behaviours are deliberate:

- a server `isError` raises `ErroreTool` carrying the server's **own message**,
  so the teaching error is not flattened into a generic failure;
- if the server dies, you get its exit code and the last stderr line, not an
  empty traceback.

## Finding the binary: three doors

1. **`DDBB_BIN`** — an explicit path. Whoever sets it knows what they are doing.
2. **`mcp_server` on `PATH`**.
3. **the package cache**, where `python -m ddbb scarica` puts the release asset
   after checking its SHA256 against `SHA256SUMS-<versione>`.

`DDBB_CACHE` relocates that cache directory; `DDBB_NO_DOWNLOAD=1` forbids
downloading (useful in CI and on air-gapped machines). With no network and no
`DDBB_BIN`, the failure names its two exits: `make mcp_server`, or one gcc line.

The cache is looked up on Windows, Linux, **and macOS arm64** — the asset name
is per platform, so a fix in one place fixed all three.

## Wiring it into an agent

`serve` exists for one reason: to put a portable line in an MCP configuration
instead of an absolute binary path.

```json
{"mcpServers":{"ddbb":{
  "command":"python","args":["-m","ddbb","serve","--db","memoria.db"],
  "env":{"MOTORE_MCP_MODO":"small"}}}}
```

Standard input and output are inherited, so the wire stays the wire. The same
shape works for any MCP-speaking client; only the file it writes differs.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `DDBB_BIN punta a '…', che non esiste` | the path in `DDBB_BIN` is wrong; unset it or correct it |
| `"banco.db" e' gia' posseduto da QUESTO processo` | a second owner tried to open the same db. Stop the gateway/server that owns it — this is [I11] working, not a bug |
| `-32602 tool sconosciuto`… with a twin | the verb exists in another profile: the message names the right one (`get` → `apri`) |
| the answer is `null` and nothing is wrong | honest silence: the key genuinely is not there |
| a `ds_store`/`.lock` file survives a crash | the lock is released by the OS at process death; delete the file only while no owner is running |
| `scarica` fails offline | set `DDBB_BIN`, or build with `make mcp_server` |
| the binary is locked by Windows on a fresh build | Device Guard: build outside the project folder, or wait a few seconds (exit code 126) |
