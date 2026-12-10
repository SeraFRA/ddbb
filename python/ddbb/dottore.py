"""ddbb.dottore — diagnosi, non misura.

Perche' esiste: `metriche` e `prefetch_stat` dicono dei NUMERI, e un numero
non dice cosa fare. Questo modulo dice cosa e' rotto, con la soglia scritta
accanto, e perche' e' rotto. Le due diagnosi che contano davvero sono quelle
che ci hanno morso: uno snapshot fermo da giorni (il prefetcher legge lo
snapshot, non il WAL, e taceva) e un hook muto (fail-open senza un "sono
vivo?" e' indistinguibile dal funzionamento).

CONTRATTO:
  * tre verdetti soli: `ok`, `attenzione`, `guasto`. Nessun "forse" [I6];
  * ogni soglia e' un numero dichiarato qui, non un gusto;
  * READ-ONLY: il dottore non scrive, non salva, non compatta. Chi cura e'
    chi legge, con un comando a portata di mano nel dettaglio;
  * se un altro processo possiede il db (il caso normale di un connettore),
    i controlli sul VIVO si saltano e si DICHIARA: non e' un guasto, e un
    dottore che grida al lupo per il caso normale e' peggio di uno muto;
  * exit != 0 se c'e' almeno un guasto, cosi' la CI puo' usarlo come gate.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .binario import VERSIONE
from .cliente import Cliente, ErroreTool

MAGIA = b"PDB1"
DIM_HEADER = 12

# le soglie, dichiarate (e un numero senza unita' non e' una soglia)
SNAPSHOT_VECCHIO_S = 3600       # WAL piu' recente dello snapshot di oltre 1h
HOOK_MUTO_S = 24 * 3600         # nessuna predizione parcheggiata da 24h
SPAZZATURA_MAX = 0.50           # oltre meta' dell'arena e' spazzatura
LOAD_FACTOR_MAX_X10 = 9         # l'indice dichiara il carico x10
VIVE_MAX = 60000                # i 65536 slot: oltre, si compatta o si svuota

OK, ATTENZIONE, GUASTO = "ok", "attenzione", "guasto"


def _eta(secondi: float) -> str:
    """Un'eta' in una forma che si legge, senza zeri inutili."""
    if secondi < 90:
        return f"{secondi:.0f} s"
    if secondi < 90 * 60:
        return f"{secondi / 60:.0f} min"
    if secondi < 48 * 3600:
        return f"{secondi / 3600:.1f} h"
    return f"{secondi / 86400:.1f} giorni"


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
    """I controlli che si fanno sui FILE: valgono anche su un db posseduto."""
    esiti: list[tuple[str, str, str]] = []

    if not db.exists():
        esiti.append((ATTENZIONE, "file del db",
                      f"{db} non esiste: il primo avvio lo crea"))
        return esiti

    dimensione = _dimensione(db) or 0
    try:
        with db.open("rb") as f:
            intestazione = f.read(DIM_HEADER)
    except OSError as e:
        esiti.append((GUASTO, "file del db", f"non si legge: {e}"))
        return esiti

    if intestazione[:4] != MAGIA:
        esiti.append((GUASTO, "file del db",
                      "l'intestazione non e' PDB1: o non e' un db ddbb, o "
                      "e' troncato. Non lo tocco"))
        return esiti
    if dimensione < DIM_HEADER:
        esiti.append((GUASTO, "file del db",
                      f"{dimensione} byte: meno dell'intestazione"))
        return esiti

    dichiarate = int.from_bytes(intestazione[8:12], "little")
    esiti.append((OK, "file del db",
                  f"{dimensione} byte, PDB1, {dichiarate} voci dichiarate"))

    # (il guasto che ci ha morso) snapshot vuoto + WAL pieno
    wal = db.with_name(db.name + ".wal")
    wal_dimensione = _dimensione(wal) or 0
    if dichiarate == 0 and wal_dimensione > 0:
        esiti.append((GUASTO, "snapshot vuoto",
                      f"0 voci su disco ma {wal_dimensione} byte di WAL: le "
                      "chiavi vivono solo nel log, e chi legge lo snapshot "
                      "(il prefetcher) non le vede. Rimedio: `salva`"))
    return esiti


def _controlla_freschezza(db: Path, adesso: float) -> list[tuple[str, str, str]]:
    """Snapshot, WAL e staging: chi e' vecchio, e di quanto."""
    esiti: list[tuple[str, str, str]] = []
    wal = db.with_name(db.name + ".wal")
    m_snap, m_wal = _mtime(db), _mtime(wal)
    wal_dimensione = _dimensione(wal) or 0

    if m_snap is not None and m_wal is not None and wal_dimensione > 0:
        distacco = max(0.0, m_wal - m_snap)
        if distacco > SNAPSHOT_VECCHIO_S:
            esiti.append((ATTENZIONE, "snapshot fermo",
                          f"il WAL e' piu' recente di {_eta(distacco)} "
                          f"({wal_dimensione} byte da inchiostrare): un crash "
                          "non perde niente, ma chi legge lo snapshot resta "
                          "indietro. Rimedio: `salva`"))
        else:
            esiti.append((OK, "snapshot", f"aggiornato ({_eta(distacco)} dal "
                                          "WAL)"))

    staging = db.with_name(db.name + ".prefetch")
    m_staging = _mtime(staging)
    if m_staging is None:
        esiti.append((ATTENZIONE, "prefetch", "nessuna predizione mai "
                                              "parcheggiata: se l'hook e' "
                                              "configurato, e' muto"))
    else:
        eta = adesso - m_staging
        if eta > HOOK_MUTO_S:
            esiti.append((ATTENZIONE, "prefetch",
                          f"ultima predizione {_eta(eta)} fa (soglia "
                          f"{_eta(HOOK_MUTO_S)}): l'hook potrebbe essere "
                          "morto — un fail-open muto non si annuncia da solo"))
        else:
            esiti.append((OK, "prefetch",
                          f"ultima predizione {_eta(eta)} fa"))

    lucchetto = db.with_name(db.name + ".lock")
    if lucchetto.exists():
        eta = adesso - (_mtime(lucchetto) or adesso)
        esiti.append((OK, "lucchetto",
                      f"presente, toccato {_eta(eta)} fa: un padrone c'e' "
                      "(e il lucchetto cade con lui)"))
    else:
        esiti.append((OK, "lucchetto", "assente: nessun padrone"))
    return esiti


def _controlla_vivo(c: Cliente) -> list[tuple[str, str, str]]:
    """I controlli che vogliono il db APERTO: arena, coerenza, prefetch."""
    esiti: list[tuple[str, str, str]] = []

    versione = getattr(c, "versione", "?")
    esiti.append((OK if versione == VERSIONE else ATTENZIONE, "versione",
                  f"server {versione}, client {VERSIONE}"
                  + ("" if versione == VERSIONE
                     else ": due versioni diverse sullo stesso filo")))

    try:
        catalogo = c.catalogo()
    except ErroreTool as e:
        esiti.append((GUASTO, "catalogo", str(e)))
        catalogo = []
    esiti.append((OK if catalogo else GUASTO, "catalogo",
                  f"{len(catalogo)} verbi elencati in questo modo"))

    # i verbi di SERVIZIO non sono in tools/list per contratto [M18], quindi
    # il catalogo non dice se ci sono: si PROVA, con una lettura innocua.
    # Era il difetto della prima versione del dottore: gridava "il server e'
    # vecchio" contro un server nuovo, perche' cercava in tools/list dei verbi
    # che per contratto non ci sono.
    try:
        carta = c.tool("come_vive", chiave="doctor/sonda")
        ha_carta = isinstance(carta, dict) and "stato" in carta
    except ErroreTool as e:
        ha_carta = False
        esiti.append((ATTENZIONE, "verbi di servizio",
                      f"`come_vive` non risponde ({e}): il server e' piu' "
                      "vecchio del client. Rimedio: ricompila "
                      "`make mcp_server`"))
    if ha_carta:
        esiti.append((OK, "verbi di servizio",
                      "`come_vive` risponde (e' di servizio: non elencato, "
                      "e servito lo stesso)"))

    try:
        m = c.tool("metriche")
    except ErroreTool as e:
        esiti.append((ATTENZIONE, "metriche", str(e)))
        return esiti

    vive = m.get("vive") or {}
    if vive.get("coerente") is False:
        esiti.append((GUASTO, "coerenza [I7]",
                      f"contate {vive.get('contate')} contro dichiarate "
                      f"{vive.get('dichiarate')}: il contratto e' rotto, non "
                      "fidarti dei dati"))
    else:
        esiti.append((OK, "coerenza [I7]",
                      f"{vive.get('contate', '?')} vive, contate e dichiarate"))
    if m.get("guasto"):
        esiti.append((GUASTO, "derivati",
                      "guasto dichiarato: i derivati sono stantii"))

    arena = m.get("arena") or {}
    usato = arena.get("usato") or 0
    spazzatura = arena.get("spazzatura") or 0
    if usato:
        quota = spazzatura / usato
        if quota > SPAZZATURA_MAX:
            esiti.append((ATTENZIONE, "arena",
                          f"{quota:.0%} dell'arena e' spazzatura (soglia "
                          f"{SPAZZATURA_MAX:.0%}): `salva` la compatta"))
        else:
            esiti.append((OK, "arena",
                          f"{usato} byte usati, {quota:.0%} di spazzatura"))

    slot = m.get("slot") or {}
    carico = slot.get("load_factor_x10") or 0
    if carico >= LOAD_FACTOR_MAX_X10:
        esiti.append((ATTENZIONE, "indice",
                      f"carico {carico / 10:.0f}% (soglia "
                      f"{LOAD_FACTOR_MAX_X10 / 10:.0f}%): le sonde crescono"))
    else:
        esiti.append((OK, "indice", f"carico {carico / 10:.0f}%"))

    if (vive.get("contate") or 0) >= VIVE_MAX:
        esiti.append((ATTENZIONE, "chiavi",
                      f"{vive.get('contate')} vive su 65 536: e' una memoria "
                      "di lavoro, non un magazzino"))

    try:
        p = c.tool("prefetch_stat")
    except ErroreTool as e:
        esiti.append((ATTENZIONE, "prefetcher", str(e)))
        return esiti
    if not p.get("parcheggiate"):
        esiti.append((ATTENZIONE, "prefetcher",
                      "nessuna predizione parcheggiata: la speculazione non "
                      "sta girando (o l'hook e' muto)"))
    elif (p.get("bilancio") or 0) < 0:
        esiti.append((ATTENZIONE, "prefetcher",
                      f"bilancio {p.get('bilancio')} byte: la speculazione "
                      f"costa piu' di quanto risparmia (hit_rate "
                      f"{p.get('hit_rate', 0):.2f}). Il dato e' onesto anche "
                      "quando smentisce: si spegne o si migliora la predizione"))
    else:
        esiti.append((OK, "prefetcher",
                      f"hit_rate {p.get('hit_rate', 0):.2f}, bilancio "
                      f"{p.get('bilancio')} byte"))
    return esiti


def diagnosi(db: str | None, modo: str | None = None,
             adesso: float | None = None) -> list[tuple[str, str, str]]:
    """Tutti i controlli, in ordine: prima i file, poi il db vivo."""
    adesso = adesso if adesso is not None else time.time()
    percorso = Path(db) if db else None
    esiti: list[tuple[str, str, str]] = []

    if percorso is None:
        esiti.append((ATTENZIONE, "db",
                      "nessun --db: un db in memoria non ha filesystem da "
                      "guardare"))
    else:
        esiti.extend(_controlla_disco(percorso))
        esiti.extend(_controlla_freschezza(percorso, adesso))
        if not percorso.exists():
            return esiti

    # se i file dicono GIA' che qualcosa e' rotto, non si apre niente: un
    # server che nasce su un db illeggibile muore, e il suo errore
    # sembrerebbe un guasto del server invece che del file
    illeggibile = any(livello == GUASTO and titolo == "file del db"
                      for livello, titolo, _ in esiti)
    if illeggibile:
        esiti.append((ATTENZIONE, "server",
                      "non apro un db che non si legge: prima si guarda il "
                      "file, poi il motore"))
        return esiti

    try:
        with Cliente(db=db, modo=modo) as c:
            esiti.extend(_controlla_vivo(c))
    except ErroreTool as e:
        esiti.append((GUASTO, "server", str(e)))
    except RuntimeError as e:
        testo = str(e)
        # il caso NORMALE di un connettore: un altro processo possiede il db.
        # Distinto dal server che non parte per altri motivi, che e' guasto.
        if "posseduto" in testo:
            esiti.append((OK, "server",
                          "db posseduto da un altro processo (normale): i "
                          "controlli sul vivo si saltano, e il lucchetto "
                          "cade con lui"))
        else:
            esiti.append((GUASTO, "server", testo[:300]))
    return esiti


def render(esiti: list[tuple[str, str, str]], db: str | None) -> str:
    righe = [f"ddbb doctor - {db or 'db in memoria'}"]
    for livello, titolo, dettaglio in esiti:
        righe.append(f"  [{livello:<10}] {titolo:<16} {dettaglio}")
    guasti = sum(1 for e in esiti if e[0] == GUASTO)
    attenzioni = sum(1 for e in esiti if e[0] == ATTENZIONE)
    righe.append("")
    if guasti:
        righe.append(f"{guasti} guasto{'i' if guasti > 1 else ''}, "
                     f"{attenzioni} attenzion{'i' if attenzioni != 1 else 'e'}"
                     ": non e' tutto bene, e i guasti sono guasti")
    elif attenzioni:
        righe.append(f"nessun guasto, {attenzioni} attenzioni: si guarda")
    else:
        righe.append("tutto in ordine: nessun guasto, nessuna attenzione")
    return "\n".join(righe)
