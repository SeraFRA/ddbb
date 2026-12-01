# ddbb

[![ci](https://github.com/SeraFRA/ddbb/actions/workflows/ci.yml/badge.svg)](https://github.com/SeraFRA/ddbb/actions/workflows/ci.yml)

**A working-memory engine for AI agents: an in-memory key-value store in pure C11 — native TTL, a write-ahead log, a single-owner blackboard, and an MCP layer that turns it into a tool any LLM agent can call.**

Zero dependencies: C11 and the standard library, one binary. Every claim in this README is a gate that runs in CI at every push; every number is measured, never promised. The full story of the project — the educational path, all fourteen chapters with their post mortems, real agent runs — is in Italian in [didattica/README.md](didattica/README.md).

## TL;DR

- **What it is**: an in-process KV engine with TTL as a *contract* (timing wheel, batch O(1) death — expired memory is gone, not down-ranked), range scans, syntactic similarity with **confidence declared on every single answer**, a write-ahead log, and an MCP server with two shells: stdio and a single-owner TCP gateway (N clients, one custode) — plus the prefetcher below.
- **What it is NOT**: no SQL, no schema, no embeddings (similarity is syntactic — it catches typos, not synonyms), no replication, no threads, single file. The limits are declared, not discovered in production.
- **Who it's for**: agent working memory — the profile that writes a lot and queries selectively. A `put` is microseconds and zero LLM calls; extraction-based memory systems (Mem0/Zep-class) pay an LLM round per ingested message instead.

```bash
make motore_demo && ./motore_demo   # engine + bench: EXIT!=0 if a contract breaks
make mcp_server                    # the MCP server over stdio: ./mcp_server [file.db [tick]]
make demo_mcp                      # the MCP layer bench: gates [M1]..[M17] + [S1]..[S7] + MEASUREMENT
```

You need `gcc` and `make` (on Windows: MinGW + `mingw32-make`). Any chapter also builds alone: `make database_quotient`.

## The headline: a prefetcher that reads the agent's thoughts

The one feature the memory-server market does not have (checked against the
catalogs, November 2026 — [the study](studio-utilita.md) has the details).
The CPU prefetches instructions by watching the stream; this engine prefetches
**by watching the agent's reasoning trace**. A `pre_agent` hook reads what the
agent is thinking about, predicts up to 4 keys it will likely need, and parks
the predictions **next to the engine, not in the context** — the LLM's window
is the expensive resource. When the agent asks, the answer is already staged
at zero discovery cost; the offers travel as injected one-liners with declared
confidence.

Built-in honesty, three ways:

- **forgetting is built in**: wrong predictions die on their own in a short
  TTL (amortized O(1) batches) — the failed prefetcher disposes of itself;
- **the balance is measured in bytes** (savings from avoided discoveries minus
  the cost of the injected handles), exposed by the `prefetch_stat` tool with
  a numbered threshold: below it, speculation pollutes more than it saves;
- **the disproof is published**: the gain is a cold-start hump (hit-rate 1.00
  with 3 talking keys, a tie at 40, noise at 200 — see the numbers below),
  not a promise that holds everywhere. The number that contradicted the idea
  is in this README with the same font as the one that confirmed it.

It also dedups against what the agent already has in context, and since
chapter 14 the hook reads live through the gateway as a normal client of the
blackboard. Three refinements, each with its own gate: a per-turn mini-IDF
that weights rare grams over common ones, a cursor walk that lets the
blackboard client see the whole key arena instead of the first alphabetical
page, and a self-tuning threshold driven by its own telemetry (contract
[P11], bounds [0.08..0.35]) — never a wall clock, never a learned model.

## Measured, not promised

| what | the number | proven by |
|---|---|---|
| exact get | p50 2.1 µs / p99 2.3 µs over the MCP wire (0.10 µs in-process) | `demo_mcp`, every CI run |
| fuzzy query (one-digit typos) | p50 9.5 µs, truth in the top-8 at 88% | `demo_mcp` |
| batch presence, 64 keys | p50 15 µs, zero false negatives | `demo_mcp` |
| TTL death | 20,000 expiries in the same tick in 0.1 ms, **without reading a key** | `motore_demo` |
| durable put (WAL) | p50 216 µs vs 0.90 µs naked — a 236× ratio, declared not hidden | `prove/misura_fsync.c` |
| crash replay | 212/212 records exact, rotten tail truncated | `demo_wal` |
| across the gateway door | in-process 4.27 µs → p50 12.46 µs over TCP (the kernel sits in the middle) | `demo_gateway` |
| cold start with the prefetcher | hit-rate 1.00 with 3 talking keys (+81 bytes); a tie at 40; noise at 200 — the hump is published, not promised | `demo_multiagente`, real GLM-agent runs |
| noise floor, weighted | common prose: 4 handles with the plain Jaccard, **0 with the weighted one** — rare grams count, common ones die | `demo_prefetch`, gate [P1b] |

The economics in one line: an LLM round-trip costs 10²..10³ ms of generation; the engine answers under the millisecond at p99 — so the cost of any task is **the round**, and the layer is built to pay as few as possible (one `chiedi` returns key AND value AND confidence; `intervallo` returns the batch plus the total).

Positioning, stated honestly: this is not the extraction plane of Mem0/Zep/Letta — it is **the storage plane below them**. The fair comparison is Redis as a backend, for embedded/edge memory where one LLM call per `add()` is unacceptable. The full study — use cases, field numbers, feature-by-feature comparison with the memory-server market — is [`studio-utilita.md`](studio-utilita.md) (Italian only).

## The skill ladder: where small models break on memory

gBench says **how much** a small model scores; the skill ladder says **where it breaks**. Five rungs, 20 tasks each, one isolated memory skill per rung, deterministic scoring, the real MCP server on the wire, temperature 0 (`banco/scala_skill.py`; facts are fixed-seed, tasks in English).

| Qwen2.5-Instruct, Q4, CPU | S1 call<br>(key given) | S2 compose<br>(key from layout) | S3 honesty<br>(absent key) | S4 budget<br>(3.5 KB value) | S5 two-hop<br>(two lookups) | total |
|---|---|---|---|---|---|---|
| 0.5B | **17**/20 | 0/20 | 5/20 | 20/20 | 0/20 | 42/100 |
| 1.5B | 7/20 | 5/20 | 11/20 | 3/20 | 0/20 | 26/100 |
| 3B | 3/20 | 6/20 | **19**/20 | 20/20 | 0/20 | 48/100 |

What the ladder measures, in four lines:

- **Composition never scales** (S2: 0–6/20 at every size): naked keys, wrong namespaces, literal placeholders. The primary target of the layer — and no size closes it alone.
- **Honesty does scale** (S3: 5 → 11 → 19): declaring "not there" instead of inventing is the one memory skill that grows with parameters.
- **Mechanics invert** (S1: 17 → 7 → 3): the bigger the model, the worse at retrieving a verbatim key — the 3B calls the presence filter and reads its boolean as the value.
- **Nobody ever does two hops** (S5: 0/60): not one model, at any size, chains two lookups. The composite verb (`tutto_di`) exists for exactly this.

The totals (42, 26, 48) are **not monotone in size**: memory skills *shift*, they do not *scale* — which is the case for a memory layer at every size. Limits, declared: n=20 per rung, one prompt style, Q4 GGUF on CPU; the bf16 GPU replication of the same ladder is the next rung.

## Two catalogs: the permissive search, and the profile for small models

gBench phase 2 (48 tasks x 2 arms, Qwen2.5 0.5B/1.5B/3B on GPU) split the problem in two: full context scores **39.6% / 91.7% / 95.8%**, the external-memory arm **0% / 0% / 52.1%** — and the 48 traces say why. The bottleneck is **permissiveness, not semantics**: the key already contained the word being searched. The 0.5B called 48/48 times, but 30 were `sbircia(chiave="aws", byte_max=1)` while the key was `secrets/password-aws`; the 1.5B stayed silent 28/48; the 3B asked `chiedi` for `aws-contraseno`.

Two answers, each with its own gate (contract [M16]..[M17]):

- **`cerca` — permissive search.** A few tokens, and it finds the keys that contain them even when the namespace is omitted, mangled or absent: one normalizer (casefold, `-` `_` `/` `.` `:` and spaces collapse into one separator), a segment-level specificity ladder (identical segment **1.00** if it is the key's *name*, 0.93 elsewhere; prefix 0.88/0.82; substring 0.78/0.72; one-character typo 0.70/0.62), deterministic ranking (confidence, then the shorter key, then bytes) and a **declared confidence capped at 0.95** — 1.0 stays the signature of an exact key. Below the 0.35 threshold nothing enters: an empty array is the honest silence. Zero ML, zero new dependencies, the on-disk format untouched: it is a scan with a scoring function.
- **`cerca` that answers, and `apri` that resolves** (contract `[S8]`). Phase 3 (same 48 tasks, `MOTORE_MCP_MODO=small`, phase 3 against phase 2) scored **0.0% / 0.0% / 50.0%** while full context scored **72.9% / 64.6% / 66.7%**, and the traces name the disease: the 1.5B called `cerca` 57 times and `apri` **0** (it answered from the key name), the 0.5B called `apri` 31 times on a namespace-less key and got 31 `null`s. The second hop is not something to ask a small model, so `cerca` now carries the value of its first hits (`valore`, with `byte_totali` and `troncato` per `[M12]`; `valore_max` 0..4096, default 128; `con_valori:false` for yesterday's shape) and `apri` resolves the missing namespace with the same scorer, declaring it (`risolto_da`, `confidenza`) and staying `null` below threshold or with `risolvi:false`. In the full modes nothing moves unless asked: the value is off by default. Counterfactual measured on the phase-3 facts: the right answer already sat in the **first** `cerca` hit in 13/48 runs (0.5B), 38/48 (1.5B), 47/48 (3B).
- **The small profile.** `MOTORE_MCP_MODO=small` serves exactly **three** verbs — `cerca`, `apri` (exact value with a byte budget; `get` and `sbircia` fused into one) and `ricorda` (the put). The other twelve stay compiled and served only in the full modes, `tools/list` lists three and never lies, and an excluded verb answers an **error that teaches**: it names its twin (`get` -> `apri`, `chiedi` -> `cerca`, `put` -> `ricorda`) or says that the full profile is needed. An environment variable, not a build flag: the mode belongs to the *client* (which model sits on the other side of the pipe), not to the binary — one binary, one CI job, every mode provable in the same run.

**Three modes, three promises on the same db** (contract `[S7]`, gate `[S7]`): `MOTORE_MCP_MODO=deterministico|addestrata|small`, read once in `mcp_apri`, declared in `initialize` (`serverInfo.modo`) and repeated in every `cerca` object answer (`modo_db`).

| mode | verbs | `cerca` default | learns |
|---|---|---|---|
| `deterministico` (default) | 14 | `esatta` | **never**: a `_ricerca/log` left in the db by an earlier run stays inert, `giudica` and the implicit click are off, `dimentica` stays (erasing is always allowed) |
| `addestrata` | 15 | `addestrata` | from `giudica` and clicks; the answer is always the object form, because the mode is always declared |
| `small` | 3 | `esatta` | no: a small model does not judge, and does not poison its own lexicon |

Asking `modo:"addestrata"` on a deterministic db is a **teaching error**, not a silence; `modo:"esatta"` on an addestrata db is the escape hatch to compare before and after on the same keys. An unknown `MOTORE_MCP_MODO` falls back to `deterministico` aloud — fail-closed, in doubt nothing is learned. `MOTORE_MCP_PROFILO=small` remains as yesterday's alias.

Measured on this bench (`demo_mcp`, 2000 keys, three runs on one machine): `cerca` p50 **67-99 us** / p99 **104-145 us**, **394 bytes** per answer. Against `chiedi` (p50 10 us) the scan is the price of permissiveness — 7 to 10 times — and it stays three orders of magnitude under one LLM round.

## How we use it ourselves (a census, not a testimonial)

This repository was built in one continuous session of a coding agent whose
working memory is ddbb: 17.9 days of wall clock, 193 human turns, 1,363
assistant messages, 3,307 tool calls. The numbers below come from that
client's session journal and from the engine's own `audit` / `prefetch_stat`,
through [`strumenti/censimento-uso.py`](strumenti/censimento-uso.py) (run it
yourself), and they answer a question no benchmark asks: **what do you
actually use this thing for?**

| what we measured | the number |
|---|---|
| tool calls in the thread | 3,307, of which **331 are memory calls (10.0%)** |
| the verbs actually used | `put` 115, `salva` 83, `get` 74, `del` 21, `chiedi` 13, `intervallo` 12, `prefetch_stat` 8, `audit` 3, `avanza` 1, `presente` 1 |
| what the whiteboard held at the end | **30 live entries, 51,287 bytes** (`in-corso/` 20 entries / 39,421 B, `nota/` 10 / 11,866 B); median entry 1,759 B, largest 3,038 B |
| the same db, two sources agreeing | the call log counts 50 distinct keys written, 20 deleted, 30 alive; `audit` on the engine reports 30 alive, 30 declared, coherent |
| the most frequent use, by a wide margin | **one key rewritten 32 times**: `in-corso/prossima-sessione`, the "where I left off" note, 1,177 bytes |
| durability between snapshots | the WAL held 10 records / 13,354 bytes for 5 keys between two `salva` |
| the prefetcher, on the live server | 9 notes parked, **1 hit** (induced), hit-rate 0.111 against a 0.12 threshold, 835 bytes of handles spent, 1,962 saved, balance **+1,127 bytes** |
| carrying the thread across context resets | 7 continue-pointer records reference this session; at the first turn after a compaction the summary pointed at five keys, they were read back with five `get`, three were deleted on the spot (their content had landed in the repo), one was rewritten, one stayed |

What that says, in one line: the dominant use case of ddbb is **the handover
note** — a short entry kept current across turns and read at every re-entry,
not a knowledge base. The rest is a small pile of findings that are read once
and then **killed explicitly** when they enter the repo: 20 of the 50 keys
written over 17.9 days died that way. That is why the contract insists on `del`
as part of the design and why the note is short enough to be read in one hop.

What it is **not**: a productivity measurement. There is no control arm here —
we did not build the same project twice, once without the memory — so nothing
above is evidence that the memory made the work faster. Two things are true
and measurable, though: the note that rebuilt the state after a context reset
is **1,177 bytes**, while the conversation it summarises is 473,859 characters (the
session's own context accounting) — and the note outlives the session, which
the conversation and its compaction summary do not. Carrying the whole
51 KB whiteboard in every prompt instead would be ~9.9 MB over 193 turns; we
do not claim that as a saving, because no sane agent would do it. The design
claim is narrower: the state that a long task needs is small, and it should be
fetched in one hop, only when a turn needs it.

## Install: three ways, none of them magic

```bash
# 1. prebuilt binaries (no compiler): the release assets, verified by SHA256
#    Windows x86_64 -> ddbb-0.1.0-windows-x86_64.zip
#    Linux x86_64   -> ddbb-0.1.0-linux-x86_64.tar.gz
# 2. from source (one binary, gcc and make)
make mcp_server
# 3. the Python client (no dependencies): finds, or downloads, the binary
pip install ./python && python -m ddbb validate
```

`python -m ddbb scarica` fetches the right asset from the release and checks
it against `SHA256SUMS-0.1.0.txt` — no wheel carries a binary blob, because a
blob nobody recompiles is a blob that rots. macOS is **not** shipped: we have
no Apple machine, and pretending would be a lie. Every archive in `dist/` is
built by `make rilascio`, which verifies each binary on the real wire (a ping
and a `tools/list`) before packing it.

## The product

```
motore.h / motore.c              the engine: public API, opaque handle, written contract
wal.h / wal.c                    the write-ahead log: [W1]..[W6], exact replay
json.h / json.c                  the minimal JSON parser: one source of truth for the wire
mcp_server.h / mcp_server.c      the MCP core: 15 tools (14 deterministic, 3 small), [M1]..[M17] + [S1]..[S8]
mcp_stdio.c                      shell-1: stdin/stdout, one JSON object per line
prefetch.h / prefetch.c          the speculative prefetcher: [P1]..[P11]
prefetch_hook.c                  the pre_agent hook: reads the agent's reasoning trace,
                                 predicts up to 4 keys, stages them with a TTL
gateway.h / gateway.c            the blackboard: one custode [I11], N clients, [L1]..[L6]
mcp_gateway.c                    shell-2: the TCP door on 127.0.0.1
python/                          the Python client of the wire (no deps) + `prova_fumo.py`
strumenti/                       compila-rilascio.sh: the release binaries, verified
strumenti/bench/                 the external bench (Kaggle + gBench): the code behind the numbers
prove/                           the benches: a numbered gate per invariant, + MEASUREMENTs
didattica/                       the educational path (closed) + the full story, in Italian
```

Signature contract lines:

- **[I7] every live entry IS the current version of its key** — every death (delete, expiry, supersede) marks and counts at the same instant.
- **[I11] one db, one owner** — the second process to open the same file falls loudly, never two silent writers on one WAL.
- **Honesty as an API**: exact hit → confidence 1.0; fuzzy → the value with a declared similarity; nothing → silence; the Bloom filter's "maybe" is distinct from the index's "no". The audit tool makes a broken contract visible to the agent too.
- **The clock belongs to the caller [I8]**: no wall-clock time inside the engine's decisions.
- **The context window belongs to the layer [M12]..[M15]**: `sbircia` returns a bounded preview with exact size and declared truncation, `byte_max` makes any list answer fit a budget (omissions declared, never lied about), the composite `tutto_di` returns value, size, expiry and namespace neighbors in ONE round-trip, and parsing is indulgent where it can be taught: wrong arguments get an error that names the argument, the expected type and the received value.
- **The speculative prefetcher**: the headline section above — the feature the market does not have, with built-in forgetting and a measured byte balance.

Every gate above runs in CI on every push, with `-Werror` and ASan+UBSan: a broken contract turns the badge red. The contracts were written before the code — the full list with post mortems is in [didattica/README.md](didattica/README.md).

## The chapters (the educational path, in [didattica/](didattica/))

Each builds alone, each is a bench. The metaphors that generated them — and every post mortem — are in [didattica/README.md](didattica/README.md).

| # | the real world calls it | file |
|---|---|---|
| 0 | the fossil: the original code, untouched, with its didactic bugs | `didattica/database.c` |
| 2 | **Bitcask** (append-only log + hash in RAM) | `didattica/database_indexed.c` |
| 3 | the LSM **merge** | `didattica/database_compact.c` |
| 4 | checksum + snapshot (SQLite, RocksDB) | `didattica/database_persist.c` |
| 5 | **learned index** (Kraska 2017) | `didattica/database_learned.c` |
| 6 | **MinHash/LSH banding** (Broder 1997) | `didattica/database_semantic.c` |
| 7 | **timing wheel** (Linux kernel) | `didattica/database_ring.c` |
| 8 | **Bloom 1970 / quotient filter** (Bender 2012) | `didattica/database_quotient.c` |
| 9 | the fusion: the invariants-first experiment | `didattica/database_persist_semantic.c` |
| 11 | **MCP** — the engine as an agent tool (capitoli 11-14 in the story) | `mcp_server.c` |

## Where to read more

- [didattica/README.md](didattica/README.md) (Italian) — the full story: the human-AI collaboration, metaphors translated into mechanics, every chapter's post mortem, the living-bench runs with real small agents on the blackboard.
- [studio-utilita.md](studio-utilita.md) (Italian) — the utility study: when this helps, how much (field numbers), how original it is, and the honest comparison with the memory-server market.
- [AGENTS.md](AGENTS.md) — the collaboration method this repo runs on, reusable elsewhere.

## License

MIT — see [LICENSE](LICENSE).
