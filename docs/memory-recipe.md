# Agent memory that survives an ephemeral sandbox

A recipe, not a feature: ddbb has no "sync" verb and no cloud. What it has is
an invariant — **one source of truth, and every derivative rebuilds from it** —
and this page shows how that invariant carries an agent's memory across
ephemeral machines (cloud sandboxes that die at the end of the session, fresh
laptops, CI runners) using nothing but git.

## The pattern

```text
seed file (clear text, TRACKED in git)   <- the one source of truth
        |
        | load: one `put` per line
        v
memoria.db (+ .wal, .lock, .prefetch)     <- DERIVED, gitignored, rebuildable
        |
        | export: walk `range`/`get`, rewrite the seed file
        v
seed file again -> review the diff -> commit
```

- The **seed** is a clear-text file in the repo: one `key=value` per line (or
  any format your loader parses). It is the only memory artifact that ever
  enters git.
- The **db** is local and derived: `memoria.db`, `memoria.db.wal`,
  `memoria.db.lock`, `memoria.db.prefetch` are all gitignored (see
  [README.md](README.md#the-files-a-db-owns)). Delete them and you lose
  nothing that the seed does not have; commit them and you have committed a
  derivative, which is the bug this pattern exists to avoid.
- On a **new machine**: clone the repo (the seed arrives with it), get the
  binary (`make mcp_server`, or `python -m ddbb download`), point `DDBB_BIN`
  at it, run the loader. The memory is back. No backup, no sync service, no
  account.

A working example of this exact loop lives in the companion project
`SeraFRA/business`, in `scripts/memoria.py` — referenced here as a pattern,
not as data: no note or personal content from that repo belongs in this one.

## The daily loop

1. **Write.** The agent writes memory with `put` (mode `deterministic`):
   `c.tool("put", key="nota/…", value="…")`.
2. **Export.** A small stdlib-Python script walks the keys (`range` with
   `from`/`to` prefix bounds, `k` up to 64 per call, `total` gives the true
   count so you can paginate) and rewrites the seed file from what the db
   actually holds — the db is read, never trusted.
3. **Review the diff.** `git diff` on the seed file is the review surface:
   one line added, one line removed, nothing hidden in a binary.
4. **Commit.** Only the seed file is staged. The db files stay ignored.

## Keys are namespaced by convention

`in-corso/…` (work in progress) and `nota/…` (durable notes) are the two
namespaces this repo uses; the engine does not enforce them — they are a
caller's lexicon, and `range` lists a namespace by prefix. Pick your own
prefixes and declare them in the seed's header comment.

## Orphans are declared, deletion is explicit

After a load, compare the db against the seed: keys present in the db but
absent from the seed are **orphans**. The loader must **print them by name**
(a silent extra key is a bug you will meet in production), and deletion is an
explicit `delete` call — never a silent drop. The mirror rule holds on the
write side too: when a note enters the repo proper (a commit, a doc page), its
memory entry is deleted, because the repo is now the truth and the memory must
not duplicate it.

## Roundtrip gates

A recipe without gates is a hope. These are the gates this pattern needs, and
each must have been seen **red** at least once (inject the defect in a copy
outside the tree):

| Gate | What it proves |
| --- | --- |
| export → load into a **fresh** db → export again → `diff` empty | byte parity: the seed really rebuilds the memory |
| key count after load == lines in the seed | nothing silently dropped or duplicated |
| `audit` answers `coherent: true` after the load | the engine's own contract self-check passes on the rebuilt db |
| `git status` shows only the seed file modified | no derived artifact ever reaches the index |

## Setup

The client is stdlib-only Python ([python-client.md](python-client.md)); the
binary is found through `DDBB_BIN`, then `PATH`, then the release cache:

```bash
export DDBB_BIN=/path/to/mcp_server     # or: make mcp_server
pip install ./python                    # the client only, stdlib only
```

```python
from ddbb import Cliente

with Cliente(db="memoria.db", modo="deterministic") as c:
    for line in open("memoria.seed", encoding="utf-8"):
        key, _, value = line.rstrip("\n").partition("=")
        if key:
            c.tool("put", key=key, value=value)
    c.tool("save")
```

`Cliente(binario=…)` overrides the binary path explicitly; `python -m ddbb
call put key=… value=…` does the same from the shell. One process owns the db
at a time ([I11], see [gateway.md](gateway.md)): the loader and a running
agent cannot hold the same file.

## AVVISI — read this before putting anything in the seed

These are not hypotheticals; each one has happened.

1. **git history keeps deleted notes too.** `delete` plus a commit removes a
   key from the seed's HEAD, but the old value stays in the history forever,
   readable by anyone who can clone. Deletion from memory is **not** deletion
   from history; if a secret ever lands in the seed, rotating it is the only
   real fix.
2. **A personal datum in a commit *message* escapes content gates.** Content
   gates scan files and blobs, not commit messages — a slip of exactly this
   kind has already happened and is recorded in the companion repo. Review
   commit messages with the same care as file contents.
3. **In a public repo, the memory is public.** The seed is world-readable the
   moment it is pushed. Treat every line as published; if a note must stay
   private, it does not belong in this pattern at all.
4. **The db files are derived and single-owner.** Never commit them, never
   copy a live one around: the `.lock`/`.wal` semantics assume one owner per
   file, and a copied db is a second owner waiting to happen.

## The recipe's gates

A recipe without gates is a story. The companion implementation
(`SeraFRA/business`, `prove/test_seme.py`) runs these, and each has been seen
red by injecting its defect:

1. **Format and structure of the seed.** A key outside the declared namespace
   prefix, a repeated key, a malformed record: the load fails loudly, with the
   line number, instead of silently dropping the note.
2. **Personal data in a note.** An email address in a seed line fails the
   gate. This is the gate that matters most, because the seed is the one
   artifact of this pattern that ever enters git.
3. **A missing state record.** The seed must carry the record that says where
   the work stood; its absence fails the load.
4. **Export → import → export is identical.** The roundtrip through the db
   must reproduce the seed byte for byte; a lossy export fails.

One limitation, declared the way the companion repo declares it: the roundtrip
gate that uses a **real ddbb binary** cannot run where ddbb is not built, and
there it is skipped. In this repo it can run — CI already compiles
`mcp_server` — so the roundtrip gate should build the binary first and point
`DDBB_BIN` at it, rather than being skipped.

## Where the invariants live

- One source of truth, derivatives rebuild: [engine.md](engine.md).
- The verbs this recipe uses: [verbs.md](verbs.md) (`put`, `range`, `get`,
  `delete`, `save`, `audit`).
- Binary lookup and `DDBB_BIN`: [python-client.md](python-client.md).
- The files a db owns, and why they are gitignored: [README.md](README.md#the-files-a-db-owns).
