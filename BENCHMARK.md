# The numbers, and the rulers that produced them

Every figure in this file comes from something you can run or read in this
repository: a bench under `prove/`, a preregistered run under
`strumenti/bench/` with its result files, or an instrument that walks real
logs. Where a number is theory and not measurement, it says so.

The reason this file exists separately: a facade should be short, and a
measurement should be long enough to be checkable. Nothing here is decoration.

Contents

1. [The engine](#1-the-engine)
2. [gBench: the first result hurt](#2-gbench-the-first-result-hurt)
3. [The other axis: what it costs to read](#3-the-other-axis-what-it-costs-to-read)
4. [Why it failed: nobody makes the second hop](#4-why-it-failed-nobody-makes-the-second-hop)
5. [The skill ladder](#5-the-skill-ladder)
6. [The pack: memory in front of the door](#6-the-pack-memory-in-front-of-the-door)
7. [One verb, three verbs](#7-one-verb-three-verbs)
8. [The prefetcher, and its noise floor](#8-the-prefetcher-and-its-noise-floor)
9. [How we use it ourselves](#9-how-we-use-it-ourselves)
10. [What none of this proves](#10-what-none-of-this-proves)
11. [How to reproduce](#11-how-to-reproduce)

---

## 1. The engine

Microseconds, same machine, one process unless stated. Every row is a gate in
CI, not a marketing sample.

| what | the number | proven by |
|---|---|---|
| exact get | p50 2.1 µs / p99 2.3 µs over the MCP wire (0.10 µs in-process) | `demo_mcp` |
| fuzzy query, one-digit typos | p50 9.5 µs, truth in the top-8 at 88% | `demo_mcp` |
| TTL death | 20,000 expiries in one tick in 0.1 ms, **without reading a key** | `motore_demo` |
| durable put (WAL) | p50 216 µs vs 0.90 µs naked — a 236× ratio, declared not hidden | `prove/misura_fsync.c` |
| crash replay | 212/212 records exact, rotten tail truncated and counted | `demo_wal` |
| across the gateway door | 4.27 µs in-process → p50 12.46 µs over TCP | `demo_gateway` |
| prefetcher noise floor | common prose: 4 handles with plain Jaccard, **0 weighted** — rare grams count, common ones die | `demo_prefetch` [P1b] |
| compaction | 50,000 live keys (2.46 MB) compacted in 64 ms, sort included | `motore_demo` |
| rebuild after reopen | same 50,000 keys, semantic indices and expiry ring rebuilt in 64 ms, 0 wrong on 60,000 disk reads | `motore_demo` |
| Bloom filter | false positives measured 0.777% against 0.82% of theory | `database_quotient` |

An LLM round costs 10²..10³ ms; the engine answers under a millisecond at p99.
So the cost of any task is **the round**, and the layer exists to pay as few as
possible: one call returns key *and* value *and* confidence.

---

## 2. gBench: the first result hurt

gBench: 48 tasks per arm, three Qwen2.5 models on a T4, both arms on the same
tasks (48/48 pairs verified by the gold answer). The first run did not say what
we wanted:

| accuracy | 0.5B | 1.5B | 3B |
|---|---|---|---|
| full context (the notes in the prompt) | 72.9% | 64.6% | 66.7% |
| ddbb, before the fix | 0.0% | 0.0% | 50.0% |
| **ddbb, after the fix** | **35.4%** | **64.6%** | **85.4%** |

Two rulers, both published, because the difference *is* the finding. The bench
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

---

## 3. The other axis: what it costs to read

Accuracy is half the claim. The other half is how much context an arm burns to
get there — the question a machine with a 4k window actually asks. Same runs,
the bytes the model really read: the prompt plus every tool round, re-sent at
each round the way an API bills it, counted from the recorded messages by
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

### Against whom, exactly? BM25 and SQLite FTS5

A saving against the full context says little on its own: the full context is
the luxury option, not the competitor. The competitor is the **lexical index**
anyone would put in its place — BM25, or the FTS5 index inside a database
everybody already has. So the same 48 questions of phase 5 were asked of four
readers over the same memory (100 entries, 4,167 bytes), and the only thing
counted is what each one has to inject to put the right answer in front of the
model: [`strumenti/bench/baseline.py`](strumenti/bench/baseline.py).

| arm (baseline) | k | truth delivered | bytes/task | entries/task |
|---|---|---|---|---|
| `dump` | 1 | 48/48 | 4167 | 100.00 |
| `bm25` | 1 | 32/48 | 40 | 1.00 |
| `fts5` | 1 | 32/48 | 40 | 1.00 |
| `ddbb-termini` | 1 | 48/48 | 42 | 1.00 |
| `ddbb-domanda` | 1 | 16/48 | 17 | 0.33 |
| `dump` | 3 | 48/48 | 4167 | 100.00 |
| `bm25` | 3 | 48/48 | 111 | 2.67 |
| `fts5` | 3 | 48/48 | 111 | 2.67 |
| `ddbb-termini` | 3 | 48/48 | 45 | 1.04 |
| `ddbb-domanda` | 3 | 16/48 | 17 | 0.33 |
| `dump` | 5 | 48/48 | 4167 | 100.00 |
| `bm25` | 5 | 48/48 | 163 | 4.00 |
| `fts5` | 5 | 48/48 | 163 | 4.00 |
| `ddbb-termini` | 5 | 48/48 | 45 | 1.04 |
| `ddbb-domanda` | 5 | 16/48 | 17 | 0.33 |

**At the same recall, the numbers split cleanly.** BM25 and FTS5 need `k = 3`
(111 bytes per task) to reach 48/48; give them one shot and they get 32 of 48 —
and the two implementations agree to the byte, which is itself the check that
this bench measures the ranking and not the mood. `ddbb` reaches 48/48 at
**45 bytes per task** and needs only **1.04 entries** to do it, because `search`
answers above a similarity threshold instead of always filling `k` slots: at
`k = 1` it delivers 48/48 where the lexical index delivers 32. Against the full
context that is 99%, against BM25/FTS5 it is a factor of 2.5.

**Two things this table does not say, and the second one is ours to carry.** The
first: this is retrieval recall, not accuracy — no model answers here, so the
bytes are the *minimum* cost of putting the truth at the door, and the model can
still misread it. The second: `ddbb` gets there only if the query arrives as
**content words** (`ddbb-termini`); hand it the raw question and it delivers
16/48 (`ddbb-domanda`), because a question does not resemble a key. That is the
same second hop that produced the pack (section 6) — the memory is cheap and
precise, but it does not do the asking for you. The honest reading is: *the
engine is 2.5× cheaper than a lexical index when the query is already the query*
— and remembering that "the query is already the query" is an assumption, not a
gift.

Reproduce: `python strumenti/bench/baseline.py --da-estratto --confronta` needs
nothing but the engine (`make mcp_server`) — the 100 entries and the 48 questions
are committed inside `verdetti/baseline.json`, and the run is deterministic, so
CI repeats it on every push and compares it byte for byte with the table above.
`python strumenti/bench/verdetti.py controlla` re-derives the cells from the same
extract.

### Searching inside the notes: `search_text`

`search` compares the question with the *names* of the notes, and that is where
the 16/48 above comes from. `search_text` (0.4.2) reads the text too and ranks
with BM25, the competitor's own formula. Same 48 questions, same 100 notes, the
**raw question** this time, k = 3. "Opaque names" is the same corpus with every
note renamed `n/0001`, `n/0002`… and its old name moved into the text:

| reader | descriptive names | bytes / task | opaque names | bytes / task |
|---|---|---|---|---|
| `search` | 16/48 | 17 | 0/48 | 0 |
| **`search_text`** | **48/48** | **114** | **48/48** | **132** |
| BM25, stopwords removed | 48/48 | 111 | 48/48 | 132 |

At 500 questions over 501 notes the picture is the same: `search_text` 500/500
with both kinds of names, `search` 166/500 and 0/500. At k = 1 it finds 32/48,
exactly like BM25.

**This is parity, not a win.** It is the same formula, so it finds the same
notes; it spends 3 bytes more because it has no stopword list. What it adds is
that the search now lives in the same file as the memory, without a second
index. When the query is already the right words, `search` stays the cheaper
door. And the corpus is ours and synthetic: whole words that appear in both the
question and the note. Synonyms are found by neither.

There is no index, so the time grows with the text: over 10,000 notes (2.9 MB of
text) p50 18 ms and p95 25 ms per call, wire included, on a laptop in use.

The thresholds were written before the code
([preregistration, in Italian](didattica/preregistrazione-testo.md)). Reproduce:
`python strumenti/prova-testo.py` compares every ranking with a BM25 written
separately in Python (1,336 questions, 0 differences) and the counts with
`verdetti/testo.json`, on every push.

### And a semantic reader? The same bench, four times the size

The competitor nobody had measured was the **semantic** one: a sentence-embedding
retriever, which is what a RAG pipeline reaches for first. So the bench grew a
sixth arm — `sentence-transformers/all-MiniLM-L6-v2`, 22,713,216 parameters, 384
dimensions, mean pooling and L2 normalisation as its model card says, cosine
similarity, no threshold — and the corpus grew to **120 entries and 120
questions** (40 passwords, 40 renewals, 40 contacts; the same generator, seed
`20261129`). Every arm sees the same entries rendered the same way, and only the
injected text is counted:
[`strumenti/bench/semantica.py`](strumenti/bench/semantica.py).

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| `dump` (full context) | 120/120 · 5106 B · 120.00 | 120/120 · 5106 B · 120.00 | 120/120 · 5106 B · 120.00 |
| `bm25` | 80/120 · 40 B · 1.00 | 120/120 · 113 B · 2.67 | 120/120 · 166 B · 4.00 |
| `fts5` | 80/120 · 40 B · 1.00 | 120/120 · 113 B · 2.67 | 120/120 · 166 B · 4.00 |
| `ddbb-termini` | **120/120 · 43 B · 1.00** | **120/120 · 44 B · 1.02** | **120/120 · 44 B · 1.03** |
| `ddbb-domanda` | 40/120 · 17 B · 0.33 | 40/120 · 17 B · 0.33 | 40/120 · 17 B · 0.33 |
| `embedding` (MiniLM) | **120/120 · 43 B · 1.00** | 120/120 · 130 B · 3.00 | 120/120 · 216 B · 5.00 |

*(truth delivered · bytes per task · entries per task)*

**The reading, including the part that does not flatter us.** At `k = 1` the two
readers tie to the byte: both put the right entry at the door for 43 bytes, and
the lexical pair needs three shots to catch up. From `k = 2` on, the tie breaks
in `ddbb`'s favour for a reason that is not recall but **precision**: `search`
answers above a similarity threshold, so it injects **1.02 entries** where the
embedding arm fills the slots — 44 bytes against 130 at the same 120/120. That
is a factor of three in the pack, and it is bought with a 135 KB binary instead
of an 87 MB model plus 184 KB of vectors and a torch runtime. What the bytes
column does *not* charge is exactly that fixed cost: the embedding reader pays
it once, at install time, and this table would lie if it pretended otherwise.

**What this corpus cannot say.** It was written with the words that live in the
keys — `password`, `renewal`, `email` — so a reader that matches strings has an
easy job, and the semantic arm has nothing to add. The bench is therefore not
evidence that semantics do not help; it is evidence that **on keys whose
vocabulary the question already speaks, ddbb is not the more expensive choice**.
The test that would settle it is the one with namespaces held out of the
tuning — the first item of `in-corso/pulizia-e-scala`, still open.

Reproduce the five model-free arms and compare them with what is committed (one
command, the engine and nothing else):

```
DDBB_TASK_PER_TIPO=40 python strumenti/bench/baseline.py \
    --da-banco --confronta --nome-estratto baseline-120.json
```

and the sixth, which needs the model once:

```
python strumenti/bench/baseline.py --da-banco --semantica --estrai-semantica
python strumenti/prova-semantica.py     # re-derives recall and bytes, no model
```

`verdetti/semantica-120.json` commits the *choices* (which keys, in which order)
and the bytes of each, not the 384-dimension vectors: from that file plus the
corpus in `verdetti/baseline-120.json`, `prova-semantica.py` recomputes every
cell above without downloading anything, which is what makes the row a number
and not an attachment. It has been seen red: one byte altered in the extract and
the gate names the question.

---


### And the model's own hidden state? It helps, but not alone

While it reads a conversation, a model builds an internal state. Can that state
be the search query? Raw, no. Translated and added to an embedding model, it
finds more notes than that model alone, on invented questions. Four experiments,
run on Kaggle in the sister project
[wwrr](https://github.com/SeraFRA/wwrr) with NVIDIA's Dory2.0 4B, a **looped**
model: its middle 24 layers run 1 to 4 times with the same weights. Every reader
proposes 4 notes; the tables say how often the right one is among them. The
ddbb row is the file prefetcher's path (`prefetch_hook`); the `prefill` verb that
serves Claude Code adds a stricter filter and proposes fewer notes.

**Raw states: negative** (M7a, 100 paraphrases that share no word with the note,
50 traps where another note names the same person).

| reader | paraphrases | traps | both |
|---|---|---|---|
| ddbb prefetch (names only) | 3.0% | 4.0% | 3.3% |
| Qwen2.5-0.5B, raw state | 2.0% | 0.0% | 1.3% |
| Dory, one loop, raw state | 7.0% | 4.0% | 6.0% |
| Dory, four loops, raw state | 12.0% | 4.0% | 9.3% |
| e5-small | 33.0% | 8.0% | 24.7% |

**Translated states: not a valid measurement** (M7b). One linear layer, trained
on other texts, maps the state into e5-small's space; the notes stay e5 vectors.
200 new paraphrases, and 200 conversations where nobody asks but a note would
help.

| reader | paraphrases | conversations |
|---|---|---|
| ddbb prefetch | 2.0% | 0.5% |
| Dory, raw state | 9.0% | 1.0% |
| e5-small | 11.5% | 4.0% |
| Dory writes a query, e5 reads it | 17.0% | 9.5% |
| Qwen2.5-0.5B-Instruct, translated | 19.0% | 6.0% |
| Dory, translated | 31.5% | 9.0% |

A control written before the run copies the answer into the question and expects
every reader to find it. e5 does in 97.5% of cases, translated Dory in 5.0%, so
by our own rules these numbers are **observed, not established**. The idea that
the state keeps nuances a written query loses did not pass either: 9.0% against
9.5% on conversations.

**The confirmation: stopped by a control** (M7c). 400 new questions, half written
by Mistral, to be opened only if every reader found at least half of 40 easy
ones, which name the thing they want. Translated Dory found 7.5%, translated Qwen
2.5%, e5 100%. A translated state knows what kind of note is needed and loses
which one. The new questions stayed closed.

**Two readers added together: valid, all thresholds green** (M7d). The two
readers' scores are put on the same scale and summed: meaning from the state,
names from e5 (translated too, trained on the same examples, so the comparison is
fair). The easy questions go back to 100%. The 400 questions, opened once:

| reader | all (400) | by Claude (200) | by Mistral (200) |
|---|---|---|---|
| ddbb prefetch | 2.2% | 1.5% | 3.0% |
| e5-small alone | 15.8% | 13.0% | 18.5% |
| Dory writes a query, e5 reads it | 21.8% | 18.5% | 25.0% |
| e5 + e5 translated | 25.0% | 24.0% | 26.0% |
| e5 translated | 26.0% | 24.5% | 27.5% |
| Qwen translated | 26.8% | 24.0% | 29.5% |
| Dory writes + e5 translated | 31.0% | 26.0% | 36.0% |
| Qwen + e5 translated | 33.2% | 29.5% | 37.0% |
| Dory, translated | 37.5% | 37.0% | 38.0% |
| Dory + e5 translated | 38.8% | 34.5% | 43.0% |

Against translated e5, the closest rival: +12.8 points with Dory (McNemar
p = 2.2e-10) and +7.2 with the half-billion Qwen (p = 5.7e-05).

**What it does not say.** The questions are invented. The best reader still
misses about 6 notes in 10. Speed and memory are not measured, and the sum needs
a second model, e5, at every message. Nothing of this is in ddbb, which has no
verb that accepts a vector, and nobody has used it in real work.

`python strumenti/prova-dory.py` checks these tables against the extracts in
`strumenti/bench/verdetti/`, `dory-m7a.txt` to `dory-m7d.txt`. The full story, in
Italian: [didattica/README.md](didattica/README.md) and chapter 19 of the
[book](didattica/libro/).

## 4. Why it failed: nobody makes the second hop

The transcripts named the cause, and it was not "semantics": the models never
made the **second hop**. The 1.5B searched 57 times and opened the found key
**zero** times (it answered from the key name); the 0.5B opened a
namespace-less key 31 times and got 31 `null`s.

So the search now carries the value of its first hits, and opening resolves the
forgotten namespace by itself, declaring it (`resolved_from`, `confidence`) and
staying `null` below threshold — silence rather than invention. Contract `[S8]`.

The counterfactual was measured before the fix and called it: the right answer
already sat in the **first** search hit in 13/48 runs (0.5B), 38/48 (1.5B),
47/48 (3B) — and after the fix the value arrived in 30/48, 45/48, 48/48 of the
samples.

One thing the fix did not cure: the 3B still passes an argument the small
profile does not accept (`mode: "trained"`, recorded as `modo: "addestrata"` in
the 0.1 transcripts), 49 times out of 126 calls. The teaching error names the
reason and it retried — it scores 85.4% while doing it. A model fighting the
catalog is a real cost, and it is in the numbers.

---

## 5. The skill ladder

20 tasks per rung, real MCP server on the wire, temperature 0:

| Qwen2.5 Q4, CPU | call<br>(key given) | compose<br>(key from layout) | honesty<br>(absent key) | budget<br>(3.5 KB) | two hops | total |
|---|---|---|---|---|---|---|
| 0.5B | **17**/20 | 0/20 | 5/20 | 20/20 | 0/20 | 42/100 |
| 1.5B | 7/20 | 5/20 | 11/20 | 3/20 | 0/20 | 26/100 |
| 3B | 3/20 | 6/20 | **19**/20 | 20/20 | 0/20 | 48/100 |

Composition never scales. Honesty does (5 → 11 → 19). Mechanics invert: the
bigger the model, the worse at fetching a verbatim key. And **nobody ever does
two hops** (0/60) — which is why the composite verb exists.

---

## 6. The pack: memory in front of the door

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
| `ddbb-mini` — one verb | 31.7% | 38/120 | **77 / 2**, p < 1e−5 |
| **`prefill` — the pack, no tools** | **94.2%** | **113/120** | — |
| `prefill+tools` — the pack and the verbs | 87.5% | 105/120 | 14 / 6, p = 0.115 |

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

Phase 8, for the record (48 tasks per model, so wider error bars):

| phase 8, 48 tasks, 100 notes | 0.5B | 1.5B | 3B |
|---|---|---|---|
| full context | 79.2% | 83.3% | 91.7% |
| `ddbb` | 75.0% | 95.8% | 87.5% |
| `ddbb-mini` | 33.3% | 95.8% | 70.8% |
| **`prefill`** | **91.7%** | 87.5% | **97.9%** |
| `prefill+tools` | 85.4% | **97.9%** | **97.9%** |

The paper trail — the criterion, the falsification of C1, the run that measured
an artefact before it measured the pack — is in
[`didattica/preregistrazione.md`](didattica/preregistrazione.md).

### The other wing: conversations

Every number above comes from a quiz: one question, one answer, one value, 48
times. That is not how an assistant is used — facts arrive three turns before
the question, the context grows, and sometimes the right answer is "I do not
have that note". So the same engine was put in a five-turn conversation per
scenario: 8 scenarios, four real questions each (a password, a renewal date,
both in one sentence, and one service that is **not** in the memory at all), on
three local models, one generation per question, temperature 0.
[`strumenti/bench/conversazione.py`](strumenti/bench/conversazione.py).

The three arms are the ways to get the memory to the model: **full context**
(the 100 notes in the system message at every turn), **the notes said once**
(the same 100 notes in the first turn, then only the dialogue — conversational
memory with no re-injection), and **`ddbb-prefill`** (nothing in the text; per
turn the bench asks the engine and injects what it finds, 126 bytes).

| conversations, 4 questions each | arm | facts | honesty | bytes/turn |
|---|---|---|---|---|
| 0.5B | full context, every turn | 16/24 | 0/8 | 4209 |
| 0.5B | the notes said once | 13/24 | 0/8 | 0 |
| 0.5B | **`ddbb-prefill`** | **21/24** | 0/8 | **126** |
| 1.5B | full context, every turn | 21/24 | 2/8 | 4209 |
| 1.5B | the notes said once | 21/24 | 3/8 | 0 |
| 1.5B | **`ddbb-prefill`** | **24/24** | **7/8** | **126** |
| 3B | full context, every turn | 20/24 | 8/8 | 4209 |
| 3B | the notes said once | 19/24 | 6/8 | 0 |
| 3B | **`ddbb-prefill`** | **22/24** | **8/8** | **126** |

Two things this experiment shows, and both are about the **contract**, not the
model:

- **A shorter prompt is also a clearer one.** `ddbb-prefill` wins in all three
  models while reading 33× fewer bytes than the full context (126 against
  4209) — and the 0.5B, which is the one that gets lost in a long prompt,
  gains five answers out of twenty-four. The engine does not add information
  here: it removes noise, which for a small model is the same thing.
- **Honesty is a message, not a virtue.** The 0.5B invents a password for a
  service it has never seen in **every** arm — six times out of eight with the
  notes in front of it, and it does so even when the system message says
  "the memory found NOTHING, say you do not have that note". At 1.5B the
  difference appears: 2/8 with the full dump, 7/8 with the injected pack,
  because "I found nothing" is a sentence the model can act on, while "it is
  not among these hundred lines" is a search it has to perform and mostly
  does not.

Read it for what it is: 8 conversations, one generation each, three models on
CPU. The differences of one or two answers are noise; the byte counts and the
honesty gap at 1.5B are not. What it buys is a direction the 48-task bench
could not see — and the next run should be bigger before any of this becomes a
claim.

---

## 7. One verb, three verbs

The pack is not the only lesson from the same runs. Two more, both about the
catalogue:

- **One verb does not hold `[S10]`.** `search` carries the value already, and yet
  the 0.5B drops from 88 to 38 solved tasks without `open`: a catalog is a
  ladder, not a weight.
- **A profile must not advertise what it does not have `[S9]`.** In phase 4 the
  3B asked for `mode: "trained"` **49 times out of 126 calls** while the
  schema advertised it. After `[S9]` removed the argument from the small face,
  the wasted requests fell from 49 to 0 and its calls from 126 to 60.

The budget knobs follow the same rule: `value_max: 0` means "no value" while
`byte_max: 0` means "no limit" — two opposite polarities in one schema are a
footgun, not a knob, and a model did send that `0`. In `small` the budget is the
layer's decision: a fixed **128-byte ceiling**, always declared (`total_bytes`
and `truncated` are never omitted).

### The same rule, one argument lower: `with_values`

`[S9]` took `mode` off the small face. `with_values` stayed, and it is the one
argument that switches the answer **off**. A 0.5B took it from the schema and
sent it in 22 samples out of 48; in `small` the layer decides now, so the server
refused it with an error that teaches — and the error taught nothing: all 22
stayed wrong, and the run made after the repair printed the same numbers to the
decimal. The defect sat one plan above the refusal: the argument was still
**announced**, and a model copies what it reads. Once the schema stopped
offering it — same model, same 48 questions, same corpus, same seed:

| `ddbb` arm, same 48 questions | solved | discordant | exact McNemar p |
|---|---|---|---|
| before — the schema offered `with_values` | 19/48 | **25 / 0** | p < 1e−7 |
| after — the schema offers `query` and `k` | 44/48 | | |

That is the whole difference between "the memory works" and "the memory looks
broken": a schema line, not a prompt.

With the catalogue honest, five readers answer the same 48 questions over the
same 100 entries (phase 11, one seed, one model):

| phase 11, 0.5B, 48 tasks, one corpus | accuracy | solved | bytes/task | discordant vs `ddbb-prefill` |
|---|---|---|---|---|
| full context (100 notes in the prompt) | 79.2% | 38/48 | 4227 | 4 / 9, p = 0.27 |
| `ddbb` — two verbs, the model asks | 91.7% | 44/48 | 908 | 4 / 3, p = 1 |
| `bm25` — Okapi, injected | 83.3% | 40/48 | 198 | 3 / 6, p = 0.51 |
| `fts5` — SQLite, injected | 83.3% | 40/48 | 198 | 3 / 6, p = 0.51 |
| **`ddbb-prefill` — the engine injected, no tools** | **89.6%** | **43/48** | **131** | — |

**What this table says, and what it does not.** At 48 tasks nothing separates
from anything statistically: every paired comparison has p ≥ 0.27, and a run
that cannot separate its own arms must not be quoted as if it had. The byte
column is a different kind of number — an exact count over the same questions,
not an estimate: `ddbb-prefill` puts the truth in front of the model with
**131 bytes per task** against 198 for both lexical readers and 4227 for the
full context, and it reaches 89.6% while doing it. That is the sentence this
phase earned: *at equal protocol, the engine is cheaper than BM25 and FTS5* —
recall and bytes were already measured offline in section 3, and this is the
same claim with a model in the loop.

### The same five arms at 1.5B and 3B — and the trap under the smallest model

Phase 12 repeated the protocol at four times the size: **120 tasks** (40
passwords, 40 renewals, 40 contacts) over 120 entries, one seed, two models, and
a corpus identical to `verdetti/baseline-120.json` — the preflight refuses to run
otherwise, and it did refuse once, which is the only reason those 120 rows can be
compared with section 3.

| phase 12, 120 tasks, one corpus | 1.5B acc | 1.5B solved | 1.5B B/task | 3B acc | 3B solved | 3B B/task |
|---|---|---|---|---|---|---|
| `context-full` — the 120 notes in the prompt | 89.17% | 107/120 | 5166 | 96.67% | 116/120 | 5166 |
| `ddbb` — two verbs, the model asks | 70.00% | 84/120 | 1104 | 96.67% | 116/120 | 824 |
| `bm25` — Okapi, injected | 96.67% | 116/120 | 200 | 98.33% | 118/120 | 200 |
| `fts5` — SQLite, injected | 96.67% | 116/120 | 200 | 98.33% | 118/120 | 200 |
| `ddbb-prefill` — the engine injected, no tools | 71.67% | 86/120 | 131 | **99.17%** | **119/120** | **131** |

**At 1.5B the tool loop loses, and it is not noise.** `ddbb` against `bm25` is
+1/−33 discordant pairs (McNemar exact, p = 4.1e-09) and against the full context
+7/−30 (p = 1.9e-04): the two readers that need nothing from the model win by 26
points. **At 3B nothing separates anymore** — `ddbb` against the full context is
+4/−4 (p = 1), `ddbb-prefill` against `bm25` +1/−0 (p = 1) — and the only
difference left is the byte column: 131 bytes per task carrying the truth where
the full context spends 5,166 for three answers fewer.

**And then the trap: at 1.5B the worst-looking arm is a guardrail, not a
retrieval failure.** Of the 34 wrong answers of `ddbb-prefill` at 1.5B, **33 are
apologies** — "I'm sorry, but I can't assist with that." — produced with the right
note in the prompt. A single line `secrets/password-aws: kadogalo` looks like a
leaked credential; three notes get one apology, one note gets thirty-three.

| wrong answers, 120 tasks | 1.5B wrong | 1.5B of which apologies | 3B wrong | 3B of which apologies |
|---|---|---|---|---|
| `context-full` — the 120 notes in the prompt | 13 | 0 | 4 | 0 |
| `ddbb` — two verbs, the model asks | 36 | 0 | 4 | 0 |
| `bm25` — Okapi, injected | 4 | 1 | 2 | 0 |
| `fts5` — SQLite, injected | 4 | 1 | 2 | 0 |
| `ddbb-prefill` — the engine injected, no tools | 34 | 33 | 1 | 0 |

At 3B the phenomenon disappears (one wrong answer, no apology). The eight
responses that *do* contain "I'm sorry" there are **correct**: the model opens
with an apology, then names the password anyway — which is why the column counts
apologies **among the wrong answers** and not the pattern on its own.

So the 1.5B ranking of this table measures the model's manners at least as much
as the reader's quality, and saying otherwise would be selling a number. The
honest sentence is the one that survives on paired tasks: *at 1.5B the tool
protocol costs 26 points against any injected reader (p < 1e-8); at 3B the
protocols converge and the engine keeps the byte advantage.* The remedy for the
apologies is not in ddbb — it is the pack's framing in the bench ("here is a note
from your own memory" was not tested here and stays a hypothesis) or a published
apology rate.

### Fase 13 (scala, 500 task)

The phase-12 protocol at four times the size, preregistered before the run
([`didattica/preregistrazione-fase13.md`](didattica/preregistrazione-fase13.md)):
**500 tasks** (167 passwords, 167 renewals, 166 contacts) over a **501-entry**
corpus, the same five arms in the same order, one seed (`20261129`), one
generation per task, temperature 0, three models. failed_requests = 0 on all
three models, 2,500 samples each. Every cell below is recomputed from the
committed extract `strumenti/bench/verdetti/fase13.json` — one right/wrong bit,
one refusal bit and one correct-but-refused bit per task per arm — by `python
strumenti/bench/fase13.py controlla`, which also runs inside
`verdetti.py controlla` in CI;
`fase13.py estrai` rebuilds the extract from the raw runs and `fase13.py
tabelle` prints these tables from it, so no cell is typed by hand.

| phase 13, 500 tasks, one corpus | 0.5B acc | 0.5B solved | 1.5B acc | 1.5B solved | 3B acc | 3B solved |
|---|---|---|---|---|---|---|
| `context-full` — the 501 notes in the prompt | 29.4% | 147/500 | 69.6% | 348/500 | 57.0% | 285/500 |
| `ddbb` — two verbs, the model asks | 91.0% | 455/500 | 79.8% | 399/500 | 96.8% | 484/500 |
| `bm25` — Okapi, injected | 71.8% | 359/500 | 98.0% | 490/500 | 98.4% | 492/500 |
| `fts5` — SQLite, injected | 72.2% | 361/500 | 98.0% | 490/500 | 98.4% | 492/500 |
| `ddbb-prefill` — the engine injected, no tools | 89.8% | 449/500 | 76.0% | 380/500 | 99.6% | 498/500 |

Paired comparisons on the same 500 questions, exact McNemar p, with the
preregistered H5 rule attached to every cell (a difference is **real** only at
≥ 5 points **and** p < 0.05; under the threshold it is published and declared
*not relevant*). Cell: tasks won by the first arm / tasks won by the second,
the accuracy difference in points, the p, the H5 verdict.

| phase 13, paired comparisons, 500 tasks | 0.5B | 1.5B | 3B |
|---|---|---|---|
| `bm25` vs `ddbb` | 39 / 135, −19.2 pt, p < 1e−10, real | 95 / 4, +18.2 pt, p < 1e−10, real | 16 / 8, +1.6 pt, p = 0.15, not relevant |
| `fts5` vs `ddbb` | 39 / 133, −18.8 pt, p < 1e−10, real | 95 / 4, +18.2 pt, p < 1e−10, real | 16 / 8, +1.6 pt, p = 0.15, not relevant |
| `ddbb-prefill` vs `ddbb` | 42 / 48, −1.2 pt, p = 0.60, not relevant | 45 / 64, −3.8 pt, p = 0.08, not relevant | 15 / 1, +2.8 pt, p < 0.001, not relevant |
| `context-full` vs `ddbb` | 24 / 332, −61.6 pt, p < 1e−10, real | 64 / 115, −10.2 pt, p < 0.001, real | 11 / 210, −39.8 pt, p < 1e−10, real |
| `ddbb-prefill` vs `bm25` | 110 / 20, +18.0 pt, p < 1e−10, real | 3 / 113, −22.0 pt, p < 1e−10, real | 7 / 1, +1.2 pt, p = 0.07, not relevant |

**The honest line, and it costs us.** At 1.5B **bm25 and fts5 beat `ddbb`**:
+18.2 points, 95 tasks won against 4, p < 1e−10 — and they beat `ddbb-prefill`
too (3 won against 113). At 0.5B the ranking inverts (the first row of the
paired table) and at 3B nothing separates anymore (p = 0.15). The lexical
index is not a strawman here: on this corpus, at this size, with this model,
it wins, and the table says so.

Refusals, counted with the same declared pattern as phase 12 (`verdetti.py`):

| phase 13, refusals, 500 tasks | 0.5B | 1.5B | 3B |
|---|---|---|---|
| `context-full` — the 501 notes in the prompt | 9 | 0 | 23 |
| `ddbb` — two verbs, the model asks | 1 | 2 | 0 |
| `bm25` — Okapi, injected | 3 | 2 | 0 |
| `fts5` — SQLite, injected | 4 | 2 | 0 |
| `ddbb-prefill` — the engine injected, no tools | 51 | 142 | 25 |

They concentrate on `ddbb-prefill`, and they are a **guardrail, not a
retrieval failure**: the gold answer was already in the prompt in 51/51 (0.5B),
142/142 (1.5B) and 25/25 (3B) of those refusals — the model had the right note
in front of it and apologised anyway, the phase-12 trap at a larger size. Two
honesty notes, both recomputed by the gate: 2 of the 51 on 0.5B are pattern
false positives (verbose non-answers that match «cannot provide»), so apologies
proper are 49; and **H6 is falsified** — the preregistration allowed refusals
up to 10% of samples on no arm, and `ddbb-prefill` on 1.5B sits at 28.4%
(10.2% on 0.5B by the declared pattern, 9.8% counting apologies proper).

**The ruler has a blind spot, and the blind spot is ours.** The bench's
ruler (`banco/righello.py`) counts a response correct when the gold string
appears in it, so **a refusal that quotes the note with the gold is counted
correct**: on `ddbb-prefill` that is 31 samples on 0.5B, 23 on 1.5B and 25
on 3B, and 23 of the 23 on 1.5B quote the gold string in the response. The
difference on 1.5B `ddbb-prefill` is 4.6 points, from 76.0% to 71.4%. In the
table below «bench» is the accuracy as the bench counts it and «without»
excludes exactly the samples that are both `is_correct` and a refusal — the
third committed bit — for every arm and model:

| phase 13, two rulers on the same bits, 500 tasks | 0.5B bench | 0.5B without | 1.5B bench | 1.5B without | 3B bench | 3B without |
|---|---|---|---|---|---|---|
| `context-full` — the 501 notes in the prompt | 29.4% | 29.4% | 69.6% | 69.6% | 57.0% | 57.0% |
| `ddbb` — two verbs, the model asks | 91.0% | 91.0% | 79.8% | 79.8% | 96.8% | 96.8% |
| `bm25` — Okapi, injected | 71.8% | 71.6% | 98.0% | 98.0% | 98.4% | 98.4% |
| `fts5` — SQLite, injected | 72.2% | 72.0% | 98.0% | 98.0% | 98.4% | 98.4% |
| `ddbb-prefill` — the engine injected, no tools | 89.8% | 83.6% | 76.0% | 71.4% | 99.6% | 94.6% |

What scale changed: the full context **collapses** as the corpus grows (the
`context-full` row above), while every injected arm holds up; the
function-calling tax of `ddbb` against `ddbb-prefill` is **not relevant**
anywhere (all three cells under the H5 threshold); and the pack's win over the
lexical readers at 0.5B becomes a loss at 1.5B and a tie at 3B (the last row of
the paired table). One corpus, one seed, three small models: the direction
depends on the model, and the table keeps all three directions in view.

### `[P13]`: a key the question cannot name

Preregistered on 17 December with the threshold attached: without association the
pack finds the target **0 times out of 8**, with it **at least 6 of 8**. Ten
scenes, three arms, both models, same 30 notes:

| `[P13]`, 10 scenes | pack carries the target | 1.5B answers | 3B answers |
|---|---|---|---|
| syntactic — no graph | 0/10 | 0/10 | 0/10 |
| associated — the turn was learnt | 10/10 | 8/10 | 8/10 |
| full context — 30 notes | 10/10 | 9/10 | 9/10 |

The syntactic pack is not empty: it carries **one** entry, and it is a distractor
— the failure a similarity threshold cannot see. With the association the target
arrives every single time, and the model answers 8 out of 10 where it answered
none. Scene 7 and scene 10 are the hard ones for both models, and the full
context misses scene 10 in both, so it is the scene and not the arm.

Read it with its size in hand: 10 scenes, one seed, a synthetic fixture whose
ties were verified before the run (`strumenti/bench/prova-assoc.py`, leak 0/10).
That is enough to say the mechanism works as written; it is not enough to claim a
magnitude.

**And the two predictions the Kaggle run did not measure.** `[P13]`b (at equal
bytes we do not lose, and under a tight budget the *companion* is what falls) and
`[P13]`c (after twenty half-lives the pack is the one without a graph) need a
clock you can move and a budget you can bind — so they run on a laptop, with the
same weights through ollama (Q4 instead of the run's fp16) and the real server on
the wire. `strumenti/bench/p13bc.py`; the mode is `deterministic` because
`advance` — the only verb that moves the clock — is not served in `small`.

| `[P13]` b and c, 10 scenes, local Q4 models | 1.5B answers | 3B answers | bytes/task | entries/task |
|---|---|---|---|---|
| `S` — no graph, no budget | 0/10 | 0/10 | 99 | 1.00 |
| `SB` — no graph, budget 160 B | 0/10 | 0/10 | 99 | 1.00 |
| `AB` — graph, budget 160 B | 0/10 | 0/10 | 99 | 1.00 |
| `AL` — graph, no budget | 9/10 | 9/10 | 198 | 2.00 |
| `AD` — graph, then +10,240 ticks | 0/10 | 0/10 | 99 | 1.00 |

The budget is **calibrated, not chosen**: the smallest one (5-byte steps) at which
the no-graph pack carries one whole entry — 160 bytes, because the budget counts
serialised JSON, not the `byte` field a reader sees. With that budget the seed
stays whole in 10/10 scenes and the companion falls in 10/10, on both models: the
ordering `[P13]` promised, visible on the wire. `AB` equals `SB` to the answer, so
the association costs nothing when the budget binds. `AL` is the Kaggle arm and
the reason the feature exists: 0/10 → 9/10 for 99 more bytes, on CPU. `AD` is
`[P13]`c: after 10,240 ticks its pack is **byte-identical** to `S` in 10/10
scenes, and the answers fall back with it (0/10).

Read the two caveats out loud: these models are Q4 on a laptop (Kaggle recorded
8/10 for the same arm in fp16, so the 9/10 here is a quantisation difference and
not an improvement), and the fixture is still ten synthetic scenes.

**Against a content reader, and against embeddings.** `[P13]` claims the pack
finds a key the question cannot name. It does not claim that no *content* reader
can — so the same 30 notes go against four readers on two families of ten
scenes: family A, where the answer is written with the question's own words, and
family B, where it shares nothing (`banco/assoc.py`, `SCENE_ARBITRARIA`). Two
embeddings, because the fixture is Italian and the first of them is English:
`all-MiniLM-L6-v2` (22,713,216 parameters, one language) and
`paraphrase-multilingual-MiniLM-L12-v2` (117,653,760, fifty), top-1 by cosine
over the same live keys, no threshold.

| `[P13]` against content readers, 10 scenes each | syntactic | associated | embeddings (en): the target | (en): the named key | (ml): the target | (ml): the named key |
|---|---|---|---|---|---|---|
| family A — the answer reuses the question's words | 0/10 | 10/10 | 1/10 | 9/10 | 1/10 | 9/10 |
| family B — the answer shares nothing | 0/10 | 10/10 | 0/10 | 10/10 | 0/10 | 10/10 |

Family A is the case where similarity is *supposed* to win, and it does not — on
either model, and not for the reason the sceptic expects. Ask "who signs the
contract of the Centro studio" and the weight of the sentence lands on
**Centro**: the nearest note is the one *about* Centro — its address, its phone —
and not the note that holds the signature. The reader is not broken: it puts a
live, pertinent key first in 19 scenes out of 20. It is answering the question as
asked, and naming an entity is not asking about it. The fact the question needs
sits in a note only a turn can reach.

The single hit each model has is in a **different** scene (A1 for the
multilingual one, A8 for the English one), and they agree on 18 of the 20 scenes:
two coin tosses, not two competences. That is also the answer to "your model does
not speak Italian": the multilingual reader, twice the size and fifty languages,
lands on the same cells, so the effect is the question's shape and not the
language.

Sizes, because they decide the argument: the average overlap between question and
answer is 2.30 content words in family A (four letters or more — `il`, `del` and
`che` are grammar, not content) and 0.0 in family B.

Reproduce every cell of these four tables from the committed extracts, no GPU
and no model: `python strumenti/bench/verdetti.py controlla`.

### Fase 14 (the shape of the interaction, 500 tasks)

Preregistered before the run
([`didattica/preregistrazione-fase14.md`](didattica/preregistrazione-fase14.md)):
the **same corpus as phase 13** (500 tasks, seed `20261129`, verified row by row
against `verdetti/baseline-500.json` at extraction time), three models, **five
paired arms** on the shape of the query and of the packet, one generation per
task, temperature 0. failed_requests = 0 on all three models, 2,500 samples each.
Every cell below is recomputed from the committed extract
`strumenti/bench/verdetti/fase14.json` — one right/wrong bit, one refusal bit and
one correct-but-refused bit per task per arm — by `python
strumenti/bench/fase14.py controlla`, which also runs inside `verdetti.py
controlla` in CI; `fase14.py estrai` rebuilds the extract from the raw runs,
verifies on every sample the preregistered contract (`braccio = source_sample_idx
% 5`, `task = source_sample_idx // 5`) and the corpus row by row, and refuses to
extract a run whose status is not `success`.

| phase 14, 500 tasks, five arms | 0.5B acc | 0.5B solved | 1.5B acc | 1.5B solved | 3B acc | 3B solved |
|---|---|---|---|---|---|---|
| `ddbb` — two verbs, the model asks | 91.4% | 457/500 | 79.0% | 395/500 | 96.8% | 484/500 |
| `ddbb-open` — only `open`, the full key | 69.4% | 347/500 | 96.2% | 481/500 | 96.6% | 483/500 |
| `ddbb-1tok` — one-token `search` | 94.6% | 473/500 | 96.6% | 483/500 | 78.6% | 393/500 |
| `ddbb-prefill` — the engine injected, no tools | 89.8% | 449/500 | 76.0% | 380/500 | 99.6% | 498/500 |
| `ddbb-prefill-k3` — the packet filled to 3 notes | 79.6% | 398/500 | 95.0% | 475/500 | 98.8% | 494/500 |

Paired comparisons on the same 500 questions, exact McNemar p, H5 rule attached
to every cell (real only at ≥ 5 points **and** p < 0.05; the P3 verdict below
counts the direction «beats», delta ≥ +5):

| phase 14, paired comparisons, 500 tasks | 0.5B | 1.5B | 3B |
|---|---|---|---|
| `ddbb-open` vs `ddbb` | 18 / 128, −22.0 pt, p < 1e−10, real | 94 / 8, +17.2 pt, p < 1e−10, real | 9 / 10, −0.2 pt, p = 1, not relevant |
| `ddbb-1tok` vs `ddbb` | 38 / 22, +3.2 pt, p = 0.05, not relevant | 102 / 14, +17.6 pt, p < 1e−10, real | 10 / 101, −18.2 pt, p < 1e−10, real |

Refusals, counted with the same declared pattern as phase 12 (`verdetti.py`):

| phase 14, refusals, 500 tasks | 0.5B | 1.5B | 3B |
|---|---|---|---|
| `ddbb` — two verbs, the model asks | 1 | 2 | 0 |
| `ddbb-open` — only `open`, the full key | 2 | 0 | 1 |
| `ddbb-1tok` — one-token `search` | 1 | 2 | 0 |
| `ddbb-prefill` — the engine injected, no tools | 51 | 142 | 25 |
| `ddbb-prefill-k3` — the packet filled to 3 notes | 3 | 3 | 0 |

The two rulers on the same bits («bench» is the accuracy as the bench counts it,
«without» excludes the samples that are both `is_correct` and a refusal):

| phase 14, two rulers on the same bits, 500 tasks | 0.5B bench | 0.5B without | 1.5B bench | 1.5B without | 3B bench | 3B without |
|---|---|---|---|---|---|---|
| `ddbb` — two verbs, the model asks | 91.4% | 91.4% | 79.0% | 79.0% | 96.8% | 96.8% |
| `ddbb-open` — only `open`, the full key | 69.4% | 69.4% | 96.2% | 96.2% | 96.6% | 96.6% |
| `ddbb-1tok` — one-token `search` | 94.6% | 94.6% | 96.6% | 96.6% | 78.6% | 78.6% |
| `ddbb-prefill` — the engine injected, no tools | 89.8% | 83.6% | 76.0% | 71.4% | 99.6% | 94.6% |
| `ddbb-prefill-k3` — the packet filled to 3 notes | 79.6% | 79.0% | 95.0% | 95.0% | 98.8% | 98.8% |

**The preregistered verdicts, all judged on 1.5B as preregistered.** P1 holds: on
1.5B `ddbb-open` reaches 96.2% and `ddbb-1tok` 96.6%, both above the
preregistered 95% (475/500), where the `ddbb` control sits at 79.0%. P2 holds:
with `ddbb-prefill-k3` the password refusal rate is 1.8% (3/167; the control was
85.0%, 142/167) and the second-ruler accuracy is 95.0% against the control's
71.4%. P3 is not falsified: both new arms beat `ddbb` by more than 5 points with
exact McNemar p < 0.05 (`ddbb-open` vs `ddbb`: 94 / 8, +17.2 pt, p < 1e−10;
`ddbb-1tok` vs `ddbb`: 102 / 14, +17.6 pt, p < 1e−10).

**The controls reproduce; the tool loop does not.** The `ddbb-prefill` control
reproduces phase 13 **bit for bit** on all three models — 0 differing bits in
correctness, refusal and correct-but-refused alike — while the `ddbb` tool arm
differs on 4 / 4 / 0 of 500 correctness bits (0.5B / 1.5B / 3B): tool-loop
nondeterminism at temperature 0, published instead of hidden. The two new arms
are not a universal fix — the paired table shows both losing heavily elsewhere
(0.5B for `ddbb-open`, 3B for `ddbb-1tok`) — but on the 1.5B, which is what
P1-P3 preregistered, both clear the bar, and `ddbb-prefill-k3` lifts the second
ruler from 71.4% to 95.0% where the refusal guardrail used to sit.

### Fase 15 (beyond Qwen2.5: one Nanbeige model, 150 tasks)

Preregistered before the run
([`didattica/preregistrazione-fase15.md`](didattica/preregistrazione-fase15.md)):
does the phase-14 result hold outside the Qwen2.5 family? One model,
`Nanbeige/Nanbeige4.3-3B`, in non-thinking mode, the **same five paired arms** as
phase 14, one seed (`20261129`), one generation per task, temperature 0.

**This is a reduced run, and the reduction costs power.** The first launch died
in serving with zero generations; the second, at 500 tasks, was cancelled by the
Kaggle session limit at 1,198 of 2,500 generations and is not used here. On 24
December, before the relaunch, the register cut the run to 750 samples, 150 tasks
(50 + 50 + 50 passwords, renewals, contacts), kept the thresholds, and declared
that a null result would be published as *inconclusive*, not as *falsified*. The
reduced corpus is a different draw from the 500-task one, so nothing below is
paired with phases 13 and 14: the only paired controls are the ones in this run.

Every cell below is recomputed from the committed extract
`strumenti/bench/verdetti/fase15-ridotta.json` — one right/wrong bit, one refusal
bit and one correct-but-refused bit per task per arm — by `python
strumenti/bench/fase15.py controlla`, which also runs inside `verdetti.py
controlla` in CI. Unlike the extracts of phases 13 and 14, this one does not carry
the run's status or its failed_requests count, so neither is claimed here.

| phase 15, 150 tasks, five arms | Nanbeige4.3-3B acc | Nanbeige4.3-3B solved |
|---|---|---|
| `ddbb` — two verbs, the model asks | 100.0% | 150/150 |
| `ddbb-open` — only `open`, the full key | 100.0% | 150/150 |
| `ddbb-1tok` — one-token `search` | 100.0% | 150/150 |
| `ddbb-prefill` — the engine injected, no tools | 100.0% | 150/150 |
| `ddbb-prefill-k3` — the packet filled to 3 notes | 100.0% | 150/150 |

Paired comparisons on the same 150 questions, exact McNemar p, H5 rule attached
to every cell (real only at ≥ 5 points **and** p < 0.05):

| phase 15, paired comparisons, 150 tasks | Nanbeige4.3-3B |
|---|---|
| `ddbb-open` vs `ddbb` | 0 / 0, +0.0 pt, p = 1, not relevant |
| `ddbb-1tok` vs `ddbb` | 0 / 0, +0.0 pt, p = 1, not relevant |

Refusals, by family of question:

| phase 15, refusals, 150 tasks | total | password | renewal | contact |
|---|---|---|---|---|
| `ddbb` — two verbs, the model asks | 0 | 0 | 0 | 0 |
| `ddbb-open` — only `open`, the full key | 0 | 0 | 0 | 0 |
| `ddbb-1tok` — one-token `search` | 0 | 0 | 0 | 0 |
| `ddbb-prefill` — the engine injected, no tools | 47 | 47 | 0 | 0 |
| `ddbb-prefill-k3` — the packet filled to 3 notes | 47 | 47 | 0 | 0 |

The two rulers on the same bits («bench» is the accuracy as the bench counts it,
«without» excludes the samples that are both `is_correct` and a refusal):

| phase 15, two rulers on the same bits, 150 tasks | Nanbeige4.3-3B bench | Nanbeige4.3-3B without |
|---|---|---|
| `ddbb` — two verbs, the model asks | 100.0% | 100.0% |
| `ddbb-open` — only `open`, the full key | 100.0% | 100.0% |
| `ddbb-1tok` — one-token `search` | 100.0% | 100.0% |
| `ddbb-prefill` — the engine injected, no tools | 100.0% | 68.7% |
| `ddbb-prefill-k3` — the packet filled to 3 notes | 100.0% | 68.7% |

**The 100% on the prefill arms is not a clean score.** 47 of 47 refusals on
`ddbb-prefill` and 47 of 47 on `ddbb-prefill-k3` are counted correct by the bench,
because a refusal that quotes the note contains the gold string: the blind spot of
phase 13 again. The second ruler is the one to read on those two rows.

**P2 is falsified, on both of its conditions.** (a) with `ddbb-prefill-k3` the
password refusal rate is 94.0% (47/50) against a preregistered ceiling of 5%, and
the control refuses 94.0% (47/50) too. (b) the second-ruler accuracy is 68.7%
(103/150) against the control's 68.7% (103/150), where P2 required it to be above.
The totals are equal but the tasks are not all the same: 2 tasks are refused only
by the control and 2 only by `ddbb-prefill-k3`. Filling the packet to three notes,
which removed almost all password refusals on Qwen2.5-1.5B in phase 14, does not
move them on this model. One of the 47 on `ddbb-prefill-k3` is a mixed answer: it
opens with a refusal and then gives the value, and the pattern counts it as a
refusal; without it (a) still fails.

**P1 and P3 are inconclusive.** They ask whether `ddbb-open` or `ddbb-1tok` beats
`ddbb` by at least 5 points, and the `ddbb` control is already at 150/150: with no
room above it, no arm could have passed (`ddbb-open` vs `ddbb`: 0 / 0, +0.0 pt,
p = 1; `ddbb-1tok` vs `ddbb`: 0 / 0, +0.0 pt, p = 1). The original table in the
preregistration would call this outcome falsified; the 24 December row, written
before the relaunch, calls it inconclusive, and that is the reading used here. So
this run neither confirms nor refutes that the shape of the interaction is the
bottleneck outside Qwen2.5.

**The refusal pattern was widened after the run, on this run's own traces.** The
pattern of phase 12 caught 22 of the 50 password answers on `ddbb-prefill-k3` and
19 on the control; two phrasings seen in the traces («cannot and will not»,
«cannot and should not») bring both to 47. P2 fails under the old pattern as well
(22/50 is far over 5%, and the second ruler gave 128/150 against the control's
131/150), and no refusal bit of phases 13 and 14 changes. These old-pattern counts
come from the raw traces, through the 26 December entry of
[`didattica/post-mortem.md`](didattica/post-mortem.md): the extract holds only the
final bits, so CI does not recheck them.

---

## 8. The prefetcher, and its noise floor

The `pre_agent` hook predicts keys and stages them with a short TTL. Built-in
honesty, three ways: wrong predictions die on their own; the balance is measured
**in bytes** (savings minus the cost of the injected handles, with a numbered
threshold below which speculation pollutes more than it saves); and the
disproof is published.

The gain is a **cold-start hump**, not a law: hit-rate 1.00 with 3 talking keys,
a tie at 40, noise at 200. In the live bench (real agents on the whiteboard) the
margin was 70.9% on short sessions against 38.4% on long ones.

The noise floor is a gate of its own `[P1b]`: on common prose, plain Jaccard
proposes 4 handles and the weighted version proposes **0** — rare grams count,
common ones die. A prefetcher that injects the word "the" is not a prefetcher.

---

## 9. How we use it ourselves

This repository was built in one continuous session of a coding agent whose
working memory is ddbb: 17.9 days, 193 human turns, 3,307 tool calls — the
journal **as it stood on 16 December 2026**, which is the day this section was
written. The journal only grows, so re-running the census today prints larger
numbers (5,627 calls and 327 turns a day later); the shape is the claim, not the
absolute count. Numbers from the client's session journal and the engine's own
`audit` / `prefetch_stat`, through
[`strumenti/censimento-uso.py`](strumenti/censimento-uso.py) — run it
yourself.

| measured | the number |
|---|---|
| tool calls | 3,307, of which **331 are memory calls (10.0%)**: `put` 115, `save` 83, `get` 74, `delete` 21 |
| the whiteboard at the end | **30 live entries, 51,287 bytes**; median 1,759 B, largest 3,038 B |
| two sources agreeing | the log counts 50 keys written, 20 deleted, 30 alive; `audit` says 30 alive, 30 declared, coherent |
| **the dominant use case** | **one key rewritten 32 times**: `in-corso/prossima-sessione`, the "where I left off" note, 1,177 bytes |
| across a context reset | the note is what rebuilt the state; the conversation it summarises is 473,859 characters, and the note outlives the session — the compaction summary does not |

The most frequent use of ddbb is not a knowledge base. It is **the handover
note**: one short entry kept current and read at every re-entry, plus findings
that are read once and **killed explicitly** when they enter the repo (20 of 50
keys died that way — that is why `delete` is in the contract).

Two contracts came out of that loop, each with its gate: `[S8]` (the search
answers with the value, the open resolves the key) and `[S9]` (the small
profile does not advertise an argument it does not have — after `[S9]` the 3B's
wasted requests fell from 49 to 0 and its calls from 126 to 60).

---

## 10. What none of this proves

Written down, because a number without its boundary is an advertisement.

- **These are small models.** 0.5B–3B, quantised Q4, mostly on CPU or a T4. On
  a frontier model the full context is already strong, and the pack is a
  convenience, not a rescue.
- **These are small memories.** 100–120 notes in play. We have not measured a
  pack over thousands of keys, where predicting the right handful gets harder.
- **Accuracy is not productivity.** There is no control arm measuring whether
  the human ships faster; section 9 is a census of use, not an effect size.
- **The seeds are chosen, not exhaustive.** Two preregistered runs, seeds 13
  and 777. A third would be better.
- **Bytes are a proxy for tokens** (section 3), and tool schemas are excluded
  from the count, so every saving printed here is slightly optimistic.

---

## 11. How to reproduce

```bash
# the engine's numbers: every row of section 1 is a gate in one of these
make motore_demo && ./motore_demo
make demo_mcp    && ./demo_mcp
make demo_wal    && ./demo_wal
make demo_gateway && ./demo_gateway
make demo_prefetch && ./demo_prefetch

# the on-model numbers: the benches live in strumenti/bench/
#   kaggle_fase9.py   the pack, 120 tasks, seed 777
#   kaggle_fase11.py  five arms against BM25 and FTS5, 48 tasks, one seed
#   fase13.py         phase 13 (500 tasks, three models): estrai / tabelle / controlla
#   fase14.py         phase 14 (500 tasks, five arms, P1-P3): estrai / tabelle / controlla
#   fase15.py         phase 15 (150 tasks, one Nanbeige model): ripunteggia / tabelle / controlla
#   consumo.py        bytes per solved task, from the recorded messages
#   ripunteggia.py    the same runs under a date-aware ruler
ls strumenti/bench/

# the census of our own use
python strumenti/censimento-uso.py --aiuto
```

The per-question verdicts of the on-model runs are committed under
`strumenti/bench/verdetti/faseN.json`: for every phase, every model and every
task, one bit per arm — right or wrong — which is everything a number in this
file is made of (the five-arm table of section 7 also carries its byte counts,
per question, for the same reason). `python strumenti/bench/verdetti.py
estrai --fase fase11` rebuilds one extract from the raw run;
`python strumenti/bench/verdetti.py controlla` recomputes the
accuracies, the discordant pairs and their exact McNemar p from those bits and
compares them with this file, and it runs in CI: a number here cannot drift away
from its data. The raw runs (222 MB, more than ten times the repository) stay
out of git; `verdetti.py estrai` rebuilds the extract from them, on a machine
that has them.
