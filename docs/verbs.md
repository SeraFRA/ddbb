# Verb reference

Everything a model can call, in one place: parameters, what comes back, and the
limit that bites. Confidence values, truncation flags, and omission counts are
part of the contract, not decoration — a caller may rely on them.

Which verbs exist depends on the mode (see [modes.md](modes.md)):

| Mode | Catalogue |
| --- | --- |
| `small` | 3: `cerca`, `apri`, `ricorda` |
| `deterministico` | 14: `put` `get` `sbircia` `tutto_di` `chiedi` `intervallo` `presente` `del` `avanza` `audit` `salva` `prefetch_stat` `cerca` `dimentica` |
| `addestrata` | 15: the same, plus `giudica` |

`metriche`, `prefill` and `come_vive` are **service verbs**: they answer in
every mode and never appear in `tools/list`. The catalogue a model reads stays
the catalogue of its profile; these doors belong to the bench, the hook and
whoever is looking.

## English aliases

The verbs are Italian. The wire also accepts an English name for each of them,
resolved **before** anything else, so the alias inherits every rule of the
canonical verb:

| Alias | Verb | Alias | Verb |
| --- | --- | --- | --- |
| `search` / `find` | `cerca` | `delete` | `del` |
| `ask` | `chiedi` | `range` | `intervallo` |
| `peek` | `sbircia` | `exists` | `presente` |
| `describe` | `tutto_di` | `advance` | `avanza` |
| `open` / `read` | `apri` | `save` | `salva` |
| `remember` | `ricorda` | `metrics` | `metriche` |
| `write` | `put` | `forget` | `dimentica` |
| `judge` | `giudica` | `encoding` | `come_vive` |

Three rules, and the bench checks all three:

- `search` and `cerca` return the **same bytes** for the same arguments — an
  alias is the verb, not a lookalike;
- `tools/list` never announces an alias: the model's catalogue stays one face,
  because in `small` every advertised word is a token per turn;
- an alias into a verb the profile does not serve inherits the teaching error,
  not a new one: `write` in `small` answers "use `ricorda`", because it maps to
  `put` and `put` has its twin.

An invented English name is still `-32602 tool sconosciuto`: the alias table
widens the vocabulary, it does not swallow typos.

## The cost of each verb

Declared, the way `redis.io/commands` declares `Time complexity`, because
knowing when *not* to call is half the contract. `n` = live keys, `k` =
requested items, `arena` = bytes used.

| Verb | Cost |
| --- | --- |
| `put`, `ricorda`, `get`, `apri`, `del`, `sbircia`, `come_vive` | O(1) |
| `intervallo` | O(log n + k) on the sorted region, plus a linear pass over the young ones |
| `tutto_di` | O(1) for the value, O(log n + k) for the neighbours |
| `chiedi` | O(n) — every live key's signature is compared |
| `cerca` | O(n) for the scan, O(k log k) for the ranking |
| `presente` | one probe per key, up to 256 keys per call |
| `avanza` | O(1) amortised per tick crossed (timing wheel) |
| `salva` | O(arena) to write, O(n log n) to sort on compaction |
| `audit`, `metriche` | O(arena): the [I7] count is a walk, so they are looking verbs, not loop verbs |
| `giudica`, `prefetch_stat`, `prefill` (per item) | O(1) |
| `dimentica` | O(size of the learned table) |

The engine's own microseconds are in [BENCHMARK.md](../BENCHMARK.md): exact
`get` at p50 2.1 µs / p99 2.3 µs on the wire. The cost above is *asymptotic*;
the constant is why a whole turn's memory work fits under a millisecond.

## Writing and reading exactly

### `put` (small: `ricorda`)

Writes a key/value pair, overwriting any existing key.

| Param | Type | Notes |
| --- | --- | --- |
| `chiave` | string | required; namespaced by convention (`in-corso/…`, `nota/…`) |
| `valore` | string | required |
| `ttl` | integer | ticks of life; `0` = forever (default); must be an integer, `> 4096` is refused |

Returns `{chiave, byte, ttl}`. The TTL is inclusive: born at `t` with `ttl T`,
the entry dies when `now >= t + T`. A fraction (`2.5`) or a non-number (`"otto"`)
is refused with the teaching error; `4096` is the ring's window, so a larger
value is a refusal rather than a silent clamp.

### `get` (small: `apri`)

The exact key, or `null`.

| Param | Type | Notes |
| --- | --- | --- |
| `chiave` | string | required |

Returns `{chiave, valore, confidenza: 1.0}`, and `null` on a miss. `1.0` is the
exact key's signature — no other verb ever returns it. In `small`, `apri`
carries two differences: the value is capped at 128 bytes with `byte_totali`
and `troncato` always declared, and a missing key is first *resolved*
permissively (`risolto_da`, `confidenza`) unless `risolvi: false`. A small model
does not make a second hop, so the first answer has to be enough.

### `sbircia`

A preview: the first `byte_max` bytes of a value (1..4096, default 128).

Returns `{chiave, anteprima, byte_totali, troncato}`. The cut is always
declared: the reader knows how much was hidden and can decide whether `get` is
worth it. Measured: 128 bytes instead of 3 640 for the same key.

### `tutto_di`

The whole discovery of one key in a single call: value, size, truncation flag,
absolute expiry tick (`0` = forever), and the **neighbours** — the keys of its
own namespace (the prefix up to the last `/`), itself included, in order, names
only.

| Param | Type | Notes |
| --- | --- | --- |
| `chiave` | string | required |
| `byte_max` | integer | bytes of the value (0..1048576; `0` = no limit) |
| `vicini` | integer | max names (1..64, default 8), plus the true total beyond the cap |

One 242-byte answer replaces three round trips (`get` + `intervallo` +
`scadenza`). Missing key → `null`.

## Asking when you do not remember the name

### `chiedi`

The probable answer: up to `k` (1..8, default 8) entries near the query, each
with its key, its value, and a **declared confidence**.

| Param | Type | Notes |
| --- | --- | --- |
| `query` | string | required |
| `k` | integer | 1..8, default 8 |
| `byte_max` | integer | budget of the whole answer (0 = none) |

Similarity is **syntactic** — positional bigrams plus MinHash — so a typo, a
case change, or a different separator is absorbed and a synonym is not. The
confidence is the Jaccard similarity (0..1) or `1.0` for an exact hit; a low
confidence is an instruction to rephrase, and that is self-correction in one
hop. Values are returned by default; the budget truncates or omits and says
how much.

### `cerca`

The permissive search, and the verb that carried the small-model benchmark.

| Param | Type | Notes |
| --- | --- | --- |
| `query` | string | required; namespace, case, and one typo are tolerated |
| `k` | integer | max names (1..32, default 5) |
| `byte_max` | integer | budget of the answer (0 = none); omitted entries are counted |
| `con_valori` | boolean | bring values (default `true` in `small`, `false` in full modes) |
| `valore_max` | integer | bytes per value (0..4096; default 128; `0` = no value) |
| `modo` | string | `esatta` \| `addestrata`; default is the db's mode |

Returns up to `k` entries, each with `chiave`, `confidenza` (**never 1.0**),
`valore_byte`, plus `valore`/`byte_totali`/`troncato` when values are carried.
Ordering is deterministic: confidence descending, then shorter key, then bytes.
No match → an empty array: honest silence, never a fake tie.

Confidence is `0.950` for a clean substring hit (namespace omitted), around
`0.700` for a one-character typo, and `0.388` for a badly worded query — the
number *is* the warning. In `small` the value cap is a fixed 128 bytes and
`byte_max`/`valore_max` do not exist on the schema; sending them returns the
teaching error.

`modo: "addestrata"` weights tokens with the lexicon learned from judgements
and declares the table version (`indice`). Without judgements the two modes are
identical, and asking `addestrata` of a `deterministico` db is a teaching error.

### `giudica` — trained mode only

Teaches the search whether a key was useful for a query.

| Param | Type | Notes |
| --- | --- | --- |
| `chiave` | string | required |
| `utile` | boolean | required |
| `query` | string | optional; without it the judgement goes to the key's segments (weaker) |

Returns `{giudicato, token, indice}`. The signal stays **inside the key's
namespace**: `secrets/` does not learn from `prodotti/`. The implicit click
(`apri` right after `cerca`) counts on its own. Not present in
`deterministico`: there the memory does not learn, so the verb does not exist.

### `dimentica`

Erases everything the search learned, and deletes the copy on disk. The index
returns to the no-judgement state and the ranking returns to what it was before
learning. It is the privacy verb: a log of judgements is as sensitive as the
keys, and one gesture must be enough.

## Ranges, batches, and counting

### `intervallo`

Every live key in `[da, a]`, in key order, with values — the work a hash index
cannot do.

| Param | Type | Notes |
| --- | --- | --- |
| `da` | string | required |
| `a` | string | required |
| `k` | integer | max pairs (1..64, default 32) |
| `byte_max` | integer | budget of the answer (0 = none) |

Returns the pairs plus the **true total** of matches, even beyond the cap. An
empty prefix trick (prefix + four `0xFF` bytes) turns "all keys starting with
`in-corso/`" into one range: keys are ASCII, which is the declared limit.

### `presente`

Cheap pre-filter, batched: one call, up to **256** keys, one verdict each.

`0` = certainly not there (no false negatives on live keys). `1` = probably
there; a deleted key keeps answering `1` until the next compaction, because
this is a filter, not an index. Use it to decide *whether* a `get` is worth the
round trip.

### `del`

Deletes a key; `MOTORE_ERR_MANCA` if it does not exist. The bytes are tombstoned
immediately (dead bit set, counted) and reclaimed at the next compaction.

## The clock, the audit, the disk

### `avanza`

Moves the engine's clock to the **absolute** tick `adesso` and expires entries
in batch. There is no wall clock inside ddbb: nothing ages unless the caller
moves the clock, which is why TTL behaviour is testable. 20 000 expiries in one
tick cost 0.1 ms.

### `audit`

Contract self-check: counts live entries by walking the arena and compares them
with the internal counter. `coerente: false` means the contract is broken and
the data should not be trusted. O(arena) — a looking verb, not a loop verb.

### `salva`

Writes the compacted snapshot (`PDB1`, CRC per record, atomic tmp+rename),
**64 ms at 50 000 keys**, and truncates the WAL when the snapshot is the db's
own file [W5].

| Param | Type | Notes |
| --- | --- | --- |
| `nome` | string | optional — where to save |

Three cases, and the default is the one you want:

- **no `nome`** → the file this server **owns**. This is the normal case and it
  is why the parameter is optional: a relative name would resolve against the
  working directory of *the server process*, which for a server launched by a
  connector is not the db's folder. That confusion wrote a snapshot into a home
  directory once, while the real db stayed 12 bytes and the prefetcher went
  silent.
- **relative `nome`** → resolved **next to the db**, not in the working
  directory.
- **absolute `nome`** → used as given, so saving elsewhere still works; the WAL
  is not truncated then, because it belongs to a different db.

An in-memory db (no file) with no `nome` gets a teaching error: there is no
default to invent. Details in [storage.md](storage.md).

## The measuring verbs

### `prefetch_stat`

The measurement of the speculative prefetcher: `parcheggiate`, `vive`, `hit`,
`hit_libere`, `hit_indotte`, `morte`, `hit_rate`, `spesa_handle`, `risparmio`,
`risparmio_libero`, `soglia`, `bilancio`. A low `hit_rate` means the speculation
costs more than it saves: the number is honest even when it contradicts the
idea. See [prefetch.md](prefetch.md).

### `metriche`

The arena seen from outside: `arena` (used, capacity, `capacita_max`,
garbage), live entries counted *and* declared with the [I7] verdict, `entries`,
`slots` (entries, tombstones, load factor declared ×10), `bloom` (bits, probes
saved), `tempo` (expired in batch), `ordine` (fence, fence steps), `tick`, and
any declared fault. Read-only: it writes nothing, moves no clock, compacts
nothing. These are **figures, not keys** — names come from `intervallo`, values
from `apri`/`get`.

### `prefill`

The pack of the prefill arm: the keys the model will need this turn, **with
their values**, ready to use with no second hop.

| Param | Type | Notes |
| --- | --- | --- |
| `traccia` | string | required: the text of the agent's turn |
| `byte_max` | integer | budget of the whole payload (0..4096, default 1024; `0` = no limit) |

Predicted, not certain: keys are chosen by the prefetcher from the **syntactic**
similarity of the trace, each with the share of the turn as its confidence
(`0..1`, three decimals — not the exact key's `1.000`, which only appears in the
degenerate case of one live key). A whole entry goes in while it fits; the first
one that does not goes in **truncated and says so**; the rest are omitted.
Maximum **4** entries (they are paid in context), and a key already written in
the trace is deduplicated away. No result → empty entries and `byte 0`, never
an invention. Read-only: it writes nothing, moves no clock, counts no hits.

### `come_vive`

**The identity card of a key** — the analogue of Redis's `OBJECT ENCODING`, for
an engine that has no encodings but has a record. It answers the diagnostic
question `get` cannot: *how does this key live, inside the arena?*

| Param | Type | Notes |
| --- | --- | --- |
| `chiave` | string | required |

```json
{"chiave":"carta/uno","stato":"viva","bloom":true,"tick":1000,
 "dove":"giovane","nato":1000,"ttl":0,"scadenza":0,"firma":true,
 "byte":{"header":24,"chiave":9,"valore":10,"record":43,
         "firma":40,"arena_mille":39}}
```

- `stato` — `viva`, `assente`, or `scaduta_non_sepolta`. The diagnosis *is* the
  answer: a missing key gets its card too, and a key whose TTL has fired but
  whose burial has not happened yet [I3] is visible instead of silently
  vanished.
- `dove` — `ordinata` (the sorted region, which is what makes ranges cheap) or
  `giovane` (written since the last compaction).
- `byte` — `header` 24 + `chiave` + `valore` = `record`: what this key really
  costs, plus `firma` (its similarity signature, in bytes) and `arena_mille`
  (its share of the live arena, per thousand).
- `bloom` — what the filter would answer. On an `assente` key a `true` here is
  the filter being wrong in one of its two documented ways: a false positive
  (0.777 % measured) or a stale filter until the next recomposition [I9]. The
  payload says so in a `nota` instead of hiding it.
- `firma` — whether a similarity signature exists for this key.

Read-only in the strict sense: it moves no clock, writes nothing, and does not
even increment `sonde_risparmiate` — a diagnosis that changed the number it is
meant to help you read would be worse than useless.
