# formal/ — Lean 4 model of the .ddbp archive format (spike)

Time-boxed formal-verification spike on the `.ddbp` archive format
(`pack`/`unpack`, commits `332a739..c6fbce2`). **Read
`docs/formal-verification-spike.md` first** — it states what was proven,
what was only measured, the cost, and the recommendation.

* `Ddbp/` — the Lean model (core only, no mathlib): byte utilities,
  CRC-32, SHA-256 (FIPS vectors proved), PDB2 record codec, the 100-byte
  manifest + integrity chain, canonical order + `pack`/`unpackModel`,
  determinism and rejection theorems.
* `Main.lean` — `ddbp-validate` executable: the Lean side of the
  differential gate (`ddbp-validate <file> [tick]`).
* `c_side/` — C harnesses built against the real `motore.c`.
* `gate/run_gate.py` — differential gate: same corpus to C
  `motore_unpack` and to the Lean model; exits 1 on any divergence.
  Run: `python formal/gate/run_gate.py` (needs elan on PATH or uses
  `~/.elan/bin/lake.exe`).

Build: `lake build` (Lean 4.37.1 via elan, see `lean-toolchain`).
Generated artifacts (`.lake/`, `build/`, `gate/corpus/`,
`gate/last_run.txt`) are gitignored.
