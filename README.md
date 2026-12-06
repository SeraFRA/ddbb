# ddbb

[![ci](https://github.com/SeraFRA/ddbb/actions/workflows/ci.yml/badge.svg)](https://github.com/SeraFRA/ddbb/actions/workflows/ci.yml)

**Working memory for AI agents, in C11 you can read.** An in-memory key-value
store where TTL is a contract, a write-ahead log inks every put, one owner
holds the db, and an MCP layer turns it into tools an agent calls: fifteen
verbs, or **three** when the model is small. Zero dependencies — C11 and
libc, one binary.

Two claims, both falsifiable:

- **The context window is the expensive resource, so the memory decides what
  enters it — not the model.** A `pre_agent` hook reads the agent's reasoning
  trace, predicts the keys it will need, and parks them *next to* the engine;
  what enters the prompt is a bounded preview with its exact size and a
  declared truncation. A 3.5 KB value never lands in a 4 KB window by
  accident.
- **On a small model, memory in front of the door beats the full context: 113
  of 120 tasks against 61, paired, p < 1e-5, with a seed chosen in advance.**
  The same memory behind the door — as tools the model must call — solves 88.
- **Our own benchmark first said the external memory loses: 0% against a full
  context's 72.9% and 64.6%.** We published that, read the 48 transcripts to
  find the reason — the models never made the second hop — changed the
  contract, and finally found that **our scorer was the bottleneck too**: a
  literal string match counted "January 14, 2027" wrong against `2027-01-14`.
  With dates read in any format: **45.8% / 89.6% / 91.7%** against a full
  context's **79.2% / 83.3% / 91.7%**.

```bash
# the Python client has no dependencies: it finds the binary, or downloads it
pip install ./python
python -m ddbb validate                 # the binary answers: ping + verb list
python -m ddbb --modo small tools       # what a small model actually sees: 3 verbs
python -m ddbb --modo small --db memoria.db call apri chiave=nota/prova
```

Prefer C? Same thing, one binary, no dependencies:

```bash
make mcp_server && ./mcp_server     # the MCP server on stdio, one JSON object per line
make motore_demo && ./motore_demo   # engine + bench: EXIT != 0 if a contract breaks
make demo_mcp && ./demo_mcp         # the layer bench: every gate, every measurement
make ddbb_ui && ./ddbb_ui --prova --html prova.html   # the viewer: one page, no deps
# the live db, rewritten every 2 s, the page reloads itself — no HTTP server:
make mcp_gateway && ./mcp_gateway memoria.db       # prints 127.0.0.1:PORT
./ddbb_ui --gateway PORT --html rapporto.html --ogni 2
```

The C path needs `gcc` and `make` (Windows: MinGW + `mingw32-make`); the
Python one needs a `python` and nothing else. Every claim below is a gate
running in CI at every push, with `-Werror` and ASan+UBSan: a broken contract
turns the badge red. The story behind it — fourteen chapters, metaphors turned
into mechanics, every post mortem — is in Italian in
[didattica/README.md](didattica/README.md).

## TL;DR

- **What it is**: an in-process KV engine with TTL as a contract (timing wheel,
  batch O(1) death: expired means gone, not down-ranked), range scans,
  syntactic similarity with **confidence declared on every answer**, a
  write-ahead log, and an MCP server with two shells — stdio, and a
  single-owner TCP gateway where N clients share one blackboard.
- **What it is not**: no SQL, no schema, no embeddings (similarity is
  syntactic: it catches typos, not synonyms), no replication, no threads, one
  file. Our machines are Linux and Windows: the macOS arm64 binaries are
  built and verified by CI, not by us.
- **Who it's for**: agent working memory — a lot of writes, selective reads, a
  small window. A `put` is microseconds and zero LLM calls; extraction-based
  memory pays an LLM round per ingested message.
- **Where it differs**: the prefetcher (nobody in the market has one), and the
  fact that every limit here was measured before it was written down.

## The prefetcher: the memory reads the agent's thoughts

A CPU prefetches instructions by watching the stream; this engine prefetches
**by watching the agent's reasoning trace**. The hook predicts up to four keys
and stages them with a short TTL. Built-in honesty, three ways: wrong
predictions die on their own; the balance is measured **in bytes** (savings
minus the cost of the injected handles, with a numbered threshold below which
speculation pollutes more than it saves); and the disproof is published — the
gain is a **cold-start hump** (hit-rate 1.00 with 3 talking keys, a tie at 40,
noise at 200), not a law.

## Measured, not promised

| what | the number | proven by |
|---|---|---|
| exact get | p50 2.1 µs / p99 2.3 µs over the MCP wire (0.10 µs in-process) | `demo_mcp` |
| fuzzy query, one-digit typos | p50 9.5 µs, truth in the top-8 at 88% | `demo_mcp` |
| TTL death | 20,000 expiries in one tick in 0.1 ms, **without reading a key** | `motore_demo` |
| durable put (WAL) | p50 216 µs vs 0.90 µs naked — a 236× ratio, declared not hidden | `prove/misura_fsync.c` |
| crash replay | 212/212 records exact, rotten tail truncated and counted | `demo_wal` |
| across the gateway door | 4.27 µs in-process → p50 12.46 µs over TCP | `demo_gateway` |
| prefetcher noise floor | common prose: 4 handles with plain Jaccard, **0 weighted** — rare grams count, common ones die | `demo_prefetch` [P1b] |

An LLM round costs 10²..10³ ms; the engine answers under a millisecond at p99.
So the cost of any task is **the round**, and the layer exists to pay as few as
possible: one call returns key *and* value *and* confidence.

## The uncomfortable result, and what it changed

gBench, 48 tasks per arm, three Qwen2.5 models on a T4, both arms on the same
tasks (48/48 pairs verified by gold answer). The first run hurt:

| accuracy | 0.5B | 1.5B | 3B |
|---|---|---|---|
| full context (the notes in the prompt) | 72.9% | 64.6% | 66.7% |
| ddbb, before the fix | 0.0% | 0.0% | 50.0% |
| **ddbb, after the fix** | **35.4%** | **64.6%** | **85.4%** |

Two rulers, both published, because the difference is the finding. The bench
scores with a literal match (`gold in answer`); a date, though, has many
spellings, and a model that answers "January 14, 2027" has answered
`2027-01-14` correctly. The same runs, rescored with dates read in any format
([`strumenti/bench/ripunteggia.py`](strumenti/bench/ripunteggia.py)):

| accuracy | 0.5B | 1.5B | 3B |
|---|---|---|---|
| full context, literal | 72.9% | 64.6% | 66.7% |
| full context, dates read | 79.2% | 83.3% | 91.7% |
| **ddbb, literal** | 35.4% | 64.6% | 85.4% |
| **ddbb, dates read** | **45.8%** | **89.6%** | **91.7%** |

With the literal ruler the story was "the memory beats a full context at 3B,
p = 0.006". With a ruler that accepts a date in prose that win is a **tie**
(44/48 both), and the 1.5B goes from a tie to a nominal lead (43/48 vs 40/48,
p = 0.27, not significant). Both numbers stay here, because we cannot publish
the one that flatters us and hide the ruler that produced it. Three verbs, no
notes in the prompt, no fine-tuning.

*(The "dates read" row changed on 3 December, upward: the ruler itself had a
bug — abbreviated month names were shifted by one, so `may` was read as June.
Fixed at the source in [`banco/righello.py`](banco/righello.py), guarded by
[`strumenti/prova-righello.py`](strumenti/prova-righello.py). The story is in
[`didattica/post-mortem.md`](didattica/post-mortem.md).)*

**The other axis: what it costs to read.** Accuracy is half the claim. The other
half is how much context an arm burns to get there — the question a machine with
a 4k window actually asks. Same runs, the bytes the model really read: the
prompt plus every tool round, re-sent at each round the way an API bills it,
counted from the recorded messages by
[`strumenti/bench/consumo.py`](strumenti/bench/consumo.py). The currency is
**bytes, not tokens** (the bench does not record prompt tokens per sample; same
text, same model, so it is a fair proxy and not an invoice).

| phase 5, bytes per **solved** task | 0.5B | 1.5B | 3B |
|---|---|---|---|
| full context | 5,338 | 5,071 | 4,610 |
| **ddbb** | **2,250** | **2,084** | **2,345** |
| saving on the same tasks ddbb solves | **+62%** | **+54%** | **+48%** |
| worst single task (the window you need) | 994 | 1,523 | 3,400 |

Two reserves, both measured rather than argued. **In phase 4 — before `[S9]`
took the knobs out of the small face — the 3B spent 64% MORE than a full
context** (6,761 bytes per task, 126 tool calls): an arm that chatters is not an
economical arm, and that is the second reason `[S9]` exists. And the peak is not
the median: on the 3B the worst task still needs 3,400 bytes, only 20% below the
full-context ceiling. The count excludes the tool schemas, which travel with
every request but are not in the records: the real saving is slightly smaller
than the one printed.

The transcripts named the cause, and it was not "semantics": the models never
made the **second hop**. The 1.5B searched 57 times and opened the found key
**zero** times (it answered from the key name); the 0.5B opened a
namespace-less key 31 times and got 31 `null`s. So the search now carries the
value of its first hits, and opening resolves the forgotten namespace by
itself, declaring it (`risolto_da`, `confidenza`) and staying `null` below
threshold — silence rather than invention. Contract `[S8]`. The counterfactual
was measured before the fix and called it: the right answer already sat in the
**first** search hit in 13/48 runs (0.5B), 38/48 (1.5B), 47/48 (3B) — and after
the fix the value arrived in 30/48, 45/48, 48/48 of the samples.

One thing the fix did not cure: the 3B still passes an argument the small
profile does not accept (`modo: "addestrata"`), 49 times out of 126 calls. The
teaching error names the reason and it retried — it scores 85.4% while doing
it. A model fighting the catalog is a real cost, and it is in the numbers.

The skill ladder says the same from another angle — 20 tasks per rung, real MCP
server on the wire, temperature 0:

| Qwen2.5 Q4, CPU | call<br>(key given) | compose<br>(key from layout) | honesty<br>(absent key) | budget<br>(3.5 KB) | two hops | total |
|---|---|---|---|---|---|---|
| 0.5B | **17**/20 | 0/20 | 5/20 | 20/20 | 0/20 | 42/100 |
| 1.5B | 7/20 | 5/20 | 11/20 | 3/20 | 0/20 | 26/100 |
| 3B | 3/20 | 6/20 | **19**/20 | 20/20 | 0/20 | 48/100 |

Composition never scales. Honesty does (5 → 11 → 19). Mechanics invert: the
bigger the model, the worse at fetching a verbatim key. And **nobody ever does
two hops** (0/60) — which is why the composite verb exists.

## The pack: memory in front of the door

The tools are one way to serve a memory: the model asks. The other is to have
the answer already in the prompt — the `prefill` service verb (`[M18]`) returns
the keys the turn will need, and the harness pastes them in. It is the same
predictor as the `pre_agent` hook, on the same wire, and it exists because of
the number above: **nobody does the second hop** (0/60), so making the model
call twice is a tax, and a tax that grows with how much the model has to know.

Two runs decided this. Phase 8 put five arms on three models, 48 tasks each,
100 notes in play; phase 9 repeated it on the 0.5B with **120 tasks and a fresh
seed** (`777`, chosen before seeing any number) because at 48 tasks the paired
comparison had the power of a coin toss (0.39). The second run, which is the one
that decides:

| 0.5B, 120 tasks, seed 777 | accuracy | solved | paired vs `prefill` |
|---|---|---|---|
| full context (all 120 notes in the prompt) | 50.8% | 61/120 | **56 / 4**, p < 1e−5 |
| `ddbb` — two verbs, the model asks | 73.3% | 88/120 | **31 / 6**, p = 0.00004 |
| `ddbb-mini` — one verb | 31.7% | 38/120 | 3 / 53, p < 1e−5 |
| **`prefill` — the pack, no tools** | **94.2%** | **113/120** | — |
| `prefill+tools` — the pack and the verbs | 87.5% | 105/120 | 6 / 14, p = 0.115 |

Every pair is the same question answered five ways, gold verified identical on
120/120 tasks, and the counts are discordant pairs with their exact McNemar p —
not a percentage difference, because a percentage of 120 tasks hides where the
difference lives.

Three things this says, and one it does not:

- **The pack beats the full context on a small model, and it is not luck.**
  56 tasks won against 4 lost, with a seed chosen in advance.
- **It beats the tools too**, and the gap widened when the bench got harder
  (11/3 in phase 8, 31/6 here): the call is a tax, and the tax grows with the
  number of notes the model must juggle.
- **The advantage scales with the facts.** With 100 notes the pack was +12.5
  points over a full context; with 120 it is +43.3, because a full context gets
  worse as the memory grows while the pack costs a steady **165 bytes per solved
  task** against 10,160 — a 97% saving at equal tasks. This is a property of the
  *shape*, not of the model: the memory wins when the memory does not fit.
- The absolute numbers of phase 9 are **not** comparable with phases 5–8 (seed
  and task count both change), and the full-context arm falling from 79.2 to
  50.8 is partly the fixture getting noisier. It is the regime the product
  serves, declared rather than glossed.

And the fourth arm settles `[S10]`: **one verb does not hold** (3 discordant
pairs against 53). `cerca` carries the value already, and yet the 0.5B drops
from 88 to 38 solved tasks without `apri` — a catalog is a ladder, not a weight.

The paper trail — the criterion, the falsification of C1, the run that measured
an artefact before it measured the pack — is in
[`didattica/preregistrazione.md`](didattica/preregistrazione.md).

## Three verbs when the model is small

`MOTORE_MCP_MODO=small` serves exactly `cerca`, `apri`, `ricorda`. The other
eleven stay compiled; `tools/list` lists three and never lies; an excluded verb
answers an **error that teaches** its twin (`get` → `apri`, `chiedi` → `cerca`,
`put` → `ricorda`). An environment variable, not a build flag: the mode belongs
to the client.

One verb is nobody's must-see: `prefill` is a **service verb** (`[M18]`) — the
bench calls it to build the pack, it answers in *every* mode, and it is listed
in *none*. A catalog that hid a verb the model could call would be the lie
`[M17]` forbids; this one hides only the harness's own door.

Two use cases, two catalogs (`[S9]`): the mode is chosen at **startup**, so a
profile must not advertise what it does not have. In `small`, `cerca` shows a
schema without the `modo` argument and a description that never mentions
training; if a model sends `modo` anyway it gets an error naming where the
choice happens (the server's startup). The measurement that forced this: in
phase 4 the 3B asked for `modo:"addestrata"` **49 times out of 126 calls** while
the schema advertised it — the teaching error saved the run, the wasted turns
are still in the numbers.

The budget knobs follow the same rule (`[S9]`): `valore_max` and `byte_max`
are gone from `cerca` and from `apri`, because `valore_max: 0` means "no
value" while `byte_max: 0` means "no limit" — two opposite polarities in one
schema are a footgun, not a knob, and a model did send that `0`. In `small`
the budget is the layer's decision: a fixed **128-byte ceiling**, always
declared (`byte_totali` and `troncato` are never omitted); a client that sends
a knob anyway gets the same teaching error — one policy for the whole face.
The full profile keeps all three knobs, advertised and working.

| mode | verbs | `cerca` default | learns |
|---|---|---|---|
| `deterministico` (default) | 14 | `esatta` | **never** — a stale lexicon stays inert |
| `addestrata` | 15 | `addestrata` | from judgments and clicks, lexicon version in every answer |
| `small` | 3 | `esatta` | no: a small model does not judge, and does not poison its lexicon |

## How we use it ourselves (a census, not a testimonial)

This repository was built in one continuous session of a coding agent whose
working memory is ddbb: 17.9 days, 193 human turns, 3,307 tool calls. Numbers
from the client's session journal and the engine's own `audit` /
`prefetch_stat`, through
[`strumenti/censimento-uso.py`](strumenti/censimento-uso.py) — run it yourself.

| measured | the number |
|---|---|
| tool calls | 3,307, of which **331 are memory calls (10.0%)**: `put` 115, `salva` 83, `get` 74, `del` 21 |
| the whiteboard at the end | **30 live entries, 51,287 bytes**; median 1,759 B, largest 3,038 B |
| two sources agreeing | the log counts 50 keys written, 20 deleted, 30 alive; `audit` says 30 alive, 30 declared, coherent |
| **the dominant use case** | **one key rewritten 32 times**: `in-corso/prossima-sessione`, the "where I left off" note, 1,177 bytes |
| across a context reset | the note is what rebuilt the state; the conversation it summarises is 473,859 characters, and the note outlives the session — the compaction summary does not |

The most frequent use of ddbb is not a knowledge base. It is **the handover
note**: one short entry kept current and read at every re-entry, plus findings
that are read once and **killed explicitly** when they enter the repo (20 of 50
keys died that way — that is why `del` is in the contract).

Two contracts came out of that loop, each with its gate: `[S8]` (the search
answers with the value, the open resolves the key) and `[S9]` (the small
profile does not advertise an argument it does not have — after `[S9]` the 3B's
wasted requests fell from 49 to 0 and its calls from 126 to 60).

What this is **not**: a productivity measurement. There is no control arm, so
nothing here proves the memory made the work faster.

## Install

```bash
# 1. the Python client (no dependencies): it finds, or downloads, the binary
pip install ./python && python -m ddbb validate
# 2. prebuilt binaries (no compiler), verified by SHA256 in the release assets
#    Windows x86_64 -> ddbb-0.1.0-windows-x86_64.zip
#    Linux x86_64   -> ddbb-0.1.0-linux-x86_64.tar.gz
#    macOS arm64    -> ddbb-0.1.0-macos-arm64.tar.gz
#    built by .github/workflows/rilascio.yml on ubuntu/windows/macos-latest runners,
#    each one verified on the wire before it is attached
# 3. from source: one binary, gcc and make
make mcp_server
```

`python -m ddbb scarica` fetches the right asset and checks it against
`SHA256SUMS-0.1.0.txt`: no wheel carries a binary blob, because a blob nobody
recompiles is a blob that rots.

## The product

```
motore.h/.c          the engine: opaque handle, written contract
wal.h/.c             the write-ahead log: [W1]..[W6], exact replay
json.h/.c            the minimal JSON parser: one source of truth for the wire
mcp_server.h/.c      the MCP core: 15 tools + 2 service verbs, [M1]..[M19] + [S1]..[S8]
prefetch.h/.c        the speculative prefetcher: [P1]..[P11]
prefetch_hook.c      the pre_agent hook: predicts, stages, declares
gateway.h/.c         one custode [I11], N clients, [L1]..[L6]
ui.h/.c + ddbb_ui.c  the viewer: static or live (gateway client), [U1]..[U6]
mcp_stdio.c          shell 1: stdin/stdout
mcp_gateway.c        shell 2: the TCP door on 127.0.0.1
python/              the wire client (no deps) + smoke test
strumenti/           the release builder; strumenti/bench/ = Kaggle + gBench, the code behind the numbers
prove/               a numbered gate per invariant, plus measurements
didattica/           the educational path (closed) and the whole story, in Italian
```

Signature contracts:

- **[I7] every live entry IS the current version of its key** — every death
  (delete, expiry, supersede) marks and counts in one function.
- **[I11] one db, one owner** — the second process to open the file falls
  loudly; never two silent writers on one WAL.
- **Honesty as an API** — exact hit: confidence 1.0. Fuzzy: the value with a
  declared similarity. Nothing: silence. The Bloom filter's *maybe* is kept
  distinct from the index's *no*.
- **The clock belongs to the caller [I8]** — no wall-clock time inside a
  decision.
- **The window belongs to the layer [M12]..[M15]** — `sbircia` previews with
  exact size and declared truncation, `byte_max` fits any list to a budget,
  `tutto_di` answers value + expiry + neighbours in one round, and bad
  arguments get an error that names the argument, the type and the value.

## The chapters (the educational path, in [didattica/](didattica/))

Each builds alone, each is a bench. The metaphors that generated them, and
every post mortem, are in [didattica/README.md](didattica/README.md).

| # | the real world calls it | file |
|---|---|---|
| 0 | the fossil: original code, untouched, didactic bugs included | `didattica/database.c` |
| 2 | **Bitcask** (append-only log + hash in RAM) | `didattica/database_indexed.c` |
| 3 | the LSM **merge** | `didattica/database_compact.c` |
| 4 | checksum + snapshot (SQLite, RocksDB) | `didattica/database_persist.c` |
| 5 | **learned index** (Kraska 2017) | `didattica/database_learned.c` |
| 6 | **MinHash/LSH banding** (Broder 1997) | `didattica/database_semantic.c` |
| 7 | **timing wheel** (Linux kernel) | `didattica/database_ring.c` |
| 8 | **Bloom 1970 / quotient filter** (Bender 2012) | `didattica/database_quotient.c` |
| 9 | the fusion: the invariants-first experiment | `didattica/database_persist_semantic.c` |
| 11 | **MCP** — the engine as an agent tool | `mcp_server.c` |

## Where to read more

- [didattica/README.md](didattica/README.md) (Italian) — the full story: the
  human-AI collaboration, metaphors translated into mechanics, every post
  mortem, the live-bench runs with real small agents.
- [studio-utilita.md](studio-utilita.md) (Italian) — when this helps, how much,
  how original it is, and the honest comparison with the memory-server market.
- [AGENTS.md](AGENTS.md) — the collaboration method this repo runs on,
  reusable elsewhere.

## License

MIT — see [LICENSE](LICENSE).
