# Changelog

La forma e' quella di [Keep a Changelog](https://keepachangelog.com/it/1.1.0/),
le versioni sono [SemVer](https://semver.org/lang/it/). In inglese perche'
lo legge chi arriva da fuori; il racconto lungo resta in italiano in
`didattica/` e i bug nel registro `didattica/post-mortem.md`.

Cosa questa 0.2 **non** promette, dichiarato in testa perche' e' la parte
che conta: la ricerca e' per **forma**, non per significato (i sinonimi non
si trovano, nessun addestramento li inventa); un refuso di UN carattere,
non due; l'arena arriva a 256 MiB e la ricerca guarda al massimo 65536 chiavi
(una memoria di lavoro, non un magazzino); passato il tetto dell'arena, il
motore sacrifica le voci
**effimere** piu' fredde — le immortali restano, e senza candidate il muro
torna un errore dichiarato; il calore vive in RAM, quindi dopo un riavvio
la politica ricade sull'eta'; la latenza e' per singola chiamata sul motore,
mai quella di un LLM.

## [Unreleased]

This section fills with the next work; the released history stays below, dated.

### Added

- **The prefetch works in Claude Code.** `prefill` takes `format: "hook"`, and a
  `UserPromptSubmit` hook delivers the package before each message, through the
  server already connected. Setup and limits in `docs/prefetch.md`; gate `[P16]`.
  `strumenti/conta-prefetch.py` counts what was proposed and what was read.
- **`mcp_bridge`: several MCP clients on one memory.** It speaks stdio to the client
  and TCP to the gateway, and starts the gateway when it is off. Same answers as
  `mcp_server`. The port file has a second line, a random mark that tells our
  gateway from another program. Gate: `strumenti/prova-ponte.py`.
- **`mcp_gateway --exit-empty[=SECONDS]`** leaves after 60 seconds without clients
  and removes its port file. Without it nothing changes. An unknown option is now
  refused with exit 2; before, it became the name of a db.

### Fixed

- **Claude Code reads a line break as the letter "n" less often.** In JSON `latte` and
  `uova` on two lines travel as `latte\nuova`, and a model may write back "nuova".
  Now `get`, `describe`, `open` and a refused write add a second text block with the
  note as plain text, when it has more than one line. On 100 notes full of such
  words, Claude Haiku 5.5 got 25 wrong before and 6 after. Only a client that calls
  itself `claude-code` gets it; the others get the same bytes as before, because
  Mistral Vibe did worse with two blocks. Gate `[M25]`, and T14 in
  `strumenti/prova-ponte.py`.
- **Two clients no longer erase each other's additions.** A `put` or `delete` on a
  note that changed after the client last saw it is refused with code `-32003`, and
  the answer carries the new text to merge. A client alone is never refused. Gate:
  T4 in `strumenti/prova-lavagna.py`.
- **Two clients of the gateway no longer share a turn.** Notes read by one were
  linked to notes read by the other, and in `trained` mode one client's `get`
  could count as a vote for another client's `search`.
- **An HTTP request can no longer write through the gateway.** Its headers were
  answered as broken lines and its body was then executed. Now a connection whose
  first line is not a request is closed. Gate for both:
  `strumenti/prova-lavagna.py`, and `[L7]`, `[L8]` in `prove/demo_gateway.c`.

### Docs

- A model's hidden states as search vectors: negative when raw, useful when
  translated and added to e5 (invented questions, nothing in ddbb), in
  `BENCHMARK.md`, `didattica/README.md` and a new chapter 19 of the book.
- Fixed in the book and in `didattica/README.md`: the best raw-state variant at
  r@3 is last-mean, 5/20, not echo2-mean, 4/20.

## [0.4.2] - 2026-12-27

A new verb, `search_text`, and two fixes. If you start the server with
`python -m ddbb serve --db FILE`, take this one: up to 0.4.1 it kept the notes in
RAM only. The on-disk formats are those of 0.4.1.

### Added

- **`search_text`: a search inside the notes.** `search` looks at the names of
  the notes; this verb looks at the text too, for whole words, ranks with BM25
  and returns an excerpt around the word it found. On 48 raw questions it finds
  48, like BM25, where `search` finds 16. No index and no new file: each call
  reads the live notes (p95 25 ms over 10,000 of them). `search` is unchanged,
  and so are the three verbs of `small`. `deterministic` now lists 17 verbs,
  `trained` 18. Contract [I17], gate `strumenti/prova-testo.py`.

### Changed

- `README.md` rewritten: what ddbb is for comes first, then how to connect it to
  Claude Code and other MCP clients, the two use cases and the declared limits.
  Every sentence was checked against the code; the numbers stay in
  `BENCHMARK.md`, and `verdetti.py controlla` now also recomputes the README's
  500-question table. The README also says that a restart resets the touches
  that make a note permanent, gives the gap with BM25 at 3B (1.6 points,
  p = 0.15), and says that the logs behind the demo video are not published.

### Fixed

- `python -m ddbb serve --db FILE` ignored what followed `serve`: the server ran
  in RAM and lost every note when it stopped. `--db`, `--mode` and `--tick` now
  work on both sides of `serve`, `--mode` reaches the server, and an argument
  `serve` does not take is refused. Without `--db` it says so on stderr.
- A compaction (`pack`, or a `save` with something to drop) no longer resets the
  heat: touches and last touch follow the key. Before, it could deny a promotion
  [I15] and level the ranking that eviction [I14] reads. Gate `[O2]`.

### Documentation

- The ceiling is 256 MiB of arena, not 65 536 keys: that number is how many
  keys `search`, the resolution of `open` and the prefetcher look at.
- The MCP configuration in `docs/python-client.md` puts `--db` before `serve`,
  which works with the released clients too.

## [0.4.1] - 2026-12-26

This release fixes two defects in `mcp_gateway`. The engine, the wire verbs and the on-disk formats are those of 0.4.0. If you run the gateway, take this one.

### Fixed

- **A client that stops reading no longer grows the gateway's memory without
  bound.** Each client's pending output is now capped at 4 MiB
  (`GATEWAY_CODA_MAX` in `gateway.h`); a client that goes over the cap is
  disconnected, with the reason on stderr, and the others keep talking. In
  0.4.0 the queue had no limit. Gate `[CODA]` in `prove/demo_gateway.c`.
- **A frame with an embedded NUL is refused whole, not cut at the NUL.** The
  gateway measured each line with `strlen`, so `{…"method":"ping"}\0garbage`
  was served as a valid `ping`. The JSON parser now receives the exact frame
  length and answers with an error. Gate `[M1]` in `prove/demo_gateway.c`.

### Changed

- **A single answer of 4 MiB or more disconnects the client, even one that
  reads at once.** The cap is on the answer, not only on the accumulation, so
  values that large can no longer be read through the gateway. `mcp_server` on
  stdio has no such cap. Declared in `docs/gateway.md`.

### Notes

- A `.ddbp` archive carries the engine version in its manifest, so the same db
  packed by 0.4.0 and by 0.4.1 gives files with different bytes. The payload
  sha256 that `pack` reports is the same. Archives from 0.4.0 still open and
  unpack; opening one directly prints a diagnostic line on stderr.

## [0.4.0] - 2026-12-20

This release makes the open db portable. `pack` and `unpack` carry it to another machine as a deterministic, verifiable `.ddbp` archive: same content → same bytes → same sha256, with a sealed 100-byte manifest (format version, engine version, tick, live key count, payload sha256) that both the loader and `unpack` refuse when any byte flips. The wire catalog grows by two verbs — 16 in deterministic, 17 in trained, 3 in small — and the guards that count them are updated in the same commit.

### Added

- **`pack` / `unpack`: the portable, verifiable db archive (`.ddbp`).** Two new
  wire verbs (born English, no 0.1 alias) that transport the open db elsewhere
  as a deterministic file: same content → same bytes → same sha256. No
  byte-level compression (zero dependencies beyond the stdlib; the
  hand-written compressor stays in the obituary with its reason written in
  `didattica/preregistrazione-pack.md`) — the compaction is the engine's own
  `motore_compatta` (live entries only, canonical key order). The 100-byte
  manifest carries the format version, the engine version (`MOTORE_VERSIONE`
  in `motore.h`, now gated by CI against `VERSION`), the tick, the live key
  count and the sha256 of the payload, **sealed** by a second sha256 over the
  manifest: any flipped byte anywhere is refused by both the loader and
  `unpack`. `pack` works on the db open by its owner and writes a new file
  (atomic tmp+rename, refuses to overwrite the open db itself, WAL untouched);
  `unpack` verifies the whole chain and creates a **new native PDB2** file,
  refusing destinations that exist or are owned (one db, one owner [I11], with
  the destination's OS lock held across the creation). The loader now reads
  **PDB1, PDB2 and DDBP**. Declared limits: heat does not travel (a reopen is
  as cold as a PDB2 reopen), the tick travels as in PDB2 (unpack starts at
  max(requested, file)), the archive is a derivative never a second source of
  truth, and it contains VALUES — credentials included. Gates: `[PACK]`
  (H1–H8) in `prove/demo_motore.c`, `[M24]` in `prove/demo_mcp.c`, pack/unpack
  in the `prova-filo.py` round; all seen red on mutants outside the tree.

## [0.3.0] - 2026-12-20

This release teaches the memory to learn from use: keys touched in the same turn light each other up ([P13] association, learned with a counter, no embeddings), and being served buys permanence ([I15] promotion to the durable register, a pure function of the counters).
The semantic index is sized to the data instead of costing 16 MiB on every open ([I16]: 21.9 MB to 5.8 MB of working set on an empty db), and `realpath` is declared on every glibc (`_XOPEN_SOURCE 700` in `custode.c`).
The MCP monolith is split into custode, catalogo and ricerca, and `docs/memory-recipe.md` is the recipe for agent memory that survives an ephemeral sandbox.
The official MCP registry preparation lands: `server.json` generated from its sources with a gate, and MCPB packing in the release workflow.

- **`realpath` declared on every glibc, not only where Ubuntu's fortify hides
  it.** `custode.c` now defines `_XOPEN_SOURCE 700` before the first system
  include, POSIX only (`#ifndef _WIN32`): glibc declares `realpath` in
  `<stdlib.h>` only under `__USE_MISC || __USE_XOPEN_EXTENDED`, and
  `_POSIX_C_SOURCE=200809L` alone activates neither — so the build died at
  `custode.c:92` with "implicit declaration of function 'realpath'" on any
  toolchain without Ubuntu's default `_FORTIFY_SOURCE` (reported on glibc
  2.41/gcc 14; reproduced here on glibc 2.43 at `-O0` and at
  `-O2 -U_FORTIFY_SOURCE`: full build red at HEAD, green with the fix, both
  with `-Werror`). No change on Windows, where the `_WIN32` branch never
  compiles `realpath`.

- **Three accusations answered with gates, not with an opinion.** A reviewer
  said the range call left `*totali`/`*passi_seek` stale on an inverted range,
  that `w_fmt` could truncate without declaring it, and that `save` under a
  marked fault could write the damage to disk. The code was already right in
  all three (the fault lives in the derived recipe, and the loader recounts
  from the arena), so what was missing was the proof: `[I7]` now asks for an
  inverted range — including the `zz-prefix` versus `zz-prefix-long` case that
  a `memcmp` over the common part would call ordered — and expects 0/0/0;
  `[U2b]` asks for the exact boundary (cap = page size fails, cap = page size
  + 1 succeeds); `[K2]` marks the fault, saves, reopens and expects the same
  five keys and a coherent audit. Each was seen red with the defect put back
  in a copy outside the tree.

- **One pass over the arena to list the keys, not two.** Every producer asked
  for the full key list twice — once to count, once to copy the same bytes —
  which on 20k keys cost +78/+79% of arena steps plus a `malloc` per call.
  `prefetch_elenco_chiavi()` does both in one walk and keeps the buffer as a
  **session reserve** that grows by powers of two (one pass and no allocation
  once warm; the first call that has to grow pays a second pass, declared).
  `search` and the three prefetch producers all go through it. The `[P15]` gate
  reads the step count from the engine — 64 steps for 64 keys — and was seen
  red with the two-pass version restored (128 steps).
- **The bench that leaked its lexicon.** `demo_prefetch` closed the lexicon in
  seven error paths but not on the happy one: LeakSanitizer reported 1048 bytes
  at exit. One line, `prefetch_lessico_chiudi(lessico)`, after the last block
  that reads it. The leak was the bench's, not the product's.
- **One db, one owner, one spelling of the path.** The `[I11]` register
  compared paths as raw strings, so `./memoria.db`, `sub/../memoria.db` and
  `.//./memoria.db` looked like three different files: on POSIX two extra
  servers opened a db that was already owned and two WALs wrote over the same
  segment. `percorso_canonico()` now resolves the path once, and both the
  register and the WAL cut in `save` use it (the cut was skipped for
  `save name="./x.db"` for the same reason). The `[I11]` gate asks for the db
  by three spellings and expects all three to fail; it was seen red on Linux
  with the normalisation disabled — on Windows the OS lock masks it, which the
  gate's comment states.

- **Memories arrive by association, not only by similarity** (`[P13]`). A key
  the question cannot name used to be invisible forever; now what was *used
  together* is linked, and the link is learned from the traffic with a counter —
  no embeddings, no dependency. `prefill` closes a turn, every key touched since
  the previous one is linked to the others (up to 8 per turn, both directions),
  a link's weight halves every 512 ticks of age, and after twenty half-lives it
  lights nothing. The activation is deliberately weak in the right place: it
  does **not** compete with the syntactic seed — `[P12]` still decides the pack,
  and then each seed contributes its companions with
  `confidence = seed x strength`. Hence three guardians by construction: no
  seeds means no pack (extraneous turns stay silent, 0 bytes with and without
  the graph), a companion never overtakes what lit it, and a companion must be
  a live key now and not already in the trace. Measured on the wire after one
  co-occurrence: seed `0.694`, companion `0.087`, extraneous turn empty; the
  `[P13]` gate pins equal-key turns silent, seed-only turns unchanged with an
  empty graph, two entries with the learned link, and one again after decay.
  Cost: RAM only, 1024 nodes, ~900 KB worst case, re-earned after a restart.
- **The witness passes to the durable register** (promotion, `[I15]`). Heat
  said who is being served; now being served buys permanence: an ephemeral key
  with at least `MOTORE_SOGLIA_PROMOZIONE` touches (default 3) whose last touch
  is within `MOTORE_FINESTRA_PROMOZIONE` ticks (default 4096) becomes immortal
  (`ttl` 0), so eviction can no longer take it. It is a pure function of the
  counters, not a timer: it rides on `advance`, the one verb in which the caller
  states what time it is, and a caller who never advances never promotes
  anything — declared, like the TTL. One field is written, `ttl`, through the
  single function that recomputes the record CRC-32 (writing it alone made the
  key vanish at the first save: the `[O]` gate caught it before this commit).
  The format does not change — a promoted key is a PDB2 entry with `ttl` 0 — so
  it reopens as durable, while the heat that earned it stays in RAM. `advance`
  answers `promoted` for the call, `audit` the running total. Gate `[O]`:
  1 promoted (hot, recent), 0 for served-but-stale and for cold, idempotent, and
  the promoted key survives a fill up to `MOTORE_ERR_PIENO` and a `save` +
  reopen.
- **The small catalog no longer announces what it refuses.** In `small` the
  schema of `search` advertised `with_values` while the server refused it: the
  0.5B model took it from the schema, sent it in **22 samples out of 48** of
  the phase-10 benchmark, and after the teaching error it never repaired —
  `ddbb` 39.58% against 83.33% for BM25 and FTS5. The argument is gone from the
  announcement (the refusal stays, for a client that read an older schema), and
  `demo_mcp` now proves the invariant in the **general** form: every argument a
  profile announces is one it accepts. The gate reads the schemas from
  `tools/list` and sends each argument it finds, so a future knob that is
  announced and then refused falls on its own (`[M17]` 3c, proven to bite by
  re-announcing `with_values`).
- **A fifth arm for the benchmark: `ddbb-prefill`.** `banco/ddbb_baseline.py`
  now asks the engine on the wire and injects the notes — same question, same
  K, no tool for the model: the protocol of BM25 and FTS5, a different reader.
  Without it the table compares a model that has to compose a call with two
  that do not, which is what the phase-10 numbers had silently done.
- **A sixth arm, and the competitor we had never measured.** The benchmark now
  also runs a **semantic** reader — `all-MiniLM-L6-v2`, 22.7M parameters, 384
  dimensions, cosine similarity, no threshold — over the same memory, and the
  corpus grew to 120 entries and 120 questions. At `k = 1` the semantic reader
  and `ddbb-termini` tie to the byte (120/120 at 43 B); from `k = 2` on `ddbb`
  injects **1.02 entries** where the embedding arm fills its slots (44 B against
  130 at the same recall), and its price tag is a 135 KB binary instead of an
  87 MB model. The bench says it too, in the same breath: on a corpus whose
  questions already speak the keys' vocabulary, semantics have nothing to add —
  the held-out test is what would settle it. Run with
  `baseline.py --da-banco --semantica --estrai-semantica`; the extract commits
  the **choices**, not the vectors, so `strumenti/prova-semantica.py` recomputes
  every published cell with no model and no download (seen red with one byte
  altered).

- **The type bridge is derived, the translation is declared.** `prefetch.c` no
  longer carries a hand-written table of variant spellings, and no longer skips
  three namespaces by name: those were the bench living inside the engine. The
  bridge is now a rule about shape — the shorter of two words, at least four
  letters, inside the longer one (`renew` in `renewal`, `mail` in `email`) — and
  the *house* of a key is its first segment whenever the key has more than one.
  A translation cannot be derived, so it became an input: `prefetch_lessico_*`
  in C, `MOTORE_LESSICO=<file>` for the server, one `type variant` per line, and
  a file that fails to parse is **refused, never silently emptied**. The product
  ships with no lexicon; the bench declares its own in `banco/lessico-bench.tsv`.
  Measured on the twenty cases of `demo_prefetch`: 14/20 targets with the derived
  bridge alone, 20/20 with the declared lexicon, and the namespaces never used
  for tuning stay at 10/10 either way — so one of the two accusations was true
  in the code and nearly empty in the numbers, and this entry says which.

- **The index is sized to the data, and it does not speak** (`[I16]`). The
  semantic index used to allocate 32 banks of `2^17` buckets on every open —
  16 MiB, for a working memory that may hold three keys, paid by the
  `pre_agent` hook every turn. It now starts at `2^10` buckets per bank
  (128 KiB) and grows with the arena's capacity, rebuilding itself from the
  stored signatures. Measured: a fresh engine went from **21.9 MB** to
  **5.8 MB** of working set. Two rules keep the approximation honest: at equal
  confidence the smaller key wins, and zero shared bigrams is not a candidate
  — without the second, `ask` returned keys at confidence `0.000` on a small
  index (22 answers out of 80) and nothing on a large one. `metrics` now names
  the index (`index.banks_bn`, `index.banks_bytes`), which it used to hide;
  `strumenti/prova-indice.py` forces the two extreme sizes and checks both
  promises, and was seen red by removing the filter.

## [0.2.0] - 2026-12-17

- **The wall is a policy now** (eviction, `[I14]`). At the arena ceiling the
  engine used to answer `MOTORE_ERR_PIENO` and nothing else; now it first
  compacts, then sacrifices the **coldest ephemeral** entries — a sample of 16
  per attempt, cursor rotating, so a put at the wall stays O(1) instead of
  becoming a census. Heat is touches plus last-touch tick, and it lives **only
  in RAM**: the record format is unchanged, a restart starts cold, and the
  policy falls back on age (`born`, which the disk does have). Declared, not
  hidden. Immortal keys (`ttl` 0) are never sacrificed without warning: when
  no ephemeral entry is left, the wall still answers `MOTORE_ERR_PIENO`. New
  gate in `demo_motore` (`[N]`): a 64 KB ceiling, one immortal plus five
  ephemeral keys, one of them read fifty times — proven to bite by ignoring
  heat (the cold entry survives while the hot one dies) and by sacrificing
  immortals (three assertions red). `encoding` now reports `touches` and
  `last`, `audit` reports `evicted`, and the Python `key` command prints them.
- **The clock travels with the data** (PDB2, `[I13]`). The snapshot header now
  carries the tick it was written at, so a restart no longer resets time: the
  engine starts from the more advanced of the tick the caller asks for and the
  one the file declares, and prints the adoption on stderr. Before this, an
  entry born at tick 500 reopened at tick 1 looked born in the future,
  `now - born` wrapped, and the survivors **died at load** — a TTL that
  expires correctly across snaps and not across restarts is a TTL that lies.
  `PDB1` files still load (the clock restarts from the caller, and `doctor`
  says so); an older binary refuses `PDB2` rather than misread it. New gate in
  `demo_motore` (`[M]`): reorganise a file at tick 500, reopen it at 1, watch
  the TTL die at *its* tick — proven to bite by removing the floor rule and
  watching four assertions go red. `describe` now shows a real `expires` for a
  reopened db and `doctor` prints `PDB2 … written at tick N`.

## [0.1.3] - 2026-12-16

- **The binary says the version it is.** 0.1.2 announced `0.1.1` on the wire:
  `SERVER_VERSIONE` keeps its own copy of the number, next to a comment claiming
  it is the same as `VERSION`, and nothing compared them. The Python client's
  `doctor` found it ("server 0.1.1, client 0.1.2: two different versions on the
  same wire") before any reader could. CI now refuses a push where `VERSION`,
  `SERVER_VERSIONE` and the client's `VERSIONE` disagree. Same code as 0.1.2
  otherwise: download this one.

## [0.1.2] - 2026-12-16

- **The release opens a database by name.** 0.1.1 shipped a binary that could
  not: `mcp_server nuovo.db` on a fresh path died with `[I11]` and left an
  orphan `.lock`, because a missing path was not created (`e2a04bf`, fixed one
  hour *after* the tag) and then 36 commits landed without a release being cut.
  The release job now writes and reads back a key in a database passed by name,
  requires the file on disk, and refuses an Italian catalog: the 0.1.1 binary
  still announced `cerca, apri, ricorda`. Download 0.1.2, not 0.1.1.

- **The benchmark's numbers are recomputed, not retyped.**
  `strumenti/bench/verdetti/` holds one bit per task and arm for phases 3–9,
  and `strumenti/bench/verdetti.py controlla` recomputes the accuracies, the
  discordant pairs and the exact McNemar p from those bits and compares them
  with `BENCHMARK.md`, in CI. It found two wrong pairs on its first run: the
  `ddbb-mini` row carried `3 / 53` (that was the `ddbb` row one line up; the
  data says `2 / 77`), and `prefill+tools` had its pair reversed. The claim that
  a number in that file can be traced to its data was false while
  `gbench-study/` was gitignored; it is true now. Also corrected: the prefetch
  trace ring is 8 192 **bytes**, not requests; the binary is 136 KB, not the
  115 KB of 0.1.0; the census section says which day it counts.

- **One source for the wire vocabulary** (15-12). The names on the wire — verbs,
  arguments, payload keys — now live in `filo.h` (`FILO_V_*`, `FILO_A_*`,
  `FILO_K_*`). The server writes through them and every product reader (the
  visualiser, the whiteboard client, the Python client through
  `python/ddbb/filo.py`, generated by `strumenti/genera-filo.py`) reads through
  them, so a rename breaks the compiler or the gate instead of leaving a reader
  silently blind. Two new gates: `strumenti/prova-filo.py` asks the real server
  and refuses a field nobody emits, a literal where a constant exists, and a
  generated module that drifted from `filo.h`; and every bench now prints
  `SALTATI: <n> (gate: reason)` as its last line, with `DDBB_GATES_STRICT=1`
  turning a skipped gate into a non-zero exit (the CI exports it). Found on the
  way: `prefetch_cliente.c` read `soglia` while the server has emitted
  `threshold` since the English rename, so the broker never adapted. No version
  bump: the number stays 0.1.1.

- **The wire speaks English** (10-12). Verb names, argument names, payload
  keys, state values and error sentences are English on the wire, and the
  English is what `tools/list` announces: `put` `get` `peek` `describe` `ask`
  `range` `exists` `delete` `advance` `audit` `save` `prefetch_stat` `metrics`
  `encoding` `prefill` `search` `judge` `forget` `open` `remember`. The 0.1
  names stay accepted on **input** as aliases (`cerca`->`search`,
  `apri`->`open`, `ricorda`->`remember`, `chiedi`->`ask`, `sbircia`->`peek`,
  `tutto_di`->`describe`, `intervallo`->`range`, `presente`->`exists`,
  `del`->`delete`, `avanza`->`advance`, `salva`->`save`, `metriche`->`metrics`,
  `come_vive`->`encoding`, `giudica`->`judge`, `dimentica`->`forget`), and so
  do the three arguments that were really Italian (`da`/`a`/`valore_max`) and
  the names the 0.1 documentation used (`chiave`, `valore`, `modo`, ...). The
  **values** travel the same way: `MOTORE_MCP_MODO` takes `deterministic`,
  `trained`, `small` and also the 0.1 spellings `deterministico` and
  `addestrata`, and `search`'s `mode` takes `exact`/`trained` and also
  `esatta`/`addestrata`. So an old log replays and a remembered habit does not
  fail, while the canonical value — in `serverInfo`, in `db_mode`, in `mode` —
  is the English one; the migration tables are in `docs/wire.md`. The same pass
  carried `docs/`, `README.md`, `BENCHMARK.md` and the Python client, whose
  doctor now says `ok`/`warning`/`fault`. No version bump for that pass alone.

- **`ddbb doctor`: la diagnosi, con la soglia accanto** (10-12). Tre verdetti
  soli (`ok`, `attenzione`, `guasto`) e `exit 1` sui guasti, cosi' la CI puo'
  usarlo come gate. I due controlli che contano sono i due guasti veri di
  questa casa: **snapshot vuoto con WAL pieno** (le chiavi vivono solo nel log
  e il prefetcher, che legge lo snapshot, taceva) e **hook muto** (nessuna
  predizione da 24h: un fail-open non si annuncia da solo). Poi arena,
  indice, coerenza [I7], versione client/server, e i verbi di servizio
  PROVATI invece che cercati in `tools/list`. Un db posseduto da un altro
  processo non e' un guasto: i controlli sul vivo si saltano e si dichiara.
  Due difetti trovati scrivendolo: il controllo della magia leggeva 12 byte e
  li confrontava con i 4 di `PDB1` (ogni db era "non PDB1"), e il client
  leggeva lo stderr di un server morente prima che fosse morto - ora aspetta,
  e il messaggio `[I11]` arriva. Gate [7] di `prova_fumo.py`: 7 gate.

- **Il REPL e `ddbb key`: il prodotto si prova scrivendo** (10-12). La
  lezione di `redis-cli`: il collo di bottiglia non e' piu' il motore, e'
  quanto ci mette uno a capire che gli serve. `python -m ddbb` con un
  terminale apre un prompt con modo e db in vista; `\verbi` chiede il
  catalogo AL SERVER (nessuna lista scritta nel client: non puo'
  mentire su cosa e' servito), `\encoding <chiave>` stampa la carta,
  `\stat` misura, e l'errore che insegna esce intero. Funziona anche
  senza terminale (legge stdin), quindi e' testabile con una pipe.
  `ddbb key <chiave>` e' la stessa carta da riga di comando, sopra il
  verbo `come_vive`. Difetto trovato scrivendolo: il client convertiva
  gli argomenti con un'euristica, e `valore=0123456789` diventava il
  numero 123456789 (rifiutato dal server, per colpa del client). Ora i
  TIPI vengono dal catalogo [M8], una fonte sola per `call` e per il
  repl. Gate [6] di `prova_fumo.py`: carta coi byte veri, repl che
  scrive e rilegge, tipi dal catalogo, errore intero.

- **`salva` senza nome scrive il file che il server possiede** (10-12).
  Il verbo chiedeva `nome` obbligatorio, e un nome relativo si risolveva
  nella cwd del PROCESSO: per un server lanciato da un connettore non e'
  la cartella del db. E' successo davvero, in casa: `salva memoria.db`
  ha scritto uno snapshot nella home dell'utente mentre il db del repo
  restava di 12 byte, e il prefetcher (che legge lo snapshot, non il
  WAL) e' rimasto muto per giorni — muto nel modo peggiore, perche'
  fail-open e' indistinguibile dal funzionare. Ora: senza `nome` si
  salva sul file del db (e il WAL si taglia [W5]); un nome RELATIVO si
  risolve accanto al db; un nome assoluto si usa com'e'. Un db in
  memoria senza nome riceve l'errore che insegna. Gate [M23]: salva,
  WAL a zero byte, riapertura col dato dentro, nome relativo accanto al
  db, e la prova col server vero lanciato da una cwd diversa.

- **Il server parte a tick 1, come il contratto diceva gia'** (6-12).
  `motore_scadenza` usa 0 come sentinella di "per sempre", e la sua
  giustificazione scritta era "il server parte a tick 1, quindi lo 0 non
  e' un tick raggiungibile". Non era vero: `mcp_stdio` e `mcp_gateway`
  partivano da 0, e la prima put nasceva a 0 — cosi' la carta di una
  chiave (`come_vive`) mostrava `nato: 0` e `scadenza: 0`, due significati
  sullo stesso numero. Ora i due gusci partono a 1 (il motore non cambia:
  chi chiama in process sceglie il suo tick). Il gate sta dove parla il
  binario vero: `python/prova_fumo.py` verifica `nato >= 1`, `tick >= 1`
  e `scadenza 0` con `ttl 0`.

- **`come_vive`: la carta d'identita' di una chiave** (6-12). L'analogo di
  `OBJECT ENCODING` per un motore che non ha encoding ma ha un record:
  stato (`viva` | `assente` | `scaduta_non_sepolta`), dove sta il record
  (regione ordinata o giovane), byte veri (header 24 + chiave + valore),
  byte della firma, quota dell'arena viva e cosa direbbe il bloom. La
  diagnosi e' la risposta: una chiave assente ha la sua carta, e una
  scaduta non ancora sepolta si VEDE. Il motore la espone con
  `motore_carta` [I13]; e' read-only fino a non contare le sonde del
  bloom, perche' una diagnosi che cambia cio' che misura non serve.
  Verbo di servizio: risponde in ogni modo e non sta in `tools/list`.
  Nel banco, il gate [I13] ha trovato un bug vero: `JBUF_LIT` con un
  ternario legge `sizeof(char*)` byte e si portava dietro il vicino di
  memoria (il literal `true` seguito dai byte del vicino) — tre
  ternari tolti, il payload ora e'
  JSON valido.

- **Gli alias inglesi dei verbi** (6-12). I nomi restano italiani, il filo
  accetta anche `search`, `open`, `write`, `remember`, `forget`, `judge`,
  `encoding` e gli altri: risolti PRIMA di tutto il resto, quindi un alias
  eredita le regole del verbo canonico (stessa risposta byte per byte, e
  l'errore che insegna del profilo: `write` in small porta a `ricorda`).
  Non si annuncia in `tools/list` — in small ogni parola elencata e' un
  token per turno, e il catalogo resta una faccia sola. Un nome inventato
  resta `-32602`. Gate [M21]: risposta identica a byte, alias nel profilo
  giusto, tre voci in small, e il verbo canonico invariato.

- **Il costo di ogni verbo, dichiarato** (6-12). `docs/verbs.md` porta la
  `Time complexity` accanto a ogni verbo, stile `redis.io/commands`: e'
  l'altra meta' del contratto, perche' sapere quando NON chiamare conta
  quanto saper chiamare. `docs/engine.md` racconta la carta d'identita'.

- **Il manuale tecnico in inglese: `docs/`, nove pagine, zero racconto**
  (6-12). La documentazione che mancava a chi arriva da fuori e non vuole
  il percorso didattico: `docs/engine.md` (arena, indice a offset, anello
  TTL, firme, compattazione), `docs/storage.md` (i byte di PDB1, il CRC,
  il salvataggio atomico, il WAL e cosa costa un crash),
  `docs/wire.md` (JSON-RPC, i codici, il budget `byte_max`),
  `docs/verbs.md` (ogni verbo, parametri, limiti), `docs/modes.md`
  (deterministico | addestrata | small e l'errore che insegna),
  `docs/prefetch.md` (hook, staging, bilancio onesto),
  `docs/gateway.md` (un padrone, N clienti, il viewer),
  `docs/python-client.md` (comandi, variabili, guasti). Link dalla
  sezione "Where to read more". Nessun numero nuovo: quelli sono in
  `BENCHMARK.md`, e qui si spiega solo come funziona.

- **Il primo padrone CREA il db, e il client trova la cache anche su macOS**
  (6-12). Tre difetti veri, trovati scrivendo il quickstart per chi arriva da
  fuori: (1) `mcp_server memoria.db` moriva su un percorso che non esisteva
  ancora — `motore_apri_da` sa leggere un file che c'e', e ogni db appena
  battezzato rispondeva "file non leggibile", cioe' il primo comando di
  chiunque provi il prodotto. Ora un percorso assente viene creato e scritto
  subito, un file che c'e' ma non si legge viene rifiutato **intatto** (gate
  [M20], provato togliendo il fix: `EXIT=1`). (2) `trova_binario` consultava
  la cache locale solo su windows e linux: su macOS `python -m ddbb scarica`
  scaricava e poi il comando diceva che il binario non c'era. (3) il banco del
  client Python era fermo a prima di `[S9]` (chiamava `apri` con `byte_max`,
  che nel profilo small e' un errore che insegna) e usciva 1 senza che nessuno
  lo vedesse, perche' **non era in CI**: ora gira a ogni push, 27 gate.

- **Il quickstart si prova da zero** (6-12). Il README parte da `git clone`
  (il pacchetto non e' su PyPI, quindi `pip install ./python` senza clone era
  un errore garantito), scrive una nota con `ricorda` prima di leggerla con
  `apri`, e dice la regola del primo `--db`: un percorso assente e' un
  database nuovo, un file illeggibile non si sovrascrive.

## [0.1.1] - 2026-12-06

- **La facciata si separa dai numeri: `README.md` + `BENCHMARK.md`** (6-12).
  Il README scende da 395 a 164 righe e resta la porta d'ingresso in inglese:
  cos'e', tre affermazioni falsificabili, i due cataloghi, i contratti, come si
  installa. Tutto cio' che e' misura --- i microsecondi del motore, gBench su
  tre modelli con i due righelli, l'economia in byte per task risolto, il pacco
  in testa alla porta, il censimento del nostro uso, e la sezione "cosa questo
  non dimostra" --- vive in `BENCHMARK.md`, con ogni riga legata al file che la
  produce e il comando per rifarla. Nessun numero e' stato perso nel taglio:
  spostato, coi suoi caveat.

- **macOS non e' piu' tollerato: e' un gate** (6-12). Cade
  `continue-on-error: macos` dal job `compila` di `.github/workflows/rilascio.yml`:
  sotto quella tolleranza vivevano due difetti veri (livello POSIX dichiarato
  piu' vecchio del codice, `INADDR_LOOPBACK` che e' BSD e non POSIX), trovati
  dal job `darwin` di `ci.yml` in due giri. Se macOS cade adesso, il rilascio
  e' rosso e si legge il log: un gate che si puo' permettere di essere rosso
  non e' un gate. `pubblica` resta `if: always()` e il corpo della release
  elenca i file presenti, cosi' un guasto d'infrastruttura si legge invece di
  scoprirsi.

- **Il livello POSIX dichiarato ora e' quello che il codice usa** (6-12).
  `-D_POSIX_C_SOURCE=199309L` diventa `200809L` in `Makefile`, CI, rilascio e
  `compila-rilascio.sh`. Il codice chiama `snprintf`, `fsync` e `ftruncate`,
  che a livello 1993 i header di **Darwin non dichiarano** — e le chiamate
  restano implicite (UB latente, non un conto sbagliato). glibc li dichiara
  lo stesso, quindi Linux non ha mai avuto niente da dire: il difetto e'
  emerso alla prima corsa del rilascio su macOS, sei errori con clang
  `-Werror`. La CI ora ha un job **`darwin`** (`macos-latest`, clang
  `-Werror`, compila tutto e fa girare `motore_demo` e `demo_mcp`): il
  secondo sistema operativo e' un gate, e macOS non e' piu' l'unico posto
  dove scoprirlo — li' costa un tag e un log da leggere. Stesso giro, stesso
  job: `INADDR_LOOPBACK` e' BSD e non POSIX (Darwin la nasconde, glibc no),
  quindi ora la porta stretta [L6] usa `GATEWAY_LOOPBACK` (`0x7f000001u`) in
  `gateway.h`; e il job compila con `make -k`, cosi' una corsa rossa mostra
  tutte le negazioni insieme invece di una per push.

- **Il gate dell'igiene: chiavi, token, password, email** (6-12).
  `strumenti/cerca-segreti.py` guarda i file tracciati **e ogni blob della
  history** (una volta sola: 417 blob per 122 commit, meno di due secondi) e
  chiude in CI con la soglia dichiarata: zero chiavi, token, password o chiavi
  private; email solo sui domini finti dichiarati (`example.*`, `.example`) e
  sugli indirizzi pubblici; e nessun autore personale NUOVO nei commit (la
  history anteriore al passaggio al `noreply` resta un'eccezione dichiarata
  dentro lo strumento, non una soglia da leggere qui). Un segreto gia' in history non si
  cancella togliendolo dal file: per questo il gate dice REVOCA, non "cancella".
  La CI ora fa `fetch-depth: 0`: con lo shallow clone il gate avrebbe visto un
  commit solo e sarebbe stato verde per cecita'.

- **Il rilascio copre tre piattaforme invece di due** (6-12).
  `.github/workflows/rilascio.yml` compila `mcp_server`, `mcp_gateway` e
  `prefetch_hook` su `ubuntu-latest`, `windows-latest` e **`macos-latest`**
  (Apple Silicon), con
  `-Werror`, e prima di allegare ognuno fa parlare il binario sul filo vero
  (`ping` + `tools/list`, almeno 14 verbi) e controlla che il gateway resti
  vivo. Gli allegati hanno i nomi che `python -m ddbb scarica` cerca
  (`mcp_server-<ver>-macos-arm64` compreso) piu' `SHA256SUMS-<ver>.txt`. Il
  tag deve dire la stessa versione di `VERSION`: un rilascio v0.1.1 col
  VERSION 0.1.0 non si pubblica. Il macOS Intel resta fuori, dichiarato.

- **[U5][U6][M19] il visualizzatore, passo 2: il db vivo, e la pagina che si
  ricarica da sola** (6-12). `ddbb_ui --gateway PORTA --html rapporto.html
  --ogni 2` non apre il file: e' un CLIENTE della lavagna [L2], e i numeri li
  chiede al padrone col verbo nuovo `metriche` [M19] piu' `intervallo`. Il
  padrone resta uno [I11], il lucchetto non si tocca, il WAL non si apre. Lo
  schermo e' un file riscritto ogni N secondi con `<meta refresh>`: nessun
  server HTTP, nessuna porta in ascolto, nessuna dipendenza in piu' — la
  cadenza e' di chi lancia [U6]. Sul filo la dimensione del valore NON si
  chiede (sarebbe scaricare il magazzino per disegnare una tabella): la
  colonna dice "ignoto", perche' "ignoto" e' un dato e "0 byte" una bugia.
  Due feeder (motore in-process, filo) e UN renderer: il gate [U2''] prova
  che disegnano la stessa pagina byte per byte. `metriche` e' un verbo di
  SERVIZIO [M18]: risponde in ogni modo e non compare in `tools/list` (14
  elencati, conto invariato). Gate nuovo [M19] in `demo_mcp` (contate ==
  audit, dichiarate == motore, tick mosso da noi, tetto e slot uguali alla
  struct, non elencato, e la misura che non prende ordini), [U2''], [U5] e
  [U2b] in `demo_ui`. Misurato dal vivo su una lavagna vera: 3 vive, una put
  da un altro cliente durante il giro, e la pagina passa a 4 al rifresco
  dopo — la lavagna si vede viva, non fotografata.

- **[U1]..[U4] il visualizzatore, passo 1: il rapporto statico** (6-12).
  `ddbb_ui --db memoria.db --html rapporto.html` scrive UNA pagina
  autocontenuta — HTML, CSS, SVG se serve, zero risorse remote — con le cifre
  del motore: arena contro il tetto di 2^28 byte, vive contate e dichiarate
  con la coerenza [I7], spazzatura, slot e fattore di carico dichiarato,
  bloom, passi del recinto, sonde risparmiate, scadute in blocco, e una
  FINESTRA dichiarata di chiavi. Nessuna libreria in piu' del binario che
  l'utente scarica gia' (il browser e' del desktop, non del build) e nessun
  socket. Le metriche sono una fonte sola: `motore_metriche()` alimenta sia
  `motore_statistiche()` sia la pagina, perche' un numero sullo schermo che
  non torna col testo sarebbe una seconda derivazione. Il visualizzatore
  **non e' un padrone** [I11]: su un db posseduto esce con EXIT 3 e lo dice,
  invece di prendere il lucchetto a un processo vivo. Gate `demo_ui` [U1a..f]
  piu' [U3]: cifre uguali al motore, tetto scritto, zero risorse remote, peso
  dichiarato con troncato che torna 0 invece di mentire, JSON ri-analizzato
  col parser di casa, nessuna data di sistema in pagina, e l'invariante che
  disegnare due volte non cambia la stanza. `prova-leggerezza.py` ora
  controlla TUTTI i binari del prodotto, non solo `mcp_server`: la promessa
  non scappa dalla porta di servizio del binario nuovo. Passo 2 (il db vivo
  dal gateway, come CLIENTE) e' la tessera dopo.

- **`prefill` diventa un verbo di SERVIZIO, e la fase 6 si legge per quello
  che ha misurato** (6-12). La fase 6 ha girato quattro bracci in modo
  `deterministico` e ha dato `ddbb` a **0,0%** su 0.5B e 1.5B: la causa,
  misurata nei transcript e non indovinata, e' che in quel profilo `cerca`
  torna chiave e `valore_byte` ma non il valore, e i due piccoli non hanno
  chiamato `get` **neanche una volta** (0 su 48; il 3B lo chiama 38 volte e
  fa 36/48). Il confronto [C1] non era quindi misurabile: si confrontava il
  pacco con un catalogo handicappato. Da qui `prefill` e' un **verbo di
  servizio** [M18]: risponde in OGNI modo e non compare in `tools/list` in
  nessuno — la regola sta in una tabella sola (`SERVIZIO[]`) letta dalle due
  porte, e il catalogo del modello resta tre verbi in small [S7]. Con quella
  porta la fase 7 (`strumenti/bench/kaggle_fase7.py`) misura i quattro bracci
  a parita' di catalogo piccolo: **non ancora corsa**, ma la preflight e'
  esercitata sul binario vero (3 elencati, `prefill` fuori dalla lista e
  risponde, estraneo muto, taglio dichiarato).

- **[M18] `prefill`: la memoria davanti alla porta, e i quattro bracci del
  banco** (6-12). Il criterio K5 era verde in-process ma nessun modello l'aveva
  ancora incontrato: il verbo `prefill` porta il pacco del prefetcher al filo
  (`{"voci":[{"chiave","valore","confidenza"}],"byte","troncato"}`, `traccia`
  obbligatoria, `byte_max` 0..4096 di default 1024), decide con la stessa
  funzione del turno [P12] — nessuna seconda soglia nel layer — e non scrive,
  non muove il tick e non conta il colpo: la misura [P8] non mangia se stessa.
  Vive nei profili PIENI, non in small: il profilo a tre verbi resta a tre
  ([S7]). Il plugin del banco passa da due a quattro bracci accoppiati
  (`context-full`, `ddbb`, `prefill`, `prefill+tools`) e l'accoppiamento lo
  deriva `strumenti/bench/bracci.py` [B1]..[B5], fonte sola per `consumo.py` e
  `ripunteggia.py`: i due strumenti avevano la convenzione "2i/2i+1" in due
  copie, e la fase che cambia il numero di bracci ne rompeva una sola. La fase
  6 (`strumenti/bench/kaggle_fase6.py`) misura [C1]/[C2]: **non ancora corsa**,
  e la preflight che la precede e' stata esercitata sul binario vero — chiave
  giusta nel pacco, turno estraneo muto, taglio dichiarato, errore che nomina
  `traccia`.

- **[P1] esteso e [P12]: il segnale impara cosa guardare, e decide in modo
  relativo** (4-12). I due cancelli del braccio prefill erano rossi: 5 turni
  estranei su 20 ricevevano iniezione, a confidenze (0,128..0,158)
  indistinguibili dai colpi veri (0,155). Un modello lineare addestrato sui
  quaranta casi ha detto dove stava il buco: la **copertura delle parole**
  della chiave pesa 3,26 contro 1,28 dell'idf-Jaccard e 0,45 del Jaccard
  nudo — e nessuno la usava. Aggiunta, con un **ponte dichiarato** per i tre
  tipi di chiave (le chiavi sono in inglese, le domande no: senza ponte la
  famiglia `renewal` perde 6 casi su 6); e la decisione e' diventata
  **relativa al turno** — il turno deve staccare la prima chiave, non
  superare una barra assoluta. Misurato dopo: **K5 20/20** (confidenza minima
  0,78), **C3 20/20** silenziosi con **0 byte** iniettati, e sull'insieme
  held-out che non ha scelto i pesi **10/10 e 10/10**. I pesi sono quattro
  costanti dichiarate: impararli dai contatori e' la prossima tessera.

- **L'economia, misurata (B1/K3)**: la previsione B4 della preregistrazione e'
  letta. La moneta sono i byte di contesto letto (prompt piu' ogni giro di tool,
  rispedito come lo fattura un'API), contati dai messaggi registrati —
  `strumenti/bench/consumo.py`, zero GPU. In fase 5 `ddbb` costa **2.250 /
  2.084 / 2.345** byte per task risolto contro i **5.338 / 5.071 / 4.610** del
  contesto pieno: **+62 / +54 / +48%** di risparmio a parita' di compito. La
  finestra peggiore sul 3B e' 3,4 KB, il 20% sotto il tetto. Il dato che
  smentisce, e che sta in faccia accanto al resto: in fase 4, prima di `[S9]`,
  il 3B consumava il **64% in piu'** (126 chiamate) — un braccio che chiacchiera
  non e' un braccio economico.

- **Il righello sbagliava i mesi: i numeri pubblicati erano piu' bassi del
  dovuto** (3-12). Lo strumento che ri-punteggiava le corse con le date lette
  in qualunque grafia mappava le abbreviazioni **sfasate di un mese**: `i` era
  gia' il numero del mese e ci sommava uno, quindi `jan` finiva su febbraio e
  `dec` sul tredicesimo; `may`, che e' anche la propria abbreviazione, si
  sovrascriveva da sola e finiva su **giugno**. Effetto misurato sui dati veri:
  "May 1st, 2027" contro il gold `2027-05-01` contava sbagliato, un campione
  per modello in entrambe le fasi. Numeri riparati: fase 4 ddbb **45,83 /
  89,58 / 91,67%** (erano 43,75 / 87,50 / 91,67), fase 5 ddbb **70,83 / 93,75
  / 93,75%** contro il contesto pieno **79,17 / 83,33 / 91,67%**. Il righello
  ora vive in `banco/righello.py`, **fonte sola** per il banco (dentro la
  corsa, `_eval`) e per il ri-punteggio dei result salvati, e ha il suo gate
  `strumenti/prova-righello.py` — 16 casi con esito atteso dichiarato, mese
  abbreviato compreso, piu' il controllo che i due lettori usino la **stessa**
  funzione. La storia completa, incluso il falso positivo che il bug poteva
  regalare, e' nel registro dei post mortem.
- **Il conteggio del recupero, misurato e non a memoria**: il righello
  riparato recupera **30 su 50** campioni sbagliati nella fase 5 (la lettura a
  mano dei transcript ne aveva contati 32). Il numero che resta in faccia e'
  quello riproducibile dal comando, ed e' piu' severo della lettura a mano.

La fase 3 ha misurato il difetto vero del modo `small`: **il secondo salto**.
Un modello piccolo non apre la chiave che ha appena trovato — la 1.5B ha
fatto 57 ricerche e zero aperture, la 0.5B ha aperto il nome sbagliato 31
volte su 31. Il rimedio non e' un prompt migliore: e' togliere il salto.

### Notes

- **Il righello era il collo di bottiglia, non il modello** (fase 5, 2-12).
  La fase 5 (griglia identica alla 4, unica manopola `[S9]`) ha chiuso i turni
  sprecati — le richieste di `modo:"addestrata"` del 3B scendono da **49 a 0**
  e le chiamate da **126 a 60** — ma con il righello **letterale** del banco
  l'accuracy sembrava peggiorare sul 3B (85,42 -> 66,67%). I transcript dicono
  il contrario: su 50 campioni sbagliati nei tre modelli, **32 avevano il
  valore esatto nella risposta-tool** e avevano risposto in prosa ("January
  14, 2027" contro il gold `2027-01-14`). Riscrivendo il giudizio con le date
  lette in qualunque grafia (`strumenti/bench/ripunteggia.py`, che allora NON
  toccava i punteggi ufficiali — dal 3-12 il righello sta alla fonte e li tocca:
  vedi la voce in testa): ddbb **43,75 / 87,50 / 91,67%** contro il contesto
  pieno **79,17 / 83,33 / 91,67%**; la "vittoria" della fase 4 sul 3B
  (41/48 contro 32/48, p=0,006) diventa un **pareggio** (44/48 contro 44/48) e
  l'1.5B passa da pareggio a vantaggio nominale (44/48 contro 40/48, p=0,17,
  non significativo) — col righello riparato i primi due numeri salgono a
  **45,83 / 89,58%** e l'1.5B e' 43/48 contro 40/48, p=0,27. Entrambi i numeri restano nel README: pubblicare solo il
  righello che ci fa bella figura sarebbe la disonestà che il progetto dichiara
  di non volere.
- **La fase 4 ha spostato i numeri, e li sposta la diagnosi.** Stessa griglia
  della fase 3 (48 task x 2 bracci, Qwen2.5 0.5B/1.5B/3B su T4), una manopola
  sola: il codice del server col contratto `[S8]`. Prima: **0.0 / 0.0 / 50.0%**
  contro il contesto pieno a **72.9 / 64.6 / 66.7%**. Dopo: **35.4 / 64.6 /
  85.4%**. Test del segno sulle 48 coppie (accoppiamento verificato: 48/48
  gold uguali): 1.5B **pareggio** (31/48 contro 31/48, p=0.64), 3B **vittoria**
  (41/48 contro 32/48, p=0.006), 0.5B ancora sconfitta (17/48 contro 35/48,
  p=0.0007). Il valore arriva nella prima voce di `cerca` in 30/48, 45/48,
  48/48 dei campioni. Cio' che `[S8]` non ha curato: il 3B passa ancora un
  argomento che il profilo small non accetta (`modo:"addestrata"`), 49 volte su
  126 chiamate — l'errore che insegna lo salva, ma il costo e' nei numeri.
  Kernel `francescoseragni/ddbb-fase4`, pin `71d70a6`, preflight a cinque
  anelli passata sul log.

### Changed

- **Le manopole del budget escono dalla faccia `small`** `[S9]`: `valore_max`
  e `byte_max` non sono piu' negli schemi di `cerca` ne' di `apri`, e nel
  profilo piccolo il budget lo decide il **layer** con un tetto fisso di 128
  byte per voce, sempre dichiarato (`byte_totali`, `troncato`). Il motivo e'
  un difetto visto al banco: `valore_max: 0` vuol dire "nessun valore" mentre
  `byte_max: 0` vuol dire "nessun limite" — due polarita' opposte nello stesso
  schema, e un modello ha passato davvero lo `0`. Chi le manda lo stesso
  riceve la stessa politica gia' scelta per `modo`: l'errore che insegna, che
  nomina l'argomento e dice dove sta la decisione. I modi pieni non cambiano:
  li' le tre manopole restano pubblicate e in funzione. Il gate `[S9]` lo
  inchioda (schemi, descrizioni con il tetto dichiarato, 300 byte -> 128,
  manopola rifiutata 3 su 3, profilo pieno intatto).
- **Due casi d'uso, due cataloghi** `[S9]`: il profilo `small` non annuncia
  piu' l'argomento `modo` su `cerca` (schema senza `modo`, descrizione senza
  la parola "addestrata", tabella `FACCIA_SMALL[]`), e se `modo` arriva lo
  stesso la risposta e' l'errore che insegna DOVE si sceglie: all'avvio.
  Motivo misurato nella fase 4: con lo schema che lo pubblicava, il 3B ha
  chiesto `modo:"addestrata"` 49 volte su 126 chiamate. Nei modi pieni nulla
  cambia: li' `modo` esiste ed e' la via di fuga. Gate `[S9]`.

### Added

- **Il censimento del nostro uso** in testa al `README.md`: 331 chiamate alla
  memoria su 3307 chiamate di strumento in 18 giorni (10.0%), 30 voci vive
  per 51.287 byte, e **una chiave riscritta 32 volte** — la nota di consegna
  `in-corso/prossima-sessione`. Il caso d'uso dominante del db non e' la
  base di conoscenza: e' la nota di passaggio, letta a ogni rientro e
  uccisa quando entra nel repo (20 delle 50 chiavi scritte). Numeri dal
  giornale della sessione del client e da `audit`/`prefetch_stat`, con
  dichiarato cio' che NON misurano: nessun braccio di controllo, quindi
  nessuna promessa di velocita'.
- **Il banco esterno nel repo** (`strumenti/bench/`): i copioni delle fasi
  1-4, il costruttore dei kernel Kaggle e la nota d'ambiente, che prima
  vivevano solo in un clone gitignored su una macchina sola.
- **`cerca` che risponde** `[S8]`: nel modo `small` la risposta porta il
  **valore** delle prime voci, col patto di `[M12]` scritto accanto
  (`byte_totali` esatto, `troncato` vero/falso), `valore_max` 0..4096
  (default 128) e `con_valori:false` per la forma di ieri. Nei modi pieni i
  valori restano spenti: la risposta non cambia sotto i piedi.
- **`apri` che risolve** `[S8]`: se la chiave esatta non c'e', la cerca con
  lo stesso scorer di `cerca` e lo **dichiara** (`risolto_da`, `confidenza`);
  sotto soglia, o con `risolvi:false`, resta `null`. L'invenzione non e' un
  servizio.
- **Il banco del benchmark** (`banco/ddbb_memory.py`) dichiara le due
  promesse: la ricerca porta il valore, l'apertura risolve il namespace
  dimenticato.

## [0.1.0] - 2026-12-02

La prima versione, e il numero e' **0.1.0** perche' e' la verita': il
contratto e' scritto e misurato, ma le parti piu' giovani (i tre modi del
db e la ricerca addestrata) hanno poche settimane, e una 1.0 promette che
l'API non si muove. Il numero grande si prende quando il contratto si
congela, non quando fa bella figura.

Il motore, il layer MCP, il prefetcher, il gateway e i loro banchi di
prova con le soglie numerate; CI verde con `-Werror` e sei collaudi
ASan+UBSan.

### Added

- **Il motore** (`motore.h`/`motore.c`): arena con indice ordinato,
  tombstone, scadenze per tick del chiamante, un solo padrone per db
  `[I11]`, API a handle opaco e contratto scritto in testa al file.
- **Il write-ahead log** (`wal.h`/`wal.c`) e il `salva` atomico: ogni put
  e' inchiostrata prima dell'ack, il replay e' esatto e la coda monca si
  tronca dichiarandolo.
- **Il layer MCP** (`mcp_server.c`, 15 verbi): `get`, `put`, `sbircia`,
  `tutto_di`, `chiedi`, `intervallo`, `presente`, `del`, `avanza`, `audit`,
  `salva`, `prefetch_stat`, `cerca`, `giudica`, `dimentica`; budget in byte
  come argomento, errori che insegnano in italiano, silenzio invece di
  invenzione.
- **La ricerca permissiva `cerca`** `[M16]`: normalizzatore unico, scala di
  specificita' per segmento, confidenza dichiarata (mai 1.0), refuso di un
  carattere, classifica deterministica; il modo `addestrata` ripesa le
  forme col lessico imparato dai giudizi, con indice versione in ogni
  risposta.
- **I tre modi del db** `[S7]`: `deterministico` (default: quattordici
  verbi, non impara mai, un `_ricerca/log` inerte), `addestrata` (quindici
  verbi, default di `cerca` addestrata), `small` (tre verbi: `cerca`,
  `apri`, `ricorda`). Si scelgono con `MOTORE_MCP_MODO`, `initialize` li
  dichiara, e il verbo escluso risponde un errore che insegna il gemello.
- **Il prefetcher speculativo** (`prefetch.c`, `prefetch_hook.c`): la
  predizione dalla traccia di ragionamento, parcheggio con TTL, iniezione
  nel contesto, telemetria onesta (colpi liberi e indotti separati).
- **Il gateway** (`gateway.c`, `mcp_gateway.c`): la lavagna a un solo
  custode, N clienti sul filo TCP, un db un padrone.
- **I banchi**: un gate numerato per ogni invariante, `EXIT != 0` quando un
  contratto si rompe; sei collaudi sotto ASan+UBSan in CI.
- **Il pacchetto Python** (`python/`): client del filo MCP senza
  dipendenze, CLI `ddbb` (o `python -m ddbb`), binario precompilato cercato
  in `DDBB_BIN`, nel `PATH` o scaricato dal rilascio con verifica SHA256.
- **I binari precompilati** (`mcp_server`, `mcp_gateway`, `prefetch_hook`
  per Windows x86_64 e Linux x86_64) allegati al rilascio, costruiti da
  `strumenti/compila-rilascio.sh` a partire dal tag.

### Notes

- La misura: `cerca` p50 67-99 us / p99 104-145 us su 2000 chiavi, contro
  `chiedi` a p50 ~10 us. Il costo della permissivita' e' dichiarato, e resta
  tre ordini di grandezza sotto un giro di LLM.
- La corsa di benchmark (gBench, tre modelli da 0.5B a 3B, in `README.md`)
  dice che il collo di bottiglia dei piccoli e' la **permissivita'** e la
  scelta del verbo, non la semantica: e' la ragione per cui `cerca` e il
  modo `small` esistono.
