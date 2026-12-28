/*
 * motore.h — il motore unico del progetto: dieci file, un sistema.
 *
 * Il contratto completo (invarianti [I1]..[I10], obituario dei port
 * esclusi, decisioni) vive nell'header di motore.c: questa e' solo
 * la_interfaccia, cioe' le promesse che il resto del mondo puo'
 * pretendere. Handle OPACO: chi chiama non vede l'arena, le voci, le
 * firme, l'anello o il recinto — e per questo il motore puo' cambiare
 * geometria interna (vedi la compattazione che ha reso l'arena
 * ordinata) senza che il chiamante se ne accorga.
 *
 * LA PROMESSA CENTRALE (in stile "risposta viva"):
 *   motore_get     -> il valore corrente o NULL (mai bugie)
 *   motore_presente-> 1 "probabilmente" (bloom) / 0 "certamente no"
 *   motore_chiedi  -> la chiave E il valore, con la confidenza dichiarata
 *   motore_intervallo-> tutte le chiavi vive in [da, a] in ordine,
 *                      il lavoro che nessun indice a hash sa fare
 *
 * L'OROLOGIO E' DEL CHIAMANTE [I8]: niente orologio da muro dentro il
 * motore, mai. avanza() muove il tempo (e le scadenze), apri_da() lo
 * fissa alla nascita del ricaricato. Semantica TTL inclusiva: la entry
 * nata a t con ttl T e' morta quando adesso >= t + T.
 *
 * DAL FORMATO V2 IL TEMPO VA A DISCO CON I DATI [I13]: uno snapshot
 * porta il tick a cui e' stato scritto, e riaprendo il motore non si
 * torna indietro. Il chiamante chiede un tick, il file ne dichiara uno:
 * il motore parte dal PIU' AVANZATO dei due, e `motore_tick_salvato()`
 * dice qual era quello del file (0 = formato v1, che il clock non ce
 * l'ha). E' una regola di monotonia, non un orologio: i due numeri sono
 * tutti e due del chiamante. Senza, una voce nata al tick 500 e riaperta
 * a tick 1 sembrerebbe nata nel futuro e `adesso - nato` andrebbe in
 * wrap: le vive morirebbero al caricamento. I file PDB1 restano
 * leggibili — si aprono come prima, col clock che riparte dal chiamante
 * e la decadenza dichiarata che ne segue.
 */
#ifndef MOTORE_H
#define MOTORE_H

#include <stddef.h>
#include <stdint.h>

enum {
    MOTORE_OK          =  0,
    MOTORE_ERR_MEMORIA = -1,
    MOTORE_ERR_PIENO   = -2,   /* arena al tetto di sicurezza        */
    MOTORE_ERR_MANCA   = -3,   /* chiave assente alla delete         */
    MOTORE_ERR_IO      = -4,
    MOTORE_ERR_FORMATO = -5,
    MOTORE_ERR_TTL     = -6,   /* ttl oltre la finestra dell'anello  */
    MOTORE_ERR_ESISTE  = -7,   /* la destinazione dell'unpack c'e' gia' */
    MOTORE_ERR_TERMINI = -8    /* domanda oltre MOTORE_TERMINI_MAX parole */
};

/* la versione del motore: la stessa di VERSION, e la CI lo controlla
 * (il manifesto dell'archivio [PA1] la porta con se', e un numero
 * scritto a mano senza gate e' un derivato che prima o poi mente) */
#define MOTORE_VERSIONE "0.4.2"

/* i bytes puntati vivono nell'arena del motore: validi fino alla
 * prossima put/compattazione (le realloc della verita' girano) */
typedef struct {
    const uint8_t *chiave;
    uint32_t       chiave_len;
    const uint8_t *valore;
    uint32_t       valore_len;
    double         confidenza;   /* 1.0 esatta, altrimenti Jaccard   */
} motore_risposta_t;

typedef struct motore motore_t;

motore_t *motore_apri(void);
void      motore_chiudi(motore_t *m);

int             motore_put(motore_t *m, const char *chiave, size_t klen,
                          const char *valore, size_t vlen, uint32_t ttl);
const uint8_t  *motore_get(motore_t *m, const char *chiave, size_t klen,
                           uint32_t *valore_len);

/* [L10] LO SGUARDO SENZA TRACCIA: come motore_get, ma un controllo
 * interno non e' un uso. Non tocca il calore [I14] (tocchi e ultimo
 * tocco decidono evizione [I14] e promozione [I15]), non alza il
 * contatore delle sonde risparmiate [I9], e una voce scaduta torna NULL
 * senza sepoltura (muore): chi guarda non cambia la stanza. Il
 * puntatore resta nell'arena, valido come quello di motore_get. Serve
 * al controllo ottimistico della concorrenza del layer MCP [L10]. */
const uint8_t  *motore_guarda(motore_t *m, const char *chiave, size_t klen,
                              uint32_t *valore_len);

int             motore_del(motore_t *m, const char *chiave, size_t klen);

/* il verdetto sulla morte di UNA chiave viva, senza leggerne il valore
 * (il prossimo verbo composito "tutto_di" dovra' dichiararla). Per una
 * chiave VIVA scrive in tick_morte il tick ASSOLUTO di morte, nato+ttl
 * secondo la semantica inclusiva [I8]. Una fonte di verita' sola [I1]:
 * il dato vive nell'entry dell'arena (nato e ttl), non si duplica —
 * l'anello tiene solo la prenotazione, che qui non si tocca. Con ttl 0
 * scrive 0 = "per sempre": il server parte a tick 1, quindi lo 0 non
 * e' un tick raggiungibile e non puo' fingere una morte vera. Chiave
 * assente o gia' scaduta: MOTORE_ERR_MANCA, e tick_morte resta
 * intatto. Come ogni lettura, paga un controllo solo sul guasto e,
 * come ogni lettore [I3], porta alle esequie una scaduta mai tumulata:
 * per il chiamante nulla cambia, era gia' morta per tutti gli altri. */
int motore_scadenza(motore_t *m, const char *chiave, size_t klen,
                    uint32_t *tick_morte);

/* il tempo del motore [I8]: avanza il tick ASSOLUTO (non un delta) e
 * fa scadere in batch (timing wheel: O(1) ammortizzato per scadenza) */
void     motore_avanza(motore_t *m, uint32_t adesso);
uint32_t motore_adesso(const motore_t *m);

/* 1 = probabilmente c'e' (bloom: mai falso negativo sulle vive);
 * 0 = certamente non c'e' dall'ultima ricomposizione [I9] */
int motore_presente(motore_t *m, const char *chiave, size_t klen);

/* compatta: butta la spazzatura, ORDINA l'arena per chiave (il merge
 * che impara la geometria), riallena ogni derivato */
int motore_compatta(motore_t *m);

/* snapshot compattato, formato del decimo file, oggi PDB2 [I13]: i due
 * mondi si leggono a vicenda [I10] e anche le versioni del formato si
 * leggono a vicenda (un PDB1 scritto da una 0.1.3 si apre ancora).
 * L'header e' MAGIA|versione|n_entry|tick: il tick e' l'orologio del
 * chiamante al momento del salvataggio, ed e' l'unica cosa che il
 * formato v1 non aveva. Tutto o nulla [I12]: si compone in
 * <nome>.tmp e si sostituisce con una mossa — chi legge vede o il
 * file vecchio intero o quello nuovo intero, mai meta' salva */
int       motore_salva(motore_t *m, const char *nome);
motore_t *motore_apri_da(const char *nome, uint32_t adesso,
                         size_t *scartate);

/* il tick che il file dichiarava [I13]: 0 se il file e' un PDB1 (il
 * clock non c'era) o se il motore e' nato vuoto. Dopo apri_da() vale
 * sempre <= motore_adesso(): il motore parte dal piu' avanzato fra il
 * tick chiesto e questo. */
uint32_t motore_tick_salvato(const motore_t *m);

/* ------------------------------------------- [PA] l'archivio portabile
 *
 * PACK/UNPACK: «una sorta di zip sul file binario per trasportarla
 * altrove, fatto da noi» — non uno zip: nessuna compressione byte-level
 * (zero dipendenze oltre la stdlib; il compressore scritto a mano resta
 * nell'obitorio col motivo scritto, vedi didattica/preregistrazione-pack.md).
 * La «compattazione» e' quella che il motore sa gia' fare:
 * motore_compatta (solo voci vive, arena ordinata per chiave).
 *
 * IL FORMATO .ddbp (magia DDBP) e' deterministico [PA1]: stesso
 * contenuto -> stessi byte -> stesso sha256. Nessun timestamp da muro,
 * ordine canonico di chiave, campi u32 little-endian ESPLICITI. Layout
 * (100 byte di manifesto, poi il payload):
 *
 *   0..4   magia 'D','D','B','P'
 *   4..8   versione del FORMATO (u32 LE, oggi 1)
 *   8..24  versione del MOTORE (16 byte ASCII zero-padded, MOTORE_VERSIONE)
 *   24..28 tick del pack (u32 LE)
 *   28..32 chiavi vive dichiarate (u32 LE)
 *   32..36 byte del payload (u32 LE)
 *   36..68 sha256 del payload (32 byte)
 *   68..100 sigillo: sha256 dei primi 68 byte (32 byte)
 *   100..  payload: i record PDB2 verbatim, in ordine canonico di chiave
 *
 * La catena di integrita' [PA3]: il sigillo copre il manifesto (magia,
 * versioni, tick, conteggi, sha del payload), lo sha copre il payload.
 * Un byte flippato OVUNQUE — manifesto o payload — rompe la catena e
 * loader e unpack rifiutano. I record nel payload sono il layout PDB2
 * (u32 nativi: little-endian su ogni target supportato, limite
 * ereditato da PDB2 e dichiarato).
 *
 * DICHIARAZIONI OBBLIGATORIE [PA5][PA6][PA7][PA9]: il tick VIAGGIA col
 * file come in PDB2 e all'unpack vale il massimo fra tick richiesto e
 * tick del file; il calore NON viaggia (RAM only [I14], chi riapre
 * riparte freddo); l'archivio e' un DERIVATO, mai una seconda fonte di
 * verita' (il db aperto comanda, il WAL non si tocca); privacy: un
 * archivio contiene i VALORI, credenziali comprese — va trattato come
 * il db.
 */
typedef struct {
    uint32_t tick;         /* il tick con cui e' stato fatto il pack   */
    size_t   voci;         /* chiavi vive nell'archivio                */
    size_t   byte_payload; /* byte del payload (i record)              */
    uint8_t  sha256[32];   /* il digest del payload                    */
} motore_archivio_t;

/* pack: il motore impacchetta la PROPRIA memoria aperta dal padrone e
 * scrive un file .ddbp nuovo. Compatta prima (solo vive, ordine
 * canonico: e' la compattazione del motore, non una compressione), poi
 * scrive in <nome>.tmp con il trittico [W2] (fflush + sincronizza) e
 * sostituisce con UNA mossa [I12]. Sovrascrive atomicamente un archivio
 * esistente (e' un derivato, come lo snapshot); il layer rifiuta se la
 * destinazione e' il file del db aperto [PA4]. Ritorna MOTORE_OK,
 * MOTORE_ERR_MEMORIA o MOTORE_ERR_IO; in *out (se non NULL) i numeri
 * del manifesto. */
int motore_pack(motore_t *m, const char *nome, motore_archivio_t *out);

/* unpack: verifica l'archivio (tutta la catena [PA3]) e crea un file
 * db NUOVO in PDB2 nativo alla destinazione — l'archivio e' trasporto,
 * il db spacchettato e' un cittadino di prima classe. RIFIUTA [PA4]:
 * destinazione esistente (MOTORE_ERR_ESISTE, e il file esistente non
 * viene toccato di un byte), archivio illeggibile o manomesso
 * (MOTORE_ERR_FORMATO). Scrive solo i record validi al tick efficace
 * (stesso filtro del loader) con tick = max(adesso, tick del file)
 * [PA5]; in *scartate (se non NULL) quante voci sono cadute. atomicita':
 * <dest>.tmp + trittico + una mossa, con ri-controllo che la
 * destinazione non esista. Il lucchetto della destinazione lo trattiene
 * il LAYER (custode), non il motore: qui il motore non sa di lock. */
int motore_unpack(const char *archivio, const char *destinazione,
                  uint32_t adesso, size_t *scartate, motore_archivio_t *out);

/* il loader legge SIA PDB1/PDB2 SIA il nuovo archivio DDBP [PA8]: il
 * formato su disco e' un contratto, e si cambia solo leggendo entrambe
 * le versioni. Un DDBP si apre come un db qualunque (tick dal
 * manifesto, calore freddo [PA6]); salvarci sopra scrive PDB2, come
 * ogni save. */

/* --------------------------------------------------- [I14] calore e tetto
 *
 * IL MURO DELL'ARENA E' UNA POLITICA, NON UN ERRORE. Ogni voce porta un
 * calore (tocchi in lettura/scrittura, tick dell'ultimo tocco) che vive
 * nella tabella derivata e NON su disco (la compattazione lo conserva,
 * gate [O2]): un riavvio riparte freddo, e la
 * scelta ricade sull'eta' (`nato`, che il disco ce l'ha) — dichiarato,
 * non nascosto. Quando una put non trova spazio, il motore prima
 * compatta la spazzatura, poi sacrifica le voci EFFIMERE (ttl > 0) piu'
 * fredde, e solo se non ce ne sono torna MOTORE_ERR_PIENO. Le immortali
 * (ttl 0) non si toccano mai in silenzio: sono il registro durevole — e
 * come ci si arriva, senza decidere a mano, lo dice [I15] qui sotto. */
int      motore_tetto(motore_t *m, size_t byte);   /* < CAPACITA_MIN: rifiutato */
uint64_t motore_evitte(const motore_t *m);         /* quante ne ha sacrificate  */

/* il calore di una chiave viva: 1 = c'e' (e scrive tocchi/ultimo, se non
 * NULL), 0 = assente o morta. Una fonte sola: si legge dove vive. */
uint32_t motore_calore(motore_t *m, const char *chiave, size_t klen,
                       uint32_t *tocchi, uint32_t *ultimo);

/* ------------------------------------------------- [I15] la promozione
 *
 * IL TESTIMONE PASSA AL REGISTRO DUREVOLE. Il calore [I14] dice chi e'
 * servito; la promozione e' la regola PURA che lo trasforma in
 * appartenenza: una voce EFFIMERA (ttl > 0) che ha almeno `soglia`
 * tocchi e l'ultimo tocco entro `finestra` tick diventa IMMORTALE
 * (ttl := 0), cioe' entra nel registro durevole e da quel momento
 * l'evizione [I14] non la tocca piu'.
 *
 * PERCHE' NON E' UN TIMER. L'orologio e' del chiamante [I8]: qui non si
 * guarda mai il tempo da muro, e la finestra e' contata in TICK che il
 * chiamante ha fatto avanzare. Chi non chiama `motore_avanza` non vede
 * scadere nulla (dichiarato) e, per la stessa ragione, non vede
 * promuovere nulla: la promozione e' una decisione del chiamante, non
 * un processo che gira per conto suo.
 *
 * COSA NON FA, dichiarato in testa:
 *  - non promuove i morti (la voce morta non ha registro: e' spazzatura);
 *  - non tocca i byte: scrive SOLO il campo `ttl` dell'entry. Nessun
 *    byte si sposta, nessun indice si ricostruisce, il bloom resta
 *    quello che era (la chiave non e' cambiata);
 *  - non retrocede nulla: una promozione non si annulla. Tornare
 *    indietro e' una `delete` + `put`, e quella e' una decisione di chi
 *    chiama, non una politica del motore;
 *  - non inventa calore dopo un riavvio: il calore vive nella tabella
 *    derivata e non su disco [I14], quindi dopo `motore_apri_da` la
 *    regola riparte da zero e le promozioni si ri-guadagnano. La voce
 *    promossa, invece, resta durevole: il `ttl` 0 va su disco come
 *    qualunque altra immortale, e il FORMATO NON CAMBIA (una promossa e'
 *    una PDB2 con ttl 0, che il formato porta da sempre).
 *  - e' IDEMPOTENTE: la seconda chiamata di fila promuove zero, perche'
 *    le promosse hanno gia' ttl 0.
 *
 * Ritorna quante voci ha promosso in questa chiamata; `motore_promosse`
 * e' il totale da quando il motore e' vivo. Guasto irrisanabile dei
 * derivati: zero promozioni e nessun conteggio inventato.
 */
size_t   motore_promuovi(motore_t *m, uint32_t soglia, uint32_t finestra);
uint64_t motore_promosse(const motore_t *m);

/* L'INDICE, DICHIARATO: quanti bucket ha oggi ogni banco e quanti byte
 * occupano i 32 banchi. Serve a due cose che sono la stessa: una metrica che
 * non mostra l'allocazione piu' grossa e' una metrica che nasconde, e un gate
 * che non puo' leggere la memoria non puo' difendere il conto. */
unsigned motore_banchi_bn(const motore_t *m);
uint64_t motore_banchi_byte(const motore_t *m);

/* la domanda probabile: esatta -> 1 risposta a confidenza 1.0;
 * miss -> top-k semantico, ognuno col SUO valore [I6] */
size_t motore_chiedi(motore_t *m, const char *query, size_t qlen,
                     size_t k, motore_risposta_t risposte[],
                     size_t *n_candidati);

/* [I17] LA RICERCA NEL TESTO: le k note vive le cui parole (nome + testo)
 * rispondono meglio alla domanda, con BM25. Parole INTERE, maiuscole e
 * maiuscole accentate piegate; niente refusi, radici o sinonimi.
 * La confidenza e' il punteggio diviso il massimo possibile per quella
 * domanda: sta in (0, 1), e una parola che non c'e' in nessuna nota la
 * abbassa. `attacco` e' il byte del testo dove comincia la prima comparsa
 * della parola piu' rara trovata (0 se sta solo nel nome).
 * `out` ha posto per k risposte; *n quante sono, *totali quante note hanno
 * almeno una parola in comune. Torna MOTORE_OK, MOTORE_ERR_TERMINI (troppe
 * parole diverse: non si taglia di nascosto) o MOTORE_ERR_MEMORIA. */
#define MOTORE_TERMINI_MAX 64
typedef struct {
    motore_risposta_t nota;
    uint32_t          attacco;
} motore_testo_t;
int motore_cerca_testo(motore_t *m, const char *query, size_t qlen, size_t k,
                       motore_testo_t out[], size_t *n, size_t *totali);

/* tutte le vive in [da, a]: parte ordinata in ordine di chiave, poi
 * le giovani in ordine di nascita; riempie risposte fino a k_max e
 * ritorna il numero TOTALE di corrispondenze (conta anche oltre il
 * cap). *passi_seek (se non NULL) riceve la spesa del recinto [I7] */
size_t motore_intervallo(motore_t *m, const char *da, size_t da_len,
                         const char *a, size_t a_len, size_t k_max,
                         motore_risposta_t risposte[], size_t *totali,
                         uint32_t *passi_seek);

/* l'invariante [I7] resa API: conta le vive camminando l'arena e le
 * confronta col contatore interno. Divergenza = contratto rotto.
 * Guarisce il motore prima (un contatore stantio sara' bugia): su
 * guasto irrisanabile torna (size_t)-1 su TUTTE le uscite. */
size_t motore_audit(motore_t *m, size_t *dichiarate);

/* [I13] LA CARTA D'IDENTITA' DI UNA CHIAVE: come vive, dentro l'arena.
 *
 * L'analogo del `OBJECT ENCODING` di Redis, per un motore che non ha
 * encoding ma ha un RECORD: dice dove sta il record (regione ordinata o
 * giovane [I7]), quanti byte pesa davvero (header + chiave + valore),
 * quanto pesa il suo derivato semantico, se il bloom lo dichiara e
 * quanto dell'arena viva e' suo.
 *
 * LA DIAGNOSI E' LA RISPOSTA: anche una chiave assente o scaduta-ma-non-
 * ancora-sepolta [I3] merita una carta, perche' il guasto che si cerca e'
 * proprio quello. Percio' MOTORE_OK significa "ho guardato", non "c'e'":
 * lo stato sta nel campo `stato`. L'unico errore vero e' un derivato
 * stantio che non si ripara (allora la carta non e' affidabile).
 *
 * READ-ONLY [I8]: non scrive, non muove l'orologio, non butta spazzatura
 * — un'occhiata non cambia la stanza. */
enum { MOTORE_CARTA_ASSENTE = 0, MOTORE_CARTA_VIVA = 1,
       MOTORE_CARTA_SCADUTA = 2 };

typedef struct {
    int      stato;        /* ASSENTE | VIVA | SCADUTA (non sepolta)  */
    int      ordinata;     /* 1 = record nella regione ordinata [I7]  */
    int      firma;        /* 1 = porta una firma di similarita'      */
    int      bloom;        /* 1 = il bloom lo direbbe presente [I9]   */
    uint32_t nato;         /* tick di nascita                         */
    uint32_t ttl;          /* 0 = per sempre                          */
    uint32_t scadenza;     /* tick assoluto di morte; 0 = per sempre  */
    uint32_t chiave_len;   /* byte della chiave                       */
    uint32_t valore_len;   /* byte del valore                         */
    size_t   byte_record;  /* header + chiave + valore                */
    size_t   byte_firma;   /* byte del derivato semantico (0 = niente)*/
    size_t   arena_mille;  /* byte_record per mille dell'arena viva   */
} motore_carta_t;

int motore_carta(motore_t *m, const char *chiave, size_t klen,
                 motore_carta_t *out);

/* [U1] LE METRICHE: l'arena che si guarda. UNA fonte sola per il testo
 * (motore_statistiche) e per il visualizzatore (ui.c): se i due potessero
 * divergere, il numero sullo schermo sarebbe una SECONDA derivazione, e in
 * questo repo le seconde derivazioni sono bug che aspettano. Tutti i campi
 * sono letture dell'arena viva; nessuna muove l'orologio [I8] e nessuna
 * prende il lucchetto [I11]. */
typedef struct {
    size_t   usato;             /* byte vivi nell'arena                  */
    size_t   capacita;          /* byte allocati adesso                  */
    size_t   capacita_max;      /* il tetto: oltre, MOTORE_ERR_PIENO     */
    size_t   spazzatura;        /* byte morti, non ancora compattati     */
    size_t   voci;              /* voci del derivato semantico           */
    size_t   vive;              /* il contatore interno delle vive [I7]  */
    size_t   entry;             /* slot che portano una voce             */
    size_t   tomb;              /* tombstone                             */
    size_t   slot;              /* slot totali                           */
    size_t   load_factor_x10;   /* il fattore DICHIARATO (x10: 7 = 70%)  */
    size_t   ordinato_fino;     /* [I7] il confine dell'ordine           */
    size_t   recinto;           /* [I7] i passi spesi dal recinto        */
    size_t   bloom_m;           /* bit del bloom [I9]                    */
    uint64_t sonde_risparmiate; /* [I9] i negativi evitati               */
    uint64_t scadute_batch;     /* [I8] quante morti in un colpo solo    */
    uint64_t promosse;          /* [I15] quante effimere sono salite al
                                 * registro durevole                     */
    uint32_t tick;              /* l'orologio del CHIAMANTE [I8]         */
    int      guasto;            /* derivati stantii: l'arena e' integra  */
} motore_metriche_t;

/* riempie *out leggendo l'arena. Non alloca, non scrive, non butta
 * spazzatura: e' un'occhiata, e un'occhiata non cambia la stanza. */
void motore_metriche(const motore_t *m, motore_metriche_t *out);

void motore_statistiche(const motore_t *m, const char *etichetta);

#ifdef MOTORE_COLLAUDO
/* SOLO il banco (ci.yml lo accende nel collaudo ASan): inietta il
 * protocollo del danno — derivati stantii, arena integra — per provare
 * la guarigione senza aspettare un OOM vero. */
void motore_collaudo_guasto(motore_t *m);
/* gancio n.2: 1 = la PROSSIMA put cade con finto OOM, una volta sola.
 * Per provare la compensazione del layer MCP senza l'arena piena. */
extern int motore_collaudo_rifiuta_put;
#endif

#endif /* MOTORE_H */
