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
| `python -m ddbb` | with a terminal: the **REPL** (see below); without one: the usage |
| `python -m ddbb repl` | the REPL, explicitly |
| `python -m ddbb key KEY` | how that key lives: its identity card |
| `python -m ddbb doctor` | the diagnosis: what is broken, and why |
| `python -m ddbb where` | the path of the binary it would use |
| `python -m ddbb download [--force]` | download the release asset, verifying `SHA256SUMS-<version>.txt` |
| `python -m ddbb validate` | `ping` + list the verbs: "is my setup alive?" |
| `python -m ddbb tools` | the verbs served in this mode |
| `python -m ddbb serve` | replace this process with the server (for real MCP client configs) |
| `python -m ddbb call VERB k=v …` | call one verb, print the payload as JSON |

Global options come before the command: `--db FILE`, `--mode M`, `--tick N`.
Without `--db` the db lives in RAM and is gone when the command ends.
Arguments to `call` are `key=value` — the wire's English names, which the
client passes through untouched — interpreted as boolean, then integer, then
string; anything that needs real JSON goes through the API instead.

```bash
python -m ddbb --mode small --db memoria.db call remember key=nota/prova value="ciao"
python -m ddbb --mode small --db memoria.db call search query=prova
python -m ddbb --db memoria.db call range from=nota/ to=nota0 k=8
```

`call` prints the payload exactly as the server produced it — no prettying that
could hide a field. `total_bytes`, `truncated`, `omitted`, `db_mode` are part of
the answer and must stay visible.

## The REPL, and the card of a key

`python -m ddbb` with a terminal on stdin opens a prompt that shows the mode
and the db, and asks the **server** for its verbs — there is no list written in
the client, so the prompt cannot advertise a verb that is not served.

```text
ddbb[deterministic memoria.db]> put key=nota/alfa value=0123456789
ddbb[deterministic memoria.db]> \encoding nota/alfa
ddbb[deterministic memoria.db]> \verbs
ddbb[deterministic memoria.db]> \stat
ddbb[deterministic memoria.db]> \q
```

Three properties, and each one is a decision:

- **Argument types come from the catalogue**, not from a heuristic: `value=42`
  stays the string `"42"` where the schema says string, and becomes an integer
  only where the server declares integer. An earlier heuristic of the client
  turned `value=0123456789` into the number `123456789`, and the server
  rejected it — the client's fault, reported as the server's.
- **Errors are printed whole**, with the server's own message: the teaching
  error is the product, not a detail to summarise.
- **It reads stdin line by line**, so it works without a terminal:
  `printf '\verbs\n' | python -m ddbb` is both a test and a way to use it.

Completion is offered through `readline`, which the standard library ships on
POSIX and not on Windows; where it is missing the prompt says so instead of
pretending (no dependency is allowed here).

`python -m ddbb key <key>` renders the same payload the prompt shows with
`\encoding`: state (`alive`, `absent`, `expired_unburied`), region (`sorted`
or `young`), ttl and absolute expiry, the real bytes (`header + key + value`),
the bytes of its similarity signature, its share
of the live arena, the Bloom verdict, and its **heat** (`heat N touches, last
at tick T`) — volatile by design, since heat lives in RAM: a restart starts
every key cold, and so does a compaction (`pack`, or a `save` with something to
drop). It is the `OBJECT ENCODING` of this
engine — the verb behind it is `encoding`, a service verb, so it answers in
every mode and never appears in `tools/list`.

## The doctor

`python -m ddbb --db memoria.db doctor` does not measure, it **diagnoses**:
three verdicts only (`ok`, `warning`, `fault`), every threshold written
next to the verdict, and exit code 1 when there is at least one `fault`, so CI
can use it as a gate. It never writes: the remedy is in the text, the reader
runs it.

The two checks that matter are the two failures this project actually had:

- **empty snapshot with a full WAL** — the keys live only in the log, and
  whoever reads the snapshot (the prefetcher) does not see them. The report says
  `save`;
- **silent hook** — no prediction staged for more than 24 h. A fail-open
  feature does not announce its own death, and the doctor is the "are you
  alive?" that was missing.

Then the arena (garbage above 50 %), the index (load above 90 %), the [I7]
consistency counters, client vs server version, and the **service verbs probed
rather than looked up** in `tools/list` — they are not listed by contract
[M18], and the first version of the doctor cried "your server is old" at a new
server.

A db owned by another process — the normal case of a connector — is not a
fault: the live checks are skipped and the report says so.

## From Python

```python
from ddbb import Cliente

with Cliente(db="memoria.db", modo="small") as c:
    print(c.modo)                       # the mode declared in the greeting
    print(c.catalogo())                 # ['search', 'open', 'remember']
    c.tool("remember", key="nota/prova", value="ciao")
    print(c.tool("search", query="prova"))
```

The `Cliente`'s own keywords stay Italian (`modo`, `catalogo`, `tool`,
`chiudi`): the Python API is not the wire, and only the wire was renamed.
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
3. **the package cache**, where `python -m ddbb download` puts the release asset
   after checking its SHA256 against `SHA256SUMS-<version>.txt`.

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
  "command":"python","args":["-m","ddbb","--db","/path/to/memoria.db","serve"],
  "env":{"MOTORE_MCP_MODO":"small"}}}}
```

**Mind the order.** `--db` goes *before* `serve`: today whatever follows `serve`
is ignored without a word, and the server then runs in RAM and forgets everything
when it stops. The mode goes in `MOTORE_MCP_MODO`, as above, because `serve` does
not pass `--mode` on either. Use an absolute path for the db: a relative one
resolves in whatever folder the MCP client starts from.

Standard input and output are inherited, so the wire stays the wire. The same
shape works for any MCP-speaking client; only the file it writes differs.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `DDBB_BIN points to '…', which does not exist` | the path in `DDBB_BIN` is wrong; unset it or correct it |
| `"banco.db" e' gia' posseduto da QUESTO processo` | a second owner tried to open the same db. Stop the gateway/server that owns it — this is [I11] working, not a bug |
| `-32602 unknown tool`, or a teaching error carrying a `hint` | the verb is served in another mode: the message names its twin (`get` → `open`) |
| the answer is `null` and nothing is wrong | honest silence: the key genuinely is not there |
| a `ds_store`/`.lock` file survives a crash | the lock is released by the OS at process death; delete the file only while no owner is running |
| `download` fails offline | set `DDBB_BIN`, or build with `make mcp_server` |
| the binary is locked by Windows on a fresh build | Device Guard: build outside the project folder, or wait a few seconds (exit code 126) |
