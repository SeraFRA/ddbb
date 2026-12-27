# The prefetcher: guessing the next question

The prefetcher is the part that decides whether this project is interesting or
merely tidy. Everything else waits to be asked; the prefetcher answers *before*
the model knows it will ask.

## The shape of the trick

An agent turn in Vibe is not opaque. The runtime calls a **`pre_agent` hook**
before the model reads the user's message, and hands it a JSON payload on
stdin:

```json
{"prompt": "…the new user message…",
 "transcript_path": "…the journal of this session…",
 "turn_id": "…unique per turn…"}
```

`prefetch_hook` reads the recent reasoning from the journal, appends the new
prompt at the tail (the liveliest window), and builds one **trace**: what the
agent is about to think about. From that trace it predicts up to
`PREFETCH_PREDIZIONI_MAX` (**4**) keys, and returns exactly one thing on
stdout — the contract with Vibe:

```json
{"hook_specific_output":{"additional_context":
  "memory prefetch (MAYBE, syntactic similarity): in-corso/x 0.47, nota/y 0.15 -- get <key> for the value"}}
```

Two handles rounded, which is how a human reads such a line — and it is an
**example, not a measurement**. The hook prints the similarity the engine
computed, unrounded: a real line reads
`in-corso/prossima-sessione 0.38709677419354838 -- get <key> for the value`
(`jbuf_num`, `%.17g` for anything that is not round). A handle is a `MAYBE`, and
the unrounded number is what actually arrives in the context.

**Handles, never values.** The hint costs a line of context and names the keys;
the model still spends one call to read a value. That is deliberate: injecting
values would be a second copy of the truth in the prompt, and a stale one.

## Two producers, one heart

| Invocation | Where the keys come from |
| --- | --- |
| `prefetch_hook db` | the snapshot (`motore_apri_da`, now `PDB2`: it starts from the clock the file declares): the last `save` |
| `prefetch_hook db lavagna` | the gateway, over the wire, page by page: the **live** arena |

The second mode exists because in the gateway world a snapshot lags, and the
hook must be able to read a db another process owns without opening it (see
[gateway.md](gateway.md): readers do not take the lock). It strengthens the
invariant "the producer sees everything the owner sees" instead of inventing a
second source.

Both modes end in `prefetch_elenco_chiavi()`: the whole live list, in **one
pass** over the arena. It used to be two — count, then copy the same bytes —
which cost +78/+79% of arena steps on 20k keys plus one `malloc` per call. The
buffer is a **session reserve**: it grows by powers of two and stays alive, so a
call costs one pass and no allocation once it is warm (the first call that has
to grow pays a second pass, and that is the declared price). The gate `[P15]`
reads the number from the engine — 64 steps for 64 keys — and was seen red with
the two-pass version put back (128 steps). The reserve lives as long as the
process and holds the size of the largest list seen (the `[P2]` ceiling: 65536
keys, ~2.6 MiB, the same peak as before, now kept); keys point into the arena,
never into the reserve.

## Staging: a promise that is kept or not made

The hook **parks** its predictions in `<db>.prefetch`, a staging file keyed by
`turn_id`. Only after the file is written does it emit the context line — if
the park fails, it emits nothing. You do not advertise what you did not
deliver.

The server side consumes the staging as requests arrive, with a request counter
as its clock (`PREFETCH_TTL_RICHIESTE` = 32 requests of validity). This is the
honest way to time a prediction when there is no wall clock: a prediction is
fresh for a few turns, then it is dropped.

## Hits, deaths, and the honest ledger

A prediction is *live* while its key exists and the turn is still young. Then:

- **hit** — the agent asks for exactly the predicted key. The speculation paid.
- **`hit_free` / `hit_induced`** — the hit came from a call the prediction
  itself prompted, or from a free one; the two are counted separately because
  only one of them is a real save.
- **`deaths`** — the prediction expired unused. This is pollution: bytes of
  context spent on a guess that nobody wanted.

`prefetch_stat` reports the ledger, and the important field is the last one:

| Field | Meaning |
| --- | --- |
| `staged`, `live` | predictions staged, still valid |
| `hit`, `hit_free`, `hit_induced` | the three flavours of a paid guess |
| `deaths` | unused and expired |
| `hit_rate` | hits / predictions; **a low rate means speculation costs more than it saves** |
| `handle_cost`, `saved_bytes`, `saved_bytes_free` | bytes spent on handles vs bytes saved by avoided discovery |
| `balance` | the difference: the number that decides whether to keep the feature on |
| `threshold` | the confidence floor a prediction must clear to be staged at all |

The number is honest even when it accuses the design. It has done so:
prediction quality is a **syntactic** measure, so a synonym-rich session
produces misses, and the fix for that is a better contract, not a louder
prompt.

## Fail-open is the whole safety story

Every failure path in the hook returns exit code 0 and empty stdout: no payload,
no journal, no json, no staging file, no prediction, no db. A broken prefetcher
costs **zero predictions, never a blocked turn**. That is why the hook can be
enabled by default without a support burden — and why `demo_prefetch` in CI is
the thing that must stay green, since a silent hook is invisible otherwise.

## The cold start hump

The measured shape of the benefit is not a flat gain:

- turns **0–2** — the hump. The trace is short, the db already holds the
  session's notes, and a *prefill* of the real values (the `prefill` verb, the
  bench arm) beats a handle: the model gets the thing itself, in the right
  place, before it can ask.
- middle turns — the context is warm and full of the agent's own reasoning; an
  injected hint competes with what is already there and can even distract.
- long turns — the trace is rich, prediction quality rises, and the handle is
  cheap again.

That is why the bench has four arms (context-full, ddbb, prefill,
prefill+tools) instead of one, and why the roadmap's target is to gate the hook
on the cold start rather than run it at a constant volume.

## Where the trace comes from, outside Vibe

The mechanism generalises to any agent that exposes its own transcript:

| Host | Where the trace is |
| --- | --- |
| Vibe | the `pre_agent` hook payload: `prompt` + `transcript_path` |
| Claude Code | the user's message, handed to the server that is already connected: [see below](#claude-code) |
| a Kaggle/Colab notebook | the driver script **is** the trace: the harness builds it, calls the engine in-process, and the "hook" is a function call |

In the last case there is no hook at all: the bench prepends the predicted pack
to the model's prompt itself. Same prediction, same ledger, different door — the
`prefill` verb is exactly that door.

## Claude Code

Claude Code can call a verb of a connected MCP server before the model reads
each message. So there is no second process, no second opening of the db [I11],
and the graph of associations [P13] is the live one. With a server registered
as `ddbb`, in `.claude/settings.local.json`:

```json
{"hooks": {"UserPromptSubmit": [{"hooks": [{
  "type": "mcp_tool", "server": "ddbb", "tool": "prefill",
  "input": {"trace": "${prompt}", "byte_max": 700, "format": "hook"},
  "timeout": 5}]}]}}
```

`format: "hook"` is the same package in the envelope Claude Code delivers; the
plain package is valid JSON and is dropped without a word. A silent turn is
`{}`: nothing enters the context. Two differences from the plain package:

- `byte_max` is shared equally among the notes. Otherwise a long first note
  takes it all and a learned companion, which comes last, never enters;
- a note brought by the association carries `"learned": true`.

If the server is not connected, the hook is skipped and the message goes on.

**What to expect.** The trace is only the user's message, and the match is on
the *names* of the notes. On 38 real messages of one project, with 41 notes, it
stayed silent on 29. When the message arrives wrapped in other text, that text
is in the trace too. The association learns only from turns where the model
reads two or more notes with `get` or `open`, and forgets when the server
restarts. `python strumenti/conta-prefetch.py` counts, from the local
transcripts, the notes proposed, the learned ones, and those the model opened.

## What is derived, and what is declared

The pack is scored on two things a key says about itself, and both used to be
mistakes hidden in the engine.

**Derived — the type bridge.** Keys are written in one spelling and questions
come in another: `subscriptions/asana-renewal` against *when does my asana
subscription renew?*. Until 18 December the variant spellings were a table
written by hand in `prefetch.c` — three families, which happened to be the
three families of the bench. That is fixture wiring, and it is gone. What
replaces it is a rule about shape: **the shorter of two words, at least four
letters long, living inside the longer one**. `renew` inside `renewal`, `mail`
inside `email`, `password` inside itself. Measured alone, with no table and no
lexicon, `renew` against `renewal` recovers 6 of 6 renewal keys where the
pre-table engine recovered none — the bug of 5 December, fixed by a rule
instead of a list.

**Derived — the house.** The first segment of a key with two or more segments is
the *where* (`secrets/`, `in-corso/`, `clienti/`), not a *what*, and counting it
as a theme dilutes the coverage score. The engine used to skip three names
written by hand — again, exactly the bench's three. Now it skips the first
segment of any key that has one, and the same rule covers `nota/`, `in-corso/`
and every namespace a user invents later.

Measured honestly, on namespaces never used for tuning (`clienti/`, `progetti/`,
`archivio/`, `stanza/`, `officina/`): recall 10/10 with the derived rule — and
**10/10 with the old list too**. The only difference is the minimum confidence
among the hits, 0.779 derived against 0.565 with the house counted as a theme.
So one of the two accusations was true in the code and nearly empty in the
numbers: the list made the pack more *decided*, not more *right*. The reason it
went anyway is that a list of the bench's names does not belong in the engine.

**Declared — the translation.** `abbonamento` is not `renewal`: no rule about
shape derives a translation, and pretending otherwise is how a fixture becomes a
feature. A translation is a decision of the caller, who is the only one that
knows what its memory is written in. So it lives outside the engine:

```text
MOTORE_LESSICO=/path/to/lessico.tsv     # the server reads it, if it exists
```

```text
# "type variant" per line, '#' comments; the type is the word in the KEY.
renewal   rinnovo
renewal   abbonamento
email     mail
```

`prefetch_lessico_*` (`prefetch.h`) is the same thing for a C caller, and a
lexicon that fails to parse is **refused, not emptied** — a silent empty lexicon
would quietly delete every translation, which is worse than a loud error. The
product ships with no lexicon at all: the derived bridge is the engine, the
translation is yours.

What it is worth, measured on the twenty cases of `prove/demo_prefetch.c`: with
the derived bridge alone the pack carries 14 of 20 targets; with the bench's
declared lexicon, 20 of 20. The six that appear are one family, and they are the
price of asking in Italian while storing in English. That number is now a gate
(`[P1d]`), because a value nobody re-measures is a value that drifts.

## Association learned from use [P13]

Similarity has one blind spot, and it is structural: **a key the question cannot
name is never found**, however much the two things belong together. "Where do we
keep the Slack admin" and the key `nota/padrone-azzurro` share not one bigram,
because the user named it something else on the day he wrote it. No threshold
fixes that; only memory of *what was used with what* does.

So the second signal is a graph, learned from use and nothing else. No
embeddings, no model, no dependency: a counter per pair.

**Learning.** A *turn* is delimited by the caller: `prefill` closes the turn it
finds open. Every key **read** since the previous `prefill` (`get`, `open`) is
linked to every other, in both directions, up to eight keys per turn. Writes
(`put`, `remember`) and the looking verbs (`peek`, `describe`) do not enter the
turn. The cap is eight because a turn with twenty keys links everything to
everything, which is noise, not association. One occurrence is worth 1/8 of a link; eight
occurrences saturate at 1. The difference between 8 and 200 co-occurrences is
not a difference in meaning.

**Forgetting.** Each link's weight halves every `PREFETCH_ASSOC_EMIVITA` ticks
(512) of age, with an integer shift: no wall clock, the caller's tick as always
[I8]. After twenty half-lives a link is below 1/65536 and does not light
anything. A link that is not used does not survive; a link that is used is
reinforced. Hebb's rule, in one counter.

**Activation.** The association does **not** compete with the seed. [P12] has
already decided the pack — one key that stands out from the turn — and only
then do the seeds contribute their companions:

```
companion confidence = seed confidence x link strength (<= 1)
```

Three rules make that safe, and each one is a guardian:

1. **no seeds, no companions.** The relative decision [P12] stays the only door,
   so an extraneous turn cannot be flooded by a full graph: it was silent before
   and stays silent (gate: 0 entries with and without the graph).
2. **a companion never overtakes the key that lit it.** At full strength it is
   worth exactly the seed, and the ordering keeps the seed first.
3. **the database and the dedup stay sovereign.** A companion must be a live
   key *now* (the graph is not a second truth [I1]) and must not already be in
   the trace [P4]. With a tight byte budget the companion is what falls: the
   seed comes first by construction (`max_pred = 1` returns the seed alone).

Measured on the wire, one turn after a single co-occurrence: seed `0.694`,
companion `0.087` = 0.694 x 1/8, an extraneous turn empty. The gate `[P13]` in
`prove/demo_prefetch.c` pins it with exact numbers: six equal keys stay silent
with and without the graph; one clear seed gives one entry with an empty graph
(so absence changes nothing); with the learned link it gives two, seed first;
after twenty half-lives, one again.

**What it costs, declared.** The graph is RAM and process-local: 1024 nodes,
4 neighbours each, 64 bytes per key — about 900 KB at worst, and nothing on
disk. It is re-earned after a restart (the same deal as heat [I14]), and when
the nodes are gone the graph stops learning new keys rather than recycling a
slot and silently breaking its own probe chains. The hook process does not see
it: the graph lives in the server that serves `prefill`, and a short-lived hook
is a different process — declared, and the reason the numbers in `BENCHMARK.md`
come from the in-process path.
