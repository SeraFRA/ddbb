# Formal verification spike: the .ddbp archive format in Lean 4

**Status: spike completed, measured, time-boxed.** This document reports what
was actually proven, what was only measured, what it cost, and a
recommendation. Nothing here is a promise; every claim is backed by the
`lake build` output and the differential-gate run quoted below.

Component chosen: the **`.ddbp` archive format** (`pack`/`unpack`, magic
`DDBP`) introduced in commits `332a739..c6fbce2` — 100-byte manifest
(magic, format version, engine version, tick, declared live keys, payload
bytes, payload sha256, seal = sha256 of the first 68 bytes) + payload of
PDB2 records in canonical key order. Format contract:
`didattica/preregistrazione-pack.md`, `docs/storage.md`, `motore.h`.

All code lives in `formal/`, a new directory outside the C product, with
its own lakefile. Generated artifacts (`.lake/`, `build/`, `gate/corpus/`)
are gitignored; sources are committed.

## 1. Environment (measured, reversible)

Lean was **not installed**. Installed reversibly, outside the repo:

* `elan` v4.5.0 (official `elan-x86_64-pc-windows-msvc.zip`) + Lean
  **4.37.1** toolchain, both under `C:\Users\franc\.elan` (~1 min total,
  network was fast). Removal = delete that directory; nothing else was
  touched (installer run with `--no-modify-path`).
* **Core only — no mathlib** (a mathlib dependency would have cost a
  multi-GB cache download, outside a time-boxed spike). Consequence: the
  sort-uniqueness lemma needed for determinism was proven by hand
  (`pairwise_eq_of_perm`).

## 2. What was PROVEN (real `lake build` output)

Clean build from scratch, Windows native, Lean 4.37.1:

```
$ rm -rf .lake/build && lake build
[ok] [4/32] Built Ddbp.Bytes (1.1s)
[ok] [7/32] Built Ddbp.Crc (1.7s)
[ok] [10/32] Built Ddbp.Sha256 (2.4s)
[ok] [13/32] Built Ddbp.Record (2.3s)
[ok] [16/32] Built Ddbp.Manifest (1.8s)
[ok] [19/32] Built Ddbp.Pack (1.1s)
[ok] [22/32] Built Ddbp.Rejection (1.2s)
[ok] [29/32] Built Main (1.2s)
[ok] [32/32] Built «ddbp-validate»:exe (590ms)
Build completed successfully (32 jobs).     (12.4 s wall clock)
```

85 theorems total (including helper lemmas), 0 `sorry`, 0 warnings.
The load-bearing ones:

**The hash primitives are real** (Lean mirror of C gate [PACK] H6):

* `sha256_empty`, `sha256_abc` — FIPS 180-4 test vectors, proved by
  `native_decide` on a from-scratch SHA-256 implementation
  (`Ddbp/Sha256.lean`);
* `crc32_check_vector` — CRC-32 of "123456789" = `0xCBF43926`
  (`Ddbp/Crc.lean`).

**Record codec** (`Ddbp/Record.lean`):

* `validaEntry_encodeRecord` — `validaEntry (encodeRecord r ++ rest)`
  returns `.valida` with the original record: the model's encoder and the
  mirror of C's `valida_entry` agree on well-formed records (CRC, dead
  bit, TTL with C's uint32 wraparound mirrored by `wrappedSub`).

**Manifest / chain** (`Ddbp/Manifest.lean`):

* `verifyArchive_buildManifest` — an archive built by `buildManifest`
  passes `verifyArchive` (the mirror of `verifica_archivio`) with the
  expected fields;
* `verifyArchive_ok_facts` — everything a verified archive guarantees
  (length, magic, version, seal, size, payload sha, parsed fields).

**(a) Determinism [PA1]** (`Ddbp/Pack.lean`):

* `pack_perm`: `l1 ~ l2` (same multiset of records) and distinct keys
  imply `pack l1 tick ver = pack l2 tick ver`. The canonical order is
  core's lexicographic `≤` on `List UInt8` (a linear order), which is
  exactly C's `cmp_off_chiave` (memcmp on key bytes, shorter-first);
  permutation-invariance follows from `mergeSort_perm` plus a hand-proven
  sort-uniqueness lemma `pairwise_eq_of_perm`.
* `verifyArchive_pack` — pack output verifies.

**(b) Rejection [PA3]** (`Ddbp/Rejection.lean`) — honestly decomposed:

* **Unconditional** (no hash assumption): `verifyArchive_short`
  (truncation < 100 bytes), `flip_magic_rejected` (bytes 0..3),
  `flip_version_rejected` (bytes 4..7), `flip_seal_rejected`
  (bytes 68..99 — the seal is compared against the digest of the
  *unchanged* first 68 bytes);
* **Collision-conditional**: `flip_manifest_collision` (bytes 8..67) and
  `flip_payload_collision` (payload) state: *if* the flipped archive still
  verifies, *then* an explicit SHA-256 collision exists (two distinct
  inputs with equal digest, constructed in the theorem). "Any flipped byte
  is refused" therefore holds **up to SHA-256 collision resistance** —
  which is all a checksum chain can promise.

## 3. Differential gate (measured, not proven)

`formal/gate/run_gate.py` — **file-based comparison** (declared: linking
Lean to C in-process was not attempted; the Lean executable
`ddbp-validate` reads the file and prints `ACCETTA vive=.. scartate=..
tick=..` / `RIFIUTA <motivo>`, the C harness `c_decides.exe` calls the
real `motore_unpack` and prints the same shape, Python compares).

Corpus: 22 files generated from a **real archive packed by the C engine**
(4 records, binary value, one TTL record expiring at tick 1100) — valid,
second pack (H2 byte-identity, verified), flips in every manifest region,
seal flips, payload flips, truncations, extension, empty, random, PDB2
snapshot (wrong magic), and two "smart" tampers that recompute the chain
hashes (one breaks the record CRC, one is a fully valid re-sealed
archive). Each file is run at **two ticks** (500 = pack tick, 1200 =
one record expired) to exercise the TTL filter parity.

Result (full table in `formal/gate/last_run.txt`):

```
confronti: 44 (22 file x 2 tick), divergenze C<->Lean: 0,
decisioni contrarie all'atteso: 0
GATE VERDE
```

Notable measured parities: `ACCETTA vive=4 scartate=0 tick=500` and
`ACCETTA vive=3 scartate=1 tick=1200` **identical on both sides**
(TTL filter + effective tick `max(requested, file)`); the smart tamper
with stale record CRC is refused by both (`record non valido` vs C
`code=-5`); the fully re-sealed tamper is **accepted by both** — the
declared limit that the chain is a checksum, not a MAC. Python-side
parity checks (manifest fields, payload sha, seal, all 4 record CRCs via
`zlib.crc32`, canonical key order) also passed.

## 4. What was NOT proven (declared limits)

1. **The proofs hold on the Lean model, not on the C binary.** The
   C ↔ model correspondence is covered **only by the differential gate**,
   not by a refinement proof. A refinement proof (C semantics in Lean)
   was out of scope for the spike.
2. **Roundtrip (c) at archive level is not a Lean theorem.** The
   walk-induction proof (`unpackModel (pack …) tick`) exceeded the time
   box (kernel deep-recursion on the encoded-payload match); it was
   dropped from the proven set. The round trip is **measured** by the
   gate instead (vive/scartate/tick parity at two ticks, 0 divergences).
   Record-level encode→validate roundtrip *is* proven
   (`validaEntry_encodeRecord`).
3. **Manifest/payload flip rejection is collision-conditional** (see
   §2b); only magic/version/seal/truncation rejections are unconditional.
4. **The chain is not a MAC**: anyone who recomputes sha256 can forge a
   valid archive (demonstrated by `smart_tamper_valid`, accepted by both
   sides). Integrity against *accidental/casual* corruption only.
5. **TTL/effective-tick semantics** are mirrored in the model and
   measured by the gate at two ticks, not proven.
6. **The loader** (`motore_apri_da`, safe-prefix semantics) is out of
   scope; the gate targets `unpack` only.
7. Record fields are native u32 in C (little-endian on every supported
   target — inherited declared limit); the model reads them explicitly
   little-endian.

## 5. Cost (measured)

Wall clock **~62 minutes** (22:47 → 23:49 local, machine clock):

| phase | time |
| --- | --- |
| reading format code + docs | ~10 min |
| elan + Lean 4.37.1 install | ~1 min (fast network) |
| Lean model + proofs (iteration) | ~35 min |
| C harness + fixture + gate script | ~10 min |
| gate runs + doc | ~5 min |

Obstacles hit: no Lean installed (solved, reversible); no mathlib (sort
uniqueness proven by hand); `by_contra` unavailable without Std
(constructive `absurd` used instead); `List.get?` absent in 4.37
(`args[1]?` notation); the walk-induction roundtrip proof hit kernel
deep recursion and was dropped from the proven set (covered by the gate);
Windows subprocess PATH quirk in the gate script (fixed with the absolute
`lake.exe` path).

## 6. Recommendation

**Keep the differential gate; do not invest in a C-level refinement
proof.** The gate is cheap (~30 s including builds), exercises real C
code paths (chain + record walk + TTL filter), and caught nothing on
this corpus — which is itself evidence the C implementation matches its
spec on the tested inputs. The Lean model is valuable as
documentation-as-code of the format and as a home for the proven
format-level theorems (determinism, unconditional rejections,
collision-conditional integrity). A full refinement proof of `motore.c`
would cost weeks for a workload whose bottleneck is the model turn and
`fsync`, not archive correctness. Suggested next step if extended: wire
`run_gate.py` into the pre-push routine (not CI — the Lean toolchain is
~500 MB), and re-run it whenever `verifica_archivio`/`valida_entry`/
`motore_unpack` change.

## 7. Layout

```
formal/
  lean-toolchain, lakefile.toml      Lean 4.37.1, core only
  Ddbp/Bytes.lean                    u32 LE, take/drop algebra, flipByte + lemmas
  Ddbp/Crc.lean                      CRC-32 + check vector
  Ddbp/Sha256.lean                   SHA-256 (FIPS 180-4) + test vectors
  Ddbp/Record.lean                   PDB2 record codec + validaEntry mirror
  Ddbp/Manifest.lean                 100-byte manifest + verifyArchive mirror
  Ddbp/Pack.lean                     canonical order, pack, unpackModel, determinism
  Ddbp/Rejection.lean                rejection theorems (b)
  Main.lean                          ddpb-validate executable (gate's Lean side)
  c_side/c_fixture.c, c_decides.c    C side (real motore_pack / motore_unpack)
  gate/run_gate.py                   differential gate
  gate/last_run.txt                  full gate output (generated, gitignored)
```
