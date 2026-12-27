# Verb reference

Everything a model can call, in one place: parameters, what comes back, and the
limit that bites. Confidence values, truncation flags, and omission counts are
part of the contract, not decoration — a caller may rely on them.

Which verbs exist depends on the mode (see [modes.md](modes.md)):

| Mode | Catalogue |
| --- | --- |
| `small` | 3: `search`, `open`, `remember` |
| `deterministic` | 17: `put` `get` `peek` `describe` `ask` `range` `exists` `delete` `advance` `audit` `save` `prefetch_stat` `search` `search_text` `forget` `pack` `unpack` |
| `trained` | 18: the same, plus `judge` |

`metrics`, `prefill` and `encoding` are **service verbs**: they answer in
every mode and never appear in `tools/list`. The catalogue a model reads stays
the catalogue of its mode; these doors belong to the bench, the hook and
whoever is looking.

## The vocabulary, and the 0.1 names

The verbs, the arguments, the payload keys and the error sentences are English.
The names of 0.1 are still accepted **on input** — resolved before anything
else, so an old payload inherits every rule of the verb it names: same answer
byte for byte, same limits, same teaching error. `tools/list` announces the
English catalogue only, because in `small` every advertised word is a token per
turn; the migration tables (verbs, arguments, payload keys) are in
[wire.md](wire.md#migration-01--02).

Three rules, and the bench checks all of them:

- `search` and `cerca` return the **same bytes** for the same arguments — an
  input alias is the verb, not a lookalike;
- `tools/list` never announces a 0.1 name: the model's catalogue stays one
  face;
- a 0.1 name for a verb the mode does not serve inherits the teaching error,
  not a new one: `ricorda` in `deterministic` answers "use `put`", because it
  maps to `remember` and `remember` has its twin.

An invented name is still `-32602 unknown tool`: the alias table widens the
vocabulary, it does not swallow typos.

## The cost of each verb

Declared, the way `redis.io/commands` declares `Time complexity`, because
knowing when *not* to call is half the contract. `n` = live keys, `k` =
requested items, `arena` = bytes used.

| Verb | Cost |
| --- | --- |
| `put`, `remember`, `get`, `open`, `delete`, `peek`, `encoding` | O(1) |
| `range` | O(log n + k) on the sorted region, plus a linear pass over the young ones |
| `describe` | O(1) for the value, O(log n + k) for the neighbours |
| `ask` | O(candidates): the index hands over the keys that share a bucket with the query, at most 8 192, and only those signatures are compared |
| `search` | O(n) for the scan (it looks at 65 536 keys at most), O(k log k) for the ranking |
| `search_text` | O(arena): one walk over every live note, all of them. 25 ms at p95 over 10 000 notes of 300 bytes |
| `exists` | one probe per key, up to 256 keys per call |
| `advance` | O(1) amortised per tick crossed (timing wheel) |
| `save` | O(arena) to write, O(n log n) to sort on compaction |
| `pack` | O(arena): one compaction plus one pass for the sha256 |
| `unpack` | O(archive): one verification pass plus one write pass |
| `audit`, `metrics` | O(arena): the [I7] count is a walk, so they are looking verbs, not loop verbs |
| `judge`, `prefetch_stat`, `prefill` (per item) | O(1) |
| `forget` | O(size of the learned table) |

The engine's own microseconds are in [BENCHMARK.md](../BENCHMARK.md): exact
`get` at p50 2.1 µs / p99 2.3 µs on the wire. The cost above is *asymptotic*;
the constant is why a whole turn's memory work fits under a millisecond.

## Writing and reading exactly

### `put` (small: `remember`)

Writes a key/value pair, overwriting any existing key.

| Param | Type | Notes |
| --- | --- | --- |
| `key` | string | required; namespaced by convention (`in-corso/…`, `nota/…`) |
| `value` | string | required |
| `ttl` | integer | ticks of life; `0` = forever (default); must be an integer, `> 4096` is refused |

Returns `{"written":true,"ttl":0}`. The TTL is inclusive: born at `t` with
`ttl T`, the entry dies when `now >= t + T`. A fraction (`2.5`) or a non-number
(`"otto"`) is refused with the teaching error; `4096` is the ring's window, so
a larger value is a refusal rather than a silent clamp.

### `get` (small: `open`)

The exact key, or `null`.

| Param | Type | Notes |
| --- | --- | --- |
| `key` | string | required |

Returns `{"key":"nota/prova","value":"hello","confidence":1.000}`, and `null` on
a miss. `1.000` is the exact key's signature — no other verb ever returns it. In
`small`, `open` carries two differences: the value is capped at 128 bytes with
`total_bytes` and `truncated` always declared, and a missing key is first
*resolved* permissively (`resolved_from`, `confidence`) unless `resolve: false`.
A small model does not make a second hop, so the first answer has to be enough.

### `peek`

A preview: the first `byte_max` bytes of a value (1..4096, default 128).

Returns `{"key":…,"value":…,"total_bytes":N,"truncated":false}`. The cut is
always declared: the reader knows how much was hidden and can decide whether
`get` is worth it. Measured: 128 bytes instead of 3 640 for the same key.

### `describe`

The whole discovery of one key in a single call: value, size, truncation flag,
absolute expiry tick (`0` = forever), and the **neighbours** — the keys of its
own namespace (the prefix up to the last `/`), itself included, in order, names
only.

| Param | Type | Notes |
| --- | --- | --- |
| `key` | string | required |
| `byte_max` | integer | bytes of the value (0..1048576; `0` = no limit) |
| `neighbours` | integer | max names (1..64, default 8), plus the true total beyond the cap |

```json
{"key":"nota/prova","value":"hello","total_bytes":5,"truncated":false,
 "expires":0,"neighbours":{"prefix":"nota/","total":1,"matches":["nota/prova"]}}
```

One 242-byte answer replaces three round trips (`get` + `range` + the expiry).
Missing key → `null`.

## Asking when you do not remember the name

### `ask`

The probable answer: up to `k` (1..8, default 8) entries near the query, each
with its key, its value, and a **declared confidence**.

| Param | Type | Notes |
| --- | --- | --- |
| `query` | string | required |
| `k` | integer | 1..8, default 8 |
| `byte_max` | integer | budget of the whole answer (0 = none) |

Without a budget the answer is the array of items; with one it is the object
`{"matches":[…],"omitted":N}`. Similarity is **syntactic** — positional bigrams
plus MinHash — so a typo, a case change, or a different separator is absorbed
and a synonym is not. The confidence is the Jaccard similarity (0..1) or `1.000`
for an exact hit; a low confidence is an instruction to rephrase, and that is
self-correction in one hop. Values are returned by default; the budget
truncates or omits and says how much.

### `search`

The permissive search, and the verb that carried the small-model benchmark.

| Param | Type | Notes |
| --- | --- | --- |
| `query` | string | required; namespace, case, and one typo are tolerated |
| `k` | integer | max names (1..32, default 5) |
| `byte_max` | integer | budget of the answer (0 = none); omitted entries are counted |
| `with_values` | boolean | bring values (default `true` in `small`, `false` in full modes) |
| `value_max` | integer | bytes per value (0..4096; default 128; `0` = no value) |
| `mode` | string | `exact` \| `trained`; default is the db's mode |

In the `small` profile the announced schema is **exactly** `query` and `k`: the
layer decides the budget (a fixed 128-byte cap per value) and the value always
travels, because a small model does not turn knobs. Sending one of the other
knobs anyway is refused with an error that names it — but the catalog no longer
offers it. An argument the profile announces and then refuses is not a knob, it
is a trap: in the 0.5B benchmark it cost 22 samples out of 48, and the model
never repaired.

Returns up to `k` entries, each with `key`, `confidence` (**never 1.000**),
`value_bytes`, plus `value`/`total_bytes`/`truncated` when values are carried:

```json
[{"key":"nota/prova","value_bytes":5,"confidence":0.950}]
```

With a `byte_max` the answer is the object `{"matches":[…],"omitted":N}`; with
a `mode` argument it also declares `mode`, `db_mode` and the index version
(`index`). Ordering is deterministic: confidence descending, then shorter key,
then bytes. No match → an empty list: honest silence, never a fake tie.

Confidence is `0.950` for a clean substring hit (namespace omitted), around
`0.700` for a one-character typo, and `0.388` for a badly worded query — the
number *is* the warning. In `small` the value cap is a fixed 128 bytes and
`byte_max`/`value_max` do not exist on the schema; sending them returns the
teaching error.

`mode: "trained"` weights tokens with the lexicon learned from judgements and
declares the table version (`index`). Without judgements the two modes are
identical, and asking `trained` of a `deterministic` db is a teaching error.

### `search_text`

Searches **inside** the notes: the words of the query against the key and the
text of every live entry, ranked with BM25. `search` is for the names; this is
for when you do not know how the note was named.

| Param | Type | Notes |
| --- | --- | --- |
| `query` | string | required; up to 64 different words, more are refused |
| `k` | integer | max matches (1..32, default 5) |
| `value_max` | integer | bytes of each excerpt (0..4096; default 128; `0` = no excerpt) |

```json
{"total":1,"matches":[{"key":"n/7","confidence":0.268,
 "excerpt":"we chose 30 seconds because the gateway closes first",
 "offset":40,"truncated":true,"total_bytes":589}]}
```

`total` counts every note that shares at least one word. The `excerpt` is cut
around the rarest word found, starts at byte `offset` of the value and never
splits a UTF-8 character; `get` returns the whole note.

`confidence` is the score divided by the highest score that query could reach:
between 0 and 1, never 1.000. A word that is in no note lowers it. It is low for
a long question, so compare the matches of one answer with each other, not with
a fixed threshold, and not with the confidence of `search`. At equal confidence
the smaller key comes first. No word in common → `{"total":0,"matches":[]}`.

The limits: **whole words only**. No typos, no stems (`renew` does not find
`renewal`), no synonyms. Case is folded, for accented Latin letters too, but
accents count: `perche` does not find `perché`. A script that does not put
spaces between words is matched run by run.

There is no index to keep: every call reads the live notes, so the answer cannot
be stale, and the time grows with the bytes stored. It changes nothing: no heat
[I14], no turn [P13], no lexicon. Not served in `small`
([why it is three verbs](modes.md#small)). Measured against BM25 in
[BENCHMARK.md](../BENCHMARK.md#searching-inside-the-notes-search_text).

### `judge` — trained mode only

Teaches the search whether a key was useful for a query.

| Param | Type | Notes |
| --- | --- | --- |
| `key` | string | required |
| `useful` | boolean | required |
| `query` | string | optional; without it the judgement goes to the key's segments (weaker) |

Returns `{"judged":true,"tokens":1,"index":"7f302c0e"}`. The signal stays
**inside the key's namespace**: `secrets/` does not learn from `prodotti/`. The
implicit click (`open` right after `search`) counts on its own. Not present in
`deterministic`: there the memory does not learn, so the verb does not exist.

### `forget`

Erases everything the search learned, and deletes the copy on disk. Returns
`{"entries_forgotten":N,"index":"…"}`; the index returns to the no-judgement
state and the ranking returns to what it was before learning. It is the privacy
verb: a log of judgements is as sensitive as the keys, and one gesture must be
enough.

## Ranges, batches, and counting

### `range`

Every live key in `[from, to]`, in key order, with values — the work a hash
index cannot do.

| Param | Type | Notes |
| --- | --- | --- |
| `from` | string | required |
| `to` | string | required |
| `k` | integer | max pairs (1..64, default 32) |
| `byte_max` | integer | budget of the answer (0 = none) |

Returns `{"total":N,"matches":[{"key":…,"value":…,"confidence":1.000}]}` — the
**true total** of matches, even beyond the cap — plus `"omitted":N` when a
budget cut the list. An empty prefix trick (prefix + four `0xFF` bytes) turns
"all keys starting with `in-corso/`" into one range: keys are ASCII, which is
the declared limit.

### `exists`

Cheap pre-filter, batched: one call, up to **256** keys in `keys`, one verdict
each, in the same order.

`0` = certainly not there (no false negatives on live keys). `1` = probably
there; a deleted key keeps answering `1` until the next compaction, because
this is a filter, not an index. Use it to decide *whether* a `get` is worth the
round trip.

### `delete`

Deletes a key; `{"error":"missing key","code":-3}` if it does not exist, and
`{"deleted":true}` otherwise. The bytes are tombstoned immediately (dead bit
set, counted) and reclaimed at the next compaction.

## The clock, the audit, the disk

### `advance`

Moves the engine's clock to the **absolute** tick `now` and expires entries in
batch; answers `{"now":N,"promoted":K}`. There is no wall clock inside ddbb:
nothing ages unless the caller moves the clock, which is why TTL behaviour is
testable. 20 000 expiries in one tick cost 0.1 ms.

`promoted` is how many ephemeral keys this same call moved into the durable
register [I15]: an entry touched at least `MOTORE_SOGLIA_PROMOZIONE` times
(default 3) whose last touch is within `MOTORE_FINESTRA_PROMOZIONE` ticks
(default 4096) becomes immortal. Moving the clock is the only moment in which
somebody states what time it is, so the policy rides on it — and a caller who
never calls `advance` never promotes anything, exactly like the TTL. The touches
are counted since the process started
([why](engine.md#the-witness-passes-promotion-i15)).

### `audit`

Contract self-check: counts live entries by walking the arena and compares them
with the internal counter. `{"live":N,"declared":N,"coherent":true,"evicted":N,"promoted":N,"assoc":N,"turn":N}`;
`coherent: false` means the contract is broken and the data should not be
trusted. `evicted` is how many ephemeral entries the ceiling policy has
sacrificed since this process started [I14], and `promoted` how many it has
moved into the durable register [I15]. `assoc` is how many keys the learned
association graph holds, and `turn` how many keys the open turn has collected
so far [P13] — both are diagnostics, and a graph that cannot be looked at
cannot be understood. O(arena) — a looking verb, not a loop
verb.

### `save`

Writes the compacted snapshot (`PDB2`: the clock travels with the data, CRC per
record, atomic tmp+rename), **64 ms at 50 000 keys**, and truncates the WAL
when the snapshot is the db's own file [W5]. Answers `{"saved":true}`.

| Param | Type | Notes |
| --- | --- | --- |
| `name` | string | optional — where to save |

Three cases, and the default is the one you want:

- **no `name`** → the file this server **owns**. This is the normal case and it
  is why the parameter is optional: a relative name would resolve against the
  working directory of *the server process*, which for a server launched by a
  connector is not the db's folder. That confusion wrote a snapshot into a home
  directory once, while the real db stayed 12 bytes and the prefetcher went
  silent.
- **relative `name`** → resolved **next to the db**, not in the working
  directory.
- **absolute `name`** → used as given, so saving elsewhere still works; the WAL
  is not truncated then, because it belongs to a different db.

An in-memory db (no file) with no `name` gets a teaching error: there is no
default to invent. Details in [storage.md](storage.md).

### `pack` — new in 0.4

Packs the **open db** into a portable, verifiable **`.ddbp` archive**: the
engine compacts its own memory (live entries only, canonical key order) and
writes a **deterministic** file — same content, same bytes, same sha256. The
manifest carries the format version, the engine version, the tick, the live
key count and the sha256 of the payload, **sealed** by a second sha256 over
the manifest itself: any flipped byte anywhere is refused on load. Answers
`{"packed":true,"file":…,"entries":N,"payload_bytes":B,"tick":T,"sha256":…}`.

| Param | Type | Notes |
| --- | --- | --- |
| `name` | string | optional — absent = `<db>.ddbp`; relative resolves next to the db |

Declared limits: the db itself is not modified and **the WAL is not
truncated** (the archive is a derivative, never a second source of truth);
**heat does not travel** (a reopen starts as cold as a PDB2 reopen); **the
tick travels** with the file; **the archive contains VALUES, credentials
included** — treat it like the db. Refuses to overwrite the open db file
itself. Full format in [storage.md](storage.md#ddbp-the-portable-archive-packunpack).

### `unpack` — new in 0.4

Verifies a `.ddbp` archive (the whole integrity chain: magic, format version,
manifest seal, payload sha256) and creates a **new db file in native PDB2** —
the archive is transport, the unpacked db is a first-class file. Answers
`{"unpacked":true,"file":…,"entries":N,"tick":T,"discarded":S,"sha256":…}`.

| Param | Type | Notes |
| --- | --- | --- |
| `archive` | string | required — the `.ddbp` file |
| `name` | string | required — the new db file; **must not exist** |

**Refusals, out loud**: destination already exists (the existing file is not
touched of a byte), destination **owned** by another process (one db, one
owner [I11]), archive tampered or not an archive. The new db starts at
**tick = max(the server's current tick, the archive's tick)**; entries
expired in between are dropped and counted (`discarded`). Heat does not
travel; the unpacked file contains VALUES, credentials included.

## The measuring verbs

### `prefetch_stat`

The measurement of the speculative prefetcher: `staged`, `live`, `hit`,
`hit_free`, `hit_induced`, `deaths`, `hit_rate`, `handle_cost`, `saved_bytes`,
`saved_bytes_free`, `threshold`, `balance`. A low `hit_rate` means the
speculation costs more than it saves: the number is honest even when it
contradicts the idea. It only lives on a file db, and says so elsewhere. See
[prefetch.md](prefetch.md).

### `metrics`

The arena seen from outside:

```json
{"arena":{"used":39,"capacity":65536,"capacity_max":268435456,"garbage":0},
 "live":{"counted":1,"declared":1,"coherent":true},"entries":1,
 "slots":{"total":1024,"entry":1,"tombstones":0,"load_factor_x10":7},
 "bloom":{"bits":3072,"probes_saved":0},"time":{"expired_batch":0},
 "order":{"sorted_until":0,"fence":0},
 "index":{"banks_bn":10,"banks_bytes":163840},"tick":1,"fault":false}
```

`arena` (used, capacity, `capacity_max`, garbage), live entries counted *and*
declared with the [I7] verdict (`live`), `entries`, `slots` (entries,
tombstones, load factor declared ×10), `bloom` (bits, probes saved), `time`
(expired in batch), `order` (sorted-until, fence), `index` (the similarity index:
buckets per bank as a power of two, and its bytes [I16]), `tick`, and any declared
fault. Read-only: it writes nothing, moves no clock, compacts nothing. These are
**figures, not keys** — names come from `range`, values from `open`/`get`.

### `prefill`

The pack of the prefill arm: the keys the model will need this turn, **with
their values**, ready to use with no second hop.

| Param | Type | Notes |
| --- | --- | --- |
| `trace` | string | required: the text of the agent's turn |
| `byte_max` | integer | budget of the whole payload (0..4096, default 1024; `0` = no limit) |

Returns `{"entries":[{"key":…,"value":…,"confidence":0.930}],"byte":N,"truncated":false}`.
Predicted, not certain: keys are chosen by the prefetcher from the
**syntactic** similarity of the trace, each with the share of the turn as its
confidence (`0..1`, three decimals — not the exact key's `1.000`, which only
appears in the degenerate case of one live key). A whole entry goes in while it
fits; the first one that does not goes in **truncated and says so**; the rest
are omitted, and `truncated` covers both cuts because the caller's question is
one: is this complete? Maximum **4** entries (they are paid in context), and a
key already written in the trace is deduplicated away. No result → empty
entries and `byte 0`, never an invention. Read-only: it writes nothing, moves
no clock, counts no hits.

### `encoding`

**The identity card of a key** — the analogue of Redis's `OBJECT ENCODING`, for
an engine that has no encodings but has a record. It answers the diagnostic
question `get` cannot: *how does this key live, inside the arena?*

| Param | Type | Notes |
| --- | --- | --- |
| `key` | string | required |

```json
{"key":"carta/uno","state":"alive","bloom":true,"tick":1000,
 "region":"young","born":1000,"ttl":0,"expires":0,"touches":3,"last":1000,
 "signature":true,
 "byte":{"header":24,"key":9,"value":10,"record":43,
         "signature":40,"arena_per_mille":39}}
```

- `state` — `alive`, `absent`, or `expired_unburied`. The diagnosis *is* the
  answer: a missing key gets its card too, and a key whose TTL has fired but
  whose burial has not happened yet [I3] is visible instead of silently
  vanished.
- `region` — `sorted` (the sorted region, which is what makes ranges cheap) or
  `young` (written since the last compaction).
- `byte` — `header` 24 + `key` + `value` = `record`: what this key really
  costs, plus `signature` (its similarity signature, in bytes) and
  `arena_per_mille` (its share of the live arena, per thousand).
- `bloom` — what the filter would answer. On an `absent` key a `true` here is
  the filter being wrong in one of its two documented ways: a false positive
  (0.777 % measured) or a stale filter until the next recomposition [I9]. The
  payload says so in a note instead of hiding it.
- `signature` — whether a similarity signature exists for this key.
- `touches`, `last` — the key's **heat** [I14]: how many times it was read or
  written, and the tick of the last touch. Present only while the key is alive,
  and **volatile by design**: heat lives in RAM, so a restart starts every key
  cold and the ceiling policy falls back on `born`. `save` and `pack` leave it
  as it is.

Read-only in the strict sense: it moves no clock, writes nothing, and does not
even increment `probes_saved` — a diagnosis that changed the number it is
meant to help you read would be worse than useless.
