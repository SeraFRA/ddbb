# Storage: the bytes, the crash, and the version

ddbb writes two kinds of file: a **snapshot** (`PDB2`) that is rewritten whole,
and a **log** (`*.wal`) that is appended to. Everything else on disk — lock,
staging, port — is bookkeeping you may delete while the owner is stopped.

## `PDB2`, the snapshot

A 16-byte header, then records back to back until the file ends:

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 4 | magic `P`,`D`,`B`,`2` |
| 4 | 4 | `FORMATO_VERSIONE` (currently `1`), little-endian u32 |
| 8 | 4 | declared record count (u32) |
| 12 | 4 | **the tick this snapshot was written at** (u32) |
| 16 | … | records, each `[24-byte header][key][value]` |

A `PDB1` file — the format up to 0.1.3 — is the same thing without the last
four bytes: a 12-byte header. **It still loads**, and `motore_tick_salvato()`
answers `0`, meaning "this file never knew a clock". Both facts are deliberate;
see [the clock](#the-clock-travels-with-the-data).

The record header is the in-RAM one (see
[engine.md](engine.md#the-shape-of-a-key-in-ram)): key fingerprint, key
length, value length, `ttl`, birth tick, and a **CRC-32 over bytes 0..19 plus the key and
the value**. On load:

- the magic and version are checked first — a wrong header is
  `MOTORE_ERR_FORMATO`, not a half-read file;
- each record's CRC is checked before its contents are believed; the first
  failing record **stops the load there** and everything read so far is kept
  (the safe prefix, [I5]);
- a record whose dead bit is set, or whose `ttl` has already expired at the
  load tick, is dropped and counted (`scartate`), not resurrected;
- the declared count at offset 8 is a declaration, not a measurement: the
  loader trusts the records it validated and reports the difference.

The snapshot is **compacted by construction**: `save` compacts first whenever
there is anything to drop, so a snapshot never contains garbage or tombstones.
That is why the file is smaller than the arena after a session full of overwrites.

## `DDBP`, the portable archive (`pack`/`unpack`)

New in 0.4: a **portable, verifiable archive** of the open db — «a kind of
zip on the binary file, made by us», except it is not a zip. There is **no
byte-level compression** (zero dependencies beyond the stdlib; a hand-written
compressor stays in the obituary with its reason written in
`didattica/preregistrazione-pack.md`). The «compaction» is the one the engine
already knows: `motore_compatta` (live entries only, canonical key order).

The format is **deterministic**: same content → same bytes → same sha256.
No wall-clock timestamps, canonical key order, u32 fields written
little-endian **explicitly** (byte by byte, not native memcpy). Layout
(100-byte manifest, then the payload):

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 4 | magic `D`,`D`,`B`,`P` |
| 4 | 4 | format version (u32 LE, currently `1`) |
| 8 | 16 | engine version (ASCII, zero-padded, e.g. `0.4.1`) |
| 24 | 4 | the tick of the pack (u32 LE) |
| 28 | 4 | declared live keys (u32 LE) |
| 32 | 4 | payload bytes (u32 LE) |
| 36 | 32 | **sha256 of the payload** |
| 68 | 32 | **seal: sha256 of the first 68 bytes** |
| 100 | … | payload: PDB2 records verbatim, in canonical key order |

The **integrity chain**: the seal covers the manifest (magic, versions, tick,
counts, payload sha), the payload sha covers the payload. **Any flipped byte
anywhere — manifest or payload — breaks the chain**, and both the loader and
`unpack` refuse the archive whole, out loud. The records inside the payload
keep the PDB2 record layout (native u32: little-endian on every supported
target — a limit inherited from PDB2 and declared).

- **`pack`** works on the db **open by its owner** (the engine packs its own
  memory) and writes a **new file**. It compacts first, then writes
  `<name>.tmp` + flush + fsync + one rename ([I12]): it **atomically
  overwrites** an existing archive (an archive is a derivative, like the
  snapshot `save` overwrites). It **refuses to overwrite the open db file
  itself**. The WAL is not touched: pack is not a save [W5].
- **`unpack`** verifies the whole chain first, then creates a **new db file
  in native PDB2** — the archive is transport, the unpacked db is a
  first-class file any PDB2 reader can open. It **refuses if the destination
  exists** (`MOTORE_ERR_ESISTE`, and the existing file is not touched of a
  byte) **or is owned** by another process (one db, one owner [I11]: the MCP
  layer holds the destination's OS lock for the whole creation). It writes
  only the records valid at the effective tick, with
  **tick = max(requested, file tick)** [I13]; entries expired in between are
  dropped and counted (`discarded`).
- **The loader reads both formats** [I10 extended]: `motore_apri_da` accepts
  `PDB1`, `PDB2` **and `DDBP`** — an archive can be opened directly as a db.
  The engine version in the manifest is diagnostics, not a refusal:
  portability across versions is the point of the archive.

Declared limits, on purpose: **heat does not travel** (RAM only [I14]: after
reopening from an archive every key is as cold as after a PDB2 reopen — one
birth touch from the loader, not the history — and since `pack` compacts, the
db that was packed starts from one touch per key as well); **the tick travels** with the
file as in PDB2; **the archive is a derivative, never a second source of
truth**; **privacy: an archive contains VALUES, credentials included** —
treat it like the db (permissions, deletion). The format contract and the
preregistered hypotheses H1–H8 with their gates live in
`didattica/preregistrazione-pack.md`; the gates are `[PACK]` in
`prove/demo_motore.c` and `[M24]` in `prove/demo_mcp.c`.

## Atomic save: tmp + rename

`save` composes `<name>.tmp`, writes the whole snapshot, flushes, `fsync`s,
closes, and then **renames it over** `<name>`. Rename is atomic within a
directory, so a reader sees either the whole old file or the whole new one —
never half a save. A crash in the middle leaves `<name>.tmp` behind, which the
next save overwrites; it costs disk, never correctness.

## The WAL: what the snapshot would have lost

A snapshot rewrites everything (64 ms at 50 000 keys). Between two snapshots
everything lives only in the arena, so a crash used to cost *the whole
session*. The write-ahead log closes that gap: each accepted write appends one
durable record, and reopening replays the log on top of the snapshot.

Record layout — 21 bytes of header, then the bytes:

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 4 | key length |
| 4 | 4 | value length (`0` for a delete) |
| 8 | 1 | op: `1` = put, `2` = delete |
| 9 | 4 | `ttl` |
| 13 | 4 | tick (the caller's clock, recorded so TTLs survive) |
| 17 | 4 | CRC-32 over bytes 0..16 + key + value |
| 21 | … | key, then value |

The durability triple is `fwrite` + `fflush` + `fsync` **per record**: `fsync`
alone would synchronise a kernel that does not yet have the bytes still
sitting in the process buffer — durability that lies. The cost is measured at
~216 µs per record on an NVMe drive, which is invisible at an agent's pace
(a few writes per turn, each turn costing seconds of model time).

### The five rules the log obeys

1. **The log comes first.** The layer writes the record *before* touching the
   engine. A crash between the two replays the record (a put is idempotent);
   the opposite order would lose an accepted write.
2. **The prefix is safe.** Records carry a CRC; a broken record stops the
   replay *there*. You lose only the tail that was never inked, never the
   segment. The invalid tail is counted, reported, and truncated so that a new
   record never lands behind bytes the replay will refuse to read.
3. **A failed write rolls back.** A short `fwrite` or a failed `fflush` used to
   leave a half record on the ground, and the next write appended behind it,
   poisoning the record boundary forever. Now the failed write retracts the
   file to its previous offset and reopens the stream; if even the rollback
   fails the log declares itself broken and refuses all further writes. A
   stopped WAL beats a poisoned boundary.
4. **The tick travels in the record.** Replay must reconstruct each entry's
   birth tick, so the recorded tick advances the engine's clock (monotone by
   construction) before the put. Since the snapshot carries its own tick
   (`PDB2`), a caller that reopens the file at a *lower* tick no longer
   shortens or lengthens anything: the engine starts from the more advanced of
   the two and says so on stderr. Before that field existed the mismatch was a
   declared limit, and its cost was real — entries born above the caller's tick
   looked born in the future, `now - born` wrapped, and they died at load.
5. **Truncate after the snapshot, never before.** `save` truncates the log,
   so the log only ever spans two snapshots. A crash between snapshot and
   truncation replays the last batch again — idempotent with a frozen clock.
   The opposite order would drop a batch that the old snapshot does not
   contain. Deleting a key that is already gone is legal during replay: it may
   have expired on its own.

One writer, no group commit: batching 32 records amortises the `fsync` about
30×, but at an agent's pace that batch never fills in a whole session, so it
would degenerate into "fsync only at `save`" — i.e. not a WAL. The number, not
the taste, closed that option.

### The clock travels with the data

`save` writes `motore_adesso()` into the header; `motore_apri_da()` reads it
and **starts from the maximum of the two ticks** — the one in the file and the
one the caller asked for. Both are the caller's ticks: no wall clock enters the
decision, and the engine still never advances by itself. This is a monotonicity
rule, not a clock.

Consequences worth knowing:

| situation | what happens |
| --- | --- |
| `mcp_server memoria.db 1` on a file written at tick 500 | the server starts at 500 and prints `[motore] il file dichiara tick 500, il chiamante chiede 1: parto da 500 [I13]` |
| the same file opened by an older binary | it cannot read `PDB2` at all: `MOTORE_ERR_FORMATO` |
| a `PDB1` file opened by this binary | it loads; the clock restarts from the caller's tick, and `doctor` declares it (`PDB1 … the old format does not carry the clock`) |
| the caller asks for a *higher* tick than the file | the caller's tick wins: moving forward is its business |

## What a crash actually costs

| Crash between | What is lost | What is guaranteed |
| --- | --- | --- |
| two writes | nothing accepted after the last `fsync` | every acknowledged write survives |
| a write and its `fsync` | that one write (never acknowledged) | the record boundary stays valid |
| snapshot and log truncation | nothing: the last batch replays | idempotence with a frozen clock |
| a torn snapshot write | the new snapshot | the old snapshot is still whole |
| mid-file corruption | the tail from the bad record | everything before it loads |

## Versioning the format

The format is a contract. It changes only with a **loader that reads both
versions**: the version field is in the header, the loader dispatches on it,
and the old path keeps its own tests. `FORMATO_VERSIONE` is therefore the
first thing to look at when a file refuses to load — `MOTORE_ERR_FORMATO` means
"these bytes are neither a `PDB1` nor a `PDB2` I know", not "your data is
broken". The version field (`FORMATO_VERSIONE`) covers the record layout; the
magic covers the header, and that is why `PDB1` could grow a field without
bumping it.

## Why not a real database file

Because the product is working memory for an agent, and the honest answer is a
short one:

- **No B-tree pages.** The arena plus an offset index gives exact lookups at
  2 µs and an ordered region for ranges, with a compaction that is 64 ms at
  50 000 keys.
- **No MVCC, no transactions across keys.** One writer, one process, atomic
  per-record durability. A cross-key transaction is a feature this workload
  never asked for.
- **No compression, no LZ4.** The bottleneck is the model's turn and the
  `fsync`, not the bytes on disk.
- **Copying the file is a backup.** Stop the owner, copy five names, done.
