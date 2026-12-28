# ddbb — technical documentation

These pages describe how ddbb **works**, layer by layer: no teaching path, no
story, no metaphors. If you want the why and the journey, read
[`didattica/`](../didattica/README.md) (Italian) and
[`BENCHMARK.md`](../BENCHMARK.md) (numbers). This folder is the reference
manual: what each piece guarantees, where its edges are, and what it refuses
to do.

**The one-line architecture.** One process owns a `memoria.db` file; a
single-threaded C11 engine keeps it in RAM as a flat arena plus an index of
offsets; the MCP layer speaks JSON-RPC 2.0 over a pipe; the gateway lends the
same engine to several agents over loopback TCP; the prefetcher guesses what
the agent will ask next.

## Read in this order

| Page | What it answers |
| --- | --- |
| [engine.md](engine.md) | How a key is stored, found, expired, and how the derived indexes are rebuilt. |
| [storage.md](storage.md) | The exact bytes of `PDB2` (and the `PDB1` it still reads), the CRC, atomic saves, the WAL, what a crash costs — and the `DDBP` portable archive of `pack`/`unpack` (new in 0.4). |
| [wire.md](wire.md) | The JSON-RPC framing, the methods, the error codes, the `byte_max` budget, and the 0.1 → 0.2 name table. |
| [verbs.md](verbs.md) | Every verb: parameters, returns, limits, one example each. |
| [modes.md](modes.md) | `deterministic`, `trained`, `small`: three catalogues, one db. |
| [prefetch.md](prefetch.md) | The `pre_agent` hook, the trace, the staging file, the honest hit rate. |
| [gateway.md](gateway.md) | One owner, N clients, the port file, the lock, the viewer. |
| [python-client.md](python-client.md) | Install, commands, environment variables, cache, troubleshooting. |
| [registry.md](registry.md) | The MCP registry listing: what `server.json` says and how it is generated. |
| [formal-verification-spike.md](formal-verification-spike.md) | The Lean model of the `DDBP` format: what is proved, what is only compared, and the limits. |
| [memory-recipe.md](memory-recipe.md) | Agent memory that survives an ephemeral sandbox: clear-text seed in git, derived gitignored db, the write→export→diff→commit loop, roundtrip gates, and the honest warnings. |

## Sixty seconds from zero

```bash
git clone https://github.com/SeraFRA/ddbb && cd ddbb
pip install ./python                       # the client only, stdlib only

python -m ddbb --mode small --db memoria.db call remember key=nota/prova value="hello"
python -m ddbb --mode small --db memoria.db call search   query=nota
python -m ddbb --mode small --db memoria.db call open     key=nota/prova
```

The wire speaks English — verbs, arguments, payload keys and error sentences.
The Italian names of 0.1 still work on input as aliases (`ricorda`, `cerca`,
`apri`, and `chiave`/`valore` as arguments), but `tools/list` announces the
English catalogue only; the tables are in
[wire.md](wire.md#migration-01--02).

The client starts `mcp_server` on the file named by `--db`, sends one JSON-RPC
line, prints the answer, exits. Without `--db` the db lives in RAM and dies with
the command, so the three lines above need it. Nothing is
installed as a service; the db is a file you can copy, grep, or delete.

## The files a db owns

A database is not just one file. Five names share a stem:

| File | Who writes it | What it is |
| --- | --- | --- |
| `memoria.db` | the engine, on `save` | the snapshot (`PDB2`), compacted, CRC per record. |
| `memoria.db.wal` | the engine, on every write | the write-ahead log: append-only, replayed on open. |
| `memoria.db.lock` | the owner process | the OS lock that makes "one db, one owner" true. |
| `memoria.db.prefetch` | the hook | the staging area of predictions; a derived file, safe to delete. |
| `memoria.db.porta` | the gateway | the port it actually bound, so clients need no flag. |

The first three are the contract; the last two are conveniences you may delete
while the owner is stopped. A sixth name appears when you ask for it:
`memoria.db.ddbp` (or any name you give `pack`) — the **portable archive**, a
derivative you can transport elsewhere and verify on arrival; it is not part of
the db's contract and the owner never writes it unless you call `pack`.

## The limits, declared in one place

Honest numbers beat hopeful ones. These are hard stops in the code, not
tuning advice:

| Limit | Value | Where it lives |
| --- | --- | --- |
| Arena per db | 256 MiB | `CAPACITA_MAX`: keys, values and headers together; past it the coldest **ephemeral** keys are sacrificed [I14], and only when none is left does it answer `ERR_PIENO` |
| Keys a scan looks at | 65 536 | `search`, the resolution of `open` and the prefetcher; keys beyond it are still served by `get`, `range`, `ask` and `search_text` |
| TTL window | 4 096 ticks | the expiry ring; a larger `ttl` is refused |
| Value size | 4 MiB per JSON line | the wire reader; larger is a protocol error |
| Gateway clients | 16 concurrent | `GATEWAY_CLIENTI_MAX`, loopback only |
| Prefetch predictions per trace | 4 | `PREFETCH_PREDIZIONI_MAX` |
| Prefetch trace ring | 8 192 bytes of trace | `PREFETCH_TRACCIA_MAX` |
| `small` value cap | 128 bytes | fixed by the layer, not a knob |
| `search` confidence | strictly < 1.0 | 1.0 is the exact key's signature |

## What ddbb is not

Written here because every one of these was asked for, and each answer is a
design decision:

- **Not a semantic engine.** Similarity is syntactic: case folding, unified
  separators, substring, one-character typo, positional bigrams, MinHash.
  `search_text` looks inside the notes, but for whole words. Synonyms stay
  out. No embedding model ships in the binary. What we tried, and why it is not
  in: [BENCHMARK.md](../BENCHMARK.md#and-the-models-own-hidden-state-it-helps-but-not-alone).
- **Not a training loop.** `trained` re-weights tokens from judgements
  inside one db's namespace. It is a table of counts, not a neural net, and
  `forget` erases it.
- **Not a warehouse.** 256 MiB of arena, and a search that looks at 65 536 keys,
  is working memory, not a store; the repo, the filesystem, and the git history remain the durable truth. Past the
  ceiling the coldest ephemeral keys are sacrificed; immortal keys (`ttl` 0)
  are never taken without the error saying so [I14].
- **Not heat that survives a restart.** [I14] heat (touches, last touch) lives
  in RAM, not in the record: after a restart every key is cold and the policy
  falls back on age. See [engine.md](engine.md#the-ceiling-a-policy-not-a-wall-i14).
- **Not a server you leave running by accident.** One owner per file [I11]:
  a second process on the same db exits loudly instead of corrupting it.
- **Not SQL.** No joins, no schema, no query planner. Keys are strings, values
  are strings, ranges are prefix ranges.
