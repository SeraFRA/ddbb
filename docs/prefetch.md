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
| Claude Code and siblings | their per-session JSONL transcript; same file, same read, a different path convention |
| a Kaggle/Colab notebook | the driver script **is** the trace: the harness builds it, calls the engine in-process, and the "hook" is a function call |

In the last case there is no hook at all: the bench prepends the predicted pack
to the model's prompt itself. Same prediction, same ledger, different door — the
`prefill` verb is exactly that door.
