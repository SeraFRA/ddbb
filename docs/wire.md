# The wire

ddbb speaks **MCP** (Model Context Protocol) over **JSON-RPC 2.0**, one JSON
object per line. Nothing else: no SSE, no chunked framing, no length prefix.
A line over **4 MiB** is refused — the wire is not a novel.

```text
client --> {"jsonrpc":"2.0","id":1,"method":"tools/call","params":{...}}  \n
server <-- {"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text",   \n
            "text":"{\"key\":\"nota/prova\"}"}]}}                        \n
```

Two shells speak the same wire: `mcp_server` on stdin/stdout (one client, the
pipe) and `mcp_gateway` on `127.0.0.1` (up to 16 clients, one owner). See
[gateway.md](gateway.md).

## The four methods

| Method | Answer |
| --- | --- |
| `initialize` | protocol version, capabilities, and `serverInfo` — including the **`mode`** of this db |
| `ping` | `{}` |
| `tools/list` | the catalogue of the *current mode*, with JSON Schemas |
| `tools/call` | `{"name": …, "arguments": {…}}` → the verb's payload |

Anything else is `-32601 unknown method`. A request without an `id` is a
**notification**: it is accepted and answered with *silence*, which is the
correct answer, not a dropped message.

The vocabulary is English: the verb names, the argument names, the payload keys
and the error sentences. The names **and the values** of 0.1 are still accepted
**on input** — the names through one table, resolved before anything else, and
the values that are inputs (`MOTORE_MCP_MODO`, `search`'s `mode`) through the
same courtesy — so an old log replays and a remembered habit does not fail.
What comes **back** is always the English spelling: the canonical value is the
one the server answers with, not the one that was sent. The catalogue the model
reads is English only, because in `small` every announced word is a token per
turn. The tables are in [Migration 0.1 → 0.2](#migration-01--02) below.

Where those names live in the source: `filo.h` — `FILO_V_*` for the verbs,
`FILO_A_*` for the arguments, `FILO_K_*` for the payload keys. The server and
every product reader (the visualiser, the whiteboard client, the Python client)
use those constants, so a rename breaks either the compiler or the gate
`strumenti/prova-filo.py`, which asks the real server and refuses a field
nobody emits. The benches stay on literals on purpose: they are the outside
client.

### The greeting carries the promise

```json
{"jsonrpc":"2.0","id":1,"result":{
  "protocolVersion":"2025-06-18",
  "capabilities":{"tools":{}},
  "serverInfo":{"name":"motore-pdb","version":"0.4.2","mode":"deterministic"}}}
```

`mode` is `deterministic`, `trained`, or `small` — chosen **at startup**
(`MOTORE_MCP_MODO`), never per call. A client therefore knows which contract it
bought without spending a round trip on the question. Every `search` answer that
names a mode declares it again, so a log is self-describing.

## The tool result envelope

A verb's payload is a **JSON string** nested inside the MCP envelope:

```json
{"result":{"content":[{"type":"text",
  "text":"{\"key\":\"nota/prova\",\"value\":\"hello\"}"}]}}
```

**The first block is the payload, always.** Claude Code gets a second one: if
`initialize` carries `clientInfo.name` = `claude-code` and the answer is **one whole
note with at least one line break** (`get`, `describe`, `open`, or the `value` of a
write refused with `-32003`), a second text block follows, with the same note as
plain text after the line `value as plain text:`. In JSON a line break is `\n`, and
the model sometimes read `latte\nuova` as "nuova" and wrote it back that way.

Every other client gets one block, as before. It is one name because one was
measured: Mistral Vibe parses the answer with a script and does worse with two
blocks. Lists, truncated values, one-line notes, and replies that would exceed
64 KiB keep one block for Claude Code too.

`isError: true` is added when the *call* failed in a way the model must see as
a failure (dirty argument, verb not in this mode, write refused). Inside the
payload, the verb's own `error` object carries the teaching message. The two
levels are deliberate: transport-level failures and contract-level refusals
should not look alike.

## Error codes

| Code | Meaning here |
| --- | --- |
| `-32700` | the line is not JSON (and the wire is not renounced: the next line is read) |
| `-32600` | invalid request — no `method` |
| `-32601` | unknown method — `{"code":-32601,"message":"unknown method"}` |
| `-32602` | invalid params — unknown tool, dirty argument value, out-of-range batch |
| `-32603` | internal — an allocation fell over while composing the answer |

An invented verb name is `-32602` with `"message":"unknown tool"` at the
transport level: the alias table widens the vocabulary, it does not swallow
typos.

`-32602` is where the pedagogy lives. A dirty argument does not produce
`"invalid"`: it says what was expected, what arrived, and what to do next.

```json
{"error":"the argument 'k' must be an integer 1..32: you sent 2.5",
 "code":-32602}
```

The same style covers the verbs a mode does not serve (the full table is in
[modes.md](modes.md)), and the payload names the remedy in `hint` when the
remedy is a twin verb:

```json
{"error":"the verb 'peek' is not served in this mode: use 'open' (the bounded
 value: the 128-byte cap is already the layer's). tools/list lists the verbs of
 the mode","code":-32602,"hint":"open"}
```

```text
the verb 'save' is not served in this mode and has no twin here: the full
profile is needed (deterministic or trained mode)
```

A verb that failed on the data, not on the call, keeps its own code:
`delete` of an absent key answers `{"error":"missing key","code":-3}`.

Two rules keep this honest. **Lenient parsing, strict syntax**: `k=2.5`,
`k="otto"`, a missing key all produce an error that teaches, and an argument
that is simply absent takes its default — but a malformed JSON line is a
`-32700`, never a guess. And **a silent absence is not an error**: a `get` on
a key that is not there returns `null`, because the model must be able to tell
"nothing" from "something broke".

## The `byte_max` budget

Context is the expensive resource, and the layer — not the model — decides how
much of it a call consumes. Any verb that can return several values accepts a
byte budget:

- `peek`, `describe`, `ask`, `range`, `search`, `prefill` take
  `byte_max` (bytes of the whole answer) and/or `value_max` (bytes per value);
- values that fit go in whole; the first one that does not goes in **truncated,
  and says so** (`truncated: true`, `total_bytes: N`);
- the rest are omitted, and the count is returned (`omitted: N`).

A budgeted answer is never silently smaller than it looks. Measured on 2 261
requests from a live agent, this is what turns a 3 640-byte `get` into a
128-byte preview plus one declared flag — and the model can ask for more.

In the `small` mode there are no budget knobs at all: the cap is a fixed
128 bytes decided by the layer. Sending `byte_max` there returns the teaching
error instead of a knob, because a small model that is offered a knob will turn
it — badly.

## Determinism you can check

Two identical runs on the same db produce byte-identical answers, including
`search`'s ranking (confidence descending, then shorter key, then bytes) and the
whole payload. The bench asserts it: "due run identiche: la stessa classifica,
byte per byte". Nothing in the answer depends on wall time, hash order, or
which process asked first.

## Migration 0.1 → 0.2

The 0.1 spoke Italian; the 0.2 speaks English. **The old names are still
accepted on input**, verbs and arguments alike: they are resolved before
anything else and inherit every rule of the verb they name — same payload, same
limits, same teaching error. What changes is what the server *announces*:
`tools/list` publishes the English catalogue only, so a model is never offered
two words for one door.

### Verbs

| 0.1 | 0.2 | What it does |
| --- | --- | --- |
| `put` | `put` | write a key (unchanged) |
| `get` | `get` | the exact value (unchanged) |
| `sbircia` | `peek` | the bounded preview |
| `tutto_di` | `describe` | value + expiry + neighbours in one call |
| `chiedi` | `ask` | the probable answer with its confidence |
| `intervallo` | `range` | every live key in `[from, to]` |
| `presente` | `exists` | the Bloom verdict, batched |
| `del` | `delete` | delete a key |
| `avanza` | `advance` | move the caller's clock |
| `audit` | `audit` | count live entries, check the counter (unchanged) |
| `salva` | `save` | write the compacted snapshot |
| `prefetch_stat` | `prefetch_stat` | the prefetcher's ledger (unchanged) |
| `metriche` | `metrics` | the arena seen from outside |
| `come_vive` | `encoding` | the identity card of a key |
| `cerca` | `search` | the permissive search |
| `giudica` | `judge` | teach the search (trained mode only) |
| `dimentica` | `forget` | erase what the search learned |
| `apri` | `open` | the exact value, small mode's single reading verb |
| `ricorda` | `remember` | write a key, small mode's writing verb |
| `prefill` | `prefill` | the pack of the turn (service verb, unchanged) |

Three English synonyms are accepted on input as well, for a model that writes
before reading the catalogue: `find` → `search`, `read` → `open`, `write` →
`put`. They are not announced either, and there are no others: a name that is
neither in the catalogue nor in these tables is an unknown tool.

### Arguments

| 0.1 | 0.2 |
| --- | --- |
| `chiave` | `key` |
| `chiavi` | `keys` |
| `valore` | `value` |
| `valore_max` | `value_max` |
| `con_valori` | `with_values` |
| `da` | `from` |
| `a` | `to` |
| `adesso` | `now` |
| `traccia` | `trace` |
| `risolvi` | `resolve` |
| `utile` | `useful` |
| `modo` | `mode` |
| `nome` | `name` |

`vicini`, the name 0.1 documentation gave to `describe`'s neighbour cap, is the
one exception, and what it gets is **not** a teaching error: it is not in the
table above, and the server does not inspect the argument names it does not
know, so a payload carrying `vicini` is **ignored** — `describe` answers with
the default `neighbours: 8`. That is a declared limit, not a behaviour to rely
on: the names that teach are the ones the verb reads (`key`, `byte_max`,
`neighbours`), and anything else is silently left out.

### Payload keys and values

| 0.1 | 0.2 | Where |
| --- | --- | --- |
| `chiave` | `key` | every payload |
| `valore` | `value` | `get`, `peek`, `describe`, items |
| `confidenza` | `confidence` | every fuzzy answer |
| `errore`, `codice`, `suggerito` | `error`, `code`, `hint` | every error payload |
| `nota` | `note` | `encoding` |
| `scritto` | `written` | `put`, `remember` |
| `cancellata` | `deleted` | `delete` |
| `adesso` | `now` | `advance` |
| `salvato` | `saved` | `save` |
| `scadenza` | `expires` | `describe`, `encoding` |
| `troncato`, `byte_totali` | `truncated`, `total_bytes` | every bounded answer |
| `valore_byte` | `value_bytes` | `search` items |
| `risolto_da` | `resolved_from` | `open`'s resolution |
| `omessi` | `omitted` | budgeted lists |
| `totale`, `totali` | `total` | `describe`'s neighbours, `range` |
| `prefisso`, `vicini` | `prefix`, `neighbours` | `describe`'s neighbours |
| `voci` | `entries` | `prefill`'s pack, and the counter in `metrics` |
| `trovate` | `matches` | the neighbours of `describe`, and `ask`, `search`, `range` (`search_text` was born in English, in 0.4.2) |
| `voci_dimenticate` | `entries_forgotten` | `forget` |
| `stato`, `dove`, `nato`, `firma`, `arena_mille` | `state`, `region`, `born`, `signature`, `arena_per_mille` | `encoding` |
| `giudicato`, `token`, `indice` | `judged`, `tokens`, `index` | `judge`, `forget` |
| `parcheggiate`, `vive`, `morte` | `staged`, `live`, `deaths` | `prefetch_stat` |
| `hit_libere`, `hit_indotte` | `hit_free`, `hit_induced` | `prefetch_stat` |
| `spesa_handle`, `risparmio`, `risparmio_libero` | `handle_cost`, `saved_bytes`, `saved_bytes_free` | `prefetch_stat` |
| `soglia`, `bilancio` | `threshold`, `balance` | `prefetch_stat` |
| `usato`, `capacita`, `capacita_max`, `spazzatura` | `used`, `capacity`, `capacity_max`, `garbage` | `metrics`' `arena` |
| `contate`, `dichiarate`, `coerente` | `counted`, `declared`, `coherent` | `metrics`' `live` |
| `voci`, `slot`, `tomb` | `entries`, `slots.total`, `slots.tombstones` | `metrics` |
| `bit`, `sonde_risparmiate` | `bloom.bits`, `bloom.probes_saved` | `metrics` |
| `tempo`, `scadute_batch` | `time.expired_batch` | `metrics` |
| `ordine` (`fino`, `recinto`) | `order` (`sorted_until`, `fence`) | `metrics` |
| `guasto` | `fault` | `metrics` |
| `modo_db` | `db_mode` | `search` |
| `promosse` | `promoted` | `advance` (this call), `audit` (total) |
| `associazioni`, `turno` | `assoc`, `turn` | `audit` |

`promoted` is **new in 0.2** and has no 0.1 spelling: nothing emitted it before
[I15], so there is nothing to accept on input and nothing to migrate — a 0.1
client sees one more key in two payloads and can ignore it.

## Migration 0.3 → 0.4

Two verbs are **born English** in 0.4 — there is no 0.1 spelling to accept, and
no alias is added (aliases exist for the 0.1 names only):

| 0.3 | 0.4 | What it does |
| --- | --- | --- |
| — | `pack` | pack the open db into a portable, verifiable `.ddbp` archive |
| — | `unpack` | verify an archive and create a **new** PDB2 db file (refuses existing/owned destinations) |

New arguments: `archive` (the `.ddbp` file for `unpack`); `name` is reused
from `save`. New payload keys: `packed`, `unpacked`, `file`, `payload_bytes`,
`sha256`, `discarded` (plus the reused `entries` and `tick`). A 0.3 client
simply never calls the two verbs and ignores the new keys if it ever sees
them; `tools/list` of a 0.4 server announces two more verbs in the full modes
(`small` is unchanged: 3 verbs).

### The values, from 0.1 to 0.2

In 0.2 the values moved too. `encoding`'s `state` is `alive` / `absent` /
`expired_unburied` (0.1: `viva` / `assente` / `scaduta_non_sepolta`), and its
`region` is `sorted` / `young` (0.1: `ordinata` / `giovane`): those two are
answers only, so there is nothing to accept on input. Where a value *is* an
input, the 0.1 spelling is accepted and the English one is what comes back: a
db's mode is `deterministic` / `trained` / `small`, the values
`MOTORE_MCP_MODO` takes — and it also takes the 0.1 words `deterministico` and
`addestrata`; and `search`'s `mode` argument is `exact` / `trained`, and also
takes `esatta` / `addestrata`. An old log replays, and the answer never echoes
the old word.

