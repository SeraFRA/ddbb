# Modes: three promises, one db

A ddbb file is the same file in every mode. What changes is **what the layer
admits to serving**, and that is decided once, at startup, because a model pays
for every choice it is offered.

```bash
MOTORE_MCP_MODO=small        mcp_server memoria.db
MOTORE_MCP_MODO=deterministic mcp_server memoria.db     # the default
MOTORE_MCP_MODO=trained      mcp_server memoria.db
```

(`MOTORE_MCP_PROFILO` is the legacy name of the same switch; `=small` is still
understood. The 0.1 spellings `deterministico` and `addestrata` are still
accepted on **input** too — the English one is what the server answers with. A
word the server does not know is not guessed: it falls back to `deterministic`
and says so on stderr.) The choice is announced in
`initialize.serverInfo.mode`, so a client knows which contract it bought before
its first call, and every `search` answer that names a mode repeats it — a log
stays self-describing.

`MOTORE_LESSICO=<file>` is a switch of the same family and the same idea: the
server reads the caller's translations only if the caller declares them, and
without a declaration it uses the bridge the engine derives from the shape of
the words. See [prefetch.md](prefetch.md#what-is-derived-and-what-is-declared).

## `deterministic`

Seventeen verbs, no learning. The same db, the same query, the same answer,
always: similarity is fixed (positional bigrams + MinHash), ordering is
confidence then length then bytes, and `judge` does not exist to move it.

This is the mode to choose when the memory must be auditable: a benchmark
run, a reproducible test, a shared db where "why did it rank that first?"
must have a static answer.

## `trained`

`deterministic` plus one verb and one table.

- **`judge(key, useful, query?)`** records whether a key was useful for a
  query. The signal is stored **inside the key's namespace**, so `secrets/`
  never learns from `prodotti/`.
- The implicit click counts on its own: `open` right after `search` is a
  judgement the user did not have to type.
- The table is a **lexicon of counts** per namespace — which tokens co-occur
  with useful results — not a neural network. It has a version (`index`), and
  `search` declares it, so two runs on the same index produce the same ranking.
- **`forget`** erases the learned table and its copy on disk, returning the
  ranking to exactly where it was before learning. That is the privacy verb.

Without any judgement, `trained` and `deterministic` rank identically. That
equality is a feature: the mode is an *option*, not a quality claim, and asking
`mode: "trained"` of a `deterministic` db is a teaching error, not a silent
downgrade.

## `small`

Three verbs — `search`, `open`, `remember` — for models that cannot afford a
seventh idea at once.

| Difference | Why |
| --- | --- |
| Values come back **with** the search result, capped at 128 bytes | a small model does not make the second hop; the first answer must suffice |
| No budget knobs (`byte_max`, `value_max`) | a knob is an invitation to turn it wrongly: a model once passed `0` believing it switched the value *off* |
| No `mode` argument | with `mode` on the schema, a 3B model asked `mode:"trained"` on 49 of 126 calls — a real cost, per turn |
| `search` resolves a missing namespace and a single typo | this is the whole point of the mode |
| `open` resolves the key itself when the exact name is absent | same reason, with the resolution declared (`resolved_from`, `confidence`) |
| No `save` | the layer owns persistence; `save` has no twin there and says so |

The cap is a **declared** 128 bytes with `total_bytes` and `truncated` always
present, so a model can still say "there is more". The catalogue is not a
reduced view of the full one: it is a different *face*, and the descriptions
are written for it.

## The teaching error is the interface

Asking a `small` db for a verb it does not serve returns the reason **and the
twin**, in `hint`, because the model that got it wrong is the one that has to
recover:

| Asked | Answer |
| --- | --- |
| `get` | "the verb 'get' is not served in this mode: use 'open' (the exact value, with the 128-byte cap decided by the layer)" |
| `peek`, `describe` | "use 'open' — the 128-byte cap is already the layer's" |
| `ask`, `exists`, `search_text` | "use 'search'" |
| `put` | "use 'remember'" |
| `range` | "no ordered range here: this searches the words" |
| `delete`, `advance`, `audit`, `save`, `prefetch_stat`, `forget`, `pack`, `unpack` | "not served in this mode and has no twin here: the full profile is needed" |
| `judge` | "learning lives in the trained mode (`MOTORE_MCP_MODO=trained`)" |

The mapping works in both directions: asking a full db for `remember` answers
"use 'put'", and asking it for `open` answers "use 'get'". The lesson must not
depend on which side of the door you knocked.

## What the modes do *not* change

The file format, the WAL, the lock, the owner rule, the ceiling, the error codes, and the engine's latency. A db written in one mode opens in
another; only the vocabulary of the door changes. That is why the mode is a
startup flag and not a file property.
