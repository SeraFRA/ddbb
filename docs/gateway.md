# The gateway: one board, one keeper

`mcp_server` speaks to one client on a pipe. `mcp_gateway` speaks the *same*
wire to up to 16 clients on `127.0.0.1` — and there is still exactly one engine,
one arena, one WAL.

```bash
./mcp_gateway memoria.db            # stdout: gateway: 127.0.0.1:<porta> db: memoria.db
./mcp_gateway memoria.db 1          # fix the clock at tick 1
./mcp_gateway --exit-empty memoria.db   # leave after 60 s without clients
```

The first line of stdout reports the port actually bound (an ephemeral one by
default), and the gateway writes it into `<db>.porta` so that clients and the
hook need no flag.

## The invariant that makes it safe

**One db, one owner** [I11]. The gateway *is* the owner: `mcp_apri` takes the
lock on the file, and a second gateway or server on the same file **exits
loudly** instead of joining. Two live owners would mean two WALs writing over
each other — silent corruption — so the failure is made loud and early:

```
[I11] "banco_mcp.db" e' gia' posseduto da QUESTO processo: un db, un solo padrone
```

(the wire is English; the server's own stderr lines are still Italian, because
a diagnostic on stderr is not part of the vocabulary. A client that has to
recognise the condition matches `posseduto` or `owned`, and the doctor already
matches both.)

**The path is canonical before the register.** A file has one name for the
owner: `./memoria.db`, `sub/../memoria.db` and `.//./memoria.db` are the same
db, and asking for any of them while another process holds it fails like the
plain name would. `percorso_canonico()` resolves the path (the OS's
full-path call on Windows, `realpath` plus lexical resolution on POSIX, so a
file that does not exist yet still canonicalises) and it is used both by the
lock register and by the WAL cut in `save`, which used to compare the raw
string and therefore skipped the cut for `save name="./x.db"`. The `[I11]`
gate asks for the db by three spellings and expects all three to fall.

The lock is `<db>.lock`, taken with `LockFileEx` on Windows and `fcntl` on
POSIX, carrying the owner's pid at offset 64. The OS releases it when the
process dies, even on a crash, so a stale lock cannot survive a `kill -9`. It is
a lock on *owners*: the hook, which only reads, takes none. `ddbb_ui --db` opens
the file as an owner, so it refuses a db that is already held: to look at a live
db, go through the gateway.

## Nothing else changes

- **Same wire** [L3]: JSON-RPC 2.0, one object per line, `initialize`, `ping`,
  `tools/list`, `tools/call`. `mcp_gestisci` is not modified by one line; an
  existing MCP client connects and works.
- **Same arena** [L1]: what client A writes is visible to client B's next `get`
  with no `save` in between. The live board is the opposite of the snapshot,
  which is the photograph of the dead.
- **The same WAL**: everyone's writes are inked into the single segment, and
  anyone's `save` truncates it for everyone. The convention stays one:
  *`save` after heavy writing*, whoever wrote it.
- **No client steals another's turn** [L4]: the keeper runs an event loop; a
  half-arrived line waits in *that* client's buffer, an unread answer waits in
  *that* client's outbound queue. The queue is capped at 4 MiB per client; a
  client that stops reading and exceeds the cap is disconnected. Frames are
  passed to the JSON parser with their exact byte length, so an embedded NUL
  cannot turn a malformed frame into a valid prefix. The cap is on the answer,
  not only on the accumulation: a **single** answer of 4 MiB or more expels the
  client **even if it reads at once** — a declared renunciation, values that
  large are read in process (`mcp_gestisci`), not through the port.

- **One turn per client** [L7]. The notes, the WAL and the learned associations
  are shared; what a client read since its last `prefill`, and what its last
  `search` returned, are its own. Otherwise two agents reading different notes
  would teach the prefetch a link neither of them ever made.
- **The first line must be a request** [L8]: a JSON object with a `method`. If it
  is not, the connection closes with no answer and nothing runs. A web page can
  POST to `127.0.0.1`, and the body of that request would be a valid line. After
  a good first line, a broken one gets a JSON-RPC error, as on stdio.

Loopback only, by construction [L6]: the socket binds `127.0.0.1`. There is no
authentication: any program running on the machine that speaks the wire can read
and write the board.

## Leaving when empty

By default the gateway runs until you stop it. With `--exit-empty` it leaves
after 60 seconds without clients (`--exit-empty=N` for N seconds), removes its
port file and exits with 0 [L9]. No `save` is needed: the notes are in the WAL.
An option it does not know is refused with exit 2.

## Several MCP clients at once: the bridge

Claude Code, Vibe and most MCP clients start a program and talk to it on a pipe.
`mcp_bridge` is that program: it carries the lines to the gateway, and starts the
gateway if it is off.

```bash
./mcp_bridge memoria.db 1               # in the client's config, instead of mcp_server
./mcp_bridge --exit-empty=300 memoria.db   # the gateway waits 300 s, not 60, once empty
```

- **Same answers** [L11]: byte for byte those of `mcp_server`. Closing a session
  closes only its own connection.
- **It starts the board** [L12]: several bridges may try together, and the lock
  [I11] picks one. Within 5 seconds the bridge is connected or says why not.
- **It checks who is there** [L13]: `<db>.porta` carries a random mark under the
  port, and the gateway repeats it when greeted. A stale file cannot send your
  notes to another program.
- **It says again who you are**: when the gateway restarts, the bridge repeats your
  `initialize`, because the answers depend on the client's name (`docs/wire.md`).
- **It does not pretend** [L14]: if the gateway dies during a request, the answer
  is error `-32001`, outcome unknown, and the request is **not** sent again. Read
  before writing. If the gateway cannot be reached the error is `-32002` and
  nothing was sent.

The gateway is looked for beside the bridge; `DDBB_GATEWAY` overrides it. The
environment of the bridge that starts it is the one the gateway gets, for
everyone. Gate: `strumenti/prova-ponte.py`.

## Two clients, one note

If a note changed after a client last saw it, that client's `put` or `delete` is
refused [L10]. Nothing is written, and the answer carries the note as it is now:

```json
{"error":"the note changed after you read it: ...","code":-32003,"key":"...","value":"..."}
```

Merge and write again: the second try goes through, unless the note changed once
more. A client alone is never refused.

- **Seen** means the whole value arrived: `get`, `peek`, `describe`, `open`,
  `range` and `ask` when nothing is cut, or the client's own write. A note read
  as missing counts too. `prefill`, `search`, `search_text` and `exists` do not.
- **A note never seen is overwritten**, as before. So is one that was deleted or
  has expired since.
- Each client remembers the last 512 notes it saw, in memory. After the gateway
  restarts, or a bridge reconnects, nothing is remembered: read again.

Gate: T4 in `strumenti/prova-lavagna.py`.

## The port file

`<db>.porta` holds two lines, the port and the mark [L13]. It is derived state: written atomically (`tmp` + rename) when the
gateway starts, removed by `--exit-empty`, safe to delete while stopped. After a
crash it stays, with the old port in it. `prefetch_hook db lavagna` reads it
to find the board without being told the port. If the file is missing or the
port answers nothing, that turn gets no prediction and no error — fail-open, as
everywhere else; it does not fall back to the snapshot. The viewer does not read
it: `--gateway` wants the port.

## The viewer

`ddbb_ui` is the same engine seen by a human: a static page or a live one.

| Flag | Effect |
| --- | --- |
| `--db FILE` | open the file directly, taking its lock: it refuses a db another process owns |
| `--gateway PORTA` | read the live board through the gateway |
| `--html FILE` | write a self-contained page (no HTTP server, no JS bundle) |
| `--prova` | draw a synthetic db held in RAM: no file, no lock |
| `--json` | machine-readable dump |
| `--voci N` | how many entries to render (default 16, at most 64) |
| `--ogni N` | live mode: rewrite the page every N seconds (needs `--html FILE`) |

The page reloads itself; there is no server, no dependency, and no second
derivation of the numbers — `motore_metriche` is the only source for both
the text and the view, so the screen cannot disagree with `metrics`.

## Why the prefetcher likes this shape

With one keeper, a prediction parked from agent A's trace can be hit by agent
B's `get`: the board is shared, so the speculation is shared too. That is the
"handover" pattern the census of our own use found — the dominant workload of a
working memory is not a knowledge base but a **relay**: `in-corso/prossima-sessione`
rewritten many times, notes deleted the moment they enter the repo. A shared
board with one owner is the honest mechanical shape of that.
