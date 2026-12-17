"""ddbb.dottore -- diagnosis, not measurement.

Why it exists: `metrics` and `prefetch_stat` give NUMBERS, and a number does
not say what to do. This module says what is broken, with the threshold
written next to it, and why it is broken. The two diagnoses that really
matter are the ones that bit us: a snapshot stalled for days (the prefetcher
reads the snapshot, not the WAL, and stayed silent) and a mute hook
(fail-open without an "am I alive?" is indistinguishable from working).

CONTRACT:
  * three verdicts only: `ok`, `warning`, `fault`. No "maybe" [I6];
  * every threshold is a number declared here, not a taste;
  * READ-ONLY: the doctor does not write, does not save, does not compact.
    Whoever treats is whoever reads, with a command at hand in the detail;
  * if another process owns the db (the normal case of a connector), the
    checks on the LIVE db are skipped and it is SAID: it is not a fault, and
    a doctor crying wolf for the normal case is worse than a mute one;
  * exit != 0 if there is at least one fault, so the CI can use it as a gate.
"""

from __future__ import annotations

import time
from pathlib import Path

from . import filo
from .binario import VERSIONE
from .cliente import Cliente, ErroreTool

MAGIE = {b"PDB1": 12, b"PDB2": 16}   # [I13]: v2 porta il tick nell'header
DIM_HEADER = 16

# the thresholds, declared (and a number without a unit is not a threshold)
SNAPSHOT_VECCHIO_S = 3600       # WAL more recent than the snapshot by over 1h
HOOK_MUTO_S = 24 * 3600         # no prediction parked for 24h
SPAZZATURA_MAX = 0.50           # over half of the arena is garbage
LOAD_FACTOR_MAX_X10 = 9         # the index declares the load x10
VIVE_MAX = 60000                # the 65536 slots: beyond, compact or empty

OK, WARNING, FAULT = "ok", "warning", "fault"

# the [I11] notice of the server is still in Italian (it lives in
# mcp_server.c, which is not ours): both spellings are recognised, so the
# doctor keeps saying "another owner, checks skipped" when the message
# eventually moves to English too
POSSEDUTO = "posseduto"


def _eta(secondi: float) -> str:
    """An age in a readable shape, without useless zeros."""
    if secondi < 90:
        return f"{secondi:.0f} s"
    if secondi < 90 * 60:
        return f"{secondi / 60:.0f} min"
    if secondi < 48 * 3600:
        return f"{secondi / 3600:.1f} h"
    return f"{secondi / 86400:.1f} days"


def _mtime(p: Path) -> float | None:
    try:
        return p.stat().st_mtime
    except OSError:
        return None


def _dimensione(p: Path) -> int | None:
    try:
        return p.stat().st_size
    except OSError:
        return None


def _controlla_disco(db: Path) -> list[tuple[str, str, str]]:
    """The checks made on the FILES: they hold on an owned db too."""
    esiti: list[tuple[str, str, str]] = []

    if not db.exists():
        esiti.append((WARNING, "db file",
                      f"{db} does not exist: the first start creates it"))
        return esiti

    dimensione = _dimensione(db) or 0
    try:
        with db.open("rb") as f:
            intestazione = f.read(DIM_HEADER)
    except OSError as e:
        esiti.append((FAULT, "db file", f"cannot read it: {e}"))
        return esiti

    if intestazione[:4] not in MAGIE:
        esiti.append((FAULT, "db file",
                      "the header is neither PDB1 nor PDB2: either it is not "
                      "a ddbb db, or it is truncated. I do not touch it"))
        return esiti
    if dimensione < DIM_HEADER:
        esiti.append((FAULT, "db file",
                      f"{dimensione} bytes: less than the header"))
        return esiti

    formato = intestazione[:4].decode("ascii")
    dichiarate = int.from_bytes(intestazione[8:12], "little")
    if formato == "PDB2":
        tick = int.from_bytes(intestazione[12:16], "little")
        esiti.append((OK, "db file",
                      f"{dimensione} bytes, PDB2, {dichiarate} declared entries, "
                      f"written at tick {tick}"))
    else:
        esiti.append((WARNING, "db file",
                      f"{dimensione} bytes, PDB1, {dichiarate} declared entries: "
                      "the old format does not carry the clock, so a reopen "
                      "restarts it (the next `save` writes PDB2)"))

    # (the fault that bit us) empty snapshot + full WAL
    wal = db.with_name(db.name + ".wal")
    wal_dimensione = _dimensione(wal) or 0
    if dichiarate == 0 and wal_dimensione > 0:
        esiti.append((FAULT, "empty snapshot",
                      f"0 entries on disk but {wal_dimensione} bytes of WAL: "
                      "the keys live only in the log, and whoever reads the "
                      "snapshot (the prefetcher) does not see them. Remedy: "
                      "`save`"))
    return esiti


def _controlla_freschezza(db: Path, adesso: float) -> list[tuple[str, str, str]]:
    """Snapshot, WAL and staging: who is old, and by how much."""
    esiti: list[tuple[str, str, str]] = []
    wal = db.with_name(db.name + ".wal")
    m_snap, m_wal = _mtime(db), _mtime(wal)
    wal_dimensione = _dimensione(wal) or 0

    if m_snap is not None and m_wal is not None and wal_dimensione > 0:
        distacco = max(0.0, m_wal - m_snap)
        if distacco > SNAPSHOT_VECCHIO_S:
            esiti.append((WARNING, "stalled snapshot",
                          f"the WAL is more recent by {_eta(distacco)} "
                          f"({wal_dimensione} bytes to be inked): a crash "
                          "loses nothing, but whoever reads the snapshot "
                          "stays behind. Remedy: `save`"))
        else:
            esiti.append((OK, "snapshot", f"up to date ({_eta(distacco)} from "
                                          "the WAL)"))

    staging = db.with_name(db.name + ".prefetch")
    m_staging = _mtime(staging)
    if m_staging is None:
        esiti.append((WARNING, "prefetch", "no prediction ever parked: if "
                                          "the hook is configured, it is "
                                          "mute"))
    else:
        eta = adesso - m_staging
        if eta > HOOK_MUTO_S:
            esiti.append((WARNING, "prefetch",
                          f"last prediction {_eta(eta)} ago (threshold "
                          f"{_eta(HOOK_MUTO_S)}): the hook may be dead - a "
                          "mute fail-open does not announce itself"))
        else:
            esiti.append((OK, "prefetch",
                          f"last prediction {_eta(eta)} ago"))

    lucchetto = db.with_name(db.name + ".lock")
    if lucchetto.exists():
        eta = adesso - (_mtime(lucchetto) or adesso)
        esiti.append((OK, "lock",
                      f"present, touched {_eta(eta)} ago: there is an owner "
                      "(and the lock falls with it)"))
    else:
        esiti.append((OK, "lock", "absent: no owner"))
    return esiti


def _controlla_vivo(c: Cliente) -> list[tuple[str, str, str]]:
    """The checks that want the db OPEN: arena, coherence, prefetch."""
    esiti: list[tuple[str, str, str]] = []

    versione = getattr(c, "versione", "?")
    esiti.append((OK if versione == VERSIONE else WARNING, "version",
                  f"server {versione}, client {VERSIONE}"
                  + ("" if versione == VERSIONE
                     else ": two different versions on the same wire")))

    try:
        catalogo = c.catalogo()
    except ErroreTool as e:
        esiti.append((FAULT, "catalog", str(e)))
        catalogo = []
    esiti.append((OK if catalogo else FAULT, "catalog",
                  f"{len(catalogo)} verbs listed in this mode"))

    # the SERVICE verbs are not in tools/list by contract [M18], so the
    # catalog does not say whether they are there: we TRY, with an innocuous
    # read. It was the defect of the first version of the doctor: it shouted
    # "the server is old" at a new server, because it looked in tools/list for
    # verbs that by contract are not there.
    try:
        carta = c.tool(filo.V_ENCODING, key="doctor/sonda")
        ha_carta = isinstance(carta, dict) and filo.K_STATE in carta
    except ErroreTool as e:
        ha_carta = False
        esiti.append((WARNING, "service verbs",
                      f"`encoding` does not answer ({e}): the server is "
                      "older than the client. Remedy: recompile "
                      "`make mcp_server`"))
    if ha_carta:
        esiti.append((OK, "service verbs",
                      "`encoding` answers (it is a service verb: not listed, "
                      "and served all the same)"))

    try:
        m = c.tool(filo.V_METRICS)
    except ErroreTool as e:
        esiti.append((WARNING, "metrics", str(e)))
        return esiti

    vive = m.get(filo.K_LIVE) or {}
    if vive.get(filo.K_COHERENT) is False:
        esiti.append((FAULT, "coherence [I7]",
                      f"counted {vive.get(filo.K_COUNTED)} against declared "
                      f"{vive.get(filo.K_DECLARED)}: the contract is broken, do "
                      "not trust the data"))
    else:
        esiti.append((OK, "coherence [I7]",
                      f"{vive.get(filo.K_COUNTED, '?')} live, counted and "
                      "declared"))

    if m.get(filo.K_FAULT):
        esiti.append((FAULT, "derivatives",
                      "fault declared: the derivatives are stale"))

    arena = m.get(filo.K_ARENA) or {}
    usato = arena.get(filo.K_USED) or 0
    spazzatura = arena.get(filo.K_GARBAGE) or 0
    if usato:
        quota = spazzatura / usato
        if quota > SPAZZATURA_MAX:
            esiti.append((WARNING, "arena",
                          f"{quota:.0%} of the arena is garbage (threshold "
                          f"{SPAZZATURA_MAX:.0%}): `save` compacts it"))
        else:
            esiti.append((OK, "arena",
                          f"{usato} bytes used, {quota:.0%} of garbage"))

    slot = m.get(filo.K_SLOTS) or {}
    carico = slot.get(filo.K_LOAD_X10) or 0
    if carico >= LOAD_FACTOR_MAX_X10:
        esiti.append((WARNING, "index",
                      f"load {carico / 10:.0f}% (threshold "
                      f"{LOAD_FACTOR_MAX_X10 / 10:.0f}%): the probes grow"))
    else:
        esiti.append((OK, "index", f"load {carico / 10:.0f}%"))

    if (vive.get(filo.K_COUNTED) or 0) >= VIVE_MAX:
        esiti.append((WARNING, "keys",
                      f"{vive.get(filo.K_COUNTED)} live out of 65 536: this is a "
                      "working memory, not a warehouse"))

    try:
        p = c.tool(filo.V_PREFETCH_STAT)
    except ErroreTool as e:
        esiti.append((WARNING, "prefetcher", str(e)))
        return esiti
    if not p.get(filo.K_STAGED):
        esiti.append((WARNING, "prefetcher",
                      "no prediction parked: speculation is not running (or "
                      "the hook is mute)"))
    elif (p.get(filo.K_BALANCE) or 0) < 0:
        esiti.append((WARNING, "prefetcher",
                      f"balance {p.get(filo.K_BALANCE)} bytes: speculation costs "
                      f"more than it saves (hit_rate "
                      f"{p.get(filo.K_HIT_RATE, 0):.2f}). The number is honest "
                      "even when it disproves the idea: turn it off or "
                      "improve the prediction"))
    else:
        esiti.append((OK, "prefetcher",
                      f"hit_rate {p.get(filo.K_HIT_RATE, 0):.2f}, balance "
                      f"{p.get(filo.K_BALANCE)} bytes"))
    return esiti


def diagnosi(db: str | None, modo: str | None = None,
             adesso: float | None = None) -> list[tuple[str, str, str]]:
    """All the checks, in order: first the files, then the live db."""
    adesso = adesso if adesso is not None else time.time()
    percorso = Path(db) if db else None
    esiti: list[tuple[str, str, str]] = []

    if percorso is None:
        esiti.append((WARNING, "db",
                      "no --db: a memory db has no filesystem to look at"))
    else:
        esiti.extend(_controlla_disco(percorso))
        esiti.extend(_controlla_freschezza(percorso, adesso))
        if not percorso.exists():
            return esiti

    # if the files ALREADY say something is broken, nothing is opened: a
    # server born on an unreadable db dies, and its error would look like a
    # server fault instead of a file one
    illeggibile = any(livello == FAULT and titolo == "db file"
                      for livello, titolo, _ in esiti)
    if illeggibile:
        esiti.append((WARNING, "server",
                      "I do not open a db that cannot be read: first the "
                      "file, then the engine"))
        return esiti

    try:
        with Cliente(db=db, modo=modo) as c:
            esiti.extend(_controlla_vivo(c))
    except ErroreTool as e:
        esiti.append((FAULT, "server", str(e)))
    except RuntimeError as e:
        testo = str(e)
        # the NORMAL case of a connector: another process owns the db.
        # Distinct from the server that does not start for other reasons,
        # which is a fault.
        if POSSEDUTO in testo:
            esiti.append((OK, "server",
                          "db owned by another process (normal): the checks "
                          "on the live db are skipped, and the lock falls "
                          "with it"))
        else:
            esiti.append((FAULT, "server", testo[:300]))
    return esiti


def render(esiti: list[tuple[str, str, str]], db: str | None) -> str:
    righe = [f"ddbb doctor - {db or 'memory db'}"]
    for livello, titolo, dettaglio in esiti:
        righe.append(f"  [{livello:<10}] {titolo:<16} {dettaglio}")
    guasti = sum(1 for e in esiti if e[0] == FAULT)
    attenzioni = sum(1 for e in esiti if e[0] == WARNING)
    righe.append("")
    if guasti:
        righe.append(f"{guasti} fault{'s' if guasti > 1 else ''}, "
                     f"{attenzioni} warning{'s' if attenzioni != 1 else ''}: "
                     "not everything is fine, and faults are faults")
    elif attenzioni:
        righe.append(f"no faults, {attenzioni} "
                     f"warning{'s' if attenzioni != 1 else ''}: worth a look")
    else:
        righe.append("all in order: no faults, no warnings")
    return "\n".join(righe)
