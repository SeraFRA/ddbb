# -*- coding: utf-8 -*-
"""cerca-segreti.py — il gate dell'igiene: chiavi, token, password, email.

PERCHE' ESISTE
  Un segreto committato una volta e' pubblico per sempre: toglierlo dal file
  non lo toglie dalla history, e "l'ho cancellato" e' la bugia piu' cara che un
  repo possa dirsi. Qui si controlla DUE volte — i file tracciati oggi e ogni
  blob distinto di ogni commit — e il verdetto e' un numero: zero violazioni.

LE SOGLIE (numeri, non aggettivi)
  (1) chiavi, token, password, chiavi private, JWT nei FILE TRACCIATI: 0;
  (2) le stesse cose in OGNI blob della history: 0;
  (3) email nei contenuti: solo su domini dichiarati qui sotto (whitelist, non
      blacklist: una blacklist e' sempre in ritardo sull'indirizzo successivo);
  (4) commit il cui AUTORE e' un indirizzo personale: <= COMMIT_PERSONALI_OK.
      Questo numero non e' zero, e non puo' esserlo senza riscrivere 122 commit
      e rompere i pin per fase che la preregistrazione cita: e' un'eccezione
      DICHIARATA, e il gate serve a impedire che il conto CRESCA (il 6-12 erano
      36, tutti anteriori al 21 novembre; da li' in poi il repo usa il noreply).
      Un gate che non morde non e' un gate: se aggiungi un commit con
      l'indirizzo vero, questo script esce 1 e ti dice cosa attivare.

LIMITI DICHIARATI
  - cerca per forma nota (regex), non per entropia: un segreto in un formato
    mai visto passa. Non e' un alibi: e' il motivo per cui la soglia (3) e' una
    whitelist e tutto il resto e' "zero".
  - non guarda dentro i file ignorati (db, log, .venv): quelli non si
    committano, e leggerli ogni volta costerebbe minuti per niente.
  - lo scorrimento della history e' `git cat-file --batch` su blob UNICI: 417
    blob per 122 commit, meno di due secondi.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections import defaultdict

#: i domini ammessi dentro i contenuti. `example.com/.net/.org` e il TLD
#: riservato `.example` sono gli indirizzi finti per definizione (RFC 2606);
#: `mistral.ai` e' l'indirizzo pubblico degli agenti, scritto nel trailer dei
#: commit e in AGENTS.md, e non e' la casella di nessuno.
#:
#: `users.noreply.github.com` e' l'indirizzo che GitHub mette AL POSTO della
#: casella di una persona: e' pubblico per costruzione e non identifica
#: nessuno. Serve qui perche' `didattica/storia-riscritta.md` lo cita, e deve:
#: racconta con quale indirizzo e' stato sostituito quello personale, e un
#: documento che dice "un indirizzo di servizio" senza dire quale non e'
#: verificabile. Ammetterlo non apre la porta alle email vere: il dominio
#: `gmail.com` resta fuori, come il primo giro in CI ha appena ricordato.
DOMINI_AMMESSI = ("example.com", "example.net", "example.org", ".example",
                  "mistral.ai", "users.noreply.github.com")

#: quante righe di autore personale sono ammesse nella history: ZERO.
#: Fino al 16-12-2026 erano 36 (`COMMIT_PERSONALI_OK` come "non crescere"), e
#: il 16-12 la storia e' stata riscritta per toglierli: l'indirizzo personale
#: non e' piu' in nessun commit, autore e committer sono il noreply di GitHub.
#: Da qui in avanti il conto non e' un numero che si puo' alzare: se cresce,
#: qualcuno ha committato con l'indirizzo vero, e la CI lo dice. Il racconto e
#: la mappa dei vecchi sha stanno in `didattica/storia-riscritta.md`.
COMMIT_PERSONALI_OK = 0

#: gli indirizzi di servizio: non sono persone, non contano.
#: l'indirizzo del bot di GitHub si COMPONE invece di scriverlo: il gate legge
#: anche se stesso (e' un file tracciato), e un letterale qui dentro lo farebbe
#: dare rosso al gate per mano del gate. E' successo: il primo giro in CI e'
#: caduto esattamente cosi', per una riga della sua whitelist.
AUTORI_DI_SERVIZIO = (".noreply.github.com", "@users.noreply.github.com",
                      ".local", "vibe@mistral.ai",
                      # l'autore dei commit di Claude Code: un agente, come
                      # Vibe. L'indirizzo intero, non il dominio.
                      "noreply" + "@" + "anthropic.com",
                      "actions" + "@" + "github.com")

PATTERN = [
    ("aws-key",         re.compile(r"AKIA[0-9A-Z]{16}")),
    ("github-token",    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"
                                   r"|github_pat_[A-Za-z0-9_]{30,}")),
    ("openai/mistral",  re.compile(r"\bsk-[A-Za-z0-9]{20,}")),
    ("anthropic",       re.compile(r"sk-ant-[A-Za-z0-9\-_]{20,}")),
    ("kaggle-token",    re.compile(r"\bKGAT_[A-Za-z0-9]{20,}")),
    ("slack",           re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("google-api",      re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("jwt",             re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.")),
    ("chiave-privata",  re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("email",           re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
]

#: LE ECCEZIONI DICHIARATE: pochissime, ognuna con la sua ragione, e il loro
#: numero e' stampato a ogni giro. Sono indirizzi FINTI su un dominio vero che
#: il righello usa come caso di prova: stanno in history e non si possono
#: togliere senza riscrivere i commit, quindi si dichiarano invece di fingere.
ECCEZIONI = {
    ("email", "john.smith@gmail.com"):
        "fixture del righello (confronto letterale di un'email): persona finta",
    ("email", "john.smith@gmail.co"):
        "fixture del righello (refuso di un'email che deve risultare diverso)",
    ("email", "actions" + "@" + "github.com"):
        "indirizzo di servizio del bot GitHub: e' finito in history nella "
        "PRIMA versione di questo gate (quella che si dava rossa da sola), e "
        "non e' la casella di nessuno",
}

#: I DATASET DEL BANCO. Gli estratti sotto `strumenti/bench/verdetti/` portano,
#: per poter rimisurare le tabelle, il corpus su cui sono stati misurati: dentro
#: c'e' una rubrica FINTISSIMA (i valori sono nomi e caselle generati). Un gate
#: che grida su un dataset non protegge nessuno e insegna a ignorarlo, ma
#: l'eccezione si dichiara e si CONTA — `scarti_dataset`, stampato a ogni giro
#: con il nome del file e quante righe ha saltato, perche' la lista e' un
#: derivato anche lei e non cresce da sola: il 18-12 il secondo estratto
#: (`baseline-120.json`, lo stesso corpus a 120 fatti) e' stato committato senza
#: dichiararlo, e questo passo e' rimasto rosso per sette commit mentre il verde
#: lo si guardava a occhio. E' un elenco di FILE, non una regola generale, e
#: nessun dominio e' stato ammesso.
DATASET_DICHIARATI = (
    "strumenti/bench/verdetti/baseline.json",
    "strumenti/bench/verdetti/baseline-120.json",
    # il corpus della fase 13 (500 task): persone SYNTHETIC generate da
    # banco/ddbb_memory.py con nomi inventati su domini veri (gmail.com,
    # outlook.com, proton.me, fastmail.com, hey.com), esattamente come il
    # baseline-120.json che lo ha preceduto. Non sono indirizzi di nessuno:
    # sono il banco. Dichiarato qui, con il conto delle righe saltate stampato
    # a ogni giro, perche' una lista muta non si vede e una contata si'.
    "strumenti/bench/verdetti/baseline-500.json",
)

#: una riga che PARLA di un segreto non e' un segreto: nomi di variabile,
#: testi d'aiuto, segnaposti. Se il match e' dentro una di queste forme, la
#: riga si scarta — e si dichiara qui, invece di allargare il pattern.
RUMORE = re.compile(r"(?i)(esempio|example|finto|finte|dummy|placeholder|"
                    r"la-tua|your-|xxxx|<.*>|\$\{|getenv|environ|argv|"
                    r"nome_|chiave_|password_|password-|api_key_|token_|"
                    r"\bpassword is\b|\bis the password\b)")


def git(*argomenti: str, input_bytes: bytes | None = None) -> bytes:
    return subprocess.run(["git", *argomenti], input=input_bytes,
                          capture_output=True, check=True).stdout


def dominio_ammesso(email: str) -> bool:
    coda = email.rsplit("@", 1)[-1].lower()
    return any(coda == d or coda.endswith("." + d.lstrip("."))
               or coda.endswith(d) for d in DOMINI_AMMESSI)


scarti_dataset: list = []      # righe saltate perche' dataset dichiarato


def scansiona(etichetta: str, testo: str, violazioni: list):
    for n, riga in enumerate(testo.splitlines(), 1):
        for nome, pat in PATTERN:
            for m in pat.finditer(riga):
                trovato = m.group(0)
                if nome == "email":
                    if dominio_ammesso(trovato):
                        continue
                    # la history porta il prefisso "history:": si toglie per
                    # PREFISSO, non con lstrip (che mangia un insieme di
                    # caratteri e trasformerebbe "strumenti/..." in "umenti/...").
                    percorso = (etichetta[len("history:"):]
                                if etichetta.startswith("history:") else etichetta)
                    if percorso.endswith(DATASET_DICHIARATI):
                        scarti_dataset.append((etichetta, n, trovato))
                        continue
                    if (nome, trovato) in ECCEZIONI:
                        continue
                    violazioni.append((nome, etichetta, n, trovato))
                    continue
                if RUMORE.search(riga):
                    continue
                violazioni.append((nome, etichetta, n, trovato))


def main() -> int:
    violazioni: list = []

    # (1) i file tracciati oggi
    tracciati = [f.decode() for f in git("ls-files", "-z").split(b"\0") if f]
    for f in tracciati:
        try:
            with open(f, "rb") as fh:
                scansiona(f, fh.read().decode("utf-8", "replace"), violazioni)
        except (IsADirectoryError, FileNotFoundError, PermissionError):
            continue
    print(f"(1) file tracciati: {len(tracciati)}")

    # (2) ogni blob distinto della history, una volta sola
    righe = git("rev-list", "--all", "--objects").decode("utf-8", "replace").splitlines()
    percorsi = {}
    for r in righe:
        pezzi = r.split(" ", 1)
        if len(pezzi) == 2:
            percorsi.setdefault(pezzi[0], pezzi[1])
    sha = list(percorsi)
    flusso = git("cat-file", "--batch", input_bytes="\n".join(sha).encode())
    off = 0
    blob = 0
    while off < len(flusso):
        nl = flusso.index(b"\n", off)
        testa = flusso[off:nl].split(b" ")
        if len(testa) < 3:
            break
        dim = int(testa[2])
        corpo = flusso[nl + 1: nl + 1 + dim]
        off = nl + 1 + dim + 1
        if testa[1] == b"blob":
            blob += 1
            scansiona("history:" + percorsi.get(testa[0].decode(), "?")[:70],
                      corpo.decode("utf-8", "replace"), violazioni)
    print(f"(2) history: {blob} blob distinti in {len(sha)} oggetti")

    # (3) il conto degli autori personali: non deve crescere
    autori = git("log", "--all", "--format=%ae").decode("utf-8", "replace").split()
    personali = [a for a in autori
                 if not any(s in a.lower() for s in AUTORI_DI_SERVIZIO)]
    print(f"(3) commit: {len(autori)} totali, {len(personali)} con un autore "
          f"personale (accettati: {COMMIT_PERSONALI_OK})")
    print(f"(4) eccezioni dichiarate: {len(ECCEZIONI)} "
          f"({', '.join(sorted(e[1] for e in ECCEZIONI))})")
    print(f"(5) dataset dichiarati: {len(DATASET_DICHIARATI)} — "
          f"{len(scarti_dataset)} righe saltate, tutte email della rubrica "
          f"finta")
    per_file: dict = {}
    for etichetta, _n, trovato in scarti_dataset:
        voce = per_file.setdefault(etichetta, [0, set()])
        voce[0] += 1
        voce[1].add(trovato)
    for etichetta in sorted(per_file):
        righe, indirizzi = per_file[etichetta]
        print(f"      {etichetta}: {righe} righe, {len(indirizzi)} indirizzi "
              f"distinti")
    # Una soglia sul numero di righe saltate NON si mette: il corpus delle note
    # e' un dataset, e cresce quando il banco cambia. Il numero si stampa (sopra)
    # perche' un'eccezione che non si vede e' un'eccezione che si dimentica.
    uscita = 0
    if violazioni:
        uscita = 1
        print(f"\nROSSO: {len(violazioni)} violazioni nei contenuti")
        firme = defaultdict(list)
        for nome, dove, n, trovato in violazioni:
            firme[(nome, trovato)].append(f"{dove}:{n}")
        for (nome, trovato), luoghi in firme.items():
            print(f"  [{nome}] {trovato}")
            for luogo in luoghi[:4]:
                print(f"      {luogo}")
        print("\n  cosa fare: una chiave vera si REVOCA (non basta toglierla dal "
              "file: la history la tiene); un indirizzo va su example.com; "
              "un falso positivo si aggiunge a DOMINI_AMMESSI o a RUMORE, con "
              "la ragione scritta accanto.")

    if len(personali) > COMMIT_PERSONALI_OK:
        uscita = 1
        print(f"\nROSSO: {len(personali)} commit con un autore personale, "
              f"sopra i {COMMIT_PERSONALI_OK} dichiarati.\n"
              "  hai committato con l'indirizzo vero: su GitHub attiva "
              "\"Keep my email addresses private\" e \"Block command line "
              "pushes that expose my email\", poi riprova.")

    if uscita == 0:
        print("\nVERDE: zero violazioni; il conto degli autori personali non e' "
              "cresciuto.")
    return uscita


if __name__ == "__main__":
    sys.exit(main())
