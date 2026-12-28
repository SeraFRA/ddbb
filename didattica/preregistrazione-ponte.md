# Preregistrazione PONTE — una memoria sola per più sessioni

*28 dicembre 2026. Scritta PRIMA del codice. **Approvata dall'umano lo stesso
giorno**, con una richiesta: devono poterci lavorare anche gli agenti di Mistral
Vibe (§6).*

*Se una previsione si rivela sbagliata si aggiunge una riga datata in fondo, non
si riscrive la storia.*

## 1. In breve

La lavagna fra agenti **c'è già**: è il gateway del capitolo 14. Un processo
tiene la memoria e fino a 16 clienti ci parlano insieme. Ma Claude Code oggi non
la usa, perché manca un pezzo:

- Claude Code avvia un programma e gli parla con stdin e stdout;
- il gateway risponde su una porta TCP.

Il pezzo mancante è un **ponte**: un programma piccolo che Claude Code avvia al
posto del server, e che porta le righe alla lavagna e indietro. Se la lavagna è
spenta, la accende.

Prima di costruirlo l'abbiamo provata con due clienti alla volta. Funziona, ma
ha **quattro difetti** che con più sessioni diventano veri (§3). Si riparano
prima di metterci sopra il ponte.

## 2. Il dolore

Un file ha un solo padrone [I11]. È giusto: due padroni si scriverebbero addosso.
Ma il padrone è il server della prima chat aperta, e lo resta anche quando la
chat è ferma. Il 28-12 una chat ferma ha lasciato senza memoria quella nuova, che
ha visto solo «Connection closed».

## 3. Che cosa c'è già, provato oggi

Prove del 28-12, su memorie finte, col gateway compilato da `8ce606f` su Windows.

**Funziona:**

| Prova | Esito |
|---|---|
| A scrive, B legge subito, senza `save` | sì |
| un secondo padrone sullo stesso file | rifiutato |
| cinque gateway avviati insieme | ne resta uno |
| gateway ucciso dopo 20 note, mai salvate | 20 ritrovate su 20 |

**Non va bene:**

1. **I turni si mescolano.** A legge una nota, B ne legge un'altra, e ddbb impara
   che le due vanno insieme (due note legate, dovevano essere zero). Il «turno»
   di [P13] è uno per tutto il server, non uno per cliente. Il prefetch
   proporrebbe a una chat le note dell'altra.
2. **Una lista aggiornata in due perde un pezzo, in silenzio.** A e B leggono
   `base`, A scrive `base +A`, B scrive `base +B`: resta `base +B`, e B riceve
   «scritto». È l'incidente del 17-12 su `in-corso/prossima-sessione`, ma con due
   autori.
3. **Una richiesta HTTP riesce a scrivere.** Il gateway scarta le intestazioni
   come righe sbagliate, poi esegue il corpo. L'abbiamo provato con un socket, non
   con un browser: in teoria potrebbe farlo una pagina web aperta sul PC, se
   indovina la porta.
4. **Il gateway non si spegne mai**, e quando muore lascia il file `<db>.porta`
   con un numero vecchio. Un altro programma potrebbe avere preso quella porta.

**Il prezzo in tempo**, 500 letture di una nota da 1,8 KB:

| | p50 | p99 |
|---|---|---|
| server di oggi | 2,6 ms | 4,0 ms |
| gateway | 3,4 ms | 4,6 ms |

Sono numeri di questo PC, misurati da un cliente in Python. Non si confrontano
coi 12 µs di `BENCHMARK.md`, che sono di un banco in C con cliente e gateway
nello stesso processo. Circa 2 ms non dipendono dalla porta: con la memoria solo
in RAM un `ping` scende da 2,2 a 0,3 ms, e per un `ping` l'unica differenza è la
ricerca del file `.prefetch` a ogni richiesta. È un lavoro a parte.

## 4. Le strade più semplici, e perché non bastano

| Strada | Perché no |
|---|---|
| chiudere a mano le chat ferme | è quello che facciamo oggi, e ce ne dimentichiamo |
| una memoria per chat | non è più una memoria condivisa |
| il server lascia il file quando è fermo | due chat attive insieme restano escluse, e a ogni passaggio si perde ciò che vive in RAM (calore, associazioni) |
| il gateway parla HTTP, senza ponte | Claude Code sa collegarsi a un server HTTP, ma qualcuno deve averlo già acceso; in più, un protocollo nuovo da scrivere in C |
| **il ponte** | un programma piccolo, il filo resta lo stesso |

## 5. La meccanica

**Il nome della tecnica:** un ponte stdio-socket con **avvio al primo cliente**,
come fa `tmux`: il primo che arriva accende il server, l'ultimo che esce lo
spegne.

```
chat 1 -- mcp_bridge --+
chat 2 -- mcp_bridge --+-- mcp_gateway -- memoria.db
chat 3 -- mcp_bridge --+
```

### Il contratto

**Il gateway:**

- **[L7] Un turno per cliente.** Le note lette da A si legano solo con quelle
  lette da A, e l'ultima ricerca di A è solo sua. Il grafo delle associazioni resta uno, di tutti.
- **[L8] La prima riga dev'essere una richiesta valida.** Se non lo è, la
  connessione si chiude e non si esegue niente. Ferma le richieste HTTP. Dopo la
  prima riga buona, una riga rotta riceve un errore come oggi.
- **[L9] L'ultimo spegne la luce.** Col comando `--exit-empty`, usato dal ponte,
  il gateway esce dopo 60 secondi senza clienti e toglie il suo file-porta. Senza
  il comando resta acceso come oggi. Non serve `save`: le note sono nel WAL.
- **[L10] Una scrittura non cancella quella di un altro.** Se la nota è cambiata
  per mano di un altro cliente **dopo** che questo l'ha letta, la `put` è
  rifiutata, e la risposta porta il valore nuovo. L'agente unisce e riscrive. In
  letteratura è il controllo ottimistico della concorrenza.

**Il ponte:**

- **[L11] Porta le righe e basta.** Le risposte sono identiche, byte per byte, a
  quelle del server di oggi. Quando la chat si chiude, il ponte chiude solo la
  sua connessione.
- **[L12] Accende la lavagna se è spenta.** Se due ponti ci provano insieme decide
  il lucchetto [I11]: chi perde si collega a chi ha vinto. Entro 5 secondi o
  risponde, o esce dicendo il motivo.
- **[L13] Sa con chi parla.** Il gateway scrive nel file-porta anche un numero a
  caso, e lo ripete nel saluto. Se non coincide, la porta è di un altro.
- **[L14] Non finge.** Se la lavagna muore a metà di una richiesta, il ponte
  risponde «esito sconosciuto, rileggi», la riaccende e continua. Una scrittura
  non si ripete mai da sola.

Il formato su disco non cambia. `mcp_server` resta com'è, per chi usa una chat
sola.

## 6. Claude Code e Vibe sulla stessa lavagna

Vibe ha costruito la maggior parte di ddbb e continua a lavorarci. Il ponte non
sa chi c'è dall'altra parte: anche Vibe avvia un programma e gli parla con stdin
e stdout, quindi basta cambiare la riga del comando, una per agente. Tre cose
però cambiano, e vanno dette prima:

- **I turni.** Claude Code chiude il turno con `prefill`, a ogni messaggio. Vibe
  usa un programma esterno (`prefetch_hook`) e `prefill` non lo chiama. Con [L7]
  le letture di Vibe non sporcano quelle di Claude; ma finché Vibe non chiama
  `prefill`, dalle sue letture ddbb non impara associazioni. È così anche oggi.
- **L'hook di Vibe** legge il file della memoria. Sulla lavagna va avviato con la
  parola `lavagna`, che esiste già [P10]: chiede le chiavi al gateway.
- **Le memorie oggi sono due**, `memoria.db` di Vibe e `memoria-claude.db`,
  partite uguali il 26-12 e poi diverse. Unirle è una scelta dell'umano, nota per
  nota dove non coincidono: il ponte rende possibile una memoria sola, non decide
  quale.

Con due agenti diversi [L10] conta di più: nessuno dei due sa che cosa sta
scrivendo l'altro.

**Per chi lavora al codice**, Claude o Vibe: questa pagina è il contratto, un
passo di §8 lo fa un agente solo alla volta, e chi comincia lo scrive qui sotto
la tabella dei lavori. Le regole sono quelle di `AGENTS.md` per tutti.

## 7. Le prove e le soglie

**Quanto si passa per caso.** Qui non si indovina, ma un guasto raro può non
farsi vedere: con 60 prove tutte buone si esclude, al 95%, solo un guasto più
frequente del 5%. Con 30 si arriva al 10%. Per questo i numeri sono questi, e non
«provato una volta».

**Il metodo più semplice da battere** è il server di oggi: stesse risposte e
tempi vicini, altrimenti il ponte non conviene.

| | Prova | Soglia |
|---|---|---|
| **T1** | 4 clienti scrivono insieme 250 note a testa, poi il gateway viene ucciso e riaperto | 1000 ritrovate su 1000 |
| **T2** | A e B leggono note diverse, turni alternati | 0 note legate fra loro; almeno 1 fra due note lette dallo stesso cliente |
| **T3** | richiesta HTTP con dentro una `put` | 0 note scritte |
| **T4** | due clienti aggiornano la stessa lista, 200 volte | 0 aggiunte perse; con un cliente solo, 0 rifiuti |
| **T5** | 5 ponti partono insieme a lavagna spenta, 60 volte | 60 su 60: un solo gateway, 5 ponti che rispondono |
| **T6** | il gateway viene ucciso durante una richiesta, 30 volte | 30 su 30: errore dichiarato, poi il ponte risponde di nuovo; 0 scritture ripetute |
| **T7** | file-porta vecchio, con un altro programma su quella porta | il ponte se ne accorge e accende la sua lavagna |
| **T8** | ultimo cliente uscito | gateway spento entro 70 secondi, file-porta tolto |
| **T9** | le stesse 100 richieste al server di oggi e al ponte | risposte identiche, tolto il saluto [L13] |
| **T10** | 500 letture, stesso PC, stesso giro | p50 al massimo **il doppio** del server di oggi, p99 al massimo 20 ms |
| **T11** | in modo `trained`, A cerca e B apre una nota trovata da A | la ricerca di A non riceve il voto; se la apre A, sì |

T11 è stata aggiunta il 28-12 dopo l'approvazione, leggendo il codice per [L7]: è
lo stesso difetto dei turni, sulla memoria dell'ultima ricerca.

Ogni prova si vede **rossa** su una copia col difetto rimesso. T2, T3 e T4 sono
già rosse oggi, sul gateway vero.

**La previsione:** T1 e T9 verdi subito. T10 verde, intorno a 1,5 volte. La più
rischiosa è T6, perché su Windows l'app potrebbe chiudere il gateway insieme alla
chat che l'ha acceso: in quel caso le altre chat devono riaccenderlo da sole.

## 8. L'ordine dei lavori

1. **Il gateway**: [L7], [L8], [L9]. Prove T1, T2, T3, T8, T11. *Claude, 28-12.*
2. **Il ponte**: [L11]-[L14]. Prove T5, T6, T7, T9, T10, T13. *Vibe e Claude, 28-12.*
3. **Le scritture in due**: [L10]. Prova T4. *Vibe, 28-12; prove e revisione Claude.*
4. **Dal vivo, su note inventate** (non più una copia: Vibe manda a Mistral ciò che
   legge): due chat vere insieme, una di Claude Code e una di
   Vibe, 30 collegamenti su 30 riusciti. Solo dopo si passa a `memoria-claude.db`.
   *Claude e fra, 29-12.*

Ci si ferma e si decide insieme dopo ogni passo. Se una soglia è rossa non si va
avanti: si ripara, o si scrive qui perché si rinuncia.

**L'osservazione in corso.** `memoria-claude.db` non cambia collegamento finché il
conteggio di `preregistrazione-recenti.md` non è chiuso (40 ripartenze, o il 31
gennaio 2027). Fino ad allora vale la regola di oggi: una chat alla volta.

## 9. I limiti, prima dei numeri

- **Nessuna password.** Chi può aprire una porta su questo PC può leggere la
  lavagna. [L8] ferma le richieste HTTP, non un programma scritto apposta.
- **L'orologio è di tutti** [L5]: se un cliente fa `advance`, le scadenze
  avanzano per tutti.
- **Il modo è uno**: `deterministic`, `trained` o `small` vale per tutta la
  lavagna.
- **[L10] protegge chi ha letto.** Chi scrive su una nota senza averla letta la
  sostituisce, come oggi. La regola di `AGENTS.md`, leggere prima di scrivere,
  resta.
- **Una chat col server vecchio blocca il ponte**, e viceversa. Il passaggio si fa
  con tutte le chat chiuse.
- **16 clienti al massimo.** Oggi il diciassettesimo viene chiuso senza
  spiegazioni: il ponte dovrà dire il perché.

## 10. L'obitorio

- **Un thread per cliente**: la lentezza qui è del disco e del modello, non
  della fila.
- **Un servizio di Windows sempre acceso**: da installare e da spegnere a mano. La
  lavagna deve vivere quanto le chat.
- **Più PC sulla stessa memoria**: servirebbero rete, password e cifratura. È un
  altro progetto.
- **Unire da soli due versioni di una nota**: ddbb non sa che cosa vuol dire il
  testo. Lo sa l'agente, e [L10] gli dà il valore da unire.

## 11. Esiti

**28-12, passo 1 fatto.** [L7], [L8] e [L9] sono nel gateway, su Windows e Linux.

| | Soglia | Misurato | Gateway di prima |
|---|---|---|---|
| **T1** | 1000 su 1000 | 1000 | 1000 |
| **T2** | 0 fra clienti, almeno 1 nello stesso | 0 e 2 | 40 e 40 |
| **T3** | 0 note scritte | 0 | 2 |
| **T8** | entro 70 secondi | 60,4 | non si spegne |
| **T11** | nessun voto se apre B | nessuno | un voto |

T1 si è vista rossa togliendo la scrittura nel WAL: 0 ritrovate su 1000. In tutto
sei copie col difetto, tutte rosse nella prova giusta. Le prove si rifanno con
`strumenti/prova-lavagna.py`.

**28-12, i tempi del §3 vanno riletti.** Quella sera il PC era lento: più tardi il
banco del gateway ha misurato 0,07 ms in processo e 0,10 attraverso la porta,
dove prima ne segnava circa 3. I 2 ms attribuiti alla ricerca del file
`.prefetch` vanno rimisurati prima di crederci. T10 confronta i due programmi
nello stesso giro, quindi la soglia resta quella.

**28-12, passo 2 fatto.** Il ponte è `mcp_bridge.c`. Il gateway, il file-porta e
le funzioni del cliente li ha scritti Vibe; il ponte e le prove Claude, che ha
riletto anche il resto.

| | Soglia | Windows | Linux |
|---|---|---|---|
| **T5** | 60 su 60 | 60 | 60 |
| **T6** | 30 errori dichiarati, 30 riprese, 0 scritture ripetute | 30, 30, 0 | 30, 30, 0 |
| **T7** | non si fa ingannare | 4 casi su 4 | 4 casi su 4 |
| **T9** | uscita identica | 0 righe diverse su 96 | 0 su 96 |
| **T10** | p50 al massimo 2 volte, p99 al massimo 20 ms | 1,33 e 1,36 volte; 1,4 e 0,6 ms | 1,01 volte; 0,65 ms |

Una prova aggiunta dopo l'approvazione, scrivendo il codice. **T13**: il db in mano
a un `mcp_server`. Il ponte lo dice ed esce, o si collega quando l'altro lo lascia.
L'ha chiesta un rosso mancato: un ponte che provava ad accendere la lavagna una
volta sola passava T5.

Sette copie col difetto rimesso, tutte rosse nella prova giusta. Le prove si
rifanno con `strumenti/prova-ponte.py`.

**Una precauzione senza prova.** Fuori da Windows il gateway ignora SIGPIPE, che lo
spegnerebbe se scrivesse a un cliente appena sparito. Ho provato a farlo succedere
con centinaia di clienti e non è successo: la riga resta, il gate no.

**La previsione:** T10 centrata (1,3 volte). T6 non è stata la più difficile, ma
qui il gateway lo uccide la prova: se l'app di Windows lo chiude insieme alla chat
si vede solo dal vivo, al passo 4.

**28-12, passo 3 fatto.** Il codice di [L10] l'ha scritto Vibe, la prova e la
revisione Claude.

| | Soglia | Misurato | Prima |
|---|---|---|---|
| **T4**, in due | 0 aggiunte perse, 200 giri | 400 su 400, 200 rifiuti | 200 su 400 |
| **T4**, da solo | 0 rifiuti | 0 su 1358 scritture | 0 |

Nei 200 giri i due leggono sempre prima che uno dei due scriva: è il caso peggiore.
In più undici casi uno a uno, e dieci copie col difetto rimesso, tutte rosse. Con un
cliente solo, 40.000 richieste a caso danno le stesse risposte del server di prima,
byte per byte.

**Che cosa conta come letto.** Solo una nota arrivata intera. Chi ha in testa la
versione vecchia e poi vede metà di quella nuova non l'ha letta: se contasse, la
cancellerebbe.

**Un'aggiunta al contratto approvato:** vale anche per `delete`. Cancellare una
lista a cui un altro ha appena aggiunto una riga perde quella riga come una `put`.

**I limiti:** ogni cliente ricorda le ultime 512 note viste, in RAM. Se il gateway
riparte la memoria di chi ha letto che cosa si perde, e finché non si rilegge vale
la regola di prima.

**29-12, passo 4, prima metà: da riga di comando.** Su note inventate, con
`claude -p` e `vibe -p` veri.

| | Soglia | Misurato |
|---|---|---|
| collegamenti, 15 chat di Claude e 15 di Vibe in due file parallele | 30 su 30 | 30 su 30 |
| il gateway acceso da Vibe, che poi esce con un'altra chat collegata, 3 volte | nessuna fissata | ogni volta 1 errore dichiarato (-32001), poi si riprende in 2,1 secondi |

**Vibe chiude il gateway che ha acceso.** Il pacchetto MCP per Python, che Vibe usa,
su Windows mette ogni server in un gruppo che muore tutto insieme (un Job con
KILL_ON_JOB_CLOSE) e non lascia uscire nessuno. È la previsione del §7, sull'agente
che non ci aspettavamo: `claude -p` il gateway lo lascia vivo. Le note non si
perdono e le altre chat lo riaccendono, ma ciò che vive in RAM riparte da zero:
associazioni, calore, chi ha letto che cosa. Succede solo se l'ha acceso Vibe.

**La protezione non corregge gli agenti.** Nelle 30 chat Vibe, senza ragionamento, a
volte ha riscritto nella nota tutta la risposta di `get` invece del solo testo. Tre
righe su 30 alla fine mancavano: due (v00, v02) le ha tolte una chat di Claude
ripulendo quel testo, dopo averlo letto; la terza (v10) non è mai stata scritta,
perché la guardia di Vibe ha negato la `put`. Nessuna è stata persa dalla lavagna. Con
il ragionamento acceso e una richiesta più precisa, 12 chat: 12 righe su 12, nessuna
doppia.

**Prima del conteggio, Vibe da riga di comando non è partito in tre lanci**: due con
"initialize failed: app-server closed", il terzo scaduto senza messaggio letto. Due
erano in un'altra cartella, uno in questa. Nel lancio in questa cartella il ponte non
c'entra per quanto si vede, ma la causa non è nota; poi 25 lanci di fila sono riusciti.

**29-12, passo 4, seconda metà: le due app di Windows, provate da fra.** Una chat
nell'app di Vibe e una in quella di Claude, aperte insieme sulla stessa lista: le tre
righe aggiunte ci sono tutte. Chiudendo Vibe il gateway è morto nello stesso istante;
alla domanda dopo il ponte di Claude l'ha riacceso, senza nessun errore nella chat. I
programmi seguiti per tutta la prova: nessun `mcp_server` avviato da Vibe, le memorie
vere non sono state toccate.

**Una parola cambiata, e non dalla lavagna.** La lista è finita con "nuova" al posto
di "uova". Nel file la parola era giusta: `get` risponde in JSON, dove l'a capo si
scrive `\n`, e `latte\nuova` è stato letto "latte, nuova". L'ha fatto Claude Opus 5.6
nell'app, che aveva scritto "uova" e si è corretto da solo in peggio, e l'aveva già
fatto una chat di Vibe nel giro da 30 (v09), senza che la prova lo notasse: guardava
solo le righe aggiunte. In tutto 2 scritture su 53. Il difetto non è del ponte: è nel
modo in cui il server mostra il testo, e c'era anche prima. Da riparare a parte.
