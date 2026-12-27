# ddbb

[![ci](https://github.com/SeraFRA/ddbb/actions/workflows/ci.yml/badge.svg)](https://github.com/SeraFRA/ddbb/actions/workflows/ci.yml)

![ddbb: MCP database for small LLMs](marchio/ddbb-social-1280x640.png)

**Working memory for AI agents: a small database in a file, that the model manages itself.**

[![Demo: Claude Code finds an old decision in ddbb, in a new conversation](docs/demo/ddbb-demo.gif)](docs/demo/ddbb-demo.mp4)

*A replay of real Claude Code sessions, rebuilt from their logs with the waiting
time cut. One run with ddbb and one without: an example, not a benchmark, and
the logs are not published.
([Video, 63 s](docs/demo/ddbb-demo.mp4))*

A long session fills the context window. Then it gets compacted, and details
are lost. ddbb gives the agent a place outside the context to keep what
matters: a decision, a finding, the point where the work stopped. The agent
writes short notes, and later reads back only the one it needs.

- **It survives.** Notes live in a file on your disk, not in the conversation:
  they are still there after a compaction, a restart or a crash.
- **It stays out of the way.** No note enters the context until the model asks
  for it, or until your harness puts it there.
- **The model is in charge.** It decides what to save, rewrite and delete. ddbb
  makes no LLM calls of its own, and has no account and no cloud.

It speaks [MCP](https://modelcontextprotocol.io), so it works with Claude Code
and other MCP clients. It is plain C11 with zero dependencies: one binary of
≈174 KB (Linux x86_64, 0.4.2).

## Connect it

You need Python 3.9 or later. The Python package is only a thin client: on
first use it downloads the server binary and checks its SHA256.

```bash
pip install "git+https://github.com/SeraFRA/ddbb#subdirectory=python"
python -m ddbb validate        # downloads the binary, then lists its verbs
```

**Claude Code**, from your project folder:

```bash
claude mcp add ddbb -- python -m ddbb --db "$PWD/memory.db" serve
```

**Any other MCP client** that takes a JSON configuration:

```json
{
  "mcpServers": {
    "ddbb": {
      "command": "python",
      "args": ["-m", "ddbb", "--db", "/absolute/path/to/memory.db", "serve"]
    }
  }
}
```

Then tell the agent when to use it, in `CLAUDE.md`, `AGENTS.md` or your system
prompt. For example:

```text
You have a persistent memory: the ddbb tools.
- At the start of a session, and after a compaction, read the key "wip/handover".
- Save decisions and findings as short notes, with descriptive keys such as
  "note/api-timeout-decision": search looks at the keys.
- If you do not know the key, use search_text: it looks inside the notes.
- Before you stop, update "wip/handover" with where the work stands.
- Delete a note when it is no longer true.
```

Notes are stored in clear text: add `memory.db*` to your `.gitignore`. A file
has one owner at a time, so give each project its own.

## Two ways to use it

### 1. Small models: the experiment we are betting on

A small language model on a modest computer has a small window, and gets lost in
it quickly. Our bet is that good memory makes such a model much more useful. So
ddbb has a `small` mode, with three verbs instead of seventeen: `search`, `open`
and `remember`. Every verb a model can see costs it tokens and attention.

We asked 500 questions over 501 notes, to three sizes of Qwen2.5. Accuracy:

| how the model gets its notes | 0.5B | 1.5B | 3B |
|---|---|---|---|
| all the notes in the prompt | 29.4% | 69.6% | 57.0% |
| **ddbb, the model asks for them (two verbs)** | **91.0%** | **79.8%** | **96.8%** |
| BM25, best matches put in the prompt | 71.8% | 98.0% | 98.4% |

ddbb beats the full context at all three sizes. Against BM25, a classic keyword
search, it wins at 0.5B, **loses at 1.5B**, and at 3B it is 1.6 points behind, a
gap that can be chance (p = 0.15). This is one synthetic set of notes and one
family of models: a direction, not a law.

To use this mode, add `"env": {"MOTORE_MCP_MODO": "small"}` to the JSON above.

The other half of the bet is **[wwrr](https://github.com/SeraFRA/wwrr)**, our
inference engine for small models on CPU, also in plain C11. Today it runs
Qwen2.5-0.5B. The two projects are not connected yet: that is where we are
going.

### 2. Large models: long sessions that keep the thread

A large model does not need rescuing: it manages its own notes well, and the
default mode gives it all seventeen verbs. What it gains is continuity. After a
compaction it opens one note and carries on, instead of rebuilding the state
from a summary.

This is how ddbb itself was built: mostly with a coding agent, Mistral Vibe, that
used ddbb as its memory. The work felt much more fluid.
That is our experience, not a benchmark: we have no controlled comparison on
large models.

What we did count is how the agent used it. In one session of 17.9 days, 331 of
its 3,307 tool calls went to memory. The most used note was "where I left off",
rewritten 32 times. ([Details](BENCHMARK.md#9-how-we-use-it-ourselves))

## What it does not do

- **No search by meaning.** `search` compares your words with the **names of the
  notes** (their keys) and tolerates small typos. `search_text` looks inside the
  notes too, for whole words. Neither knows synonyms: there are no embeddings.
  Descriptive keys still matter.
- **No SQL, no schema, no replication.** It is a key-value store in one file.
- **One process per file.** A second one is refused, so two writers cannot
  corrupt it. For several agents on one memory there is a
  [local TCP gateway](docs/gateway.md).
- **No wall clock.** Notes are permanent unless you give them an expiry, and time
  moves only when the caller says so, with the `advance` verb. A note
  touched at least three times, first write included, becomes permanent at the
  next `advance`, if it has not expired by then. The count lives in memory only:
  a restart sets it back to one, as if the note had just been written.
- **Tested on Linux and Windows.** The macOS arm64 build is checked by CI only.

## What you can rely on

- **Every note you save or delete goes to a log on disk** before it is
  confirmed, and the log is replayed after a crash.
- **Every search result declares its confidence.** Reading a note by its exact
  key gives 1.0; `search` always gives less. If nothing is close enough, the
  answer is empty.
- **Large notes can be previewed.** `peek`, and `open` in the `small` mode, return
  a bounded piece with the full size, and say if it was cut. `get` returns the
  whole note.
- **When memory is full** (256 MiB), ddbb drops little-used notes that have an
  expiry. Permanent notes are never dropped: if only those are left, the write
  is refused with an error.

The tests for these run on every push, also under ASan and UBSan.

## More numbers

- **At equal recall it spends 2.5× fewer bytes than a lexical index.** Same 48
  questions, same 100 notes: BM25 and SQLite FTS5 reach 48/48 at 111 bytes per
  task, `ddbb` at 45 with one entry where they need 2.6. That holds only when
  the query arrives as content words: given the raw question, it delivers 16/48.
- **Given the raw question, `search_text` finds 48/48**, like BM25 and at about
  the same cost: 114 bytes per task against 111. It is the same formula, inside
  the same file.
- **Injected by the harness, the memory costs fewer bytes.** On 48 tasks at
  0.5B, `ddbb-prefill` solves **43** at **131** bytes per task; BM25 and SQLite
  FTS5 solve **40** at **198** each. The accuracy gap is noise (p = 0.51), the
  byte count is exact. In the same run, one corrected schema line took the tool
  version from **19** solved to **44**.

In our first benchmark, ddbb scored 0% on the two smaller models, where the full
context scored 72.9% and 64.6%. We published that too, with what we changed
afterwards. All of it is in
**[BENCHMARK.md](BENCHMARK.md)**, including the runs we lost and what the
numbers do not prove.

## Other ways to install

- **Prebuilt binaries** for Windows x86_64, Linux x86_64 and macOS arm64, with
  their SHA256: [latest release](https://github.com/SeraFRA/ddbb/releases/latest).
- **From source**, with `gcc` and `make` (on Windows, MinGW and `mingw32-make`):

```bash
git clone https://github.com/SeraFRA/ddbb && cd ddbb
make mcp_server && ./mcp_server memory.db     # MCP on stdin and stdout
make motore_demo && ./motore_demo             # the engine's own tests
```

To try it by hand, without a model, run `python -m ddbb --db memory.db`: it
opens a prompt.

## Read more

- **[docs/](docs/README.md)**: the manual, with [every verb](docs/verbs.md),
  [the three modes](docs/modes.md) and [the file format](docs/storage.md).
- **[BENCHMARK.md](BENCHMARK.md)**: every number, and how to reproduce it.
- **[AGENTS.md](AGENTS.md)** (Italian): how a human and an AI work together on
  this repo.
- **[didattica/](didattica/README.md)** (Italian): the story of the project, its
  bugs, and a [book](didattica/libro/README.md) that starts from "what is a
  database".

## License

MIT, see [LICENSE](LICENSE).
