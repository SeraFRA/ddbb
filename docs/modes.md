# Modes: three promises, one db

A ddbb file is the same file in every mode. What changes is **what the layer
admits to serving**, and that is decided once, at startup, because a model pays
for every choice it is offered.

```bash
MOTORE_MCP_MODO=small        mcp_server memoria.db
MOTORE_MCP_MODO=deterministico mcp_server memoria.db     # the default
MOTORE_MCP_MODO=addestrata   mcp_server memoria.db
```

(`MOTORE_MCP_PROFILO` is the legacy name of the same switch.) The choice is
announced in `initialize.serverInfo.modo`, so a client knows which contract it
bought before its first call, and every `cerca` answer repeats it — a log stays
self-describing.

## `deterministico`

Fourteen verbs, no learning. The same db, the same query, the same answer,
always: similarity is fixed (positional bigrams + MinHash), ordering is
confidence then length then bytes, and `giudica` does not exist to move it.

This is the mode to choose when the memory must be auditable: a benchmark
run, a reproducible test, a shared db where "why did it rank that first?"
must have a static answer.

## `addestrata`

`deterministico` plus one verb and one table.

- **`giudica(chiave, utile, query?)`** records whether a key was useful for a
  query. The signal is stored **inside the key's namespace**, so `secrets/`
  never learns from `prodotti/`.
- The implicit click counts on its own: `apri` right after `cerca` is a
  judgement the user did not have to type.
- The table is a **lexicon of counts** per namespace — which tokens co-occur
  with useful results — not a neural network. It has a version (`indice`), and
  `cerca` declares it, so two runs on the same index produce the same ranking.
- **`dimentica`** erases the learned table and its copy on disk, returning the
  ranking to exactly where it was before learning. That is the privacy verb.

Without any judgement, `addestrata` and `deterministico` rank identically. That
equality is a feature: the mode is an *option*, not a quality claim, and asking
`modo: "addestrata"` of a `deterministico` db is a teaching error, not a silent
downgrade.

## `small`

Three verbs — `cerca`, `apri`, `ricorda` — for models that cannot afford a
seventh idea at once.

| Difference | Why |
| --- | --- |
| Values come back **with** the search result, capped at 128 bytes | a small model does not make the second hop; the first answer must suffice |
| No budget knobs (`byte_max`, `valore_max`) | a knob is an invitation to turn it wrongly: a model once passed `0` believing it switched the value *off* |
| No `modo` argument | with `modo` on the schema, a 3B model asked `modo:"addestrata"` on 49 of 126 calls — a real cost, per turn |
| `cerca` resolves a missing namespace and a single typo | this is the whole point of the profile |
| `apri` resolves the key itself when the exact name is absent | same reason, with the resolution declared (`risolto_da`, `confidenza`) |
| No `salva` | the layer owns persistence; `salva` has no twin there and says so |

The cap is a **declared** 128 bytes with `byte_totali` and `troncato` always
present, so a model can still say "there is more". The catalogue is not a
reduced view of the full one: it is a different *face*, and the descriptions
are written for it.

## The teaching error is the interface

Asking a `small` db for a verb it does not serve returns the reason **and the
twin**, because the model that got it wrong is the one that has to recover:

| Asked | Answer |
| --- | --- |
| `get` | "not in this profile: use `apri`" |
| `sbircia`, `tutto_di` | "use `apri` — the 128-byte cap is already the layer's" |
| `chiedi`, `presente` | "use `cerca`" |
| `put` | "use `ricorda`" |
| `intervallo` | "ordered ranges are not here: `cerca` finds keys by words" |
| `del`, `avanza`, `audit`, `salva`, `prefetch_stat` | "not served here and no twin: this profile is complete" |

The mapping works in both directions: asking a full db for `ricorda` answers
"use `put`". The lesson must not depend on which side of the door you knocked.

## What the modes do *not* change

The file format, the WAL, the lock, the owner rule, the 65 536-key ceiling, the
error codes, and the engine's latency. A db written in one mode opens in
another; only the vocabulary of the door changes. That is why the mode is a
startup flag and not a file property.
