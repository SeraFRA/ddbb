# AGENTS.md — il metodo di collaborazione di questo repo

Per l'AI che ci lavora e per l'umano che la guida. Nasce da dieci capitoli
 di una collaborazione verificata: le regole qui sotto non sono gusti, sono
 cicatrici. Copialo in altri progetti sostituendo la sezione "questo repo
 specificamente": il resto viaggia.

## Il contratto

- L'umano porta la **direzione come metafora o domanda**, mai come specifica.
- L'AI traduce la metafora in **meccanica**: nome della tecnica nel mondo
  reale, matematica, il più piccolo sistema completo che la realizza.
- Il fine è **capire, non ricevere**: ogni scelta si spiega coi suoi numeri.
- L'AI sbaglia come tutti: quando sbaglia, i bug si documentano. La
  credibilità dell'AI è pagata in post mortem, non promessa.

## Le due regole dell'ordine (imparate il 10-12, vedi post mortem)

- **Un ordine che cambia direzione non si ricorda: si cita.** Fermare un
  lavoro, annullare, cancellare, tornare indietro si eseguono solo se la
  frase è nel messaggio più recente e si può **copiare** da lì: una
  citazione si ricopia, non si ricostruisce. Se si ricostruisce è
  un'invenzione, e un'invenzione con le virgolette è peggio di un errore
  senza. Nel dubbio si chiede e si resta fermi: costa un giro, non una
  giornata.
- **Prima di lasciare un ramo, il lavoro non committato va in un commit di
  parcheggio.** Sempre, non quando sembra servire: un `checkout` che
  scarta il working tree non si annulla, e il parcheggio costa un comando.
  Il ramo, poi, non si cancella prima che l'umano abbia visto il merge.

## Il ciclo (per ogni capitolo o funzionalità)

1. **METAFORE** — parti dalla frase dell'umano, riconoscila, chiamala col
   suo nome nel mondo reale (Bitcask, LSM, MinHash, timing wheel...).
2. **MECCANICA** — implementa il più piccolo sistema completo che la
   realizza; il contesto didattico non scusa finestre tagliate.
3. **MISURA** — numeri confrontati con la teoria, sempre; percentili, non
   medie; il dato onesto anche quando smentisce l'idea.
4. **POST MORTEM** — ogni bug trovato si scrive (a) nel punto esatto del
   codice dove viveva, (b) nel registro italiano di
   `didattica/post-mortem.md`, con la storia completa; il commit che lo
   ripara lo dichiara in inglese in una riga, col suo sha nel registro.

## Le regole dei test (indiscutibili)

- **Stampare non è bloccare**: un test che stampa l'errore senza far
  fallire il processo non è un test. EXIT != 0.
- **Il confronto senza soglia non è un gate**: "0 == 0" non è verde.
  Ogni asserzione quantitativa ha una soglia numerata.
- La demo è il **banco di prova**: ogni invariante ha il suo gate, e un
  contratto rotto ferma tutto.
- Prima di pushare: compila pulito, gira il banco, guarda la CI.
  Il warning non commentato non è letteratura: è un bug latente
  (un `-Wall` in questo repo ha trovato un overflow reale prima del run).
- **Anche il modello formale ha il suo gate**: per il formato .ddbp esiste una specifica Lean in formal/ con teoremi su determinismo e rifiuto, e formal/gate/run_gate.py confronta il validatore Lean con l'unpack C su file validi e corrotti (44 confronti, 0 divergenze allo spike del 20-12). Prima di pushare una modifica a verifica_archivio/valida_entry/motore_unpack si lancia quel gate: la prova vale sul modello Lean, il gate tiene insieme modello e C. Non va in CI (toolchain ~500 MB); i limiti dichiarati stanno in docs/formal-verification-spike.md.
- **Un gate che prova un cammino solo non è un gate.** Il rilascio si prova
  come lo prova chi scarica: un database **col suo nome**, scritto e riletto,
  col file che deve nascere su disco — non il binario senza argomenti, che
  gira in RAM ed era l'unico cammino che funzionava (la 0.1.1 è uscita così:
  non apriva una path nuova, e nessuno se ne accorse per 36 commit).
- **Un artefatto con una data è un bug quando il codice gli è corso
  davanti.** Trentasei commit dopo un tag, l'allegato non è "un po'
  vecchio": si ritaglia un rilascio da HEAD prima di raccontarlo a
  qualcuno.
- **Un numero scritto a mano è un derivato senza gate.** Le tabelle dei
  banchi si committano come estratto piccolo (un bit per domanda e per
  braccio) e un gate le ricalcola confrontandole col testo: la
  tracciabilità o si committa o non si promette. In questo repo un `3 / 53`
  sbagliato è sopravvissuto per giorni perché nessuno lo ricalcolava.
- **Anche l'elenco delle eccezioni e' un derivato.** Un gate che urla su
  un dataset sintetico si zittisce dichiarandolo, ma la dichiarazione e'
  una lista scritta a mano: quando il dataset cresce, la lista resta
  indietro e il gate torna rosso **senza che nessuno lo guardi** (il
  passo `igiene del repo` e' rimasto rosso per sette commit il 18-12,
  `815fec0`). Ogni eccezione si stampa a ogni giro **col nome del file e
  quante righe ha saltato**: una lista muta non si vede, una contata si'.

- **Un'accusa si paga con un gate, e il gate si guarda mordere.** La lista
  dei bug di un audit esterno (o di un altro modello) è una lista di
  **ipotesi**: si verifica riga per riga sul codice di oggi, e quando
  l'accusa è "questo letterale non c'è" la risposta non è un'occhiata ma un
  test che lo prova — e che si è visto **rosso** iniettando il difetto in una
  copia dei sorgenti fuori dall'albero. Il 17-12 un audit ha dichiarato che
  `search`/`prefill`/`open` avrebbero escluso le chiavi col primo byte oltre
  `0xC3` (limite alto scritto `"ÿÿÿÿ"` invece di `"\xff\xff\xff\xff"`): il
  letterale non c'era, ma nessun gate apriva un db con chiavi non ASCII,
  quindi la smentita era un'opinione fino a `strumenti/prova-utf8.py` — che
  sul mutante è sceso a 2/5 su `search` e 2/5 su `prefill`, esattamente sulle
  chiavi `Ω`, U+4E2D, U+1F701. Un rosso che non si è mai visto non è un gate; un
  verde che non si è mai visto rosso nemmeno.

## Il codice

- C11 puro, zero dipendenze oltre la stdlib; `-Wall -Wextra -Wpedantic`
  sempre.
- **Il Python misura, non serve**: vive in `banco/` e `strumenti/`, mai nel
  prodotto. Il solo Python che l'utente installa e' il client (`python/`), e
  importa solo la libreria standard. `strumenti/prova-leggerezza.py` lo
  controlla a ogni push (import dall'AST, e le librerie linkate dal binario:
  solo libc/libm/loader); il Python misura, il prodotto e' C.
- **Invariants-first**: le regole contrattuali si scrivono PRIMA del
  codice. Otto trappole catturate a tavolino valgono più di otto run
  di debug; e quando una scappa lo stesso, il contratto dice esattamente
  quale asserzione mancava.
- **Una passeggiata sola**: se per fare una cosa servono due giri sugli
  stessi byte, il primo giro è un bug di progetto — non un'ottimizzazione
  rimandata. L'elenco delle chiavi si chiedeva in due passate d'arena
  (contare, poi copiare): su 20k chiavi **+78/+79%** di passi e una
  `malloc` per chiamata. Ora `prefetch_elenco_chiavi()` fa conto e copia
  nella stessa passeggiata, con una riserva di sessione che cresce a
  potenze di due: a regime una passata e zero allocazioni. Il gate
  `[P15]` legge i passi dal motore (64 passi per 64 chiavi) e si è visto
  **rosso** rimettendo la doppia passata (128).
- **Una fonte di verità**: tutti i dati derivati (indici, filtri, firme)
  si ricostruiscono da una fonte sola, con una funzione di derivazione
  sola. Nessun derivato contiene puntatori: solo offset.
- **I nomi sul filo sono un derivato anche loro**: verbi, argomenti e chiavi
  di payload del protocollo vivono in `filo.h` (`FILO_V_*`, `FILO_A_*`,
  `FILO_K_*`) e il prodotto li usa da lì — server e consumatori insieme. I
  banchi (`prove/`) restano a letterali di proposito: sono il cliente
  esterno, e il loro mestiere è rompersi se il contratto cambia. Un
  letterale in un consumatore di prodotto è un bug, e lo dice
  `strumenti/prova-filo.py`, che confronta le costanti con le risposte del
  server vero.
- **Morte atomica**: ogni cammino che invalida uno stato lo marca e lo
  conta nello stesso istante, in una sola funzione. Chi risponde paga
  un controllo solo.
- **Un idioma che vive in casa si cita, non si ricorda.** Il limite
  superiore di un intervallo a pieno range è **quattro byte** `\xff`, e
  l'idioma sta in `ui.c`, `prefetch.c` e `prefetch_cliente.c`. Scritto come
  quattro *lettere* `U+00FF` e passato con lunghezza 4, il limite diventa
  `0xC3 0xBF 0xC3 0xBF` e ogni chiave che comincia sopra U+00FF (greco,
  cirillico, CJK, emoji) sparisce da `search` e da `open` **senza un errore**:
  `[]` e `null`, col `get` esatto che la trova. Successo il 17-12 (post
  mortem): il gate in `demo_mcp` `[M16]` punto 5 lo tiene fermo con due chiavi
  greche scritte in escape C11.
- L'orologio è del chiamante: niente tempo da muro dentro le decisioni.
  Lo stesso vale per il **lessico**: il ponte dei tipi si DEDUCE dalla forma
  (`renew` dentro `renewal`; la casa di una chiave è il suo primo segmento),
  ma una **traduzione** non si deduce da niente, ed è una decisione di chi
  conosce la propria memoria. Fino al 18-12 quella decisione era una tabella
  scritta a mano dentro `prefetch.c` — tre famiglie, esattamente quelle del
  banco — e accanto, in `copertura_e_servizio`, tre namespace saltati per nome,
  gli stessi tre. Il cablaggio sulla fixture, invisibile a chi leggeva i numeri.
  Ora è il lessico del chiamante (`prefetch_lessico_*`, `MOTORE_LESSICO`) e il
  prodotto, senza dichiarazione, usa il ponte dedotto. Misurato: dedotto 14/20
  sul banco, col lessico del banco 20/20 (la differenza è la traduzione, sei
  casi); sui namespace mai tarati 10/10 in entrambi i modi, con la sola
  differenza della confidenza minima (0,779 contro 0,565). La lezione:
  **ciò che si deduce si deduce, ciò che è una decisione la dichiara chi
  chiama** — e un elenco scritto a mano dentro il motore è la fixture che si
  misura addosso.
- Il formato su disco è un contratto: si cambia solo con un loader che
  legge entrambe le versioni.

## L'onestà come API

- Confidenze dichiarate; ambiguità dichiarata (gruppo dei pari-merito
  invece di fingere certezza); silenzio invece d'invenzione; il "forse"
  del filtro distinto dal "no" dell'indice.
- I limiti si dichiarano in testa al file, non si scoprono in produzione.
- **Prima di accusare il lettore, guarda come ha sbagliato il modello — e
  conta la tipologia in un bit.** La fase 12 ha fatto sembrare
  `ddbb-prefill` il peggiore dei cinque bracci a 1,5B (71,67%, 34 sbagliate):
  33 di quelle erano **scuse** («I'm sorry, but I can't assist with that.»)
  con la nota giusta davanti — una riga `secrets/password-…: valore` sembra
  una credenziale rubata. Il guardrail del modello stava per essere
  raccontato come un guasto del recupero. L'errore ha un nome, e se il nome
  non sta nel dato non è un numero: `verdetti.py` estrae un bit di rifiuto
  per domanda e per braccio, e la colonna «of which apologies» è un gate.

- Le decisioni su cosa NON entra sono parte del progetto (l'obitorio):
  una tecnica esclusa col motivo scritto vale quanto una inclusa.

## Questo repo specificamente

- **Lingua**: italiano ovunque — commenti, output dei demo, racconto
  (`didattica/README.md`) e registro dei post mortem
  (`didattica/post-mortem.md`). IN INGLESE due sole cose, quelle che
  vede chi arriva da fuori: i **commit** (compatti: soggetto + poche
  righe, niente citazioni interne) e la **faccia** `README.md`
  (TL;DR, comandi, numeri).
- `didattica/database.c` è il **fossile**: i suoi bug sono didattici, NON
  si toccano.
- I `didattica/database_*.c` sono il **corpus storico** (la cartella è il
  percorso educativo, separato dal prodotto): non si riscrivono; il
  lavoro nuovo va nel motore (`motore.h` + `motore.c` + `prove/demo_motore.c`).
- Build: `make` su Linux, `mingw32-make` su Windows/MSYS2. Banco di prova:
  `./motore_demo` (e ogni capitolo gira da sé, gate incluso). La CI
  ricompila e fa correre tutto a ogni push — con `-Werror` (un warning
  è un bug latente) e il collaudo del motore sotto ASan+UBSan.
- Una workflow si VALIDA col parser prima del push
  (`python -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))"`)
  — un due-punti non quotato dentro uno `name:` non fa partire NESSUN
  run: il repo dice "invalid workflow file" e il log manca del tutto,
  perché non esiste nemmeno. (È successo, una volta, qui.)
- Commit: in INGLESE, compatti (soggetto + poche righe quando servono,
  niente post mortem estesi né citazioni nostre — la storia profonda va
  in italiano in `didattica/post-mortem.md`); trailer standard
  `Generated by Mistral Vibe.` + `Co-Authored-By: Mistral Vibe <vibe@mistral.ai>`
  quando lavora Vibe; quando lavora Claude Code vale la sua firma,
  `Co-Authored-By: Claude <modello>` col suo indirizzo no-reply e la riga
  `Claude-Session:` (deciso dall'umano il 26-12-2026).
- **Gate caratteri** prima di ogni commit (le mani veloci scrivono
  alfabeti impossibili; qui è successo quattro volte, l'ultima in
  arabo dentro un messaggio — motivo per cui il gate è una WHITELIST:
  una blacklist è sempre in ritardo sull'alfabeto successivo.
  Permesso solo: latino esteso, greco, punteggiatura, frecce,
  matematica, euro). Il `next if -B $f` è la riga che salta i file
  binari: da quando il repo ha le immagini del marchio, un gate che
  legge tutto è un gate che muore su un PNG ("Malformed UTF-8,
  fatal") — e muore **prima** di dire PULITO, che è peggio di un
  falso negativo perché sembra un problema di contenuto:

  ```bash
  perl -CSD -e 'my $h=0; for my $f (@ARGV) { next if -B $f; open my $F,"<",$f or next;
    my $n=0; while(<$F>){$n++; utf8::decode($_);
      while(/([^\x00-\x7F])/g){ my $c=$1;
        unless($c =~ /^[\x{00A0}-\x{00FF}\x{00C0}-\x{024F}\x{0370}-\x{03FF}\x{2010}-\x{2027}\x{2190}-\x{21FF}\x{2200}-\x{22FF}\x{20AC}]$/){
          print "$f:$n: U+" . sprintf("%04X", ord($c)) . "\n"; $h++; } } } }
    print $h==0?"PULITO\n":"FALLITO $h\n";' $(git ls-files)
  ```

- Su Windows il Device Guard può bloccare le exe appena compilate nella
  cartella del progetto (exit 126): attendere alcuni secondi, o compilare
  fuori dalla cartella.
- **Il connettore MCP vive dentro un binario che stai usando**, quindi
  `make mcp_server` mentre Vibe gira muore dal linker (`ld returned 5`):
  il file è mappato dai due processi vivi (`motore` e `motore-mamma`).
  L'aggiornamento a caldo è una rinomina, che Windows concede anche a
  un'immagine in esecuzione: compila su un nome nuovo
  (`gcc … -o mcp_server_nuovo.exe …`), `mv mcp_server.exe
  mcp_server_vecchio.exe`, `mv mcp_server_nuovo.exe mcp_server.exe`, e
  il connettore carica la build nuova al prossimo avvio dell'app — non
  prima, perché i processi vivi tengono l'immagine vecchia. Il
  `mcp_server_vecchio.exe` si cancella dopo il riavvio. La `config.toml`
  del connettore non si tocca: punta al nome, non al contenuto.
- **`make clean` cancella anche il connettore.** Il target fa
  `rm -f *.exe`: su Windows il file in esecuzione non si può sovrascrivere
  ma *si può cancellare*, e il processo vivo continua a girare
  sull'immagine che non c'è più — tutto funziona finché non riavvii
  Vibe, e allora il connettore non trova più il suo binario. Successo il
  17-12 mentre si puliva l'albero: ricompilato `mcp_server.exe` subito
  dopo. Chi lancia `clean` mentre lavora qui ricompila il server nello
  stesso comando.
- **L'hook `pre_agent`** (`.vibe/hooks.toml` → `prefetch_hook`, capitolo 12)
  gira a ogni turno e parla col motore: se si rompe `prefetch.c`, l'hook
  tace (fail-open, per contratto) ma `demo_prefetch` in CI diventa rosso.
  Lo staging (`*.prefetch`) è un derivato: gitignored, mai nel repo.
- **La memoria di lavoro** vive nel motore via MCP (server `motore`,
  file `memoria.db` + il suo segmento `memoria.db.wal`, gitignored:
  dal capitolo 13 ogni put è inchiostrata nel WAL e sopravvive al
  crash anche senza `salva`). Un db ha **un solo padrone [I11]**:
  chi apre un file già posseduto esce ad alta voce (due padroni vivi
  = due WAL che si scrivono addosso, corruzione silenziosa); il
  lucchetto è `<db>.lock`, gitignored, e tocca solo i padroni —
  l'hook pre_agent legge sempre. Finché non esiste il gateway a
  server unico, la seconda chat viva sullo stesso db è un errore
  dichiarato, non un bug taciuto. **Un file ha una sola grafia**: il
  registro [I11] e il taglio del WAL in `salva` passano da
  `percorso_canonico()`, perché `./x.db`, `sub/../x.db` e `.//./x.db`
  sono lo stesso file e confrontarli come stringhe lasciava aprire tre
  padroni sulla stessa arena (visto rosso su Linux con la
  normalizzazione spenta; su Windows il lock dell'OS maschera il buco).
  Il repo è la verità durevole e la
  memoria NON la duplica: dentro va ciò che non è ancora nel repo —
  lavori in corso, scoperte non scritte, decisioni in bilico. La morte
  è esplicita: quando una cosa entra nel repo (commit), la voce si
  cancella con `del`. L'orologio della memoria viaggia col file: dal
  formato PDB2 [I13] lo snapshot porta il tick a cui è stato scritto, e
  riaprendo non si torna indietro (il motore parte dal più avanzato fra
  il tick chiesto e quello del file, e lo dichiara su stderr). Resta
  però FERMO nella pratica: il connettore passa sempre tick 1 e nessuno
  chiama `advance`, quindi il TTL contato in sessioni resta
  nell'obitorio — ora però è realizzabile, perché il tick sopravvive al
  riavvio: manca solo chi lo fa avanzare.
  Chiavi a namespace (`in-corso/...`, `nota/...`): l'intervallo le
  lista per prefisso. Dopo scritture che pesano: `salva`. L'onestà è
  quella del motore: confidenza dichiarata, silenzio invece di
  invenzione.
- **Il muro dell'arena è una politica, non un errore** [I14]
  (0.2.0): il tetto si conta in **byte** (`CAPACITA_MAX`, 256 MiB), non in
  chiavi — 65536 è quante ne guardano `search`, la risoluzione di `open` e
  il prefetcher, e oltre quel numero una chiave c'è ma nessuna ricerca la
  nomina. Al tetto il motore prima compatta, poi sacrifica
  le voci **effimere** più fredde — campione di 16 con cursore che gira,
  così la put al muro resta O(1) — e solo se non c'è nulla da
  sacrificare torna `MOTORE_ERR_PIENO`. Le immortali (ttl 0) non si
  toccano mai senza avviso: sono il registro durevole. Il **calore**
  (tocchi + tick dell'ultimo tocco) vive SOLO in RAM nella tabella
  derivata: il formato su disco non lo porta, un riavvio riparte
  freddo e la politica ricade sull'età (`nato`, che il disco ha). Lo
  azzera anche **ogni compattazione** (`pack`, e `salva` quando c'è
  qualcosa da buttare), perché rifà la tabella: tutte tornano a un tocco,
  e chi vuole la promozione [I15] chiama `advance` prima di `salva`.
  Volatile per scelta, dichiarato nei docs: non è un bug da
  riscoprire ogni volta. Il gate è `[N]` in `prove/demo_motore.c`, e
  si prova al negativo in due modi (ignorando il calore; sacrificando
  le immortali).
- **Il testimone passa al registro durevole** [I15] (0.2.x): una voce
  effimera con almeno `MOTORE_SOGLIA_PROMOZIONE` tocchi (default 3) e
  l'ultimo tocco entro `MOTORE_FINESTRA_PROMOZIONE` tick (default 4096)
  diventa immortale (`ttl` 0) e l'evizione non la tocca più. È una
  funzione PURA dei contatori, non un timer: cavalca `advance`, cioè
  l'unico verbo in cui il chiamante dice che ora è, e chi non avanza non
  promuove nulla — dichiarato, come il TTL. Un solo campo si scrive,
  `ttl`, e si scrive da `scrivi_ttl()` perché il CRC del record lo copre
  (scriverlo da solo fa sparire la chiave al primo `salva`: vedi il post
  mortem del 17-12). Il formato non cambia, quindi la promossa si riapre
  durevole. Il gate è `[O]`, e fa anche il giro su disco: un gate che
  prova solo la RAM non prova il prodotto.
- **L'associazione si apprende dall'uso, non da un modello** [P13]
  (0.2.x): chi si è toccato **nello stesso turno** si accende insieme. Il
  turno lo delimita il chiamante (`prefill` lo chiude), le chiavi **lette**
  da lì (`get`, `open`; le scritture non contano) sono legate a due a due
  (max 8 per turno, entrambe le direzioni),
  il peso dimezza ogni 512 tick e a 20 emivite non accende più. L'attivazione
  **non compete col seme**: [P12] decide il pacco come sempre, poi ogni
  seme porta i suoi compagni con `confidenza = seme × forza` (≤ 1). Da lì i
  guardiani sono per costruzione: senza semi nessun pacco (turni estranei a
  0 byte), il compagno non scavalca chi l'ha acceso, e deve essere una
  chiave viva adesso. Il grafo vive in RAM (1024 nodi, ~900 KB) e si
  riapprende: **l'hook, processo corto, non lo vede** — i numeri vengono dal
  cammino in-process. Gate `[P13]` in `prove/demo_prefetch.c`. La baseline
  con embedding va misurata nel BANCO e pubblicata anche se dice che perdiamo.
- **L'indice si dimensiona sui dati, e le risposte non lo seguono** [I16]
  (0.2.x): la tabella LSH costava 16 MiB FISSI a ogni apertura — un motore
  vuoto pesava 21,9 MB di Working Set, e l'hook `pre_agent` lo pagava a ogni
  turno. Ora parte a 2^10 bucket per banco (128 KiB) e cresce con la
  capacità dell'arena fino al tetto di prima, ricostruendosi dalle firme (la
  verità, non il layout). Misurato: 21,9 MB → 5,8 MB a db vuoto. Due regole
  l'accompagnano, e sono l'invariante: a parità di confidenza vince la
  **chiave minore** (il contenuto decide, non l'ordine dei bucket) e una voce
  con **zero grammi in comune non è un candidato** (una collisione non è una
  somiglianza: [M4] vietava già di inventare, e il gate
  `strumenti/prova-indice.py` ha pescato 22 risposte a confidenza 0,000). Il
  gate forza le due taglie opposte e si è visto rosso togliendo il filtro.

- **La memoria non è una casella di testo**: prima di una `put` su una
  chiave `in-corso/` si LEGGE. Il motore non tiene versioni, quindi una
  lista sovrascritta non torna (successo il 17-12 su
  `in-corso/prossima-sessione`).

## Replicare altrove

Copia questo file. Tieni intatti contratto, ciclo, regole dei test e
onestà: sono l'ossatura che ha retto un progetto da zero a un motore con
CI verde. Sostituisci solo la sezione "questo repo specificamente". Se
inizia a pesare: parti comunque dal ciclo in quattro mosse — è il minimo
che ha reso "ha spaccato".
