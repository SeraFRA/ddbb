# Storage: the bytes, the crash, and the version

ddbb writes two kinds of file: a **snapshot** (`PDB1`) that is rewritten whole,
and a **log** (`*.wal`) that is appended to. Everything else on disk — lock,
staging, port — is bookkeeping you may delete while the owner is stopped.

## `PDB1`, the snapshot

A 12-byte header, then records back to back until the file ends:

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 4 | magic `P`,`D`,`B`,`1` |
| 4 | 4 | `FORMATO_VERSIONE` (currently `1`), little-endian u32 |
| 8 | 4 | declared record count (u32) |
| 12 | … | records, each `[24-byte header][key][value]` |

The record header is the in-RAM one (see
[engine.md](engine.md#the-shape-of-a-key-in-ram)): flags, key length, value
length, `ttl`, birth tick, and a **CRC-32 over bytes 0..19 plus the key and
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

The snapshot is **compacted by construction**: `salva` compacts first, so a
snapshot never contains garbage or tombstones. That is why the file is smaller
than the arena after a session full of overwrites.

## Atomic save: tmp + rename

`salva` composes `<nome>.tmp`, writes the whole snapshot, flushes, `fsync`s,
closes, and then **renames it over** `<nome>`. Rename is atomic within a
directory, so a reader sees either the whole old file or the whole new one —
never half a save. A crash in the middle leaves `<nome>.tmp` behind, which the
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
   construction) before the put. Declared limit: if the caller opens the
   snapshot at a tick *above* the log's records, replayed TTLs get longer than
   they should. The fix (a tick stored inside `PDB1`, format v2 with a
   back-compatible loader) is in the obituary, not in the code.
5. **Truncate after the snapshot, never before.** `salva` truncates the log,
   so the log only ever spans two snapshots. A crash between snapshot and
   truncation replays the last batch again — idempotent with a frozen clock.
   The opposite order would drop a batch that the old snapshot does not
   contain. Deleting a key that is already gone is legal during replay: it may
   have expired on its own.

One writer, no group commit: batching 32 records amortises the `fsync` about
30×, but at an agent's pace that batch never fills in a whole session, so it
would degenerate into "fsync only at `salva`" — i.e. not a WAL. The number, not
the taste, closed that option.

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
"these bytes are not a `PDB1` I know", not "your data is broken".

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
