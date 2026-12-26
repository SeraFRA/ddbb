# The gateway: one board, one keeper

`mcp_server` speaks to one client on a pipe. `mcp_gateway` speaks the *same*
wire to up to 16 clients on `127.0.0.1` — and there is still exactly one engine,
one arena, one WAL.

```bash
./mcp_gateway memoria.db            # stdout: gateway: 127.0.0.1:<porta> db: memoria.db
./mcp_gateway memoria.db 1          # fix the clock at tick 1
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
a lock on *writers*: readers (the hook, the viewer) may always read.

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

Loopback only, by construction [L6]: the socket binds `127.0.0.1`. There is no
authentication because there is no network.

## The port file

`<db>.porta` is derived state: written atomically (`tmp` + rename) when the
gateway starts, safe to delete while stopped. `prefetch_hook db lavagna` and
the viewer read it to find the board without being told the port. If the file
is missing or the port answers nothing, they fall back to reading the snapshot
and say nothing — fail-open, as everywhere else.

## The viewer

`ddbb_ui` is the same engine seen by a human: a static page or a live one.

| Flag | Effect |
| --- | --- |
| `--db FILE` | open the file directly (read-only path; no lock taken) |
| `--gateway PORTA` | read the live board through the gateway |
| `--html FILE` | write a self-contained page (no HTTP server, no JS bundle) |
| `--prova` | run the viewer's own gate and exit |
| `--json` | machine-readable dump |
| `--voci N` | how many entries to render |
| `--ogni N` | live mode: refresh every N seconds |

The page reloads itself; there is no server, no dependency, and no second
derivation of the numbers — `motore_statistiche` is the only source for both
the text and the view, so the screen cannot disagree with `metrics`.

## Why the prefetcher likes this shape

With one keeper, a prediction parked from agent A's trace can be hit by agent
B's `get`: the board is shared, so the speculation is shared too. That is the
"handover" pattern the census of our own use found — the dominant workload of a
working memory is not a knowledge base but a **relay**: `in-corso/prossima-sessione`
rewritten many times, notes deleted the moment they enter the repo. A shared
board with one owner is the honest mechanical shape of that.
