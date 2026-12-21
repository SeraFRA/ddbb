#!/usr/bin/env python3
"""run_gate.py — DIFFERENTIAL GATE: C motore_unpack vs the Lean model.

Same corpus of .ddbp files (valid + corrupted) is passed to both sides:
  * C side:   formal/build/c_decides.exe  (real motore_unpack, motore.c)
  * Lean side: formal/.lake/build/bin/ddbp-validate.exe (the model)

The gate exits 1 if the two decisions diverge on any file, or if a
decision contradicts the preregistered expectation for that file.

Corpus (generated from a real archive packed by the C engine):
  valid, valid2 (byte-identity, H2), flips in every manifest region,
  flips in the seal, flips in the payload, truncations, extension,
  empty, random, PDB2 snapshot (wrong magic), and two "smart" tampers
  that recompute the chain hashes (one breaks the record CRC, one is a
  fully valid re-sealed archive — the declared limit: the chain is a
  checksum, not a MAC).

Usage: python formal/gate/run_gate.py [--skip-build]
"""
import hashlib
import os
import struct
import subprocess
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
FORMAL = os.path.dirname(HERE)
ROOT = os.path.dirname(FORMAL)
BUILD = os.path.join(FORMAL, "build")
CORPUS = os.path.join(HERE, "corpus")
ELAN_BIN = os.path.expanduser(r"~\.elan\bin")
LEAN_EXE = os.path.join(FORMAL, ".lake", "build", "bin", "ddbp-validate.exe")
TICKS = [500, 1200]          # 500 = pack tick (all live); 1200 = "al" expired
EXPECT_VIVE = {500: (4, 0), 1200: (3, 1)}   # (vive, scartate) for valid archives


def run(cmd, cwd=None, env=None):
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)


def sh(cmd, **kw):
    r = run(cmd, **kw)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr, file=sys.stderr)
        raise SystemExit(f"command failed: {cmd}")
    return r


def build_c_tools():
    os.makedirs(BUILD, exist_ok=True)
    cflags = ["gcc", "-Wall", "-Wextra", "-std=c11", "-O2",
              "-D_POSIX_C_SOURCE=200809L", "-I", ROOT]
    sh(cflags + ["-o", os.path.join(BUILD, "c_fixture.exe"),
                 os.path.join(FORMAL, "c_side", "c_fixture.c"),
                 os.path.join(ROOT, "motore.c"), "-lm"])
    sh(cflags + ["-o", os.path.join(BUILD, "c_decides.exe"),
                 os.path.join(FORMAL, "c_side", "c_decides.c"),
                 os.path.join(ROOT, "motore.c"), "-lm"])


def build_lean():
    env = dict(os.environ)
    env["PATH"] = ELAN_BIN + os.pathsep + env.get("PATH", "")
    sh([os.path.join(ELAN_BIN, "lake.exe"), "build"], cwd=FORMAL, env=env)


def u32le(b, off):
    return struct.unpack_from("<I", b, off)[0]


def parse_records(payload):
    """Walk PDB2 records; return list of (off, head24, key, value)."""
    recs = []
    off = 0
    while off < len(payload):
        kl = u32le(payload, off + 4)
        vl = u32le(payload, off + 8)
        dim = 24 + kl + vl
        recs.append((off, payload[off:off + 24],
                     payload[off + 24:off + 24 + kl],
                     payload[off + 24 + kl:off + dim]))
        off += dim
    assert off == len(payload), "record walk did not consume the payload"
    return recs


def reseal(manifest, payload):
    """Recompute payload sha (36..68) and seal (68..100) after a tamper."""
    m = bytearray(manifest)
    m[36:68] = hashlib.sha256(payload).digest()
    m[68:100] = hashlib.sha256(bytes(m[:68])).digest()
    return bytes(m)


def flip(b, i):
    b = bytearray(b)
    b[i] ^= 0x01
    return bytes(b)


def main():
    skip_build = "--skip-build" in sys.argv
    os.makedirs(CORPUS, exist_ok=True)
    if not skip_build:
        build_c_tools()
        build_lean()

    # --- fixture: real archives from the C engine -------------------------
    valid = os.path.join(CORPUS, "valid.ddbp")
    valid2 = os.path.join(CORPUS, "valid2.ddbp")
    snap = os.path.join(CORPUS, "snapshot.pdb2")
    r = sh([os.path.join(BUILD, "c_fixture.exe"), valid, valid2, snap])
    print("fixture:", r.stdout.strip())

    v = open(valid, "rb").read()
    v2 = open(valid2, "rb").read()
    assert v == v2, "H2 violated: two packs of the same db differ"
    print(f"H2 evidence: two packs byte-identical ({len(v)} bytes)")

    # --- Python-side parity checks on the valid archive -------------------
    manifest, payload = v[:100], v[100:]
    assert manifest[:4] == b"DDBP"
    assert u32le(manifest, 4) == 1
    assert u32le(manifest, 24) == 500, "manifest tick"
    assert u32le(manifest, 28) == 4, "declared live keys"
    assert u32le(manifest, 32) == len(payload), "payload bytes"
    assert manifest[36:68] == hashlib.sha256(payload).digest(), "payload sha"
    assert manifest[68:100] == hashlib.sha256(manifest[:68]).digest(), "seal"
    recs = parse_records(payload)
    assert len(recs) == 4
    for off, head, key, val in recs:
        crc = zlib.crc32(head[:20] + key + val) & 0xFFFFFFFF
        assert crc == u32le(head, 20), f"CRC parity broken at record {key}"
    keys = [k for _, _, k, _ in recs]
    assert keys == sorted(keys), "canonical order"
    print("python parity: manifest fields, payload sha, seal, 4 record CRCs OK")
    print("canonical key order:", [k.decode('latin1') for k in keys])

    # --- corrupted corpus --------------------------------------------------
    cases = []   # (name, bytes, expected)  expected in {"ACCETTA", "RIFIUTA"}
    cases.append(("valid", v, "ACCETTA"))
    cases.append(("valid2", v2, "ACCETTA"))
    cases.append(("flip_magic", flip(v, 0), "RIFIUTA"))
    cases.append(("flip_version", flip(v, 4), "RIFIUTA"))
    cases.append(("flip_enginever", flip(v, 8), "RIFIUTA"))
    cases.append(("flip_tick", flip(v, 24), "RIFIUTA"))
    cases.append(("flip_livekeys", flip(v, 28), "RIFIUTA"))
    cases.append(("flip_pbytes", flip(v, 32), "RIFIUTA"))
    cases.append(("flip_payloadsha", flip(v, 36), "RIFIUTA"))
    cases.append(("flip_seal_first", flip(v, 68), "RIFIUTA"))
    cases.append(("flip_seal_last", flip(v, 99), "RIFIUTA"))
    cases.append(("flip_payload_first", flip(v, 100), "RIFIUTA"))
    cases.append(("flip_payload_mid", flip(v, 100 + len(payload) // 2), "RIFIUTA"))
    cases.append(("truncated_short", v[:60], "RIFIUTA"))
    cases.append(("truncated_manifest", v[:99], "RIFIUTA"))
    cases.append(("truncated_payload", v[:-1], "RIFIUTA"))
    cases.append(("extended", v + b"\x00", "RIFIUTA"))
    cases.append(("empty", b"", "RIFIUTA"))
    cases.append(("random", bytes(range(256)), "RIFIUTA"))
    cases.append(("pdb2_snapshot", open(snap, "rb").read(), "RIFIUTA"))

    # smart tamper 1: flip a value byte, recompute chain hashes, leave the
    # record CRC stale -> chain intact, record invalid -> both must refuse
    off, head, key, val = recs[1]
    bad_val = bytes([val[0] ^ 0x01]) + val[1:]
    p1 = bytearray(payload)
    p1[off + 24 + len(key):off + 24 + len(key) + len(val)] = bad_val
    p1 = bytes(p1)
    cases.append(("smart_tamper_crc", reseal(manifest, p1) + p1, "RIFIUTA"))

    # smart tamper 2: same flip + fix the record CRC + reseal -> a fully
    # valid, different archive -> both must ACCEPT (chain is not a MAC)
    p2 = bytearray(p1)
    new_head = bytearray(head)
    crc = zlib.crc32(bytes(new_head[:20]) + key + bad_val) & 0xFFFFFFFF
    struct.pack_into("<I", new_head, 20, crc)
    p2[off:off + 24] = bytes(new_head)
    p2 = bytes(p2)
    cases.append(("smart_tamper_valid", reseal(manifest, p2) + p2, "ACCETTA"))

    for name, data, _ in cases:
        with open(os.path.join(CORPUS, name + ".ddbp"), "wb") as f:
            f.write(data)

    # --- run both sides -----------------------------------------------------
    c_exe = os.path.join(BUILD, "c_decides.exe")
    rows = []
    divergences = 0
    unexpected = 0
    for name, data, expected in cases:
        path = os.path.join(CORPUS, name + ".ddbp")
        for tick in TICKS:
            dest = os.path.join(BUILD, f"dest_{name}_{tick}.db")
            if os.path.exists(dest):
                os.remove(dest)
            rc = run([c_exe, path, dest, str(tick)])
            rl = run([LEAN_EXE, path, str(tick)])
            c_line = rc.stdout.strip().splitlines()[0] if rc.stdout.strip() else "<no output>"
            l_line = rl.stdout.strip().splitlines()[0] if rl.stdout.strip() else "<no output>"
            c_dec = c_line.split()[0]
            l_dec = l_line.split()[0]
            ok = (c_dec == l_dec)
            # on ACCETTA compare the numbers too
            if ok and c_dec == "ACCETTA":
                c_nums = c_line.split()[1:]
                l_nums = l_line.split()[1:]
                ok = (c_nums == l_nums)
            if ok and expected == "ACCETTA":
                vive, sc = EXPECT_VIVE[tick]
                ok = (f"vive={vive}" in c_line and f"scartate={sc}" in c_line)
            if not ok:
                divergences += 1
            if c_dec != expected:
                unexpected += 1
            rows.append((name, tick, expected, c_line, l_line, "OK" if ok else "DIVERGENZA"))

    # --- report ---------------------------------------------------------------
    print()
    print(f"{'file':24s} {'tick':>5s} {'expected':9s} {'C':44s} {'Lean':44s} verdict")
    for name, tick, expected, c_line, l_line, verdict in rows:
        print(f"{name:24s} {tick:5d} {expected:9s} {c_line:44s} {l_line:44s} {verdict}")
    print()
    total = len(rows)
    print(f"confronti: {total} ({len(cases)} file x {len(TICKS)} tick), "
          f"divergenze C<->Lean: {divergences}, "
          f"decisioni contrarie all'atteso: {unexpected}")
    if divergences or unexpected:
        print("GATE ROSSO")
        sys.exit(1)
    print("GATE VERDE")


if __name__ == "__main__":
    main()
