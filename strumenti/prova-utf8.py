# -*- coding: utf-8 -*-
"""prova-utf8.py — le chiavi con byte alti sono raggiungibili davvero?

Perche' esiste. Un audit esterno ha dichiarato un bug preciso: in
`cerca_classifica` e in `prefetch_predici` il limite superiore dell'intervallo
sarebbe scritto `"ÿÿÿÿ"` con lunghezza 4, cioe' i 4 byte UTF-8 `C3 BF C3 BF`,
e qualunque chiave il cui PRIMO byte supera `0xC3` resterebbe invisibile a
`search`, alla risoluzione di `open` e a `prefill`. Letto il codice, il
letterale non c'e': tutti i siti usano `"\\xff\\xff\\xff\\xff"` con 4. Ma
"letto il codice e non c'e'" non e' una prova, e' un'occhiata: questo file e'
la prova. Nessun gate del repo apriva un db con chiavi non ASCII, quindi il
modo in cui il bug sarebbe morto e' lo stesso in cui sarebbe sopravvissuto:
in silenzio.

Cosa PROMETTE (ogni riga e' una soglia numerata; il processo esce != 0 se una
sola salta, e se un verbo non sa rispondere lo dice invece di indovinare):

  (1) LA TABELLA. Cinque chiavi, ognuna con il suo PRIMO byte stampato; almeno
      SOGLIA_ALTE = 3 devono avere il primo byte > 0xC3 (0xCE `Ω`, 0xE4
      U+4E2D, 0xF0 U+1F701, piu' 0xC3 `à` come confine esatto). Se la tabella
      non ha le chiavi che l'accusa nomina, il gate sta provando un'altra cosa.

  (2) get ESATTO su tutte e cinque: 5/5. E' il cammino che non tocca nessun
      intervallo: se questo e' rosso, il male e' nel motore, non nel limite.

  (3) search CON LA CHIAVE COME QUERY: 5/5. Passa da `cerca_classifica`, cioe'
      dal doppio `motore_intervallo` che l'accusa nomina.

  (4) search CON UNA PAROLA ASCII CHE VIVE DENTRO LA CHIAVE ALTA (la coda,
      es. `nota-uno` dentro `Ω/nota-uno`): 5/5. E' la prova piu' affilata: la
      query e' ASCII puro e la chiave che deve uscire ha il primo byte alto,
      quindi un limite superiore troncato la taglierebbe fuori senza dire
      niente. Con il limite a `C3 BF C3 BF` questa riga e' rossa su U+4E2D e
      U+1F701.

  (5) range(from=chiave, to=chiave): 5/5. E' l'ordinamento per `memcmp` sulla
      chiave vera, senza indice di mezzo.

  (6) il profilo small: `open` sulla chiave esatta deve tornare la stessa
      chiave: 5/5. E' il verbo con cui il client parla ai modelli piccoli.

  (7) prefill, UN DB PER CHIAVE: 5/5. Qui il gate e' stato scritto DOPO aver
      misurato che con cinque voci nello stesso db due chiavi alte restavano
      fuori: non erano invisibili, erano sotto la soglia di confidenza [P12]
      perche' tre voci si contendevano la parola `nota`. Il rosso vero e'
      indistinguibile da un rosso di soglia se non si isola la variabile:
      una voce sola, la traccia e' la coda della chiave, la chiave deve
      uscire — e con `confidenza 1.0`, perche' e' l'unica candidata.

  (8) IL CONTROLLO NEGATIVO. Una query inventata e mai scritta non deve far
      uscire NESSUNA delle cinque chiavi (soglia 0/5). Un gate che trova
      tutto quando cerca qualcosa e' verde per il motivo sbagliato.

  (1b) LA SENSIBILITA'. Quante chiavi stanno FUORI dal limite troncato
      dell'accusa (i quattro byte `C3 BF C3 BF`, confronto `memcmp`): soglia
      2. Se sono zero, il gate e' verde per il motivo sbagliato — starebbe
      provando chiavi che qualunque limite lascerebbe passare.

Il gate e' stato VISTO ROSSO, non solo verde. Il 17-12-2026 il letterale
dell'accusa e' stato iniettato in una copia dei sorgenti (`mcp_server.c` e
`prefetch.c`, fuori dall'albero), ricompilata con `-Werror`: `search` e'
scesa a 2/5, `prefill` a 2/5, e le tre chiavi sparite sono esattamente quelle
col primo byte oltre `0xC3` (`Ω`, U+4E2D, U+1F701) — la prova che il bug, se
tornasse, non passerebbe in silenzio. `range` e `open` sono restati 5/5 anche
sul mutante: il limite troncato morde la scansione, non l'ordine.

Non prova: che il motore accetti chiavi non UTF-8 (`\\xff` grezzo). Il filo e'
JSON, e una stringa JSON non UTF-8 non esiste: il caso non e' raggiungibile da
fuori, e fingere di provarlo sarebbe teatro.

Variabili d'ambiente: DDBB_BIN (usa un server gia' compilato: in CI non si
compila due volte), CC (compilatore di riserva; default `cc`, su Windows `gcc`).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Le cinque chiavi: le prime quattro hanno il primo byte >= 0xC3, cioe' stanno
# esattamente dove l'accusa dice che il limite taglia. `zz/ultima` e' il
# controllo ASCII: se anche lui e' rosso, il guasto e' un altro.
CHIAVI = ["\u03a9/nota-uno",          # CE  A9  -> primo byte 0xCE > 0xC3
          "\u00e0/conto",             # C3  A0  -> primo byte 0xC3 (confine)
          "\u4e2d\u6587/nota",        # E4 B8 AD -> primo byte 0xE4
          "\U0001f701/nota-alta",     # F0 9F 9C 81 -> primo byte 0xF0
          "zz/ultima"]                # 7A 7A  -> ASCII, il controllo

SOGLIA_CHIAVI = 5       # (2)(3)(4)(5)(6)(7): tutte, nessuna esclusa
SOGLIA_ALTE = 3         # (1): chiavi con primo byte > 0xC3
SOGLIA_TAGLIATE = 2     # (1b): chiavi che il limite troncato taglierebbe
SOGLIA_NEGATIVO = 0     # (8): la query inventata non trova niente


# --------------------------------------------------------------- il server
def compila(destinazione: str):
    """Compila il server come lo vuole la casa: -Werror, C11, zero dipendenze."""
    sorgenti = ("mcp_stdio.c", "mcp_server.c", "custode.c", "ricerca.c", "catalogo.c", "json.c", "motore.c",
                "prefetch.c", "wal.c")
    cc = os.environ.get("CC") or ("gcc" if os.name == "nt" else "cc")
    comando = [cc, "-Wall", "-Wextra", "-Wpedantic", "-Werror", "-std=c11",
               "-O2", "-I" + RADICE, "-o", destinazione]
    if os.name != "nt":
        comando.append("-D_POSIX_C_SOURCE=200809L")
    comando += [os.path.join(RADICE, s) for s in sorgenti]
    comando.append("-lm")
    return subprocess.run(comando, capture_output=True, text=True)


def avvia(binario: str, db: str, modo: str):
    """Un server, una pipe. Un ritentativo: su Windows il Device Guard puo'
    bloccare un exe appena nato (exit 126), e il ritardo lo lascia passare."""
    ambiente = dict(os.environ)
    ambiente["MOTORE_MCP_MODO"] = modo
    for tentativo in range(2):
        try:
            return subprocess.Popen(
                [binario, db], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                bufsize=1, env=ambiente)
        except OSError:
            if tentativo:
                raise
            time.sleep(3)
    raise AssertionError("irraggiungibile")


class Sessione:
    """Il filo come lo parla il client: una riga, un oggetto, un id."""

    def __init__(self, processo):
        self.proc = processo
        self.id = 0

    def chiama(self, nome: str, argomenti=None):
        self.id += 1
        richiesta = {"jsonrpc": "2.0", "id": self.id, "method": "tools/call",
                     "params": {"name": nome, "arguments": argomenti or {}}}
        self.proc.stdin.write(json.dumps(richiesta, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        riga = self.proc.stdout.readline()
        if not riga:
            return {}
        risposta = json.loads(riga)
        contenuto = (risposta.get("result") or {}).get("content") or [{}]
        try:
            return json.loads(contenuto[0].get("text", "{}"))
        except ValueError:
            return {}

    def chiudi(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def voci(risposta):
    """search risponde un array (modi pieni) o un oggetto con `matches`."""
    if isinstance(risposta, list):
        return risposta
    return risposta.get("matches") or []


def chiavi_di(risposta):
    return [v.get("key") for v in risposta if isinstance(v, dict)]


# ------------------------------------------------------------------ la prova
def main() -> int:
    print("prova-utf8: cinque chiavi, quattro con il primo byte alto")
    rossi = 0

    # (1) la tabella: il gate guarda la cosa che dichiara di guardare
    alte = sum(1 for c in CHIAVI if ord(c[0]) > 0xC3)
    for chiave in CHIAVI:
        grezza = chiave.encode("utf-8")
        print(f"  [ ] {chiave!r:24s} primo byte 0x{grezza[0]:02X}  "
              f"{len(grezza)} byte")
    if len(CHIAVI) != SOGLIA_CHIAVI or alte < SOGLIA_ALTE:
        rossi += 1
        print(f"  [X] tabella: {len(CHIAVI)} chiavi, {alte} con primo byte "
              f"> 0xC3 (soglie {SOGLIA_CHIAVI} e {SOGLIA_ALTE})")
    else:
        print(f"  [ok] tabella: {len(CHIAVI)} chiavi, {alte} con primo byte "
              f"> 0xC3 (soglia {SOGLIA_ALTE})")

    # (1b) LA SENSIBILITA': quante chiavi starebbero FUORI dal limite troncato
    # dichiarato dall'accusa (i 4 byte C3 BF C3 BF, confronto memcmp). Se sono
    # zero, il gate e' verde per il motivo sbagliato: sta provando chiavi che
    # qualunque limite lascerebbe passare.
    troncato = b"\xc3\xbf\xc3\xbf"
    tagliate = [c for c in CHIAVI if c.encode("utf-8") > troncato]
    if len(tagliate) < SOGLIA_TAGLIATE:
        rossi += 1
        print(f"  [X] (1b) sensibilita': {len(tagliate)} chiavi oltre il "
              f"limite troncato (soglia {SOGLIA_TAGLIATE}): il gate non "
              f"proverebbe il bug che dichiara")
    else:
        print(f"  [ok] (1b) sensibilita': {len(tagliate)} chiavi oltre il "
              f"limite troncato C3 BF C3 BF (soglia {SOGLIA_TAGLIATE}) — "
              f"con quel limite sparirebbero")

    cartella = tempfile.mkdtemp(prefix="prova-utf8-")
    binario = os.environ.get("DDBB_BIN") or ""
    try:
        if binario and os.path.exists(binario):
            print(f"  [ok] server: uso DDBB_BIN={binario}")
        else:
            binario = os.path.join(cartella,
                                   "srv.exe" if os.name == "nt" else "srv")
            esito = compila(binario)
            if esito.returncode != 0:
                print("  [X] server: la compilazione e' fallita")
                for riga in (esito.stderr or esito.stdout).strip().splitlines()[-8:]:
                    print(f"      {riga}")
                print("ROSSO: senza server non si verifica niente")
                return 1
            print(f"  [ok] server: compilato in {cartella}")

        # (2)(3)(4)(5) una sessione deterministica, cinque voci
        db = os.path.join(cartella, "utf8-det.db")
        processo = avvia(binario, db, "deterministic")
        s = Sessione(processo)
        try:
            for chiave in CHIAVI:
                s.chiama("put", {"key": chiave, "value": "valore di " + chiave})

            esatti = sum(1 for c in CHIAVI
                         if s.chiama("get", {"key": c}).get("key") == c)
            if esatti == SOGLIA_CHIAVI:
                print(f"  [ok] (2) get esatto: {esatti}/{SOGLIA_CHIAVI}")
            else:
                rossi += 1
                print(f"  [X] (2) get esatto: {esatti}/{SOGLIA_CHIAVI}")

            trovati = 0
            for chiave in CHIAVI:
                if chiave in chiavi_di(voci(s.chiama(
                        "search", {"query": chiave, "k": 8}))):
                    trovati += 1
            if trovati == SOGLIA_CHIAVI:
                print(f"  [ok] (3) search con la chiave: {trovati}/"
                      f"{SOGLIA_CHIAVI}")
            else:
                rossi += 1
                print(f"  [X] (3) search con la chiave: {trovati}/"
                      f"{SOGLIA_CHIAVI}")

            coda = 0
            for chiave in CHIAVI:
                parola = chiave.split("/")[-1]
                if chiave in chiavi_di(voci(s.chiama(
                        "search", {"query": parola, "k": 8}))):
                    coda += 1
                else:
                    print(f"      (4) invisibile alla parola ASCII "
                          f"{parola!r}: {chiave!r}")
            if coda == SOGLIA_CHIAVI:
                print(f"  [ok] (4) search con una parola ASCII alta: {coda}/"
                      f"{SOGLIA_CHIAVI}")
            else:
                rossi += 1
                print(f"  [X] (4) search con una parola ASCII alta: {coda}/"
                      f"{SOGLIA_CHIAVI}")

            intervallo = 0
            for chiave in CHIAVI:
                risposta = s.chiama("range", {"from": chiave, "to": chiave,
                                              "k": 8})
                if chiave in chiavi_di(risposta.get("matches") or []):
                    intervallo += 1
                else:
                    print(f"      (5) fuori dall'intervallo: {chiave!r} -> "
                          f"{risposta!r:.120}")
            if intervallo == SOGLIA_CHIAVI:
                print(f"  [ok] (5) range sulla chiave: {intervallo}/"
                      f"{SOGLIA_CHIAVI}")
            else:
                rossi += 1
                print(f"  [X] (5) range sulla chiave: {intervallo}/"
                      f"{SOGLIA_CHIAVI}")

            # (8) il controllo negativo, sulla stessa sessione
            inventata = "nessuna/chiave-cosi-2f8b1"
            intrusi = [c for c in CHIAVI
                       if c in chiavi_di(voci(s.chiama(
                           "search", {"query": inventata, "k": 8})))]
            if len(intrusi) <= SOGLIA_NEGATIVO:
                print("  [ok] (8) controllo negativo: 0 chiavi per una "
                      "query inventata")
            else:
                rossi += 1
                print(f"  [X] (8) controllo negativo: {len(intrusi)} chiavi "
                      f"per una query inventata: {intrusi}")
        finally:
            s.chiudi()

        # (6) il profilo small: open
        db = os.path.join(cartella, "utf8-small.db")
        processo = avvia(binario, db, "small")
        s = Sessione(processo)
        try:
            for chiave in CHIAVI:
                s.chiama("remember", {"key": chiave,
                                      "value": "valore di " + chiave})
            aperti = sum(1 for c in CHIAVI
                         if s.chiama("open", {"key": c}).get("key") == c)
            if aperti == SOGLIA_CHIAVI:
                print(f"  [ok] (6) small: open {aperti}/{SOGLIA_CHIAVI}")
            else:
                rossi += 1
                print(f"  [X] (6) small: open {aperti}/{SOGLIA_CHIAVI}")
        finally:
            s.chiudi()

        # (7) prefill, una voce sola per db: la soglia del pacco non c'entra
        pacchi = 0
        for indice, chiave in enumerate(CHIAVI):
            db = os.path.join(cartella, f"utf8-prefill-{indice}.db")
            processo = avvia(binario, db, "deterministic")
            s = Sessione(processo)
            try:
                s.chiama("put", {"key": chiave,
                                 "value": "valore di " + chiave})
                pacco = s.chiama("prefill", {"trace": chiave.split("/")[-1],
                                             "byte_max": 0})
            finally:
                s.chiudi()
            uscita = [v for v in (pacco.get("entries") or [])
                      if v.get("key") == chiave]
            if uscita and uscita[0].get("confidence", 0) >= 1.0:
                pacchi += 1
            else:
                print(f"      (7) assente dal pacco: {chiave!r} -> "
                      f"{pacco.get('entries')!r:.120}")
        if pacchi == SOGLIA_CHIAVI:
            print(f"  [ok] (7) prefill da solo: {pacchi}/{SOGLIA_CHIAVI} "
                  f"(confidenza 1.0)")
        else:
            rossi += 1
            print(f"  [X] (7) prefill da solo: {pacchi}/{SOGLIA_CHIAVI}")
    finally:
        shutil.rmtree(cartella, ignore_errors=True)

    print()
    if rossi:
        print(f"ROSSO: {rossi} promesse rotte — una chiave con byte alti non "
              f"e' raggiungibile")
        return 1
    print("VERDE: cinque chiavi, quattro col primo byte alto, raggiungibili da "
          "sei verbi; il limite superiore dell'intervallo non le taglia")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
