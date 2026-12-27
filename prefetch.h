/*
 * prefetch.h — il prefetcher speculativo: la memoria che guarda i
 * pensieri. CAPITOLO 12.
 *
 * LA METAFORE: la CPU prefetcha le istruzioni guardando lo stream; il
 * database prefetcha guardando lo stream di ragionamento dell'agente.
 * Estrarre costa ~zero, ragionare costa caro: allora estraiamo piu'
 * di quanto serve, adesso — ma in parcheggio, NON in contesto.
 *
 * LA GEOMETRIA (la decisione aperta del capitolo, chiusa cosi'):
 * due processi, un file. L'hook pre_agent di Vibe e' il PRODUTTORE:
 * legge la traccia del ragionamento, predice col motore, scrive il
 * file di staging e inietta gli handle nel contesto dell'agente.
 * Il server MCP e' il CONSUMATORE: consuma il file, parcheggia le
 * predizioni, ne conta la morte, registra i colpi, espone la MISURA.
 * Il percorso dello staging e' DERIVATO dal percorso del db (regola
 * del repo: un derivato, una funzione di derivazione sola):
 *   <db>.prefetch
 *
 * =====================================================================
 * IL CONTRATTO [P1]..[P9] (invariants-first: scritto prima del codice)
 * =====================================================================
 *  [P1] IL SEGNALE E' LA TRACCIA, NON UN MODELLO. La predizione di
 *       cio' che servira' e' la similarita' tra le finestre della
 *       traccia recente (l'ultima finestra e' la piu' viva) e le
 *       chiavi del motore. Nessun modello nuovo: bigrammi NON
 *       posizionali, Jaccard, una soglia numerata. Il Jaccard e'
 *       PESATO per rarita' nel corpus delle chiavi del TURNO (mini
 *       idf effimero, qui sotto): i grammi che compaiono in molte
 *       chiavi pesano quasi zero, i grammi rari guidano — il nudo
 *       resta il punto di confronto della MISURA (banco: la stessa
 *       similitudine, l'idf spento).
 *       (POST MORTEM, scritto col sangue del primo tentativo: il
 *       prefetcher era nato su chiedi, una query per finestra — ma
 *       i grammi del motore sono POSIZIONALI, l'hash mescola la
 *       posizione del bigramma: chiedi e' un fuzzy-PREFIX, non una
 *       ricerca per tema. Prediceva solo chiavi gia' scritte
 *       verbatim nella traccia — cioe' quelle che il dedup [P4]
 *       scarta per costruzione. Sarebbe nato muto. La similarita'
 *       per tema vive nel layer: derivata dalle chiavi a ogni giro
 *       dell'hook, effimera, mai un secondo indice persistente.)
 *  [P2] UNA PREDIZIONE E' UNA CHIAVE COPIATA, MAI UN PUNTATORE
 *       ALL'ARENA. L'arena si muove alla prossima put; lo staging no.
 *       Ogni predizione porta: la chiave, la confidenza dichiarata,
 *       e il costo in byte della scoperta che eviterebbe (stimato
 *       alla nascita sui byte della risposta che l'agente avrebbe
 *       dovuto leggere per trovarsi qui: 43 + chiave + valore per
 *       item — il bilancio si chiude solo se il risparmio e'
 *       misurato quando nasce la spesa).
 *  [P3] IL FILE DI STAGING E' UN CONTRATTO TRA DUE PROCESSI. Si scrive
 *       atomico (tmp + rename), si consuma solo se intero (parse
 *       fallito = silenzio, fail-open: un prefetcher rotto non deve
 *       MAI fermare il turno). Una generazione (il turn_id) si
 *       consuma una volta sola.
 *  [P4] NON SI PREFETCHA CIO' CHE L'AGENTE HA GIA' IN VISTA. Una
 *       chiave gia' presente nella traccia e' dedup: il contesto e'
 *       la risorsa cara dell'LLM, riproporlo e' il bug economico.
 *  [P5] LE PREFETCHATE SONO "FORSE", NON "SI'". La confidenza viaggia
 *       nell'handle one-liner; il valore NON entra mai nel contesto
 *       (entra solo se l'agente tira, con get). Zero predizioni =
 *       zero handle, zero byte: il silenzio e' onesto anche qui.
 *  [P6] LA SPECULAZIONE SCADE DA SE'. La morte e' contata in
 *       RICHIESTE dal consumatore (l'orologio e' del chiamante
 *       [I8]: il layer non vede l'anello del motore, conta i giri;
 *       mai un orologio da muro). Lo sweep e' in batch alla
 *       consumazione: mai una spazzata per richiesta.
 *  [P7] IL COLPO E' UN GET, ED E' LIBERO O INDOTTO. Hit = get con
 *       valore di una chiave parcheggiata e viva; conta UNA volta;
 *       la morte per TTL non cancella il colpo. Una predizione morta
 *       senza colpo e' inquinamento, e va contata come tale.
 *       (IL CONTO ONESTO): INDOTTO = la voce e' nata (o rinfrescata)
 *       nella generazione CORRENTE — l'handle e' nel contesto
 *       dell'agente, la domanda l'ha generata l'hook; LIBERO = la
 *       voce viene da una generazione passata — l'agente e' arrivato
 *       da solo, il parcheggio l'ha solo resa a portata. La frontiera
 *       e' la GENERAZIONE, dichiarata non risolta: un indotto di
 *       ieri puo' essere libero oggi. Due contatori, il totale resta
 *       la somma: risparmio = risparmio_libero + risparmio_indotto,
 *       e chi legge il bilancio sa cosa sta comprando.
 *  [P8] IL BILANCIO E' IN BYTE, CON FIRMA. Spesa = handle iniettati
 *       in contesto; risparmio = costo di scoperta dei colpi
 *       (misurato alla nascita, [P2]) — e da [P7] viaggia scisso:
 *       risparmio_libero accanto a risparmio. Il bilancio resta
 *       ottimista-con-firma, mai bugiardo per omissione. Il gate del
 *       capitolo e' numerato: hit-rate sotto soglia = la speculazione
 *       inquina piu' di quanto risparmia, e il dato si dichiara anche
 *       quando smentisce.
 *  [P9] IL PRODUTTORE VEDE L'ULTIMO SALVA, NON L'ARENA VIVA. L'hook
 *       legge lo snapshot (PDB2: col clock, [I13]); il consumatore vive
 *       nel server che possiede l'arena. La stalezza e' dichiarata e
 *       limitata dalla convenzione ("salva dopo scritture pesanti").
 *  [P10] LA PREDIZIONE NON VUOLE UN MOTORE: VUOLE L'ELENCO DELLE
 *       CHIAVI. Il motore entra in predici SOLO per enumerarle
 *       (intervallo). Chiunque possieda l'elenco (chiave, valore_len)
 *       COPIATO puo' predire: e' la porta per il produttore CLIENTE
 *       della lavagna (cap. 14): l'hook chiede l'elenco al CUSTODE
 *       via filo [L3] — e quello che vede e' L'ARENA VIVA, non lo
 *       snapshot: [P9] si RAFFORZA nel mondo del gateway (lo vedi
 *       tutto, cio' che il padrone vede). Limiti dichiarati del
 *       cliente: l'intervallo del filo porta un batch solo (64
 *       voci: oltre, la lavagna resta non predicibile dall'hook —
 *       una memoria di lavoro ci sta dentro); il costo [P2] si
 *       misura sulla forma DECODIFICATA che il filo consegna
 *       (json.c decodifica: la lunghezza e' quella vera).
 *  [P11] LA SOGLIA SI CORREGGE DAI CONTATORI, MAI DAL GUSTO (e mai
 *       dal calendario [I8]). La telemetria che il consumatore conta
 *       gia' (colpi [P7], morti-senza-colpo = inquinamento) aggiusta
 *       la soglia della predizione: FUNZIONE PURA dei contatori —
 *       dopo il riscaldamento (WARMUP consumazioni), ogni DWELL
 *       consumazioni: inquinamento > 3 x colpi del periodo -> SALE
 *       di un PASSO; colpi con inquinamento a zero -> SCENDE di un
 *       PASSO; altrimenti tiene. Bound numerati [MIN..MAX], isteresi
 *       = il dwell (mai flapping), mai apprendimento persistente
 *       [P1]: la soglia vive nel processo consumatore, due run dallo
 *       stesso stato partono dalla stessa soglia. La soglia viaggia
 *       nel filo [L3]: il produttore CLIENTE la chiede al custode
 *       (prefetch_stat) e predice con QUELLA; il produttore SNAPSHOT
 *       resta al default — la telemetria dell'altro processo non si
 *       vede da li', e il limite e' dichiarato.
 *
 * =====================================================================
 * IL PESO DEL CORPUS (mini idf per turno, [P1])
 * =====================================================================
 *  Il peso del bigramma e' log(n_chiavi / df): df = in quante chiavi
 *  vive compare il bigramma, contate in UNA passata sull'elenco che
 *  il chiamante consegna a predici [P10]. Il corpus e' LE CHIAVI DEL
 *  TURNO: statistica effimera, morta con la chiamata — mai un secondo
 *  indice persistente, mai la traccia come corpus.
 *  LIMITI dichiarati (scritti prima, non scoperti in produzione):
 *  - corpus sotto PREFETCH_IDF_MINIMO chiavi (~8): l'idf non significa
 *    niente, i pesi tornano 1 e il Jaccard pesato E' il nudo — l'idf
 *    si spegne da solo nel regime dove la gobba e' buona (3 chiavi,
 *    hit 1.00: non si tocca);
 *  - la confidenza [P5] resta 0..1: cambia la RICETTA della
 *    similarita', non la promessa dell'handle;
 *  - il corpus cambia a ogni turno: il peso muore col giro, il
 *    peso di un gramma non e' mai memoria di un turno passato;
 *  - un gramma che non compare in nessuna chiave del corpus pesa
 *    0: non puo' discriminare, non deve nemmeno diluire.
 *
 * =====================================================================
 * I LIMITI (dichiarati in testa, non scoperti in produzione)
 * =====================================================================
 *  - similarita' SINTATTICA (bigrammi non posizionali, casefold
 *    ASCII), non semantica: la traccia che dice "il capitolo
 *    dodici" non trova la chiave "capitolo-12" se non condividono
 *    bigrammi di parole. I sinonimi restano fuori: e' un limite
 *    dichiarato del metodo, non un difetto dell'implementazione;
 *  - il scan delle chiavi e' completo fino a 65536 chiavi vive:
 *    oltre, le eccedenti non partecipano alla predizione (una
 *    memoria di lavoro sta dentro; un magazzino no);
 *  - chiavi oltre 255 byte: scartate in predizione (le chiavi di
 *    una memoria di lavoro sono corte; il limite e' del parcheggio);
 *  - il journal si legge dalla fine, ultimo file, fino a 16 MB:
 *    una sessione piu' lunga di cosi' predice sulla coda recente —
 *    che e' esattamente la parte che serve [P1];
 *  - dirent.h: l'unica concessione fuori dalla stdlib C11 (per
 *    elencare il journal); c'e' su glibc e su MinGW.
 *  - il costo di scoperta [P2] e' STIMATO con una formula, non
 *    serializzato dal server: la formula vive qui, una fonte sola.
 */
#ifndef PREFETCH_H
#define PREFETCH_H

#include <stddef.h>
#include <stdint.h>

#include "motore.h"

/* la geometria della speculazione: numeri, non gusti */
#define PREFETCH_FINESTRA_PAROLE  5    /* token per finestra [P1]      */
#define PREFETCH_FINESTRE_MAX    64    /* cap: le ULTIME 64 finestre  */
#define PREFETCH_SOGLIA       0.12     /* sotto: rumore, non "forse"  */
#define PREFETCH_PREDIZIONI_MAX   4    /* handle per giro [P5]         */
#define PREFETCH_TRACCIA_MAX   8192    /* byte di traccia considerati   */
#define PREFETCH_TTL_RICHIESTE  32     /* vita in richieste [P6]        */
#define PREFETCH_PARCHEGGIO_MAX 32     /* slot del parcheggio           */
#define PREFETCH_CHIAVE_MAX    256     /* chiave copiata, limite [P2]   */
#define PREFETCH_CHIAVI_MAX  65536     /* tetto del scan delle chiavi   */
#define PREFETCH_GEN_MAX       128     /* il turn_id come generazione    */
#define PREFETCH_IDF_MINIMO      8     /* sotto: nudo, l'idf non vive   */
#define PREFETCH_SOGLIA_MIN  0.08      /* bound della correzione [P11]  */
#define PREFETCH_SOGLIA_MAX  0.35      /* bound della correzione [P11]  */
#define PREFETCH_SOGLIA_PASSO 0.02     /* il passo della correzione     */
#define PREFETCH_WARMUP          8     /* consumazioni prima di correggere */
#define PREFETCH_DWELL           8     /* consumazioni tra correzioni   */

/* una predizione: chiave COPIATA + il suo prezzo e il suo risparmio
 * [P2]. costo_scoperta = byte stimati della risposta che l'agente
 * avrebbe dovuto leggere per trovare questa chiave da solo. */
typedef struct {
    char     chiave[PREFETCH_CHIAVE_MAX];
    size_t   chiave_len;
    double   confidenza;      /* il "forse" dichiarato [P5]           */
    uint64_t costo_scoperta; /* il risparmio potenziale, alla nascita*/
    int      associata;      /* 1 = portata dal grafo [P13], non dal nome */
} prefetch_predizione_t;

/* ------------------------------------------------------------- produttore */

/* L'ELENCO DELLE CHIAVI, UNA PASSATA. Firma del guscio sotto: il
 * produttore ha bisogno dell'elenco (chiave, valore_len) e prima lo
 * chiedeva in due passeggiate d'arena — la prima per contare, la
 * seconda per copiare gli stessi byte. Qui il conto e la copia stanno
 * nella stessa passeggiata, e il buffer e' una RISERVA DI SESSIONE che
 * cresce a potenze di due e resta viva: una realloc per crescita, non
 * una malloc per chiamata.
 *
 * Contratto: torna il numero di chiavi copiate (<= tetto) e mette in
 * *chiavi la riserva, o NULL se non c'e' motore o non c'e' memoria.
 * Le chiavi puntate sono DENTRO l'arena: la riserva e' valida fino
 * alla PROSSIMA chiamata di questa funzione (chi la tiene da parte e
 * poi predice, la riconsideri: la similarita' non la tocca, ma un
 * secondo elenco la sovrascrive). Nessun puntatore dentro la riserva
 * sopravvive, quindi non e' un derivato da ricostruire: e' comodo. */
size_t prefetch_elenco_chiavi(motore_t *m, size_t tetto,
                              motore_risposta_t **chiavi);

/* MISURA, per il gate: i passi d'arena dell'ULTIMA chiamata di
 * prefetch_elenco_chiavi. A regime vale n_chiavi (una passata); vale
 * il doppio solo la prima volta che la riserva deve crescere. */
size_t prefetch_elenco_passi(void);

/* la riserva si libera a fine processo (o quando un banco vuol
 * ripartire da zero): il prodotto la lascia morire con se stesso. */
void prefetch_riserva_libera(void);

/* predice dal motore sulla traccia: riempie pred[] (max max_pred) e
 * torna quante. 0 = silenzio onesto [P5]. La traccia va dal vecchio
 * al nuovo: la coda e' il pensiero piu' vivo [P1]. La confidenza e'
 * la similarita' della migliore finestra, NON la certezza: e' il
 * "forse" del filtro, come il bloom. */
size_t prefetch_predici(motore_t *m, const char *traccia, size_t tlen,
                        prefetch_predizione_t pred[], size_t max_pred);

/* il CUORE disaccoppiato dal motore [P10]: l'elenco (chiave,
 * valore_len) viene da dove il chiamante lo ha (il custode via filo
 * per l'hook cliente della lavagna). La fonte di verita' della
 * similarita' E' questa funzione: la predizione non si duplica mai. */
size_t prefetch_predici_da_chiavi(const motore_risposta_t chiavi[],
                                  size_t n_chiavi,
                                  const char *traccia, size_t tlen,
                                  prefetch_predizione_t pred[],
                                  size_t max_pred);

/* la STESSA predizione con la SOGLIA del chiamante [P11]: il produttore
 * cliente passa quella che il custode gli ha detto via filo; il
 * produttore snapshot resta al default. La soglia fuori dai bound
 * [MIN..MAX] e' un bug del chiamante: il core la aggancia ai bound. */
size_t prefetch_predici_da_chiavi_soglia(const motore_risposta_t chiavi[],
                                         size_t n_chiavi,
                                         const char *traccia, size_t tlen,
                                         prefetch_predizione_t pred[],
                                         size_t max_pred,
                                         double soglia);

/* il produttore CLIENTE della lavagna [P10]: l'elenco si cammina a
 * pagine dell'intervallo del filo (il cursore avanza, la lavagna e'
 * intera, non la prima pagina) e il cuore predice sopra TUTTE le
 * chiavi vive. Il db serve solo a trovare la porta del custode. */
size_t prefetch_cliente_predici(const char *db, const char *traccia,
                                size_t tlen,
                                prefetch_predizione_t pred[],
                                size_t max_pred);

/* la STESSA predizione col Jaccard NUDO (senza i pesi del corpus
 * [P1]): l'ingresso della MISURA — quanto l'idf compra si dichiara
 * col nudo accanto, non a voce. Non e' un secondo motore: e' il
 * cuore stesso col flag della pesatura girato. */
size_t prefetch_predici_nudo(const motore_risposta_t chiavi[],
                             size_t n_chiavi,
                             const char *traccia, size_t tlen,
                             prefetch_predizione_t pred[],
                             size_t max_pred);

/* ------------------------------------------------- [P1] esteso, [P12] */

/* [P1] IL SEGNALE HA QUATTRO COMPONENTI, non una (4-12). Il Jaccard dei
 * bigrammi non bastava: i due cancelli del braccio prefill (C3/K5 di
 * didattica/preregistrazione.md) hanno misurato iniezione su 5 turni
 * estranei su 20, a confidenze (0,128..0,158) indistinguibili dai colpi
 * veri (0,155). Un modello lineare addestrato sui 40 casi del banco ha
 * dato i pesi, e il dominante non c'era: la COPERTURA DELLE PAROLE della
 * chiave pesa 3,26 contro 1,28 dell'idf-Jaccard e 0,45 del nudo. Qui i
 * pesi sono normalizzati al Jaccard (3,26 / 1,73 = 1,9). Il mestiere e'
 * quello di [P1]: aggiungere un segnale, non un secondo motore. */
#define PREFETCH_PESO_JACCARD    1.0
#define PREFETCH_PESO_COPERTURA  1.9   /* la feature che mancava [P1]     */
#define PREFETCH_PESO_SERVIZIO   0.5   /* il servizio nominato per intero */

/* [P12] LA DECISIONE E' RELATIVA AL TURNO, nel regime PREFILL.
 * Una soglia assoluta non puo' distinguere "0,13 perche' il turno parla
 * di questo" da "0,13 perche' condivide grammi": le due distribuzioni si
 * sovrappongono (rumore 0,158 sopra un colpo vero a 0,155). Reso
 * relativo — la probabilita' si spartisce fra le chiavi DEL TURNO
 * (temperatura dichiarata) e il turno deve STACCARE la prima dalle altre
 * (margine) — gli stessi numeri diventano: compiti 0,92, estranei 0,13.
 * Il parcheggio [P5] puo' permettersi l'assoluto (una handle parcheggiata
 * costa poco); il prefill scrive NEL CONTESTO, e li' l'errore si paga.
 * Percio' due porte, un cuore solo. */
#define PREFETCH_TEMPERATURA     0.33  /* la scala della probabilita'       */
#define PREFETCH_MARGINE_MIN     0.40  /* quanto la prima stacca la seconda */
#define PREFETCH_SOGLIA_PREFILL  0.25  /* quota del turno per entrare       */

/* IL LESSICO E' DEL CHIAMANTE (18-12). Il ponte dei tipi nasce DEDOTTO dalla
 * forma delle parole (renew -> renewal, mail -> email, vedi prefetch.c), e la
 * casa di una chiave (il primo segmento) e' dedotta dalla forma anche lei.
 * Quello che NON si deduce e' la TRADUZIONE: che "abbonamento" sia "renewal"
 * e' una decisione di chi conosce la propria memoria, non una proprieta' del
 * dato. Per 13 giorni quella decisione e' stata una tabella dentro il motore
 * (tre famiglie scritte a mano, esattamente quelle del banco: il cablaggio
 * sulla fixture). Ora vive qui: il chiamante la dichiara, e senza dichiararla
 * il ponte resta quello dedotto. Misurato sulla fixture dei venti casi del
 * demo: dedotto 14/20, col lessico del banco 20/20 — la differenza e' la
 * traduzione, e adesso si conta invece di essere invisibile.
 *
 * Un lessico non e' un puntatore globale: lo apre chi lo usa, e lo passa alle
 * porte qui sotto (NULL = ponte dedotto soltanto). */
typedef struct prefetch_lessico prefetch_lessico_t;

/* `coppie_max` e' il tetto dichiarato: oltre, aggiungi risponde -1.
 * NULL = memoria esaurita (il chiamante decide se piangere o vivere). */
prefetch_lessico_t *prefetch_lessico_apri(size_t coppie_max);
void prefetch_lessico_chiudi(prefetch_lessico_t *l);

/* `tipo` e' la parola scritta nella CHIAVE, `variante` una grafia che la
 * traccia puo' usare al suo posto (la desinenza fino a tre lettere e'
 * ammessa: "rinnov" copre rinnovo/rinnova/rinnovano). L'ordine non conta:
 * le coppie si provano tutte. 0 = registrata, -1 = piena o argomento vuoto. */
int prefetch_lessico_aggiungi(prefetch_lessico_t *l, const char *tipo,
                              const char *variante);
size_t prefetch_lessico_coppie(const prefetch_lessico_t *l);

/* lo stesso lessico letto da un file: una coppia per riga, "tipo variante"
 * separate da spazio o tabulazione, '#' commenta, righe vuote ignorate.
 * NULL = file illeggibile o nessuna coppia valida (e lo dice su stderr: un
 * lessico che non si carica non deve sembrare un lessico vuoto). */
prefetch_lessico_t *prefetch_lessico_da_file(const char *percorso);

/* la predizione col segnale relativo [P12]: e' la porta del braccio
 * prefill (e domani dell'hook, quando il pacco entra nel contesto).
 * Stesso cuore, flag girato: non e' un secondo motore [P10]. */
size_t prefetch_predici_relativo_da_chiavi(const motore_risposta_t chiavi[],
                                           size_t n_chiavi,
                                           const prefetch_lessico_t *lessico,
                                           const char *traccia, size_t tlen,
                                           prefetch_predizione_t pred[],
                                           size_t max_pred);

size_t prefetch_predici_relativo(motore_t *m,
                                 const prefetch_lessico_t *lessico,
                                 const char *traccia, size_t tlen,
                                 prefetch_predizione_t pred[],
                                 size_t max_pred);

/* il contratto su filo [P3]: JSON atomico, una generazione = un
 * turn_id. handle_byte = la spesa di contesto che l'hook sta per
 * iniettare [P8]. 0 = scritto, -1 = errore (l'hook tace e vive). */
int prefetch_scrivi_staging(const char *percorso, const char *gen,
                            const prefetch_predizione_t pred[],
                            size_t n, uint64_t handle_byte);

/* la traccia dal journal della sessione: cammina l'ULTIMO file
 * .jsonl dalla fine, raccoglie il ragionamento e il testo recenti
 * dell'assistente (dedup per testo identico), fino a cap byte.
 * torna i byte scritti (0 = journal muto: restera' solo il prompt). */
size_t prefetch_traccia_da_journal(const char *dir_sessione,
                                   char *traccia, size_t cap);

/* il percorso dello staging, derivato dal db: UNA regola sola */
void prefetch_percorso_staging(const char *db, char *out, size_t cap);

/* ------------------------------------------------------------- consumatore */

typedef struct prefetch_parcheggio prefetch_parcheggio_t;

prefetch_parcheggio_t *prefetch_parcheggio_apri(size_t capacita,
                                                uint32_t ttl);
void   prefetch_parcheggio_chiudi(prefetch_parcheggio_t *p);

/* consuma il file se la generazione e' nuova [P3]: spazza i morti
 * in batch [P6], parcheggia, conta la spesa [P8]. giro e' l'orologio
 * del CHIAMANTE (il contatore richieste del server). torna le voci
 * parcheggiate in QUESTA consumazione (0 = niente di nuovo). */
size_t prefetch_consuma(prefetch_parcheggio_t *p, const char *percorso,
                        uint64_t giro);

/* il colpo [P7]: 1 se la chiave e' parcheggiata e viva (e il colpo
 * viene contato una volta sola), 0 altrimenti. Non spazza mai. */
int    prefetch_tocca(prefetch_parcheggio_t *p, const char *chiave,
                      size_t klen, uint64_t giro);

/* la MISURA [P8]: tutti i numeri del capitolo, niente prosa. I due
 * contatori del colpo [P7]: hit_libere (arrivato da solo, risparmio
 * pieno) e hit_indotte (l'handle era nella generazione corrente:
 * domanda generata dall'hook); il totale resta la somma, e
 * risparmio_libero accanto a risparmio e' la firma del bilancio [P8]. */
void prefetch_stat(const prefetch_parcheggio_t *p, uint64_t giro,
                   uint64_t *parcheggiate, uint64_t *vive,
                   uint64_t *hit, uint64_t *morte,
                   uint64_t *spesa_handle, uint64_t *risparmio,
                   uint64_t *hit_libere, uint64_t *hit_indotte,
                   uint64_t *risparmio_libero);

/* la soglia corrente del consumatore [P11]: la correzione e' avvenuta
 * o no, il numero e' quello col cui il custode sta giudicando la
 * speculazione. Null torna il default. */
double prefetch_soglia_corrente(const prefetch_parcheggio_t *p);

/* ----------------------------------------------------- [P13] L'ASSOCIAZIONE
 *
 * IL SEGNALE SI APPRENDE DALL'USO, NON DA UN MODELLO. Fino a [P12] il
 * segnale e' la SOMIGLIANZA fra la traccia e la chiave: due cose che si
 * somigliano si trovano, e chi non si somiglia non si trova mai — anche
 * se l'utente quelle due cose le ha sempre usate insieme. Qui il secondo
 * segnale: una volta che due chiavi sono state toccate nello STESSO
 * turno, il turno dopo l'una accende l'altra.
 *
 * PERCHE' NON GLI EMBEDDING. Un embedding vuole un modello, un modello
 * vuole una dipendenza, e la promessa del repo e' zero dipendenze: qui
 * l'associazione e' un contatore. Non e' una scorciatoia filosofica, e'
 * una scelta misurata: la baseline con embedding vive nel BANCO (fuori
 * dal prodotto) proprio per sapere quanto si perde — e quel numero si
 * pubblica, non si nasconde.
 *
 * COME FUNZIONA, in tre righe:
 *  - IMPARARE: le chiavi toccate in un turno (get, open, remember) sono
 *    legate a due a due, in entrambe le direzioni, con un contatore che
 *    satura;
 *  - DIMENTICARE: il contatore vale per meta' ogni `EMIVITA` tick di
 *    eta' (shift intero, deterministico: niente tempo da muro, e' il
 *    tick del chiamante [I8]);
 *  - ACCENDERE: nel turno dopo, i vicini di un seme ricevono una quota
 *    del suo punteggio, proporzionale al peso efficace. Un salto solo:
 *    due sarebbe un motore nuovo, non un segnale in piu' [P1].
 *
 * DUE COSE CHE NON FA, dichiarate in testa:
 *  - non allarga il rumore: l'attivazione entra PRIMA del margine [P12],
 *    quindi vale il guardiano di sempre — se il turno non stacca la prima
 *    chiave, il pacco resta vuoto anche se il grafo e' pieno. C3 (zero
 *    byte sui turni estranei) e' la ragione per cui il boost non ha una
 *    soglia propria: due soglie sarebbero due bug;
 *  - non inventa chiavi: un vicino che non e' nel db in questo momento
 *    non entra nel pacco. Il grafo non e' una seconda verita' [I1], e'
 *    una memoria di chi-ha-servito-con-chi.
 *
 * IL COSTO E I SUOI TETTI: il grafo vive in RAM, si riapprende, e tiene
 * `PREFETCH_ASSOC_NODI` nodi con `PREFETCH_ASSOC_GRADO` vicini l'uno —
 * circa 900 KB nel caso peggiore, dichiarati qui e non scoperti in
 * produzione. Le chiavi piu' lunghe di `PREFETCH_ASSOC_CHIAVE` non si
 * associano (si troncherebbero in silenzio: meglio non imparare che
 * imparare male). Quando i nodi sono finiti, il nuovo arrivato prende il
 * posto del nodo PIU' FREDDO, e il freddo si misura con la stessa
 * funzione che decide l'attivazione.  */
#define PREFETCH_ASSOC_GRADO      4   /* vicini tenuti per chiave           */
#define PREFETCH_ASSOC_NODI    1024   /* nodi in RAM (oltre: il piu' freddo)*/
#define PREFETCH_ASSOC_CHIAVE    64   /* byte della chiave copiata          */
#define PREFETCH_ASSOC_TURNO_MAX  8   /* chiavi di un turno che si legano   */
#define PREFETCH_ASSOC_PESO_MAX 0xFFFFu
/* QUANTO VALE UN LEGAME PIENO. Il contatore grezzo non e' un peso: un
 * legame visto una volta sola vale 1/8, otto volte vale 1 (e oltre non
 * serve a niente: chi si e' visto otto volte e' "insieme", non "di piu'"
 * — la differenza fra 8 e 200 non e' una differenza di significato). */
#define PREFETCH_ASSOC_PESO_PIENO  8u
#define PREFETCH_ASSOC_EMIVITA  512u  /* tick perche' il peso dimezzi       */
#ifndef PREFETCH_PESO_ASSOC
#define PREFETCH_PESO_ASSOC     1.2   /* quanto pesa l'attivazione          */
#endif

typedef struct {
    char     chiave[PREFETCH_ASSOC_CHIAVE];
    uint16_t peso;                /* il contatore grezzo, saturante      */
    uint32_t ultimo;              /* il tick dell'ultimo rinforzo [I8]   */
} prefetch_vicino_t;

typedef struct prefetch_assoc prefetch_assoc_t;

/* il grafo vuoto. NULL = memoria. */
prefetch_assoc_t *prefetch_assoc_apri(void);
void prefetch_assoc_chiudi(prefetch_assoc_t *a);

/* [P13] il turno appena passato: le chiavi che sono state toccate. Lega
 * a due a due (entrambe le direzioni), rinforza, e torna quanti legami
 * ha scritto. 0 o 1 chiavi: nessun legame, e non e' un errore. */
size_t prefetch_assoc_impara(prefetch_assoc_t *a,
                             const char *const chiavi[], size_t n,
                             uint32_t adesso);

/* i vicini accesi di UNA chiave, col peso GIA' decaduto all'eta':
 * il chiamante non ricalcola niente (una derivazione sola). Torna
 * quanti ne ha scritti, al massimo `max`; un peso decaduto a zero non
 * esce. */
size_t prefetch_assoc_vicini(const prefetch_assoc_t *a,
                             const char *chiave, size_t klen,
                             uint32_t adesso,
                             prefetch_vicino_t out[], size_t max);

/* quanti nodi ha imparato (il grafo che si guarda) */
size_t prefetch_assoc_nodi(const prefetch_assoc_t *a);

/* la porta ASSOCIATIVA del prefill: stesso cuore, stesso margine [P12],
 * con l'attivazione di [P13] sommata prima della decisione. Senza `a`
 * (NULL) e' esattamente prefetch_predici_relativo. */
size_t prefetch_predici_associativo(motore_t *m, const prefetch_assoc_t *a,
                                    const prefetch_lessico_t *lessico,
                                    uint32_t adesso,
                                    const char *traccia, size_t tlen,
                                    prefetch_predizione_t pred[],
                                    size_t max_pred);

#endif /* PREFETCH_H */
