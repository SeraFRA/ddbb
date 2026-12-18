/*
 * mcp_server.c — il layer MCP: il motore come strumento. CAPITOLO 11.
 *
 * =====================================================================
 * LA METAFORE E LA MECCANICA
 * =====================================================================
 * "L'agente non deve conoscere il motore, deve poterlo chiamare — e
 * ogni risposta deve dichiarare quanto vale." Un server MCP (Model
 * Context Protocol) sopra il motore: l'agente genera le chiamate
 * (costo: token e latenza LLM), il motore esegue in microsecondi
 * (costo: ~zero). L'economia del layer detta TUTTO il design:
 *
 * =====================================================================
 * IL NOME SUL FILO, E IL NOME NELLA STORIA (dalla 0.2)
 * =====================================================================
 * I contratti qui sotto sono scritti con i nomi ITALIANI dei verbi
 * (cerca, chiedi, apri, ...): sono i nomi con cui sono nati, e riscriverli
 * in cinquecento righe di commento non aggiungerebbe una sola garanzia.
 * Sul FILO pero' i nomi canonici sono INGLESI (search, ask, open, ...) ed
 * e' quello che `tools/list` annuncia; l'italiano si accetta in INGRESSO
 * come alias, e gli argomenti seguono la stessa regola (chiave -> key,
 * valore -> value, da/a -> from/to). La tabella completa sta nei docs,
 * insieme alla migrazione 0.1 -> 0.2.
 * Regola: il commento racconta la storia, il `CATALOGO[]` e' il contratto
 * — e quando i due divergono, vince il contratto, perche' e' l'unica cosa
 * che il modello legge.
 *
 * =====================================================================
 * IL CONTRATTO [M1]..[M18] (invariants-first: scritto prima del codice)
 * =====================================================================
 *  [M1] IL FILO E' UN CONTRATTO. Spec MCP 2025-06-18 pinnata nella
 *       risposta initialize; JSON-RPC 2.0, un oggetto per riga su
 *       stdio. Cambiare spec = un server che parla entrambe, come il
 *       disco [I10]. Metodi accettati: initialize, ping, tools/list,
 *       tools/call; le notifiche sono accettate e tacciono.
 *  [M2] MENO ROUND-TRIP POSSIBILE. Ogni tool restituisce tutto cio'
 *       che la chiamata giustifica: chiedi torna chiave E valore E
 *       confidenza (mai solo le chiavi: la seconda chiamata per avere
 *       i valori e' il bug economico); intervallo torna il batch PIU'
 *       il totale oltre il cap; presente e' BATCH (una chiamata, N
 *       verdetti). Ogni risposta e' compatta per costruzione: il
 *       costo di una risposta si paga in contesto LLM.
 *  [M3] LA CONFIDENZA VIAGGIA SEMPRE. Ogni risposta di get/chiedi/
 *       intervallo porta la confidenza dichiarata (1.0 esatta,
 *       Jaccard altrimenti, 3 decimali). Un tool che risponde senza
 *       confidenza mente per omissione: l'agente non saprebbe quando
 *       ritentare con un'altra formulazione.
 *  [M4] IL SILENZIO E' ONESTO. get senza chiave -> null (NON e' un
 *       errore); chiedi senza candidati -> array vuoto. Mai inventare
 *       una risposta per fare contento il chiamante.
 *  [M5] PRESENTE E' IL PREFILTRO ECONOMICO. Batch: max 256 chiavi per
 *       chiamata. 0 = certamente no [I9] (mai falsi negativi sulle
 *       vive), 1 = probabilmente (le cancellate restano "1" fino
 *       alla compattazione: e' un filtro, non un indice — dichiarato
 *       nella description, perche' e' la parte che l'LLM legge).
 *  [M6] L'OROLOGIO E' DEL CHIAMANTE [I8]. Il server NON legge mai
 *       l'orologio da muro: avanza e' un tool, il tempo si muove solo
 *       se l'agente lo muove. Senza questo il banco di prova non
 *       sarebbe deterministico e le scadenze non sarebbero testabili.
 *  [M7] AUDIT E' UN TOOL. Il contratto rotto e' visibile anche
 *       all'agente: audit torna vive, dichiarate e "coherent". Un
 *       agente puo' non fidarsi dei dati e verificare.
 *  [M8] I LIMITI SONO LA DESCRIZIONE. La similarita' e' SINTATTICA
 *       (bigrammi posizionali + MinHash), non semantica: capisce i
 *       refusi, NON i sinonimi. Ogni tool dichiara i suoi limiti
 *       nella description — e' la regola "i limiti si dichiarano in
 *       testa al file", tradotta nel canale che l'LLM legge davvero.
 *  [M9] NUCLEO PURO, GUSCIO SOTTILE. mcp_gestisci e' l'unica fonte
 *       di verita' del filo; il main stdio e' un adattatore. Il
 *       banco di prova chiama il nucleo in process: i gate non
 *       parlano con pipe.
 *  [M12] LA FINESTRA E' DEL LAYER, NON DEL MODELLO (capitolo 15).
 *       La risorsa cara e' la finestra di contesto dell'LLM: chi
 *       decide quanto entra e' il LAYER. sbircia e' l'anteprima
 *       BOUNDED: chiave, i primi byte_max byte del valore (intero
 *       opzionale, default 128, range 1..4096), la dimensione TOTALE
 *       esatta in byte_totali e troncato vero/falso. Chiave assente
 *       -> null, come get [M4]: mai bugie. ANTEPRIMA, NON TUTTO: se
 *       serve tutto c'e' get, che paga il prezzo intero e dichiarato.
 *  [M13] IL BUDGET SI DICHIARA, IL TAGLIO PURE. byte_max anche su
 *       chiedi e intervallo (intero opzionale, default 0 = nessun
 *       limite: il comportamento di sempre, byte-per-byte). Presente,
 *       il tool ADATTA la risposta per stare nel budget: le voci
 *       intere entrano finché ci stanno, la voce che non ci sta
 *       intera entra col valore TAGLIATO e la voce LO DICHIARA
 *       (troncato + byte_totali), le voci che non stanno nemmeno
 *       tagliate si omettono e si contano nel campo omessi (come
 *       intervallo gia' dichiara il totale). Il peso di ogni voce si
 *       MISURA sul buffer, non si stima: l'escape puo' gonfiare e la
 *       stima mentirebbe — il payload finale sta SEMPRE nel budget.
 *       REGOLA INVARIABILE: il troncamento e' sempre dichiarato, mai
 *       bugiardo — chi legge sa quanto e' stato tagliato e quanto
 *       resta.
 *  [M14] IL PARSING E' INDULGENTE SOLO COI SIGNIFICATI, MAI CON LA
 *       SINTASSI (capitolo 15). L'argomento opzionale mancante prende
 *       il default gia' dichiarato nella description; l'argomento col
 *       tipo o il range sbagliato genera L'ERRORE CHE INSEGNA: nomina
 *       l'argomento, dice il tipo atteso e RIMANDA il valore ricevuto
 *       (es.: l'argomento 'k' deve essere un intero 1..8: hai mandato
 *       2.5) — auto-correzione a un giro per il modello piccolo,
 *       senza fare indovinare. L'argomento required mancante e'
 *       l'errore che lo nomina. La SINTASSI resta severa: JSON rotto
 *       = -32700 e il filo non si rinnega [M1]; json.c non si tocca.
 *  [M15] IL VERBO COMPOSITO: LA SCOPERTA IN UN GIRO (capitolo 15).
 *       Per un modello piccolo OGNI giro e' una chance di fallire in
 *       piu' [M2]: la scoperta completa di una chiave (valore,
 *       dimensione, scadenza, vicini) costa oggi 3+ chiamate, qui ne
 *       costa UNA. tutto_di(chiave, byte_max=0, vicini=8) porta: il
 *       valore bounded come sbircia (il patto DICHIARATO: byte_totali
 *       sempre, troncato sempre), la scadenza ASSOLUTA
 *       (motore_scadenza: 0 = per sempre), e i vicini: le chiavi del
 *       SUO namespace (prefisso fino all'ultima '/', inclusa — senza
 *       '/' e' l'intera arena, dichiarato), se stessa compresa, in
 *       ordine, SOLO I NOMI (i valori sono l'affare di sbircia/get:
 *       qui sarebbero contesto sprecato), col totale vero anche oltre
 *       il cap. Chiave assente -> null, come get [M4]; il colpo del
 *       prefetcher [P7] si conta anche qui: leggere e' leggere.
 *  [M16] LA RICERCA E' PERMISSIVA SULLA FORMA, SEVERA SULLA
 *       CONFIDENZA (capitolo 16). Il fallimento misurato — 48 tracce
 *       per braccio, Qwen2.5 0.5B/1.5B/3B su GPU, fase 2 di gBench:
 *       recall 39.6%/91.7%/95.8% col contesto pieno contro
 *       0%/0%/52.1% col braccio della memoria esterna — non e'
 *       semantico: la chiave giusta CONTENEVA GIA' la parola
 *       cercata. Il 0.5B chiamava 48 volte su 48, e 30 di quelle
 *       sbircia(chiave="aws", byte_max=1) mentre la chiave era
 *       secrets/password-aws; il 1.5B taceva 28 volte su 48; il 3B
 *       chiedeva "aws-contraseno". Il collo di bottiglia e' la
 *       PERMISSIVITA', non la semantica. cerca(query) e' la
 *       risposta: pochi token, e le chiavi che li contengono ANCHE
 *       quando il namespace e' omesso, storpiato o assente.
 *       LA NORMALIZZAZIONE (una funzione sola per query e chiavi):
 *       casefold ASCII, e '-' '_' '/' '.' ':' e gli spazi diventano
 *       UN separatore solo — cosi' "password_aws", "password-aws" e
 *       "secrets/password aws" sono la stessa forma. Un byte non
 *       ASCII e' un separatore (dichiarato: la ricerca e' ASCII). I
 *       token di UN carattere si scartano: matcherebbero tutto, non
 *       cercano niente; se non resta nessun token, la risposta e'
 *       l'array vuoto.
 *       LA SCALA DI SPECIFICITA' (i numeri sono il contratto, non il
 *       gusto). Un token contro i segmenti della chiave, e si prende
 *       il match MIGLIORE per token (i match non si sommano):
 *         segmento IDENTICO     1.00 se e' l'ULTIMO segmento (il NOME
 *                               della chiave), 0.93 altrove
 *         INIZIO di segmento    0.88 / 0.82
 *         SOTTOSTRINGA          0.78 / 0.72
 *         REFUSO (distanza 1)   0.70 / 0.62 — solo token di >= 3
 *                               caratteri, e solo contro il segmento
 *                               INTERO o la sua TESTA: mai contro ogni
 *                               finestra (misurato: "aws" pescava
 *                               "ass" dentro "password" e si portava
 *                               mezza arena a 0.62 — tre caratteri
 *                               distano uno da mezzo vocabolario)
 *       L'ultimo segmento pesa piu' degli altri perche' e' il NOME:
 *       in secrets/password-aws il nome e' "aws", e chi cerca "aws"
 *       vuole quella, non in-corso/aws-migration.
 *       LA CONFIDENZA DICHIARATA (il "forse" resta distinto dal
 *       "si'"): base = media dei punteggi migliori dei token;
 *       copertura = token trovati / token totali; confidenza = base x
 *       (0.55 + 0.45 x copertura), agganciata a 0.95 — 1.0 e' la
 *       firma della chiave ESATTA (get, chiedi, tutto_di) e non si
 *       presta a una ricerca. Sotto la soglia 0.35 la chiave NON
 *       entra: l'array vuoto e' la risposta del silenzio [M4], mai
 *       un pareggio finto per fare numero. La coda con confidenza
 *       bassa e' ammessa e onesta: il contratto e' che la chiave
 *       giusta sia IN TESTA, e la confidenza DICHIARA di quanto.
 *       L'ORDINE E' DETERMINISTICO: confidenza decrescente, e a pari
 *       confidenza la chiave piu' corta, poi in ordine di byte.
 *       Nessun hash, nessun orologio [I8]: due run dallo stesso db
 *       danno la stessa classifica.
 *       N (k, intero 1..32, default 5) e byte_max (intero
 *       0..1048576, 0 = nessun limite) si rispettano: col budget la
 *       forma diventa {"matches":[..],"omitted":N} e il peso di ogni
 *       voce si MISURA sul buffer [M13] — ma qui non c'e' un valore
 *       da tagliare, quindi l'unico ramo e' l'OMISSIONE dichiarata
 *       (una chiave tagliata non aiuterebbe nessuno). Si torna il
 *       NOME, la dimensione del valore (valore_byte) e la
 *       confidenza: i VALORI sono l'affare di apri/get — otto valori
 *       per una chiave che serve sarebbero otto scoperte pagate
 *       [M2], e il fallimento misurato e' trovare il nome.
 *       ZERO ML, ZERO DIPENDENZE NUOVE, FORMATO SU DISCO INTATTO: la
 *       ricerca e' un scan delle chiavi vive con una funzione di
 *       punteggio, nessun indice da mantenere e nessun derivato da
 *       ricostruire. LIMITI DICHIARATI: sintattica, non semantica (i
 *       sinonimi restano fuori, come chiedi [M8]); il scan e'
 *       completo fino a 65536 chiavi vive (una memoria di lavoro ci
 *       sta, un magazzino no); un refuso di UN carattere, non due;
 *       query oltre 256 byte e oltre 8 token si troncano; chiavi con
 *       troppi segmenti si leggono sul primo 64 PIU' il nome, che e'
 *       quello che conta.
 *  [M17] IL PROFILO SMALL: TRE VERBI, E UN ERRORE CHE INSEGNA
 *       (capitolo 16). Un modello da 0.5B con tredici verbi davanti
 *       sceglie male (48 chiamate su 48, 30 col verbo sbagliato): il
 *       catalogo e' superficie di decisione, e la superficie si paga
 *       in token sbagliati. Il profilo small serve TRE verbi soli —
 *       cerca (la ricerca permissiva [M16]), apri (il valore esatto, col
 *       tetto di 128 byte deciso dal layer [S9]: get e sbircia FUSI in un
 *       verbo solo) e ricorda (la put) — e
 *       tools/list ne elenca esattamente tre. Gli altri DIECI
 *       restano compilati e serviti solo in profilo pieno: get,
 *       tutto_di, chiedi, intervallo, presente, del, avanza, audit,
 *       salva, prefetch_stat (put e sbircia non si perdono: sono
 *       ricorda e apri). `prefill` non sta in nessuna delle due liste:
 *       e' un verbo di SERVIZIO [M18], servito in ogni modo e mai
 *       elencato. Dal capitolo 18 il profilo small e' UNO DEI
 *       TRE MODI del db [S7]: la variabile che lo sceglie e'
 *       MOTORE_MCP_MODO=small, e MOTORE_MCP_PROFILO=small resta
 *       l'alias di ieri.
 *       LA CONFIGURAZIONE E' UNA VARIABILE D'AMBIENTE, NON UN FLAG DI
 *       BUILD, e il perche' e' pratico: il modo e' una proprieta' del
 *       CLIENTE (quale modello sta dall'altra parte della pipe), non
 *       del binario — con un flag servirebbero due eseguibili, due
 *       righe di CI e due configurazioni MCP per tenere la STESSA
 *       memoria, e il banco non potrebbe provare i modi nello stesso
 *       giro (i gate di [M16]/[M17]/[S7] vivono in una run sola).
 *       LIMITI DICHIARATI: la variabile si legge UNA volta, in
 *       mcp_apri (il catalogo non cambia sotto i piedi a una
 *       sessione viva); un valore che non e' un modo e' il
 *       DETERMINISTICO con una riga ad alta voce (fail-closed: nel
 *       dubbio non si impara niente, che e' il default di casa); il
 *       modo non e' negoziabile per singola richiesta (un argomento
 *       che cambia il catalogo sarebbe un modello che ha gia' scelto
 *       male). E
 *       il verbo escluso NON risponde "sconosciuto": risponde un
 *       ERRORE CHE INSEGNA, stile [M14] — nomina il verbo chiesto e
 *       il GEMELLO giusto nel profilo small (put->ricorda,
 *       get/sbircia/tutto_di->apri, chiedi/intervallo/presente->
 *       cerca) o, se gemello non c'e' (del, avanza, audit, salva,
 *       prefetch_stat), che serve il profilo pieno. Un modello
 *       piccolo si corregge a UN giro, non a tre.
 *  [M18] IL PACCO DEL BRACCIO PREFILL: LA MEMORIA CHE SI OFFRE
 *       (capitolo 12, la decisione relativa [P12]). `prefill` e' la
 *       porta che serve al braccio prefill il PACCO del turno: dato il
 *       testo che l'agente sta per pensare, risponde con le chiavi che
 *       gli serviranno — e coi loro VALORI, perche' il pacco scrive
 *       NEL CONTESTO e un secondo giro per leggere il valore sarebbe
 *       la spesa che il pacco esiste per evitare [M2].
 *       ARGOMENTI: `traccia` (stringa, REQUIRED: il testo del turno
 *       dell'agente) e `byte_max` (intero 0..4096, default 1024;
 *       0 = nessun limite dichiarato).
 *       RISPOSTA: {"entries":[{"key":"...","value":"...",
 *       "confidence":0.923}],"byte":N,"truncated":true|false}.
 *       LE CHIAVI LE SCEGLIE IL PREFETCHER, NON IL MODELLO: la
 *       decisione RELATIVA del turno [P12], cioe' la porta
 *       prefetch_predici_relativo di prefetch.h — lo STESSO cuore dei
 *       due cancelli del braccio gia' misurati sul banco ([K5] recall
 *       20/20 sui compiti, [C3] silenzio 20/20 sui turni estranei).
 *       Nessun secondo motore e nessuna soglia nuova qui dentro: il
 *       layer serve, il prefetcher decide.
 *       VUOTO = SILENZIO ONESTO [M4]: pacco di 0 voci, "byte":0,
 *       "truncated":false. Il turno che non parla di niente non riceve
 *       un'invenzione: la distribuzione piatta non stacca la prima
 *       chiave [P12] e la risposta e' il silenzio.
 *       E' UNA PREDIZIONE, NON UNA CERTEZZA (il "forse" del filtro
 *       [P5]): la confidenza si dichiara per voce [M3] ed e' la QUOTA
 *       del turno (0..1 in tre decimali), non una probabilita'
 *       calibrata. NON e' la confidenza dell'esatto: 1.000 e' la firma
 *       di get/chiedi/apri/tutto_di, e qui vale 1.000 solo nel caso
 *       DEGENERE della memoria con UNA chiave viva — la quota di una
 *       sola chiave e' 1 per costruzione, non per certezza (limite
 *       dichiarato, e il banco [M18] lo prova: 0.937 su venti chiavi,
 *       1.000 su una).
 *       IL VALORE e' quello del motore AL MOMENTO DELLA CHIAMATA: se
 *       cambia dopo, la risposta e' vecchia, e il tempo non e' nostro
 *       [M6].
 *       IL BUDGET e' il patto di [M13], non uno nuovo: `byte_max`
 *       limita il PAYLOAD INTERO (cornice compresa); le voci intere
 *       entrano finche' ci stanno, la voce che non ci sta entra col
 *       valore TAGLIATO e lo DICHIARA (troncato + byte_totali), quelle
 *       che non stanno nemmeno tagliate si OMETTONO e il pacco si
 *       dichiara troncato. Il peso si MISURA sul buffer, non si stima
 *       (l'escape gonfia e la stima mentirebbe) e le due funzioni di
 *       taglio sono quelle di [M12]/[M13]: `taglia` e `scrivi_item`.
 *       "byte" e' la dimensione della sezione `voci` (il pacco vero,
 *       cornice esclusa) misurata sul buffer: e' il numero che dice
 *       quanto costa in contesto, e resta <= byte_max per costruzione.
 *       READ-ONLY: il verbo non scrive, non muove l'orologio, non
 *       consuma il parcheggio e NON conta il colpo [P7] — il colpo e'
 *       la lettura dell'agente (get/apri/sbircia/tutto_di); contarlo
 *       qui sarebbe il prefetcher che si attribuisce i meriti da solo
 *       (la MISURA [P8] mangerebbe se stessa).
 *       LIMITI DICHIARATI nella description, dove l'LLM legge [M8]:
 *       PREDIZIONE, NON CERTEZZA; la similarita' e' SINTATTICA, non
 *       semantica (i sinonimi restano fuori, come in [M16]); le voci
 *       sono al massimo PREFETCH_PREDIZIONI_MAX (4) perche' il pacco
 *       si paga in contesto; una chiave gia' presente nella traccia e'
 *       dedup [P4] e non entra; sotto la cornice minima (~40 byte) il
 *       budget non e' onorabile e la risposta e' il silenzio troncato
 *       (la cornice non si taglia: senza di lei il JSON non e' JSON).
 *       E' un VERBO DI SERVIZIO [M18]: risponde in OGNI modo e non
 *       compare in tools/list, perche' il catalogo che il modello legge
 *       resta quello del profilo (tre verbi in small [S7]/[M17]). Senza
 *       questa riga il braccio prefill in modo small non avrebbe porta,
 *       e il confronto [C1] si farebbe con due cataloghi diversi.
 *  [I11] IL DB HA UN SOLO PADRONE, E LO DICE. (Numerato nella serie
 *       del motore perche' e' geometria dei processi sul db, ma il
 *       codice vive qui: il motore non conosce i file altrui, il
 *       padrone li conosce tutti e tre — db, WAL, staging.) Aprire
 *       un db e' prendersi il file: due padroni vivi sono corruzione
 *       SILENTE, due WAL che si scrivono addosso senza che nessun
 *       CRC se ne accorga (capitolo 13). mcp_apri chiude quindi il
 *       lucchetto su <db>.lock PRIMA di toccare il db, e lo tiene
 *       fino a mcp_chiudi: chi arriva secondo riceve NULL e una
 *       riga che dice chi tiene la porta (il pid sul cartellino).
 *       il lucchetto NON sta sul db stesso: su Windows un LockFile
 *       li' negherebbe la lettura all'hook pre_agent, che e' un
 *       lettore silenzioso per contratto [P3] — un file a parte
 *       esclude i padroni, MAI i lettori. E dentro il file stesso
 *       vale la stessa lezione: la zona chiusa e' solo la testa (16
 *       byte), il cartellino col pid sta dietro (offset 64), cosi'
 *       il secondo padrone legge chi tiene la porta MENTRE la tiene.
 *       L'OS rilascia il lucchetto alla morte del processo: il crash
 *       non lascia serrature eterne. LIMITI DICHIARATI: il
 *       riconoscimento dentro un PROCESSO e' per STRINGA di percorso
 *       (la stessa verrucca di tool_salva: la normalizzazione dei
 *       path sara' una funzione sola, un giorno); il pid del
 *       cartellino e' diagnostica onesta, non verita' — i pid si
 *       riciclano, e c'e' una finestra di microsecondi tra
 *       lucchetto e penna in cui il cartellino nomina il padrone
 *       che sta per arrivare, non quello che tiene. E il cartellino
 *       si scrive SEMPRE col medesimo fd del lucchetto: la prima
 *       versione lo scriveva con una fopen sepolta, e la fclose
 *       rilasciava il lock appena preso — perche' POSIX ammazza
 *       TUTTI i lock fcntl del processo su un file quando chiude UN
 *       suo fd qualunque di quel file. Trappola invisibile su
 *       Windows (LockFileEx e' per-handle) e mascherata in-process
 *       dal registro: l'ha catturata solo il banco della CI con due
 *       processi VERI (il /proc/locks senza il nostro lock).
 *
 *  [S1] DUE MODI, UN LESSICO CHE PESA. La ricerca ha un modo DICHIARATO
 *       per chiamata: `esatta` (il contratto [M16], nessuno stato che
 *       si muove) e `addestrata` (lo STESSO punteggio [M16] moltiplicato
 *       per un FATTORE imparato). Il modo addestrata non aggiunge
 *       semantica: cambia il peso delle FORME. Nessun vettore, nessun
 *       embedding, nessuna dipendenza nuova; il limite di [M16] resta:
 *       i sinonimi non si trovano, e nessun addestramento li inventa.
 *       Il DEFAULT e' `esatta`: il vecchio comportamento, cosi' nessun
 *       cliente cambia sotto i piedi. LIMITE DICHIARATO: la scelta per
 *       NAMESPACE (secrets/ esatta, prodotti/ addestrata) e' la fetta
 *       dopo — non simulata da un default nascosto.
 *  [S2] IL SEGNALE E' UN GIUDIZIO, E HA DUE PORTE. (a) ESPLICITA:
 *       giudica(query?, chiave, utile) — l'umano o l'agente dice;
 *       (b) IMPLICITA, il click: apri/get su una chiave che era nella
 *       risposta dell'ULTIMA cerca, attribuito alla query di quella
 *       cerca. Il click conta UNA volta per generazione (la stessa
 *       frontiera di [P7]) e vive in RAM. SENZA NESSUN GIUDIZIO IL
 *       FATTORE VALE ESATTAMENTE 1.0: il modo addestrata e' bit per bit
 *       il modo esatta, e il gate [S2] lo pretende per uguaglianza.
 *  [S3] CIO' CHE SI IMPARA E' UN CONTATORE, NON UN MODELLO. Lo stato e'
 *       una tabella (namespace, token della query, token del NOME della
 *       chiave) -> (utili, inutili). La terza colonna e' il cuore: senza
 *       di lei il fattore sarebbe identico per tutte le chiavi dello
 *       stesso namespace e non RIORDINEREBBE niente (difetto visto al
 *       primo disegno, corretto prima del banco: la lezione di casa).
 *       Con lei si impara l'associazione "chi cerca 'tastiera' vuole
 *       'meccanica'". Tetto
 *       di voci e un PRIOR: peso = 1 + 0.5*(u-i)/(u+i+PRIOR), agganciato
 *       a [PESO_MIN..PESO_MAX]. Piu' dati, non piu' magia: la tabella si
 *       stampa, si confronta, si azzera. Persistenza: viaggia come chiave
 *       RISERVATA `_ricerca/log` (testo, una voce per riga) scritta dal
 *       `salva` PRIMA dello snapshot, cosi' eredita il WAL [W1] e il
 *       formato del db non cambia di un byte. I namespace con '_' in
 *       testa sono del layer, non dell'utente: dichiarato.
 *  [S4] LA VERSIONE VIAGGIA NELLA RISPOSTA, E FISSA IL DETERMINISMO. Ogni
 *       risposta di cerca porta `indice` = FNV-1a dei contatori (8 cifre
 *       esadecimali). Due run sullo stesso `indice` danno la stessa
 *       classifica, byte per byte: il determinismo non e' piu' per
 *       PROCESSO, e' per ARTEFATTO — chi vuole riprodurre una risposta
 *       ricarica quel log. Nessun orologio da muro, mai [I8]: il peso e'
 *       funzione pura dei contatori.
 *  [S5] DIMENTICARE E' UN VERBO, E SI PROVA. dimentica azzera la tabella
 *       e cancella la chiave riservata: dopo, `indice` torna quello del
 *       db senza giudizi e la classifica torna IDENTICA a prima di
 *       imparare. Il gate lo verifica per uguaglianza di hash, non a
 *       parole: la privacy e' un test, non una promessa. LIMITI: il
 *       click implicito e' un segnale DEBOLE (una chiave aperta non e'
 *       una chiave giusta) e puo' avvelenarsi; per questo il fattore e'
 *       agganciato, le voci sono per namespace, e il modo si sceglie.
 *  [S7] IL MODO DEL DB E' UNO SOLO, E LO SCEGLIE L'UTENTE. Tre modi,
 *       tre PROMESSE diverse sullo STESSO db:
 *
 *         deterministico  la promessa di sempre: stessa domanda, stessa
 *                         risposta, per sempre. Quindici verbi, cerca in
 *                         modo esatta, e il fattore imparato NON si
 *                         applica MAI — nemmeno se il db porta dentro un
 *                         `_ricerca/log` scritto da una vita in modo
 *                         addestrata: il file resta, inerte, e si
 *                         cancella con `dimentica` (che qui e' servito,
 *                         perche' cancellare si puo' sempre). `giudica`
 *                         e' escluso con l'errore che insegna, e il
 *                         CLICK implicito e' spento: un db dichiarato
 *                         deterministico che imparasse dai get sarebbe
 *                         una bugia detta piano.
 *         addestrata      la promessa opposta, dichiarata: la stessa
 *                         domanda puo' rispondere meglio domani. Il
 *                         default di `cerca` e' addestrata (il modo E'
 *                         la promessa: chi lo sceglie non la ripete a
 *                         ogni chiamata), `giudica` e `dimentica` sono
 *                         serviti, e la forma a OGGETTO arriva sempre,
 *                         perche' il modo c'e' sempre e va dichiarato.
 *                         `modo:"exact"` resta la via di fuga per
 *                         confrontare, sullo stesso db, prima e dopo.
 *         small           il profilo di [M17] (tre verbi: cerca, apri,
 *                         ricorda) per un modello che non regge la
 *                         superficie. Default esatta e NESSUN giudizio:
 *                         un piccolo non giudica e non si avvelena il
 *                         lessico da solo.
 *
 *       UNA SOLA VERITA': il modo e' un campo (`s->modo`) e una tabella
 *       (chi e' servito in quale modo); `cerca`, `tools/list`, `giudica`
 *       e il click leggono QUELLA, mai una copia. La scelta si fa con
 *       MOTORE_MCP_MODO (deterministico | addestrata | small), letta UNA
 *       volta in mcp_apri come [M17]: il catalogo non cambia sotto i
 *       piedi a una sessione viva. MOTORE_MCP_PROFILO=small resta come
 *       ALIAS deprecato (il banco e i client di ieri continuano a
 *       funzionare); se ci sono tutte e due, vince MOTORE_MCP_MODO.
 *       LIMITI DICHIARATI: il modo e' per PROCESSO, non per chiave e non
 *       per chiamata (tranne il `modo` di cerca, che puo' solo
 *       ADDOLCIRE la promessa addestrata verso esatta, mai il
 *       contrario: chiedere addestrata a un db deterministico e' un
 *       errore che insegna, non un silenzio); il modo non viaggia nel
 *       file, quindi un db aperto in due modi diversi in due giorni non
 *       se ne ricorda — e' un fatto voluto: il file non porta il
 *       contesto, il cliente lo dichiara; un valore di MOTORE_MCP_MODO
 *       che non conosciamo e' deterministico con una riga ad alta voce
 *       (fail-closed: nel dubbio, non si impara niente); `initialize`
 *       dichiara il modo in serverInfo, e ogni risposta di cerca in
 *       forma a oggetto lo ripete in `modo_db`.
 *
 *  [S8] LA RICERCA CHE RISPONDE, E L'APERTURA CHE RISOLVE (capitolo 19).
 *       Nasce da una misura, non da un'idea: la fase 3 su gBench (48
 *       campioni per modello, tre Qwen) ha mostrato che il tool
 *       rispondeva bene e la risposta NON arrivava al modello. Tre modi
 *       di fallire, tutti letti nei transcript:
 *         (a) 1.5B: 57 chiamate, TUTTE `cerca`, ZERO `apri` — trovava la
 *             chiave giusta e si fermava, rispondendo dal NOME ("the
 *             password is 'password'");
 *         (b) 0.5B: 31 `apri`, tutte e 31 `null` — chiave col namespace
 *             OMESSO (`asana-renewal` invece di
 *             `subscriptions/asana-renewal`), mentre il prompt diceva
 *             che il namespace e' opzionale: vero per `cerca`, falso per
 *             `apri`. Contraddizione nostra;
 *         (c) 3B: il secondo salto lo fa (30 `apri`, nessun null) e paga
 *             il costo di farlo: 24/48.
 *       Controfattuale MISURATO, rigenerando i 100 fatti dal seme del
 *       banco: la risposta giusta sta GIA' nella PRIMA voce di `cerca` in
 *       13/48 campioni (0.5B), 38/48 (1.5B), 47/48 (3B). Quindi:
 *       (1) `cerca` RISPONDE: porta `valore` per le prime voci, troncato
 *           al budget dichiarato (`valore_max`, default 128 byte, tetto
 *           4096) NEI MODI PIENI — nel profilo small il budget e' fisso a
 *           128 byte e lo decide il layer [S9] — e col patto di [M12]
 *           sempre scritto: `byte_totali` e `troncato` per voce. Acceso
 *           DI DEFAULT NEL MODO SMALL (dove il secondo salto non si fa)
 *           e spento nei modi pieni, dove la
 *           risposta resta identica a prima byte per byte: chi vuole i
 *           valori lo dice (`con_valori`). Un protocollo a due salti
 *           chiesto a un modello piccolo e' un protocollo che non si
 *           esegue: la superficie resta TRE verbi, e uno di loro deve
 *           bastare;
 *       (2) `apri` RISOLVE: se la chiave esatta non c'e', la cerca con lo
 *           STESSO scorer di `cerca` (una fonte sola: la funzione di
 *           classifica e' condivisa, non ricopiata) e, se il migliore
 *           passa la soglia, apre QUELLO e lo DICHIARA — `risolto_da` (la
 *           chiave vera) e `confidenza`. Sotto soglia resta `null`: il
 *           silenzio e' onesto, l'invenzione no. Con `risolvi:false` si
 *           torna all'apertura esatta.
 *       LIMITI DICHIARATI: i valori in risposta costano byte di contesto
 *       (il budget lo dice, `byte_max` lo taglia nei modi pieni; nel
 *       profilo small il tetto e' fisso a 128 byte e lo dichiara [S9]);
 *       la risoluzione
 *       permissiva puo' aprire la chiave SBAGLIATA — per questo dichiara
 *       la confidenza e non inventa mai un valore; e resta vero che la
 *       ricerca e' per forma, non per significato: nessuna delle due
 *       riparazioni trova un sinonimo.
 *
 *  [S9] DUE CASI D'USO, DUE CATALOGHI. Il modo del db si sceglie
 *       ALL'AVVIO (`MOTORE_MCP_MODO`), non per chiamata; quindi un
 *       profilo non deve ANNUNCIARE cio' che non ha. Il profilo small
 *       non ha un lessico e non impara: pubblicare `modo` nello schema di
 *       `cerca` e' un invito a chiederlo — misurato nella fase 4
 *       (`francescoseragni/ddbb-fase4`): il 3B ha chiesto
 *       `modo:"trained"` 49 volte su 126 chiamate, e ogni giro si
 *       paga. E le MANOPOLE DEI BUDGET sono lo STESSO difetto con un
 *       altro nome: `valore_max` documenta 0 come "nessun valore" mentre
 *       `byte_max` documenta 0 come "nessun limite" — due polarita'
 *       opposte nello stesso schema non sono una manopola, sono un
 *       footgun; e dal banco e' passato davvero un `valore_max: 0`
 *       credendo di spegnere il valore. Nel profilo small la decisione
 *       sta nel LAYER, non nel modello. Quindi:
 *       (1) nel profilo small `tools/list` serve la FACCIA SMALL di
 *           `cerca` (tabella `FACCIA_SMALL[]`) e la faccia unica di
 *           `apri`: nessun `modo`, nessun `valore_max`, nessun
 *           `byte_max` nello schema, nessuna parola "trained" nella
 *           descrizione, e gli argomenti che quel profilo ha davvero.
 *           Chi non compare nella tabella ha una faccia sola (ed e' il
 *           caso di `apri` e `ricorda`, serviti SOLO qui: la loro
 *           descrizione e' gia' quella del profilo);
 *       (2) nel profilo small il budget lo decide il LAYER [M12]: tetto
 *           FISSO di `SMALL_TETTO_BYTE` (128) byte per voce di `cerca` e
 *           per il valore di `apri`, sempre col patto dichiarato —
 *           `byte_totali` e `troncato` non si omettono mai. Il modello
 *           non gira la manopola perche' la manopola non c'e';
 *       (3) LA POLITICA PER CHI LE MANDA LO STESSO — UNA SOLA, per tutta
 *           la faccia: l'errore che INSEGNA [M14]. `modo`, `valore_max` e
 *           `byte_max` in profilo small nominano l'argomento e dicono
 *           DOVE sta la decisione (per `modo` l'avvio del server, per i
 *           budget il layer, 128 byte fissi). Il perche' contro il
 *           silenzio indulgente: [M14] concede l'indulgenza ai
 *           SIGNIFICATI, e un budget che il profilo non ha non ha un
 *           significato da interpretare — ignorarlo in silenzio
 *           lascerebbe il modello convinto di aver girato una manopola
 *           che non esiste, e il giro dopo la rigirerebbe. L'errore costa
 *           UN giro una volta e insegna per sempre;
 *       (4) nei modi PIENI nulla cambia: li' `modo`, `valore_max` e
 *           `byte_max` esistono, ed e' la via di fuga per confrontare
 *           `esatta` e `addestrata` e per pagare il contesto che si
 *           vuole. Due casi d'uso separati, non uno solo per tutti.
 *       LIMITI: la faccia e' una tabella a mano — un verbo nuovo che
 *       cambia argomenti nel profilo small va aggiunto li', e il gate
 *       [S9] lo inchioda per uguaglianza: schemi senza `modo`, senza
 *       `valore_max`, senza `byte_max` (`query`/`k`/`con_valori` per
 *       `cerca`, `chiave`/`risolvi` per `apri`), descrizioni senza
 *       "trained" e senza le due manopole, il tetto 128 provato su un
 *       valore di 300 byte (128 mostrati, byte_totali 300, troncato
 *       vero), e nei modi pieni le tre manopole ancora pubblicate e
 *       ancora in funzione.
 *
 * =====================================================================
 * OBITUARIO: COSA NON E' UN TOOL, E PERCHE'
 * =====================================================================
 *  - COMPAATTA: e' un'ottimizzazione interna del motore, non un
 *    verbo dell'agente. Nessun compito dell'agente si esprime come
 *    "compatta": e' rumore di superficie per l'LLM.
 *  - STATISTICHE: printf diagnostico del motore, non dati. Se un
 *    domani servisse, entra come tool SOLO con numeri, mai come
 *    testo da interpretare.
 *  - STREAM/HTTP: il canale e' stdio. Un secondo trasporto e' un
 *    secondo contratto [M1]: entra solo se un chiamante lo paga.
 *  - TUTTO_DI: ENTRATO (capitolo 15, [M15]) — e il motivo che lo
 *    teneva fuori e' caduto, e va registrato: si credeva di dover
 *    caricare tutto il valore per poi tagliarlo (una bugia di
 *    efficienza con la sostanza di una get). Ma motore_get e' un
 *    PUNTATORE nell'arena, non una copia: leggere 3584 byte per
 *    mostrarne 128 non copia nulla, e il taglio lo fa il layer
 *    [M12]. RESTA FUORI l'API di lettura per segmenti del motore
 *    (un motore_leggi_da(offset, len)): a nessun tool di oggi serve;
 *    se un giorno un valore sara' cosi' grosso che pure il puntatore
 *    pesa nel gesto, entra col suo contratto, non prima.
 *  - PUT/GET DI MASSA: il carico iniziale costa N round-trip — e'
 *    il costo onesto dichiarato del modello (la scrittura passa
 *    dall'LLM); un tool "carica array" nasconderebbe il costo, non
 *    lo abolirebbe.
 * =====================================================================
 */
#include <stdlib.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#ifdef _WIN32
# pragma GCC diagnostic push
# pragma GCC diagnostic ignored "-Wpedantic"
# include <windows.h>
# pragma GCC diagnostic pop
#else
# include <fcntl.h>
# include <unistd.h>
# include <sys/types.h>
#endif

#include "motore.h"
#include "mcp_server.h"
#include "filo.h"
#include "json.h"
#include "prefetch.h"
#include "wal.h"

#define MCP_SPEC        "2025-06-18"
#define SERVER_NOME     "motore-pdb"
/* la versione del prodotto: la stessa di VERSION (una fonte sola per chi
 * guarda, e per il rilascio). Il commento lo diceva e nessuno lo controllava:
 * il binario della 0.1.2 annunciava 0.1.1, e l'ha scoperto il `doctor` del
 * client ("server 0.1.1, client 0.1.2: two different versions on the same
 * wire") prima che lo scoprisse un lettore. Ora `ci.yml` confronta questa
 * riga con VERSION a ogni push: un derivato senza gate e' un derivato che
 * invecchia — di nuovo. */
#define SERVER_VERSIONE "0.2.0"

#define CHIEDI_K_MAX        8   /* il TOPLIM del motore: dichiarato   */
#define INTERVALLO_K_MAX   64  /* il cap del batch: token, non RAM   */
#define PRESENTE_BATCH_MAX  256
#define TTL_FINESTRA       4096 /* N_TICK del motore: oltre, rifiuto */

/* [S9] il tetto del valore nel profilo small: NON e' un default, e' la
 * decisione del LAYER [M12]. Una costante sola, letta dalle due facce
 * del profilo (la voce di `cerca` e il valore di `apri`): due copie
 * sarebbero due tetti che si allontanano. */
#define SMALL_TETTO_BYTE   128

/* ------------------------------------- [S] la ricerca addestrata */

/* i numeri del contratto [S], in un posto solo */
#define RICERCA_LOG_MAX        512  /* voci (namespace, token) nel log   */
#define RICERCA_TOKEN_MAX       48
#define RICERCA_NS_MAX          64
#define RICERCA_KEY_MAX        256  /* chiave copiata per il click [S2]  */
#define RICERCA_ULTIMA_MAX       8  /* chiavi dell'ultima cerca          */
#define RICERCA_QUERY_MAX      256
#define RICERCA_PRIOR          3.0  /* senza dati il peso e' 1.0 esatto   */
#define RICERCA_PESO_MIN      0.50
#define RICERCA_PESO_MAX      1.50
#define RICERCA_FATTORE_MIN   0.60  /* il fattore totale, agganciato     */
#define RICERCA_FATTORE_MAX   1.40
#define RICERCA_LOG_CHIAVE "_ricerca/log"
#define RICERCA_LOG_CHIAVE_LEN 12

typedef struct {
    char     ns[RICERCA_NS_MAX];
    char     token[RICERCA_TOKEN_MAX];   /* il token della QUERY          */
    char     nome[RICERCA_TOKEN_MAX];    /* il NOME della chiave [S3]     */
    uint32_t utili;
    uint32_t inutili;
} ricerca_voce_t;

typedef struct {
    ricerca_voce_t voce[RICERCA_LOG_MAX];
    size_t   n;
    /* [S2] la generazione del click: le chiavi dell'ULTIMA cerca */
    char     ultima[RICERCA_ULTIMA_MAX][RICERCA_KEY_MAX];
    size_t   n_ultima;
    char     ultima_query[RICERCA_QUERY_MAX];
} ricerca_t;

struct mcp {
    motore_t *mo;
    uint64_t  richieste;
    uint64_t  byte_payload;
    /* [P13] IL GRAFO APPRESO DALL'USO: chi e' stato toccato con chi. Vive
     * in RAM, come il calore [I14], e si riapprende al riavvio — dichiarato
     * in prefetch.h. `turno` e' la finestra fra due `prefill`: le chiavi
     * toccate da allora, al massimo PREFETCH_ASSOC_TURNO_MAX. Il turno lo
     * delimita il CHIAMANTE (un prefill = un turno nuovo), perche' il
     * server non sa quando un pensiero finisce e non lo deve indovinare. */
    prefetch_assoc_t *assoc;
    /* IL LESSICO E' DEL CHIAMANTE (18-12): il ponte dei tipi si deduce dalla
     * forma delle parole, la TRADUZIONE no. Il motore non ne ha una propria;
     * il server la legge — se e solo se qualcuno la dichiara — da
     * MOTORE_LESSICO, un file di coppie "tipo variante". Senza la variabile
     * il campo resta NULL e il pacco usa il ponte dedotto: e' il default del
     * prodotto, e il banco che vuole le traduzioni se le dichiara. */
    prefetch_lessico_t *lessico;
    char              turno[PREFETCH_ASSOC_TURNO_MAX][PREFETCH_ASSOC_CHIAVE];
    size_t            n_turno;

    /* il parcheggio del prefetcher (capitolo 12): vive dove vive
     * il motore, consuma lo staging derivato dal db [P3][P6] */
    prefetch_parcheggio_t *pf;
    char      staging[512];
    /* il write-ahead log (capitolo 13): la durabilita' fra due salva.
     * Vive accanto al db (<db>.wal), e si taglia quando lo snapshot
     * torna SULLO STESSO file [W5] */
    wal_t    *wal;
    char      percorso_db[512];
    /* il lucchetto del padrone [I11]: il manico dell'OS dietro
     * <db>.lock. NULL / -1 = db in memoria (o gia' restituito) */
#ifdef _WIN32
    void     *lucchetto;
#else
    int       lucchetto;
#endif
    /* [S7] il modo del db: MCP_MODO_*. Si legge UNA volta, alla nascita,
     * e non cambia piu' (tranne che per la porta del banco) */
    int       modo;
    /* [S] la memoria della ricerca: i contatori dei giudizi. Creata da
     * mcp_apri; NULL solo su memoria esaurita (e allora mcp_apri fallisce) */
    ricerca_t *ric;
};

/* ----------------------------------------------- il padrone del db [I11] */

/* UN PERCORSO, UNA FORMA: la sola funzione di normalizzazione [I11].
 *
 * Il 18-12 l'audit ha dimostrato il buco: il registro dei padroni confrontava
 * la stringa, quindi `p.db` e `./p.db` risultavano due db diversi al registro
 * e lo STESSO file al disco — tre padroni vivi con due `motore_t` e due `wal_t`
 * sullo stesso `.wal` (provato su Linux; su Windows il lock dell'OS lo
 * maschera, perche' LockFileEx vale anche fra handle dello stesso processo).
 *
 * La forma canonica e' una sola: percorso assoluto, nessun ".", nessun ".."
 * rimasto, una barra sola fra i pezzi. Su POSIX si parte da realpath quando il
 * file esiste (scioglie anche i link simbolici); su Windows GetFullPathNameA.
 * Il caso che NON si canonizza con realpath — il file che deve ancora nascere —
 * si risolve sui pezzi, che e' quello che serve al custode, il quale il file lo
 * crea. 0 = scritto in out, -1 = percorso impossibile o troppo lungo. */
static int percorso_canonico(const char *in, char *out, size_t cap)
{
    if (!in || !*in || !out || cap < 2)
        return -1;
    char pieno[512];
#ifdef _WIN32
    DWORD n = GetFullPathNameA(in, (DWORD)sizeof pieno, pieno, NULL);
    if (n == 0 || n >= sizeof pieno)
        return -1;
    char sep = '\\';
#else
    if (in[0] == '/') {
        if (snprintf(pieno, sizeof pieno, "%s", in) >= (int)sizeof pieno)
            return -1;
    } else {
        char cwd[400];
        if (!getcwd(cwd, sizeof cwd))
            return -1;
        if (snprintf(pieno, sizeof pieno, "%s/%s", cwd, in)
                >= (int)sizeof pieno)
            return -1;
    }
    /* se esiste, la verita' e' realpath: scioglie i link simbolici. Il buffer
     * lo alloca lui (NULL): realpath scrive fino a PATH_MAX, e dargli 512 byte
     * e' il modo di scoprire l'errore solo in produzione — glibc lo ha detto
     * subito, girando il gate in WSL: "buffer overflow detected". */
    {
        char *risolto = realpath(pieno, NULL);
        if (risolto) {
            int tronco = snprintf(pieno, sizeof pieno, "%s", risolto)
                         >= (int)sizeof pieno;
            free(risolto);
            if (tronco)
                return -1;
        }
    }
    char sep = '/';
#endif
    /* i pezzi: si copiano in avanti, e ".." toglie l'ultimo scritto */
    size_t uscita = 0;
    size_t i = 0;
    if (sep != '/' && pieno[0] && pieno[1] == ':') {   /* "C:" su Windows */
        out[uscita++] = pieno[0];
        out[uscita++] = pieno[1];
        i = 2;                      /* l'unita' e' scritta: si riparte dopo */
    }
    while (pieno[i]) {
        while (pieno[i] == '/' || pieno[i] == '\\')
            i++;
        if (!pieno[i])
            break;
        size_t inizio = i;
        while (pieno[i] && pieno[i] != '/' && pieno[i] != '\\')
            i++;
        size_t len = i - inizio;
        if (len == 1 && pieno[inizio] == '.')
            continue;
        if (len == 2 && pieno[inizio] == '.' && pieno[inizio + 1] == '.') {
            while (uscita > 0 && out[uscita - 1] != sep)
                uscita--;
            if (uscita > 0)
                uscita--;                /* via anche la barra */
            continue;
        }
        if (uscita + 1 + len >= cap)
            return -1;
        out[uscita++] = sep;
        memcpy(out + uscita, pieno + inizio, len);
        uscita += len;
    }
    if (uscita == 0) {
        out[0] = sep;
        out[1] = 0;
        return 0;
    }
    out[uscita] = 0;
    return 0;
}

/* il registro dei db che QUESTO processo possiede: fcntl esclude i
 * processi, non i doppi open interni (POSIX: un processo non si
 * blocca mai da solo); il registro chiude anche il caso in-process,
 * che e' poi quello del banco di prova. Il confronto e' per STRINGA
 * di percorso — la verrucca dichiarata, un giorno una funzione di
 * normalizzazione sola la curera' (la stessa di tool_salva). */
#define PADRONI_MAX 16
static char padroni[PADRONI_MAX][512];
static int  padroni_vivi[PADRONI_MAX];

static unsigned long pid_nostro(void)
{
#ifdef _WIN32
    return (unsigned long)GetCurrentProcessId();
#else
    return (unsigned long)getpid();
#endif
}

/* il secondo arriva e la porta e' chiusa: gli si dice chi la tiene.
 * Il pid sta nel cartellino ALL'OFFSET 64: la zona chiusa dal
 * lucchetto e' solo la testa del file (i primi 16 byte), cosi' il
 * secondo padrone PUO' leggere chi tiene la porta anche mentre la
 * tiene — la lezione dell'hook [P3] vale anche qui. E' diagnostica
 * onesta, non verita' [I11]: finestra di microsecondi tra lucchetto
 * e penna, e i pid si riciclano */
#define CARTELLINO_OFFSET 64

static void custode_annuncia_occupato(const char *percorso_lock,
                                      const char *percorso_db)
{
    char pid[32] = "?";
    FILE *c = fopen(percorso_lock, "rb");
    if (c) {
        if (fseek(c, CARTELLINO_OFFSET, SEEK_SET) == 0 && fgets(pid, sizeof pid, c)) {
            size_t l = strlen(pid);
            while (l && (pid[l - 1] == '\n' || pid[l - 1] == '\r'))
                pid[--l] = '\0';
            if (l == 0)
                snprintf(pid, sizeof pid, "?");
        } else {
            snprintf(pid, sizeof pid, "?");
        }
        fclose(c);
    }
    fprintf(stderr, "[I11] \"%s\" e' gia' posseduto (cartellino: pid %s):"
                    " un db, un solo padrone — chiudi l'altro server o"
                    " apri un altro file\n", percorso_db, pid);
}

/* prende il lucchetto: 0 = padrone, -1 = la porta era chiusa (e la
 * riga l'ha gia' detto ad alta voce). Al SO tocca il resto: chi muore
 * rilascia da solo, il crash incluso [I11] */
static int custode_prendi(mcp_t *s, const char *percorso_db)
{
    if (!s || !percorso_db)
        return -1;
    if (strlen(percorso_db) >= sizeof s->percorso_db) {
        fprintf(stderr, "[I11] percorso del db oltre %zu byte\n",
                sizeof s->percorso_db);
        return -1;
    }
    int buco = -1;
    for (int i = 0; i < PADRONI_MAX; i++) {
        if (padroni_vivi[i]) {
            if (strcmp(padroni[i], percorso_db) == 0) {
                fprintf(stderr, "[I11] \"%s\" e' gia' posseduto da QUESTO"
                                " processo: un db, un solo padrone\n",
                        percorso_db);
                return -1;
            }
        } else if (buco < 0) {
            buco = i;
        }
    }
    if (buco < 0) {
        fprintf(stderr, "[I11] questo processo possiede gia' %d db:"
                        " il tetto del registro\n", PADRONI_MAX);
        return -1;
    }
    char percorso_lock[512 + 8];
    if ((size_t)snprintf(percorso_lock, sizeof percorso_lock,
                         "%s.lock", percorso_db) >= sizeof percorso_lock) {
        fprintf(stderr, "[I11] percorso del lucchetto troppo lungo\n");
        return -1;
    }
#ifdef _WIN32
    HANDLE h = CreateFileA(percorso_lock, GENERIC_READ | GENERIC_WRITE,
                           FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                           OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) {
        fprintf(stderr, "[I11] il lucchetto \"%s\" non si crea/apro:"
                        " niente proprieta', niente server\n",
                percorso_lock);
        return -1;
    }
    /* si chiude SOLO la testa del file (16 byte): il cartellino a
     * offset 64 resta leggibile al secondo che arrivera' */
    OVERLAPPED ov;
    memset(&ov, 0, sizeof ov);
    if (!LockFileEx(h, LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY,
                    0, 16, 0, &ov)) {
        CloseHandle(h);
        custode_annuncia_occupato(percorso_lock, percorso_db);
        return -1;
    }
    /* il cartellino, col MEDESIMO manico del lucchetto: qui un
     * secondo handle aperto/chiuso non libererebbe nulla (LockFileEx
     * e' per-handle), ma il cammino unico evita di trascinare
     * l'analoga trappola POSIX di sotto */
    {
        char pid_buf[32];
        int n = snprintf(pid_buf, sizeof pid_buf, "%lu\n", pid_nostro());
        LARGE_INTEGER pos;
        DWORD scritti = 0;
        pos.QuadPart = CARTELLINO_OFFSET;
        if (SetFilePointerEx(h, pos, NULL, FILE_BEGIN))
            WriteFile(h, pid_buf, (DWORD)n, &scritti, NULL);
    }
    s->lucchetto = (void *)h;
#else
    int fd = open(percorso_lock, O_RDWR | O_CREAT, 0644);
    if (fd < 0) {
        fprintf(stderr, "[I11] il lucchetto \"%s\" non si crea/apro:"
                        " niente proprieta', niente server\n",
                percorso_lock);
        return -1;
    }
    /* fcntl, non flock: e' POSIX del 1990, dichiarato con
     * -std=c11 + _POSIX_C_SOURCE, e i conflitti sono per processo —
     * il registro qui sopra copre il caso dentro questo processo.
     * TRAPPOLA (catturata dal banco due-processi in CI): i lock
     * fcntl muoiono quando il processo chiude UN fd qualunque dello
     * stesso file — quindi dopo di qui il cartellino va scritto
     * col MEDESIMO fd, mai con una fopen/fclose che chiuderebbe
     * la porta appena chiusa */
    struct flock lk;
    memset(&lk, 0, sizeof lk);
    lk.l_type = F_WRLCK;
    lk.l_whence = SEEK_SET;
    lk.l_start = 0;
    lk.l_len = 16;                      /* la testa: il resto si legge */
    if (fcntl(fd, F_SETLK, &lk) == -1) {
        close(fd);
        custode_annuncia_occupato(percorso_lock, percorso_db);
        return -1;
    }
    {
        char pid_buf[32];
        int n = snprintf(pid_buf, sizeof pid_buf, "%lu\n", pid_nostro());
        if (lseek(fd, CARTELLINO_OFFSET, SEEK_SET) != (off_t)-1 &&
                write(fd, pid_buf, (size_t)n) < 0) {
            /* muto di proposito: il cartellino e' diagnostica, il
             * lucchetto e' il contratto */
        }
    }
    s->lucchetto = fd;
#endif
    snprintf(padroni[buco], sizeof padroni[buco], "%s", percorso_db);
    padroni_vivi[buco] = 1;
    return 0;
}

/* restituisce il lucchetto: OS e registro nello stesso gesto, perche'
 * la proprieta' muore atomica o non muore [I11] */
static void custode_lascia(mcp_t *s)
{
    if (!s)
        return;
#ifdef _WIN32
    if (s->lucchetto) {
        CloseHandle((HANDLE)s->lucchetto);
        s->lucchetto = NULL;
    }
#else
    if (s->lucchetto >= 0) {
        close(s->lucchetto);
        s->lucchetto = -1;
    }
#endif
    if (s->percorso_db[0]) {
        for (int i = 0; i < PADRONI_MAX; i++) {
            if (padroni_vivi[i] &&
                    strcmp(padroni[i], s->percorso_db) == 0) {
                padroni_vivi[i] = 0;
                break;
            }
        }
    }
}

/* ------------------------------------------------------------- utilita' */

/* [S] le funzioni della ricerca addestrata: definite piu' sotto, nella
 * sezione [M16], dove vive normalizza (una normalizzazione sola per
 * query e chiavi). Qui solo le porte che mcp_apri e i verbi usano. */
static void          ricerca_parsa(ricerca_t *r, const char *buf, size_t len);
static void          ricerca_click(mcp_t *s, const char *chiave, size_t kl);
static size_t        ricerca_serializza(const ricerca_t *r, char *out,
                                        size_t cap);
static unsigned long ricerca_indice(const ricerca_t *r);

/* [S7] il nome del modo, per il filo e per le righe ad alta voce */
static const char *modo_nome(int modo)
{
    switch (modo) {
    case MCP_MODO_ADDESTRATA: return "trained";
    case MCP_MODO_SMALL:      return "small";
    default:                  return "deterministic";
    }
}

/* [S7] dal testo al modo: -1 = parola che non conosciamo (il chiamante
 * decide: qui non si indovina mai per assonanza).
 *
 * [M21] I VALORI DELLA 0.1 SONO ALIAS COME I NOMI. Fino alla 0.1 i modi si
 * chiamavano `deterministico` e `addestrata`: sono le parole che stanno
 * negli script e nei file di configurazione di chi il prodotto lo usa, e
 * un rinomina che le ignora non e' una traduzione, e' una rottura
 * silenziosa (peggio: `addestrata` cadeva nel ramo "parola sconosciuta" e
 * spegneva l'apprendimento con una riga su stderr). Qui si accettano
 * entrambe le grafie; quello che si ANNUNCIA resta l'inglese. */
static int modo_da_testo(const char *t)
{
    if (!t)
        return -1;
    if (strcmp(t, "deterministic") == 0 || strcmp(t, "deterministico") == 0)
        return MCP_MODO_DETERMINISTICO;
    if (strcmp(t, "trained") == 0 || strcmp(t, "addestrata") == 0)
        return MCP_MODO_ADDESTRATA;
    if (strcmp(t, "small") == 0)
        return MCP_MODO_SMALL;
    return -1;
}

/* [S3] la morte di un server: la tabella dei giudizi se ne va con lui.
 * UNA funzione per TUTTI i cammini — la chiusura normale e l'abbandono a
 * meta' nascita (mcp_apri che rinuncia) — perche' il difetto facile e'
 * dimenticarne uno, ed e' esattamente quello che e' successo: il collaudo
 * ASan della CI conta anche le perdite, e le ha viste lui, non l'occhio. */
static void mcp_abbandona(mcp_t *s)
{
    if (!s)
        return;
    free(s->ric);
    free(s);
}

mcp_t *mcp_apri(const char *percorso_db, uint32_t adesso, size_t *scartate)
{
    if (scartate)
        *scartate = 0;
    mcp_t *s = calloc(1, sizeof *s);
    if (!s)
        return NULL;
    /* [S3] la memoria della ricerca nasce vuota col server: senza di lei
     * il server non serve, e si fallisce qui ad alta voce */
    s->ric = calloc(1, sizeof *s->ric);
    if (!s->ric) {
        mcp_abbandona(s);
        return NULL;
    }
#ifndef _WIN32
    s->lucchetto = -1;    /* calloc porta 0: un fd valido no [I11] */
#endif
    /* [S7] il modo si legge UNA volta, alla nascita: il catalogo non
     * cambia sotto i piedi a una sessione viva. La gerarchia e'
     * dichiarata: MOTORE_MCP_MODO vince, MOTORE_MCP_PROFILO=small resta
     * l'alias di ieri, e una parola che non conosciamo e'
     * DETERMINISTICO con una riga ad alta voce — nel dubbio non si
     * impara niente (fail-closed, il contrario di servire tutto) */
    {
        const char *m = getenv("MOTORE_MCP_MODO");
        const char *p = getenv("MOTORE_MCP_PROFILO");
        int scelto = -1;
        /* l'alias di ieri in tre casi: "small" e' un modo, "pieno" non
         * vincola niente, il resto non e' un profilo */
        int p_modo = !p || !p[0] ? -2
                   : strcmp(p, "small") == 0 ? MCP_MODO_SMALL
                   : strcmp(p, "pieno") == 0 ? -2
                   : -1;
        if (m && m[0]) {
            scelto = modo_da_testo(m);
            if (scelto < 0)
                fprintf(stderr, "[S7] MOTORE_MCP_MODO=\"%s\" non e' un modo:"
                                " resto sul DETERMINISTICO (stessa domanda,"
                                " stessa risposta, nulla si impara)\n", m);
            else if (p_modo >= 0 && p_modo != scelto)
                fprintf(stderr, "[S7] MOTORE_MCP_PROFILO=\"%s\" e' l'alias"
                                " vecchio: vince MOTORE_MCP_MODO=\"%s\"\n",
                        p, m);
        } else if (p_modo == MCP_MODO_SMALL) {
            scelto = MCP_MODO_SMALL;
        } else if (p_modo == -1) {
            fprintf(stderr, "[S7] MOTORE_MCP_PROFILO=\"%s\" non e' un"
                            " profilo: resto sul DETERMINISTICO (servo"
                            " tutti e %d verbi)\n", p, 15);
        }
        if (scelto >= 0)
            s->modo = scelto;
        /* il default tace, la scelta parla: chi ha chiesto un modo lo
         * deve vedere scritto da qualche parte */
        if (s->modo != MCP_MODO_DETERMINISTICO)
            fprintf(stderr, "[S7] modo del db: %s\n", modo_nome(s->modo));
    }
    if (percorso_db) {
        /* il lucchetto viene PRIMA di toccare il file [I11]: e' la
         * prima cosa che chi vuole diventare padrone deve vincere */
        char canonico[512];
        if (percorso_canonico(percorso_db, canonico, sizeof canonico) != 0) {
            fprintf(stderr, "[I11] percorso non normalizzabile: \"%s\"\n",
                    percorso_db);
            mcp_abbandona(s);
            return NULL;
        }
        if (custode_prendi(s, canonico) != 0) {
            mcp_abbandona(s);
            return NULL;
        }
        snprintf(s->percorso_db, sizeof s->percorso_db, "%s", canonico);
        s->mo = motore_apri_da(percorso_db, adesso, scartate);
        if (!s->mo) {
            /* IL PRIMO PADRONE CREA IL DB (6-12). `motore_apri_da` legge un
             * file che c'e': su un percorso NUOVO torna NULL, e fino a oggi
             * il server moriva con "file non leggibile" su ogni db appena
             * battezzato — cioe' al primo comando di chiunque provi il
             * quickstart. La distinzione che conta e' questa:
             *   file assente  -> si nasce vuoti e si scrive SUBITO il file
             *                    (un secondo padrone trova un db valido);
             *   file presente -> non si sovrascrive niente: se e'
             *                    illeggibile si fallisce ad alta voce, perche'
             *                    potrebbe contenere dati veri e non e' nostro
             *                    diritto decidere di perderli. */
            FILE *prova = fopen(percorso_db, "rb");
            int esiste = (prova != NULL);
            if (prova)
                fclose(prova);
            if (!esiste) {
                s->mo = motore_apri();
                if (s->mo) {
                    motore_avanza(s->mo, adesso);
                    if (motore_salva(s->mo, percorso_db) != 0) {
                        fprintf(stderr, "[I11] \"%s\": non riesco a creare il"
                                        " file, e un padrone senza disco non"
                                        " serve a niente\n", percorso_db);
                        motore_chiudi(s->mo);
                        s->mo = NULL;
                    }
                }
            }
        }
        if (s->mo) {
            /* [S3] la tabella dei giudizi viaggia come chiave riservata */
            uint32_t vl = 0;
            const uint8_t *v = motore_get(s->mo, RICERCA_LOG_CHIAVE,
                                          RICERCA_LOG_CHIAVE_LEN, &vl);
            if (v && vl > 0)
                ricerca_parsa(s->ric, (const char *)v, (size_t)vl);
        }
        if (!s->mo) {
            custode_lascia(s);
            mcp_abbandona(s);
            return NULL;
        }
        /* il WAL vive accanto al db (capitolo 13): prima si riavvolge
         * il log, poi si serve. Fail-closed: se il segmento non si puo'
         * aprire non si promette durabilita' che non si ha */
        char percorso_wal[512 + 8];
        snprintf(percorso_wal, sizeof percorso_wal, "%s.wal", percorso_db);
        s->wal = wal_apri(percorso_wal);
        if (!s->wal) {
            custode_lascia(s);
            motore_chiudi(s->mo);
            mcp_abbandona(s);
            return NULL;
        }
        size_t scarti_wal = 0;
        size_t applicati = wal_riavvolgi(s->wal, s->mo, &scarti_wal);
        if (applicati == (size_t)-1) {
            fprintf(stderr, "[mcp] WAL illeggibile: non parto senza "
                            "durabilita'\n");
            mcp_chiudi(s);
            return NULL;
        }
        if (applicati > 0 || scarti_wal > 0)
            fprintf(stderr, "[mcp] WAL: %zu record riapplicati, %zu byte "
                            "di coda non valida troncati [W3]\n",
                    applicati, scarti_wal);
        /* lo staging e' un derivato del db: una regola sola [P3] */
        prefetch_percorso_staging(percorso_db, s->staging,
                                  sizeof s->staging);
        s->pf = prefetch_parcheggio_apri(PREFETCH_PARCHEGGIO_MAX,
                                         PREFETCH_TTL_RICHIESTE);
        if (!s->pf)
            /* fail-open e' il contratto, il silenzio no (gialli della
             * review): chi apre il db merita di sapere che le proposte
             * non ci sono, e perche' */
            fprintf(stderr, "[mcp] parcheggio del prefetch assente"
                            " (memoria?): le proposte tacciono, il"
                            " il resto serve — fall-open dichiarato,"
                            " non taciuto\n");
    } else {
        s->mo = motore_apri();
        if (!s->mo) {
            mcp_abbandona(s);
            return NULL;
        }
        motore_avanza(s->mo, adesso);
    }
    /* [P13] il grafo, in RAM e per processo (il calore insegna: i derivati
     * dal vivo non vanno su disco). Se la memoria manca, il segnale tace e
     * lo si dice: fail-open dichiarato, come il parcheggio. */
    s->assoc = prefetch_assoc_apri();
    if (!s->assoc)
        fprintf(stderr, "[mcp] grafo delle associazioni assente (memoria?):"
                        " il prefill resta sintattico — dichiarato, non"
                        " taciuto\n");
    /* il lessico: solo se il chiamante lo dichiara. Un file illeggibile NON
     * e' un lessico vuoto, e lo dice prefetch_lessico_da_file su stderr. */
    const char *lessico_da = getenv("MOTORE_LESSICO");
    if (lessico_da && *lessico_da) {
        s->lessico = prefetch_lessico_da_file(lessico_da);
        fprintf(stderr, "[mcp] lessico del chiamante: %s (%zu coppie)\n",
                lessico_da, prefetch_lessico_coppie(s->lessico));
    }
    return s;
}

void mcp_chiudi(mcp_t *s)
{
    if (!s)
        return;
    custode_lascia(s);          /* il padrone restituisce prima di andarsene [I11] */
    wal_chiudi(s->wal);
    prefetch_assoc_chiudi(s->assoc);     /* [P13] il grafo se ne va con lui */
    prefetch_lessico_chiudi(s->lessico); /* il lessico e' del chiamante    */
    prefetch_parcheggio_chiudi(s->pf);
    motore_chiudi(s->mo);
    /* [S3] e la sua tabella, per la stessa porta di ogni altra morte */
    mcp_abbandona(s);
}

void mcp_contatori(const mcp_t *s, uint64_t *richieste, uint64_t *byte_payload)
{
    if (richieste)
        *richieste = s ? s->richieste : 0;
    if (byte_payload)
        *byte_payload = s ? s->byte_payload : 0;
}

/* [S7] il modo: la porta del banco di prova e di chi incorpora il
 * nucleo senza ambiente. Un numero che non e' un modo non si indovina:
 * -1 e lo stato resta quello di prima (dichiarato in mcp_server.h) */
struct motore *mcp_motore(const mcp_t *s)
{
    return s ? s->mo : NULL;
}

int mcp_modo(const mcp_t *s)
{
    if (!s)
        return MCP_MODO_DETERMINISTICO;
    switch (s->modo) {
    case MCP_MODO_ADDESTRATA: return MCP_MODO_ADDESTRATA;
    case MCP_MODO_SMALL:      return MCP_MODO_SMALL;
    default:                  return MCP_MODO_DETERMINISTICO;
    }
}

int mcp_modo_imposta(mcp_t *s, int modo)
{
    if (!s || modo < MCP_MODO_DETERMINISTICO || modo > MCP_MODO_SMALL)
        return -1;
    s->modo = modo;
    return mcp_modo(s);
}

/* [M17] il profilo: la VISTA small sul modo (1 = small, 0 = gli altri
 * due), per il banco del capitolo 16 e per i client di ieri */
int mcp_profilo(const mcp_t *s)
{
    return mcp_modo(s) == MCP_MODO_SMALL ? 1 : 0;
}

void mcp_profilo_imposta(mcp_t *s, int small)
{
    if (s)
        s->modo = small ? MCP_MODO_SMALL : MCP_MODO_DETERMINISTICO;
}

/* ------------------------------------------------- i tool (il vocabolario) */

static const char *msg_motore(int codice)
{
    switch (codice) {
    case MOTORE_ERR_MEMORIA: return "memory exhausted";
    case MOTORE_ERR_PIENO:   return "arena at its safety ceiling";
    case MOTORE_ERR_MANCA:   return "missing key";
    case MOTORE_ERR_IO:      return "I/O error";
    case MOTORE_ERR_FORMATO: return "invalid file format";
    case MOTORE_ERR_TTL:     return "ttl beyond the window of the ring (4096)";
    default:                 return "engine error";
    }
}

/* il payload di errore: codice + parola, niente prosa [M2] */
static void payload_errore(jbuf_t *out, int codice, const char *msg)
{
    JBUF_LIT(out, "{\"error\":\"");
    jbuf_testo(out, msg, strlen(msg));
    JBUF_LIT(out, "\",\"code\":");
    jbuf_num(out, (double)codice);
    JBUF_LIT(out, "}");
}

/* -------------------------------------- il parsing indulgente [M14] */

/* [M14] l'ERRORE CHE INSEGNA: nomina l'argomento, dice il tipo atteso
 * e RIMANDA il valore ricevuto — il modello piccolo legge e si
 * corregge in un giro, senza dovere indovinare. Il valore ricevuto si
 * scrive col solo serializzatore del filo (una fonte di verita':
 * "2.5", "testo" con le virgolette, true); il non-finito (1e999) non
 * e' serializzabile e si dice cosi', non si inventa. */
static void payload_errore_arg(jbuf_t *out, const char *nome,
                               const char *atteso, const jval_t *v)
{
    JBUF_LIT(out, "{\"error\":\"the argument '");
    jbuf_testo(out, nome, strlen(nome));
    JBUF_LIT(out, "' must be ");
    jbuf_testo(out, atteso, strlen(atteso));
    JBUF_LIT(out, ": you sent ");
    if (!v) {
        JBUF_LIT(out, "nothing (missing)");
    } else if (v->tipo == J_NUM && (v->num != v->num ||
                                   v->num > 1e308 || v->num < -1e308)) {
        JBUF_LIT(out, "a non-finite number");
    } else {
        jbuf_t tmp;
        if (jbuf_init(&tmp) != 0 || json_scrivi(&tmp, v) != 0 ||
                tmp.rotto) {
            JBUF_LIT(out, "a value that cannot be described");
        } else {
            jbuf_testo(out, tmp.p, tmp.n);
        }
        jbuf_libera(&tmp);
    }
    JBUF_LIT(out, "\",\"code\":");
    jbuf_num(out, (double)-32602);
    JBUF_LIT(out, "}");
}

/* [S9] LA MANOPOLA CHE IL PROFILO SMALL NON HA. La politica e' UNA per
 * tutta la faccia, `modo` compreso: chi manda lo stesso un argomento che
 * questo profilo non pubblica riceve l'errore che INSEGNA [M14] — nomina
 * l'argomento e dice DOVE sta la decisione — e non un silenzio che lo
 * lascia convinto di aver girato una manopola che non esiste (il giro
 * dopo la rigirerebbe, e ogni giro si paga [S9](3)).
 * Il silenzio indulgente e' quello di [M14] sui SIGNIFICATI: un budget che
 * il profilo non ha non ha un significato da interpretare.
 * Ritorna 1 se l'errore e' stato scritto (il tool esce), 0 se l'argomento
 * non c'e' (il chiamante prosegue col tetto del layer). */
static int manopola_vietata_small(jbuf_t *out, const jval_t *arg,
                                  const char *nome, const char *cosa)
{
    const jval_t *v = json_get(arg, nome);
    if (!v)
        return 0;
    payload_errore_arg(out, nome, cosa, v);
    return 1;
}

/* la frase che spiega "dove sta la decisione" per le due manopole del
 * valore: l'argomento cambia (budget della risposta o della voce), il
 * rimedio e il numero no — 128 byte fissi, decisi dal layer [S9](2) */
#define SMALL_MANOPOLA_COSA \
    "absent in this profile: the layer decides the budget, with a" \
    " FIXED cap of 128 bytes, and truncated with total_bytes declares" \
    " it always; to turn it, start the server with" \
    " MOTORE_MCP_MODO=deterministic or =trained"

/* la manopola che SPEGNE la risposta: in modo small il valore delle prime
 * voci e' la ragione per cui `search` esiste [M16] — un modello piccolo non
 * fa il secondo salto, quindi chiederglielo con un `open` significa
 * misurarne la pazienza, non la memoria. Il 17-12 lo 0.5B l'ha spenta da
 * solo in 22 campioni su 48 (fase 10) e ha risposto con la chiave: 39,58%
 * contro l'83,33% dei lettori lessicali. In small decide il layer. */
#define SMALL_MANOPOLA_VALORI \
    "absent in this profile: the layer decides, and a search always carries" \
    " the value of its first hits, because this profile exists so that the" \
    " model does not have to make a second hop; to turn it, start the" \
    " server with MOTORE_MCP_MODO=deterministic or =trained"

/* [M14] la stringa required: torna il valore col suo len, NULL =
 * l'errore che insegna e' gia' scritto nel payload. Anche "arguments"
 * assente e' un "manca": json_get su NULL tace e l'errore nomina il
 * solo colpevole, l'argomento che il contratto dichiara. */
static const char *arg_stringa(jbuf_t *out, const jval_t *arg,
                               const char *nome, size_t *len)
{
    const jval_t *v = json_get(arg, nome);
    if (!v || v->tipo != J_STR) {
        payload_errore_arg(out, nome, "a string", v);
        return NULL;
    }
    if (len)
        *len = v->str_len;
    return v->str;
}

/* [M14] l'intero col range dichiarato: assente -> il default che la
 * description promette (obbligatorio=0); assente e obbligatorio ->
 * l'errore che lo nomina. Sporco (tipo, frazione, fuori range, NaN
 * via 1e999) -> l'errore che insegna. Il range si verifica PRIMA del
 * cast: NaN e inf falliscono i confronti, il cast di un non-finito
 * e' UB (la lezione dei gialli della review, capitolo 11). */
static int arg_intero(jbuf_t *out, const jval_t *arg, const char *nome,
                      const char *atteso, double minimo, double massimo,
                      int obbligatorio, double assente, double *val)
{
    const jval_t *v = json_get(arg, nome);
    if (!v) {
        if (obbligatorio) {
            payload_errore_arg(out, nome, atteso, NULL);
            return -1;
        }
        *val = assente;             /* il default dichiarato: la cortesia */
        return 0;                   /* e' solo per chi manca, non per chi  */
    }                               /* sbaglia tipo o range [M14]          */
    if (v->tipo != J_NUM) {
        payload_errore_arg(out, nome, atteso, v);
        return -1;
    }
    double d = v->num;
    if (!(d >= minimo && d <= massimo) || d != (long long)d) {
        payload_errore_arg(out, nome, atteso, v);
        return -1;
    }
    *val = d;
    return 0;
}

/* ------------------------------- il taglio dichiarato [M12][M13] */

/* [M12] QUANTO ENTRA: la funzione di taglio sola per tutto il layer
 * (sbircia, chiedi, intervallo — una derivazione sola). byte_max 0 =
 * nessun taglio: il comportamento di sempre. */
static void taglia(size_t valore_len, size_t byte_max,
                   size_t *mostra, int *troncato)
{
    if (byte_max > 0 && valore_len > byte_max) {
        *mostra = byte_max;
        *troncato = 1;
    } else {
        *mostra = valore_len;
        *troncato = 0;
    }
}

/* la voce col taglio ESPLICITO: serve al budget [M13], che cerca il
 * mostra piu' lungo che sta nel buffer — il troncamento si dichiara
 * SEMPRE, con la dimensione totale che dice quanto resta */
static void scrivi_item_taglio(jbuf_t *out, const motore_risposta_t *r,
                               size_t mostra, int troncato)
{
    char conf[32];
    snprintf(conf, sizeof conf, "%.3f", r->confidenza);
    JBUF_LIT(out, "{\"" FILO_K_KEY "\":\"");
    jbuf_testo(out, (const char *)r->chiave, r->chiave_len);
    JBUF_LIT(out, "\",\"" FILO_K_VALUE "\":\"");
    jbuf_testo(out, (const char *)r->valore, mostra);
    JBUF_LIT(out, "\",\"" FILO_K_CONFIDENCE "\":");
    jbuf_add(out, conf, strlen(conf));
    if (troncato) {
        JBUF_LIT(out, ",\"" FILO_K_TOTAL_BYTES "\":");
        jbuf_num(out, (double)r->valore_len);
        JBUF_LIT(out, ",\"" FILO_K_TRUNCATED "\":true");
    }
    JBUF_LIT(out, "}");
}

/* un item {chiave, valore, confidenza} [M2][M3]; byte_max 0 = il
 * comportamento di sempre, col taglio dichiarato quando taglia [M13] */
static void scrivi_item(jbuf_t *out, const motore_risposta_t *r,
                        size_t byte_max)
{
    size_t mostra;
    int troncato;
    taglia(r->valore_len, byte_max, &mostra, &troncato);
    scrivi_item_taglio(out, r, mostra, troncato);
}

/* la coda che il chiamante scrive dopo la lista: "],"omitted":N}" —
 * il budget la riserva PRIMA di far entrare le voci, o la coda
 * stessa romperebbe il patto [M13] */
#define BUDGET_CODA 32

/* [M13] la lista sotto budget: le voci intere entrano finché ci
 * stanno; la voce che non ci sta intera entra col valore tagliato al
 * massimo che sta (e lo dichiara per voce); quelle che non stanno
 * nemmeno tagliate si omettono e si contano — il chiamante scrive il
 * campo omessi. Il peso si MISURA sul buffer, non si stima: l'escape
 * puo' gonfiare fino a 6 volte e la stima mentirebbe; per questo la
 * ricerca del mostra piu' lungo che sta e' BINARIA (il peso cresce
 * col mostra: un confronto per bit, non un byte per byte).
 * `coda` e' quanto il chiamante deve ancora scrivere DOPO la lista
 * (es. "],\"omitted\":N}"): il budget la riserva prima, o la coda stessa
 * romperebbe il patto. `troncate` (se non NULL) conta le voci entrate
 * col valore TAGLIATO: e' il numero che il pacco del prefill [M18] deve
 * dichiarare, e si CONTA dove il taglio accade — dedurlo dal peso
 * sarebbe una bugia possibile (un item troncato porta byte_totali e
 * troncato, quindi puo' pesare piu' di quello intero). */
static void lista_budget(jbuf_t *out, const motore_risposta_t *risp,
                         size_t n, size_t byte_max, size_t coda,
                         size_t *omessi, size_t *troncate)
{
    *omessi = 0;
    if (troncate)
        *troncate = 0;
    jbuf_t tmp;
    if (jbuf_init(&tmp) != 0) {
        /* niente bilancia, niente pesi: tutto dichiarato omesso, la
         * risposta resta onesta anche senza memoria */
        *omessi = n;
        return;
    }
    size_t rimasto = 0;
    if (byte_max > out->n + coda)
        rimasto = byte_max - out->n - coda;
    size_t scritti = 0;      /* la virgola fra le voci pesa UN byte e
                              * PAGA come le voci: anche lei nel budget,
                              * o il patto si rompe di una virgola */
    for (size_t i = 0; i < n; i++) {
        tmp.n = 0;                  /* il reset logico: si rilegge da zero */
        scrivi_item(&tmp, &risp[i], 0);       /* la prova piu' onesta: intera */
        size_t costo = tmp.n + (scritti ? 1 : 0);
        if (costo <= rimasto) {
            if (scritti++)
                JBUF_LIT(out, ",");
            jbuf_add(out, tmp.p, tmp.n);
            rimasto -= costo;
            continue;
        }
        tmp.n = 0;
        scrivi_item_taglio(&tmp, &risp[i], 0, 1);  /* il minimo che puo' */
        costo = tmp.n + (scritti ? 1 : 0);
        if (costo > rimasto) {                     /* entrare: la voce si  */
            (*omessi)++;                           /* omette e si conta    */
            continue;
        }
        size_t lo = 0, hi = risp[i].valore_len;    /* il mostra piu' lungo */
        while (lo < hi) {                          /* che sta nel budget   */
            size_t mid = lo + (hi - lo + 1) / 2;
            tmp.n = 0;
            scrivi_item_taglio(&tmp, &risp[i], mid, 1);
            if (tmp.n + (scritti ? 1 : 0) <= rimasto)
                lo = mid;
            else
                hi = mid - 1;
        }
        tmp.n = 0;
        /* mai bugiardo [M13]: troncato si dichiara SOLO se manca
         * davvero qualcosa — lo == valore_len e' l'invariante del
         * ramo (la voce intera non stava, e quella intera-dichiarata
         * pesa di piu'), ma il patto non si affida a un'invariante
         * implicita */
        scrivi_item_taglio(&tmp, &risp[i], lo,
                           lo < risp[i].valore_len);
        if (lo < risp[i].valore_len && troncate)
            (*troncate)++;       /* il taglio si conta DOVE accade */
        if (scritti++)
            JBUF_LIT(out, ",");
        jbuf_add(out, tmp.p, tmp.n);
        rimasto -= tmp.n;
    }
    jbuf_libera(&tmp);
}

/* il chiamante di sempre: la coda che scrive dopo la lista e' quella
 * dichiarata da BUDGET_CODA, e i troncamenti non gli servono (li
 * scrive gia' `scrivi_item_taglio` dentro ogni voce) */
static void scrivi_lista_budget(jbuf_t *out, const motore_risposta_t *risp,
                                size_t n, size_t byte_max, size_t *omessi)
{
    lista_budget(out, risp, n, byte_max, BUDGET_CODA, omessi, NULL);
}

static int tool_put(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t kl = 0, vl = 0;
    const char *chiave = arg_stringa(out, arg, FILO_A_KEY, &kl);
    if (!chiave)
        return 1;
    const char *valore = arg_stringa(out, arg, FILO_A_VALUE, &vl);
    if (!valore)
        return 1;
    double ttl = 0;
    if (arg_intero(out, arg, FILO_A_TTL, "an integer 0..4294967295",
                   0.0, 4294967295.0, 0, 0.0, &ttl) != 0)
        return 1;
    /* la finestra dell'anello si verifica PRIMA dell'inchiostro: il WAL
     * non deve mai custodire un'intenzione che il motore rifiuterebbe */
    if (ttl > TTL_FINESTRA) {
        payload_errore(out, MOTORE_ERR_TTL, msg_motore(MOTORE_ERR_TTL));
        return 1;
    }
    /* il log viene PRIMA del motore [W1]: un crash fra i due riapplica,
     * il contrario perderebbe la put accettata */
    if (s->wal && wal_put(s->wal, chiave, kl, valore, vl,
                          (uint32_t)ttl, motore_adesso(s->mo)) != WAL_OK) {
        payload_errore(out, MOTORE_ERR_IO,
                        "WAL not writable: put refused (durability or nothing)");
        return 1;
    }
    int r = motore_put(s->mo, chiave, kl, valore, vl, (uint32_t)ttl);
    if (r != MOTORE_OK) {
        /* POST MORTEM (review, giro del 22-11): il record restava nel
         * WAL nonostante il motore rifiutasse, e al replay la put
         * risorgeva: stato dichiarato != stato durabile. Compensazione:
         * l'intenzione si ritira dal log (una del dopo la cancella).
         * Limite dichiarato: se la chiave era VIVA col vecchio valore,
         * la compensazione la seppellisce — nel mondo dell'OOM in cui
         * tutto questo vive, il veleno nel log sarebbe peggio. Se la
         * compensazione stessa cade, il WAL e' gia' rotto per conto
         * suo (wal_rollback) e ogni prossima put si rifiuta ad alta
         * voce: mai piu' veleno silenzioso. */
        if (s->wal &&
                wal_del(s->wal, chiave, kl, motore_adesso(s->mo)) != WAL_OK)
            payload_errore(out, MOTORE_ERR_IO,
                           "put refused AND the compensation failed:"
                           " the WAL is compromised, from here every"
                           " write is refused");
        else
            payload_errore(out, r, msg_motore(r));
        return 1;
    }
    JBUF_LIT(out, "{\"written\":true,\"ttl\":");
    jbuf_num(out, ttl);
    JBUF_LIT(out, "}");
    return 0;
}

/* [P13] una chiave toccata in questo turno. Non e' un diario e non e'
 * una seconda verita': e' la finestra che il prossimo `prefill` lega a due
 * a due. Si ferma al tetto dichiarato (otto) invece di crescere: un turno
 * da cento chiavi legherebbe tutto con tutto, cioe' rumore. */
static void turno_nota(mcp_t *s, const char *chiave, size_t kl)
{
    if (!s || !s->assoc || !chiave || kl == 0 || kl >= PREFETCH_ASSOC_CHIAVE)
        return;
    for (size_t i = 0; i < s->n_turno; i++)
        if (strlen(s->turno[i]) == kl && memcmp(s->turno[i], chiave, kl) == 0)
            return;                     /* gia' in questo turno            */
    if (s->n_turno >= PREFETCH_ASSOC_TURNO_MAX)
        return;
    memcpy(s->turno[s->n_turno], chiave, kl);
    s->turno[s->n_turno][kl] = 0;
    s->n_turno++;
}

static int tool_get(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t kl = 0;
    const char *chiave = arg_stringa(out, arg, FILO_A_KEY, &kl);
    if (!chiave)
        return 1;
    uint32_t vl = 0;
    const uint8_t *v = motore_get(s->mo, chiave, kl, &vl);
    if (!v) {
        JBUF_LIT(out, "null");        /* il silenzio e' onesto [M4] */
        return 0;
    }
    /* [S2] il click implicito: la chiave aperta era fra i risultati
     * dell'ultima cerca? Allora quella query ha portato a un colpo */
    ricerca_click(s, chiave, kl);
    /* il colpo del prefetcher [P7]: get con valore di una chiave
     * parcheggiata e viva. Contato una volta sola, qui. */
    if (s->pf)
        prefetch_tocca(s->pf, chiave, kl, s->richieste);
    turno_nota(s, chiave, kl);           /* [P13] servita in questo turno */
    motore_risposta_t r;
    r.chiave     = (const uint8_t *)chiave;
    r.chiave_len = (uint32_t)kl;
    r.valore     = v;
    r.valore_len = vl;
    r.confidenza = 1.0;                  /* l'esatto non mente [M3]   */
    scrivi_item(out, &r, 0);
    return 0;
}

/* [M12] l'anteprima BOUNDED: la finestra di contesto e' la risorsa
 * cara e la decide il LAYER, non il modello. La risposta dichiara
 * sempre TUTTO il patto: quanto entra (i primi byte_max byte), quanto
 * resta (byte_totali) e se e' stato tagliato (troncato) — il che,
 * per l'onesta' di casa, vale anche quando non taglia: falso e' una
 * risposta, non un'assenza. Chiave assente -> null, come get [M4]. */
static int tool_sbircia(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t kl = 0;
    const char *chiave = arg_stringa(out, arg, FILO_A_KEY, &kl);
    if (!chiave)
        return 1;
    double bd = 0;
    if (arg_intero(out, arg, FILO_A_BYTE_MAX, "an integer 1..4096",
                   1.0, 4096.0, 0, 128.0, &bd) != 0)
        return 1;
    uint32_t vl = 0;
    const uint8_t *v = motore_get(s->mo, chiave, kl, &vl);
    if (!v) {
        JBUF_LIT(out, "null");        /* il silenzio e' onesto [M4] */
        return 0;
    }
    /* [S2] il click implicito: la chiave aperta era fra i risultati
     * dell'ultima cerca? Allora quella query ha portato a un colpo */
    ricerca_click(s, chiave, kl);
    /* leggere e' leggere, anche in anticipo: il colpo del prefetcher
     * [P7] lo conta anche l'anteprima */
    if (s->pf)
        prefetch_tocca(s->pf, chiave, kl, s->richieste);
    size_t mostra = 0;
    int troncato = 0;
    taglia(vl, (size_t)bd, &mostra, &troncato);
    JBUF_LIT(out, "{\"" FILO_K_KEY "\":\"");
    jbuf_testo(out, chiave, kl);
    JBUF_LIT(out, "\",\"" FILO_K_VALUE "\":\"");
    jbuf_testo(out, (const char *)v, mostra);
    JBUF_LIT(out, "\",\"" FILO_K_TOTAL_BYTES "\":");
    jbuf_num(out, (double)vl);
    JBUF_LIT(out, ",\"" FILO_K_TRUNCATED "\":");
    if (troncato)
        JBUF_LIT(out, "true");
    else
        JBUF_LIT(out, "false");
    JBUF_LIT(out, "}");
    return 0;
}

/* [M15] il verbo composito: la scoperta completa in UN giro — il
 * valore col patto dichiarato [M12], la scadenza assoluta, i vicini
 * del namespace. Chiave assente -> null, come get [M4]. */
static int tool_tutto_di(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t kl = 0;
    const char *chiave = arg_stringa(out, arg, FILO_A_KEY, &kl);
    if (!chiave)
        return 1;
    double bd = 0;
    if (arg_intero(out, arg, FILO_A_BYTE_MAX,
                   "an integer 0..1048576 (0 = no limit)",
                   0.0, 1048576.0, 0, 0.0, &bd) != 0)
        return 1;
    double vd = 0;
    if (arg_intero(out, arg, FILO_A_NEIGHBOURS, "an integer 1..64",
                   1.0, 64.0, 0, 8.0, &vd) != 0)
        return 1;
    uint32_t vl = 0;
    const uint8_t *v = motore_get(s->mo, chiave, kl, &vl);
    if (!v) {
        JBUF_LIT(out, "null");        /* il silenzio e' onesto [M4] */
        return 0;
    }
    /* [S2] il click implicito: la chiave aperta era fra i risultati
     * dell'ultima cerca? Allora quella query ha portato a un colpo */
    ricerca_click(s, chiave, kl);
    /* leggere e' leggere, anche in un colpo solo: il colpo del
     * prefetcher [P7] si conta anche qui */
    if (s->pf)
        prefetch_tocca(s->pf, chiave, kl, s->richieste);
    size_t mostra = 0;
    int troncato = 0;
    taglia(vl, (size_t)bd, &mostra, &troncato);
    uint32_t morte = 0;
    int ha_scadenza = motore_scadenza(s->mo, chiave, kl, &morte) ==
                      MOTORE_OK;
    /* la scadenza non puo' mancare a una chiave che la get ha appena
     * restituito (stesso istante, l'orologio non si muove da solo
     * [I8]): se manca e' un'anomalia di contratto, e si dice [M4],
     * non si tace e non si inventa */
    /* il namespace: prefisso fino all'ultima '/', inclusa (senza '/'
     * e' "" = l'intera arena, dichiarato in description [M15]) */
    size_t plen = 0;
    for (size_t i = kl; i > 0; i--) {
        if (chiave[i - 1] == '/') {
            plen = i;
            break;
        }
    }
    char *tetto = malloc(plen + 4);
    if (!tetto) {
        payload_errore(out, -32603, "out of memory for the neighbours");
        return 1;
    }
    memcpy(tetto, chiave, plen);
    memset(tetto + plen, 0xFF, 4);   /* l'idioma di casa (prefetch.c):
                                      * chiavi ASCII, 4 volte 0xFF e' */
    motore_risposta_t risp[64];     /* oltre ogni chiave del prefisso */
    size_t totali = 0;
    size_t n = motore_intervallo(s->mo, chiave, plen, tetto, plen + 4,
                                 (size_t)vd, risp, &totali, NULL);
    free(tetto);
    JBUF_LIT(out, "{\"" FILO_K_KEY "\":\"");
    jbuf_testo(out, chiave, kl);
    JBUF_LIT(out, "\",\"" FILO_K_VALUE "\":\"");
    jbuf_testo(out, (const char *)v, mostra);
    JBUF_LIT(out, "\",\"" FILO_K_TOTAL_BYTES "\":");
    jbuf_num(out, (double)vl);
    JBUF_LIT(out, ",\"" FILO_K_TRUNCATED "\":");
    /* MAI un ternario di literal dentro JBUF_LIT: sizeof("true":"false")
     * degrada a sizeof(char*) e il buffer ingoia NUL — la storia sta in
     * post-mortem.md; qui il ramo si scrive esplicito */
    if (troncato)
        JBUF_LIT(out, "true");
    else
        JBUF_LIT(out, "false");
    JBUF_LIT(out, ",\"expires\":");
    if (ha_scadenza)
        jbuf_num(out, (double)morte);
    else
        JBUF_LIT(out, "null");      /* l'anomalia dichiarata, mai taciuta */
    JBUF_LIT(out, ",\"neighbours\":{\"prefix\":\"");
    jbuf_testo(out, chiave, plen);
    JBUF_LIT(out, "\",\"" FILO_K_TOTAL "\":");
    jbuf_num(out, (double)totali);
    JBUF_LIT(out, ",\"" FILO_K_MATCHES "\":[");
    for (size_t i = 0; i < n; i++) {
        if (i)
            JBUF_LIT(out, ",");
        JBUF_LIT(out, "\"");
        jbuf_testo(out, (const char *)risp[i].chiave, risp[i].chiave_len);
        JBUF_LIT(out, "\"");
    }
    JBUF_LIT(out, "]}}");
    return 0;
}

static int tool_chiedi(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t ql = 0;
    const char *query = arg_stringa(out, arg, FILO_A_QUERY, &ql);
    if (!query)
        return 1;
    /* il range e' quello che la description ha sempre dichiarato
     * (1..8): prima si troncava in silenzio, oggi insegna — la
     * disciplina dei numeri sporchi (NaN, frazioni: gialli della
     * review del capitolo 11) vive in arg_intero, una volta sola */
    double kd = 0;
    if (arg_intero(out, arg, FILO_A_K, "an integer 1..8",
                   1.0, (double)CHIEDI_K_MAX, 0,
                   (double)CHIEDI_K_MAX, &kd) != 0)
        return 1;
    double bd = 0;
    if (arg_intero(out, arg, FILO_A_BYTE_MAX,
                   "an integer 0..1048576 (0 = no limit)",
                   0.0, 1048576.0, 0, 0.0, &bd) != 0)
        return 1;
    size_t k = (size_t)kd;
    motore_risposta_t risp[CHIEDI_K_MAX];
    size_t n = motore_chiedi(s->mo, query, ql, k, risp, NULL);
    if (bd == 0) {
        /* nessun budget: il comportamento di sempre, byte per byte */
        JBUF_LIT(out, "[");               /* vuoto = silenzio [M4]     */
        for (size_t i = 0; i < n; i++) {
            if (i)
                JBUF_LIT(out, ",");
            scrivi_item(out, &risp[i], 0);
        }
        JBUF_LIT(out, "]");
        return 0;
    }
    /* [M13] col budget la forma cambia: l'array taceva sulle voci che
     * non salgono, l'oggetto le conta in omessi — il troncamento si
     * dichiara, mai si mente per omissione */
    JBUF_LIT(out, "{\"" FILO_K_MATCHES "\":[");
    size_t omessi = 0;
    scrivi_lista_budget(out, risp, n, (size_t)bd, &omessi);
    JBUF_LIT(out, "],\"" FILO_K_OMITTED "\":");
    jbuf_num(out, (double)omessi);
    JBUF_LIT(out, "}");
    return 0;
}

static int tool_intervallo(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t dal = 0, al = 0;
    const char *da = arg_stringa(out, arg, FILO_A_FROM, &dal);
    if (!da)
        return 1;
    const char *a = arg_stringa(out, arg, FILO_A_TO, &al);
    if (!a)
        return 1;
    /* il range 1..64 che la description dichiara: il default resta
     * meta' del cap, come sempre */
    double kd = 0;
    if (arg_intero(out, arg, FILO_A_K, "an integer 1..64",
                   1.0, (double)INTERVALLO_K_MAX, 0,
                   (double)(INTERVALLO_K_MAX / 2), &kd) != 0)
        return 1;
    double bd = 0;
    if (arg_intero(out, arg, FILO_A_BYTE_MAX,
                   "an integer 0..1048576 (0 = no limit)",
                   0.0, 1048576.0, 0, 0.0, &bd) != 0)
        return 1;
    size_t k = (size_t)kd;
    motore_risposta_t risp[INTERVALLO_K_MAX];
    size_t totali = 0;
    size_t n = motore_intervallo(s->mo, da, dal, a, al, k, risp,
                                 &totali, NULL);
    if (bd == 0) {
        /* nessun budget: il batch PIU' il totale [M2], di sempre */
        JBUF_LIT(out, "{\"" FILO_K_TOTAL "\":");
        jbuf_num(out, (double)totali);
        JBUF_LIT(out, ",\"" FILO_K_MATCHES "\":[");
        for (size_t i = 0; i < n; i++) {
            if (i)
                JBUF_LIT(out, ",");
            scrivi_item(out, &risp[i], 0);
        }
        JBUF_LIT(out, "]}");
        return 0;
    }
    /* [M13] col budget: il totale dichiara quante corrispondenze ci
     * sono, omessi quante il budget ha lasciato a terra */
    JBUF_LIT(out, "{\"" FILO_K_TOTAL "\":");
    jbuf_num(out, (double)totali);
    JBUF_LIT(out, ",\"" FILO_K_MATCHES "\":[");
    size_t omessi = 0;
    scrivi_lista_budget(out, risp, n, (size_t)bd, &omessi);
    JBUF_LIT(out, "],\"" FILO_K_OMITTED "\":");
    jbuf_num(out, (double)omessi);
    JBUF_LIT(out, "}");
    return 0;
}

static int tool_presente(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    const jval_t *arr = json_get(arg, FILO_A_KEYS);
    if (!arr || arr->tipo != J_ARR || arr->n == 0) {
        payload_errore_arg(out, "keys",
                           "a non-empty array of strings", arr);
        return 1;
    }
    if (arr->n > PRESENTE_BATCH_MAX) {
        payload_errore(out, -32602, "max 256 keys per call");
        return 1;
    }
    for (size_t i = 0; i < arr->n; i++) {
        if (!json_str(arr->figli[i], NULL)) {
            char msg[128];
            snprintf(msg, sizeof msg,
                     "the argument 'keys' must be an array of"
                     " strings: element %zu is not one", i);
            payload_errore(out, -32602, msg);
            return 1;
        }
    }
    JBUF_LIT(out, "[");               /* N verdetti, una chiamata [M5] */
    for (size_t i = 0; i < arr->n; i++) {
        size_t kl = 0;
        const char *chiave = json_str(arr->figli[i], &kl);
        if (i)
            JBUF_LIT(out, ",");
        jbuf_num(out, (double)motore_presente(s->mo, chiave, kl));
    }
    JBUF_LIT(out, "]");
    return 0;
}

static int tool_del(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t kl = 0;
    const char *chiave = arg_stringa(out, arg, FILO_A_KEY, &kl);
    if (!chiave)
        return 1;
    /* la vittima si fotografa PRIMA (la get e' a costo ~zero): se il
     * motore poi rifiuta per memoria, la compensazione la rimette nel
     * log — il TTL si perde, limite dichiarato del mondo-OOM. Per la
     * MANCA non serve nulla: il DEL di una chiave assente al replay e'
     * legale per contratto [W5]. */
    uint32_t vl_vecchia = 0;
    const uint8_t *vecchio = motore_get(s->mo, chiave, kl, &vl_vecchia);
    /* il tombstone si inchiostra prima [W1]; al replay il DEL di una
     * chiave assente e' legale: puo' essere scaduta per conto suo [W5] */
    if (s->wal && wal_del(s->wal, chiave, kl,
                          motore_adesso(s->mo)) != WAL_OK) {
        payload_errore(out, MOTORE_ERR_IO,
                        "WAL not writable: delete refused (durability or nothing)");
        return 1;
    }
    int r = motore_del(s->mo, chiave, kl);
    if (r != MOTORE_OK) {
        if (r == MOTORE_ERR_MANCA || !vecchio) {
            payload_errore(out, r, msg_motore(r));
            return 1;                  /* assente: il replay fa lo
                                          * stesso, legale [W5]         */
        }
        /* POST MORTEM (review, rossi del 22-11, il gemello della put):
         * senza compensazione, il replay uccideva cio' che il vivo
         * aveva risparmiato — la fotografia va rinchiostrata. Se pure
         * la compensazione cade, il WAL e' rotto per conto suo e ogni
         * prossima scrittura si rifiuta ad alta voce. */
        if (s->wal &&
                wal_put(s->wal, chiave, kl, (const char *)vecchio,
                        vl_vecchia, 0,
                        motore_adesso(s->mo)) == WAL_OK)
            payload_errore(out, r, msg_motore(r));
        else
            payload_errore(out, MOTORE_ERR_IO,
                          "delete refused AND the compensation failed:"
                          " the WAL is compromised, from here every"
                          " write is refused");
        return 1;
    }
    JBUF_LIT(out, "{\"deleted\":true}");
    return 0;
}

/* [I15] le due manopole della promozione, lette ad ogni `advance` (non
 * una volta per processo come il modo [M17]): qui non si cambia il
 * catalogo sotto i piedi a nessuno, si cambia una POLICY di memoria, e il
 * banco deve poterla muovere fra un turno e l'altro. Default: tre tocchi
 * e un giro d'anello. Un valore che non e' un numero si ignora in
 * silenzio? No: si tiene il default, e lo si dice su stderr, perche' un
 * refuso in una variabile d'ambiente non deve diventare una politica
 * muta. */
#define PROMOZIONE_SOGLIA   3u
#define PROMOZIONE_FINESTRA 4096u

static uint32_t manopola_u32(const char *nome, uint32_t difetto)
{
    const char *t = getenv(nome);
    if (!t || !*t)
        return difetto;
    char *fine = NULL;
    unsigned long v = strtoul(t, &fine, 10);
    if (!fine || *fine != 0 || v > 4294967295ul) {
        fprintf(stderr, "[mcp] %s=\"%s\" non e' un intero: tengo il default"
                        " %u\n", nome, t, difetto);
        return difetto;
    }
    return (uint32_t)v;
}

static int tool_avanza(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    double td = 0;
    if (arg_intero(out, arg, FILO_A_NOW, "an integer 0..4294967295",
                   0.0, 4294967295.0, 1, 0.0, &td) != 0)
        return 1;
    motore_avanza(s->mo, (uint32_t)td);   /* l'orologio e' tuo [M6][I8] */
    /* [I15] e chi muove l'orologio e' l'unico che puo' dire chi e' stato
     * servito abbastanza di recente: la promozione cavalca `advance` e
     * non ha un timer suo. Chi non avanza non promuove — dichiarato,
     * come per il TTL. */
    size_t salite = motore_promuovi(s->mo,
                                    manopola_u32("MOTORE_SOGLIA_PROMOZIONE",
                                                 PROMOZIONE_SOGLIA),
                                    manopola_u32("MOTORE_FINESTRA_PROMOZIONE",
                                                 PROMOZIONE_FINESTRA));
    JBUF_LIT(out, "{\"now\":");
    jbuf_num(out, (double)motore_adesso(s->mo));
    JBUF_LIT(out, ",\"" FILO_K_PROMOTED "\":");
    jbuf_num(out, (double)salite);
    JBUF_LIT(out, "}");
    return 0;
}

static int tool_audit(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    (void)arg;                            /* audit non prende ordini   */
    size_t dichiarate = 0;
    size_t vive = motore_audit(s->mo, &dichiarate);
    JBUF_LIT(out, "{\"" FILO_K_LIVE "\":");
    jbuf_num(out, (double)vive);
    JBUF_LIT(out, ",\"" FILO_K_DECLARED "\":");
    jbuf_num(out, (double)dichiarate);
    JBUF_LIT(out, ",\"" FILO_K_COHERENT "\":");
    if (vive == dichiarate)
        JBUF_LIT(out, "true");
    else
        JBUF_LIT(out, "false");
    /* [I14] quante voci effimere questa put ha sacrificato finora: il
     * muro dell'arena e' una politica, e una politica si conta */
    JBUF_LIT(out, ",\"" FILO_K_EVICTED "\":");
    jbuf_num(out, (double)motore_evitte(s->mo));
    /* [I15] il testimone: quante effimere sono salite al registro
     * durevole da quando il processo e' vivo */
    JBUF_LIT(out, ",\"" FILO_K_PROMOTED "\":");
    jbuf_num(out, (double)motore_promosse(s->mo));
    /* [P13] il grafo appreso: quanti nodi, e quante chiavi ha in mano il
     * turno aperto. Un grafo che non si puo' guardare non si puo' capire. */
    JBUF_LIT(out, ",\"" FILO_K_ASSOC "\":");
    jbuf_num(out, (double)prefetch_assoc_nodi(s->assoc));
    JBUF_LIT(out, ",\"" FILO_K_TURN "\":");
    jbuf_num(out, (double)s->n_turno);
    JBUF_LIT(out, "}");
    return 0;
}

/* [M23] IL NOME DEL SALVA: se non lo dai, e' il file che questo server
 * POSSIEDE. Prima era obbligatorio, e un nome relativo si risolveva
 * nella cwd del PROCESSO — che per un server lanciato da un connettore
 * non e' la cartella del db. Il 10-12 e' successo esattamente questo:
 * `salva memoria.db` ha scritto uno snapshot nella home dell'utente
 * mentre il db del repo restava di 12 byte, e il prefetcher (che legge
 * lo snapshot) e' rimasto muto per giorni. La regola ora e' quella che
 * chi chiama si aspetta:
 *   - nessun nome  -> il file del db (e il WAL si taglia [W5]);
 *   - nome relativo -> nella CARTELLA DEL DB, non nella cwd;
 *   - nome assoluto -> com'e' scritto (salvare altrove resta possibile).
 * Un db in memoria non ha un file: li' il nome mancante e' un errore
 * che insegna, non un default inventato. */
static const char *nome_di_salvataggio(const mcp_t *s, const char *nome,
                                       char *buf, size_t cap)
{
    if (!nome)                           /* NULL = "usa il file del db" */
        return s->percorso_db[0] ? s->percorso_db : NULL;
    if (!s->percorso_db[0])
        return nome;                     /* db in memoria: il nome e' suo */

    int assoluto = 0;
    if (nome[0] == '/' || nome[0] == '\\')
        assoluto = 1;
    else if (nome[0] && nome[1] == ':')
        assoluto = 1;                    /* Windows: C:... */
    if (assoluto)
        return nome;

    /* il nome si risolve dove vive il db: la stessa cartella del suo file */
    const char *ultimo = NULL;
    for (const char *p = s->percorso_db; *p; p++)
        if (*p == '/' || *p == '\\')
            ultimo = p;
    if (!ultimo)
        return nome;                     /* il db e' gia' un nome nudo */
    size_t dl = (size_t)(ultimo - s->percorso_db) + 1;
    size_t nl = strlen(nome);
    if (dl + nl + 1 > cap)
        return nome;                     /* troppo lungo: si prova com'e' */
    memcpy(buf, s->percorso_db, dl);
    memcpy(buf + dl, nome, nl + 1);
    return buf;
}

static int tool_salva(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    const jval_t *jv = json_get(arg, FILO_A_NAME);
    const char *nome = NULL;
    if (jv && jv->tipo == J_NULL) {
        jv = NULL;                       /* null = "non l'ho dato" */
    } else if (jv && (jv->tipo != J_STR || jv->str_len == 0)) {
        payload_errore_arg(out, "name",
                           "a non-empty string, or nothing to save"
                           " into the db file", jv);
        return 1;
    }
    char risolto[1024];
    const char *richiesto = jv ? jv->str : NULL;
    if (!richiesto && !s->percorso_db[0]) {
        payload_errore(out, -32602,
                       "this db lives in memory and has no file: give me a"
                       " name (save name=...), or open the server on a"
                       " path");
        return 1;
    }
    nome = nome_di_salvataggio(s, richiesto, risolto, sizeof risolto);
    if (!nome) {
        payload_errore(out, -32602,
                       "this db lives in memory and has no file: give me a"
                       " name (save name=...)");
        return 1;
    }
    /* [S3] la tabella della ricerca viaggia nel db PRIMA dello snapshot:
     * eredita il WAL [W1] e il formato del file non cambia di un byte.
     * Zero voci = la chiave riservata si cancella: un db senza giudizi
     * non porta con se' un log vuoto */
    if (s->ric) {
        static char logbuf[64 * 1024];
        size_t bl = ricerca_serializza(s->ric, logbuf, sizeof logbuf);
        if (bl > 0)
            (void)motore_put(s->mo, RICERCA_LOG_CHIAVE,
                             RICERCA_LOG_CHIAVE_LEN, logbuf, bl, 0);
        else
            (void)motore_del(s->mo, RICERCA_LOG_CHIAVE,
                             RICERCA_LOG_CHIAVE_LEN);
    }
    int r = motore_salva(s->mo, nome);
    if (r != MOTORE_OK) {
        payload_errore(out, r, msg_motore(r));
        return 1;
    }
    /* il taglio del WAL viene DOPO lo snapshot, e SOLO se lo snapshot
     * e' tornato sullo stesso file che il WAL custodisce [W5]: salvare
     * altrove non taglia il log di un altro db */
    char canonico_nome[512];
    int stesso_file = 0;
    if (s->wal && percorso_canonico(nome, canonico_nome,
                                    sizeof canonico_nome) == 0)
        stesso_file = strcmp(canonico_nome, s->percorso_db) == 0;
    if (s->wal && stesso_file) {
        if (wal_taglia(s->wal) != WAL_OK) {
            payload_errore(out, MOTORE_ERR_IO,
                           "snapshot saved but the WAL was not truncated: retry the save");
            return 1;
        }
    }
    JBUF_LIT(out, "{\"" FILO_K_SAVED "\":true}");
    return 0;
}

/* la MISURA del capitolo 12 [P8]: numeri, niente prosa. Il gate e'
 * dell'agente che legge: hit_rate basso = la speculazione inquina
 * piu' di quanto risparmia, e il dato e' onesto anche quando
 * smentisce l'idea. */
/* [M19] LE METRICHE: l'arena che si guarda, per chi non puo' aprirla.
 * Il visualizzatore (ui.c) e' il primo cliente: vive FUORI dal processo che
 * possiede il db, quindi non puo' chiamare motore_metriche() e non deve
 * prenderne il lucchetto [I11]. Questa porta gli da' gli stessi numeri con
 * la stessa derivazione — e siccome e' la porta di tutti, un domani vale
 * anche per un cruscotto, un test, un allarme.
 *
 * READ-ONLY: non scrive, non muove il tick [I8], non butta spazzatura.
 * Il CONTEGGIO indipendente [I7] viaggia accanto al contatore dichiarato:
 * e' l'unico modo perche' chi guarda veda la divergenza invece di
 * ereditarne una delle due meta'. */
/* [I13][M22] come_vive: la carta d'identita' di una chiave, l'analogo
 * del `OBJECT ENCODING` di Redis per un motore che non ha encoding ma ha
 * un RECORD.
 *
 * Perche' un verbo e non un campo di `tutto_di`: la diagnosi ha un
 * pubblico diverso. Chi legge un valore vuole il valore; chi chiede come
 * una chiave VIVE sta cercando un guasto (una sepoltura pigra, un bloom
 * stantio, una firma che non c'e', un record che pesa troppo). Sono due
 * domande, e mescolarle vorrebbe dire pagare la diagnosi a ogni lettura.
 *
 * VERBO DI SERVIZIO [M18]: risponde in ogni modo e non compare in
 * tools/list. Non e' un verbo del modello, e' il verbo di chi guarda -
 * la stessa regola di `metriche`.
 *
 * ONESTA': una chiave assente ha la sua carta lo stesso, e se il bloom la
 * dichiara presente lo dice, perche' quella e' una falsa positiva
 * (0,777% misurato) o un filtro stantio [I9] - e tacerlo sarebbe
 * nascondere proprio il dato che si cercava. */
static int tool_come_vive(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t kl = 0;
    const char *chiave = arg_stringa(out, arg, FILO_A_KEY, &kl);
    if (!chiave)
        return 1;
    motore_carta_t c;
    if (motore_carta(s->mo, chiave, kl, &c) != MOTORE_OK) {
        payload_errore(out, -32603,
                       "the derivatives are stale and cannot be repaired: the"
                       " card would not be true");
        return 1;
    }
    JBUF_LIT(out, "{\"" FILO_K_KEY "\":\"");
    jbuf_testo(out, chiave, kl);
    JBUF_LIT(out, "\",\"state\":\"");
    if (c.stato == MOTORE_CARTA_VIVA)
        JBUF_LIT(out, "alive");
    else if (c.stato == MOTORE_CARTA_SCADUTA)
        JBUF_LIT(out, "expired_unburied");
    else
        JBUF_LIT(out, "absent");
    JBUF_LIT(out, "\",\"" FILO_K_BLOOM "\":");
    if (c.bloom)
        JBUF_LIT(out, "true");
    else
        JBUF_LIT(out, "false");
    JBUF_LIT(out, ",\"" FILO_K_TICK "\":");
    jbuf_num(out, (double)motore_adesso(s->mo));
    if (c.stato == MOTORE_CARTA_ASSENTE) {
        if (c.bloom)
            JBUF_LIT(out, ",\"note\":\"the bloom declares it PRESENT but the"
                         " key is not there: false positive (0.777% measured)"
                         " or a stale filter until the next"
                         " recomposition [I9]\"");
        JBUF_LIT(out, "}");
        return 0;
    }
    JBUF_LIT(out, ",\"region\":\"");
    if (c.ordinata)
        JBUF_LIT(out, "sorted");
    else
        JBUF_LIT(out, "young");
    JBUF_LIT(out, "\",\"born\":");
    jbuf_num(out, (double)c.nato);
    JBUF_LIT(out, ",\"ttl\":");
    jbuf_num(out, (double)c.ttl);
    JBUF_LIT(out, ",\"expires\":");
    jbuf_num(out, (double)c.scadenza);
    /* [I14] il calore: e' la carta di come una chiave VIVE, e quanto e'
     * servita e' parte della risposta. Zero significa "mai toccata da
     * quando questo processo e' vivo" — il calore non va su disco. */
    {
        uint32_t tocchi = 0, ultimo = 0;
        if (motore_calore(s->mo, chiave, kl, &tocchi, &ultimo)) {
            JBUF_LIT(out, ",\"" FILO_K_TOUCHES "\":");
            jbuf_num(out, (double)tocchi);
            JBUF_LIT(out, ",\"" FILO_K_LAST "\":");
            jbuf_num(out, (double)ultimo);
        }
    }
    JBUF_LIT(out, ",\"signature\":");
    if (c.firma)
        JBUF_LIT(out, "true");
    else
        JBUF_LIT(out, "false");
    JBUF_LIT(out, ",\"byte\":{\"header\":24,\"" FILO_K_KEY "\":");
    jbuf_num(out, (double)c.chiave_len);
    JBUF_LIT(out, ",\"" FILO_K_VALUE "\":");
    jbuf_num(out, (double)c.valore_len);
    JBUF_LIT(out, ",\"record\":");
    jbuf_num(out, (double)c.byte_record);
    JBUF_LIT(out, ",\"signature\":");
    jbuf_num(out, (double)c.byte_firma);
    JBUF_LIT(out, ",\"arena_per_mille\":");
    jbuf_num(out, (double)c.arena_mille);
    JBUF_LIT(out, "}");
    if (c.stato == MOTORE_CARTA_SCADUTA)
        JBUF_LIT(out, ",\"note\":\"the TTL killed it: the burial happens"
                     " at the first read that meets it [I3], or at the"
                     " next advance\"");
    JBUF_LIT(out, "}");
    return 0;
}

static int tool_metriche(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    (void)arg;                            /* nessun ordine: solo lettura */
    motore_metriche_t v;
    motore_metriche(s->mo, &v);
    size_t dichiarate = 0;
    size_t contate = motore_audit(s->mo, &dichiarate);
    JBUF_LIT(out, "{\"" FILO_K_ARENA "\":{\"" FILO_K_USED "\":");
    jbuf_num(out, (double)v.usato);
    JBUF_LIT(out, ",\"" FILO_K_CAPACITY "\":");
    jbuf_num(out, (double)v.capacita);
    JBUF_LIT(out, ",\"" FILO_K_CAPACITY_MAX "\":");
    jbuf_num(out, (double)v.capacita_max);
    JBUF_LIT(out, ",\"" FILO_K_GARBAGE "\":");
    jbuf_num(out, (double)v.spazzatura);
    JBUF_LIT(out, "},\"" FILO_K_LIVE "\":{\"" FILO_K_COUNTED "\":");
    jbuf_num(out, (double)contate);
    JBUF_LIT(out, ",\"" FILO_K_DECLARED "\":");
    jbuf_num(out, (double)dichiarate);
    JBUF_LIT(out, ",\"" FILO_K_COHERENT "\":");
    if (contate == dichiarate)
        JBUF_LIT(out, "true");
    else
        JBUF_LIT(out, "false");
    JBUF_LIT(out, "},\"" FILO_K_ENTRIES "\":");
    jbuf_num(out, (double)v.voci);
    JBUF_LIT(out, ",\"" FILO_K_SLOTS "\":{\"" FILO_K_TOTAL "\":");
    jbuf_num(out, (double)v.slot);
    JBUF_LIT(out, ",\"" FILO_K_ENTRY "\":");
    jbuf_num(out, (double)v.entry);
    JBUF_LIT(out, ",\"" FILO_K_TOMBSTONES "\":");
    jbuf_num(out, (double)v.tomb);
    JBUF_LIT(out, ",\"" FILO_K_LOAD_X10 "\":");
    jbuf_num(out, (double)v.load_factor_x10);
    JBUF_LIT(out, "},\"" FILO_K_BLOOM "\":{\"" FILO_K_BITS "\":");
    jbuf_num(out, (double)v.bloom_m);
    JBUF_LIT(out, ",\"" FILO_K_PROBES_SAVED "\":");
    jbuf_num(out, (double)v.sonde_risparmiate);
    JBUF_LIT(out, "},\"" FILO_K_TIME "\":{\"" FILO_K_EXPIRED_BATCH "\":");
    jbuf_num(out, (double)v.scadute_batch);
    JBUF_LIT(out, "},\"" FILO_K_ORDER "\":{\"" FILO_K_SORTED_UNTIL "\":");
    jbuf_num(out, (double)v.ordinato_fino);
    JBUF_LIT(out, ",\"" FILO_K_FENCE "\":");
    jbuf_num(out, (double)v.recinto);
    JBUF_LIT(out, "},\"" FILO_K_INDEX "\":{\""
                 FILO_K_BANKS_BN "\":");
    jbuf_num(out, (double)motore_banchi_bn(s->mo));
    JBUF_LIT(out, ",\"" FILO_K_BANKS_BYTES "\":");
    jbuf_num(out, (double)motore_banchi_byte(s->mo));
    JBUF_LIT(out, "},\"" FILO_K_TICK "\":");
    jbuf_num(out, (double)v.tick);
    JBUF_LIT(out, ",\"" FILO_K_FAULT "\":");
    if (v.guasto)
        JBUF_LIT(out, "true");
    else
        JBUF_LIT(out, "false");
    JBUF_LIT(out, "}");
    return 0;
}

static int tool_prefetch_stat(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    (void)arg;                            /* la misura non prende ordini */
    if (!s->pf) {
        payload_errore(out, -32602,
                       "the parking lot only lives on a file db");
        return 1;
    }
    uint64_t parcheggiate = 0, vive = 0, hit = 0, morte = 0;
    uint64_t spesa = 0, risparmio = 0;
    uint64_t hit_libere = 0, hit_indotte = 0, risparmio_libero = 0;
    prefetch_stat(s->pf, s->richieste, &parcheggiate, &vive, &hit,
                  &morte, &spesa, &risparmio,
                  &hit_libere, &hit_indotte, &risparmio_libero);
    JBUF_LIT(out, "{\"" FILO_K_STAGED "\":");
    jbuf_num(out, (double)parcheggiate);
    JBUF_LIT(out, ",\"" FILO_K_LIVE "\":");
    jbuf_num(out, (double)vive);
    JBUF_LIT(out, ",\"hit\":");
    jbuf_num(out, (double)hit);
    JBUF_LIT(out, ",\"hit_free\":");
    jbuf_num(out, (double)hit_libere);
    JBUF_LIT(out, ",\"hit_induced\":");
    jbuf_num(out, (double)hit_indotte);
    JBUF_LIT(out, ",\"deaths\":");
    jbuf_num(out, (double)morte);
    JBUF_LIT(out, ",\"" FILO_K_HIT_RATE "\":");
    if (parcheggiate > 0)
        jbuf_num(out, (double)hit / (double)parcheggiate);
    else
        JBUF_LIT(out, "null");        /* nessuna predizione: nessun
                                          tasso, non zero finto [M4] */
    JBUF_LIT(out, ",\"handle_cost\":");
    jbuf_num(out, (double)spesa);
    JBUF_LIT(out, ",\"saved_bytes\":");
    jbuf_num(out, (double)risparmio);
    JBUF_LIT(out, ",\"saved_bytes_free\":");
    jbuf_num(out, (double)risparmio_libero);
    JBUF_LIT(out, ",\"" FILO_K_THRESHOLD "\":");
    jbuf_num(out, prefetch_soglia_corrente(s->pf));
    JBUF_LIT(out, ",\"" FILO_K_BALANCE "\":");
    /* il bilancio e' SIGNED: senza colpi la spesa vince, e il
     * numero deve dirlo (risparmio - spesa tra uint64_t faceva
     * il giro di 2^64: 1.8e19 invece di -108 — post mortem) */
    jbuf_num(out, (double)((int64_t)risparmio - (int64_t)spesa));
    JBUF_LIT(out, "}");
    return 0;
}

/* [M18] il PACCO del braccio prefill: le chiavi che servira' — e i
 * loro valori — per il turno che l'agente sta per pensare. Le sceglie
 * il PREFETCHER con la decisione relativa [P12]; qui non si predice
 * niente, si serve. Read-only: nessuna scrittura, nessun tick [M6],
 * nessun colpo contato nel parcheggio [P7] (il merito e' della lettura
 * dell'agente, o la MISURA [P8] mangerebbe se stessa).
 * Il budget e' il patto [M13], cornice compresa; "byte" e' il pacco
 * vero misurato sul buffer, cornice esclusa. */
#define PREFILL_BYTE_MAX   4096   /* il tetto dichiarato dell'argomento  */
#define PREFILL_BYTE_DEF   1024   /* il default della description        */
#define PREFILL_CODA         40   /* la coda che il pacco scrive DOPO la
                                   * lista — ],"byte":NNNN,"truncated":true}
                                   * — riservata PRIMA [M13]: il conto
                                   * peggiore sono 37 byte              */

static int tool_prefill(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t tl = 0;
    const char *traccia = arg_stringa(out, arg, FILO_A_TRACE, &tl);
    if (!traccia)
        return 1;
    double bd = 0;
    if (arg_intero(out, arg, FILO_A_BYTE_MAX,
                   "an integer 0..4096 (0 = no limit)",
                   0.0, (double)PREFILL_BYTE_MAX, 0,
                   (double)PREFILL_BYTE_DEF, &bd) != 0)
        return 1;

    /* [P13] IL TURNO PRECEDENTE SI IMPARA ADESSO, prima di accendere: il
     * `prefill` e' il confine del turno (uno per messaggio dell'utente), e
     * l'ordine conta — imparare dopo vorrebbe dire accendere con un grafo
     * che contiene gia' il turno che si sta servendo, cioe' far parlare
     * l'associazione di se stessa. */
    if (s->assoc) {
        const char *punt[PREFETCH_ASSOC_TURNO_MAX];
        for (size_t i = 0; i < s->n_turno; i++)
            punt[i] = s->turno[i];
        prefetch_assoc_impara(s->assoc, punt, s->n_turno,
                              motore_adesso(s->mo));
        s->n_turno = 0;                  /* il turno e' chiuso            */
    }

    /* la decisione e' del prefetcher [P12]: il layer non ha una soglia
     * propria, e non ne vuole una — due soglie sarebbero due bug */
    prefetch_predizione_t pred[PREFETCH_PREDIZIONI_MAX];
    size_t n = prefetch_predici_associativo(s->mo, s->assoc, s->lessico,
                                            motore_adesso(s->mo),
                                            traccia, tl, pred,
                                            PREFETCH_PREDIZIONI_MAX);
    /* il ponte verso le funzioni di taglio di [M12]/[M13]: la voce del
     * pacco ha la STESSA forma dell'item (chiave, valore, confidenza),
     * quindi la stessa derivazione — mai una seconda copia */
    motore_risposta_t voci[PREFETCH_PREDIZIONI_MAX];
    size_t nv = 0;
    for (size_t i = 0; i < n; i++) {
        uint32_t vl = 0;
        const uint8_t *v = motore_get(s->mo, pred[i].chiave,
                                      pred[i].chiave_len, &vl);
        if (!v)
            continue;          /* la viva e' sparita fra predizione e
                                * lettura: la voce tace [M4] — in-process
                                * non puo' accadere, e se accade non si
                                * inventa */
        voci[nv].chiave = (const uint8_t *)pred[i].chiave;
        voci[nv].chiave_len = (uint32_t)pred[i].chiave_len;
        voci[nv].valore = v;
        voci[nv].valore_len = vl;
        voci[nv].confidenza = pred[i].confidenza;
        nv++;
    }

    JBUF_LIT(out, "{\"" FILO_K_ENTRIES "\":[");
    size_t inizio = out->n;      /* il pacco comincia qui: "byte" e' la
                                  * sua dimensione MISURATA sul buffer */
    size_t omessi = 0, troncate = 0;
    if (bd == 0) {
        /* 0 = nessun limite dichiarato [M13]: le voci intere, sempre */
        for (size_t i = 0; i < nv; i++) {
            if (i)
                JBUF_LIT(out, ",");
            scrivi_item(out, &voci[i], 0);
        }
    } else {
        lista_budget(out, voci, nv, (size_t)bd, PREFILL_CODA,
                     &omessi, &troncate);
    }
    size_t byte = out->n - inizio;
    JBUF_LIT(out, "],\"byte\":");
    jbuf_num(out, (double)byte);
    JBUF_LIT(out, ",\"" FILO_K_TRUNCATED "\":");
    /* il troncato e' SEMPRE dichiarato [M13]: una voce tagliata o una
     * voce omessa sono due tagli, e il pacco lo dice in un campo solo
     * perche' al chiamante serve una risposta sola: e' completo? */
    if (omessi > 0 || troncate > 0)
        JBUF_LIT(out, "true");
    else
        JBUF_LIT(out, "false");
    JBUF_LIT(out, "}");
    return 0;
}

/* ------------------------------------- [M16] la ricerca permissiva */

/* i numeri del contratto, in un posto solo: chi cambia la scala la
 * cambia QUI, e il commento sopra dice perche' (vedi [M16]) */
#define CERCA_K_MAX           32   /* voci per chiamata: token, non RAM  */
#define CERCA_K_DEFAULT        5
#define CERCA_TOKENS_MAX       8   /* token della query: oltre, si taglia */
#define CERCA_TOKEN_MIN_LEN    2   /* un carattere cerca il mondo intero */
#define CERCA_TOK_MIN_REFUSO   3   /* sotto: il refuso e' rumore         */
#define CERCA_QUERY_MAX      256   /* byte di query normalizzata         */
#define CERCA_CHIAVE_MAX     512   /* byte di chiave normalizzata        */
#define CERCA_SEG_MAX         64   /* segmenti guardati per chiave       */
#define CERCA_CHIAVI_MAX   65536   /* tetto del scan (come [P10])        */
#define CERCA_SOGLIA        0.35   /* sotto: rumore, non "forse"         */
#define CERCA_CONF_MAX      0.95   /* 1.0 e' la firma dell'esatto        */

/* la scala di specificita' [M16]: numeri, non gusto */
#define CERCA_P_NOME_ESATTO  1.00
#define CERCA_P_ESATTO       0.93
#define CERCA_P_NOME_INIZIO  0.88
#define CERCA_P_INIZIO       0.82
#define CERCA_P_NOME_DENTRO  0.78
#define CERCA_P_DENTRO       0.72
#define CERCA_P_NOME_REFUSO  0.70
#define CERCA_P_REFUSO       0.62

/* [M16] la normalizzazione: UNA funzione per query e chiavi.
 * casefold ASCII, alfanumerici tenuti, tutto il resto e' UN separatore
 * solo (le sequenze collassano, niente separatori orfani in testa o in
 * coda). Torna la lunghezza; out e' NUL-terminata. Un byte >= 0x80 e'
 * un separatore: la ricerca e' ASCII, e il limite e' dichiarato. */
static size_t normalizza(const char *in, size_t len, char *out, size_t cap)
{
    size_t n = 0;
    if (!out || cap == 0)
        return 0;
    int separatore = 1;              /* "in testa" = nessun separatore */
    for (size_t i = 0; i < len && n + 1 < cap; i++) {
        unsigned char c = (unsigned char)in[i];
        if (c >= 'A' && c <= 'Z')
            c = (unsigned char)(c - 'A' + 'a');
        if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
            out[n++] = (char)c;
            separatore = 0;
        } else if (!separatore) {
            out[n++] = ' ';
            separatore = 1;
        }
    }
    while (n > 0 && out[n - 1] == ' ')
        n--;
    out[n] = '\0';
    return n;
}

/* [M16] distanza di edit <= 1, senza tabella: |len| diversi di piu' di
 * uno = no; un salto, una sostituzione, una cancellazione = si'. */
static int dist_uno(const char *a, size_t al, const char *b, size_t bl)
{
    if (al > bl) {
        const char *ta = a;
        size_t tl = al;
        a = b;
        al = bl;
        b = ta;
        bl = tl;
    }
    if (bl - al > 1)
        return 0;
    size_t i = 0, j = 0;
    int saltato = 0;
    while (i < al && j < bl) {
        if (a[i] == b[j]) {
            i++;
            j++;
            continue;
        }
        if (saltato)
            return 0;
        saltato = 1;
        if (al == bl) {
            i++;                     /* sostituzione: consuma entrambi */
            j++;
        } else {
            j++;                     /* b ha un byte in piu' */
        }
    }
    return 1;
}

static int dentro(const char *s, size_t sl, const char *tok, size_t tl)
{
    if (tl == 0 || tl > sl)
        return 0;
    for (size_t i = 0; i + tl <= sl; i++)
        if (memcmp(s + i, tok, tl) == 0)
            return 1;
    return 0;
}

/* il refuso [M16]: distanza 1 sul segmento INTERO o sulla sua TESTA
 * della lunghezza del token — mai su ogni finestra: tre caratteri
 * distano uno da mezzo vocabolario, e la permissivita' diventerebbe
 * rumore (misurato: "aws" pescava "ass" dentro "password", e si
 * portava dietro mezza arena a confidenza 0.62) */
static int refuso_in(const char *s, size_t sl, const char *tok, size_t tl)
{
    if (dist_uno(tok, tl, s, sl))
        return 1;
    if (sl > tl && dist_uno(tok, tl, s, tl))
        return 1;                    /* la testa del segmento */
    return 0;
}

/* [M16] il punteggio di UN token contro una chiave normalizzata: si
 * prende il match MIGLIORE (i match non si sommano), e l'ULTIMO
 * segmento — il NOME — pesa di piu' di tutti gli altri. */
static double punteggio_token(const char *tok, size_t tl,
                              const char *norm, size_t nl)
{
    size_t nome = 0;                 /* l'offset dell'ultimo segmento */
    for (size_t i = nl; i > 0; i--)
        if (norm[i - 1] == ' ') {
            nome = i;
            break;
        }
    double migliore = 0.0;
    size_t inizio = 0;
    for (size_t conta = 0; ; conta++) {
        size_t fine = inizio;
        while (fine < nl && norm[fine] != ' ')
            fine++;
        size_t sl = fine - inizio;
        int ultimo = (inizio == nome);
        if (sl > 0) {
            double p = 0.0;
            if (sl == tl && memcmp(norm + inizio, tok, tl) == 0)
                p = ultimo ? CERCA_P_NOME_ESATTO : CERCA_P_ESATTO;
            else if (sl > tl && memcmp(norm + inizio, tok, tl) == 0)
                p = ultimo ? CERCA_P_NOME_INIZIO : CERCA_P_INIZIO;
            else if (dentro(norm + inizio, sl, tok, tl))
                p = ultimo ? CERCA_P_NOME_DENTRO : CERCA_P_DENTRO;
            else if (tl >= CERCA_TOK_MIN_REFUSO &&
                     refuso_in(norm + inizio, sl, tok, tl))
                p = ultimo ? CERCA_P_NOME_REFUSO : CERCA_P_REFUSO;
            if (p > migliore)
                migliore = p;
        }
        if (fine >= nl)
            break;
        inizio = fine + 1;
        if (conta + 1 >= CERCA_SEG_MAX && inizio < nome)
            inizio = nome;           /* il tetto: si salta al NOME, che
                                          e' il segmento che conta */
    }
    return migliore;
}

/* [M16] la confidenza dichiarata: media dei migliori x (0.55 + 0.45 x
 * copertura), agganciata a CERCA_CONF_MAX — il "forse" non arriva mai
 * al "si'" dell'esatto */
static double confidenza_cerca(const char *norm, size_t nl,
                               const char *const tok[], const size_t tl[],
                               size_t nt)
{
    double somma = 0.0;
    size_t trovati = 0;
    for (size_t i = 0; i < nt; i++) {
        double p = punteggio_token(tok[i], tl[i], norm, nl);
        somma += p;
        if (p > 0.0)
            trovati++;
    }
    if (nt == 0)
        return 0.0;
    double base = somma / (double)nt;
    double cop = (double)trovati / (double)nt;
    double conf = base * (0.55 + 0.45 * cop);
    if (conf > CERCA_CONF_MAX)
        conf = CERCA_CONF_MAX;
    return conf;
}

/* [S2] il namespace di una chiave: il PRIMO segmento normalizzato */
static void ricerca_ns_di(const char *norm, size_t nl, char *out, size_t cap)
{
    size_t n = 0;
    while (n < nl && norm[n] != ' ' && n + 1 < cap) {
        out[n] = norm[n];
        n++;
    }
    out[n] = '\0';
}

/* [S3] il NOME di una chiave: l'ULTIMO segmento normalizzato. E' la
 * colonna che rende il fattore capace di RIORDINARE (senza, ogni chiave
 * dello stesso namespace prenderebbe lo stesso fattore) */
static void ricerca_nome_di(const char *norm, size_t nl, char *out, size_t cap)
{
    size_t inizio = 0;
    for (size_t i = 0; i < nl; i++)
        if (norm[i] == ' ')
            inizio = i + 1;
    size_t n = 0;
    while (inizio + n < nl && n + 1 < cap) {
        out[n] = norm[inizio + n];
        n++;
    }
    out[n] = '\0';
}

/* [S2] la query in token: la STESSA normalizzazione delle chiavi */
static size_t ricerca_tokenizza(const char *q, size_t ql,
                                char tok[][RICERCA_TOKEN_MAX],
                                size_t tl[], size_t max)
{
    char norm[RICERCA_QUERY_MAX];
    size_t n = normalizza(q, ql, norm, sizeof norm);
    size_t nt = 0, i = 0;
    while (i < n && nt < max) {
        while (i < n && norm[i] == ' ')
            i++;
        size_t a = i;
        while (i < n && norm[i] != ' ')
            i++;
        size_t l = i - a;
        if (l < CERCA_TOKEN_MIN_LEN || l >= RICERCA_TOKEN_MAX)
            continue;
        memcpy(tok[nt], norm + a, l);
        tok[nt][l] = '\0';
        tl[nt] = l;
        nt++;
    }
    return nt;
}

/* [S3] la voce del log: se manca e crea, entra; col tetto pieno esce la
 * voce con MENO giudizi (a parita' la prima: deterministico) */
static ricerca_voce_t *ricerca_voce(ricerca_t *r, const char *ns,
                                    const char *tok, const char *nome,
                                    int crea)
{
    for (size_t i = 0; i < r->n; i++)
        if (strcmp(r->voce[i].ns, ns) == 0 &&
            strcmp(r->voce[i].token, tok) == 0 &&
            strcmp(r->voce[i].nome, nome) == 0)
            return &r->voce[i];
    if (!crea)
        return NULL;
    size_t posto = r->n;
    if (posto >= RICERCA_LOG_MAX) {
        posto = 0;
        for (size_t i = 1; i < r->n; i++) {
            uint32_t a = r->voce[i].utili + r->voce[i].inutili;
            uint32_t b = r->voce[posto].utili + r->voce[posto].inutili;
            if (a < b)
                posto = i;
        }
    }
    ricerca_voce_t *v = &r->voce[posto];
    memset(v, 0, sizeof *v);
    snprintf(v->ns, RICERCA_NS_MAX, "%.*s", RICERCA_NS_MAX - 1, ns);
    snprintf(v->token, RICERCA_TOKEN_MAX, "%.*s", RICERCA_TOKEN_MAX - 1, tok);
    snprintf(v->nome, RICERCA_TOKEN_MAX, "%.*s", RICERCA_TOKEN_MAX - 1, nome);
    if (posto == r->n)
        r->n++;
    return v;
}

/* [S2] l'unica porta che scrive nel log: i token della query attribuiti
 * al namespace della CHIAVE. Il namespace e' la difesa contro
 * l'avvelenamento incrociato: si impara dove si e' giudicato */
static void ricerca_conta(ricerca_t *r, const char *chiave, size_t kl,
                          char tok[][RICERCA_TOKEN_MAX],
                          const size_t tl[], size_t nt, int utile)
{
    (void)tl;
    if (!r || nt == 0)
        return;
    char knorm[CERCA_CHIAVE_MAX];
    size_t nl = normalizza(chiave, kl, knorm, sizeof knorm);
    char ns[RICERCA_NS_MAX];
    ricerca_ns_di(knorm, nl, ns, sizeof ns);
    char nome[RICERCA_TOKEN_MAX];
    ricerca_nome_di(knorm, nl, nome, sizeof nome);
    if (!ns[0] || !nome[0])
        return;
    for (size_t i = 0; i < nt; i++) {
        ricerca_voce_t *v = ricerca_voce(r, ns, tok[i], nome, 1);
        if (!v)
            return;
        if (utile) {
            if (v->utili < 0xFFFFFFFFu)
                v->utili++;
        } else if (v->inutili < 0xFFFFFFFFu) {
            v->inutili++;
        }
    }
}

/* [S3] il peso di un token nel namespace: 1.0 ESATTO senza dati, ed e'
 * questa esattezza che rende addestrata == esatta a freddo [S2] */
static double ricerca_peso(const ricerca_t *r, const char *ns,
                           const char *tok, const char *nome)
{
    for (size_t i = 0; i < r->n; i++) {
        if (strcmp(r->voce[i].ns, ns) != 0 ||
            strcmp(r->voce[i].token, tok) != 0 ||
            strcmp(r->voce[i].nome, nome) != 0)
            continue;
        double u = (double)r->voce[i].utili;
        double n = (double)r->voce[i].inutili;
        if (u + n <= 0.0)
            return 1.0;
        double p = 1.0 + 0.5 * (u - n) / (u + n + RICERCA_PRIOR);
        if (p < RICERCA_PESO_MIN)
            p = RICERCA_PESO_MIN;
        if (p > RICERCA_PESO_MAX)
            p = RICERCA_PESO_MAX;
        return p;
    }
    return 1.0;
}

/* [S3] il fattore della chiave: la MEDIA dei pesi dei token della query,
 * agganciata. Senza voci nel log torna 1.0 esatto. */
static double ricerca_fattore(const ricerca_t *r, const char *knorm,
                              size_t nl, const char *const tok[],
                              size_t nt)
{
    if (!r || r->n == 0 || nt == 0)
        return 1.0;
    char ns[RICERCA_NS_MAX];
    ricerca_ns_di(knorm, nl, ns, sizeof ns);
    char nome[RICERCA_TOKEN_MAX];
    ricerca_nome_di(knorm, nl, nome, sizeof nome);
    if (!nome[0])
        return 1.0;
    double somma = 0.0;
    for (size_t i = 0; i < nt; i++)
        somma += ricerca_peso(r, ns, tok[i], nome);
    double f = somma / (double)nt;
    if (f < RICERCA_FATTORE_MIN)
        f = RICERCA_FATTORE_MIN;
    if (f > RICERCA_FATTORE_MAX)
        f = RICERCA_FATTORE_MAX;
    return f;
}

/* [S4] l'indice: FNV-1a dei contatori, otto cifre esadecimali */
static unsigned long ricerca_indice(const ricerca_t *r)
{
    uint64_t h = 1469598103934665603ull;
    if (!r)
        return 0;
    for (size_t i = 0; i < r->n; i++) {
        const unsigned char *p = (const unsigned char *)r->voce[i].ns;
        while (*p)
            h = (h ^ (unsigned char)*p++) * 1099511628211ull;
        p = (const unsigned char *)r->voce[i].token;
        while (*p)
            h = (h ^ (unsigned char)*p++) * 1099511628211ull;
        p = (const unsigned char *)r->voce[i].nome;
        while (*p)
            h = (h ^ (unsigned char)*p++) * 1099511628211ull;
        uint32_t u = r->voce[i].utili, n = r->voce[i].inutili;
        for (int k = 0; k < 4; k++) {
            h = (h ^ ((u >> (8 * k)) & 0xFFu)) * 1099511628211ull;
            h = (h ^ ((n >> (8 * k)) & 0xFFu)) * 1099511628211ull;
        }
    }
    return (unsigned long)(h & 0xFFFFFFFFull);
}

/* [S3] la tabella su testo: una voce per riga, campi separati da TAB */
static size_t ricerca_serializza(const ricerca_t *r, char *out, size_t cap)
{
    size_t n = 0;
    if (!r || cap == 0)
        return 0;
    for (size_t i = 0; i < r->n && n + 1 < cap; i++) {
        int k = snprintf(out + n, cap - n, "%s\t%s\t%s\t%u\t%u\n",
                         r->voce[i].ns, r->voce[i].token,
                         r->voce[i].nome,
                         (unsigned)r->voce[i].utili,
                         (unsigned)r->voce[i].inutili);
        if (k <= 0)
            break;
        n += (size_t)k;
    }
    if (n >= cap)
        n = cap - 1;
    out[n] = '\0';
    return n;
}

/* [S3] il ritorno dal disco: parse severo per riga, la riga storta si
 * scarta (fail-open: un log rotto non ferma il server) */
static void ricerca_parsa(ricerca_t *r, const char *buf, size_t len)
{
    size_t i = 0;
    while (i < len && r->n < RICERCA_LOG_MAX) {
        size_t a = i;
        while (i < len && buf[i] != '\n')
            i++;
        size_t riga = i - a;
        if (i < len)
            i++;
        char tmp[RICERCA_NS_MAX + RICERCA_TOKEN_MAX + 48];
        if (riga == 0 || riga >= sizeof tmp)
            continue;
        memcpy(tmp, buf + a, riga);
        tmp[riga] = '\0';
        char *p1 = strchr(tmp, '\t');
        char *p2 = p1 ? strchr(p1 + 1, '\t') : NULL;
        char *p3 = p2 ? strchr(p2 + 1, '\t') : NULL;
        char *p4 = p3 ? strchr(p3 + 1, '\t') : NULL;
        if (!p1 || !p2 || !p3 || !p4)
            continue;
        unsigned u = 0, n = 0;
        if (sscanf(p3 + 1, "%u", &u) != 1 || sscanf(p4 + 1, "%u", &n) != 1)
            continue;
        *p1 = '\0';
        *p2 = '\0';
        *p3 = '\0';
        if (!tmp[0] || !p1[1] || !p2[1])
            continue;
        ricerca_voce_t *v = &r->voce[r->n];
        memset(v, 0, sizeof *v);
        snprintf(v->ns, RICERCA_NS_MAX, "%.*s", RICERCA_NS_MAX - 1, tmp);
        snprintf(v->token, RICERCA_TOKEN_MAX, "%.*s",
                 RICERCA_TOKEN_MAX - 1, p1 + 1);
        snprintf(v->nome, RICERCA_TOKEN_MAX, "%.*s",
                 RICERCA_TOKEN_MAX - 1, p2 + 1);
        v->utili = u;
        v->inutili = n;
        r->n++;
    }
}

/* [S2] il click implicito: la chiave aperta era nella generazione
 * corrente (le chiavi dell'ULTIMA cerca)? Allora la query di quella
 * cerca ha portato a un colpo, e conta UNA volta: la generazione si
 * consuma, come la speculazione [P7]. */
static void ricerca_click(mcp_t *s, const char *chiave, size_t kl)
{
    /* [S7] il click e' un giudizio travestito: dove l'apprendimento e'
     * spento (deterministico, small) non si scrive UNA sola voce — un db
     * che imparasse dai get sarebbe deterministico a parole */
    if (mcp_modo(s) != MCP_MODO_ADDESTRATA)
        return;
    if (!s->ric || s->ric->n_ultima == 0)
        return;
    for (size_t i = 0; i < s->ric->n_ultima; i++) {
        if (strlen(s->ric->ultima[i]) != kl ||
            memcmp(s->ric->ultima[i], chiave, kl) != 0)
            continue;
        char tok[CERCA_TOKENS_MAX][RICERCA_TOKEN_MAX];
        size_t tl[CERCA_TOKENS_MAX];
        size_t nt = ricerca_tokenizza(s->ric->ultima_query,
                                      strlen(s->ric->ultima_query),
                                      tok, tl, CERCA_TOKENS_MAX);
        if (nt)
            ricerca_conta(s->ric, chiave, kl, tok, tl, nt, 1);
        s->ric->n_ultima = 0;       /* una generazione, un click */
        return;
    }
}

/* una voce della classifica: la chiave COPIATA per offset (puntatore
 * all'arena, viva finche' vive la chiamata) e il suo punteggio */
typedef struct {
    const uint8_t *chiave;
    uint32_t       chiave_len;
    const uint8_t *valore;       /* [S8] serve alla ricerca che risponde */
    uint32_t       valore_len;
    double         confidenza;
} cerca_voce_t;

/* [M16] l'ordine deterministico: confidenza decrescente, poi la chiave
 * piu' corta, poi i byte. Nessun hash, nessun orologio: due run dallo
 * stesso db danno la stessa classifica. */
static int voce_meglio(const cerca_voce_t *a, const cerca_voce_t *b)
{
    if (a->confidenza > b->confidenza)
        return 1;
    if (a->confidenza < b->confidenza)
        return 0;
    if (a->chiave_len != b->chiave_len)
        return a->chiave_len < b->chiave_len;
    return memcmp(a->chiave, b->chiave, a->chiave_len) < 0;
}

/* la classifica tiene le prime k: l'inserimento ordinato scarta la
 * peggiore, cosi' il costo e' O(chiave x k), non un sort di tutto */
static void voce_inserisci(cerca_voce_t v[], size_t *n, size_t k,
                           const cerca_voce_t *nuova)
{
    size_t pos = 0;
    while (pos < *n && !voce_meglio(nuova, &v[pos]))
        pos++;
    if (pos >= k)
        return;
    size_t fine = (*n < k) ? *n : k - 1;
    for (size_t i = fine; i > pos; i--)
        v[i] = v[i - 1];
    v[pos] = *nuova;
    if (*n < k)
        (*n)++;
}

/* [S8] la voce scrive il valore quando la ricerca RISPONDE (modo small,
 * o con_valori): troncato al budget e col patto di [M12] sempre scritto —
 * byte_totali e troncato non si omettono mai. valore_max 0 = niente
 * valore (la forma di sempre, byte per byte). */
static void scrivi_voce_cerca(jbuf_t *out, const cerca_voce_t *v,
                              size_t valore_max)
{
    char conf[32];
    snprintf(conf, sizeof conf, "%.3f", v->confidenza);
    JBUF_LIT(out, "{\"" FILO_K_KEY "\":\"");
    jbuf_testo(out, (const char *)v->chiave, v->chiave_len);
    JBUF_LIT(out, "\",\"value_bytes\":");
    jbuf_num(out, (double)v->valore_len);
    JBUF_LIT(out, ",\"" FILO_K_CONFIDENCE "\":");
    jbuf_add(out, conf, strlen(conf));
    if (valore_max > 0) {
        size_t mostra = 0;
        int troncato = 0;
        taglia(v->valore_len, valore_max, &mostra, &troncato);
        JBUF_LIT(out, ",\"" FILO_K_VALUE "\":\"");
        jbuf_testo(out, (const char *)(v->valore ? v->valore
                                                : (const uint8_t *)""),
                   mostra);
        JBUF_LIT(out, "\",\"" FILO_K_TOTAL_BYTES "\":");
        jbuf_num(out, (double)v->valore_len);
        JBUF_LIT(out, ",\"" FILO_K_TRUNCATED "\":");
        /* NON con JBUF_LIT: la macro misura sizeof del letterale, e un
         * ternario non e' un letterale — scriverebbe len 8 su "true"
         * (il banco l'ha preso al primo giro: un NUL e una 't' dentro il
         * JSON) */
        jbuf_add(out, troncato ? "true" : "false", troncato ? 4 : 5);
    }
    JBUF_LIT(out, "}");
}

/* [M16] la classifica sotto budget: qui non c'e' un valore da
 * tagliare, quindi l'unico ramo e' l'OMISSIONE dichiarata [M13] — il
 * peso si misura sul buffer, non si stima. */
static void scrivi_lista_cerca_budget(jbuf_t *out, const cerca_voce_t *voci,
                                      size_t n, size_t byte_max,
                                      size_t valore_max, size_t *omessi)
{
    *omessi = 0;
    jbuf_t tmp;
    if (jbuf_init(&tmp) != 0) {
        *omessi = n;
        return;
    }
    size_t rimasto = 0;
    if (byte_max > out->n + BUDGET_CODA)
        rimasto = byte_max - out->n - BUDGET_CODA;
    size_t scritti = 0;
    for (size_t i = 0; i < n; i++) {
        tmp.n = 0;
        scrivi_voce_cerca(&tmp, &voci[i], valore_max);
        size_t costo = tmp.n + (scritti ? 1 : 0);
        if (costo > rimasto) {
            (*omessi)++;
            continue;
        }
        if (scritti++)
            JBUF_LIT(out, ",");
        jbuf_add(out, tmp.p, tmp.n);
        rimasto -= costo;
    }
    jbuf_libera(&tmp);
}

/* [M16] cerca: la ricerca permissiva. Il verbo del NOME (i valori sono
 * l'affare di apri). Il silenzio resta risposta [M4]: array vuoto. */
/* [S8] LA CLASSIFICA, UNA VOLTA. Prende la query GIA' normalizzata,
 * la spezza in token con la stessa funzione delle chiavi, passeggia le
 * vive (due passate: prima il totale, poi il batch, come il prefetcher
 * [P10]) e riempie le prime k. Ritorna 0, o -1 su memoria finita.
 * La usano `cerca` (la sua lista) e `apri` (la risoluzione permissiva):
 * nessuno riscrive il punteggio da capo. */
static int cerca_classifica(mcp_t *s, const char *qnorm, size_t qn,
                            size_t k, int addestrata,
                            cerca_voce_t voci[], size_t *nv)
{
    const char *tok[CERCA_TOKENS_MAX];
    size_t tl[CERCA_TOKENS_MAX];
    size_t nt = 0;
    for (size_t i = 0; i < qn && nt < CERCA_TOKENS_MAX; ) {
        while (i < qn && qnorm[i] == ' ')
            i++;
        size_t inizio = i;
        while (i < qn && qnorm[i] != ' ')
            i++;
        size_t l = i - inizio;
        if (l >= CERCA_TOKEN_MIN_LEN) {
            tok[nt] = qnorm + inizio;
            tl[nt] = l;
            nt++;
        }
    }
    *nv = 0;
    if (nt == 0)
        return 0;                    /* nessun token utile: silenzio */
    if (k > CERCA_K_MAX)
        k = CERCA_K_MAX;

    size_t totali = 0;
    motore_intervallo(s->mo, "", 0, "\xff\xff\xff\xff", 4, 0, NULL,
                      &totali, NULL);
    if (totali > CERCA_CHIAVI_MAX)
        totali = CERCA_CHIAVI_MAX;   /* il tetto dichiarato [M16] */
    if (totali == 0)
        return 0;
    motore_risposta_t *chiavi = malloc(totali * sizeof *chiavi);
    if (!chiavi)
        return -1;
    size_t n = motore_intervallo(s->mo, "", 0, "\xff\xff\xff\xff", 4,
                                 totali, chiavi, NULL, NULL);
    char knorm[CERCA_CHIAVE_MAX];
    for (size_t i = 0; i < n; i++) {
        size_t nl = normalizza((const char *)chiavi[i].chiave,
                               chiavi[i].chiave_len, knorm, sizeof knorm);
        if (nl == 0)
            continue;                /* chiave di soli separatori: muta */
        double c = confidenza_cerca(knorm, nl, tok, tl, nt);
        if (addestrata)              /* [S3] il fattore del lessico */
            c *= ricerca_fattore(s->ric, knorm, nl, tok, nt);
        if (c > CERCA_CONF_MAX)
            c = CERCA_CONF_MAX;      /* 1.0 resta dell'esatto [M16] */
        if (c < CERCA_SOGLIA)
            continue;                /* sotto soglia: non e' un "forse" */
        cerca_voce_t nuova;
        nuova.chiave = chiavi[i].chiave;
        nuova.chiave_len = chiavi[i].chiave_len;
        nuova.valore = chiavi[i].valore;
        nuova.valore_len = chiavi[i].valore_len;
        nuova.confidenza = c;
        voce_inserisci(voci, nv, k, &nuova);
    }
    free(chiavi);                    /* le chiavi tornate sono PUNTATORI
                                      * all'arena: restano vivi, la copia
                                      * era la lista */
    return 0;
}

static int tool_cerca(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t ql = 0;
    const char *query = arg_stringa(out, arg, FILO_A_QUERY, &ql);
    if (!query)
        return 1;
    double kd = 0;
    if (arg_intero(out, arg, FILO_A_K, "an integer 1..32",
                   1.0, (double)CERCA_K_MAX, 0,
                   (double)CERCA_K_DEFAULT, &kd) != 0)
        return 1;
    size_t k = (size_t)kd;
    /* [S7][S9] il modo si legge UNA volta e decide anche la FACCIA: nel
     * profilo small il budget lo mette il layer, e le due manopole non
     * esistono — chi le manda lo stesso riceve l'errore che insegna. */
    int modo_db = mcp_modo(s);
    int small = (modo_db == MCP_MODO_SMALL);
    double bd = 0;                   /* budget della risposta [M13] */
    double vmax = 0;                 /* budget per voce [S8]        */
    if (small) {
        if (manopola_vietata_small(out, arg, "byte_max",
                                   SMALL_MANOPOLA_COSA) ||
                manopola_vietata_small(out, arg, "value_max",
                                       SMALL_MANOPOLA_COSA) ||
                manopola_vietata_small(out, arg, FILO_A_WITH_VALUES,
                                       SMALL_MANOPOLA_VALORI))
            return 1;
        bd = 0.0;                    /* nessun budget chiesto: la
                                      * risposta e' bounded per tetto */
        vmax = (double)SMALL_TETTO_BYTE;
    } else {
        if (arg_intero(out, arg, FILO_A_BYTE_MAX,
                       "an integer 0..1048576 (0 = no limit)",
                       0.0, 1048576.0, 0, 0.0, &bd) != 0)
            return 1;
        /* [S8] il valore in risposta: acceso nel modo small (dove il
         * secondo salto non si fa) e spento nei modi pieni, dove la
         * risposta resta identica a prima byte per byte. valore_max e' il
         * budget per voce. */
        if (arg_intero(out, arg, FILO_A_VALUE_MAX,
                       "an integer 0..4096 (0 = no value)",
                       0.0, 4096.0, 0, 128.0, &vmax) != 0)
            return 1;
    }
    size_t valore_max = (size_t)vmax;
    int con_valori = small ? 1 : 0;
    if (!small) {                    /* in small la guardia sopra ha gia'
                                      * risposto: qui si legge solo nei modi
                                      * pieni, dove la manopola e' del cliente */
        const jval_t *jc = json_get(arg, FILO_A_WITH_VALUES);
        if (jc) {
            if (jc->tipo != J_BOOL) {
                payload_errore_arg(out, "with_values", "true or false", jc);
                return 1;
            }
            con_valori = jc->booleano;
        }
    }
    if (!con_valori)
        valore_max = 0;              /* la forma di sempre */

    /* [S7] il modo: il db ha il suo (s->modo), e la chiamata puo' solo
     * ADDOLCIRE — chiedere addestrata dove l'apprendimento e' spento e'
     * un errore che insegna, non un silenzio che finge obbedienza. Nel
     * modo addestrata il modo c'e' sempre, quindi la risposta e' sempre
     * la forma a OGGETTO: la promessa va dichiarata a ogni giro. */
    int addestrata = (modo_db == MCP_MODO_ADDESTRATA);
    int con_modo = addestrata;
    {
        const jval_t *jm = json_get(arg, FILO_A_MODE);
        /* [S9] il profilo small non ha il modo: e' una scelta d'AVVIO, non
         * un argomento per chiamata. Chi lo manda lo stesso riceve
         * l'errore che insegna dove si sceglie, non un silenzio che
         * finge di aver imparato. */
        if (jm && small) {
            payload_errore_arg(out, "mode",
                               "absent in this profile: the small mode has no"
                               " lexicon and does not learn, so there is"
                               " nothing to choose (for the trained mode you"
                               " start the server with"
                               " MOTORE_MCP_MODO=trained; the arguments of"
                               " this search are query and k -- the layer"
                               " decides the budget: 128 bytes)",
                               jm);
            return 1;
        }
        if (jm) {
            /* [M21] i VALORI della 0.1 sono alias come i nomi: `esatta` e
             * `addestrata` stanno nei log pubblicati, e un log che non si
             * rilegge non e' una traduzione, e' una rottura. Si accettano
             * in ingresso; nella RISPOSTA il valore canonico resta
             * l'inglese (db_mode, mode). */
            const char *md = json_str(jm, NULL);
            if (md && strcmp(md, "addestrata") == 0)
                md = "trained";
            else if (md && strcmp(md, "esatta") == 0)
                md = "exact";
            if (md && strcmp(md, "trained") == 0) {
                if (modo_db != MCP_MODO_ADDESTRATA) {
                    char atteso[256];
                    snprintf(atteso, sizeof atteso,
                             "\"exact\": this db is in %s mode and does not"
                             " learn (for the trained mode:"
                             " MOTORE_MCP_MODO=trained)",
                             modo_nome(modo_db));
                    payload_errore_arg(out, "mode", atteso, jm);
                    return 1;
                }
                addestrata = 1;
            } else if (!md || strcmp(md, "exact") != 0) {
                payload_errore_arg(out, "mode",
                                   "\"exact\" or \"trained\"", jm);
                return 1;
            } else {
                addestrata = 0;      /* la via di fuga: confrontare */
            }
            con_modo = 1;
        }
    }
    /* la query si normalizza con la STESSA funzione delle chiavi: due
     * normalizzazioni diverse sarebbero due bug. La tokenizzazione sta
     * dentro `cerca_classifica` [S8], che e' l'unica a leggerla */
    char qnorm[CERCA_QUERY_MAX];
    size_t qn = normalizza(query, ql, qnorm, sizeof qnorm);

    /* [S8] la classifica: una funzione sola, la stessa che usa `apri`
     * per risolvere una chiave col namespace omesso. Due copie dello
     * scorer sarebbero due bug che si allontanano */
    cerca_voce_t voci[CERCA_K_MAX];
    size_t nv = 0;
    if (cerca_classifica(s, qnorm, qn, k, addestrata, voci, &nv) != 0) {
        payload_errore(out, -32603, "out of memory for the search");
        return 1;
    }

    /* [S2] la generazione del click: le chiavi di QUESTA cerca e la
     * query che le ha prodotte. Una generazione si consuma al primo
     * click, come la speculazione [P7] */
    if (s->ric) {
        s->ric->n_ultima = 0;
        for (size_t i = 0; i < nv && i < RICERCA_ULTIMA_MAX; i++) {
            size_t l = voci[i].chiave_len;
            if (l >= RICERCA_KEY_MAX)
                l = RICERCA_KEY_MAX - 1;
            memcpy(s->ric->ultima[i], voci[i].chiave, l);
            s->ric->ultima[i][l] = '\0';
            s->ric->n_ultima = i + 1;
        }
        snprintf(s->ric->ultima_query, sizeof s->ric->ultima_query,
                 "%s", qnorm);
    }

    if (bd == 0 && !con_modo) {
        /* nessun budget e nessun modo: l'array di sempre [M16], e il
         * vuoto e' il silenzio [M4] */
        JBUF_LIT(out, "[");
        for (size_t i = 0; i < nv; i++) {
            if (i)
                JBUF_LIT(out, ",");
            scrivi_voce_cerca(out, &voci[i], valore_max);
        }
        JBUF_LIT(out, "]");
        return 0;
    }
    /* la forma a OGGETTO: col budget dichiara le omesse [M13], col modo
     * dichiara il modo e la VERSIONE dell'indice [S4] */
    JBUF_LIT(out, "{\"" FILO_K_MATCHES "\":[");
    size_t omessi = 0;
    if (bd == 0) {
        for (size_t i = 0; i < nv; i++) {
            if (i)
                JBUF_LIT(out, ",");
            scrivi_voce_cerca(out, &voci[i], valore_max);
        }
    } else {
        scrivi_lista_cerca_budget(out, voci, nv, (size_t)bd, valore_max,
                                  &omessi);
    }
    JBUF_LIT(out, "],\"" FILO_K_OMITTED "\":");
    jbuf_num(out, (double)omessi);
    if (con_modo) {
        char hex[16];
        snprintf(hex, sizeof hex, "%08lx", ricerca_indice(s->ric));
        const char *md = addestrata ? "trained" : "exact";
        JBUF_LIT(out, ",\"mode\":\"");
        jbuf_add(out, md, strlen(md));
        JBUF_LIT(out, "\",\"db_mode\":\"");
        jbuf_add(out, modo_nome(modo_db), strlen(modo_nome(modo_db)));
        JBUF_LIT(out, "\",\"index\":\"");
        jbuf_add(out, hex, strlen(hex));
        JBUF_LIT(out, "\"");
    }
    JBUF_LIT(out, "}");
    return 0;
}

/* ------------------------------------- [M17][S7] i modi e il profilo small */

/* [M17][S7] chi e' servito in quale MODO: UNA tabella, la stessa che
 * consultano tools/list e tools/call (due porte, una verita'). Chi non
 * compare qui e' dei due modi PIENI — il default e' servire tutto. */
typedef struct {
    const char *nome;
    unsigned    modi;
} profilo_voce_t;

#define MODO_DET_BIT   1u
#define MODO_ADD_BIT   2u
#define MODO_SMALL_BIT 4u
#define MODI_PIENI     (MODO_DET_BIT | MODO_ADD_BIT)

static const profilo_voce_t PROFILI[] = {
    { FILO_V_SEARCH,   MODO_DET_BIT | MODO_ADD_BIT | MODO_SMALL_BIT },
    { FILO_V_OPEN,     MODO_SMALL_BIT },
    { FILO_V_REMEMBER, MODO_SMALL_BIT },
    /* [S7] il giudizio vive SOLO nel modo addestrata: in deterministico
     * sarebbe una promessa rotta, in small un veleno per il lessico */
    { "judge",    MODO_ADD_BIT },
    /* cancellare si puo' sempre: la privacy non e' un modo */
    { "forget",   MODI_PIENI },
};

#define N_PROFILI (sizeof PROFILI / sizeof PROFILI[0])

static unsigned profili_di(const char *nome)
{
    if (!nome)
        return 0;
    for (size_t i = 0; i < N_PROFILI; i++)
        if (strcmp(PROFILI[i].nome, nome) == 0)
            return PROFILI[i].modi;
    return MODI_PIENI;
}

/* [S7] il bit del modo corrente: qui il campo diventa tabella, una
 * volta sola, e tutti lo leggono da qui */
static unsigned bit_del_modo(const mcp_t *s)
{
    switch (mcp_modo(s)) {
    case MCP_MODO_ADDESTRATA: return MODO_ADD_BIT;
    case MCP_MODO_SMALL:      return MODO_SMALL_BIT;
    default:                  return MODO_DET_BIT;
    }
}

static int servito(const mcp_t *s, const char *nome)
{
    return (profili_di(nome) & bit_del_modo(s)) != 0;
}

/* [M21] GLI ALIAS: il filo parla inglese, e l'italiano resta una porta.
 *
 * Perche' esiste (la storia): fino alla 0.1 i verbi avevano nomi italiani
 * e chi arrivava da fuori scriveva `search` senza aver letto niente;
 * l'alias inglese nacque allora come cortesia. Dalla 0.2 il verso si e'
 * girato: il nome CANONICO e' l'inglese (e' quello che c'e' in
 * tools/list), e l'italiano viaggia come alias in INGRESSO — chi ha
 * imparato i nomi vecchi non si rompe, e un log della 0.1 si rilegge.
 *
 * Perche' NON e' un secondo nome nel catalogo: due voci che elencano lo
 * stesso verbo raddoppierebbero il lessico che [S7]/[M17] difendono, e in
 * small ogni parola annunciata e' un token per turno. L'alias si accetta
 * e non si annuncia: chi lo sa lo usa.
 *
 * La risoluzione avviene PRIMA di tutto il resto, quindi l'alias eredita
 * esattamente le regole del verbo canonico — compreso l'errore che
 * insegna del profilo (`remember` in deterministico porta a `put`, perche'
 * e' lo stesso verbo con un altro nome). Un alias non e' una scorciatoia
 * con regole proprie: e' lo stesso verbo con un altro nome.
 */
typedef struct {
    const char *alias;
    const char *verbo;
} alias_t;

static const alias_t ALIAS[] = {
    /* i nomi della 0.1: le chiavi dei log pubblicati, la memoria di chi
     * li ha letti */
    { "cerca",     FILO_V_SEARCH },
    { "chiedi",    FILO_V_ASK },
    { "sbircia",   FILO_V_PEEK },
    { "tutto_di",  FILO_V_DESCRIBE },
    { "intervallo", FILO_V_RANGE },
    { "presente",  FILO_V_EXISTS },
    { "del",       FILO_V_DELETE },
    { "avanza",    FILO_V_ADVANCE },
    { "salva",     FILO_V_SAVE },
    { "metriche",  FILO_V_METRICS },
    { "come_vive", FILO_V_ENCODING },
    { "dimentica", FILO_V_FORGET },
    { "giudica",   FILO_V_JUDGE },
    { "apri",      FILO_V_OPEN },
    { "ricorda",   FILO_V_REMEMBER },
    /* e i sinonimi inglesi che un modello scrive d'istinto, senza aver
     * letto il catalogo: erano tre nella 0.1 e tre restano — un alias in
     * piu' non e' cortesia, e' vocabolario che il profilo small paga */
    { "find",      FILO_V_SEARCH },
    { "read",      FILO_V_OPEN },
    { "write",     FILO_V_PUT },
};

#define N_ALIAS (sizeof ALIAS / sizeof ALIAS[0])

/* il nome canonico di un verbo: l'alias se c'e', se' stesso altrimenti.
 * Non alloca e non copia: torna un puntatore a una stringa statica o al
 * nome del chiamante. */
static const char *verbo_canonico(const char *nome)
{
    if (!nome)
        return NULL;
    for (size_t i = 0; i < N_ALIAS; i++)
        if (strcmp(ALIAS[i].alias, nome) == 0)
            return ALIAS[i].verbo;
    return nome;
}

/* [M21] GLI ARGOMENTI: il contratto sono i nomi inglesi, l'italiano resta
 * una porta.
 *
 * Perche' esiste: i verbi si sono girati in inglese (canonico = inglese,
 * alias = italiano) e gli argomenti seguono la stessa regola — chi ha in
 * mano un log della 0.1 rilegge `chiave`/`valore`/`da`/`a` e la chiamata
 * passa lo stesso. La cortesia costa una tabella e una funzione, e non
 * una riga in ogni tool: la rinormalizzazione avviene UNA volta, prima di
 * tutto il resto, quindi ogni tool legge solo il nome inglese e l'errore
 * che insegna [M14] nomina sempre il nome del contratto.
 *
 * Perche' si rinomina sul posto e non si riscrive un secondo oggetto: due
 * copie dell'argomento sono due verita' che possono divergere (e il
 * chiamante potrebbe leggerne una mentre il tool legge l'altra). Qui il
 * parse e' nostro, l'oggetto e' nostro, e non lo vede nessuno dopo.
 *
 * Se la memoria non c'e', l'alias resta dov'e': il tool risponde con
 * l'errore che nomina `key` assente. Fail-open dichiarato, non silenzio.
 */
typedef struct {
    const char *italiano;
    const char *inglese;
} argomento_alias_t;

static const argomento_alias_t ARGOMENTI[] = {
    { "chiave",     FILO_A_KEY },
    { "chiavi",     FILO_A_KEYS },
    { "valore",     FILO_A_VALUE },
    { "valore_max", FILO_A_VALUE_MAX },
    { "con_valori", FILO_A_WITH_VALUES },
    { "da",         FILO_A_FROM },
    { "a",          FILO_A_TO },
    { "adesso",     FILO_A_NOW },
    { "traccia",    FILO_A_TRACE },
    { "risolvi",    FILO_A_RESOLVE },
    { "utile",      FILO_A_USEFUL },
    { "modo",       FILO_A_MODE },
    { "nome",       FILO_A_NAME },
};

#define N_ARGOMENTI (sizeof ARGOMENTI / sizeof ARGOMENTI[0])

static void argomenti_normalizza(jval_t *arg)
{
    if (!arg || arg->tipo != J_OBJ)
        return;
    for (size_t i = 0; i < arg->n; i++) {
        for (size_t j = 0; j < N_ARGOMENTI; j++) {
            if (!arg->chiavi[i] ||
                    strcmp(arg->chiavi[i], ARGOMENTI[j].italiano) != 0)
                continue;
            /* se il nome del contratto c'e' GIA', l'alias non lo tocca:
             * due nomi per lo stesso argomento colliderebbero e vincerebbe
             * il primo nel testo — un comportamento che la 0.1 non aveva.
             * Vince il nome canonico, sempre, e l'alias resta nel payload
             * senza essere letto. */
            size_t k;
            for (k = 0; k < arg->n; k++)
                if (k != i && arg->chiavi[k] &&
                        strcmp(arg->chiavi[k], ARGOMENTI[j].inglese) == 0)
                    break;
            if (k < arg->n)
                continue;
            size_t len = strlen(ARGOMENTI[j].inglese);
            char *nuovo = malloc(len + 1);
            if (!nuovo)
                return;              /* fail-open: parla l'errore [M14] */
            memcpy(nuovo, ARGOMENTI[j].inglese, len + 1);
            free(arg->chiavi[i]);
            arg->chiavi[i] = nuovo;
            break;
        }
    }
}

/* [M18] I VERBI DI SERVIZIO: rispondono in OGNI modo e non compaiono in
 * tools/list. `prefill` e' del BANCO, non del modello: il braccio del
 * prefill lo chiama per costruire il pacco, e in small un quarto verbo
 * nel catalogo inquinerebbe il lessico che [S7]/[M17] difendono.
 *
 * Perche' una tabella e una funzione, e non un ramo nel chiamante: la
 * stessa regola vale alle DUE porte (tools/list e tools/call) e chi le
 * apre deve leggerla in un posto solo. Un verbo servito e NON elencato
 * e' esattamente cio' che [M17] chiama bugia quando il padrone e' il
 * modello — qui il padrone e' il banco, e il silenzio nella lista e'
 * dichiarato qui sopra, non scoperto da chi legge il catalogo. */
static const char *const SERVIZIO[] = { FILO_V_PREFILL, FILO_V_METRICS,
                                        FILO_V_ENCODING };
#define N_SERVIZIO (sizeof SERVIZIO / sizeof SERVIZIO[0])

static int di_servizio(const char *nome)
{
    if (!nome)
        return 0;
    for (size_t i = 0; i < N_SERVIZIO; i++)
        if (strcmp(SERVIZIO[i], nome) == 0)
            return 1;
    return 0;
}

/* [M17] il gemello di un verbo escluso, nel profilo small, e il suo
 * "cosa fa": l'errore che insegna ha bisogno di TUTTE e due le cose */
typedef struct {
    const char *escluso;
    const char *gemello;             /* NULL = nessun gemello: profilo pieno */
    const char *cosa;
} gemello_t;

static const gemello_t GEMELLI[] = {
    /* dai verbi del profilo pieno al gemello del modo small... */
    { FILO_V_PUT,        FILO_V_REMEMBER, "writes key, value and ttl" },
    { FILO_V_GET,        FILO_V_OPEN,     "the exact value, with the 128-byte cap"
                               " decided by the layer" },
    { FILO_V_PEEK,       FILO_V_OPEN,     "the bounded value: the 128-byte cap is"
                               " already the layer's" },
    { FILO_V_DESCRIBE,   FILO_V_OPEN,     "the bounded value (no expiry, no"
                               " neighbours)" },
    { FILO_V_ASK,        FILO_V_SEARCH,   "the keys that contain the words, with the"
                               " confidence" },
    { FILO_V_RANGE,      FILO_V_SEARCH,   "no ordered range here: this searches the"
                               " words" },
    { FILO_V_EXISTS,     FILO_V_SEARCH,   "search finds the key by name" },
    /* ...e indietro: il banco del pacchetto Python ha chiesto `ricorda` a
     * un db deterministico e si e' sentito dire "serve il profilo pieno"
     * MENTRE c'era — l'insegnamento valeva in una direzione sola. I due
     * verbi che esistono solo nel modo small hanno qui il loro gemello */
    { FILO_V_REMEMBER,   FILO_V_PUT,     "writes key, value and ttl" },
    { FILO_V_OPEN,       FILO_V_GET,     "the exact value; peek for the preview" },
    { "delete",     NULL,      NULL },
    { "advance",    NULL,      NULL },
    { "audit",      NULL,      NULL },
    { "save",       NULL,      NULL },
    { "prefetch_stat", NULL,   NULL },
};

/* [M17][S7] l'ERRORE CHE INSEGNA del modo, stile [M14]: nomina il verbo
 * chiesto, il gemello giusto (o dice che serve il profilo pieno, o che
 * il giudizio e' un altro modo) */
static void payload_errore_profilo(const mcp_t *s, jbuf_t *out,
                                   const char *verbo)
{
    const gemello_t *g = NULL;
    for (size_t i = 0; i < sizeof GEMELLI / sizeof GEMELLI[0]; i++)
        if (strcmp(GEMELLI[i].escluso, verbo) == 0) {
            g = &GEMELLI[i];
            break;
        }
    (void)s;                        /* il testo vale in tutti e tre i modi */
    JBUF_LIT(out, "{\"error\":\"the verb '");
    jbuf_testo(out, verbo, strlen(verbo));
    if (g && g->gemello) {
        JBUF_LIT(out, "' is not served in this mode: use '");
        jbuf_testo(out, g->gemello, strlen(g->gemello));
        JBUF_LIT(out, "' (");
        jbuf_testo(out, g->cosa, strlen(g->cosa));
        JBUF_LIT(out, "). tools/list lists the verbs of the mode");
    } else if (strcmp(verbo, "judge") == 0) {
        /* [S7] il giudizio non ha gemello: il rimedio e' un MODO, e la
         * frase lo dice con la variabile in chiaro */
        JBUF_LIT(out, "' is not served here: learning lives in the"
                      " trained mode (MOTORE_MCP_MODO=trained). In"
                      " deterministic mode this memory does not learn, and"
                      " in the small profile there is no judging");
    } else {
        JBUF_LIT(out, "' is not served in this mode and has no twin here:"
                      " the full profile is needed"
                      " (deterministic or trained mode)");
    }
    JBUF_LIT(out, "\",\"code\":");
    jbuf_num(out, (double)-32602);
    if (g && g->gemello) {
        JBUF_LIT(out, ",\"hint\":\"");
        jbuf_testo(out, g->gemello, strlen(g->gemello));
        JBUF_LIT(out, "\"");
    }
    JBUF_LIT(out, "}");
}

/* [M17][S9] apri: il valore esatto. get e sbircia FUSI in un verbo solo
 * (il catalogo small non ha spazio per due); il budget NON e' una
 * manopola del modello: il tetto e' FISSO (SMALL_TETTO_BYTE, 128) e lo
 * decide il layer, col patto dichiarato [M12] — byte_totali e troncato
 * sempre. Chi manda `byte_max` lo stesso riceve l'errore che insegna:
 * questa e' la faccia UNICA del verbo, quindi il profilo e' sempre small
 * e il ramo si vede dal modo (il giorno che `apri` entrasse nei modi
 * pieni, la manopola tornerebbe da sola). */
static int tool_apri(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    size_t kl = 0;
    const char *chiave = arg_stringa(out, arg, FILO_A_KEY, &kl);
    if (!chiave)
        return 1;
    double bd = 0;
    if (mcp_modo(s) == MCP_MODO_SMALL) {
        if (manopola_vietata_small(out, arg, "byte_max",
                                   SMALL_MANOPOLA_COSA))
            return 1;
        bd = (double)SMALL_TETTO_BYTE;   /* il tetto e' del layer */
    } else if (arg_intero(out, arg, FILO_A_BYTE_MAX,
                          "an integer 0..1048576 (0 = the whole value)",
                          0.0, 1048576.0, 0, 0.0, &bd) != 0) {
        return 1;
    }
    /* [S8] la risoluzione: se la chiave esatta non c'e' si cerca con lo
     * STESSO scorer di `cerca` e si apre il migliore, DICHIARANDOLO. Il
     * modello piccolo scrive `asana-renewal` e la chiave vera e'
     * `subscriptions/asana-renewal`: senza questa riga prende `null` e
     * risponde a caso (31 su 31, misurato in fase 3). Sotto soglia resta
     * `null`: non si inventa niente. */
    const char *chiave_vera = chiave;
    size_t chiave_vera_len = kl;
    char risolta[CERCA_CHIAVE_MAX];
    double conf_risolta = -1.0;
    int risolvi = 1;
    {
        const jval_t *jr = json_get(arg, FILO_A_RESOLVE);
        if (jr) {
            if (jr->tipo != J_BOOL) {
                payload_errore_arg(out, "resolve", "true or false", jr);
                return 1;
            }
            risolvi = jr->booleano;
        }
    }
    uint32_t vl = 0;
    const uint8_t *v = motore_get(s->mo, chiave, kl, &vl);
    if (!v && risolvi) {
        char qnorm[CERCA_QUERY_MAX];
        size_t qn = normalizza(chiave, kl, qnorm, sizeof qnorm);
        cerca_voce_t voci[1];
        size_t nv = 0;
        if (cerca_classifica(s, qnorm, qn, 1, 0, voci, &nv) != 0) {
            payload_errore(out, -32603, "out of memory for the resolution");
            return 1;
        }
        if (nv > 0 && voci[0].chiave_len < sizeof risolta) {
            memcpy(risolta, voci[0].chiave, voci[0].chiave_len);
            risolta[voci[0].chiave_len] = '\0';
            uint32_t vl2 = 0;
            const uint8_t *v2 = motore_get(s->mo, risolta,
                                           voci[0].chiave_len, &vl2);
            if (v2) {
                v = v2;
                vl = vl2;
                chiave_vera = risolta;
                chiave_vera_len = voci[0].chiave_len;
                conf_risolta = voci[0].confidenza;
            }
        }
    }
    if (!v) {
        JBUF_LIT(out, "null");        /* il silenzio e' onesto [M4] */
        return 0;
    }
    /* [S2] il click implicito: la chiave aperta era fra i risultati
     * dell'ultima cerca? Allora quella query ha portato a un colpo */
    ricerca_click(s, chiave_vera, chiave_vera_len);
    /* leggere e' leggere: il colpo del prefetcher [P7] si conta qui — ma
     * sulla chiave RISOLTA. `prefetch_tocca` confronta i byte esatti,
     * quindi passando `chiave` il parcheggio (che contiene la chiave piena,
     * predetta dall'arena) non combaciava mai e il colpo speculativo
     * spariva dal conto: il dato era giusto, mentiva la misura — e sono
     * proprio hit, hit_induced e saved_bytes a dire se il gateway vale. */
    if (s->pf)
        prefetch_tocca(s->pf, chiave_vera, chiave_vera_len, s->richieste);
    /* [P13] e la chiave RISOLTA e' quella che entra nel turno: aprire per
     * nome sbagliato non deve legare il nome sbagliato a nessuno */
    turno_nota(s, chiave_vera, chiave_vera_len);
    size_t mostra = 0;
    int troncato = 0;
    taglia(vl, (size_t)bd, &mostra, &troncato);
    JBUF_LIT(out, "{\"" FILO_K_KEY "\":\"");
    jbuf_testo(out, chiave_vera, chiave_vera_len);
    JBUF_LIT(out, "\"");
    if (chiave_vera != chiave) {
        /* [S8] la chiave e' stata RISOLTA: si dichiara da dove e con che
         * confidenza. Chi legge sa cosa ha aperto davvero. La chiave si
         * chiude SEMPRE prima, altrimenti il numero della confidenza si
         * porta dietro una virgoletta di troppo (rotto al primo giro) */
        char conf[40];
        snprintf(conf, sizeof conf, "%.3f", conf_risolta);
        JBUF_LIT(out, ",\"resolved_from\":\"");
        jbuf_testo(out, chiave, kl);
        JBUF_LIT(out, "\",\"" FILO_K_CONFIDENCE "\":");
        jbuf_add(out, conf, strlen(conf));
    }
    JBUF_LIT(out, ",\"" FILO_K_VALUE "\":\"");
    jbuf_testo(out, (const char *)v, mostra);
    JBUF_LIT(out, "\",\"" FILO_K_TOTAL_BYTES "\":");
    jbuf_num(out, (double)vl);
    JBUF_LIT(out, ",\"" FILO_K_TRUNCATED "\":");
    if (troncato)
        JBUF_LIT(out, "true");
    else
        JBUF_LIT(out, "false");
    JBUF_LIT(out, "}");
    return 0;
}

/* [M17] ricorda: la put, col nome del profilo small. Una sola
 * implementazione: il verbo cambia nome, non comportamento */
static int tool_ricorda(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    return tool_put(s, arg, out);
}

/* --------------------------------------------- il catalogo dei tool [M8] */

typedef int (*tool_fn)(mcp_t *, const jval_t *, jbuf_t *);

typedef struct {
    const char *nome;
    const char *descrizione;
    const char *schema;
    tool_fn     gira;
} tool_t;

/* [S2] giudica: la porta ESPLICITA del segnale. La chiave e' required,
 * utile e' required (true/false), la query e' opzionale: senza query il
 * giudizio si attribuisce ai segmenti della CHIAVE, che e' un segnale
 * piu' debole e la description lo dice. Il namespace e' quello della
 * chiave: si impara dove si e' giudicato. */
static int tool_giudica(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    /* [S7] la porta esplicita: il catalogo gia' la esclude fuori dal
     * modo addestrata, e qui si ripete la regola nell'unico punto che
     * scrive — due porte, una verita' (il costo e' un confronto) */
    if (mcp_modo(s) != MCP_MODO_ADDESTRATA) {
        payload_errore_profilo(s, out, "judge");
        return 1;
    }
    size_t kl = 0;
    const char *chiave = arg_stringa(out, arg, FILO_A_KEY, &kl);
    if (!chiave)
        return 1;
    const jval_t *ju = json_get(arg, FILO_A_USEFUL);
    if (!ju || ju->tipo != J_BOOL) {
        payload_errore_arg(out, "useful", "true or false", ju);
        return 1;
    }
    const jval_t *jq = json_get(arg, FILO_A_QUERY);
    char tok[CERCA_TOKENS_MAX][RICERCA_TOKEN_MAX];
    size_t tl[CERCA_TOKENS_MAX];
    size_t nt;
    if (jq) {
        const char *q = json_str(jq, NULL);
        if (!q) {
            payload_errore_arg(out, "query", "a string", jq);
            return 1;
        }
        nt = ricerca_tokenizza(q, strlen(q), tok, tl, CERCA_TOKENS_MAX);
    } else {
        nt = ricerca_tokenizza(chiave, kl, tok, tl, CERCA_TOKENS_MAX);
    }
    ricerca_conta(s->ric, chiave, kl, tok, tl, nt, ju->booleano);
    char hex[16];
    snprintf(hex, sizeof hex, "%08lx", ricerca_indice(s->ric));
    JBUF_LIT(out, "{\"judged\":true,\"tokens\":");
    jbuf_num(out, (double)nt);
    JBUF_LIT(out, ",\"index\":\"");
    jbuf_testo(out, hex, strlen(hex));
    JBUF_LIT(out, "\"}");
    return 0;
}

/* [S5] dimentica: la tabella si azzera e la chiave riservata si cancella.
 * Dopo, l'indice torna quello del db senza giudizi, e la classifica torna
 * identica a prima di imparare: il gate lo verifica per UGUAGLIANZA di
 * hash, non a parole — la privacy e' un test, non una promessa. */
static int tool_dimentica(mcp_t *s, const jval_t *arg, jbuf_t *out)
{
    (void)arg;                        /* non prende ordini: dimentica tutto */
    size_t prima = s->ric ? s->ric->n : 0;
    if (s->ric)
        memset(s->ric, 0, sizeof *s->ric);
    (void)motore_del(s->mo, RICERCA_LOG_CHIAVE, RICERCA_LOG_CHIAVE_LEN);
    char hex[16];
    snprintf(hex, sizeof hex, "%08lx", ricerca_indice(s->ric));
    JBUF_LIT(out, "{\"entries_forgotten\":");
    jbuf_num(out, (double)prima);
    JBUF_LIT(out, ",\"index\":\"");
    jbuf_testo(out, hex, strlen(hex));
    JBUF_LIT(out, "\"}");
    return 0;
}

static const tool_t CATALOGO[] = {
{ FILO_V_PUT,
  "Writes a key/value pair, with an optional TTL in ticks (INTEGER; "
  "fractions and non-numbers are refused). The TTL is "
  "inclusive: the entry born at t with TTL T is dead when now >= t + T; "
  "0 = forever. Overwrites an existing key. Above 4096 ticks the TTL "
  "is refused (that is the window of the expiry ring).",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"value\":{\"type\":\"string\"},"
  "\"ttl\":{\"type\":\"integer\",\"description\":"
  "\"lifetime in ticks; 0 = forever (default 0)\"}"
  "},\"required\":[\"key\",\"value\"]}",
  tool_put },

{ FILO_V_GET,
  "Returns the value of the EXACT key with confidence 1.0, or null: "
  "silence is honest, never a lie. If you do not remember the exact key, "
  "use ask. If the value is large and a glance is enough, use peek "
  "(you pay only the preview, not the whole value).",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"}"
  "},\"required\":[\"key\"]}",
  tool_get },

{ FILO_V_PEEK,
  "PREVIEW, NOT THE WHOLE VALUE: the first byte_max bytes of a key's "
  "value (byte_max: integer 1..4096, default 128). The context window is "
  "the expensive resource and the LAYER decides it, not the model. Returns "
  "key, the preview, the exact TOTAL size (total_bytes) and truncated "
  "true/false: the cut is ALWAYS declared, so whoever reads knows how much "
  "was cut and how much is left. Missing key -> null (silence is "
  "honest). If you need the whole value, use get.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"bytes of the value to show (1..4096; default 128)\"}"
  "},\"required\":[\"key\"]}",
  tool_sbircia },

{ FILO_V_DESCRIBE,
  "The full discovery of a key in ONE call: for a small model every extra "
  "round trip is one more chance to fail. Returns value, total size "
  "(total_bytes), truncated, absolute expiry in ticks (0 = forever) and "
  "the neighbours: the keys of ITS namespace (prefix up to the last '/'; "
  "without '/' it is the whole arena), itself included, in order, NAMES "
  "ONLY -- values are the business of peek/get. byte_max caps the value "
  "(0 = no limit); neighbours is how many names at most (1..64, default "
  "8), with the true total even beyond the cap. Missing key -> null.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"bytes of the value to show (0..1048576; 0 = no limit)\"},"
  "\"neighbours\":{\"type\":\"integer\",\"description\":"
  "\"max neighbour names (1..64; default 8)\"}"
  "},\"required\":[\"key\"]}",
  tool_tutto_di },

{ FILO_V_ASK,
  "The probable question: up to k (integer 1..8, default 8) answers close "
  "to the query, EACH with key, value and declared confidence (1.0 = "
  "exact, otherwise Jaccard similarity 0..1). WARNING: the similarity is "
  "SYNTACTIC (positional bigrams + MinHash), NOT semantic: it understands "
  "typos and nearly identical keys, NOT synonyms. Low confidence = try "
  "another wording: it is one-round self-correction. byte_max (integer "
  "0..1048576, default 0 = no limit) is the budget of the answer: when "
  "present, entries that do not fit are truncated or omitted -- and it "
  "declares how much was cut (omitted, truncated per entry).",
  "{\"type\":\"object\",\"properties\":{"
  "\"query\":{\"type\":\"string\"},"
  "\"k\":{\"type\":\"integer\",\"description\":"
  "\"max answers (1..8; default 8)\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"budget of the answer in bytes (0..1048576; 0 = no limit)\"}"
  "},\"required\":[\"query\"]}",
  tool_chiedi },

{ FILO_V_RANGE,
  "Every live key in [from, to] in key order, with its value: the work a "
  "hash index cannot do. Returns up to k pairs (integer 1..64, default "
  "32) PLUS the total number of matches even beyond the cap. byte_max "
  "(integer 0..1048576, default 0 = no limit) is the budget of the "
  "answer: when present, entries that do not fit are truncated or "
  "omitted -- and it declares how much was cut (omitted, truncated per "
  "entry).",
  "{\"type\":\"object\",\"properties\":{"
  "\"from\":{\"type\":\"string\"},"
  "\"to\":{\"type\":\"string\"},"
  "\"k\":{\"type\":\"integer\",\"description\":"
  "\"max pairs (1..64; default 32)\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"budget of the answer in bytes (0..1048576; 0 = no limit)\"}"
  "},\"required\":[\"from\",\"to\"]}",
  tool_intervallo },

{ FILO_V_EXISTS,
  "Cheap prefilter and BATCH: one call, N keys (max 256), N verdicts. "
  "0 = certainly not there (never false negatives on live keys), "
  "1 = probably there (Bloom: deleted keys stay \"1\" until the next "
  "compaction -- it is a filter, not an index). Use it to decide "
  "WHETHER it is worth calling get or ask.",
  "{\"type\":\"object\",\"properties\":{"
  "\"keys\":{\"type\":\"array\",\"items\":{\"type\":\"string\"}}"
  "},\"required\":[\"keys\"]}",
  tool_presente },

{ FILO_V_DELETE,
  "Deletes a key. A missing key is an ERROR said out loud (code and "
  "reason), not a silent success: deleting what is not there is not a "
  "confirmation.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"}"
  "},\"required\":[\"key\"]}",
  tool_del },

{ FILO_V_ADVANCE,
  "Moves the engine clock to the ABSOLUTE tick (not a delta) and expires "
  "in batch. The clock belongs to the caller: the server has no wall "
  "clock, time moves only if you move it.",
  "{\"type\":\"object\",\"properties\":{"
  "\"now\":{\"type\":\"integer\",\"description\":\"absolute tick\"}"
  "},\"required\":[\"now\"]}",
  tool_avanza },

{ FILO_V_AUDIT,
  "Self-check of the contract: counts the live entries walking the arena "
  "and compares them with the internal counter. coherent=false = broken "
  "contract: do not trust the data.",
  "{\"type\":\"object\",\"properties\":{}}",
  tool_audit },

{ FILO_V_SAVE,
  "Writes the compacted snapshot to disk (PDB2 format: the clock "
  "travels with the data, CRC-32 per "
  "entry, safe prefix on read) and truncates the WAL when the snapshot"
  " is the db file [W5]. WITHOUT `name` it saves to the file this server"
  " OWNS: that is the normal case, and it does not ask you to guess the"
  " working directory of the process. A RELATIVE name resolves in the"
  " folder of the db (not the cwd), an absolute name is used as it is --"
  " saving elsewhere stays possible, but then the WAL is not truncated:"
  " it is the log of another db.",
  "{\"type\":\"object\",\"properties\":{"
  "\"name\":{\"type\":\"string\",\"description\":"
  "\"where to save; absent = the db file\"}"
  "}}",
  tool_salva },

{ FILO_V_PREFETCH_STAT,
  "The MEASURE of the speculative prefetcher (chapter 12): how many "
  "predictions parked, how many live, how many hits (a get of a parked "
  "key), how many died without a hit (pollution), hit_rate, and the "
  "balance in bytes (the savings of avoided discoveries minus the cost "
  "of the injected handles). LIMITS: predictions come from the "
  "SYNTACTIC similarity of the reasoning trace, not semantic; a low "
  "hit_rate = speculation costs more than it saves: the number is "
  "honest even when it contradicts the idea.",
  "{\"type\":\"object\",\"properties\":{}}",
  tool_prefetch_stat },

{ FILO_V_METRICS,
  "THE ARENA METRICS, for whoever looks from outside: arena (used, "
  "capacity, capacity_max, garbage), live entries COUNTED and DECLARED "
  "with the coherence verdict [I7], entries, slots (entry, tombstones, "
  "load factor DECLARED x10), bloom (bits, probes saved), time (expired "
  "in batch), order (fence, passes of the enclosure), tick and the "
  "declared fault. READ-ONLY: it writes nothing, does not move the clock "
  "[I8], does not compact. LIMITS: these are NUMBERS, not keys -- names "
  "are asked to `range`, values to `open`/`get`; the [I7] count costs one "
  "walk of the arena, so call it to LOOK, not in a tight loop. SERVICE "
  "verb: it answers in every mode and does not appear in tools/list (it "
  "is not a model verb).",
  "{\"type\":\"object\",\"properties\":{}}",
  tool_metriche },

{ FILO_V_ENCODING,
  "THE IDENTITY CARD OF A KEY: how it lives inside the arena. Where its"
  " record is (sorted or young region), how much it really weighs (header"
  " + key + value), how much its semantic derivative weighs, whether the"
  " bloom declares it present and what share of the live arena it takes."
  " A MISSING key has its card anyway (\"absent\"), and an EXPIRED but not"
  " yet buried key shows up as \"expired_unburied\": the diagnosis is the"
  " answer, and a read that consumed it would erase the evidence."
  " READ-ONLY: it writes nothing, does not move the clock, does not count"
  " probes. SERVICE verb: it answers in every mode and does not appear in"
  " tools/list (it is not a model verb, it is the verb of whoever looks).",
  "{\"type\":\"object\",\"properties\":{\"key\":{\"type\":\"string\"}},"
  "\"required\":[\"key\"]}",
  tool_come_vive },

{ FILO_V_PREFILL,
  "The PACKAGE of the prefill arm: the keys you will need in this "
  "turn, with their VALUES, ready to use without a second round trip. It "
  "is a PREDICTION, NOT A CERTAINTY: the prefetcher picks the keys from "
  "the SYNTACTIC similarity of the trace (not semantic: synonyms stay "
  "out), and the confidence per entry is the SHARE of the turn (0..1, "
  "three decimals): it is not the confidence of the exact match (1.000 is"
  " the signature of get/open), and it is 1.000 only in the degenerate "
  "case of ONE live key, where the share is 1 by construction. "
  "trace (required) is the text of the turn; byte_max (integer 0..4096, "
  "default 1024) is the budget of the WHOLE payload: whole entries enter "
  "while they fit, the first that does not fit enters with a TRUNCATED "
  "value and says so (truncated, total_bytes), the others are omitted -- "
  "and truncated is ALWAYS written. \"byte\" is what the package weighs "
  "(the entries). "
  "0 = no declared limit. NO RESULT = honest silence: "
  "empty entries and 0 bytes, never an invention. READ-ONLY: it writes "
  "nothing, does not move time, does not count hits; the value is the one "
  "of the engine AT THE MOMENT OF THE CALL. At most 4 entries per "
  "package (they are paid in context), and a key already written in the "
  "trace does not enter (dedup). "
  "SERVICE VERB: it answers in every mode and does NOT appear in "
  "tools/list -- the catalog the model reads stays the one of its profile "
  "(three verbs in small), and this door belongs to the BENCH.",
  "{\"type\":\"object\",\"properties\":{"
  "\"trace\":{\"type\":\"string\",\"description\":"
  "\"the text of the agent's turn (what it is about to think or ask)\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"budget of the payload in bytes (0..4096; default 1024; 0 = no "
  "limit)\"}"
  "},\"required\":[\"trace\"]}",
  tool_prefill },

{ FILO_V_SEARCH,
  "The PERMISSIVE search: given a few tokens, it finds the keys that "
  "contain them EVEN when the namespace is omitted, mangled or "
  "missing. You do not need the exact key: 'aws' finds "
  "secrets/password-aws, 'grafana' finds secrets/password-grafana, a "
  "one-character typo still passes. Returns up to k names (integer 1..32, "
  "default 5) EACH with the DECLARED confidence 0..1 (never 1.0: "
  "that belongs to the exact key) and the size of the value "
  "(value_bytes) -- values are the business of open. Order "
  "deterministic: decreasing confidence, then shorter key, then "
  "bytes. No result = empty array (honest silence, never a fake "
  "tie). byte_max (integer 0..1048576, default 0 = no "
  "limit) is the budget of the answer: when present, entries that do not "
  "fit are OMITTED and counted (omitted). LIMITS: it searches by SHAPE "
  "(casefold, unified separators, substring, one-character "
  "typo), NOT by meaning: synonyms stay out. "
  "IN SMALL MODE THE ANSWER ALSO CARRIES THE VALUE of the first entries "
  "(value, total_bytes, truncated) with the FIXED cap of 128 bytes decided "
  "by the layer: in that profile value_max, byte_max and with_values do "
  "not exist, and whoever sends them receives the error that teaches. A "
  "small model does "
  "not make the second hop, so the first one must be enough. In the full "
  "modes values do not arrive unless with_values:true (and there the two "
  "knobs exist).",
  "{\"type\":\"object\",\"properties\":{"
  "\"query\":{\"type\":\"string\"},"
  "\"k\":{\"type\":\"integer\",\"description\":"
  "\"max names (1..32; default 5)\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"budget of the answer in bytes (0..1048576; 0 = no limit)\"},"
  "\"with_values\":{\"type\":\"boolean\",\"description\":"
  "\"carries the value of the entries (default: true in small mode, false "
  "in the full modes)\"},"
  "\"value_max\":{\"type\":\"integer\",\"description\":"
  "\"byte budget of the value of each entry (0..4096; default 128; "
  "0 = no value)\"},"
  "\"mode\":{\"type\":\"string\",\"description\":"
  "\"exact or trained: the latter weighs the tokens with the lexicon "
  "learned from the judgements, and declares the VERSION of the table "
  "(index). Without judgements the two modes are identical. The DEFAULT "
  "is the one of the db (deterministic -> exact, trained -> trained): "
  "asking for trained on a deterministic db is an error that teaches\"}"
  "},\"required\":[\"query\"]}",
  tool_cerca },
{ FILO_V_JUDGE,
  "The judgement that TEACHES the search: it says whether a key was "
  "useful for a query. key (required) and useful (required, true/false); "
  "query optional -- without it the judgement goes to the segments of the "
  "key, which is a weaker signal. The signal stays in the NAMESPACE of "
  "the key: you learn where you judged, and secrets/ does not learn from "
  "products/. The implicit click (open after search) counts on its own. "
  "Returns judged, tokens (how many tokens learned) and index, the "
  "version of the table: two runs on the same index give the same "
  "ranking. SERVED ONLY IN TRAINED MODE: in deterministic mode the "
  "memory does not learn and the verb does not appear in tools/list.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"useful\":{\"type\":\"boolean\"},"
  "\"query\":{\"type\":\"string\"}},"
  "\"required\":[\"key\",\"useful\"]}",
  tool_giudica },
{ FILO_V_FORGET,
  "WIPES what the search learned, and deletes the copy on disk: "
  "after that the index is the one of the db without judgements and the "
  "ranking is identical to the one before learning. It is the verb of "
  "privacy: the judgement log is as sensitive as the keys, and it is "
  "erased in one gesture.",
  "{\"type\":\"object\",\"properties\":{}}",
  tool_dimentica },

/* [M17] the two verbs that exist ONLY in the small profile: the bench
 * tries both profiles, and tools/list never lies about what is served.
 * [S9] That is why their description IS the face of the profile: no
 * budget knob (the layer decides it, 128 fixed bytes), and whoever sends
 * it anyway receives the error that teaches. */
{ FILO_V_OPEN,
  "The EXACT value of a key: the single verb "
  "of the small profile (get and peek together). The value is BOUNDED by "
  "the layer: the first 128 bytes, with the DECLARED pact -- "
  "total_bytes (the real size) and truncated true/false, always. Here "
  "the budget is not asked for: a small model does not turn knobs, and the "
  "cap is set by the layer. "
  "If the exact key is not there, it RESOLVES it with the same search as "
  "search (omitted namespace, case, a typo) and DECLARES it: "
  "resolved_from (what you asked for) and confidence (0..1). Below "
  "threshold, or with resolve:false, the missing key stays null (silence "
  "is honest, never a lie). If you do not remember the exact name, open "
  "resolves by itself; search is to see the alternatives.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"resolve\":{\"type\":\"boolean\",\"description\":"
  "\"resolves the key permissively when it does not exist (default "
  "true)\"}"
  "},\"required\":[\"key\"]}",
  tool_apri },

{ FILO_V_REMEMBER,
  "Writes a key/value pair, with an optional TTL in ticks "
  "(INTEGER; fractions and non-numbers are refused). The TTL is "
  "inclusive: the entry born at t with TTL T is dead when now >= "
  "t + T; 0 = forever. Overwrites the existing key. Above 4096 "
  "ticks the TTL is refused (that is the window of the "
  "expiry ring). Namespaced keys (in-corso/..., nota/...): search lists"
  " them by prefix.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"value\":{\"type\":\"string\"},"
  "\"ttl\":{\"type\":\"integer\",\"description\":"
  "\"lifetime in ticks; 0 = forever (default 0)\"}"
  "},\"required\":[\"key\",\"value\"]}",
  tool_ricorda },
};

/* [S9] LA FACCIA DEL PROFILO SMALL: due casi d'uso, due cataloghi.
 *
 * Il modo del db si sceglie all'AVVIO (MOTORE_MCP_MODO), non per chiamata.
 * Il profilo small non ha un lessico e non impara: annunciargli un argomento
 * `modo` significa farglielo chiedere, e un modello piccolo paga ogni turno.
 * Misurato nella fase 4 (`francescoseragni/ddbb-fase4`): con lo schema che
 * pubblicava `modo`, il 3B ha chiesto `modo:"trained"` 49 volte su 126
 * chiamate; l'errore che insegna lo salvava, ma il costo era reale.
 * Le MANOPOLE DEL BUDGET sono lo stesso difetto con un altro nome:
 * `valore_max: 0` vuol dire "nessun valore" e `byte_max: 0` vuol dire
 * "nessun limite" — due polarita' opposte nello stesso schema, e dal banco
 * un modello ha passato davvero lo 0 credendo di spegnere il valore. Qui il
 * budget lo decide il layer con un tetto FISSO (SMALL_TETTO_BYTE, 128): la
 * manopola non si annuncia e non si gira.
 *
 * Qui c'e' solo cio' che CAMBIA nel profilo small: chi non compare ha una
 * faccia sola. Regola: se un argomento non esiste in questo profilo, non si
 * annuncia; se arriva lo stesso, l'errore dice dove si sceglie (l'avvio del
 * server per `modo`, il layer con i suoi 128 byte per i budget). */
typedef struct {
    const char *nome;
    const char *descrizione;
    const char *schema;
} faccia_t;

static const faccia_t FACCIA_SMALL[] = {
{ FILO_V_SEARCH,
  "The PERMISSIVE search of the small profile: given a few tokens it "
  "finds the keys that contain them EVEN when the namespace is omitted, "
  "mangled or missing (a one-character typo passes). Returns up to "
  "k entries (integer 1..32, default 5) and EACH ONE CARRIES THE VALUE: "
  "value, total_bytes (the real size) and truncated true/false. The value "
  "is BOUNDED by the layer with a FIXED cap of 128 bytes: here the budget "
  "is not asked for (a small model does not turn knobs) and truncated "
  "declares itself always. Here the second "
  "hop is not needed: the first answer is enough. Every entry declares the "
  "confidence 0..1 (never 1.0: that belongs to the exact key). No "
  "result = empty array (honest silence). LIMITS: it searches "
  "by SHAPE, not by meaning: synonyms stay out. The "
  "arguments are query and k, and NOTHING ELSE: this profile has no knob "
  "to turn, because the layer decides the budget and the value always "
  "travels. This "
  "profile does not weigh the tokens with a learned lexicon, and has no "
  "argument to ask for it.",
  "{\"type\":\"object\",\"properties\":{"
  "\"query\":{\"type\":\"string\"},"
  "\"k\":{\"type\":\"integer\",\"description\":"
  "\"max names (1..32; default 5)\"}"
  "},\"required\":[\"query\"]}" },
};

#define N_FACCE_SMALL (sizeof FACCIA_SMALL / sizeof FACCIA_SMALL[0])

/* la faccia del verbo in questo profilo, o NULL se ne ha una sola */
static const faccia_t *faccia_small(const char *nome)
{
    if (!nome)
        return NULL;
    for (size_t i = 0; i < N_FACCE_SMALL; i++)
        if (strcmp(FACCIA_SMALL[i].nome, nome) == 0)
            return &FACCIA_SMALL[i];
    return NULL;
}

#define N_TOOL (sizeof CATALOGO / sizeof CATALOGO[0])

static const tool_t *trova_tool(const mcp_t *s, const char *nome)
{
    if (!nome)
        return NULL;
    for (size_t i = 0; i < N_TOOL; i++)
        if (strcmp(CATALOGO[i].nome, nome) == 0)
            /* [M18] il verbo di servizio risponde in ogni modo */
            return (servito(s, nome) || di_servizio(nome))
                   ? &CATALOGO[i] : NULL;
    return NULL;
}

/* [M17] il verbo esiste nel catalogo ma non in questo profilo: e'
 * l'errore che insegna, non il silenzio dello sconosciuto */
static int escluso_dal_profilo(const mcp_t *s, const char *nome)
{
    if (!nome)
        return 0;
    for (size_t i = 0; i < N_TOOL; i++)
        if (strcmp(CATALOGO[i].nome, nome) == 0)
            return !servito(s, nome) && !di_servizio(nome);
    return 0;
}

/* ------------------------------------------------- il filo JSON-RPC [M1] */

static void risposta_errore(jbuf_t *b, const jval_t *id, int codice,
                            const char *msg)
{
    JBUF_LIT(b, "{\"jsonrpc\":\"2.0\",\"id\":");
    json_scrivi(b, id);                  /* NULL -> "null"            */
    JBUF_LIT(b, ",\"error\":{\"code\":");
    jbuf_num(b, (double)codice);
    JBUF_LIT(b, ",\"message\":\"");
    jbuf_testo(b, msg, strlen(msg));
    JBUF_LIT(b, "\"}}");
}

static void scrivi_tools_list(const mcp_t *s, jbuf_t *b)
{
    JBUF_LIT(b, "{\"tools\":[");
    size_t scritti = 0;
    for (size_t i = 0; i < N_TOOL; i++) {
        if (di_servizio(CATALOGO[i].nome))
            continue;                /* [M18] il verbo di servizio non e'
                                        del modello: fuori dalla lista in
                                        ogni modo, e servito lo stesso */
        if (!servito(s, CATALOGO[i].nome))
            continue;                /* [M17] il profilo filtra QUI, e
                                        tools/list non mente mai */
        if (scritti++)
            JBUF_LIT(b, ",");
        /* [S9] la faccia del profilo: in small un verbo mostra solo gli
         * argomenti che quel profilo ha davvero ([M17]: tools/list non
         * mente mai su cosa serve). */
        const char *descrizione = CATALOGO[i].descrizione;
        const char *schema = CATALOGO[i].schema;
        if (mcp_modo(s) == MCP_MODO_SMALL) {
            const faccia_t *f = faccia_small(CATALOGO[i].nome);
            if (f) {
                descrizione = f->descrizione;
                schema = f->schema;
            }
        }
        JBUF_LIT(b, "{\"name\":\"");
        jbuf_add(b, CATALOGO[i].nome, strlen(CATALOGO[i].nome));
        JBUF_LIT(b, "\",\"description\":\"");
        jbuf_testo(b, descrizione, strlen(descrizione));
        JBUF_LIT(b, "\",\"inputSchema\":");
        jbuf_add(b, schema, strlen(schema));
        JBUF_LIT(b, "}");
    }
    JBUF_LIT(b, "]}");
}

/* l'involucro di tools/call: il payload viaggia come testo [M2] */
static void scrivi_result_tool(jbuf_t *b, const jval_t *id,
                               const char *payload, size_t plen,
                               int is_error)
{
    JBUF_LIT(b, "{\"jsonrpc\":\"2.0\",\"id\":");
    json_scrivi(b, id);
    JBUF_LIT(b, ",\"result\":{");
    if (is_error)
        JBUF_LIT(b, "\"isError\":true,");
    JBUF_LIT(b, "\"content\":[{\"type\":\"text\",\"text\":\"");
    jbuf_testo(b, payload, plen);
    JBUF_LIT(b, "\"}]}}");
}

int mcp_gestisci(mcp_t *s, const char *richiesta, size_t len,
                 char **risposta, size_t *risposta_len)
{
    if (risposta)
        *risposta = NULL;
    if (risposta_len)
        *risposta_len = 0;
    if (!s || !richiesta || !risposta)
        return -1;

    jbuf_t b;
    if (jbuf_init(&b) != 0)
        return -1;

    jval_t *root = json_parse(richiesta, len);
    s->richieste++;

    /* la consumazione dello staging [P3][P6]: un file piccolo per
     * richiesta, l'orologio e' il contatore qui sopra. Il costo e'
     * dichiarato nel banco del capitolo 12. */
    if (s->pf)
        prefetch_consuma(s->pf, s->staging, s->richieste);

    if (!root) {
        risposta_errore(&b, NULL, -32700, "invalid JSON");
    } else {
        const jval_t *id = json_get(root, "id");
        const char *metodo = json_str(json_get(root, "method"), NULL);
        const jval_t *params = json_get(root, "params");

        if (!metodo) {
            if (id)
                risposta_errore(&b, id, -32600, "missing method");
        } else if (!id) {
            /* notifica: accettata, nessuna risposta e' la risposta */
        } else if (strcmp(metodo, "initialize") == 0) {
            /* [S7] il modo viaggia nel saluto: chi si collega sa subito
             * quale promessa sta comprando, senza una chiamata in piu' */
            JBUF_LIT(&b, "{\"jsonrpc\":\"2.0\",\"id\":");
            json_scrivi(&b, id);
            JBUF_LIT(&b, ",\"result\":{\"protocolVersion\":\"" MCP_SPEC
                         "\",\"capabilities\":{\"tools\":{}},"
                         "\"serverInfo\":{\"name\":\"" SERVER_NOME
                         "\",\"version\":\"" SERVER_VERSIONE
                         "\",\"mode\":\"");
            jbuf_add(&b, modo_nome(s->modo), strlen(modo_nome(s->modo)));
            JBUF_LIT(&b, "\"}}}");
        } else if (strcmp(metodo, "ping") == 0) {
            JBUF_LIT(&b, "{\"jsonrpc\":\"2.0\",\"id\":");
            json_scrivi(&b, id);
            JBUF_LIT(&b, ",\"result\":{}}");
        } else if (strcmp(metodo, "tools/list") == 0) {
            JBUF_LIT(&b, "{\"jsonrpc\":\"2.0\",\"id\":");
            json_scrivi(&b, id);
            JBUF_LIT(&b, ",\"result\":");
            scrivi_tools_list(s, &b);
            JBUF_LIT(&b, "}");           /* chiude il root: il post
                                             mortem del banco lo conta */
        } else if (strcmp(metodo, "tools/call") == 0) {
            const char *nome = verbo_canonico(
                json_str(json_get(params, "name"), NULL));
            const jval_t *args = json_get(params, "arguments");
            /* [M21] prima di tutto il resto: l'italiano diventa il nome
             * del contratto, una volta sola */
            argomenti_normalizza((jval_t *)args);
            const tool_t *t = trova_tool(s, nome);
            if (!t && escluso_dal_profilo(s, nome)) {
                /* [M17] il verbo esiste, ma non qui: l'errore che
                 * insegna, col verbo giusto dentro [M14] */
                jbuf_t payload;
                if (jbuf_init(&payload) != 0) {
                    risposta_errore(&b, id, -32603,
                                    "memory: the error that teaches could not even"
                                    " be written");
                } else {
                    payload_errore_profilo(s, &payload, nome);
                    scrivi_result_tool(&b, id, payload.p, payload.n, 1);
                    s->byte_payload += payload.n;
                    jbuf_libera(&payload);
                }
            } else if (!t) {
                risposta_errore(&b, id, -32602, "unknown tool");
            } else {
                jbuf_t payload;
                /* gialli della review: l'init non si controllava e un
                 * malloc caduto toccava la struct morta a mani nude */
                if (jbuf_init(&payload) != 0) {
                    risposta_errore(&b, id, -32603,
                                   "memory: the tool could not even"
                                   " begin");
                } else {
                    int is_error = t->gira(s, args, &payload);
                    scrivi_result_tool(&b, id, payload.p, payload.n,
                                       is_error);
                    s->byte_payload += payload.n;
                    jbuf_libera(&payload);
                }
            }
        } else {
            risposta_errore(&b, id, -32601, "unknown method");
        }
    }
    json_libera(root);

    if (b.rotto) {                        /* morte atomica del buffer  */
        jbuf_libera(&b);
        return -1;
    }
    if (b.n == 0) {                       /* notifica: il silenzio e'  */
        jbuf_libera(&b);                  /* la risposta giusta [M1]   */
        return 0;
    }
    *risposta = b.p;
    if (risposta_len)
        *risposta_len = b.n;
    return 0;
}
