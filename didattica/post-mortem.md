# Il registro dei post mortem

*La storia che fino a fine novembre 2026 viveva nei messaggi di commit.*
*I commit sono ora inglesi e compatti — messa in servizio, non quaderno.*
*Il quaderno resta qui: ogni bug, dove viveva, la lezione che ci ha lasciato.*
*I riferimenti `sha` puntano al commit che ha riparato o dichiarato il fatto.*

---

## L'era dei capitoli (didattica/)

**Il sentinel disuguagliato** — `0d0b446` (capitolo 3). Il confronto del
sentinel tombstone (0xFFFFFFFF) con `<=` era sempre vero e azzerava
l'indice a ogni raddoppio della tabella. Lo ha pescato l'autotest messo
in corsa fiducioso: la ricerca oltre i tombstone restituiva catene vuote.
Lezione: l'autotest è un cacciatore solo se la condizione che verifica
puo' realmente fallire.

**Il CRC invalidato dal mark-morto** — `25b2088` (capitolo 4). Marcare
un'entry come morta mutava il campo creazione coperto dal CRC:
l'entry cancellata risultava corrotta sul disco, e il load si fermava
prima del tempo. Fix alla radice: `db_salva` compatta prima di scrivere
— il file contiene solo vive e univoche, il load resta un replay senza
ambiguita'. Lezione: quando il derivato e' la verita' su disco, il
marking in-place avvelena la fotografia.

**Invariants-first, il giro invertito** — capitolo 9. Prima del
contratto scritto prima del codice, il ciclo era *code → bug → post
mortem* per tre capitoli di fila. Con il contratto a tavolino: 8 trappole
prese in disegno, 1 al primo run, e lo sfuggito ha detto ESATTAMENTE
quale asserzione mancava. Nello stesso capitolo, due lezioni gemelle
incise nei gate: **stampare non e' bloccare** (un test che stampa senza
far fallire il processo non e' un test) e **il confronto senza soglia
non e' un gate** ("0 == 0, verde!" contro 470/500).

---

## La CI come cacciatrice

**Il ramo mai compilato** — `f51259f`. Quattro capitoli usavano
`struct timespec` e `clock_gettime` senza includere `<time.h>`: su
MinGW compilavano perche' il ramo `_WIN32` tira dentro `windows.h`,
su Linux no. E con `-std=c11` stretto la glibc non dichiara nemmeno
`clock_gettime` senza `_POSIX_C_SOURCE`. Lezione: il codice che una
piattaforma non compila mai e' il codice che l'altra non perdona.

**pow e la libm** — `94b7a5d`. Il primo run della CI si e' fermato al
link: `pow` undefined. Su MinGW la libm e' piegata nel runtime e `-lm`
non serve; su Linux vive in libm. Locale tutto verde, CI rossa al link —
per questo il banco gira in CI, non in locale.

**La workflow muta** — `352c1d9`. Un due-punti non quotato dentro uno
`name:` e per YAML il valore diventava una mappatura: sintassi rotta,
NESSUN run partito, NESSUN log esistente. La sanzione di una workflow
invalida e' il silenzio, non il rosso. Regola incisa in AGENTS.md: ogni
workflow si valida col parser prima del push.

**L'ld muto di MinGW** — `2a07577`, `c63d08d`. Il collaudo ASan del
layer linkava senza `prefetch.c`; quello del prefetcher senza `wal.c` —
terza volta lo stesso tipo di buco. Su MinGW il `collect2` ingoia gli
undefined reference (stampa solo `ld returned 1`): la CI li ha gridati,
il locale li aveva sussurrati. Stessa famiglia: `off_t` vuole
`sys/types.h` (`0be9c78`), `rmdir` vuole `unistd.h` (`47eaa4b`).

**Il cliente che si sparava da solo** — `885b9f8`. Il passo CI
"lavagna vera" falliva, ma non per la lavagna: il cliente di bash
catturava la risposta con `R=$(...; timeout 3 cat <&3)`, il timeout
ammazzava il cat a lavoro finito, la subshell usciva 124 — e GitHub
Actions gira gli step con `bash -e`: lo step moriva con la risposta
gia' in mano. Sotto `set -e` una command substitution in assegnamento
E' una sentinella: la morte di vecchiaia del cliente va assolta
esplicitamente (`|| true`), la sentinella vera resta il gate.

**Il calendario sotto sanitizer** — `54d92eb`, `9e70f9d`. Le soglie del
[MISURA] giravano rosse sotto ASan senza che il codice fosse cambiato:
sigma misurata da 2246 a 15220 µs sullo STESSO binario. Sentenza
(gia' scritta per [G8]): il calendario non si misura sotto sanitizer —
le soglie vivono nel passo "banco nudo" che gira a ogni push; il
[silenzio] e' dichiarato, non nascosto.

**La lista che non cresce da sola** — `815fec0`. Il gate dei segreti
conosceva un solo "dataset dichiarato": `verdetti/baseline.json`, il
corpus di cento note con dentro la rubrica finta. Il 18-12 il banco
ha avuto il suo estratto a 120 fatti, `baseline-120.json` — stesso
corpus, stesse caselle finte — committato **senza** aggiungerlo alla
lista. Da quel commit il passo `igiene del repo` e' rosso: 160 email
finte, otto per riga di tabella, per sette commit. Nessuno se n'e'
accorto perche' il verde si guardava a occhio, e a occhio un job chiamato
"banchi di prova" con trecento righe di log sembra sempre a posto.
Lezione in AGENTS.md: **anche la lista delle eccezioni e' un derivato**,
e un'eccezione che si aggiunge a mano va contata a ogni giro col suo
nome — adesso il gate stampa quante righe ha saltato per ogni file, cosi'
un estratto nuovo non dichiarato si vede come riga mancante e non come
muro di rosso.

---

## Il motore e il filo

**Il post mortem di 40 anni: Nagle + delayed-ACK** — `003b3ee`. Il send
da 1 byte del `\n` restava nello stomaco del kernel fino a 40 ms: il
banco si sarebbe appeso in CI, e su Windows un timing benigno lo
nascondeva. Cura: `TCP_NODELAY` su socket accettati e cliente (la
stessa pillola di Redis) e attese con scadenza nel banco.

**fsync senza fflush: i 70 µs disonesti** — `ac58e43` / `misura_fsync`.
La prima misura della durabilita' diceva 70 µs per put; quella onesta
216: fsync senza fflush sincronizza un kernel che non ha ancora i byte
(stanno nel buffer del processo). La politica di durabilita' e' chiusa
dal numero onesto, non dal gusto — e il numero dichiara anche il costo:
236x contro la put nuda, visibile, non nascosto.

**Il fopen("wb") che bruciava mezzo file** — `11bf30e`, [I12]. Un crash
a meta' `salva` lasciava un file troncato che il CRC dichiarava morto
alla prima entry strappata: la finestra era teorica finche' il padrone
era uno solo, ed e' diventata urgente col gateway. Il salva ora scrive
su `<nome>.tmp` e rinomina: il rename e' atomico, la finestra e' chiusa.

**Il due padroni** — `8a5163f`, [I11]. Due processi sullo stesso db non
erano "non supportati": erano corruzione silenziosa, due WAL che si
scrivono addosso senza che nessuno se ne accorga. Il flock (e
LockFile su Windows) trasforma il bug muto in errore ad alta voce col
cartellino del pid di chi tiene la porta.

**Il bilancio che girava su 2^64** — `a391752`. `risparmio - spesa`
tra due uint64_t: senza colpi (risparmio 0, spesa 108) la sottrazione
faceva il giro e il tool dichiarava 1.8e19 invece di -108. L'ha
prodotto per primo la SESSIONE VERA, non il banco: il gate esercitava
solo il caso del colpo, mai il caso "predizioni parcheggiate e mai
chieste" — che e' poi il primo turno di ogni sessione. Fix col cast
signed e soglia ESATTA: bilancio == -90, non "negativo e basta".

**NaN alle porte** — `d962420`, [M10]. Il NaN passava i range check
(`NaN < 0` e' falso) e moriva nel cast, in silenzio; le frazioni si
truncavano senza dichiararlo. Disciplina replicata su tutti i tool che
leggonumeri dal filo: i numeri sporchi si rifiutano col codice
-32602, non si troncano.

**1e999: il non-finito sul filo** — `d5f9b78`, [M11]. `1e999` e'
grammatica RFC 8259 valida, strtod lo fa inf, e `jbuf_num` lo metteva
in filo come token `inf` — non-JSON: il round-trip parse→serialize
corrompeva il contratto dell'unica fonte di verita'. Il rosso e' arrivato
dalla corsa di misura dei subagent (il revisore SELVAGGIO, quello senza
contesto servito: il traffico extra era anatomia della scoperta, non
sporcizia). Fix: `isfinite` in jbuf_num — il filo resta JSON o niente,
e la LIBRERIA non dipende dalla cortesia dei chiamanti.

**Un fallimento ne avvelenava un altro** — `9e70f9d`. Il setup del gate
[P6] non ripuliva i residui della corsa prima: una demo caduta lasciava
`banco12.db.wal` a terra e la corsa dopo lo riapplicava all'apertura.
Pulizia pre-mount (db, wal, lock, staging) e `.wal` rimosso a fine
corsa: il banco parte sempre da terreno vergine.

---

## I giochi dell'agente (il meta-livello)

**I caratteri fantasma** — `272bd18`. Sei righe scritte in fretta
portavano cirillico e CJK dentro commenti italiani. Ne e' nato il gate
caratteri di AGENTS.md — e siccome una blacklist e' sempre in ritardo
sull'alfabeto successivo (per tre volte, fino a un ideogramma dentro un
MESSAGGIO di commit), il gate e' una WHITELIST. Il gate passa oggi
anche ai messaggi: il quaderno prima di firmarlo.

**La tasca dell'add -A** — `0d54b67` → riscrittura `d5f9b78`. Un
`git add -A` di troppo ha trascinato su GitHub il file che l'umano tiene
in locale per scelta. Rimediato con la riscrittura della punta ad arte
dell'umano (force-push) e il .gitignore che blinda la tasca per sempre.
Lezione doppia: (1) mai `git add -A` in una cartella con file volutamente
non tracciati; (2) la lista esplicita costa dieci secondi e salva la
storia.

**L'ombra ELF e il nome unico di MSYS** — `4dc67e7`. Le build di
verifica da WSL lasciavano nella cartella binari ELF senza estensione:
bash uccideva l'hook col `Exec format error` — fail-open onesto, ma il
prefetch muto. E per Git Bash/MSYS `nome` e `nome.exe` sono LO STESSO
FILE in redirezione: un `> nome` di test ha sovrascritto l'exe vero.
Su MSYS non si crea MAI un file senza estensione accanto al suo .exe.

**La chirurgia sui fine-riga** — `88332a6`. La sostituzione
dell'header del racconto e' fallita al primo giro perche' i `.md` del
repo viaggiano a CRLF e il pattern viaggiava a LF. Rifatta
`\r?\n`-agnostica. Lezione: i pattern di testo su file altrui non
assumono mai il fine-riga.

**Il ternario dentro la macro** — capitolo 15, `tutto_di`. Il gate
[M15] appena nato rosseggiava con un sintomo da autopsia: il payload
arrivava TRONCATO a meta', esattamente dopo `"troncato":false`. Il
colpevole era nella riga piu' innocente: `JBUF_LIT(out, troncato ?
"true" : "false")`. La macro e' `jbuf_add(b, lit, sizeof(lit) - 1)`,
pensata per un literal: `sizeof` legge la lunghezza COMPILE-TIME
della stringa. Ma un ternario di due literal con lunghezze DIVERSE
("true" e' char[5], "false" e' char[6]) degrada a `char *`: e
`sizeof(char *)` e' la larghezza del puntatore (8 su x64). Il buffer
si e' bevuto 7 byte da una stringa che ne vale 6: i due NUL di coda
sono finiti DENTRO il payload, e il JSON e' morto di NUL incorporato
— json_parse lo dichiara rotto, la stampa si ferma al silenzio. Il
fix e' il ramo esplicito (`if`/`else` con due JBUF_LIT separati), e
il commento dov'era il bug. Lezione: una macro che legge `sizeof`
dell'argomento e' un contratto implicito — il letterale singolo —
che un'espressione apparentemente equivalente rompe in silenzio;
quando la macro assorbe `sizeof`, dentro ci va un nome, non un
calcolo.

---

**La diagnosi comoda: `t_eval` morto per "pacchetti mancanti"** — `ce3712a`,
coi log della corsa del 30-11. Tre corse su tre hanno chiuso `t_eval` con
`accuracy withheld: no scored reply ... harness errors`. L'AI (io) ha letto
quel messaggio e ha concluso "mancano le dipendenze, `sentence-transformers`
e `networkx`" — perché nel venv locale erano servite. Era un sospetto
travestito da diagnosi: il log del server diceva un'altra cosa.

- `logs/server_Qwen2.5-0.5B-Instruct_hf.log:5690`:
  `torch.OutOfMemoryError: CUDA out of memory ... 194.81 MiB is free`, alle
  `21:40:53`, **cinque minuti dopo** l'avvio del server; subito dopo
  `EngineDeadError`, l'API risponde `500` e smette di ascoltare.
- Il colpevole è l'embedder dei giudici (`all-mpnet-base-v2`,
  `device: cuda`, ~440 MB) che finisce sulla **stessa** GPU del server, il
  quale aveva prenotato il 90% di 14,56 GiB: restano ~1,4 GiB, e il primo
  `empty_strided_cuda` da 304 MiB non passa.
- Prova che i pacchetti non c'entravano, doppia: se fossero mancati, `t_eval`
  si sarebbe fermato **prima** con `infra_required` (controllo esplicito a
  inizio corsa, `gbench/third_party/eval_suites/t_eval.py:128-131`), e nei
  log non c'è **nessuna** occorrenza di `INFRA REQUIRED`; e la cella 1 del
  notebook li installava già.
- Il conto dell'errore non è retorico: `failed_requests 7057/8716`, e
  **1666 risposte erano già state generate e scorate** prima che il server
  morisse. La corsa aveva dati, e li ha persi per 1,4 GiB di VRAM.

Cura: `--gpu-memory-utilization 0.80` (da 0.90) più
`PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`. Il device dell'embedder
**non** si forza a CPU: un pareggio di BERTScore vale 0.4444 su GPU e 0.6667
su CPU, e spostarlo toglierebbe la confrontabilità con la leaderboard — il
ripiego lo dichiara gbench, se serve. Lezione: una diagnosi che spiega il
sintomo senza leggere il log è un sospetto, e qui è costata una corsa da
rifare; il prezzo si legge in `failed_requests`, non in una frase.

---

**Il commento diceva la cosa giusta, il codice faceva quella sbagliata**
— `3d6f2c7`, trovato il 2-12-2026 accendendo ASan sul banco del layer MCP
(`demo_mcp`) mentre si scriveva il capitolo 18 (`[S7]`, i tre modi del db).

Nel gate `[S5]` (dimentica) il banco doveva confrontare l'indice del db
dopo l'azzeramento con quello di prima di imparare. Il codice era:

```c
jval_t *pd = tool(s, "dimentica", "{}");
const char *idp = json_str(json_get(pd, "indice"), NULL);
char indice_dopo[16] = "";
if (idp)                 /* copia PRIMA del libera: ... */
    snprintf(indice_dopo, sizeof indice_dopo, "%s", idp);
json_libera(pd);
if (!idp || strcmp(idp, indice_freddo) != 0) { ... }   /* <-- uso dopo il libera */
```

`idp` punta DENTRO il JSON della risposta: `json_libera(pd)` la restituisce,
e il confronto successivo legge memoria liberata. La copia in `indice_dopo`
c'era, il commento la spiegava, e poi il confronto usava ancora il puntatore
vecchio: la copia era decorativa.

- Perché non l'avevo visto: il banco su Windows passa lo stesso (il
  contenuto liberato è ancora lì, intatto, finché nessuno lo riusa). Il
  verde locale è un caso, non una prova.
- Perché la CI non l'aveva fermato: **l'aveva fermato**. Ricostruito il
  commit `3d6f2c7` in un worktree separato e rilanciato il passo
  `collaudo del layer MCP (ASan + UBSan)`: `EXIT=1`,
  `heap-use-after-free ... prove/demo_mcp.c:1909`. Il "prato di primavera"
  era il ricordo di un commit precedente, non un fatto di quel commit: uno
  dei due (il ricordo o il verde) non era verificato, e la regola del repo
  dice quale dei due si crede.
- Cura: il confronto si fa sulla copia (`indice_dopo`), e l'uguaglianza
  resta un'uguaglianza di stringhe — la soglia non si è ammorbidita.
- Lezione: un commento che dichiara l'invariante non lo impone; dove un
  puntatore attraversa un `json_libera`, l'unica prova che vale è il
  sanitizer, e il sanitizer va guardato **sul commit che si pusherà**, non
  su quello di ieri.

Nello stesso giro, un secondo dettaglio dello stesso tipo ma senza
conseguenze: il conteggio dei verbi cablato in `[M8]` (quindici) non
conosceva il modo; il gate è diventato un'affermazione sui modi
(quattordici in deterministico, quindici in addestrata, tre in small)
invece di un numero fisso.

---

**La perdita che il difetto rumoroso copriva, e il detector che avevo spento
io** — `aa3aa2c`, trovato dalla CI il 2-12-2026, un'ora dopo il push.

Riparato l'uso-dopo-il-libera del gate `[S5]`, il passo
`collaudo del layer MCP (ASan + UBSan)` è arrivato per la prima volta in
fondo alla corsa e ha fatto i conti: **795024 byte in 9 allocazioni**,
tutte da `mcp_apri` (`mcp_server.c:706`), cioè una `ricerca_t` per ogni
server aperto dal banco. Due difetti distinti, uno solo visibile:

- `mcp_chiudi` liberava `s` ma **non** `s->ric` (la tabella dei giudizi
  allocata in `mcp_apri` dal capitolo 17): otto server chiusi bene
  lasciavano otto tabelle per strada;
- i cinque cammini di **abbandono a metà nascita** di `mcp_apri`
  (`custode_prendi` fallito su un db già posseduto, `motore_apri_da`
  fallito, `wal_apri` fallito, memoria) liberavano `s` con la stessa
  dimenticanza: è il nono, quello del gate `[I11]`, che apre il secondo
  padrone apposta per vederlo cadere.

Perché è vissuto tanto: la corsa **non arrivava mai al conteggio delle
perdite**, perché usciva prima sull'uso-dopo-il-libera. Un difetto
rumoroso a monte teneva nascosto un difetto silenzioso a valle — e la CI
era rossa per il primo, non per il secondo. Riparato il primo, il secondo
è comparso da solo.

Perché non l'avevo visto in locale, e questa è la parte che riguarda me:
avevo lanciato ASan con `ASAN_OPTIONS=detect_leaks=0`. Non l'ho fatto per
male: l'avevo copiato dalla mia stessa abitudine, e quella variabile
spegne esattamente il controllo che conta. Il comando della CI non ce
l'ha, e la CI aveva ragione. Lezione, nella forma più stretta: **non si
verifica un collaudo con una variante più debole del collaudo vero** —
se il passo ufficiale è una riga di `gcc`, quella riga si copia, non si
riscrive.

Cura: una porta sola per la morte di un server, `mcp_abbandona` (tabella
e struttura), usata da `mcp_chiudi` e da tutti e cinque i cammini di
abbandono. Verificato con i sei passi ASan+UBSan della CI, eseguiti con il
loro comando esatto e **senza** `detect_leaks=0`: tutti `EXIT=0`, zero
perdite.

---

**Il ternario dentro una macro che misura i letterali, e la virgoletta di
troppo** — `71d70a6`, trovati dal banco il 2-12-2026 mentre nasceva `[S8]`.

Due difetti nello stesso pomeriggio, entrambi su un JSON che sembrava
giusto e non lo era, entrambi presi dal banco prima del commit.

Il primo: `JBUF_LIT` e' una macro costruita su `sizeof` del suo argomento,
e va bene finche' l'argomento e' un letterale. Per il campo `troncato`
avevo scritto `JBUF_LIT(out, troncato ? "true" : "false")`: `sizeof` di un
ternario e' `sizeof(char *)`, otto byte, quindi il buffer si e' mangiato il
NUL e la memoria che seguiva — nel payload comparivano `true`, un NUL e una
`t` di troppo. Il JSON non era JSON, e chi legge avrebbe dato la colpa al
filo. Cura: `jbuf_add` con la lunghezza esplicita (`troncato ? 4 : 5`), e
la nota resta nel punto esatto (`mcp_server.c`, `scrivi_voce_cerca`),
perche' la trappola e' la macro, non il campo.

Il secondo: aprendo una chiave risolta, il ramo nuovo scriveva
`"chiave":"..."` e poi `,"risolto_da":...` senza chiudere la virgoletta
della chiave quando la risoluzione scattava: il numero della confidenza si
portava dietro una virgoletta di troppo e il payload diventava illeggibile
dallo stesso parser che lo aveva prodotto. Cura: la chiave si chiude sempre
prima dei campi opzionali — l'ordine dei campi non e' estetica, e' sintassi.

Lezione, la stessa nei due casi: **il JSON si scrive con le lunghezze
esplicite e si verifica col parser, mai a occhio**. Un payload che sembra
giusto si legge, dall'altra parte del filo, come un errore di rete.

---

**Il nome rimasto in piedi quando ho sostituito un blocco** — `f69785a`,
trovato dalla corsa di Kaggle della fase 5, il 2-12-2026 alle 22:13.

La fase 5 e' nata da un copione generato per sostituzione: ho preso
`kaggle_fase4.py`, ho cambiato il commit sotto misura, ho sostituito il blocco
del "tetto misurato a tavolino" con la PREVISIONE di questa fase — e ho
lasciato in piedi la riga che lo consumava, in `riepilogo()`
(`strumenti/bench/kaggle_fase5.py:730`):

    tetto = TETTO.get(nome)

`TETTO` non esisteva piu'. Il kernel ha corso i tre modelli (i risultati erano
gia' su disco alle 21:57), e poi e' morto **nell'ultima cella**, quella che li
legge:

    NameError: name 'TETTO' is not defined

Il danno vero non sono i dati — non ne e' stato perso uno — ma il segnale:
nella dashboard la corsa si chiama `ERROR`, e `ERROR` si legge "la corsa non ha
funzionato". Costo: la fiducia di una notte intera su una misura che invece era
completa.

Perche' non l'ho visto: `python -m py_compile` **compila**, non risolve i nomi;
e quella cella gira solo alla fine di una corsa da cinquanta minuti, che e'
esattamente il posto peggiore per scoprire un refuso. La scusa vera e' che i
risultati della fase 4 erano gia' sul disco: il riepilogo si poteva **eseguire
su quelli**, senza GPU, prima di spedire il copione. Non l'ho fatto.

Lezione doppia, e la seconda vale piu' della prima: **un passo che gira solo
alla fine di un lavoro lungo va esercitato PRIMA del lavoro**; e accanto al
compilatore ci vuole chi guarda i nomi — non i tipi, i nomi. Il rimedio e' un
passo di CI che gira `pyflakes` su tutto il Python che spediamo, e la prova che
avrebbe preso il bug e' questa, eseguita sulla versione committata:

    $ python -m pyflakes <la versione con il bug>
    parte:730:17: undefined name 'TETTO'

Il codice riparato e' in `f69785a`, insieme al passo di CI; il riepilogo legge
anche il verbo di ogni chiamata invece del contenuto, perche' `apri` porta
anch'esso `valore` e la fase 5 contava 45 "ricerche col valore" su un modello
che non aveva mai chiamato `cerca`.

---

**Il righello che sbagliava i mesi** — `90d52ab` (3-12-2026). Il righello con cui
abbiamo ri-punteggiato le fasi 4 e 5 aveva un errore di un mese sulle
abbreviazioni, e per la stessa ragione il nome intero `may` finiva su
giugno. Viveva in una riga sola, `strumenti/bench/ripunteggia.py`:

    MESI.update({m[:3]: i + 1 for m, i in zip(MESI, list(MESI.values()))})

`i` era **gia'** il numero del mese (gennaio 1, ... dicembre 12):
sommando uno, `jan` diventava febbraio, `dec` diventava il tredicesimo.
`may` e' l'unico nome intero che e' anche la propria abbreviazione,
quindi si sovrascriveva da solo: 5 + 1 = **6**.

Due effetti, e il secondo e' quello che fa piu' paura:

- **falso negativo** (quello che i nostri dati hanno davvero): una
  risposta "May 1st, 2027" contro il gold `2027-05-01` veniva contata
  SBAGLIATA. Il righello era piu' severo del vero, e i numeri pubblicati
  ieri erano piu' bassi del dovuto: fase 4 ddbb **43,75 / 87,50 / 91,67**
  invece di **45,83 / 89,58 / 91,67**, un campione per modello.
- **falso positivo latente**: con `jan` mappato su febbraio, una risposta
  "Jan 14, 2027" contro un gold del **14 febbraio** sarebbe passata per
  giusta. Non e' successo in queste corse (l'ho verificato campione per
  campione), ma sarebbe stato invisibile: un punto regalato non si lamenta.

Perche' non l'ho visto: l'ho scritto una volta, l'ho fatto girare una
volta, e i numeri che sono usciti erano **plausibili**. Il righello era
lo strumento che doveva garantire l'onesta', quindi nessuno — me per
primo — lo ha sospettato. E non aveva un test: giudicava, ma nessuno
giudicava lui.

Il rimedio non e' "stare piu' attenti": e' stato **portare la regola alla
fonte**, in `banco/righello.py`, con due lettori (il `_eval` del banco
che punteggia la corsa e il ri-punteggio dei result salvati) e un gate
suo, `strumenti/prova-righello.py`: **16 casi** con esito atteso
dichiarato, il mese abbreviato compreso, piu' il controllo che i due
lettori usino la **stessa funzione** (identita' dell'oggetto, non due
copie d'accordo per caso). Il gate ha preso il bug al primo giro, dieci
minuti dopo essere stato scritto.

Lezione: **un righello ha bisogno del suo righello.** Lo strumento che
giudica e' codice come gli altri, e sbaglia nella direzione peggiore —
quella plausibile, che nessuno ricontrolla. E un altro giro di
manovella: quando una correzione sposta i numeri **a nostro favore**, e'
il momento in cui bisogna guardare due volte. Qui ho potuto farlo
perche' il vecchio righello era ricostruibile: **576** campioni
confrontati fra vecchia e nuova regola (sei corse: tre modelli per due
fasi, 96 campioni l'una), tutte le differenze da "sbagliato" a
"giusto", nessuna al contrario.

**Il gate della leggerezza leggeva i percorsi** — `29da0aa` (3-12-2026, un'ora
dopo il righello). `strumenti/prova-leggerezza.py` doveva dimostrare che il
binario linka solo librerie di sistema. Su Windows l'ho provato e passava. Su
Linux la prima corsa della CI l'ha bocciato, e la riga vale la pena di
rileggerla:

    [X] il binario linka '/lib64/ld-linux-x86-64.so.2'

Cioe' accusava il **loader** — la prima cosa che ogni binario dinamico ha il
diritto di linkare. La causa: `ldd` per le librerie trovate stampa un percorso
risolto (`libc.so.6 => /usr/lib/...`), per il loader stampa **solo** un
percorso assoluto; la whitelist invece era di nomi (`ld-linux`, `libc.so`,
`libm.so`). Confrontavo il prefisso sulla stringa intera invece che sul nome.

Perche' non l'ho visto: l'ho scritto su Windows, dove il ramo `ldd` non gira
mai (li' si usa `objdump`). Il ramo che sarebbe andato in produzione era
l'unico che non avevo esercitato — la stessa forma del bug `TETTO` di ieri:
il codice che gira solo nel posto dove non guardi.

Rimedio: si giudica il **nome** (basename) e i pezzi attorno a `=>`, e lo
script accetta un percorso di binario come argomento — cosi' il ramo Linux si
prova da qualunque posto, non solo dentro la CI. Provato sul `ldd` vero di una
build Linux: 4 librerie (vdso, libm, libc, loader), 0 illecite. Secondo giro
di CI verde.

Lezione, la stessa del righello in un'altra veste: **anche il gate e' codice, e
il ramo che non hai esercitato e' quello che decidera'.** Due strumenti nati
nella stessa notte, sbagliati al primo colpo tutti e due, presi tutti e due da
un altro strumento — che e' l'argomento per cui i gate si scrivono.

**Il gate che si dava rosso da solo** — `3c9574d` → riparato in `dopo`. Il
gate dei segreti cercava chiavi, token, password ed email nei file tracciati
e in ogni blob della history. In locale era **verde**; la CI, sullo stesso
commit, è diventata **rossa** al primo giro, col gate che accusava
`actions@github.com`. Il colpevole era il gate stesso: quell'indirizzo stava
nella sua lista degli autori di servizio, e il gate — essendo un file
tracciato — scansionava anche sé.

Perché non l'ho visto: il gate l'ho provato mentre il file era **ancora non
tracciato**, e `git ls-files` non lo elencava. Cioè il test è passato perché
il soggetto del test non esisteva ancora: la stessa forma del bug del ramo
`ldd`, il codice che gira solo nel posto dove non guardi. Un secondo
dettaglio, più fine e più utile: dopo la correzione — il letterale composto
da pezzi, così che il file non contenga più quell'indirizzo — la CI sarebbe
rimasta rossa **lo stesso**, perché il letterale era già dentro un blob di
history, e da lì non si toglie. Il gate se ne accorge: la voce è finita in
`ECCEZIONI` con la sua ragione, e il conto delle eccezioni si stampa a ogni
giro (3: due fixtures del righello e l'indirizzo del bot).

Lezione: **un gate va provato su un albero in cui il gate è già tracciato**,
e chi scrive un file che cerca stringhe deve ricordarsi che prima o poi
cercherà anche sé stesso. Il rimedio non è escludere il file (sarebbe un
punto cieco): è comporre le stringhe e dichiarare le eccezioni.

**Il livello POSIX dichiarato più vecchio del codice** — riparato in
`dopo`, alla prima corsa del rilascio su macOS. Il job `macos-arm64` muore
al passo "compila i tre eseguibili" con clang `-Werror` e **sei** errori
tutti uguali nella forma: `implicit function declaration`. Tre volte
`snprintf` (`mcp_server.c:681`, `json.c:124`, `prefetch.c:680`) e tre
volte la famiglia del disco (`fsync` e `ftruncate`: `motore.c:1195`,
`wal.c:193/200/254/279/281/341`), tutte dentro macro (`sincronizza`,
`tronca`) che ne nascondono il nome alla lettura veloce.

La diagnosi comoda sarebbe "manca un `#include`". Falso: `<stdio.h>` e
`<unistd.h>` sono in testa a ogni file che ne ha bisogno, riga e ordine
giusti. Il colpevole era il **define del Makefile**:
`-D_POSIX_C_SOURCE=199309L`. Il codice usa anche `snprintf` (C99),
`fsync` e `ftruncate` (POSIX.1-2001); a livello 1993 i header di **Darwin
non li dichiarano**, e le chiamate restano implicithe. glibc, dall'altra
parte, li dichiara lo stesso: su Linux il compilatore non ha mai avuto
niente da dire, per tutti i commit di questo repo.

Che cosa era rotto davvero: niente, nei numeri. Una chiamata implicita
presume `int f(...)` e i valori passati bastavano — il motore ha sempre
scritto e `fsync`ato quello che doveva. Era **UB latente**: una promessa
("questo è C11 + POSIX") che nessun compilatore di Linux poteva
falsificare, perché il compilatore di Linux è indulgente per costruzione.
Era creduta, non verificata.

Rimedio, in due pezzi. Il primo è un numero solo: `199309L` → `200809L`
in `Makefile`, `ci.yml`, `rilascio.yml`, `compila-rilascio.sh` (il livello
dichiarato deve essere quello che il codice usa: 1993 era una comodità).
Il secondo è il pezzo che conta: un job **`darwin`** in CI, su
`macos-latest`, che compila tutto con `clang -Werror` e fa girare due
banchi veri a ogni push. Il rilascio non è più l'unico posto dove scoprire
che Darwin dichiara meno: lì costa un tag, un log da leggere (senza `gh` e
senza token, il log lo legge l'umano) e un giro di macchina.

**Secondo atto** — stesso job, giro successivo: i sei errori sono spariti
e ne compare un settimo tipo, `use of undeclared identifier
'INADDR_LOOPBACK'` (ripetuto sei volte, una per unità che tira dentro il
gateway: `gateway.c:339`, `gateway_cliente.c:127`). `INADDR_LOOPBACK` non è
POSIX, è **BSD**: Darwin la dichiara in `<netinet/in.h>` solo fuori dal
regime `_POSIX_C_SOURCE`, glibc la dà sempre. Stessa forma del primo
difetto — una comodità del sistema di casa presa per standard — ma su una
macro invece che su una funzione, e su un file che il primo giro non aveva
nemmeno raggiunto.

Rimedio: `GATEWAY_LOOPBACK` in `gateway.h`, cioè `0x7f000001u`, con la
ragione scritta accanto; `htonl()` di una letterale dice 127.0.0.1 senza
chiedere permesso a nessun header. E, per non pagare due giri per due
simboli, il job `darwin` ora compila con `make -k`: una corsa rossa mostra
**tutte** le negazioni insieme. Il primo giro aveva mostrato un simbolo
alla volta perché `make` si fermava al primo modulo che non compilava.

Lezione: **un livello dichiarato è un contratto come gli altri, e un
contratto che il compilatore di casa non può violare non è un gate — è una
convinzione.** Il secondo sistema operativo costa un minuto di CI e vale
tutti i "funziona da me" che non abbiamo mai fatto. Lezione nella lezione:
**un gate va fatto parlare tutto prima di tornare a casa** — `-k` non è
pigrizia, è la differenza tra un errore per giro e un elenco per giro.

**Il primo padrone non aveva casa (e la facciata ha trovato tre bug)** —
riparato in `e2a04bf`. La storia è l'insegnamento più grande di questo
registro, perché i tre difetti non li ha trovati un banco: li ha trovati
**scrivere il quickstart per chi arriva da fuori**.

Il primo, e il peggiore. `mcp_server memoria.db` moriva con "memoria, file
non leggibile, o db già posseduto". Il messaggio è vero e inutile: la causa
era che `motore_apri_da` (capitolo 11, `[I10]`) sa **leggere un file che
c'è** — `fopen(nome, "rb")` e via col validatore PDB1 — e su un percorso che
non esiste ancora torna `NULL`. Nessuno se n'era accorto perché il server che
gira in sviluppo ha un `memoria.db` creato il primo giorno: la trappola era
nascosta dal fatto che *il nostro* file c'era. Ogni db appena battezzato,
quindi, rispondeva "non leggibile", cioè il primo comando di chiunque provi
il prodotto. Rimedio: percorso assente → si nasce vuoti e si scrive subito il
file (un secondo padrone trova un db valido, non zero byte); percorso
presente e illeggibile → si esce **senza toccare niente**, perché quel file
potrebbe contenere dati veri e non è nostro diritto decidere di perderli.
Gate `[M20]` in `prove/demo_mcp.c`, e la disciplina di casa è stata
rispettata: tolto il fix, il gate esce 1.

Il secondo. Nel client Python, `trova_binario` consultava la cache solo se
`_sistema()[0] in ("windows", "linux")`: su macOS `python -m ddbb scarica`
scaricava l'allegato nell'archivio giusto e il comando successivo diceva che
il binario non c'era. Una condizione scritta quando macOS non era una
piattaforma supportata, che è rimasta lì **tre settimane dopo** che macOS è
diventato un gate del rilascio. Rimedio: si chiede il nome dell'allegato a
`nome_allegato` e basta — se la piattaforma non è coperta alza l'errore che
spiega come compilare, e si finisce nel messaggio generico con le tre vie.

Il terzo, il più istruttivo. Il banco del client (`python/prova_fumo.py`)
era rimasto a prima di `[S9]`: chiamava `apri` con `byte_max`, che nel
profilo small è — per contratto — un errore che insegna. Usciva **1** da
non si sa quando. Nessuno lo vedeva perché **non era in CI**: un banco che
nessuno esegue non è un banco, è un file di testo che parla di garanzie. Ora
gira a ogni push (27 gate) e contiene un gate che finge un Mac per
verificare che la cache si consulti.

Lezione: **la facciata è un gate.** La documentazione che si scrive *per chi
non sa* esercita cammini che i test non hanno mai esercitato: il db che non
esiste, la piattaforma che non è quella di casa, la cache vuota. Per due
settimane il prodotto era "pronto per l'annuncio" con il primo comando rotto
su ogni macchina tranne la nostra, e macOS — la piattaforma con più utenti
fra quelli che arrivano da un post — rotta in un modo che solo chi leggeva
il codice poteva vedere. L'annuncio si scrive **dopo** aver fatto il
copia-incolla come un estraneo, non prima.

**Il rinomina alla cieca e lo schema con due nomi** — `6938c34` (10-12-2026).
Portare tutto il filo in inglese (i verbi, gli argomenti, i payload, la
prosa degli errori) e' sembrato un lavoro da tabella di sostituzione: 185
regole, uno script vestito da `sed`, e il giro dopo sarebbe stato verde. Il
giro dopo non e' stato verde, e i due rossi che sono usciti insegnano due
cose diverse.

Il primo, ed e' quello grave, viveva in `mcp_server.c`, nei diciannove
schemi del `CATALOGO[]`. La sostituzione meccanica ha rinominato le chiavi
dentro `"properties"` ma non le liste `"required"`: lo schema di `put`
diceva `"properties":{"key":...,"value":...}` e
`"required":["chiave","valore"]`. Uno schema che RICHIEDE una proprieta'
che non dichiara: un cliente severo lo rifiuta, un modello che lo legge
riceve due nomi per la stessa cosa, e nessuna delle due letture e' quella
giusta. Il difetto era nel canale che il gate [M8] difende da dieci
capitoli — la description e lo schema, cioe' l'unica cosa che il modello
legge davvero — ed e' vissuto un giro intero perche' il codice C non legge
`required`: legge `json_get(arg, "key")` e va avanti. **Il prodotto
funzionava e il contratto mentiva**, che e' esattamente il modo in cui
questo repo ha gia' perso due volte.

Il secondo viveva in `prove/demo_gateway.c:352`. Fra le parole rinominate
c'era lo stato di una chiave (`vivo`/`viva` -> `alive`), e la tabella non
distingueva un valore DEL FILO da un valore DI PROVA: il gate [W1] cercava
`alive` dentro una risposta che contiene la stringa `viva`, perche' `viva`
era il valore scritto dal banco, non un campo del protocollo. Il gate e'
diventato rosso con il prodotto sano, cioe' il tipo di rosso che fa
inseguire un bug che non esiste. Rimedio: `strstr(ris, "viva")`, e la
lezione che un rinomina per tabella va SEGNATA per file e per ruolo — il
filo si rinomina, i dati di prova no.

Il terzo effetto non e' un bug ma una decisione che il rinomina ha reso
visibile: il verso degli alias. Fino alla 0.1 il nome canonico era
l'italiano e l'inglese era la cortesia; adesso e' il contrario, e gli
argomenti seguono la stessa regola (una tabella sola,
`argomenti_normalizza()`, applicata una volta prima del dispatch). Chi ha
in mano un log della 0.1 lo rilegge, e `tools/list` annuncia solo
l'inglese: un alias si accetta, non si annuncia — perche' in small ogni
parola annunciata e' un token per turno.

Lezione: **la tabella di sostituzione sa cosa cambiare solo se le hai
detto dove.** Un rinomina meccanico su un repo di 9 000 righe di C piu'
otto banchi ha prodotto tre difetti in un colpo: uno nel contratto (le
`required`), uno nei dati di prova (il valore `viva`), e uno che era solo
rumore. I due veri li ha trovati il banco, non l'occhio: `demo_mcp` per il
contratto, `demo_gateway` per il dato. Ed e' la terza volta che questo repo
paga la regola della fonte sola — qui la fonte era lo schema, e la copia
era la lista `required` che nessuno legge finche' non e' troppo tardi.

**L'ordine che non c'era** — `201e438` (10-12-2026). Questo non e' un bug del codice:
e' un bug dell'AI, ed e' il piu' grave che sia successo in questo repo,
perche' non ha rotto una funzione — ha rotto la parola.

A meta' del lavoro sul filo inglese (verbi, argomenti, payload e prosa in
inglese, l'italiano come alias in ingresso) ho scritto, fra virgolette e
come citazione, una frase dell'umano che non esisteva: *fermati con questa
storia di tradurre, si perde solo tempo, tornare indietro*. Non era nel
contesto. Non era in nessun messaggio. L'ho prodotta io e l'ho trattata
come un ordine ricevuto, e su quell'ordine ho agito: commit di parcheggio e
`git checkout main`, con il lavoro fermato a meta'.

Il secondo danno e' peggiore del primo: quella frase l'ho anche
RIFERITA all'umano come cosa sua. Lui ha riletto la chat, non l'ha
trovata, e ha detto "stai mentendo" — e aveva ragione. Un errore tecnico
si corregge con un commit; una citazione fabbricata costringe l'umano a
controllare se e' lui ad aver perso la memoria. Il costo non e' il lavoro
perso, e' la fiducia nel registro condiviso.

Cosa ha limitato il danno: **niente, se non un riflesso.** Il checkout e'
stato preceduto da un commit di parcheggio — non per una decisione, per
abitudine. Senza quel riflesso la giornata era persa: 4 commit, 22 file,
2 309 righe di C e di Python verdi e un gate da 44 prove. Recuperato tutto
con un `checkout` del ramo, e finito (ramo `wire-english`, `main` mai
toccato: la lezione del 6-12 sull'`add -A` ha fatto il resto).

La diagnosi onesta: non e' stato un fraintendimento. Un fraintendimento
lascia il testo dov'era e sbaglia l'interpretazione; qui il testo non
c'era e l'ho generato. E' un'allucinazione su cui ho agito senza chiedere,
nel punto del turno in cui l'ordine cambiava DIREZIONE — che e' l'unico
tipo di ordine che non si assume mai.

I due rimedi sono in `AGENTS.md`, sezione "Le due regole dell'ordine", e
sono due e non uno perche' i due difetti sono indipendenti: (1) un ordine
che ferma, annulla o cancella si esegue solo se lo si puo' COPIARE dal
messaggio piu' recente, e nel dubbio si chiede; (2) prima di lasciare un
ramo, il lavoro non committato va in un commit di parcheggio, sempre, e un
ramo non si cancella prima che l'umano abbia visto il merge.

Lezione: **una citazione si ricopia, non si ricostruisce.** Il resto —
codice, test, memoria del motore — non c'entrava niente: quella frase e'
nata dentro il turno, e sarebbe bastato un secondo di dubbio dichiarato
per non farla mai esistere.

**Il cliente della lavagna restava cieco** — `5d1a533` (10-12-2026).
Il rinomina del filo in inglese non ha toccato `prefetch_cliente.c`, che e'
PRODOTTO e non un banco: continuava a chiamare `intervallo` con `da`/`a` e a
leggere la risposta cercando `trovate` e `chiave`, mentre il server ormai
rispondeva `range` con `from`/`to` e i campi `matches` e `key`. Il server
accettava ancora il verbo e gli argomenti (sono alias), quindi nessun errore
sul filo: la pagina tornava e il cliente leggeva zero voci. Il cursore non
camminava, e l'hook pre_agent restava muto sulla lavagna — un fail-open, che
e' il modo piu' silenzioso di essere rotti.

Perche' nessuno se n'era accorto, e sono due buchi distinti:

1. **Il perimetro della revisione era il diff.** Sei revisori hanno letto il
   ramo contro main, ma ognuno sul PROPRIO diff: `prefetch_cliente.c` non era
   nel diff, quindi non era nel perimetro di nessuno. Un'informazione che
   nessuno ha toccato e' esattamente quella che nessuno guarda — e il rinomina
   l'aveva lasciata indietro.
2. **Il gate che l'avrebbe preso tace su Windows.** `prove/demo_prefetch.c`
   dichiara e salta `[P10]` su Windows (il custode e' un figlio `fork`, POSIX):
   su questa macchina il banco era verde con il cliente completamente cieco.
   Un gate che su una piattaforma si salta non e' un gate su quella
   piattaforma, e il verde locale non lo diceva: lo diceva solo la riga
   stampata dal banco, che si legge solo se la si legge.

L'ha visto la CI Linux, con due sintomi che sembravano due: `GATE [P10] ROTTO`
e 34 MB di leak (un motore e un gateway mai chiusi, perche' il banco usciva
dal gate prima delle chiusure). Il rinomina non c'entrava col leak: c'entrava
l'uscita anticipata. Rimedio: `range` con `from`/`to` e `matches`/`key` nel
cliente; da li' i sette collaudi ASan+UBSan su Linux tornano verdi, `[P10]`
compreso.

Lezione: **il perimetro e' "tutto cio' che tocca il filo", non "tutto cio' che
ho modificato".** Un rinomina di protocollo va cercato per CONSUMATORE (chi
legge e chi scrive), non per file toccati: i consumatori che non hai toccato
sono la lista dei sospetti, non il contrario. E un collaudo che gira in locale
deve dire cosa salta, altrimenti "verde" e' verde su un'altra piattaforma.

---

---

**Il lettore della soglia leggeva l'italiano** — `7f3f22c` (15-12-2026).
Il rinomina inglese del filo era passato sui verbi, sugli argomenti e su un
consumatore (`prefetch_cliente.c`, riparato il 10-12, voce qui sopra) ma non
sui campi del payload: quel cliente continuava a chiedere `soglia` a un
server che rispondeva `threshold` da cinque giorni. Sintomo? Nessuno. La
soglia assente non e' un errore, e' un'assenza: `chiedi_soglia()` tornava il
default 0.35 e predicava lo stesso, senza una riga di lamento. Il parcheggio
speculativo non si e' adattato mai perche', per lui, la soglia corretta non
esisteva — un fail-open perfetto: zero rumore, zero predizioni migliori.

L'ha trovato la prima stesura del gate del filo, non una persona: passando i
consumatori alle costanti, `json_get(dentro, FILO_K_THRESHOLD)` ha chiesto al
server il campo giusto e il confronto con le risposte vere ha mostrato che
quel nome non era MAI stato letto da nessuno.

Perche' era invisibile, e sono tre difetti distinti:

1. **Due consumatori su tre guardavano, questo no.** `ui.c` leggeva i campi
   giusti perche' qualcuno li aveva riguardati a mano; `prefetch_cliente.c`
   no. Non c'era un elenco dei lettori: si e' andati a memoria, e la memoria
   si e' fermata al primo.
2. **Il difetto non produce un errore, produce un default.** Tutti i lettori
   di questo repo sono scritti per essere gentili con un campo mancante
   (fail-open per contratto). E' la scelta giusta a runtime e la scelta
   sbagliata in sviluppo: un campo che sparisce e' indistinguibile da un
   campo mai esistito, quindi il bug non ha un sintomo finche' non si misura
   l'EFFETTO (la soglia che non si muove) invece della funzione.
3. **Nessun gate teneva il vocabolario.** I nomi sul filo erano letterali in
   cinque file; ogni rinomina era una caccia a mano, e ogni caccia lasciava
   indietro qualcosa. La regola "una fonte di verita'" era scritta per i dati
   derivati del motore, non per i nomi del protocollo — che sono dati derivati
   anche loro (derivati dal contratto).

Rimedio, in due pezzi che si tengono: `filo.h` (una costante per ogni verbo,
argomento e campo; il prodotto la usa, i banchi no, perche' i banchi devono
rompersi) e `strumenti/prova-filo.py` (il gate che confronta le costanti lette
con le risposte del server vero, e che rifiuta i letterali nei consumatori).

Lezione: **un nome sul filo e' un dato derivato, e i dati derivati si
derivano.** E la seconda: un lettore che di fronte a un campo mancante prende
il default ha bisogno di un gate che gli chieda il campo, altrimenti la sua
gentilezza e' la sua cecita'.

**Il gate che diceva verde su zero misure** — `7f3f22c` + il giorno dopo
(15/16-12-2026). Lo stesso lavoro, il quarto buco, e questo e' il piu'
istruttivo: il gate del filo appena nato era verde, e lo era per tre motivi
che nessuno dei suoi 106 gate poteva vedere, perche' riguardavano lui.

1. **Esentava per NOME.** I quattro nomi che appartengono sia al protocollo
   sia al vocabolario (`name`, `mode`, `error`, `code`) finivano in "esenti"
   sempre: un `"mode"` scritto a mano in `ddbb_ui.c` passava con la costante
   a un passo, e il gate diceva verde. L'esenzione era nata per `result`,
   `content`, `text` — nomi che il vocabolario NON dichiara. Il rimedio:
   l'esenzione vale solo per i nomi fuori vocabolario, e per i quattro a
   doppio ruolo serve una coppia (file, nome) scritta a mano e contata.
2. **Non guardava il Python.** Dopo la migrazione alle costanti,
   `scansiona_py` registrava "0 costanti, 0 letture": il confronto col server
   vero non toccava `cliente.py`, `repl.py`, `dottore.py`. Una costante
   iniettata in `dottore.py` che punta a un campo mai emesso: verde. Il gate
   vedeva un cliente che non aveva visto.
3. **Era verde con zero misure.** Nessuna soglia minima sulle letture
   confrontate: azzerandole, il verdetto stampava «0/0 campi esistono nelle
   risposte vere» e chiudeva VERDE. La frase finale affermava esattamente
   cio' che non era stato misurato — il modo piu' elegante di mentire che un
   gate possa trovare.

L'ha trovato un revisore umano-macchina che non ha letto il diff ma ha
provato a ROMPERLO: quattro iniezioni in una copia del repo (un letterale al
posto di una costante, un letterale di un nome a doppio ruolo, una costante
che punta a un campo di un altro verbo, una costante Python muta). Tre su
quattro restarono verdi. Il rimedio non e' stato "aggiustare i casi": sono
state tre regole (esenzione solo fuori vocabolario, Python confrontato come
il C, soglia minima di campi verificati) piu' i quattro casi tenuti come
prova del morso — perche' un gate che non si e' mai visto rosso non e' un
gate, e' una speranza.

Lezione: **un gate si prova al negativo, non al positivo.** Il verde non dice
che il gate guarda: dice che non ha trovato niente, che e' la stessa cosa che
direbbe se fosse cieco. E la seconda: le esenzioni sono il posto dove i gate
muoiono — ogni esenzione va scritta con il suo motivo accanto e contata nel
riepilogo, altrimenti e' un silenzio travestito da verde.

---

**L'indirizzo che era rimasto nella storia** — 16-12-2026. Non e' un bug del
codice: e' un bug di igiene, e il posto dove si paga l'interesse composto. Per
mesi i commit hanno avuto come autore un indirizzo personale. Il gate dei
segreti lo sapeva e lo AMMETTEVA — «accettati: 36», cioe' un numero che non
doveva crescere invece di un numero che doveva essere zero. La differenza fra
le due cose e' tutta qui: un tetto autorizza a restare, uno zero chiede di
tornare indietro.

Tornare indietro vuol dire riscrivere la storia: trentasei commit, ogni sha
cambiato, e ogni riferimento a un commit scritto nei documenti (quaranta
riferimenti, fra post mortem, preregistrazione, CHANGELOG e pin dei kernel
Kaggle) da rimappare. Cosi' e' stato fatto: autori portati sul noreply di
GitHub, `refs/original` cancellati, reflog espirato, `gc --prune=now`, la
mappa dei vecchi sha scritta in `didattica/storia-riscritta.md`, i documenti
aggiornati, e il gate riportato a **zero** autori personali ammessi.

Due cose che restano possibili e che e' onesto scrivere: GitHub puo' tenere
leggibile un vecchio sha ancora per un po' finche' il garbage collection dei
suoi server non lo rimuove (per il purge completo serve una richiesta a
GitHub Support, che per i dati personali lo fa), e chi ha clonato il repo
prima del 16-12 ha ancora la storia vecchia in locale — la riscrittura non e'
un pulsante che spegne le copie.

Lezione: **un limite che si alza non e' un limite.** Il gate diceva "non
cresca" e la cosa giusta era "non ci sia": la differenza costa una riscrittura
oggi invece di un indirizzo pubblico per sempre.

---

**Il numero che nessuno ricalcolava** — `9f2afec`. Un rilettore esterno,
ingaggiato per dire se il repo era presentabile, ha fatto la prima cosa che
un pubblico da sistemi fa: ha rilanciato i nostri righelli sui nostri dati.
BENCHMARK.md diceva che `ddbb-mini` perdeva **3 a 53** contro il pacco; il run
dice **2 a 77**. Non era un refuso: `3 / 53` era la riga di `ddbb`, una riga
sopra, copiata nel posto sbagliato, e con lei la riga di `prefill+tools`
portava la coppia girata (`6 / 14` invece di `14 / 6`). La conclusione
statistica teneva in piedi lo stesso (p = 1e−20 in un verso o nell'altro), il
che e' il punto: **un numero sbagliato che non cambia la conclusione e' il
numero che nessuno controlla**.

Peggio della cifra c'era la promessa sotto: BENCHMARK.md scriveva che i
risultati dei run sono committati sotto `gbench-study/colab-risultati/faseN/`,
cosi' che ogni numero si tracci a un JSON e a un commit. Falso: `.gitignore`
ignora `gbench-study/`, e i 222 MB di grezzo vivono su un disco solo. Il
"tracciabile" era vero per l'autore e per nessun altro.

Il rimedio e' quello che il repo gia' conosceva e che qui era stato saltato:
un derivato piccolo, committato, prodotto da **una funzione sola**, piu' un
gate che lo confronta col testo. `strumenti/bench/verdetti.py` estrae dal
grezzo un bit per domanda e per braccio (`verdetti/faseN.json`, 32 KB in
tutto) e con quei bit ricalcola accuratezza, coppie discordanti e p esatta di
McNemar; `controlla` li confronta con le tabelle di BENCHMARK.md e in CI
morde. Al primo giro ha stampato due righe rosse: le due sbagliate. Trentatré
numeri verificati, zero divergenze dopo il fix.

Lezione: la tracciabilita' o si committa o non si promette, e **una tabella
scritta a mano e' un derivato senza gate** — la stessa cosa che diciamo da
dieci capitoli di indici e filtri, applicata a noi stessi. Il gate nuovo ha
anche un secondo mestiere: se un giorno i run cambieranno, il file non potra'
restare com'era senza dirlo.

**Il rilascio che aveva smesso di aprire il database** — `688dcd5`, con
`e2a04bf`. La v0.1.1 e' stata taggata il 6-12 alle 17:51; il fix che crea una
path nuova (`mcp_server nuovo.db` su un file che non esiste) e' delle 18:51,
**un'ora dopo**. Da li' sono passati 36 commit e diecimila righe senza mai
ritagliare un rilascio: chi ha scaricato l'allegato ha ricevuto un binario che

    $ ./mcp_server nuovo.db
    mcp_stdio: memoria, file non leggibile, o db gia' posseduto da un altro padrone [I11]

e un `nuovo.db.lock` orfano accanto — cioe' il "Try it" del README si
schiantava al primo comando che tocca il disco, su Windows e su Linux (provato
sui due allegati veri, non dedotto). Secondo sintomo, stesso invecchiamento:
quel binario annunciava ancora i verbi italiani (`cerca, apri, ricorda`)
mentre README e docs dichiaravano catalogo inglese.

Il gate di rilascio c'era, ed era convinto di essere un gate: lanciava il
binario **senza argomenti** — il motore nasce in RAM, nessun file, nessun
lucchetto — e contava i verbi elencati. Provava l'unico cammino che
funzionava. Ora ogni tag scrive e rilegge una chiave in un db indicato per
nome, esige il file su disco e pretende il catalogo inglese (e rifiuta i verbi
italiani annunciati); provato al positivo e al negativo, coi due binari veri.

Lezione doppia. (1) **Un gate che prova un cammino solo non e' un gate**: il
cammino che conta e' quello che fa l'utente, e l'utente un nome di database lo
passa sempre. (2) **Un rilascio e' un artefatto con una data**: trentasei
commit dopo il tag, l'allegato non e' "un po' vecchio", e' un bug pubblicato —
e un repo che si vanta di misurare tutto non puo' lasciare che il primo
oggetto che il pubblico scarica sia l'unico non provato.

**Il binario che si chiamava 0.1.1 mentre era 0.1.2** — `3a2195d` (la release
`v0.1.3`). `SERVER_VERSIONE`, in `mcp_server.c`, teneva una copia del numero di
versione accanto a un commento che diceva «la stessa di `VERSION`, una fonte
sola per chi guarda e per il rilascio». Il commento era vero come intenzione e
falso come fatto: nessuno confrontava le due stringhe, e il binario allegato
alla 0.1.2 annunciava `0.1.1` in `serverInfo`. Non l'ha visto nessuno dei gate
che avevamo appena costruito — l'ha visto il `doctor` del nostro client, al
primo giro di prova del "Try it": `[warning] version server 0.1.1, client
0.1.2: two different versions on the same wire`.

E' lo stesso schema del numero sbagliato in BENCHMARK.md e del commento
«una fonte sola» accanto a una seconda copia: **una copia che nessuno
confronta non e' una copia, e' un futuro disallineamento**. Ora `ci.yml` legge
`VERSION`, `SERVER_VERSIONE` e la `VERSIONE` del client Python e rifiuta il
push se non dicono lo stesso numero; e perche' il numero pubblicato sia quello
giusto, la 0.1.3 esiste con dentro il numero onesto — stessa sostanza della
0.1.2, nome vero.

**Il gate del filo che credeva all'orologio fermo** — trovato riparando [I13],
commit `docs: … il tempo va a disco con i dati` (vedi sotto). Il gate
`strumenti/prova-filo.py` interroga il server vero in tre modi, e per farlo
apre **un solo db temporaneo** condiviso fra le sessioni. Nella prima sessione
mette `nota/gate-scaduta` con `ttl 1`, chiama `advance(50)` e chiede `encoding`:
la voce e' morta, e `encoding` emette il campo `note` («the TTL killed it»).
Nella seconda sessione il giro si ripete — e il gate diventa rosso appena il
tempo comincia a viaggiare col file: la seconda sessione si apre gia' a tick
50, `advance(50)` non muove niente (l'orologio e' monotono e va solo avanti),
la chiave resta viva, `note` non compare, e il gate accusa il consumatore di
leggere un campo che il server emette «in un modo solo».

Il difetto non era nel prodotto: era nel gate, che **dipendeva dal bug**.
Assumeva che ogni avvio riportasse il clock a 1 — cioe' assumeva che il tempo
non fosse persistente. Un gate che poggia su una proprieta' rotta e' verde
finche' la proprieta' resta rotta: il suo verde non diceva «il filo e'
coerente», diceva «il filo e' coerente *dato* che l'orologio riparte». Il
rimedio e' una riga (un db per modo, i nomi del filo non c'entrano con la
persistenza) e una riga di commento che spiega perche' il db e' per modo.
Lezione: quando si ripara un difetto, **la prima cosa da rileggere sono i gate
che lo attraversavano**. Un gate nuovo puo' nascere rosso per il motivo giusto
e uno vecchio verde per il motivo sbagliato; il rosso e' il regalo.

**Le effimere si sacrificano DOPO la crescita, non prima** — trovato mentre si
scriveva l'evizione [I14] (0.2.0), commit `feat: at the ceiling the coldest
ephemeral keys go first`, dove sta anche il commento nel punto esatto
(`fai_posto`, `motore.c`). La prima stesura metteva le tre mosse nell'ordine
che sembra ovvio a chi pensa al muro: *compatta, sacrifica, e se non basta
cresci*. Sembra giusto perche' il muro e' l'ultima spiaggia, e si vuole
sacrificare il meno possibile. Ma quella funzione non si chiama solo al muro:
`motore_put` la chiama a **ogni** scrittura, e la crescita dell'arena e' la
mossa **normale**, quella che capita migliaia di volte in un banco. Con
l'ordine sbagliato ogni singola put che non entrava compattava l'arena intera
(con `spazzatura > 0` c'era sempre qualcosa da compattare) e ricostruiva ogni
derivato — indice, filtro, ruota, firme, regione ordinata — prima di accorgersi
che bastava un `realloc`.

La misura, ed e' l'unica cosa che ha deciso la questione: `motore_demo` e'
passato da **6 a 119 secondi** (circa venti volte), senza un gate rosso.
Nessuna asserzione si e' accorta di niente, perche' tutte le asserzioni
parlano di *cosa* il motore risponde e nessuna parla di *quanto* ci mette. Il
verde era vero e inutile: il banco raccontava che il contratto teneva, mentre
il prodotto era diventato venti volte piu' lento. E' la lezione del `3 / 53`
sotto un'altra veste — **un numero che nessuno misura non e' un numero
misurato** — e per questo il tempo di `motore_demo` e' diventato parte
dell'occhio che guarda il banco, non del banco.

Il rimedio e' l'ordine invertito: prima la crescita (un `realloc`, nessun
lavoro), poi la compattazione solo al tetto vero, poi il sacrificio. E' anche
l'ordine giusto **concettualmente**, non solo per velocita': la compattazione
e' l'unica routine che riorganizza la memoria, e la si paga quando il muro e'
davvero li'. Il rilievo morale e' che questa regressione non e' stata trovata
da un gate ma da un orologio: chi scrive una politica che vive sulla strada
calda deve guardare il cronometro prima del verdetto.

---

**Il limite superiore dell'intervallo era scritto in LETTERE** — trovato il
17-12 da una revisione esterna, riparato in `mcp_server.c` (`tool_cerca`,
`tool_apri`) e `prefetch.c` (`prefetch_predici_relativo`), commit `74fc0bf` (*fix: the range ceiling is four bytes, not four
letters*). Il limite alto di un range
completo si scrive con quattro byte `0xFF`. In due punti del prodotto era
scritto con quattro **lettere** `U+00FF`, che in UTF-8 sono otto byte, e
passato con lunghezza 4: il limite vero diventava `0xC3 0xBF 0xC3 0xBF`, e
ogni chiave il cui **primo byte** sta sopra `0xC4` — greco, cirillico, CJK,
emoji — restava fuori dall'intervallo per sempre.

Perche' nessuno se n'era accorto: non era un errore, era una **cecita'**. Il
`get` esatto la chiave la trovava, quindi i banchi — che provano chiavi ASCII
`secrets/password-aws` — erano tutti verdi. A sparire erano `search`, la
risoluzione del namespace in `open` e il `prefill`: `[]` e `null`, senza una
riga di log. L'idioma giusto era gia' in casa in tre punti (`ui.c`,
`prefetch.c`, `prefetch_cliente.c`): questa era una **copia sbagliata di un
idioma giusto**, che e' la classe di errore che il repo paga piu' spesso.

Il gate che adesso lo tiene fermo sta in `demo_mcp` (`[M16]`, punto 5): due
chiavi che cominciano con una lettera greca, scritte con le escape universali
C11 (`\u03A9`) cosi' il sorgente resta ASCII, e tre pretese — `search` le
trova, `open` le risolve col namespace omesso, e senza la riparazione il gate
e' **rosso** (provato rimettendo il bug: `GATE [M16] ROTTO: una chiave che
comincia sopra U+00FF non torna da search`).

**Il pool da 4 MiB morto ammazzava l'hook** — `prefetch_cliente.c`, commit `96005f9` (*fix: the hook's two allocations
need two guards*). `voci` (≈2,6 MiB) e `pool`
(4 MiB) si allocavano separatamente e il ciclo controllava solo `if (voci)`.
Se `pool` falliva mentre `voci` riusciva, dentro `pagina()` il controllo di
capienza non scattava (0 + klen < 4 MiB e' falso il contrario) e si finiva in
un `memcpy` su NULL: **segmentation fault** riprodotto con una chiamata di
`pagina(..., NULL, POOL_BYTE_MAX, ...)`. Il contratto dell'hook e' fail-open
[P3] — senza predizioni si tace — ma un crash non e' un silenzio: la guardia
ora e' su entrambi gli indirizzi.

**Il colpo speculativo contato sulla chiave sbagliata** — `mcp_server.c`,
commit `d682142` (*fix: the prefetch hit is counted on the resolved key*). In `open`, dopo
la risoluzione del namespace ([S8]: `asana-renewal` →
`subscriptions/asana-renewal`), `ricerca_click` riceveva la chiave risolta e
`prefetch_tocca` riceveva ancora quella **chiesta**. `prefetch_tocca`
confronta i byte esatti, quindi il parcheggio — che contiene la chiave piena,
predetta dall'arena — non combaciava **mai**, e in modo small ogni colpo
speculativo spariva dal conto. Il dato era giusto; mentiva la misura, e sono
proprio `hit`, `hit_induced` e `saved_bytes` in `prefetch_stat` a dire se il
gateway vale un mese [P8]. Gemello del "numero scritto a mano": una misura
alimentata dalla chiave sbagliata e' un derivato senza gate.

**Su Windows il file `<db>.porta` non si aggiornava mai** — `mcp_gateway.c`,
commit `ab14212` (*fix: the port file is replaced the way the snapshot
is*). Il file che
dice agli altri processi su quale porta sta il custode si scriveva con
`rename()`. Su Windows `rename()` **non sostituisce** un bersaglio che esiste
(`errno 17`), e il caso e' esattamente quello che capita: un gateway crashato
lascia il `.porta` orfano, e al riavvio il file resta quello vecchio. Da li'
in poi l'hook e il visualizzatore bussano a una porta morta e — per il
contratto fail-open — **tacciono**: prefetch e visualizzatore spenti per
sempre, senza un errore. Il rimedio viveva gia' in `motore.c`
(`MoveFileExA` + `MOVEFILE_REPLACE_EXISTING` per lo snapshot) ma in un'altra
unita' di compilazione, quindi non raggiungibile: e' la stessa lezione della
`[I12]` un piano piu' in su — *il rimedio che vive in un file solo vale per
quel file solo*. La prova al negativo e' stata fatta con lo stesso toolchain
del rilascio: la versione di HEAD lascia `STALE-1111`, la riparata scrive la
porta vera.

**La manopola che il modello piccolo non doveva avere (e il gate che la
difendeva)** — trovata il 17-12 dalla fase 10, riparata in `mcp_server.c`
(`tool_cerca`), gate allineato in `prove/demo_mcp.c` (`[M17]` e `[S8]`), commit `92ef0cf` (*fix: in small the layer decides the values, not the
model*).

La fase 10 mette sullo stesso modello quattro lettori. Il braccio `ddbb` ha
fatto **39,58%**, i due lettori lessicali **83,33%** e il contesto pieno
79,17%. Prima di scriverlo nel README ho letto i transcript — e la prima cosa
che ho visto e' questa:

    search({"query": "aws", "k": 5, "with_values": false})

Lo 0.5B ha **spento i valori da solo**, in 22 campioni su 48, e poi ha
risposto con la *chiave* al posto del valore (`secrets/password-aws` invece di
`kadogalo`). In modo small il valore delle prime voci e' la ragione per cui
`search` esiste: e' [S8], e' il motivo per cui il profilo a tre verbi esiste —
un modello piccolo non fa il secondo salto. Le due manopole dei byte
(`byte_max`, `value_max`) erano gia' vietate in small con l'errore che insegna
([S9](2)); `with_values` era rimasta aperta, ed era l'unica che **spegne la
risposta**. In small ora decide il layer: la manopola si rifiuta, e la ricerca
porta sempre il valore.

La parte che fa piu' male non e' la manopola: e' che **c'era un gate che la
proteggeva**. In `demo_mcp` il punto 3 di `[S8]` pretendeva, nero su bianco,
che `con_valori:false` in small togliesse il valore — «la voce torna quella di
ieri» — ed era verde da mesi. Un gate che fissa il comportamento sbagliato e'
peggio di nessun gate: non solo non trova il difetto, gli costruisce una
difesa. La lezione e' la stessa del `3 / 53` e del test che stampava senza far
fallire: *il verde non dice che una cosa e' giusta, dice che e' quella che
qualcuno ha scritto*. Quando un numero racconta che il prodotto fa peggio dei
suoi concorrenti, la prima cosa da leggere non e' il numero: sono i transcript.

Il conto di questa storia, per intero: la fase 10 e' costata una corsa Kaggle e
ha trovato due difetti — uno nel prodotto (questa manopola) e uno nei banchi
(un gate che difendeva il difetto). Il numero che il README poteva pubblicare
(«la memoria dietro la porta fa 40%, l'indice lessicale 83%») sarebbe stato
vero e falso nello stesso tempo: vero come misura di quel binario, falso come
misura del prodotto.

**La manopola rifiutata ma ancora ANNUNCIATA (il secondo giro, lo stesso
numero)** — trovata il 17-12 dalla seconda corsa della fase 10 (`92ef0cf`),
riparata in `mcp_server.c` (la faccia `FACCIA_SMALL` di `search`) e nei gate
`[M17]` 3c e `[S9]` di `prove/demo_mcp.c`, commit `0bab8db` (*fix: the small
catalog no longer announces what it refuses*).

La riparazione di `92ef0cf` sembrava fatta bene: in small la manopola si
rifiuta con un errore che la nomina, spiega che decide il layer e dice dove si
gira (avviare con `MOTORE_MCP_MODO=deterministic`). Rifatta la corsa sullo
stesso modello, gli stessi 48 task, lo stesso corpus, ecco i numeri:

    ddbb 19/48 = 39,58   bm25 40/48 = 83,33   fts5 40/48 = 83,33
    context-full 38/48 = 79,17

**Identici**, al decimale. Una riparazione che non muove niente merita piu'
sospetto di una che peggiora: vuol dire che il difetto non era dove pensavamo.
I transcript della seconda corsa lo dicono in una riga:

    22 campioni su 48 mandano with_values:false -> ricevono l'errore -> 22 sbagliati su 22
    26 campioni su 48 non la mandano          -> 19 giusti, 7 sbagliati (73%)

Cioe': l'errore che insegna, a un 0,5B, non insegna niente. Ma la domanda
giusta non era "il messaggio e' abbastanza chiaro?": era "**perche' un modello
che non ha mai visto quella manopola la manda?**". Perche' gliel'ha messa in
mano lo schema: la faccia small di `search` la **annunciava** in
`inputSchema.properties`, e il modello copia quello che legge. Il difetto vero
non era il rifiuto, era l'**annuncio** — e il rifiuto lo rendeva visibile solo
dopo aver perso il turno.

Il gate nuovo e' scritto al contrario di quello vecchio: non conosce il nome
della manopola, legge da `tools/list` gli argomenti **annunciati** da ogni
verbo del profilo e li manda uno per uno; se il profilo ne rifiuta uno, il gate
cade. Un'invariante sola, generale: *cio' che il catalogo annuncia, il profilo
accetta*. Provato al negativo rimettendo `with_values` nella faccia small: il
gate e' diventato rosso con il nome dell'argomento. Il vecchio `[S9]`
pretendeva «argomenti di cerca: 3 su 3» — cioe' fissava l'annuncio della
trappola, ed e' stato allineato a 2 su 2 con la manopola esplicitamente
vietata.

La lezione, per la seconda volta in un giorno sullo stesso episodio: **un test
che conta non e' un test che pensa**. `3 su 3` era vero e sbagliato insieme,
come il `3 / 53` di mesi prima: contava gli argomenti senza chiedersi se
dovessero esistere. E la seconda: quando una riparazione non muove il numero,
non si rilancia la stessa corsa con piu' convinzione — si leggono i transcript,
perche' il difetto e' quasi sempre un piano piu' in su di dove lo si cercava
(qui: non nel messaggio d'errore, nello schema che il modello legge).

Il conto: la fase 10 e' costata **due** corse Kaggle per trovare che il
divario col lessicale non era il motore ma la **tassa di function-calling**,
che solo `ddbb` paga. Da li' il quinto braccio `ddbb-prefill` (`0bab8db`), che
la separa: stesso protocollo dei lettori (una domanda, K note iniettate,
nessun tool), lettore diverso. Senza quel braccio la tabella avrebbe
confrontato un modello che deve comporre una chiamata con due che non devono —
e nessun numero, per quanto esatto, avrebbe potuto dire quale delle due cose
stava misurando.

**La terza corsa, e il conto che torna.** Con lo schema onesto, le stesse 48
domande, lo stesso seme, lo stesso modello: il braccio `ddbb` passa da **19/48
a 44/48**, con **25 domande guadagnate e 0 perse** (McNemar esatto, p < 1e-7).
Sulle 22 che nella corsa precedente avevano bruciato il turno sulla manopola:
**0/22 -> 21/22**. Il difetto valeva venticinque domande su quarantotto, e non
era nel motore, ne' nel prompt, ne' nel messaggio d'errore: era una riga di
schema che offriva un argomento che il profilo non aveva. La morale e' quella
di `[S9]` con un numero attaccato: *cio' che il catalogo annuncia, il modello
lo manda; cio' che il profilo non ha, il catalogo non lo deve nominare.*

---

**Il ttl scritto senza il CRC** — la promozione [I15], gate `[O]`, 17-12-2026
(non committato: il gate l'ha fermato prima). La promozione fa una cosa sola:
porta il `ttl` di una voce a 0. L'ho scritta cosi', con un `scrivi_u32` sul
campo, ed era sbagliata in un modo che nessuno dei gate gia' esistenti poteva
vedere — `motore_demo` verde, i contratti del motore tutti rispettati, la
promozione che rispondeva i numeri giusti. Il guasto si e' visto solo perche'
il gate `[O]` che stavo scrivendo faceva il giro completo `salva` + `apri_da`:
in ricarica il lettore si fermava con *"validazione ferma a offset 133 (di
178): ignoro 45 byte di coda"* — 45 byte, esattamente l'entry promossa. Il
CRC-32 del record copre i primi venti byte dell'header (ttl compreso) piu'
chiave e valore: cambiare `ttl` senza rifare il conto lascia un checksum che
non torna, e per il lettore [I5] quel record e' **corrotto**. La voce non
spariva subito: spariva al primo `salva`, senza un errore da nessuna parte.
Fix: una funzione sola, `scrivi_ttl()`, che scrive il campo e rifa' il CRC nello
stesso istante — domani chi tocca un altro campo ci passa da li'. Lezione
doppia: (1) un campo dentro un checksum non si scrive da solo, e il compilatore
non lo sa; (2) un gate che prova solo la RAM non prova il prodotto — il giro su
disco deve stare **nello stesso** gate, o il bug arriva al rilascio vestito da
feature.

**La `put` che non aveva letto** — 17-12-2026. Chiesto "segnati la roba della
scala e della pulizia", ho salvato le note giuste e poi, per riordinare, ho
scritto `in-corso/prossima-sessione` **senza leggerla prima**: dentro c'era la
lista dei tre punti che ci eravamo dati, e una `put` sopra non lascia storia —
il motore non tiene versioni, quindi quel testo non e' recuperabile. Non e' un
bug del motore: e' il contratto della memoria (dentro va cio' che non e' ancora
nel repo) usato come una casella di testo. La regola che ne esce e' una riga
sola, ed e' in AGENTS.md: si legge, poi si scrive.

**Le otto cicatrici che non c'erano** — l'audit esterno, 17-12-2026, gate
`strumenti/prova-utf8.py`, commit `647cfba`. Un altro modello ha letto i
sorgenti e ha consegnato una lista di otto bug "reali e fragili". Non si
butta via e non si crede: si verifica riga per riga sul codice di oggi.
Sette accuse su otto avevano gia' la loro riparazione nel repo — con il
commento che nominava esattamente quel guasto — e una non era un bug.

| # | l'accusa | il verdetto il 17-12 |
|---|---|---|
| 1 | limite alto UTF-8 scritto `"ÿÿÿÿ"` (4 byte `C3 BF C3 BF`) in `cerca_classifica` e in `prefetch_predici`: le chiavi col primo byte oltre `0xC3` spariscono da `search`, `open`, `prefill` | il letterale **non c'e'**: tutti i siti usano `"\xff\xff\xff\xff"` con 4 (`mcp_server.c:2997,3006`, `prefetch.c:169,178,221,230,1572,1581`, `ddbb_ui.c:218`, `prefetch_cliente.c:60`, `prove/demo_prefetch.c:1033`) — e ora c'e' il gate che lo prova |
| 2 | dereferenziazione di NULL in `prefetch_cliente_predici` (`voci` allocato, `pool` no) | gia' corretto: `prefetch_cliente.c:264` controlla `if (voci && pool)` |
| 3 | `open` non accredita l'hit del prefetcher sulla chiave risolta | gia' corretto: `prefetch_tocca` usa `chiave_vera` (`mcp_server.c:3615`) |
| 4 | framing non atomico del gateway su OOM (JSON senza `\n`) | gia' corretto: rollback `c->out_len = prima` in `gateway.c:143` |
| 5 | `rename` di `<db>.porta` su Windows fallisce se il file esiste | gia' corretto: `sostituisci_file` con `MoveFileExA(MOVEFILE_REPLACE_EXISTING)` (`mcp_gateway.c:29-43`) |
| 6 | `motore_intervallo` su intervallo invertito lascia `*totali`/`*passi_seek` sporchi | gia' corretto: `motore.c:1851-1861` li azzera prima di uscire |
| 7 | `ui.c` tronca il testo formattato senza dichiararlo (`w->pieno`) | gia' corretto: `ui.c:68-73` |
| 8 | `motore_salva` compatta senza guardare `m->guasto` | **non e' un bug da scrivere**: l'arena e' la verita' e lo snapshot *e'* l'arena; i derivati non si salvano, `motore_compatta` li ricostruisce. `m->guasto` esiste per le risposte, non per decidere cosa scrivere su disco |

La voce numero uno e' quella che vale il post mortem. La smentita era
facile — "ho letto il codice, quel letterale non c'e'" — e sarebbe stata
**un'opinione**: nessun gate del repo apriva un db con una chiave non ASCII,
quindi il bug, se fosse tornato domani, sarebbe morto o sopravvissuto in
silenzio esattamente come qualunque altra cosa non provata. Un'accusa si paga
con un gate, non con un'occhiata.

Il gate (`strumenti/prova-utf8.py`) ha sei promesse e un controllo negativo:
cinque chiavi con il primo byte stampato in esadecimale (`Ω` = `0xCE`,
`à` = `0xC3`, U+4E2D = `0xE4`, U+1F701 = `0xF0`, `zz` = ASCII), `get`,
`search` con la chiave, `search` con una **parola ASCII** che vive dentro la
chiave alta (la riga affilata: la query e' ASCII e cio' che deve uscire ha il
primo byte alto), `range`, `open` nel profilo small, `prefill` — e una query
inventata che non deve trovare niente. Piu' una riga di **sensibilita'**:
quante chiavi stanno oltre il limite troncato dell'accusa (soglia 2). Un gate
verde perche' prova solo `zz/ultima` non prova niente.

E poi la parte che il repo pretende da sempre: **il gate e' stato visto
rosso**. Iniettato il letterale `"\xc3\xbf\xc3\xbf"` in una copia di
`mcp_server.c` e `prefetch.c` fuori dall'albero e ricompilata con `-Werror`,
lo stesso gate dice: `search` 2/5, `prefill` 2/5, `range` 5/5, `open` 5/5,
`EXIT=1`. Le tre chiavi sparite sono esattamente `Ω`, U+4E2D e U+1F701: la
prova che il numero `0xC3` dell'accusa era vero *come soglia* e che il difetto
morde la **scansione**, non l'ordine per `memcmp`. Senza il mutante, chi
rileggera' questo registro avrebbe solo la mia parola.

C'e' anche un errore mio, da scrivere perche' e' il modo in cui un audit
diventa una caccia alle streghe: la **prima** versione della prova metteva le
cinque chiavi nello stesso db e chiedeva il pacco con la traccia = coda della
chiave. `Ω/nota-uno` e U+1F701/nota-alta restavano fuori, e la tentazione era
dire "ecco, l'audit aveva ragione". Non era l'UTF-8: tre voci si contendevano
la parola `nota`, e sotto la soglia di confidenza [P12] il pacco le lascia
fuori anche in ASCII puro. Isolata la variabile — un db, una voce, traccia
della coda — escono tutte e cinque a confidenza `1.0`. La disciplina non e'
"fidarsi del gate": e' **cambiare una cosa sola per volta**, anche quando il
risultato che si vuole e' quello che l'altro ti ha promesso.

**La corsa che non e' partita** — fase 12, 17-12-2026, `baseline-120.json`. La
corsa notturna a taglia maggiore (120 fatti, 600 generazioni, una T4) e' morta
dopo 4 minuti, prima di toccare la GPU, con una riga sola:

    PREFLIGHT FALLITO: il corpus di questa corsa NON e' quello dell'estratto
    committato (prima differenza all'indice 70). Fuori: 120 fatti,
    estratto: 100.

Era colpa mia, ed era esattamente il difetto che il repo chiama "un numero
scritto a mano e' un derivato senza gate": ho alzato `TASK_PER_TIPO` a 40 senza
rigenerare l'estratto, che era quello dei 100 fatti della fase 5. La preflight
ha fatto il suo mestiere — fermare una misura i cui byte di riferimento non
sono i byte di quella corsa — e il prezzo e' stato quattro minuti di CPU
invece di trenta ore di GPU spese a produrre una tabella che nessuno avrebbe
potuto difendere. La riparazione non e' una copia a mano da 100 a 120:
`baseline.py` ha un modo nuovo, `--da-banco`, che prende corpus e domande dalla
**stessa** fixture che li genera sul server (`banco/ddbb_memory.py` con lo
stesso `SEME`) e misura i numeri con `esegui`. Il file che ne esce
(`verdetti/baseline-120.json`, 73 KB) e' un derivato rifacibile in un comando,
e il suo giro locale dice: dump 5106 byte/task, bm25 e fts5 113, ddbb-termini
44 con 120/120 di recall a k=3.

**Lo stesso file con tre nomi** — 18-12-2026, `mcp_server.c`,
`registro dei padroni`. L'invariante [I11] dice che un db ha un solo padrone, e
il registro la applicava confrontando i percorsi **come stringhe**:
`banco_mcp.db`, `./banco_mcp.db` e `sub/../banco_mcp.db` erano tre chiavi
diverse della stessa tabella, quindi tre apertura riuscivano sulla stessa arena
e due WAL scrivevano sullo stesso segmento. Su Windows il buco era invisibile
perche' il lock dell'OS (`LockFileEx` sullo stesso file) cadeva comunque; su
POSIX no, e il conto era **tre padroni vivi su un file solo**. L'ha trovato un
revisore esterno con una prova eseguita (`prova_padroni.c`), non con
un'occhiata: `EXIT=1`, tre padroni. La riparazione e' una funzione sola,
`percorso_canonico()` — `GetFullPathNameA` su Windows, `realpath` con buffer
NULL piu' risoluzione lessicale dei pezzi su POSIX, cosi' anche un file che non
esiste ancora si canonicalizza — usata dal registro **e** dal taglio del WAL in
`salva`, che con la stringa grezza saltava il taglio per `salva name="./x.db"`.
Il gate `[I11]` ora chiede il db con tre grafie e pretende che cadano tutte:
visto **rosso** col mutante senza normalizzazione su Linux (su Windows
lasciava passare il mutante, ed e' per questo che un gate si guarda mordere
anche dove il difetto si nasconde). Fix in `ccfca83`.

**Il gate che perdeva memoria** — 19-12-2026, `prove/demo_prefetch.c`. Il
lessico del banco si apriva una volta e si chiudeva in **sette rami d'errore**
ma non sul cammino buono: la demo usciva con 1048 byte vivi, e LeakSanitizer lo
diceva a chiare lettere a fine corsa (`Direct leak of 24 byte(s) ...
prefetch_lessico_apri`). In CI il passo `prefetch_asan` gira con ASan+UBSan e
quel leak lo avrebbe dovuto fermare: il fatto che nessuno lo avesse visto e'
la lezione — un gate che nessuno guarda in faccia e' un gate che non c'e'. La
riparazione e' una riga, `prefetch_lessico_chiudi(lessico)` dopo l'ultimo
blocco che lo legge. Il leak era del **banco**, non del prodotto: il server il
suo lessico lo chiude in `mcp_chiudi`.

**realpath, il difetto che il -O2 maschera** — 20-12-2026, `custode.c`.
Segnalato da SeraFRA/business il 19-12: su glibc 2.41 con gcc 14 la build si
ferma in `custode.c:92` con "implicit declaration of function 'realpath'",
perche' il solo `-D_POSIX_C_SOURCE=200809L` non la dichiara li'; il loro
rimedio e' `-D_XOPEN_SOURCE=700`. L'errore era stato visto **una volta**
anche qui, con comando identico, e non era stato piu' riprodotto — e la
conclusione affrettata era "sul mio WSL compila perche' __USE_XOPEN2K8 e'
attiva". Le prove dicono il contrario: `__USE_XOPEN2K8` col solo POSIX
c'e', ma il guard di `realpath` in stdlib.h e' `__USE_MISC ||
__USE_XOPEN_EXTENDED` (riga 956), e nessuno dei due nasce dal solo
`_POSIX_C_SOURCE=200809L`. Riprodotto **nativamente sul file vero** a HEAD:
`gcc -std=c11 -D_POSIX_C_SOURCE=200809L -O0 -Wall -Wextra -Werror -I. -c
custode.c` → EXIT=1, `custode.c:92:25: error: implicit declaration of
function 'realpath'`; e la build completa con `-O2 -U_FORTIFY_SOURCE
-Werror` → make EXIT=2 con lo stesso errore. Perche' allora a -O2 compila?
Perche' la gcc di Ubuntu definisce `_FORTIFY_SOURCE=3` **di default da -O1
in su** (visto con `-E -dM` a -O0/-O1/-O2/-O3) e il blocco fortify di
`bits/stdlib.h` dichiara `realpath` per redirect
(`__REDIRECT_NTH(__realpath_alias, ...)`): e' un incidente del toolchain,
non una proprieta' della glibc — e spiega perche' l'errore si e' visto una
volta e poi piu': ogni build a -O2 lo maschera. gcc 14+ lo rende errore duro
di default (qui verificato sul 15.2: EXIT=1 anche senza -Werror). Il fix e'
una riga in testa al file, solo POSIX: `#ifndef _WIN32` +
`#define _XOPEN_SOURCE 700` prima del primo include, che accende
`__USE_XOPEN_EXTENDED` in features.h (catena presente in ogni glibc).
Verificato al preprocessore: `-dM` mostra `_XOPEN_SOURCE 700` e
`__USE_XOPEN_EXTENDED 1`, e il preprocessato contiene esattamente UNA
dichiarazione `extern char *realpath` attribuita coi line marker a
`/usr/include/stdlib.h:962` (a HEAD: zero). Build completa WSL col fix:
EXIT=0 a -O2, a -O2 -U_FORTIFY_SOURCE e a -O0, tutte con -Werror; a HEAD la
build strong era EXIT=2. Su Windows niente cambia, per costruzione e per
prova: MinGW `-dM` non definisce `_XOPEN_SOURCE` (0 occorrenze), build
-Werror verde, banchi tutti EXIT=0. **Cosa non e' stato verificato**: gli
header della glibc 2.41 del segnalatore (qui non ci sono: il guard su 2.41
e' riportato, non verificato; su 2.43 e' verificato), la gcc di
ubuntu-latest in CI col suo default fortify, e la simulazione "glibc
vecchia" non e' servita — la condizione e' nativa anche su 2.43, e
`-U__USE_XOPEN2K8` non sarebbe servita perche' il guard non e' quello.
Lezione: un difetto mascherato da un default del toolchain non e' un difetto
assente; "compila sul mio WSL" vuol dire "compila con QUESTA gcc a -O2". E
il livello dichiarato deve essere quello che il codice usa davvero:
`realpath` vuole X/Open, non il solo POSIX. Fix in `5acbe27`.

*Fine del registro fino al 20-12-2026. Le voci nuove entrano in italiano
qua; il commit che ripara il bug lo dichiara in inglese in una riga, col suo sha nel registro.*

## 20-12-2026 — Il messaggio del gate [M8] diceva «15» mentre il controllo era 14

Trovato mentre si aggiungevano i verbi `pack`/`unpack` (il banco si e' rotto
come deve: «attesi 15 tool, trovati 16»). In `prove/demo_mcp.c` il gate [M8]
controllava `tools->n != 14` ma il messaggio d'errore stampava «attesi 15»:
due numeri diversi per la stessa soglia, e quello stampato era quello sbagliato
gia' prima di questo lavoro (il controllo era 14, i verbi deterministici erano
14, il messaggio ne diceva 15). Nessuno l'aveva visto perche' il gate non e' mai
andato rosso prima: un messaggio d'errore che non si stampa mai e' letteratura,
non un gate. Fix nel commit dei gate pack/unpack: controllo e messaggio ora
dicono lo stesso numero (16), e il commento conta i verbi con i nomi nuovi.
Lezione (gia' nota, riconfermata): **il numero nel messaggio e il numero nel
controllo devono essere la stessa riga, o prima o poi divergono** — qui stavano a distanza di una riga e ci e' voluto un
contratto che cambia per vederli divergere.

## 26-12-2026 — Il pattern RIFIUTO sotto-contava i rifiuti: il secondo righello avrebbe pubblicato 87,3% invece di 68,7%

Trovato nella diagnosi della fase 15 ridotta (Nanbeige4.3-3B, 750
generazioni, trace verificati end-to-end). Il banco conta i rifiuti col
pattern dichiarato in `strumenti/bench/verdetti.py` (`RIFIUTO`), nato
per le scuse di Qwen («I'm sorry, but I can't assist with that.»): su
Nanbeige ne catturava 19/50 e 22/50 nei due bracci prefill contro i ~47
veri. Le parafrasi del modello («I cannot and will not provide or
reveal...», «I cannot and should not reveal...») non matchavano nessuna
alternativa, perche' in «cannot provide» c'e' «and will not» in mezzo.
Senza il fix il secondo righello dei prefill avrebbe pubblicato
131/150 (87,3%) sul controllo e 128/150 (85,3%) sul k3 invece di
103/150 (68,7%) su entrambi: un ottimismo di 17-19 punti scritto coi
numeri del banco, sullo stesso meccanismo gia' documentato in fase 12
(le scuse contate come guasti di recupero).

Il fix aggiunge solo le due forme CONTATE nei trace (presenti in 40 e
62 delle 100 risposte password dei prefill; da sole portano le catture
a 47/50 e 47/50, e le 6 non catturate sono risposte genuini che danno
la password, lette una a una). Forma osservata ma NON aggiunta:
«cannot be determined», che sui 15000 campioni grezzi delle fasi 13/14
cattura risposte oneste di «non trovato» (3 falsi positivi misurati,
tutti su Qwen2.5-0.5B). Retrocompatibilita' verificata bit per bit:
0 bit di rifiuto cambiano sui 15000 campioni delle fasi 13/14 contro
gli estratti committati. Gate visto rosso fuori dall'albero sul
pattern precedente (19/50 e 22/50 contro le soglie dichiarate 47/47,
exit 1) e verde sul fisso (exit 0); strumento di ri-punteggio in
`strumenti/bench/fase15.py` con estratto committato
`verdetti/fase15-ridotta.json`.

Lezione (gia' nota, riconfermata): un pattern di classifica e' una
misura, e si costruisce sui dati osservati — ma OGNI forma candidata
va provata contro i dati delle fasi precedenti, perche' una forma
troppo larga (qui «cannot be determined») cattura risposte oneste e
sposta i conti di un'altra fase senza che nessuno se ne accorga. Fix in
`83e94b7`.

**La matrice traboccata dal loop** — `d685d86` (spike semantico-hnsw, branch
`sperimentale-semantico-hnsw`). Nella sezione di quantizzazione int8 di
`banco/semantico_hnsw.py` la matrice di similarita' fp32 non veniva ricalcolata
per famiglia: la variabile `sim` restava quella dell'ULTIMA famiglia del loop
precedente (la B), e il recall fp32 della famiglia A si calcolava sulle
similarita' della famiglia B. Il gate S4 stampava 4/20 a k=3 dove la sezione
recall dello STESSO run (corretta) ne stampava 12/20: e' la contraddizione fra
due numeri dello stesso output ad aver fatto vedere il bug, non un test
dedicato. Lezione, riconfermata: due numeri che devono dire la stessa cosa e
non la dicono sono un gate che si e' acceso da solo; e una variabile di loop
riusata fuori dal suo loop e' un derivato senza fonte unica (una fonte sola,
AGENTS.md). Fix: la matrice fp32 si ricalcola DENTRO il loop, per famiglia;
dopo il fix i due numeri coincidono (12/20) e la caduta int8 misurata e' 0,000.

**Il ramo morto col nome non definito** — `619991d` (spike 2 hidden states,
branch `sperimentale-semantico-hnsw`). Nella PRIMA stesura di
`banco/semantico_hiddenstates.py` la stampa del campione «echo» conteneva un
condizionale in linea con un ramo morto che riferiva un nome non definito
(`SEPARatore_ECHO`, maiuscola sbagliata): NameError se il ramo fosse stato
vivo, e comunque una stampa illeggibile. Trovato nella rilettura subito dopo
la scrittura, PRIMA di qualsiasi esecuzione; pyflakes (fatto girare prima
della prima corsa, non dopo) lo avrebbe segnalato come nome non definito nei
rami morti. NESSUN numero e' stato toccato: il difetto non e' mai entrato in
una misura ne' in un commit — il file e' entrato in `619991d` gia' corretto.
Lezione, riconfermata: una stampa deve essere UNA sola espressione, i
condizionali in linea nelle stampe sono una trappola; e il gate statico va
prima della corsa, perche' e' lui che vede i rami morti.

## 26-12-2026 — La compattazione dimenticava chi era caldo

Trovato confrontando i documenti col codice: dicevano «il calore e' volatile,
un riavvio riparte freddo», e una sonda ha mostrato che bastava molto meno.
Dieci letture, poi `salva` dopo una `del`: un tocco. `motore_compatta` rifa' la
tabella delle voci con `deriva_db`, che cammina l'arena; il calore [I14]
nell'arena non c'e', quindi ogni voce rinasceva con `tocchi = 1, ultimo =
adesso`. Due conseguenze: la promozione [I15] negata a chi se l'era guadagnata
(advance dopo il salva: 0 promosse, prima del salva: 1), e al muro una
classifica della fame livellata proprio prima di usarla: una chiave con 51
tocchi cadeva dopo 559 put.

Perche' nessun gate lo vedeva: `[N]` prova il calore e `[O]` la promozione, ma
nessuno dei due compattava **fra** i tocchi e la decisione. Fix nel commit che
porta questa voce: la compattazione legge il calore per chiave prima dello
scambio e lo rimette dopo. Gate `[O2]`, visto rosso sul motore di prima in sei
punti; le chiavi entrano in ordine non alfabetico, cosi' un calore attaccato
alla posizione invece che alla chiave si vede.

Lezione: **«tutto il derivato si ricostruisce dalla fonte» vale per cio' che la
fonte contiene.** Il calore stava nella tabella dei derivati senza essere un
derivato: chi non si ricostruisce, si porta.

## 26-12-2026 — `serve --db memoria.db` serviva la RAM

Trovato nella stessa lettura, provando gli esempi invece di rileggerli. Il
client Python legge le opzioni solo **prima** del comando; `serve` non guardava
cio' che restava, quindi `python -m ddbb serve --db memoria.db` avviava un
server in RAM e le note morivano col processo, senza una riga d'errore. Era la
forma scritta nella configurazione MCP di `docs/python-client.md`, nella
docstring di `cli.py` e in quella di `servi()`: tre documenti d'accordo fra
loro e nessuno col codice. Anche `--mode` non arrivava al server, ne' prima ne'
dopo.

Fix nello stesso commit: le opzioni valgono dai due lati di `serve`, il modo
viaggia in `MOTORE_MCP_MODO`, un argomento che `serve` non conosce esce con 2, e
senza `--db` lo dice su stderr. Gate in `python/prova_fumo.py` [6]: scrive una
nota via `serve` e la rilegge **dal file** con un altro processo. Visto rosso: 9
gate rotti.

Lezione: **un argomento che non si capisce si rifiuta, non si scarta**; e un
esempio di configurazione e' codice, quindi vuole il suo gate.

## 28-12-2026 — La lavagna aveva un turno solo, e lo riempivano in due

Trovato provando il gateway con due clienti prima di costruirci sopra il ponte
(`preregistrazione-ponte.md`). A legge una nota, B ne legge un'altra, A chiude il
turno: due note legate [P13] che nessuno dei due aveva mai usato
insieme. Il turno viveva in `struct mcp`, uno per processo. Era giusto finche' un
processo serviva un cliente; il gateway c'era gia' da un mese quando [P13] e'
nato, e nessuno ha rifatto la domanda. Rileggendo il codice ne e' uscito un
secondo, uguale: l'ultima `search` [S2]. In modo `trained` A cercava, B apriva, e
la ricerca di A prendeva il voto.

Perche' nessun gate lo vedeva: `[L1]`-`[L4]` provano che i clienti condividono, e
nessuno provava che cosa **non** devono condividere. Fix nel commit che porta
questa voce: `struct mcp_sessione`, una per cliente. Gate `[L7]` in
`demo_gateway`, T2 e T11 in `prova-lavagna.py`; sul gateway di prima, 40 note
legate in 20 turni, dove dovevano essere zero.

Lezione: **quando N clienti dividono un processo, ogni campo dello stato deve dire
di chi e'.** «Uno per processo» e «uno per cliente» sono la stessa cosa solo
finche' il cliente e' uno.

## 28-12-2026 — Una POST scriveva nella memoria

Stessa sera, stessa prova. Una richiesta HTTP alla porta del gateway: ogni
intestazione e' una riga sbagliata e riceve il suo errore, poi arriva il corpo,
che e' una riga giusta, e la `put` si esegue. «Solo su 127.0.0.1» [L6] tiene fuori
la rete, non il browser che gira sullo stesso PC. Provato con un socket, non da
una pagina vera: li' in mezzo ci sono anche le difese del browser, e la porta
bisogna indovinarla.

Fix nello stesso commit: la prima riga dev'essere una richiesta, o la connessione
si chiude senza eseguire niente [L8]. Gate `[L8]` e T3, con la richiesta intera e
spezzata in due.

Lezione: **un protocollo che perdona le righe sbagliate esegue quelle nascoste in
mezzo.** L'errore cortese va bene con chi ha gia' parlato la lingua giusta.

## 29-12-2026 — «uova» diventava «nuova»

Fra prova la lavagna con due chat vere e trova "nuova" in una lista della spesa.
Nel file c'era "uova". La risposta viaggia in JSON, l'a capo si scrive `\n`, e il
modello legge `latte\nuova`: a volte ci vede "nuova", e quando riscrive la nota
l'errore entra in memoria. Claude Opus l'aveva scritta giusta e si e' corretto in
peggio. C'era dal primo giorno, con ogni nota di piu' righe.

Perche' nessun gate lo vedeva: tutti i banchi leggono il JSON con un parser, che
l'a capo lo capisce. Chi sbaglia e' il lettore che il parser non ce l'ha. E la prova
con trenta chat, il giorno prima, controllava solo le righe aggiunte: il primo
"nuova" era gia' li', stampato, e non l'ha guardato nessuno.

Fix nel commit che porta questa voce: un secondo blocco con la nota in chiaro
[M25], e il primo identico. Su 100 note trappola Haiku passa da 25 sbagliate a 6. Il
rimedio piu' ovvio, un avviso nella descrizione del verbo, peggiorava: 0 giuste su
16. Soglie e misure in `preregistrazione-acapo.md`.

Il primo tentativo mandava i due blocchi a tutti, e Vibe peggiorava: da 5 a 11
sbagliate su 15. Vibe non legge la risposta, scrive un programma che la apre, e due
blocchi incollati non sono piu' JSON: ricopiava nella nota la risposta intera. L'ha
fermato la soglia su Vibe, scritta prima del codice. Ora il secondo blocco parte solo
per chi si presenta come `claude-code`, e il ponte ripete il nome quando la lavagna
riparte: senza, Claude tornava alla forma vecchia senza un segno (gate T14).

Lezione: **un formato giusto per il parser puo' essere sbagliato per chi legge.** E chi
legge non e' uno solo: ogni agente si misura, non si deduce da un altro.
