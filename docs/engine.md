# The engine

`motore.h` is the whole promise; `motore.c` is one translation unit, one
thread, no locks, no allocation per read. Everything the rest of the project
does — MCP verbs, the gateway, the viewer, the prefetcher — is built on the
five calls below and cannot see inside the handle.

Two vocabularies meet on this page. The C API keeps the Italian names it was
born with (`motore_chiedi`, `motore_carta`, `da`/`a`), because those are the
names in `motore.h` and renaming a struct field buys no guarantee. The **wire**
is English: `ask`, `encoding`, `from`/`to`. Where a line below names a verb the
model calls, it uses the wire's name; where it names a function or a field, it
uses the header's.

```c
motore_t *motore_apri(void);                     /* empty engine             */
int       motore_put(m, chiave, klen, valore, vlen, ttl);
const uint8_t *motore_get(m, chiave, klen, &vlen);   /* value or NULL        */
int       motore_del(m, chiave, klen);               /* ERR_MANCA if absent  */
size_t    motore_intervallo(m, da, a, k_max, out, &totali, &passi);
```

## The shape of a key in RAM

One flat `uint8_t` arena holds **variable-length records back to back**. Each
record is a 24-byte header followed by the key bytes and the value bytes:

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 4 | FNV-1a fingerprint of the key (32 bits) |
| 4 | 4 | key length |
| 8 | 4 | value length |
| 12 | 4 | `ttl` in ticks (`0` = forever) |
| 16 | 4 | birth tick (`nato`); its top bit is the dead (tombstone) bit |
| 20 | 4 | CRC-32 over bytes `0..19` **and** the key and value payload |
| 24 | `klen` | key bytes |
| 24+`klen` | `vlen` | value bytes |

Nothing outside the arena owns key or value bytes. The arena is one
`realloc`-able block, so a read costs a pointer plus a length, and no syscall:
**exact `get` measures p50 2.1 µs / p99 2.3 µs on the wire**, 0.10 µs in
process.

The cost of that choice is that every pointer the engine hands out (an
`open`, a `range` batch) is valid only until the next write that grows
the arena. That is documented in `motore.h` and honoured by every caller: the
MCP layer copies into its own buffer before it answers.

## The index holds offsets, never pointers

Two derived structures stand between a key and its bytes. An open-addressing
hash table holds, per slot, the key's 32-bit fingerprint and an entry number;
the **entry table** holds, per entry number, the **offset** of the record inside
the arena, the offset of its similarity signature and its heat. Offsets, not
pointers: that is the whole reason the arena can be moved by `realloc`, sorted
by compaction, or reloaded from disk without fixing up a single pointer.

Lookup is: hash the key, probe, compare the fingerprint and then the `klen`
bytes, return the value slice.
Deletion does not free bytes: it sets the dead bit, increments `n_tomb` and
`spazzatura`, and folds the death into the timing wheel in the *same*
function (atomic death — a key is never half-alive). The slot becomes a
tombstone: probing walks past it, so the keys behind it stay reachable, and the
next `put` that crosses it may reuse the slot. The record itself is never
rewritten in place: an overwrite appends a new record and buries the old one,
and the dead bytes wait for the next compaction.

## The ordered region, and why ranges work at all

An index of offsets answers exact lookups; `range` needs *order*. The
arena is kept as two regions:

- a **sorted region** — records in ascending key order, the result of the
  last compaction;
- a **young region** — records written since, in birth order, because sorting
  on every `put` would cost O(n).

`motore_intervallo` walks the sorted region with a binary search and steps
forward while the key is `<= a` (the fence steps, reported as `passi_seek`),
then scans the young region linearly. A range query on 50 000 keys therefore
costs `log n` steps plus the number of hits, and the young region's growth is
what puts pressure back on `save`.

## Bloom: the cheap “certainly not”

A bit array answers `motore_presente` with two possible verdicts:

- `0` — **certainly not there** (no false negatives on live keys, ever);
- `1` — **probably there**; deleted keys keep answering `1` until the next
  compaction, because a Bloom filter cannot remove a bit.

The measured false-positive rate is **0.777 %** against a theoretical 0.82 %;
`exists` batches up to 256 keys per call so a model can decide *whether* a
`get` is worth the round trip. This is a filter, never an index, and the layer
says so in the verb's description.

## Expiry: a ring, not a scan

The clock belongs to the caller [I8]: the engine has no wall clock, and time
moves only when someone calls `motore_avanza(adesso)` with an **absolute**
tick. A timing wheel of 4 096 slots holds expiry reservations; each `put`
with `ttl > 0` links the record into slot `(nato + ttl) % 4096`. Advancing the
clock pops the slots it crosses and buries the entries in batch — 20 000
expiries in one tick cost 0.1 ms. A `ttl` greater than the window is refused
with `MOTORE_ERR_TTL` rather than silently shortened.

Semantics are inclusive: born at `t` with `ttl T`, dead when `now >= t + T`.
Lazy burial [I3] means a reader may still meet an expired entry it is the
first to notice; it buries it and reports it as absent, so the answer never
depends on who looked first.

The clock is not a session thing: `save` writes it into the snapshot header
[I13], and reopening a file never moves time backwards — the engine starts
from the more advanced of the tick the caller asks for and the one the file
declares. Without that rule an entry born at 500 and reopened at tick 1 would
look born in the future, `now - born` would wrap, and the survivors would die
at load. The old `PDB1` format has no such field, and a file written by it is
still read — with the clock restarting, declared by `doctor`.

## Similarity: signatures, one derivation

Each record can carry a **signature**: positional bigram hashes plus a MinHash
sketch, kept in a side table that the record references by offset (never a
pointer, never a copy of the key). `motore_chiedi` (the `ask` verb) computes
the query's signature with the *same* function that built the stored one,
compares with Jaccard, and returns the top-k with a **declared confidence**.

Two consequences, both intentional:

- there is a single derivation function for signatures, so a stored signature
  and a query signature can never disagree about how text is normalized;
- the similarity is syntactic. It absorbs a one-character typo, a case change,
  a different separator, a missing namespace; it does not absorb a synonym.
  The confidence is the honest measurement of that, exported as a number.

The exact key short-circuits similarity: hit → confidence `1.0`. That `1.0` is
therefore a signature in both senses — if you see it, the key was exact.

### How big the index is, and what it may not change

The index is an **approximation**, and it is sized to the data. Until 18
December it was not: 32 banks of `2^17` buckets were allocated on every open,
16 MiB, for a working memory that may hold three keys. The hook pays that per
turn, so the number was not academic — measured, a fresh engine held
**21.9 MB** of working set and now holds **5.8 MB**, with the index at 160 KiB
and the ceiling unchanged for a full arena.

Two rules came with the resizing, and they are the invariant rather than the
tuning:

- **At equal confidence the smaller key wins** (byte comparison, then length).
  Candidates arrive bank by bank, chain by chain, so their arrival order is a
  property of the layout; without this rule the top-k would be a function of
  how many buckets exist, and reloading a file could answer differently.
- **Zero shared bigrams is not a candidate.** It is a bucket collision, not a
  similarity. Removing this rule made `ask` return keys with confidence
  `0.000` at a small index and nothing at all at a large one — 22 answers out
  of 80 — which is exactly the invented answer that [M4] forbids.

What the size *may* change is the weak tail: an approximate index buys recall
on near-misses with its false positives. `strumenti/prova-indice.py` forces the
two opposite sizes (`MOTORE_INDICE_BN`, a laboratory door, not a product knob)
and asserts both promises: no zero-confidence result at either size, and the
same first answer for every query whose best match clears 0.5.

## Compaction: the one garbage collector

`motore_compatta` is the only routine that reorganises memory. It

1. walks the arena, drops tombstones and expired records (`spazzatura` → 0),
2. **sorts the survivors by key**, which is what makes the sorted region and
   the fence cheap,
3. rebuilds *every* derived structure from the survivors: index, ordered
   region, Bloom filter, timing wheel, signatures.

Step 3 is the invariant [I1]/[I9] in practice: derived data is rebuilt from a
single source by a single function, so a stale filter cannot survive a
compaction and no index can drift from the arena. It runs on `pack` (always), on
`save` when there is garbage or a tombstone to drop, and when a `put` meets the
ceiling with garbage in the arena. A reload does not compact: it runs the same
derivation over the records it validated. Reloading 50 000 keys from disk takes
64 ms including the rebuild.

One thing cannot be rebuilt, because the arena does not have it: **heat**. It is
carried instead: read by key before the old arena goes, put back on the same key
after the new entry table is born. The exception is a compaction that runs out of
memory half way: the repair starts from the arena alone, and heat starts cold.

## The ceiling: a policy, not a wall [I14]

The arena has a hard ceiling, and it is counted in **bytes**: `CAPACITA_MAX`,
256 MiB (`motore_tetto` changes it for a C caller). There is no ceiling on the
number of keys: 100 000 short ones live in 3.3 MB of arena. The number 65 536
belongs to the readers that *scan*, not to the engine — `search`, the name
resolution of `open` and the prefetcher look at no more than 65 536 live keys,
and the ones past that are still there for `get`, `range` and `ask`, but no
search and no prediction will name them.

When a `put` no longer fits, the engine decides in this order:

1. **grow** — a `realloc`, no work;
2. **compact** — if there is garbage, one pass, and the answer may already fit;
3. **sacrifice the coldest ephemeral entry** — sampled, never a census;
4. only when nothing is sacrificable: `MOTORE_ERR_PIENO`, the wall, declared.

"Coldest" is **heat**: a touch counter plus the tick of the last touch. It
lives in the derived entry table, not in the record, so the on-disk format
does not change — and that has a consequence stated here rather than
discovered in production: **heat is volatile**. After a restart every key is
cold and the policy falls back on age (`born`, which the disk *does* have).

A compaction does not clear it. Up to 0.4.1 it did — a `save` with something to
drop, and every `pack`, put all keys back to one touch, and step 3 above chose
among keys that step 2 had just levelled. The gate `[O2]` in
`prove/demo_motore.c` holds the repair: touches and last touch per key, a
promotion after a compaction, and a hot key that outlives 3 000 puts at the wall.

Eviction is **scoped, not greedy**: only ephemeral entries (`ttl > 0`) are
candidates. An immortal key (`ttl` 0) is the durable register and is never
sacrificed without a warning; if only immortals are left, the wall comes back
as `MOTORE_ERR_PIENO` — the honest error, not a silent deletion of somebody's
notes.

The victim is chosen from a sample of **16** candidates starting at a rotating
cursor, so a `put` at the wall stays O(1) instead of becoming O(n) — the same
approximation Redis makes, paid in precision, not in latency. The gate `[N]` in
`prove/demo_motore.c` pins the whole contract: with a 64 KB ceiling, one
immortal key survives, five ephemeral keys are sacrificed, the one read fifty
times goes **last**, and with no candidates left the wall answers `PIENO`
again. It was proven to bite in both directions (ignore heat → the cold entry
outlives the hot one; sacrifice immortals → three assertions red).

`encoding` reports the heat of a key (`touches`, `last`) and `audit` reports
how many entries the policy has evicted since the process started (`evicted`).

## The witness passes: promotion [I15]

Heat says who is being *served*. Promotion is the rule that turns being served
into *belonging*: an ephemeral entry (`ttl > 0`) with at least `soglia` touches
whose last touch is within `finestra` ticks becomes immortal (`ttl := 0`), i.e.
it moves into the durable register, and from then on eviction [I14] never
touches it.

It is deliberately **not a timer**. The clock belongs to the caller [I8]: the
engine never looks at wall time, and the window is counted in ticks the caller
has advanced. Promotion therefore rides on `advance`, the one verb in which
somebody states what time it is:

```
MOTORE_SOGLIA_PROMOZIONE    default 3      touches needed
MOTORE_FINESTRA_PROMOZIONE  default 4096   ticks of recency (one wheel turn)
```

The consequence is stated up front, like the TTL's: **a caller who never
advances never promotes anything**. Movement of the clock and the policy that
depends on it live in the same place and have the same owner.

And because the rule reads heat, it inherits its limit: a restart between the
touches and the `advance` resets the count. Reopening the file counts as the
first touch, like a write, so the key needs two more.

What promotion writes is exactly one field, `ttl`, and it writes it through the
single function that also recomputes the record's CRC-32 — because the checksum
covers the first twenty bytes, `ttl` included. Writing the field alone leaves a
checksum that no longer matches, and the reloader [I5] then stops on that record
as if it were torn: *the promoted key silently disappears at the first save*.
This is not hypothetical; the `[O]` gate caught it before the commit, and the
story is in `didattica/post-mortem.md`. Nothing else moves: no byte shifts, no
index is rebuilt, the Bloom filter stays valid because the key did not change.

Two consequences worth reading twice:

- **the format does not change.** A promoted key is a PDB2 entry with `ttl` 0,
  which the format has always carried. A promoted key reopens as durable, and
  the promotion survives a restart even though the heat that earned it does not
  (heat is volatile, [I14]): after a restart the *rule* starts from zero, while
  the *result* stays.
- **it is one-way, and idempotent.** There is no demotion: going back means
  `delete` + `put`, a decision for the caller, not a policy of the engine.
  Calling it twice in a row promotes zero the second time.

The timing wheel needs one adjustment for this: an entry with `ttl > 0` has
booked its death in a wheel cell, and nodes are never unhooked by themselves.
When the cell fires and finds `ttl == 0`, it now drops the node (the appointment
is moot) **without touching the entry**. Otherwise every promotion would leave a
dead node in the ring forever.

The gate `[O]` in `prove/demo_motore.c` pins the contract with exact numbers on
a 64 KB ceiling: four entries, six touches for the hot one (promoted), six
touches for the one last served 2999 ticks ago (not promoted — served, but
outside the window), one touch for the cold one (not promoted), `ttl` 0 for the
immortal (not counted). Then: the counter says 1, a second call promotes 0, the
promoted key survives a fill up to `MOTORE_ERR_PIENO`, and `save` + reopen finds
it with `ttl` 0. `advance` reports how many it promoted (`promoted`), `audit`
reports the running total.

What it buys is the failure the working memory had in real use: an agent running
for weeks fills its arena, and the notes it keeps *using* are the ones that
stay ephemeral forever — served constantly, and still candidates for eviction
under pressure. With promotion they stop being candidates: the ceiling stops
being a wall for them, and what dies is the cold ephemeral garbage.

## The audit, and what it costs

`motore_audit` counts live entries by walking the arena and compares that
number with the internal counter. Equal → `coherent: true`. Divergent →
`coherent: false`, and you should not trust the data: the counter is the
thing the rest of the code believes, and a stale counter would turn every
"not found" into a lie.

The walk is O(arena), so `audit` and `metrics` are *looking* verbs, not tight
loop verbs. That trade is stated in the tool description the model reads.

## The identity card of a key

`motore_metriche` looks at the whole arena; `motore_carta(m, chiave, klen, &c)`
looks at one key and reports `stato` (absent, alive, expired-but-not-buried),
`ordinata` (sorted region or young), `nato`/`ttl`/`scadenza`, the exact byte
cost (`24 + chiave + valore`), the bytes of its similarity signature, and
`arena_mille`, its share of the live arena.

It is the engine's `OBJECT ENCODING`. Two properties make it trustworthy:
`MOTORE_OK` means *"I looked"*, not *"it exists"* — absence is a value, not an
error — and it is read-only to the point of not incrementing the Bloom probe
counter, because a diagnosis that perturbs what it measures is a bug with a
tutorial attached. The `encoding` verb is its only door.

## The error vocabulary

Zero for done, eight refusals, and they mean what they say:

| Code | Value | Meaning |
| --- | --- | --- |
| `MOTORE_OK` | 0 | done |
| `MOTORE_ERR_MEMORIA` | -1 | allocation failed |
| `MOTORE_ERR_PIENO` | -2 | arena at its ceiling **and** nothing left to sacrifice [I14] |
| `MOTORE_ERR_MANCA` | -3 | key absent, on delete or read-death |
| `MOTORE_ERR_IO` | -4 | the file said no |
| `MOTORE_ERR_FORMATO` | -5 | the bytes on disk are none of `PDB1`, `PDB2`, `DDBP` — or an archive whose seal does not match |
| `MOTORE_ERR_TTL` | -6 | `ttl` beyond the ring's window |
| `MOTORE_ERR_ESISTE` | -7 | `unpack`: the destination file is already there, and it is not touched |
| `MOTORE_ERR_TERMINI` | -8 | `search_text`: more than 64 different words in the query |

## Design borders, kept on purpose

- **Single thread, no locks.** The owner model (one process owns one file)
  makes concurrency a file-level question, not a mutex question.
- **No wall clock.** Every time-dependent behaviour is testable because the
  test moves the clock.
- **No SQL, no schema, no query planner.** Keys are byte strings; ranges are
  prefix ranges.
- **No dependency outside libc/libm.** `strumenti/prova-leggerezza.py` reads the
  binary's sonames on every push and fails if another library appears.
