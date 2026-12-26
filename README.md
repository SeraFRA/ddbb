# ddbb

[![ci](https://github.com/SeraFRA/ddbb/actions/workflows/ci.yml/badge.svg)](https://github.com/SeraFRA/ddbb/actions/workflows/ci.yml)

![ddbb — MCP database for small LLMs](marchio/ddbb-social-1280x640.png)

**Working memory for AI agents, in C11 you can read.** An in-memory key-value
store where TTL is a contract, a write-ahead log inks every put, one owner holds
the db, and an MCP layer turns it into tools an agent calls: sixteen verbs
(seventeen when it learns), or **three** when the model is small. Zero
dependencies — C11 and libc, one binary, ≈166 KB (the Linux x86_64 build of
0.4.1; `ldd` lists libc, libm and the loader, nothing else).

The claim, in one line: **the context window is the expensive resource, so the
memory decides what enters it — not the model.**

Four falsifiable statements, each with its paired measurement:

- **On a small model, memory in front of the door beats the full context: 113
  of 120 tasks against 61, paired, p < 1e-5, seed chosen in advance.** The same
  memory behind the door — as tools the model must call — solves 88.
- **At equal recall it spends 2.5× fewer bytes than a lexical index.** Same 48
  questions, same 100 notes: BM25 and SQLite FTS5 reach 48/48 at 111 bytes per
  task, `ddbb` at 45 with one entry where they need 2.6. That is retrieval
  recall, not model accuracy — and the engine is that cheap only when the query
  arrives as content words: hand it the raw question and it delivers 16/48.
- **Injected by the harness, the memory costs fewer bytes and loses nothing.**
  Same 48 tasks, same 100 notes, 0.5B: `ddbb-prefill` solves **43** at **131**
  bytes per task, BM25 and SQLite FTS5 solve **40** at **198** each — the
  accuracy gap is inside the noise at n = 48 (p = 0.51), the byte count is
  exact. And the same run, before and after one schema line, went from **19**
  solved to **44**: the argument a profile does not have must not be in its
  catalogue.
- **A 3.5 KB value never lands in a 4 KB window by accident.** A `pre_agent`
  hook reads the agent's reasoning trace, predicts the keys it will need, and
  what enters the prompt is a bounded preview with its exact size and a declared
  truncation.
- **Our own benchmark first said the external memory loses: 0% against a full
  context.** We published that, read the 48 transcripts to find the reason — the
  models never made the second hop — and changed the contract. Then we found
  **our scorer was a bottleneck too**: a literal match counted "January 14,
  2027" wrong against `2027-01-14`.

Everything measured, with the rulers that produced it, is in
**[BENCHMARK.md](BENCHMARK.md)** — including the runs where we lost and the
arithmetic we had to redo.

## Try it

```bash
git clone https://github.com/SeraFRA/ddbb && cd ddbb
# the Python client has no dependencies: it finds the binary, or downloads it
pip install ./python
python -m ddbb validate                 # the binary answers: ping + verb list
python -m ddbb                          # the REPL: write, look, ask why
python -m ddbb --db memoria.db key nota/prova   # how a key lives: its card
python -m ddbb --db memoria.db doctor          # what is broken, and why
python -m ddbb --mode small tools       # what a small model actually sees: 3 verbs
# the small profile's two verbs: write a note, read it back
python -m ddbb --mode small --db memoria.db call remember key=nota/prova value="prima nota"
python -m ddbb --mode small --db memoria.db call open key=nota/prova
```

The first `--db memoria.db` creates the file: an absent path is a new database,
an existing one that cannot be read is refused (never overwritten).

Prefer C? Same thing, one binary, no dependencies:

```bash
make mcp_server && ./mcp_server     # MCP on stdio, one JSON object per line
make motore_demo && ./motore_demo   # engine + bench: EXIT != 0 if a contract breaks
make demo_mcp && ./demo_mcp         # the layer bench: every gate, every measurement
make ddbb_ui && ./ddbb_ui --prova --html prova.html   # the viewer: one page, no deps
# the live db, rewritten every 2 s, the page reloads itself — no HTTP server:
make mcp_gateway && ./mcp_gateway memoria.db       # prints 127.0.0.1:PORT
./ddbb_ui --gateway PORT --html rapporto.html --ogni 2
```

The C path needs `gcc` and `make` (Windows: MinGW + `mingw32-make`); the Python
one needs a `python` and nothing else. Every claim here is a gate running in CI
at every push, with `-Werror` and ASan+UBSan: a broken contract turns the badge
red.

## What it is, and what it is not

- **It is**: an in-process KV engine with TTL as a contract (timing wheel, batch
  O(1) death: expired means gone, not down-ranked), range scans, syntactic
  similarity with **confidence declared on every answer**, a write-ahead log, and
  an MCP server with two shells — stdio, and a single-owner TCP gateway where N
  clients share one blackboard.
- **It is not**: no SQL, no schema, no embeddings (similarity is syntactic: it
  catches typos, not synonyms), no replication, no threads, one file. Our
  machines are Linux and Windows: the macOS arm64 binaries are built and verified
  by CI, not by us.
- **Who it is for**: agent working memory — a lot of writes, selective reads, a
  small window. A `put` is microseconds and zero LLM calls; extraction-based
  memory pays an LLM round per ingested message.
- **Where it differs**: the prefetcher (nobody in the market ships one), and the
  fact that every limit here was measured before it was written down.

## Two use cases, two catalogues

`MOTORE_MCP_MODO` chooses at startup; the mode belongs to the client, not to the
build.

| mode | verbs | `search` default | learns |
|---|---|---|---|
| `deterministic` (default) | 16 | `exact` | **never** — a stale lexicon stays inert |
| `trained` | 17 | `trained` | from judgments, lexicon version in every answer |
| `small` | 3 — `search`, `open`, `remember` | `exact` | no: a small model does not judge |

In `small` an excluded verb answers an **error that teaches** its twin (`get` →
`open`, `ask` → `search`, `put` → `remember`), names it in `hint`, and the
budget is the layer's decision: a fixed 128-byte ceiling, always declared. Why:
on the 0.5B, one verb solves 38 tasks where two solve 88 — a catalog is a ladder,
not a weight.

The catalogue the server **announces** is English (`search`, `open`,
`remember`), and that is what this page and the wire use. The 0.1 Italian names
still work **on input** — same payload, same limits, same error — for whoever
has an old log or an old habit; the migration tables are in
[docs/wire.md](docs/wire.md#migration-01--02). `tools/list` announces the English
names only, because in `small` every advertised word is a token per turn.

## Contracts, not slogans

- **[I7] every live entry IS the current version of its key** — every death
  (delete, expiry, supersede) marks and counts in one function.
- **[I14] the ceiling is a policy, not a wall** — at 256 MiB of arena the engine
  compacts, then sacrifices the coldest ephemeral entries (sampled, O(1));
  immortal keys stay and a wall with nothing to sacrifice still says
  `ERR_PIENO`. Heat lives in RAM: a restart or a compaction clears it, and the
  choice falls back on age.
- **[I11] one db, one owner** — the second process to open the file falls
  loudly; never two silent writers on one WAL.
- **Honesty as an API** — exact hit: confidence 1.0. Fuzzy: the value with a
  declared similarity. Nothing: silence. The Bloom filter's *maybe* is kept
  distinct from the index's *no*.
- **The clock belongs to the caller [I8]** — no wall-clock time inside a
  decision.
- **The window belongs to the layer [M12]..[M15]** — `peek` previews with
  exact size and declared truncation, `byte_max` fits any list to a budget,
  `describe` answers value + expiry + neighbours in one round, and bad arguments
  get an error that names the argument, the type and the value.

## Install

```bash
# 1. the Python client (no dependencies): it finds, or downloads, the binary
pip install ./python && python -m ddbb validate
# 2. prebuilt binaries (no compiler), verified by SHA256 in the release assets
#    Windows x86_64 -> ddbb-0.4.1-windows-x86_64.zip
#    Linux x86_64   -> ddbb-0.4.1-linux-x86_64.tar.gz
#    macOS arm64    -> ddbb-0.4.1-macos-arm64.tar.gz
# 3. from source: one binary, gcc and make
make mcp_server
```

`python -m ddbb download` fetches the right asset and checks it against
`SHA256SUMS-0.4.1.txt`: no wheel carries a binary blob, because a blob nobody
recompiles is a blob that rots.

## The product

```
motore.h/.c          the engine: opaque handle, written contract
wal.h/.c             the write-ahead log: [W1]..[W6], exact replay
json.h/.c            the minimal JSON parser: one source of truth for the wire
mcp_server.h/.c      the MCP core: answers, service verbs, [M1]..[M24] + [S1]..[S9]
catalogo.h/.c        the tool catalogue: what `tools/list` announces, per mode
ricerca.h/.c         the search: word shapes, the learned lexicon, the ranking
custode.h/.c         the db's owner: the lock behind [I11]
filo.h               the wire vocabulary: one source for verbs, arguments, keys
prefetch.h/.c        the speculative prefetcher: [P1]..[P13]
prefetch_hook.c      the pre_agent hook: predicts, stages, declares
gateway.h/.c         one custode [I11], N clients, [L1]..[L6]
ui.h/.c + ddbb_ui.c  the viewer: static or live (gateway client), [U1]..[U6]
mcp_stdio.c          shell 1: stdin/stdout
mcp_gateway.c        shell 2: the TCP door on 127.0.0.1
python/              the wire client (no deps) + smoke test
strumenti/           the release builder; strumenti/bench/ = the code behind the numbers
prove/               a numbered gate per invariant, plus measurements
didattica/           the educational path (closed), the story, and the book
```

## Where to read more

- **[docs/](docs/README.md)** (English) — the reference manual, layer by layer:
  the engine, the on-disk format, the wire, every verb, the three modes, the
  prefetcher, the gateway, the Python client. No story, no teaching path.
- **[BENCHMARK.md](BENCHMARK.md)** (English) — every number: the engine's
  microseconds, gBench on three models, the byte economy, the pack, the census of
  our own use, and what none of it proves.
- **[didattica/libro/](didattica/libro/README.md)** (Italian) — *the book*: 19
  chapters from "what a database is" to why the call, not the engine, was the
  bottleneck. Theory, mechanics, numbers, and an obituary of what stayed out.
- **[didattica/README.md](didattica/README.md)** (Italian) — the full story: the
  human-AI collaboration, metaphors turned into mechanics, every post mortem, the
  live-bench runs with real small agents.
- **[studio-utilita.md](studio-utilita.md)** (Italian) — when this helps, how
  much, how original it is, and the honest comparison with the memory-server
  market.
- **[AGENTS.md](AGENTS.md)** — the collaboration method this repo runs on,
  reusable elsewhere.

## License

MIT — see [LICENSE](LICENSE).
