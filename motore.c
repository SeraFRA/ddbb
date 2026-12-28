/*
 * motore.c — il motore unico. DIECI FILE, UN SISTEMA.
 *
 * =====================================================================
 * COSA E' QUESTO FILE
 * =====================================================================
 * Il progetto e' nato come un array di valori contigui ed e' cresciuto
 * un'idea per file: indice hash, tombstone e compattazione, CRC e
 * disco, indice appreso, memoria associativa, anello di scadenze,
 * filtri di appartenenza. Dieci capitoli separati. Questo file li
 * fonde in UN motore con UNA API (motore.h) e UN contratto.
 *
 * La colonna vertebrale e' il decimo file: l'arena e' la verita',
 * tutto il resto e' DERIVATO ricostruito da una funzione sola (derivo).
 * Attorno, tre port che avevano dimostrato di meritare il posto:
 *
 *   - dal file 6 (learned): la COMPAATTAZIONE ORDINA l'arena per chiave
 *     (fisica identica, geometria nuova: e' cio' che un merge LSM fa),
 *     e il RECINTO (512 campioni = offset) serve l'intervallo: la prima
 *     query del progetto che un indice hash NON SA FARE.
 *   - dal file 8 (ring): il TIMING WHEEL: la scadenza come LUOGO, non
 *     come calcolo. Con ri-validazione sui byte: chi non e' davvero
 *     scaduto resta al suo posto e brucia al giro giusto.
 *   - dal file 9 (quotient): solo il BLOOM (double hashing post-fix):
 *     la porta del "certamente no" davanti allo slot.
 *
 * =====================================================================
 * IL CONTRATTO (estende I1..I6 del decimo file)
 * =====================================================================
 *  [I7] OGNI ENTRY VIVA E' LA CORRENTE. Ogni morte (delete, scadenza
 *       pigra, sorpasso della put, ombra del replay) marca il bit
 *       MORTA DI ENTRATA (vedi [I3] e la lezione [T9]). Conseguenza
 *       potente: motore_intervallo e' DUE PASSEGGIATE DI BYTE, senza
 *       un solo lookup — un'entry non-morta e' per legge la versione
 *       valida della sua chiave.
 *  [I8] OROLOGIO UNICO. Niente orologio da muro, MAI: il tempo e'
 *       un intero che il chiamante avanza (avanza) o fissa (apri_da).
 *       Semantica scadenza inclusiva e unica: morta quando
 *       adesso >= nato + ttl — ovunque (put, get, validatore, anello).
 *       (Il decimo usava ">" strett: la differenza e' dichiarata.)
 *  [I9] IL BLOOM NON PUO' DIRE BUGIE IN NEGATIVO. "0" = certamente
 *       non c'e' (mai un falso negativo su una chiave viva),
 *       "1" = probabilmente. Mantenuto: insert in derivo, una
 *       ricostruzione a ogni compattazione. Il prezzo e' onesto: le
 *       cancellate rispondono "1 forse" fino alla prossima
 *       compattazione — e' un filtro, non un indice.
 *  [I10] IL DISCO E' QUELLO DEL DECIMO. Stesso MAGIA PDB1, stessa
 *       versione, stesso validatore: i file scritti dal decimo e dal
 *       motore si leggono a vicenda per costruzione.
 *  [I13] IL TEMPO VA A DISCO CON I DATI. Il formato v2 (PDB2) porta
 *       nell'header il tick a cui lo snapshot e' stato scritto, e
 *       riaprendo il motore l'orologio non torna indietro: parte dal
 *       piu' avanzato fra il tick chiesto dal chiamante e quello del
 *       file. I due numeri sono tutti e due del chiamante [I8] —
 *       nessun orologio da muro entra nella decisione — ma un file
 *       che dichiara 500 aperto a 1 avrebbe le voci "nate nel futuro"
 *       e `adesso - nato` in wrap: le vive morirebbero al
 *       caricamento. E' la ragione per cui il formato esiste.
 *       FALLIMENTO: un PDB1 resta leggibile (si apre col clock del
 *       chiamante, e `motore_tick_salvato()` dice 0 = "il file non lo
 *       sapeva"), ma e' l'unico caso in cui il tempo puo' ripartire
 *       da capo, e chi lo apre se lo merita dichiarato.
 *  [I12] LO SNAPSHOT E' TUTTO O NULLA. Il salva non tocca mai il
 *       bersaglio: compone <nome>.tmp (regola sola di derivazione),
 *       lo inchiostra col trittico ridotto del [W2] (fflush +
 *       sincronizza), lo chiude, e sostituisce con UNA mossa. Chi
 *       legge il db vede o il file vecchio intero o quello nuovo
 *       intero, mai il pavimento troncato del fwrite diretto: la
 *       prima versione apriva il bersaglio in "wb" e bruciava meta'
 *       file alla volta — un lettore di mezzo (l'hook pre_agent, da
 *       [I11] il primo di una fila) vedeva un prefisso bugiardo che
 *       il validatore rimbalzava. Era il buco noto del decimo file;
 *       [I11] l'ha promosso a prerequisito. FALLIMENTO: la tmp muore
 *       con la remove, il bersaglio resta COME STAVA, l'errore e'
 *       dichiarato (MOTORE_ERR_IO): mai meta' salva. LIMITI
 *       DICHIARATI: due handle che salvano in parallelo lo stesso
 *       nome pestano la stessa tmp — errore del chiamante (uno
 *       scrittore [W6], un padrone [I11]); una tmp orfana di un
 *       crash resta li' ignorata, il prossimo salva la riscrive; SU
 *       WINDOWS la sostituzione chiede ripensamenti per un tempo
 *       contato (fino 50 x 10 ms) perche' il lettore che tiene il
 *       file senza FILE_SHARE_DELETE la blocca — e l'hook e'
 *       esattamente quel lettore; su POSIX il rename rimappa il nome
 *       e non tocca l'inode aperto: geometrie platform diverse,
 *       contratto unico.
 *
 *  [I17] LA RICERCA NEL TESTO NON HA UN INDICE. motore_cerca_testo
 *       legge le note vive in una passeggiata sola e le ordina con
 *       BM25: nessun derivato in piu', quindi niente che possa
 *       restare indietro dopo una put, una morte o una compattazione.
 *       Il prezzo e' dichiarato: tempo lineare nei byte dell'arena.
 *       Non tocca niente (calore [I14] compreso) e nessuna parola in
 *       comune vuol dire lista vuota. Il contratto intero, scritto
 *       prima del codice, e' in didattica/preregistrazione-testo.md.
 *
 * (I1 fonte unica, I2 identita' della voce, I3 morte atomica,
 *  I4 il disco vede solo l'ora viva e intatta, I5 prefisso sicuro,
 *  I6 risposte vive col valore: invariati dal decimo file, e ogni
 *  funzione qui li incassa o li paga.)
 *
 * =====================================================================
 * OBITUARIO: COSA RESTA FUORI E PERCHE' (la scelta e' la lezione)
 * =====================================================================
 *  - BACKSHIFT DELLA DELETE (file 8): il motore tiene tombstone e li
 *    dissolve alla compattazione (deriva_db). Il backshift restaura
 *    le catene di probing vivendo SENZA compattazione: il file 8 non
 *    ne aveva, il motore si'. Meno interazioni sottili, stesso serve.
 *  - QUOTIENT FILTER (file 9): e' un INDICE di appartenenza per
 *    sistemi le cui entry vivono altrove (o su disco). Il motore ha
 *    gia' l'indice esatto e la porta Bloom: nessuna query ha il
 *    problema che il QF risolve.
 *  - SPLINE LINEARE (file 6): il suo compito era indovinare lo SLOT
 *    di partenza del probing (uno spazio ricostruito); qui il modello
 *    approssima POSIZIONI VERE dell'arena ordinata, e il recinto a
 *    CHIAVE PIENA (ricerca binaria sui campioni, passeggiata dentro
 *    lo span) e' esatto per costruzione: l'interpolazione non
 *    comprerebbe correttezza (già garantita) ne' memoria.
 * =====================================================================
 */
#include <stdlib.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <math.h>

/* [I12] la sostituzione atomica: il trittico ridotto (fflush +
 * sincronizza) e la mossa unica. Il pattern e' quello di wal.c [W2]:
 * una fonte, due file */
#if defined(_WIN32)
# pragma GCC diagnostic push
# pragma GCC diagnostic ignored "-Wpedantic"
# include <windows.h>            /* MoveFileExA, Sleep */
# pragma GCC diagnostic pop
# include <io.h>                 /* _fileno, _commit */
# define sincronizza(fd)  _commit((fd))
# define fileno_di(f)     _fileno((f))
#else
# include <sys/types.h>          /* off_t: unistd.h non basta (gcc 15) */
# include <unistd.h>
# define sincronizza(fd)  fsync((fd))
# define fileno_di(f)     fileno((f))
#endif

#include "motore.h"

/* ------------------------------------------------ costanti di servizio */
#define DIM_HEADER     24u
#define SLOT_INIZIALI  ((size_t)1 << 10)
#define LOAD_FACTOR_10 7
#define CAPACITA_MIN   ((size_t)1 << 16)
#define CAPACITA_MAX   ((size_t)1 << 28)

#define OFF1_VUOTO     0u
#define SLOT_TOMBSTONE 0xFFFFFFFFu
#define VOCE_MORTA     0u
#define MORTA_BIT      0x80000000u

/* semantiche (file 7/10) */
#define N_BANKS        32
#define N_RIGHE        4
#define N_BUCKET_BN    17      /* IL TETTO: bucket per banco quando
                                * l'arena e' piena (2^17 = 131072, 512 KiB
                                * per banco, 16 MiB in tutto). Non e' piu'
                                * il valore di partenza: l'indice si
                                * dimensiona sui dati (vedi bn_per_voci). */
#define N_BUCKET_BN_MIN 10     /* il pavimento: 1024 bucket per banco,
                                * 128 KiB in tutto — il costo di una
                                * memoria di lavoro da tre chiavi. */
#define MAX_CANDIDATI  8192
#define CAMPIONE_FAME  16      /* [I14] quante voci si guardano per
                                * decidere chi sacrificare: campione,
                                * non censimento */
#define MAX_GRAMMI     66
#define TOPLIM         8

/* [I17] BM25, coi due numeri di sempre: gli stessi del concorrente nei
 * banchi (banco/lettori.py), cosi' il confronto e' fra due motori e non
 * fra due tarature */
#define BM25_K1        1.2
#define BM25_B         0.75
#define VOCI_INIZIALI  256

/* timing wheel (file 8) */
#define N_TICK          4096

/* recinto (nuovo, dal spirito del file 6) */
#define N_RECINTO       512

/* bloom (file 9) */
#define BLOOM_K         7u

/* formato del file: identico al decimo [I10], piu' il tick [I13] */
#define FORMATO_VERSIONE 1u
#define HEADER_V1  12u      /* MAGIA|versione|n_entry                  */
#define HEADER_V2  16u      /* MAGIA|versione|n_entry|tick [I13]       */
static const uint8_t MAGIA_V1[4] = { 'P', 'D', 'B', '1' };
static const uint8_t MAGIA_V2[4] = { 'P', 'D', 'B', '2' };

/* [PA] il formato archivio .ddbp: il contratto completo e' in motore.h.
 * Manifesto fisso di 100 byte (campi u32 little-endian ESPLICITI), poi
 * il payload: i record PDB2 verbatim in ordine canonico di chiave. */
#define DDBP_VERSIONE     1u
#define DDBP_HEADER       100u  /* manifesto + sigillo                  */
#define DDBP_SIGILLO_OFF  68u   /* sha256 dei primi 68 byte             */
#define DDBP_VERSIONE_MOTORE_OFF 8u   /* 16 byte ASCII zero-padded      */
#define DDBP_VERSIONE_MOTORE_DIM 16u
static const uint8_t MAGIA_DDBP[4] = { 'D', 'D', 'B', 'P' };

typedef struct {
    uint32_t fp;
    uint32_t id1;     /* SLOT_TOMBSTONE / 0 vuoto / voce id + 1 */
} slot_t;

typedef struct {
    uint32_t off1;    /* entry corrente + 1; 0 = morta [I3]        */
    uint32_t gram_off, gram_cnt;
    /* [I14] IL CALORE: tocchi (letture + scritture) e tick dell'ultimo
     * tocco. Vive qui, nella tabella derivata, e non nell'entry: e' un
     * fatto sull'USO, non sulla chiave, e il formato su disco non lo
     * porta — un riavvio riparte freddo, e la politica ricade sull'eta'
     * (`nato`, che il disco ce l'ha). Dichiarato, non nascosto. La
     * compattazione invece se lo porta dietro (vedi motore_compatta). */
    uint32_t tocchi, ultimo;
} voce_t;

typedef struct { uint32_t id, prox; } ruota_nodo_t;

struct motore {
    /* la verita' [I1] */
    uint8_t *data;
    size_t    capacita, usato, spazzatura;
    slot_t  *slot;
    size_t   n_slot, n_entry, n_tomb;
    size_t   n_fantasma;  /* slot con id1 vivo e voce morta [I3] */
    /* orologio del chiamante [I8] */
    uint32_t adesso;
    uint32_t tick_salvato;   /* [I13] il tick che il FILE dichiarava:
                              * 0 = non lo dichiarava (PDB1 o motore
                              * nato vuoto). Il motore parte sempre
                              * da >= tick_salvato, mai indietro. */
    uint64_t scadute_batch;
    /* derivato semantico (file 7/10) */
    voce_t   *voci;
    size_t    n_voci, capacita_voci;
    uint32_t *firma, *gram_arena;
    size_t    gram_usati;
    uint32_t *testa[N_BANKS], *prossimo[N_BANKS], *visto;
    /* quanti bucket per banco, OGGI: dedotto da capacita_voci e ricostruito
     * quando la capacita' raddoppia. Primo 10 (1024 bucket, 128 KiB totali),
     * tetto N_BUCKET_BN. Una tabella fissa da 2^17 costava 16 MiB anche a un
     * db con tre chiavi, cioe' il doppio di tutto il resto del motore. */
    unsigned  bucket_bn;
    uint32_t  marca;
    /* bloom [I9] */
    uint8_t *bloom_bit;
    size_t   bloom_m;
    uint64_t sonde_risparmiate;
    /* timing wheel [I8] */
    uint32_t        ruota_testa[N_TICK];
    ruota_nodo_t    *ruota_pool;
    size_t           ruota_usati, ruota_capacita;
    /* recinto + confine ordine [I7] */
    uint32_t recinto[N_RECINTO];
    size_t   n_recinto;
    size_t   ordinato_fino;    /* [0, ordinato_fino) e' in ordine    */
    /* il protocollo del danno: 0 = derivati sani; != 0 = i derivati
     * sono stantii (una compattazione e' cascata dopo lo swap) MA
     * l'arena — la verita' [I1] — e' integra. POST MORTEM (review,
     * giro del 22-11): compatta faceva free+swap PRIMA di bloom e
     * deriva_db: il loro fallimento lasciava slot/voci puntati a un
     * buffer morto, corruzione silenziosa su ogni get. Ora: chi
     * invalida marca nello stesso istante; chi risponde paga un
     * controllo solo; e il motore GUARISCE da solo, perche' ogni
     * derivato si ricostruisce dall'unica fonte. */
    /* il tetto dell'arena e chi e' stato sacrificato per farci stare
     * una chiave nuova [I14]. Il tetto e' un numero del chiamante: il
     * default e' CAPACITA_MAX, e motore_tetto() lo abbassa (il banco
     * prova il muro senza allocare 256 MB). */
    size_t   tetto;
    uint64_t evitte;
    uint64_t promosse;       /* [I15] quante effimere sono salite al
                              * registro durevole: il testimone, contato */
    size_t   cursore_fame;   /* [I14] dove riparte il campione: gira, cosi'
                              * nessuna zona dell'arena e' esente */
    uint32_t guasto;
};

/* ------------------------------------------------------------- utilita' */

static uint32_t leggi_u32(const uint8_t *p) { uint32_t v; memcpy(&v, p, sizeof v); return v; }
static void    scrivi_u32(uint8_t *p, uint32_t v) { memcpy(p, &v, sizeof v); }

/* la guarigione dei derivati stantii e' definita piu' sotto; la
 * promozione [I15] la chiama prima, perche' non si promuove una voce
 * leggendone l'offset da una tabella che potrebbe non essere piu' la
 * sua (chi invalida marca nello stesso istante, chi legge paga un
 * controllo solo). Dichiarazione, non seconda verita'. */
static int ripara(motore_t *m);

static uint32_t mix32(uint32_t x)
{
    x ^= x >> 16; x *= 0x7feb352du;
    x ^= x >> 15; x *= 0x846ca68bu;
    x ^= x >> 16;
    return x;
}

static uint32_t calcolo_hash(const char *s, size_t len)
{
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < len; i++) {
        h ^= (uint32_t)(uint8_t)s[i];
        h *= 16777619u;
    }
    return h;
}

static size_t entry_dim(const uint8_t *e)
{
    return DIM_HEADER + leggi_u32(e + 4) + leggi_u32(e + 8);
}

static int entry_morta(const uint8_t *e)
{
    return (leggi_u32(e + 16) & MORTA_BIT) != 0;
}

/*
 * Scaduta ma non ancora tumata: la morte e' pigra [I3] e le esequie
 * restano dove sono sempre state (la ruota in batch, il primo get che
 * tocca, la compattazione che seppellisce) — ma per il LETTORE vale
 * gia' morta [I8]. POST MORTEM (code review, giro del 22-11):
 * motore_intervallo contava solo entry_morta, cosi' l'entry scaduta
 * non ancora tumata passava per viva: get diceva null e intervallo
 * diceva si', due verdetti diversi per la stessa chiave.
 */
static int entry_scaduta(const motore_t *m, const uint8_t *e)
{
    uint32_t ttl = leggi_u32(e + 12);
    if (ttl == 0)
        return 0;                       /* senza termine, vita eterna */
    uint32_t nato = leggi_u32(e + 16) & ~MORTA_BIT;
    return (uint32_t)(m->adesso - nato) >= ttl;
}

static void segna_morta(uint8_t *data, size_t off)
{
    scrivi_u32(data + off + 16, leggi_u32(data + off + 16) | MORTA_BIT);
}

/* ------------------------------------------------------------- CRC-32 */

static uint32_t crc_tabella[256];
static int crc_pronta = 0;

static void crc_init(void)
{
    if (crc_pronta)
        return;
    for (uint32_t i = 0; i < 256; i++) {
        uint32_t c = i;
        for (int k = 0; k < 8; k++)
            c = (c & 1u) ? (0xEDB88320u ^ (c >> 1)) : (c >> 1);
        crc_tabella[i] = c;
    }
    crc_pronta = 1;
}

static uint32_t crc32_inizio(void)                 { return 0xFFFFFFFFu; }
static uint32_t crc32_fine(uint32_t s)             { return s ^ 0xFFFFFFFFu; }

static uint32_t crc32_aggiorna(uint32_t s, const uint8_t *p, size_t n)
{
    for (size_t i = 0; i < n; i++)
        s = crc_tabella[(s ^ p[i]) & 0xFFu] ^ (s >> 8);
    return s;
}

/* CAMBIARE UN CAMPO DELL'ENTRY E' UN'OPERAZIONE SOLA: il CRC copre i
 * primi venti byte (ttl compreso) piu' chiave e valore, quindi chi tocca
 * il ttl deve rifare il conto nello stesso istante. Oggi lo fa solo la
 * promozione [I15]; domani chiunque altro tocchi un campo lo fa da qui.
 * Il perche' e' un bug vero, trovato dal gate [O] prima del commit:
 * promuovere scrivendo solo il ttl lasciava il CRC di prima, e al
 * riavvio il lettore [I5] si fermava sull'entry promossa come su un
 * record corrotto — "ignoro 45 byte di coda". La voce spariva al primo
 * `salva`, senza un errore da nessuna parte. */
static void scrivi_ttl(uint8_t *data, size_t off, uint32_t ttl)
{
    uint8_t *e = data + off;
    scrivi_u32(e + 12, ttl);
    uint32_t kl = leggi_u32(e + 4);
    uint32_t vl = leggi_u32(e + 8);
    uint32_t s = crc32_inizio();
    s = crc32_aggiorna(s, e, 20);
    s = crc32_aggiorna(s, e + DIM_HEADER, (size_t)kl + vl);
    scrivi_u32(e + 20, crc32_fine(s));
}

/* ------------------------------------- [PA1] little-endian ESPLICITO
 * Il manifesto dell'archivio .ddbp si scrive byte per byte: il
 * determinismo ("stesso input -> stessi byte") non deve dipendere
 * dall'endianness della macchina che packa. I record del payload
 * restano il layout PDB2 (u32 nativi, little-endian su ogni target
 * supportato: limite ereditato e dichiarato in motore.h). */
static uint32_t leggi_u32_le(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static void scrivi_u32_le(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

/* ------------------------------------------------------------- [PA3] SHA-256
 * Scritto in casa perche' la stdlib non ce l'ha e il contratto e' zero
 * dipendenze: FIPS 180-4, niente di piu'. NON e' un hash di fantasia: il
 * gate [PACK] H6 lo verifica contro i vettori noti (sha256("") e
 * sha256("abc")), e un gate che non ha mai visto rosso non e' un gate.
 * Serve alla catena di integrita' dell'archivio: sigillo del manifesto
 * + digest del payload. */
static uint32_t rotr32(uint32_t x, unsigned n) { return (x >> n) | (x << (32u - n)); }

static void sha256_blocco(uint32_t h[8], const uint8_t *p)
{
    static const uint32_t K[64] = {
        0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u,
        0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
        0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u,
        0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
        0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu,
        0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
        0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u,
        0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
        0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u,
        0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
        0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u,
        0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
        0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u,
        0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
        0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u,
        0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u
    };
    uint32_t w[64];
    for (int i = 0; i < 16; i++)
        w[i] = ((uint32_t)p[4 * i] << 24) | ((uint32_t)p[4 * i + 1] << 16) |
               ((uint32_t)p[4 * i + 2] << 8) | (uint32_t)p[4 * i + 3];
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = rotr32(w[i - 15], 7) ^ rotr32(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = rotr32(w[i - 2], 17) ^ rotr32(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = h[0], b = h[1], c = h[2], d = h[3],
             e = h[4], f = h[5], g = h[6], hh = h[7];
    for (int i = 0; i < 64; i++) {
        uint32_t S1 = rotr32(e, 6) ^ rotr32(e, 11) ^ rotr32(e, 25);
        uint32_t ch = (e & f) ^ (~e & g);
        uint32_t t1 = hh + S1 + ch + K[i] + w[i];
        uint32_t S0 = rotr32(a, 2) ^ rotr32(a, 13) ^ rotr32(a, 22);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t t2 = S0 + maj;
        hh = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d;
    h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
}

typedef struct {
    uint32_t h[8];
    uint8_t  coda[64];
    size_t   coda_n;
    uint64_t totale;
} sha256_t;

static void sha256_inizio(sha256_t *s)
{
    static const uint32_t H0[8] = {
        0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
        0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u
    };
    memcpy(s->h, H0, sizeof H0);
    s->coda_n = 0;
    s->totale = 0;
}

static void sha256_aggiorna(sha256_t *s, const uint8_t *p, size_t n)
{
    s->totale += n;
    while (n > 0) {
        size_t spazio = 64 - s->coda_n;
        size_t prendo = n < spazio ? n : spazio;
        memcpy(s->coda + s->coda_n, p, prendo);
        s->coda_n += prendo;
        p += prendo;
        n -= prendo;
        if (s->coda_n == 64) {
            sha256_blocco(s->h, s->coda);
            s->coda_n = 0;
        }
    }
}

static void sha256_fine(sha256_t *s, uint8_t out[32])
{
    uint64_t bit = s->totale * 8u;
    uint8_t uno = 0x80;
    sha256_aggiorna(s, &uno, 1);
    uint8_t zero = 0;
    while (s->coda_n != 56)
        sha256_aggiorna(s, &zero, 1);
    uint8_t lung[8];
    for (int i = 0; i < 8; i++)
        lung[i] = (uint8_t)((bit >> (56 - 8 * i)) & 0xFFu);
    sha256_aggiorna(s, lung, 8);
    for (int i = 0; i < 8; i++) {
        out[4 * i]     = (uint8_t)((s->h[i] >> 24) & 0xFFu);
        out[4 * i + 1] = (uint8_t)((s->h[i] >> 16) & 0xFFu);
        out[4 * i + 2] = (uint8_t)((s->h[i] >> 8) & 0xFFu);
        out[4 * i + 3] = (uint8_t)(s->h[i] & 0xFFu);
    }
}

static void sha256_una_tantum(const uint8_t *p, size_t n, uint8_t out[32])
{
    sha256_t s;
    sha256_inizio(&s);
    sha256_aggiorna(&s, p, n);
    sha256_fine(&s, out);
}

/* ------------------------------------- bigrammi posizionali (file 7) */

static uint32_t gram_hash(char a, char b, uint32_t pos)
{
    uint32_t base = (((uint32_t)(uint8_t)a << 8) | (uint8_t)b)
                  ^ (pos * 0x9e3779b9u);
    return mix32(base + 0xabcde987u);
}

static uint32_t costruisci_grammi(uint32_t *out, const char *s, size_t len)
{
    char buf[MAX_GRAMMI];
    if (len > MAX_GRAMMI - 2)
        len = MAX_GRAMMI - 2;
    buf[0] = '^';
    memcpy(buf + 1, s, len);
    buf[len + 1] = '$';

    uint32_t n = (uint32_t)len + 1;
    for (uint32_t i = 0; i < n; i++)
        out[i] = gram_hash(buf[i], buf[i + 1], i);

    for (uint32_t i = 1; i < n; i++) {
        uint32_t v = out[i];
        uint32_t j = i;
        while (j > 0 && out[j - 1] > v) {
            out[j] = out[j - 1];
            j--;
        }
        out[j] = v;
    }
    uint32_t u = 0;
    for (uint32_t i = 0; i < n; i++)
        if (u == 0 || out[i] != out[u - 1])
            out[u++] = out[i];
    return u;
}

static double jaccard(const uint32_t *a, uint32_t na,
                       const uint32_t *b, uint32_t nb)
{
    uint32_t i = 0, j = 0, inter = 0;
    while (i < na && j < nb) {
        if (a[i] < b[j]) i++;
        else if (a[i] > b[j]) j++;
        else { inter++; i++; j++; }
    }
    uint32_t uni = na + nb - inter;
    return uni ? (double)inter / (double)uni : 0.0;
}

static inline uint32_t hash_riga(uint32_t base, uint32_t k)
{
    return mix32(base ^ (k * 0x9e3779b9u + 0x85ebca6bu));
}

static void firma_di_grammi(uint32_t *firma, const uint32_t *grammi, uint32_t ng)
{
    for (uint32_t b = 0; b < N_BANKS; b++) {
        uint32_t mini[N_RIGHE];
        for (uint32_t r = 0; r < N_RIGHE; r++)
            mini[r] = 0xffffffffu;
        for (uint32_t g = 0; g < ng; g++) {
            uint32_t base = grammi[g];
            for (uint32_t r = 0; r < N_RIGHE; r++) {
                uint32_t h = hash_riga(base, b * N_RIGHE + r);
                if (h < mini[r])
                    mini[r] = h;
            }
        }
        uint32_t bh = 0x9e3779b9u;
        for (uint32_t r = 0; r < N_RIGHE; r++)
            bh = mix32(bh ^ mini[r]);
        firma[b] = bh;
    }
}

/* ---------------------------------------------- bloom (file 9, post-fix) */

/* l'unica verita' su una chiave: fingerprint a 64 bit (file 9) */
static uint64_t fp64(const char *s, size_t len)
{
    uint32_t a = 2166136261u, b = 0x9e3779b9u;
    for (size_t i = 0; i < len; i++) {
        a ^= (uint32_t)(uint8_t)s[i];
        a *= 16777619u;
        b = mix32(b + (uint32_t)(uint8_t)s[i] * (uint32_t)(i + 1));
    }
    uint64_t h1 = mix32(a);
    uint64_t h2 = mix32(b ^ a) | 1u;
    return (h1 << 32) ^ h2 ^ mix32((uint32_t)(h1 * h2));
}

/* double hashing: h_i = (h1 + i*h2) % m — due hash indipendenti,
 * la lezione del file 9 (14.7% -> 0.85% di falsi positivi) */
static int bloom_contiene(const motore_t *m, const char *s, size_t len)
{
    uint64_t fp = fp64(s, len);
    uint64_t h1 = (uint64_t)mix32((uint32_t)(fp >> 32)) << 16
                ^ mix32((uint32_t)fp);
    uint64_t h2 = mix32((uint32_t)(fp ^ (fp >> 32))) | 1u;
    uint64_t nn = (uint64_t)m->bloom_m;
    for (uint32_t i = 0; i < BLOOM_K; i++) {
        uint64_t h = (h1 + (uint64_t)i * h2) % nn;
        if (!(m->bloom_bit[(size_t)(h >> 3)] & (1u << (h & 7))))
            return 0;
    }
    return 1;
}

static void bloom_inserisci(motore_t *m, const char *s, size_t len)
{
    uint64_t fp = fp64(s, len);
    uint64_t h1 = (uint64_t)mix32((uint32_t)(fp >> 32)) << 16
                ^ mix32((uint32_t)fp);
    uint64_t h2 = mix32((uint32_t)(fp ^ (fp >> 32))) | 1u;
    uint64_t nn = (uint64_t)m->bloom_m;
    for (uint32_t i = 0; i < BLOOM_K; i++) {
        uint64_t h = (h1 + (uint64_t)i * h2) % nn;
        m->bloom_bit[(size_t)(h >> 3)] |= (uint8_t)(1u << (h & 7));
    }
}

/* ridimensiona e AZZERA. Chiamare SOLO subito prima di una ricostruzione
 * completa (compattazione / load): i bit non migrano [I9] */
static int bloom_ridimensiona(motore_t *m, size_t bit)
{
    if (bit < 1024)
        bit = 1024;
    size_t bytes = (bit + 7) / 8;
    if (m->bloom_m != bit) {
        uint8_t *nb = calloc(bytes, 1);
        if (!nb)
            return MOTORE_ERR_MEMORIA;
        free(m->bloom_bit);
        m->bloom_bit = nb;
        m->bloom_m = bit;
    } else {
        memset(m->bloom_bit, 0, bytes);
    }
    return MOTORE_OK;
}

/* -------------------------------------------- timing wheel (file 8) */

/* spinge una voce nella cella della sua morte [I8]. I nodi non si
 * sganciano mai da soli: bruciano (o vengono sepolti come voci gia'
 * morte) al momento del fuoco, con ri-validazione sui BYTE */
static int ruota_prega(motore_t *m, uint32_t id, uint32_t scadenza)
{
    if (m->ruota_usati >= m->ruota_capacita) {
        size_t nuova = m->ruota_capacita ? m->ruota_capacita * 2 : 256;
        ruota_nodo_t *np = realloc(m->ruota_pool, nuova * sizeof *np);
        if (!np)
            return MOTORE_ERR_MEMORIA;
        m->ruota_pool = np;
        m->ruota_capacita = nuova;
    }
    uint32_t cella = scadenza & (N_TICK - 1);
    m->ruota_pool[m->ruota_usati].id   = id;
    m->ruota_pool[m->ruota_usati].prox = m->ruota_testa[cella];
    m->ruota_testa[cella] = (uint32_t)(m->ruota_usati + 1);
    m->ruota_usati++;
    return MOTORE_OK;
}

/* ------------------------------------------------------ morte atomica */

/*
 * L'UNICA morte [I3]: bit MORTA, spazzatura, voce a zero, contatore.
 * Le strade: delete, scadenza pigra al get/chiedi/ranking, fuoco
 * dell'anello. Lo slot NON si tocca qui (solo la del tombstone-a).
 */
static void muore(motore_t *m, size_t id)
{
    size_t off = m->voci[id].off1 - 1;
    segna_morta(m->data, off);
    m->spazzatura += entry_dim(m->data + off);
    m->voci[id].off1 = VOCE_MORTA;
    m->n_entry--;
    m->n_fantasma++;    /* lo slot resta preso fino alla compattazione */
}

/* -------------------------------------------------------- indice esatto */

/* il probe NON matcha mai una voce morta (la lezione [T2] del decimo:
 * altrimenti leggerebbe data[-1]) */
static size_t trova_slot(const motore_t *m, uint32_t hash,
                         const char *key, size_t key_len, int *trovata)
{
    size_t idx = hash & (m->n_slot - 1);
    size_t tomb = (size_t)-1;
    *trovata = 0;

    for (;;) {
        uint32_t id1 = m->slot[idx].id1;

        if (id1 == OFF1_VUOTO)
            return tomb == (size_t)-1 ? idx : tomb;

        if (id1 != SLOT_TOMBSTONE &&
            m->slot[idx].fp == hash &&
            m->voci[id1 - 1].off1 != VOCE_MORTA) {
            const uint8_t *e = m->data + m->voci[id1 - 1].off1 - 1;
            if (leggi_u32(e + 4) == key_len &&
                memcmp(e + DIM_HEADER, key, key_len) == 0) {
                *trovata = 1;
                return idx;
            }
        }
        if (id1 == SLOT_TOMBSTONE && tomb == (size_t)-1)
            tomb = idx;
        idx = (idx + 1) & (m->n_slot - 1);
    }
}

static int cresci_slot(motore_t *m)
{
    size_t nuovo_n = m->n_slot * 2;
    slot_t *nuovo = calloc(nuovo_n, sizeof *nuovo);
    if (!nuovo)
        return MOTORE_ERR_MEMORIA;
    for (size_t v = 0; v < m->n_slot; v++)
        if (m->slot[v].id1 != OFF1_VUOTO &&
            m->slot[v].id1 != SLOT_TOMBSTONE) {
            size_t idx = m->slot[v].fp & (nuovo_n - 1);
            while (nuovo[idx].id1 != OFF1_VUOTO)
                idx = (idx + 1) & (nuovo_n - 1);
            nuovo[idx] = m->slot[v];
        }
    free(m->slot);
    m->slot = nuovo;
    m->n_slot = nuovo_n;
    m->n_tomb = 0;
    fprintf(stderr, "[motore] slot raddoppiati a %zu\n", nuovo_n);
    return MOTORE_OK;
}

/* ------------------------------------------------ crescite di memoria */

static int assicura_spazio(motore_t *m, size_t dim)
{
    if (dim <= m->capacita - m->usato)
        return MOTORE_OK;
    size_t nuova = m->capacita;
    while (dim > nuova - m->usato && nuova < m->tetto)
        nuova *= 2;
    if (nuova > m->tetto)
        nuova = m->tetto;
    if (dim > nuova - m->usato)
        return MOTORE_ERR_PIENO;
    uint8_t *p = realloc(m->data, nuova);
    if (!p)
        return MOTORE_ERR_MEMORIA;
    m->data = p;
    m->capacita = nuova;
    return MOTORE_OK;
}

/* --------------------------------------------- [I14] il calore, e la fame */

/* il tocco: UN punto solo, come la morte [I3] ma al contrario. Chi legge
 * paga due contatori e nient'altro; il calore non e' una seconda verita'
 * sulla chiave (il valore e la sua scadenza stanno nell'entry), e' la
 * memoria di quanto e' servita. */
static void tocca(motore_t *m, size_t id)
{
    if (id >= m->n_voci)
        return;
    m->voci[id].tocchi++;
    m->voci[id].ultimo = m->adesso;
}

/* quanto vale sacrificare questa voce: piu' basso = piu' sacrificabile.
 * Fredde prima (meno tocchi), poi vecchie di ultimo tocco, poi antiche di
 * nascita — l'eta' e' l'unica cosa che sopravvive al riavvio, quindi e'
 * anche il criterio di ricaduta quando il calore e' tutto a zero. */
static int piu_fredda(const motore_t *m, size_t a, size_t b)
{
    const voce_t *va = &m->voci[a], *vb = &m->voci[b];
    if (va->tocchi != vb->tocchi)
        return va->tocchi < vb->tocchi;
    if (va->ultimo != vb->ultimo)
        return va->ultimo < vb->ultimo;
    uint32_t na = leggi_u32(m->data + va->off1 - 1 + 16) & ~MORTA_BIT;
    uint32_t nb = leggi_u32(m->data + vb->off1 - 1 + 16) & ~MORTA_BIT;
    return (uint32_t)(m->adesso - na) > (uint32_t)(m->adesso - nb);
}

/* una voce e' sacrificabile solo se e' EFFIMERA (ttl > 0). Le immortali
 * (ttl 0) sono il registro durevole: non si toccano senza avviso, e
 * l'avviso e' MOTORE_ERR_PIENO che resta. */
static int sacrificabile(const motore_t *m, size_t id)
{
    if (m->voci[id].off1 == VOCE_MORTA || m->voci[id].off1 == 0)
        return 0;
    return leggi_u32(m->data + m->voci[id].off1 - 1 + 12) != 0;
}

static int evingi_fredde(motore_t *m, size_t serve, size_t *n_evitte)
{
    *n_evitte = 0;
    while (m->spazzatura < serve) {
        /* il campione, non il censimento: si guardano al massimo
         * CAMPIONE_FAME voci a partire dal cursore, che gira — cosi'
         * nessuna zona dell'arena e' esente e la put al muro resta
         * O(1) invece di O(chi c'e'). E' un'approssimazione
         * DICHIARATA: e' la stessa scelta di Redis (campionare il
         * freddo), e come la' si paga in precisione, non in latenza. */
        size_t vittima = (size_t)-1;
        size_t viste = 0;
        for (size_t passo = 0; passo < m->n_voci && viste < CAMPIONE_FAME; passo++) {
            size_t id = (m->cursore_fame + passo) % m->n_voci;
            if (!sacrificabile(m, id))
                continue;
            viste++;
            if (vittima == (size_t)-1 || piu_fredda(m, id, vittima))
                vittima = id;
        }
        m->cursore_fame = (vittima != (size_t)-1)
                        ? vittima + 1 : m->cursore_fame + 1;
        if (vittima == (size_t)-1)
            return 0;                 /* niente da sacrificare: il muro resta */
        muore(m, vittima);
        m->evitte++;
        (*n_evitte)++;
    }
    return 1;
}

/* far posto per `dim` byte: prima la crescita (che e' un realloc, non un
 * lavoro), poi — e solo al tetto vero — la compattazione, poi le effimere
 * piu' fredde. Cosi' il tetto dell'arena smette di essere un errore e
 * diventa una politica dichiarata [I14], e il cammino normale resta
 * quello di prima: senza questo ordine ogni raddoppio dell'arena
 * ricompattava, e il banco e' passato da 6 a 119 secondi (misurato; la
 * storia intera sta in didattica/post-mortem.md, "Le effimere si
 * sacrificano DOPO la crescita"). */
static int fai_posto(motore_t *m, size_t dim)
{
    if (dim <= m->capacita - m->usato)
        return MOTORE_OK;
    int r = assicura_spazio(m, dim);
    if (r == MOTORE_OK)
        return r;
    if (r != MOTORE_ERR_PIENO)
        return r;               /* memoria: non e' il muro, non si saccheggia */

    if (m->spazzatura > 0 && motore_compatta(m) == MOTORE_OK &&
        dim <= m->capacita - m->usato)
        return MOTORE_OK;

    size_t serve = dim - (m->capacita > m->usato ? m->capacita - m->usato : 0);
    size_t n_evitte = 0;
    if (!evingi_fredde(m, serve, &n_evitte) || n_evitte == 0)
        return MOTORE_ERR_PIENO;    /* niente da sacrificare: il muro resta */
    if (motore_compatta(m) != MOTORE_OK)
        return MOTORE_ERR_MEMORIA;
    return assicura_spazio(m, dim);
}

int motore_tetto(motore_t *m, size_t byte)
{
    if (!m || byte < CAPACITA_MIN)
        return MOTORE_ERR_PIENO;
    m->tetto = byte;
    return MOTORE_OK;
}

uint64_t motore_evitte(const motore_t *m) { return m ? m->evitte : 0; }

uint32_t motore_calore(motore_t *m, const char *chiave, size_t klen,
                       uint32_t *tocchi, uint32_t *ultimo)
{
    int trovata;
    size_t idx = trova_slot(m, calcolo_hash(chiave, klen), chiave, klen, &trovata);
    if (!trovata || m->voci[m->slot[idx].id1 - 1].off1 == VOCE_MORTA)
        return 0;
    size_t id = (size_t)m->slot[idx].id1 - 1;
    if (tocchi)
        *tocchi = m->voci[id].tocchi;
    if (ultimo)
        *ultimo = m->voci[id].ultimo;
    return 1;
}

/* -------------------------------------------------- [I15] la promozione */

/*
 * LA REGOLA, IN UNA RIGA: effimera + servita abbastanza + servita di
 * recente => durevole. Il resto e' contorno, e il contorno si dichiara.
 *
 * PERCHE' UNA PASSATA E NON UNA SCADENZA PIGRA. La promozione non e' una
 * morte: non ha un istante in cui "succede da sola" nell'arena, perche'
 * dipende da una POLICY (soglia e finestra) che il motore non ha il
 * diritto di inventarsi. L'orologio e' del chiamante [I8]: chi sa che
 * ora e' e quanto vale un tick e' lui. Quindi niente lavoro nel
 * cammino caldo — la put e la get restano quelle di prima — e una
 * passata O(voci) quando il chiamante lo chiede. Sul nostro db di
 * lavoro sono 17 voci: costa niente. Su un milione si chiama ogni tanto,
 * non a ogni put: e' la stessa scelta del campione della fame [I14].
 *
 * L'UNICA SCRITTURA E' `ttl`. La voce resta dove sta, con la sua firma,
 * i suoi grammi, il suo bloom, il suo `nato`: cambia solo il registro di
 * appartenenza. Percio' non c'e' niente da riallineare e niente che
 * possa diventare una seconda verita' [I1]: chi legge la scadenza legge
 * `ttl` dall'entry, e da adesso leggerà 0 = per sempre [I8].
 *
 * LA PRENOTAZIONE DELL'ANELLO. Ogni entry con ttl > 0 ha prenotato la
 * sua morte in una cella della ruota [I8], e i nodi non si sganciano
 * mai da soli: al fuoco si ri-valida sui BYTE. Una promossa non muore
 * piu', quindi al fuoco il nodo si trova `ttl == 0` e si butta (vedi
 * motore_avanza: "promossa, prenotazione scontata"). Se non lo facesse,
 * ogni promozione lascerebbe un nodo morto nell'anello per sempre.
 */
size_t motore_promuovi(motore_t *m, uint32_t soglia, uint32_t finestra)
{
    if (!m || ripara(m) != MOTORE_OK)   /* derivati stantii: la voce a cui
                                         * punteremmo non e' quella vera */
        return 0;
    if (soglia == 0)
        soglia = 1;                     /* ogni voce nasce con un tocco:
                                         * soglia 0 = "promuovi tutto", che
                                         * e' una policy, non una scorciatoia */
    size_t salite = 0;
    for (size_t id = 0; id < m->n_voci; id++) {
        if (m->voci[id].off1 == VOCE_MORTA)
            continue;                   /* il morto non ha registro */
        uint8_t *e = m->data + m->voci[id].off1 - 1;
        if (leggi_u32(e + 12) == 0)
            continue;                   /* gia' durevole: idempotenza */
        if (m->voci[id].tocchi < soglia)
            continue;
        if ((uint32_t)(m->adesso - m->voci[id].ultimo) > finestra)
            continue;                   /* servita, ma troppo tempo fa:
                                         * l'assenza vale come freddo */
        /* l'unico write: il registro. Passa da scrivi_ttl perche' il ttl
         * e' dentro il CRC dell'entry: scriverlo a mano lascerebbe un
         * checksum che non torna, e al riavvio la voce sparirebbe. */
        scrivi_ttl(m->data, m->voci[id].off1 - 1, 0);
        m->promosse++;
        salite++;
    }
    return salite;
}

uint64_t motore_promosse(const motore_t *m) { return m ? m->promosse : 0; }

unsigned motore_banchi_bn(const motore_t *m) { return m ? m->bucket_bn : 0; }

uint64_t motore_banchi_byte(const motore_t *m)
{
    if (!m)
        return 0;
    /* i banchi (bucket) piu' le catene `prossimo`, che sono un per voce */
    return (uint64_t)N_BANKS * ((((uint64_t)1 << m->bucket_bn)
                                * sizeof *m->testa[0])
                               + m->capacita_voci * sizeof *m->prossimo[0]);
}

/* QUANTI BUCKET PER BANCO, dato il numero di voci che l'arena puo'
 * tenere. Regola: due bucket per voce (load factor 0,5), potenza di due,
 * fra il pavimento e il tetto. Misurato il 18-12: da 2^11 a 2^17 tutti i
 * gate del repo restano verdi — il tetto serve a una memoria piena, non a
 * una di tre chiavi. */
static unsigned bn_per_voci(size_t voci)
{
    unsigned bn = N_BUCKET_BN_MIN;
    while (bn < N_BUCKET_BN && ((size_t)1 << bn) < voci * 2)
        bn++;
    return bn;
}

/* le catene delle firme: si azzerano i bucket e si RIAPPENDONO le voci vive.
 * La verita' sono `firma` e `voci` [I1]; i banchi sono un derivato, e un
 * derivato si ricostruisce da una fonte sola — la stessa regola di
 * deriva_db, applicata a una tabella che cambia taglia. */
static void reindicizza_banchi(motore_t *m)
{
    size_t maschera = ((size_t)1 << m->bucket_bn) - 1;
    for (uint32_t b = 0; b < N_BANKS; b++) {
        memset(m->testa[b], 0, ((size_t)1 << m->bucket_bn)
                               * sizeof *m->testa[b]);
        for (size_t id = 0; id < m->n_voci; id++) {
            if (m->voci[id].off1 == VOCE_MORTA)
                continue;
            size_t bh = m->firma[id * N_BANKS + b] & maschera;
            m->prossimo[b][id] = m->testa[b][bh];
            m->testa[b][bh] = (uint32_t)(id + 1);
        }
    }
}

static int assicura_voci(motore_t *m)
{
    if (m->n_voci < m->capacita_voci)
        return MOTORE_OK;
    size_t nuova = m->capacita_voci * 2;

    voce_t *nv = realloc(m->voci, nuova * sizeof *nv);
    if (!nv) return MOTORE_ERR_MEMORIA;
    m->voci = nv;

    uint32_t *nf = realloc(m->firma, nuova * N_BANKS * sizeof *nf);
    if (!nf) return MOTORE_ERR_MEMORIA;
    m->firma = nf;

    uint32_t *ng = realloc(m->gram_arena, nuova * MAX_GRAMMI * sizeof *ng);
    if (!ng) return MOTORE_ERR_MEMORIA;
    m->gram_arena = ng;

    uint32_t *nvv = realloc(m->visto, nuova * sizeof *nvv);
    if (!nvv) return MOTORE_ERR_MEMORIA;
    memset(nvv + m->capacita_voci, 0, (nuova - m->capacita_voci) * sizeof *nvv);
    m->visto = nvv;

    for (uint32_t b = 0; b < N_BANKS; b++) {
        uint32_t *np = realloc(m->prossimo[b], nuova * sizeof *np);
        if (!np) return MOTORE_ERR_MEMORIA;
        memset(np + m->capacita_voci, 0,
               (nuova - m->capacita_voci) * sizeof *np);
        m->prossimo[b] = np;
    }
    m->capacita_voci = nuova;
    /* la taglia dell'indice segue la capacita': se il numero di bucket
     * dedotto cambia, i banchi si riallocano e si riappendono dalle firme */
    unsigned bn = bn_per_voci(m->capacita_voci);
    if (bn != m->bucket_bn) {
        for (uint32_t b = 0; b < N_BANKS; b++) {
            uint32_t *nt = realloc(m->testa[b],
                                   ((size_t)1 << bn) * sizeof *nt);
            if (!nt) return MOTORE_ERR_MEMORIA;
            m->testa[b] = nt;
        }
        m->bucket_bn = bn;
        reindicizza_banchi(m);
    }
    return MOTORE_OK;
}

/* ------------------------------------------------------------- derivo */

/*
 * derivo — la strada UNICA dell'ingresso [I1]: esatto, grammi, firme,
 * bucket, BLOOM e ANELLO passano tutti da qui. Tre chiamanti:
 *   derivo(m, off, 1) dalla put: la voce si gira sulla nuova e la
 *                    sorpassata muore con bit E conto [T9]
 *   derivo(m, off, 0) dal load: la voce resta alla prima, la copia in
 *                    piu' e' un'ombra che muore qui [T7]
 *   derivo(m, off, 0) dalla compattazione: ricostruzione dal nulla
 * Regge anche l'anello [I8]: ogni derivazione di una entry con ttl
 * prenota la morte della voce nella cella giusta — e il bloom [I9]:
 * ogni voce nata accende i suoi bit.
 * Se fallisce (solo memoria) nessun pubblicato era ancora visibile:
 * la put NON avanza usato [T4] e il mondo resta coerente.
 */
static int derivo(motore_t *m, size_t off, int aggiorna)
{
    const uint8_t *e = m->data + off;
    uint32_t fp   = leggi_u32(e);
    uint32_t klen = leggi_u32(e + 4);
    uint32_t ttl  = leggi_u32(e + 12);
    const char *key = (const char *)(e + DIM_HEADER);

    /* il fantasma conta: uno slot con voce morta e' fisicamente preso
     * (muore solo in compattazione) [I7]. POST MORTEM (giro del 21-11):
     * la condizione guardava solo n_entry+n_tomb; con ttl=1 e scadenze
     * pigre la tabella si riempiva di fantasmi con load-factor cieco
     * e trova_slot girava per sempre. */
    if ((m->n_entry + m->n_tomb + m->n_fantasma + 1) * 10
            > m->n_slot * LOAD_FACTOR_10)
        if (cresci_slot(m) != MOTORE_OK)
            return MOTORE_ERR_MEMORIA;

    int trovata;
    size_t idx = trova_slot(m, fp, key, klen, &trovata);

    if (trovata) {
        size_t id = (size_t)m->slot[idx].id1 - 1;
        if (aggiorna) {
            if (ttl != 0) {
                uint32_t nato = leggi_u32(e + 16) & ~MORTA_BIT;
                if (ruota_prega(m, (uint32_t)id, nato + ttl) != MOTORE_OK)
                    return MOTORE_ERR_MEMORIA;   /* nulla di pubblicato */
            }
            uint32_t vecchio = m->voci[id].off1;
            segna_morta(m->data, vecchio - 1);   /* [T9]               */
            m->spazzatura += entry_dim(m->data + vecchio - 1);
            m->voci[id].off1 = (uint32_t)(off + 1);
            tocca(m, id);                        /* [I14] riscrivere e'
                                                  * usare una chiave  */
        } else {
            segna_morta(m->data, off);           /* ombra [T7]         */
            m->spazzatura += entry_dim(m->data + off);
        }
        return MOTORE_OK;
    }

    if (assicura_voci(m) != MOTORE_OK)
        return MOTORE_ERR_MEMORIA;

    size_t id = m->n_voci;
    uint32_t grammi[MAX_GRAMMI];
    uint32_t ng = costruisci_grammi(grammi, key, klen);

    /* lavori preparatori (possono sbagliare senza conseguenze) */
    memcpy(m->gram_arena + m->gram_usati, grammi, ng * sizeof *grammi);
    firma_di_grammi(m->firma + id * N_BANKS, grammi, ng);
    bloom_inserisci(m, key, klen);               /* [I9]               */
    if (ttl != 0) {
        uint32_t nato = leggi_u32(e + 16) & ~MORTA_BIT;
        if (ruota_prega(m, (uint32_t)id, nato + ttl) != MOTORE_OK)
            return MOTORE_ERR_MEMORIA;           /* grammi/firma in
                                                  * spicolo, voce mai
                                                  * nata: nessuno li
                                                  * leggera' mai */
    }

    /* pubblicazione (irreversibile) */
    m->gram_usati += ng;
    m->voci[id].off1     = (uint32_t)(off + 1);
    m->voci[id].gram_off = (uint32_t)(m->gram_usati - ng);
    m->voci[id].gram_cnt = ng;
    /* [I14] nasce calda di un tocco: l'ha appena scritta qualcuno */
    m->voci[id].tocchi   = 1;
    m->voci[id].ultimo   = m->adesso;
    for (uint32_t b = 0; b < N_BANKS; b++) {
        size_t bh = m->firma[id * N_BANKS + b]
                  & (((size_t)1 << m->bucket_bn) - 1);
        m->prossimo[b][id] = m->testa[b][bh];
        m->testa[b][bh] = (uint32_t)(id + 1);
    }
    if (m->slot[idx].id1 == SLOT_TOMBSTONE)
        m->n_tomb--;
    m->n_voci++;
    m->slot[idx].fp  = fp;
    m->slot[idx].id1 = (uint32_t)(id + 1);
    m->n_entry++;                                /* derivo possiede il contatore */
    return MOTORE_OK;
}

/*
 * deriva_db: azzera OGNI derivato e ricostruisce derivo per derivo,
 * camminando l'arena (la verita' non sta negli slot [I1]). Azzera anche
 * bloom e anello: sono derivati pure loro, oggi. Il recinto NO: nasce
 * solo dalla compattazione, che e' l'unica che produce l'ordine.
 */
static int deriva_db(motore_t *m)
{
    memset(m->slot, 0, m->n_slot * sizeof *m->slot);
    for (uint32_t b = 0; b < N_BANKS; b++)
        memset(m->testa[b], 0,
               ((size_t)1 << m->bucket_bn) * sizeof **m->testa);
    memset(m->ruota_testa, 0, sizeof m->ruota_testa);
    if (m->bloom_m)
        memset(m->bloom_bit, 0, (m->bloom_m + 7) / 8);
    m->n_entry = m->n_tomb = m->n_voci = 0;
    m->n_fantasma = 0;                  /* gli slot si ricostruiscono   */
    m->gram_usati = 0;
    m->ruota_usati = 0;

    size_t off = 0;
    while (off < m->usato) {
        if (derivo(m, off, 0) != MOTORE_OK)
            return MOTORE_ERR_MEMORIA;
        off += entry_dim(m->data + off);
    }
    return MOTORE_OK;
}

/* ------------------------------------------- recinto (parto dal file 6) */

static int confronta_chiave(const uint8_t *e, const char *k, size_t klen)
{
    uint32_t kl = leggi_u32(e + 4);
    size_t n = kl < klen ? kl : klen;
    int c = memcmp(e + DIM_HEADER, k, n);
    if (c)
        return c;
    if (kl == klen)
        return 0;
    return kl < klen ? -1 : 1;
}

/*
 * cerca_recinto: PRIMO campione con chiave >= da. La garanzia del
 * recinto: tutto cio' che sta PRIMA del campione precedente ha chiave
 * <= chiave del campione precedente < da. Quindi la passeggiata puo'
 * partire dal campione precedente senza mai perdersi un candidato:
 * esatto per costruzione (nessuna interpolazione richiesta: dopo la
 * lezione del file 6, qui la "feature" e' la CHIAVE PIENA).
 */
static size_t cerca_recinto(const motore_t *m, const char *da, size_t da_len)
{
    size_t lo = 0, hi = m->n_recinto;    /* primo campione >= da */
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (confronta_chiave(m->data + m->recinto[mid], da, da_len) < 0)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo == 0 ? 0 : m->recinto[lo - 1];
}

static void costruisci_recinto(motore_t *m)
{
    m->n_recinto = 0;
    if (m->ordinato_fino == 0 || m->n_entry == 0)
        return;
    size_t vive = m->n_entry;
    size_t off = 0, i = 0, taken = 0;
    while (off < m->ordinato_fino && taken < N_RECINTO) {
        if (i * N_RECINTO >= taken * vive)
            m->recinto[taken++] = (uint32_t)off;
        off += entry_dim(m->data + off);
        i++;
    }
    m->n_recinto = taken;
}

/*
 * La guarigione: se compatta e' cascata dopo lo swap, i derivati sono
 * stantii ma l'arena e' verita' integra — e ogni derivato nasce di novo
 * da lei sola. La riparazione e' la stessa deriva del caricamento,
 * rieseguita: se la memoria manca ancora, il guasto RESTA dichiarato e
 * la chiamata fallisce ad alta voce (mai servire i derivati stantii).
 */
static int ripara(motore_t *m)
{
    if (!m->guasto)
        return MOTORE_OK;
    if (bloom_ridimensiona(m, 10 * (m->n_entry ? m->n_entry : 1024))
            != MOTORE_OK)
        return MOTORE_ERR_MEMORIA;
    if (deriva_db(m) != MOTORE_OK)
        return MOTORE_ERR_MEMORIA;      /* il guasto resta marcato   */
    costruisci_recinto(m);
    m->guasto = 0;
    return MOTORE_OK;
}

#ifdef MOTORE_COLLAUDO
/* gancio SOLO del banco: simula i derivati stantii senza aspettare un
 * OOM vero (l'iniezione e' dichiarata come il guasto che provoca) */
void motore_collaudo_guasto(motore_t *m) { m->guasto = 1; }

/* gancio SOLO del banco n.2: la PROSSIMA put cade con finto OOM — per
 * provare la compensazione del layer MCP senza un'arena piena vera */
int motore_collaudo_rifiuta_put = 0;
#endif

/* ------------------------------------------------ la vita del motore */

static motore_t *alloca_motore(size_t stima_voci)
{
    motore_t *m = calloc(1, sizeof *m);
    if (!m)
        return NULL;
    crc_init();

    m->capacita = CAPACITA_MIN;
    m->data = malloc(m->capacita);
    m->n_slot = SLOT_INIZIALI;
    m->slot = calloc(m->n_slot, sizeof *m->slot);

    m->capacita_voci = stima_voci < VOCI_INIZIALI ? VOCI_INIZIALI : stima_voci;
    m->voci       = malloc(m->capacita_voci * sizeof *m->voci);
    m->firma      = malloc(m->capacita_voci * N_BANKS * sizeof *m->firma);
    m->gram_arena = malloc(m->capacita_voci * MAX_GRAMMI * sizeof *m->gram_arena);
    m->visto      = calloc(m->capacita_voci, sizeof *m->visto);
    m->marca      = 1;

    if (!m->data || !m->slot || !m->voci || !m->firma ||
        !m->gram_arena || !m->visto)
        goto memoria;

    m->bucket_bn = bn_per_voci(m->capacita_voci);
    /* LA TAGLIA E' UN DETTAGLIO, E SI DIMOSTRA: chi vuole provarlo (il gate
     * `strumenti/prova-indice.py`) la forza da fuori con MOTORE_INDICE_BN, e
     * le risposte devono essere identiche a ogni taglia. Il prodotto non la
     * dichiara: senza variabile vale la derivazione qui sopra. */
    const char *bn_forzato = getenv("MOTORE_INDICE_BN");
    if (bn_forzato && *bn_forzato) {
        long v = strtol(bn_forzato, NULL, 10);
        if (v >= N_BUCKET_BN_MIN && v <= N_BUCKET_BN)
            m->bucket_bn = (unsigned)v;
    }
    for (uint32_t b = 0; b < N_BANKS; b++) {
        m->testa[b]    = calloc((size_t)1 << m->bucket_bn,
                                sizeof **m->testa);
        m->prossimo[b] = calloc(m->capacita_voci, sizeof **m->prossimo);
        if (!m->testa[b] || !m->prossimo[b])
            goto memoria;
    }

    if (bloom_ridimensiona(m, 12 * m->capacita_voci) != MOTORE_OK)
        goto memoria;

    m->adesso = 0;
    m->tetto  = CAPACITA_MAX;      /* [I14] il muro, abbassabile dal banco */
    m->evitte = 0;
    m->promosse = 0;               /* [I15] la promozione riparte da zero: il
                                    * calore non va su disco [I14] */
    m->cursore_fame = 0;
    return m;

memoria:
    motore_chiudi(m);
    return NULL;
}

motore_t *motore_apri(void)
{
    return alloca_motore(VOCI_INIZIALI);
}

void motore_chiudi(motore_t *m)
{
    if (!m)
        return;
    free(m->data);
    free(m->slot);
    free(m->voci);
    free(m->firma);
    free(m->gram_arena);
    free(m->visto);
    for (uint32_t b = 0; b < N_BANKS; b++) {
        free(m->testa[b]);
        free(m->prossimo[b]);
    }
    free(m->bloom_bit);
    free(m->ruota_pool);
    free(m);
}

/* ------------------------------------------------------------ API base */

int motore_put(motore_t *m, const char *chiave, size_t klen,
               const char *valore, size_t vlen, uint32_t ttl)
{
#ifdef MOTORE_COLLAUDO
    extern int motore_collaudo_rifiuta_put;
    if (motore_collaudo_rifiuta_put) {
        motore_collaudo_rifiuta_put = 0;     /* finta OOM, una volta:
                                              * SOLO il banco            */
        return MOTORE_ERR_MEMORIA;
    }
#endif
    int r_g = ripara(m);                 /* un controllo solo [guasto] */
    if (r_g != MOTORE_OK)
        return r_g;
    if (ttl > N_TICK)
        return MOTORE_ERR_TTL;           /* finestra dell'anello [I8] */

    size_t dim = DIM_HEADER + klen + vlen;
    /* [I14] il tetto dell'arena non e' piu' un muro: prima la
     * compattazione, poi le effimere piu' fredde, e solo se non c'e'
     * niente da sacrificare torna MOTORE_ERR_PIENO (dichiarato) */
    int r = fai_posto(m, dim);
    if (r != MOTORE_OK)
        return r;

    size_t off = m->usato;
    uint8_t *dest = m->data + off;
    scrivi_u32(dest +  0, calcolo_hash(chiave, klen));
    scrivi_u32(dest +  4, (uint32_t)klen);
    scrivi_u32(dest +  8, (uint32_t)vlen);
    scrivi_u32(dest + 12, ttl);
    scrivi_u32(dest + 16, m->adesso);   /* l'orologio e' del chiamante */
    memcpy(dest + DIM_HEADER, chiave, klen);
    memcpy(dest + DIM_HEADER + klen, valore, vlen);

    uint32_t s = crc32_inizio();
    s = crc32_aggiorna(s, dest, 20);
    s = crc32_aggiorna(s, dest + DIM_HEADER, klen + vlen);
    scrivi_u32(dest + 20, crc32_fine(s));

    if (derivo(m, off, 1) != MOTORE_OK)
        return MOTORE_ERR_MEMORIA;       /* arena intatta [T4] */

    m->usato += dim;
    return MOTORE_OK;
}

/* [L10] LA RICERCA CONDIVISA fra motore_get e motore_guarda: la stessa
 * passeggiata (ripara, bloom, slot, scadenza), con gli effetti
 * collaterali lasciati al chiamante: il conto delle sonde [I9], le
 * esequie della scaduta [I3], il tocco del calore [I14]. Qui si legge e
 * basta. Torna l'entry (non il valore) quando la chiave c'e' ed e' viva;
 * *id riceve la voce anche quando e' scaduta (a chi la deve seppellire),
 * *scaduta vale 1 in quel caso, *bloom_no vale 1 quando il bloom ha
 * risposto "certamente no". */
static const uint8_t *cerca_entry(motore_t *m, const char *chiave, size_t klen,
                                  size_t *id, int *scaduta, int *bloom_no)
{
    *scaduta = 0;
    *bloom_no = 0;
    if (ripara(m) != MOTORE_OK)          /* mai servire i derivati
                                          * stantii: la lettura e' muta */
        return NULL;
    /* la porta del "certamente no" [I9]: mai un falso negativo */
    if (!bloom_contiene(m, chiave, klen)) {
        *bloom_no = 1;
        return NULL;
    }

    int trovata;
    size_t idx = trova_slot(m, calcolo_hash(chiave, klen), chiave, klen, &trovata);
    if (!trovata)
        return NULL;
    *id = (size_t)m->slot[idx].id1 - 1;

    const uint8_t *e = m->data + m->voci[*id].off1 - 1;
    uint32_t ttl  = leggi_u32(e + 12);
    uint32_t nato = leggi_u32(e + 16) & ~MORTA_BIT;
    if (ttl != 0 && (uint32_t)(m->adesso - nato) >= ttl) {
        *scaduta = 1;                    /* morta di ttl: le esequie le
                                          * decide il chiamante [I3]   */
        return NULL;
    }
    return e;
}

const uint8_t *motore_get(motore_t *m, const char *chiave, size_t klen,
                          uint32_t *valore_len)
{
    size_t id = 0;
    int scaduta = 0, bloom_no = 0;
    const uint8_t *e = cerca_entry(m, chiave, klen, &id, &scaduta, &bloom_no);
    if (bloom_no)
        m->sonde_risparmiate++;          /* il conto e' di chi legge  */
    if (!e) {
        if (scaduta)
            muore(m, id);                /* cintura e bretelle [I8]   */
        return NULL;
    }
    if (valore_len)
        *valore_len = leggi_u32(e + 8);
    tocca(m, id);                        /* [I14] leggere e' usare    */
    return e + DIM_HEADER + klen;
}

/* [L10] lo sguardo senza traccia: la stessa ricerca del get, nessuno
 * dei suoi effetti. Il calore non si tocca (un controllo interno non e'
 * un uso), le sonde risparmiate non si contano, la scaduta torna NULL
 * senza sepoltura. */
const uint8_t *motore_guarda(motore_t *m, const char *chiave, size_t klen,
                             uint32_t *valore_len)
{
    size_t id = 0;
    int scaduta = 0, bloom_no = 0;
    const uint8_t *e = cerca_entry(m, chiave, klen, &id, &scaduta, &bloom_no);
    if (!e)
        return NULL;
    if (valore_len)
        *valore_len = leggi_u32(e + 8);
    return e + DIM_HEADER + klen;
}

/* il verdetto sulla morte di UNA chiave, letto dove la casa lo tiene:
 * nell'entry dell'arena [I1] — nato a +16 (senza il bit MORTA), ttl a
 * +12. L'anello tiene la prenotazione della stessa morte, ma e' un
 * derivato: qui si legge la fonte, e la somma nato+ttl e' l'aritmetica
 * identica a quella che ha prenotato la cella in deriva() [I8]. */
int motore_scadenza(motore_t *m, const char *chiave, size_t klen,
                    uint32_t *tick_morte)
{
    int r_g = ripara(m);                 /* un controllo solo [guasto] */
    if (r_g != MOTORE_OK)
        return r_g;
    if (!bloom_contiene(m, chiave, klen)) {
        m->sonde_risparmiate++;          /* la porta del "certamente no" */
        return MOTORE_ERR_MANCA;
    }
    int trovata;
    size_t idx = trova_slot(m, calcolo_hash(chiave, klen), chiave, klen, &trovata);
    if (!trovata)
        return MOTORE_ERR_MANCA;
    size_t id = (size_t)m->slot[idx].id1 - 1;

    const uint8_t *e = m->data + m->voci[id].off1 - 1;
    uint32_t ttl  = leggi_u32(e + 12);
    uint32_t nato = leggi_u32(e + 16) & ~MORTA_BIT;
    if (ttl != 0 && (uint32_t)(m->adesso - nato) >= ttl) {
        muore(m, id);                    /* le esequie del lettore [I3]  */
        return MOTORE_ERR_MANCA;         /* gia' morta per il contratto */
    }
    *tick_morte = ttl == 0 ? 0 : nato + ttl;
    return MOTORE_OK;
}

/* [I13] la carta d'identita' di una chiave. Stessa strada di
 * motore_scadenza, con UNA differenza che e' il punto: la scaduta NON si
 * seppellisce qui. Un'occhiata non cambia la stanza [I8]: chi diagnostica
 * una sepoltura pigra [I3] deve poterla VEDERE, e una lettura che la
 * consuma cancellerebbe la prova che stava cercando.
 *
 * La carta si compone di sole letture dell'arena e dei suoi derivati:
 * nessun contatore si muove (nemmeno `sonde_risparmiate` — quello e' il
 * misuratore del bloom, e un verbo di diagnosi non deve falsare la
 * misura che aiuta a leggere). */
int motore_carta(motore_t *m, const char *chiave, size_t klen,
                 motore_carta_t *out)
{
    if (!out)
        return MOTORE_ERR_MEMORIA;
    memset(out, 0, sizeof *out);
    int r_g = ripara(m);                 /* un controllo solo [guasto] */
    if (r_g != MOTORE_OK)
        return r_g;

    out->stato = MOTORE_CARTA_ASSENTE;
    out->bloom = bloom_contiene(m, chiave, klen) ? 1 : 0;

    int trovata = 0;
    size_t idx = trova_slot(m, calcolo_hash(chiave, klen), chiave, klen,
                            &trovata);
    if (!trovata)
        return MOTORE_OK;                /* assente: la diagnosi e' questa */
    if (m->slot[idx].id1 == SLOT_TOMBSTONE)
        return MOTORE_OK;                /* sepolta: assente, per tutti    */

    size_t id = (size_t)m->slot[idx].id1 - 1;
    if (m->voci[id].off1 == VOCE_MORTA)
        return MOTORE_OK;                /* morta: la voce non ha record   */

    size_t off = (size_t)m->voci[id].off1 - 1;
    const uint8_t *e = m->data + off;
    uint32_t ttl  = leggi_u32(e + 12);
    uint32_t nato = leggi_u32(e + 16) & ~MORTA_BIT;

    out->nato        = nato;
    out->ttl         = ttl;
    out->scadenza    = ttl == 0 ? 0u : nato + ttl;
    out->chiave_len  = leggi_u32(e + 4);
    out->valore_len  = leggi_u32(e + 8);
    out->byte_record = (size_t)DIM_HEADER + out->chiave_len + out->valore_len;
    out->ordinata    = off < m->ordinato_fino ? 1 : 0;
    out->firma       = m->voci[id].gram_cnt > 0 ? 1 : 0;
    out->byte_firma  = (size_t)m->voci[id].gram_cnt * sizeof(uint32_t);

    size_t vivi = m->usato > m->spazzatura ? m->usato - m->spazzatura : 0;
    out->arena_mille = vivi ? (out->byte_record * 1000u) / vivi : 0;

    out->stato = (ttl != 0 && (uint32_t)(m->adesso - nato) >= ttl)
        ? MOTORE_CARTA_SCADUTA : MOTORE_CARTA_VIVA;
    return MOTORE_OK;
}

int motore_del(motore_t *m, const char *chiave, size_t klen)
{
    int r_g = ripara(m);                 /* un controllo solo [guasto] */
    if (r_g != MOTORE_OK)
        return r_g;
    int trovata;
    size_t idx = trova_slot(m, calcolo_hash(chiave, klen), chiave, klen, &trovata);
    if (!trovata)
        return MOTORE_ERR_MANCA;
    size_t id = (size_t)m->slot[idx].id1 - 1;
    if (m->voci[id].off1 == VOCE_MORTA)
        return MOTORE_ERR_MANCA;         /* gia' scaduta per conto suo */
    muore(m, id);
    m->slot[idx].id1 = SLOT_TOMBSTONE;
    m->n_tomb++;
    return MOTORE_OK;
}

void motore_avanza(motore_t *m, uint32_t adesso)
{
    if (ripara(m) != MOTORE_OK)          /* l'anello legge le voci:
                                          * stantie, sparerebbe a id
                                          * che non rispondono piu'    */
        return;
    if (adesso < m->adesso)
        return;                          /* l'orologio non torna indietro */
    while (m->adesso < adesso) {
        m->adesso++;
        uint32_t t = m->adesso;
        uint32_t cella = t & (N_TICK - 1);
        uint32_t n1 = m->ruota_testa[cella];
        uint32_t prev1 = 0;
        while (n1 != 0) {
            ruota_nodo_t *nodo = &m->ruota_pool[n1 - 1];
            uint32_t next1 = nodo->prox;
            uint32_t id = nodo->id;
            int uccidi = 0, butta = 0;

            if (m->voci[id].off1 == VOCE_MORTA) {
                butta = 1;                    /* voce morta altrove    */
            } else {
                const uint8_t *e = m->data + m->voci[id].off1 - 1;
                uint32_t ttl  = leggi_u32(e + 12);
                uint32_t nato = leggi_u32(e + 16) & ~MORTA_BIT;
                if (ttl != 0 && (uint32_t)(t - nato) >= ttl)
                    uccidi = butta = 1;       /* scade ORA, sul serio  */
                else if (ttl == 0)
                    butta = 1;                /* [I15] promossa: la
                                               * prenotazione non ha piu'
                                               * senso. Si sgancia il nodo
                                               * e la voce NON si tocca:
                                               * senza questo, ogni
                                               * promozione lascerebbe un
                                               * nodo morto nell'anello
                                               * per sempre. */
            }
            if (uccidi) {
                muore(m, id);                 /* l'unica morte [I3]    */
                m->scadute_batch++;
            }
            if (butta) {                      /* sgancio del nodo      */
                if (prev1 == 0)
                    m->ruota_testa[cella] = next1;
                else
                    m->ruota_pool[prev1 - 1].prox = next1;
            } else {
                prev1 = n1;                   /* vive: gira di nuovo  */
            }
            n1 = next1;
        }
    }
}

uint32_t motore_adesso(const motore_t *m) { return m->adesso; }

/* [I13] il tick che il file dichiarava (0 = PDB1, o motore nato vuoto).
 * Non e' una seconda verita' sull'orologio: e' la memoria di cosa il
 * disco diceva, cosi' chi apre puo' dichiararlo invece di indovinarlo */
uint32_t motore_tick_salvato(const motore_t *m) { return m->tick_salvato; }

int motore_presente(motore_t *m, const char *chiave, size_t klen)
{
    if (ripara(m) != MOTORE_OK)          /* un bloom stantio potrebbe
                                          * dire "no" a un vivo: il "no"
                                          * e' certo solo colla certezza.
                                          * Su guasto irrisanabile si dice
                                          * "probabilmente": falso
                                          * positivo, mai [I9] rotto    */
        return 1;
    return bloom_contiene(m, chiave, klen);
}

/* ------------------------------------------------- la compattazione */

/* qsort senza contesto portabile: single-thread dichiarato */
static const motore_t *g_m_per_confronto;

/* una sopravvissuta in viaggio: dove sta oggi, e il calore da riportarle */
typedef struct { uint32_t off, tocchi, ultimo; } superstite_t;

static int cmp_off_chiave(const void *pa, const void *pb)
{
    uint32_t oa = ((const superstite_t *)pa)->off;
    uint32_t ob = ((const superstite_t *)pb)->off;
    const uint8_t *ea = g_m_per_confronto->data + oa;
    const uint8_t *eb = g_m_per_confronto->data + ob;
    uint32_t la = leggi_u32(ea + 4), lb = leggi_u32(eb + 4);
    size_t n = la < lb ? la : lb;
    int c = memcmp(ea + DIM_HEADER, eb + DIM_HEADER, n);
    if (c)
        return c;
    return (la > lb) - (la < lb);
}

/*
 * LA COMPAATTAZIONE CHE IMPARA: butta la spazzatura (fisica del file
 * 3) e ORDINA l'arena per chiave (geometria del merge LSM). Il recinto
 * nasce qui — solo l'ordine puo' essere campionato. E [I7] fa il
 * resto: un'entry sopravvissuta e' LA corrente della sua chiave.
 *
 * IL CALORE VIAGGIA [I14]. POST MORTEM (26-12): deriva_db rifa' la tabella
 * delle voci dall'arena, e il calore nell'arena non c'e'. Ogni voce
 * rinasceva con un tocco, quindi un `salva` con un byte da buttare negava la
 * promozione [I15] e livellava la classifica della fame proprio mentre
 * serviva. E' l'unico derivato che non si ricostruisce: si porta. Lo si
 * legge per CHIAVE prima dello scambio, e lo si rimette dopo. (Se la deriva
 * cade per memoria il calore si perde, come a un riavvio.)
 */
int motore_compatta(motore_t *m)
{
    int r_g = ripara(m);                 /* un controllo solo [guasto]:
                                          * offsets si stima su n_entry,
                                          * e un n_entry stantio e' una
                                          * stima bugiarda             */
    if (r_g != MOTORE_OK)
        return r_g;
    superstite_t *sup = malloc((m->n_entry + 1) * sizeof *sup);
    if (!sup)
        return MOTORE_ERR_MEMORIA;

    size_t vive = 0, off = 0;
    while (off < m->usato) {
        const uint8_t *e = m->data + off;
        size_t dim = entry_dim(e);
        if (!entry_morta(e)) {
            if (!entry_scaduta(m, e)) {
                superstite_t *q = &sup[vive++];
                int trovata;
                size_t idx = trova_slot(m, leggi_u32(e),
                                        (const char *)(e + DIM_HEADER),
                                        leggi_u32(e + 4), &trovata);
                q->off    = (uint32_t)off;
                q->tocchi = 1;
                q->ultimo = m->adesso;
                if (trovata) {
                    const voce_t *v = &m->voci[m->slot[idx].id1 - 1];
                    q->tocchi = v->tocchi;
                    q->ultimo = v->ultimo;
                }
            }
        }
        off += dim;
    }

    uint8_t *nuovo = malloc(m->capacita);
    if (!nuovo)
        { free(sup); return MOTORE_ERR_MEMORIA; }

    g_m_per_confronto = m;
    qsort(sup, vive, sizeof *sup, cmp_off_chiave);
    g_m_per_confronto = NULL;

    size_t nu = 0;
    for (size_t i = 0; i < vive; i++) {
        const uint8_t *e = m->data + sup[i].off;
        size_t dim = entry_dim(e);
        memcpy(nuovo + nu, e, dim);      /* i byte viaggiano col CRC   */
        nu += dim;
    }

    free(m->data);
    m->data = nuovo;
    m->usato = nu;
    m->spazzatura = 0;
    m->n_tomb = 0;
    m->ordinato_fino = nu;               /* l'arena intera e' ordinata */

    if (bloom_ridimensiona(m, 10 * (vive ? vive : 1024)) != MOTORE_OK)
        { free(sup);
          m->guasto = 1;          /* lo swap e' avvenuto: i derivati
                                   * non tornano, si dichiara e si
                                   * guarisce alla prossima porta     */
          return MOTORE_ERR_MEMORIA; }
    if (deriva_db(m) != MOTORE_OK)
        { free(sup);
          m->guasto = 1;
          return MOTORE_ERR_MEMORIA; }
    /* la deriva cammina l'arena nuova in ordine e da' gli id in fila: la
     * voce i-esima e' la sopravvissuta i-esima */
    for (size_t i = 0; i < vive && i < m->n_voci; i++) {
        m->voci[i].tocchi = sup[i].tocchi;
        m->voci[i].ultimo = sup[i].ultimo;
    }
    free(sup);
    costruisci_recinto(m);
    return MOTORE_OK;
}

/* ------------------------------------------------------ persistenza */

enum { E_VALIDA = 0, E_SCARTA = 1, E_STOP = -1 };

static int valida_entry(const uint8_t *e, size_t restanti, uint32_t adesso,
                        size_t *dim)
{
    if (restanti < DIM_HEADER)
        return E_STOP;
    uint32_t kl = leggi_u32(e + 4);
    uint32_t vl = leggi_u32(e + 8);
    size_t corpo = restanti - DIM_HEADER;
    if (kl > corpo || vl > corpo - (size_t)kl)
        return E_STOP;

    uint32_t s = crc32_inizio();
    s = crc32_aggiorna(s, e, 20);
    s = crc32_aggiorna(s, e + DIM_HEADER, (size_t)kl + vl);
    if (crc32_fine(s) != leggi_u32(e + 20))
        return E_STOP;                    /* da qui non ci si fida [I5] */

    *dim = DIM_HEADER + (size_t)kl + vl;
    uint32_t ttl  = leggi_u32(e + 12);
    uint32_t nato = leggi_u32(e + 16) & ~MORTA_BIT;
    if (entry_morta(e))
        return E_SCARTA;
    if (ttl != 0 && (uint32_t)(adesso - nato) >= ttl)
        return E_SCARTA;                  /* gia' scaduta: sepolta qui */
    return E_VALIDA;
}

int motore_salva(motore_t *m, const char *nome)
{
    if (m->spazzatura > 0 || m->n_tomb > 0)
        if (motore_compatta(m) != MOTORE_OK)
            return MOTORE_ERR_MEMORIA;

    /* [I12] tutto o nulla: prima in <nome>.tmp, poi UNA mossa sola.
     * Il fwrite diretto in "wb" bruciava meta' bersaglio alla volta */
    size_t nlun = strlen(nome);
    char *nometmp = malloc(nlun + 8);
    if (!nometmp)
        return MOTORE_ERR_MEMORIA;
    memcpy(nometmp, nome, nlun);        /* regola sola: nome + ".tmp" */
    memcpy(nometmp + nlun, ".tmp", 5);

    FILE *f = fopen(nometmp, "wb");
    if (!f) {
        free(nometmp);
        return MOTORE_ERR_IO;
    }

    /* [I13] header v2: la MAGIA dice la versione, il quarto u32 e' il
     * tick con cui questo snapshot e' stato scritto. Il chiamante
     * riaprendo chiedera' un tick suo; il motore partira' dal piu'
     * avanzato dei due, e mai indietro */
    uint8_t header[HEADER_V2];
    memcpy(header, MAGIA_V2, 4);
    scrivi_u32(header + 4, FORMATO_VERSIONE);
    scrivi_u32(header + 8, (uint32_t)m->n_entry);
    scrivi_u32(header + 12, m->adesso);

    if (fwrite(header, 1, sizeof header, f) != sizeof header ||
        fwrite(m->data, 1, m->usato, f) != m->usato) {
        fclose(f);
        remove(nometmp);            /* la tmp muore, il bersaglio non sa */
        free(nometmp);
        return MOTORE_ERR_IO;
    }
    /* il trittico ridotto del [W2]: fflush consegna al kernel,
     * sincronizza al disco. Senza, il rename prometterebbe un file
     * che un calo di corrente non ha mai visto */
    if (fflush(f) != 0 || sincronizza(fileno_di(f)) != 0) {
        fclose(f);
        remove(nometmp);
        free(nometmp);
        return MOTORE_ERR_IO;
    }
    if (fclose(f) != 0) {
        remove(nometmp);
        free(nometmp);
        return MOTORE_ERR_IO;
    }

#ifdef _WIN32
    /* il lettore che tiene il file senza FILE_SHARE_DELETE (l'hook
     * pre_agent e' esattamente quello) blocca la sostituzione: si
     * ripensa per un tempo contato, poi l'errore dichiarato */
    int sostituito = 0;
    for (int i = 0; i < 50 && !sostituito; i++) {
        if (MoveFileExA(nometmp, nome,
                       MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
            sostituito = 1;
        else
            Sleep(10);
    }
    if (!sostituito) {
        remove(nometmp);
        free(nometmp);
        return MOTORE_ERR_IO;
    }
#else
    if (rename(nometmp, nome) != 0) {
        remove(nometmp);
        free(nometmp);
        return MOTORE_ERR_IO;
    }
#endif
    free(nometmp);
    return MOTORE_OK;
}

/* ------------------------------------------- [PA] l'archivio .ddbp */

/* [PA3] la catena di integrita' di un archivio, UNA funzione sola:
 * loader e unpack la chiamano (due porte, una verifica). Controlla
 * magia, versione del formato, sigillo del manifesto (sha256 dei primi
 * 68 byte), dimensione esatta del file e sha256 del payload. 0 =
 * archivio valido; -1 = manomesso o non un archivio. Gli output sono
 * scritti solo sul valido. */
static int verifica_archivio(const uint8_t *raw, size_t dim,
                             uint32_t *tick_file, uint32_t *dichiara,
                             size_t *payload_off, size_t *payload_dim)
{
    if (dim < DDBP_HEADER)
        return -1;
    if (memcmp(raw, MAGIA_DDBP, 4) != 0)
        return -1;
    if (leggi_u32_le(raw + 4) != DDBP_VERSIONE)
        return -1;
    uint8_t sigillo[32];
    sha256_una_tantum(raw, DDBP_SIGILLO_OFF, sigillo);
    if (memcmp(sigillo, raw + DDBP_SIGILLO_OFF, 32) != 0)
        return -1;                   /* manifesto manomesso */
    uint32_t pdim = leggi_u32_le(raw + 32);
    if ((uint64_t)DDBP_HEADER + pdim != (uint64_t)dim)
        return -1;                   /* byte in piu' o in meno */
    uint8_t digest[32];
    sha256_una_tantum(raw + DDBP_HEADER, pdim, digest);
    if (memcmp(digest, raw + 36, 32) != 0)
        return -1;                   /* payload manomesso */
    if (tick_file)
        *tick_file = leggi_u32_le(raw + 24);
    if (dichiara)
        *dichiara = leggi_u32_le(raw + 28);
    if (payload_off)
        *payload_off = DDBP_HEADER;
    if (payload_dim)
        *payload_dim = pdim;
    return 0;
}

/* pack: il motore impacchetta la PROPRIA memoria. [PA2] la
 * «compattazione» e' motore_compatta (solo vive, ordine canonico di
 * chiave) — non una compressione byte-level: il compressore scritto a
 * mano resta nell'obitorio col motivo scritto (preregistrazione-pack).
 * [PA1] deterministico: nessun timestamp da muro, campi LE espliciti,
 * payload = byte dell'arena compattata. [I12] tmp + trittico [W2] +
 * una mossa; sovrascrive atomicamente un archivio esistente (e' un
 * derivato, come lo snapshot che salva sovrascrive il db). */
int motore_pack(motore_t *m, const char *nome, motore_archivio_t *out)
{
    crc_init();
    if (motore_compatta(m) != MOTORE_OK)
        return MOTORE_ERR_MEMORIA;

    /* il conto delle vive si legge dall'arena (la verita' [I1]), non
     * da un contatore derivato: una passeggiata, zero allocazioni */
    size_t vive = 0, off = 0;
    while (off < m->usato) {
        vive++;
        off += entry_dim(m->data + off);
    }

    size_t nlun = strlen(nome);
    char *nometmp = malloc(nlun + 8);
    if (!nometmp)
        return MOTORE_ERR_MEMORIA;
    memcpy(nometmp, nome, nlun);        /* regola sola: nome + ".tmp" */
    memcpy(nometmp + nlun, ".tmp", 5);

    FILE *f = fopen(nometmp, "wb");
    if (!f) {
        free(nometmp);
        return MOTORE_ERR_IO;
    }

    /* il manifesto [PA1]: u32 little-endian ESPLICITI, versione del
     * motore dalla fonte sola (MOTORE_VERSIONE, controllata dalla CI
     * contro VERSION), nessuna data da muro */
    uint8_t header[DDBP_HEADER];
    memset(header, 0, sizeof header);
    memcpy(header, MAGIA_DDBP, 4);
    scrivi_u32_le(header + 4, DDBP_VERSIONE);
    size_t vl = strlen(MOTORE_VERSIONE);
    if (vl > DDBP_VERSIONE_MOTORE_DIM)
        vl = DDBP_VERSIONE_MOTORE_DIM;
    memcpy(header + DDBP_VERSIONE_MOTORE_OFF, MOTORE_VERSIONE, vl);
    scrivi_u32_le(header + 24, m->adesso);
    scrivi_u32_le(header + 28, (uint32_t)vive);
    scrivi_u32_le(header + 32, (uint32_t)m->usato);
    sha256_una_tantum(m->data, m->usato, header + 36);
    sha256_una_tantum(header, DDBP_SIGILLO_OFF, header + DDBP_SIGILLO_OFF);

    if (fwrite(header, 1, sizeof header, f) != sizeof header ||
        fwrite(m->data, 1, m->usato, f) != m->usato) {
        fclose(f);
        remove(nometmp);
        free(nometmp);
        return MOTORE_ERR_IO;
    }
    /* il trittico ridotto del [W2]: fflush consegna al kernel,
     * sincronizza al disco */
    if (fflush(f) != 0 || sincronizza(fileno_di(f)) != 0) {
        fclose(f);
        remove(nometmp);
        free(nometmp);
        return MOTORE_ERR_IO;
    }
    if (fclose(f) != 0) {
        remove(nometmp);
        free(nometmp);
        return MOTORE_ERR_IO;
    }

#ifdef _WIN32
    int sostituito = 0;
    for (int i = 0; i < 50 && !sostituito; i++) {
        if (MoveFileExA(nometmp, nome,
                       MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
            sostituito = 1;
        else
            Sleep(10);
    }
    if (!sostituito) {
        remove(nometmp);
        free(nometmp);
        return MOTORE_ERR_IO;
    }
#else
    if (rename(nometmp, nome) != 0) {
        remove(nometmp);
        free(nometmp);
        return MOTORE_ERR_IO;
    }
#endif
    if (out) {
        out->tick = m->adesso;
        out->voci = vive;
        out->byte_payload = m->usato;
        memcpy(out->sha256, header + 36, 32);
    }
    free(nometmp);
    return MOTORE_OK;
}

/* unpack: verifica l'archivio (tutta la catena [PA3]) e crea un file
 * db NUOVO in PDB2 nativo. [PA4] rifiuta la destinazione esistente
 * (MOTORE_ERR_ESISTE, senza toccarla di un byte) e l'archivio
 * manomesso (MOTORE_ERR_FORMATO). [PA5] tick = max(richiesto, file).
 * Scrive solo i record validi al tick efficace — lo stesso filtro del
 * loader — verbatim e nell'ordine del payload (canonico). atomicita':
 * <dest>.tmp + trittico + una mossa, con ri-controllo della
 * destinazione; su Windows la mossa SENZA replace fallisce se la
 * destinazione e' comparsa nel frattempo, su POSIX il ri-controllo
 * restringe la finestra (il lucchetto lo trattiene il layer: qui il
 * motore non sa di lock). */
int motore_unpack(const char *archivio, const char *destinazione,
                  uint32_t adesso, size_t *scartate, motore_archivio_t *out)
{
    crc_init();
    FILE *f = fopen(archivio, "rb");
    if (!f)
        return MOTORE_ERR_IO;
    if (fseek(f, 0, SEEK_END) != 0)
        { fclose(f); return MOTORE_ERR_IO; }
    long dim_file = ftell(f);
    if (dim_file < 0)
        { fclose(f); return MOTORE_ERR_IO; }
    rewind(f);
    uint8_t *raw = malloc((size_t)dim_file ? (size_t)dim_file : 1);
    if (!raw)
        { fclose(f); return MOTORE_ERR_MEMORIA; }
    if (fread(raw, 1, (size_t)dim_file, f) != (size_t)dim_file)
        { free(raw); fclose(f); return MOTORE_ERR_IO; }
    fclose(f);

    uint32_t tick_file = 0, dich = 0;
    size_t poff = 0, pdim = 0;
    if (verifica_archivio(raw, (size_t)dim_file, &tick_file, &dich,
                          &poff, &pdim) != 0) {
        free(raw);
        return MOTORE_ERR_FORMATO;
    }
    (void)dich;   /* il conteggio dichiarato si confronta col validato
                   * dal loader che riaprira' il file: qui si scrive
                   * cio' che la validazione ha davvero accettato */

    /* [PA4] la destinazione non deve esistere */
    FILE *gia = fopen(destinazione, "rb");
    if (gia) {
        fclose(gia);
        free(raw);
        return MOTORE_ERR_ESISTE;
    }

    /* [PA5][I13] il piu' avanzato fra il tick richiesto e quello del
     * file, e lo si dichiara */
    uint32_t adesso_eff = adesso;
    if (tick_file > adesso) {
        fprintf(stderr, "[motore] l'archivio dichiara tick %u, il "
               "chiamante chiede %u: parto da %u [I13]\n",
               tick_file, adesso, tick_file);
        adesso_eff = tick_file;
    }

    /* PASSO 1: valida e conta (lo stesso filtro del loader) */
    const uint8_t *dati = raw + poff;
    size_t size = pdim;
    size_t off = 0, vive = 0, scartate_n = 0;
    int fermati = 0;
    while (off < size) {
        size_t de;
        int esito = valida_entry(dati + off, size - off, adesso_eff, &de);
        if (esito == E_STOP) {
            fermati = 1;
            break;
        }
        if (esito == E_VALIDA)
            vive++;
        else
            scartate_n++;
        off += de;
    }
    if (fermati) {
        /* sha intatto ma record non valido: il pack non lo scriverebbe
         * mai; e' un bug o una manomissione che la catena non copre —
         * si rifiuta invece di scrivere un db parziale in silenzio */
        free(raw);
        return MOTORE_ERR_FORMATO;
    }

    /* PASSO 2: componi il PDB2 in <dest>.tmp ([I12]) */
    size_t nlun = strlen(destinazione);
    char *nometmp = malloc(nlun + 8);
    if (!nometmp)
        { free(raw); return MOTORE_ERR_MEMORIA; }
    memcpy(nometmp, destinazione, nlun);
    memcpy(nometmp + nlun, ".tmp", 5);

    FILE *g = fopen(nometmp, "wb");
    if (!g) {
        free(nometmp);
        free(raw);
        return MOTORE_ERR_IO;
    }
    uint8_t header[HEADER_V2];
    memcpy(header, MAGIA_V2, 4);
    scrivi_u32(header + 4, FORMATO_VERSIONE);
    scrivi_u32(header + 8, (uint32_t)vive);
    scrivi_u32(header + 12, adesso_eff);

    int rotto = 0;
    if (fwrite(header, 1, sizeof header, g) != sizeof header)
        rotto = 1;
    off = 0;
    while (!rotto && off < size) {
        size_t de = 0;
        int esito = valida_entry(dati + off, size - off, adesso_eff, &de);
        if (esito == E_STOP)
            break;               /* impossibile dopo il passo 1: difesa */
        if (esito == E_VALIDA &&
            fwrite(dati + off, 1, de, g) != de)
            rotto = 1;
        off += de;
    }
    if (!rotto && (fflush(g) != 0 || sincronizza(fileno_di(g)) != 0))
        rotto = 1;
    if (fclose(g) != 0)
        rotto = 1;
    if (rotto) {
        remove(nometmp);
        free(nometmp);
        free(raw);
        return MOTORE_ERR_IO;
    }

    /* [PA4] ri-controllo: la destinazione non deve essere comparsa */
    gia = fopen(destinazione, "rb");
    if (gia) {
        fclose(gia);
        remove(nometmp);
        free(nometmp);
        free(raw);
        return MOTORE_ERR_ESISTE;
    }
#ifdef _WIN32
    /* senza REPLACE_EXISTING: se e' comparsa nel frattempo, fallisce */
    if (!MoveFileExA(nometmp, destinazione, MOVEFILE_WRITE_THROUGH)) {
        remove(nometmp);
        free(nometmp);
        free(raw);
        return MOTORE_ERR_IO;
    }
#else
    if (rename(nometmp, destinazione) != 0) {
        remove(nometmp);
        free(nometmp);
        free(raw);
        return MOTORE_ERR_IO;
    }
#endif
    if (scartate)
        *scartate = scartate_n;
    if (out) {
        out->tick = adesso_eff;
        out->voci = vive;
        out->byte_payload = pdim;
        memcpy(out->sha256, raw + 36, 32);
    }
    free(nometmp);
    free(raw);
    return MOTORE_OK;
}

/* e' gia' tutto in ordine? (file del decimo: no; del motore: si') */
static int arena_gia_ordinata(const motore_t *m)
{
    const uint8_t *prev = NULL;
    size_t off = 0;
    while (off < m->usato) {
        const uint8_t *e = m->data + off;
        if (prev && confronta_chiave(prev, (const char *)e + DIM_HEADER,
                                     leggi_u32(e + 4)) >= 0)
            return 0;
        prev = e;
        off += entry_dim(e);
    }
    return 1;
}

motore_t *motore_apri_da(const char *nome, uint32_t adesso, size_t *scartate)
{
    crc_init();
    FILE *f = fopen(nome, "rb");
    if (!f)
        return NULL;
    if (fseek(f, 0, SEEK_END) != 0)
        { fclose(f); return NULL; }
    long dim_file = ftell(f);
    if (dim_file < (long)(sizeof MAGIA_V1 + 8))
        { fclose(f); return NULL; }
    rewind(f);

    uint8_t *raw = malloc((size_t)dim_file);
    if (!raw)
        { fclose(f); return NULL; }
    if (fread(raw, 1, (size_t)dim_file, f) != (size_t)dim_file)
        { free(raw); fclose(f); return NULL; }
    fclose(f);

    /* [I13][PA8] quale formato e' questo? Il file si dichiara con la
     * MAGIA. Il tick c'e' solo dal v2 e dal DDBP; il v1 si legge
     * ancora, e chi lo apre lo deve sapere (motore_tick_salvato()=0).
     * Il formato su disco e' un contratto: il loader legge TUTTE le
     * versioni che esistono, non solo l'ultima. */
    size_t header_dim;
    uint32_t tick_file = 0;
    uint32_t dichiara = 0;
    if (memcmp(raw, MAGIA_V2, 4) == 0) {
        if (dim_file < (long)HEADER_V2) { free(raw); return NULL; }
        header_dim = HEADER_V2;
        tick_file  = leggi_u32(raw + 12);
        if (leggi_u32(raw + 4) != FORMATO_VERSIONE)
            { free(raw); return NULL; }
        dichiara = leggi_u32(raw + 8);
    } else if (memcmp(raw, MAGIA_V1, 4) == 0) {
        header_dim = HEADER_V1;
        if (leggi_u32(raw + 4) != FORMATO_VERSIONE)
            { free(raw); return NULL; }
        dichiara = leggi_u32(raw + 8);
    } else if (memcmp(raw, MAGIA_DDBP, 4) == 0) {
        /* [PA3] l'archivio: tutta la catena di integrita' PRIMA di
         * fidarsi di un byte. Un archivio manomesso non e' un db
         * parziale: e' rifiutato intero, ad alta voce. */
        size_t poff = 0, pdim = 0;
        if (verifica_archivio(raw, (size_t)dim_file, &tick_file,
                              &dichiara, &poff, &pdim) != 0) {
            fprintf(stderr, "[motore] archivio DDBP rifiutato: catena "
                   "di integrita' rotta (magia, versione, sigillo o "
                   "sha256 del payload) [PA3]\n");
            free(raw);
            return NULL;
        }
        header_dim = poff;
        /* la versione del motore e' diagnostica, non un refusal: la
         * portabilita' fra versioni e' il punto dell'archivio */
        uint8_t attesa[DDBP_VERSIONE_MOTORE_DIM];
        memset(attesa, 0, sizeof attesa);
        size_t vl = strlen(MOTORE_VERSIONE);
        if (vl > sizeof attesa)
            vl = sizeof attesa;
        memcpy(attesa, MOTORE_VERSIONE, vl);
        if (memcmp(raw + DDBP_VERSIONE_MOTORE_OFF, attesa,
                   sizeof attesa) != 0)
            fprintf(stderr, "[motore] archivio scritto dal motore %.16s, "
                   "questo e' %s: si apre lo stesso (diagnostica) [PA8]\n",
                   raw + DDBP_VERSIONE_MOTORE_OFF, MOTORE_VERSIONE);
    } else {
        free(raw);
        return NULL;
    }

    /* [I13] la regola: si parte dal piu' avanzato dei due tick, e si
     * dice cosa si e' fatto. Un file che dichiara un tempo che il
     * chiamante non conosce non e' un file rotto: e' un file a cui il
     * chiamante deve credere, altrimenti le voci nate sopra la sua
     * partenza sembrano nate nel futuro e il loro `adesso - nato` va
     * in wrap (e' la decadenza che falsifica tutto, non un dettaglio) */
    uint32_t adesso_eff = adesso;
    if (tick_file > adesso) {
        fprintf(stderr, "[motore] il file dichiara tick %u, il chiamante "
               "chiede %u: parto da %u [I13]\n", tick_file, adesso, tick_file);
        adesso_eff = tick_file;
    }

    const uint8_t *dati = raw + header_dim;
    size_t size = (size_t)dim_file - header_dim;

    /* PASSO 1: valida e conta */
    size_t off = 0, vive = 0, scartate_n = 0, fermati_a = 0, validi = 0;
    int fermati = 0;
    while (off < size) {
        size_t dim;
        int esito = valida_entry(dati + off, size - off, adesso_eff, &dim);
        if (esito == E_STOP) {
            fermati = 1;
            fermati_a = off;
            break;
        }
        if (esito == E_VALIDA) {
            vive++;
            validi += dim;                    /* l'arena va DOTATA        */
        } else {
            scartate_n++;
        }
        off += dim;
    }
    if (fermati)
        fprintf(stderr, "[motore] validazione ferma a offset %zu (di %zu): "
               "troncata o CRC, ignoro %zu byte di coda [I5]\n",
               fermati_a, size, size - fermati_a);
    if (dichiara != vive)
        fprintf(stderr, "[motore] header dichiarava %u, validate %zu: "
               "mi fido della validazione\n", dichiara, vive);

    /* PASSO 2: copia e deriva */
    motore_t *m = alloca_motore(vive ? vive : VOCI_INIZIALI);
    if (!m)
        { free(raw); return NULL; }
    m->adesso = adesso_eff;          /* [I13] mai indietro dal file */
    m->tick_salvato = tick_file;     /* e lo si dichiara al chiamante */

    /* il conteggio del passo 1 dota l'arena PRIMA del memcpy: senza
     * questo il buffer da 64 KB riceverebbe megabyte (il bug del
     * warning 'prossima_potenza mai usata') */
    if (assicura_spazio(m, validi ? validi : CAPACITA_MIN) != MOTORE_OK)
        { free(raw); motore_chiudi(m); return NULL; }

    if (bloom_ridimensiona(m, 10 * (vive ? vive : 1024)) != MOTORE_OK)
        { free(raw); motore_chiudi(m); return NULL; }

    size_t nu = 0;
    off = 0;
    while (off < size) {
        size_t dim;
        int esito = valida_entry(dati + off, size - off, adesso_eff, &dim);
        if (esito == E_STOP)
            break;
        if (esito == E_VALIDA) {
            memcpy(m->data + nu, dati + off, dim);
            /* derivo fallita = ENOMEM a meta' ricostruzione: meglio
             * meno dati che un motore incoerente */
            if (derivo(m, nu, 0) != MOTORE_OK)
                { free(raw); motore_chiudi(m); return NULL; }
            nu += dim;
        }
        off += dim;
    }

    free(raw);
    m->usato = nu;
    m->n_tomb = 0;

    /* il file di un motore e' ordinato (per costruzione): il recinto
     * risorge gratis. Un file del decimo file non lo e': la passeggiata
     * restera' di bytes, onesta */
    if (nu > 0 && arena_gia_ordinata(m)) {
        m->ordinato_fino = nu;
        costruisci_recinto(m);
    }

    if (scartate)
        *scartate = scartate_n;
    return m;
}

/* L'ORDINE A PARITA' DI CONFIDENZA E' IL CONTENUTO, NON IL LAYOUT.
 * I candidati si raccolgono banco per banco, catena per catena: l'ordine in
 * cui arrivano dipende da come i bucket hanno distribuito le voci, cioe' da un
 * derivato. Senza una regola esplicita, a Jaccard uguale vince il primo
 * arrivato — e allora cambiare la taglia dell'indice (o ricaricare un file)
 * cambierebbe il top-k. La regola: a parita' vince la chiave MINORE, confronto
 * per byte e poi per lunghezza. E' una funzione del contenuto e nient'altro. */
static int chiave_precede(const uint8_t *a, size_t la,
                          const uint8_t *b, size_t lb)
{
    size_t n = la < lb ? la : lb;
    int c = memcmp(a, b, n);
    if (c != 0)
        return c < 0;
    return la < lb;
}

/* ------------------------------------------------------- chiedi (LSH) */

size_t motore_chiedi(motore_t *m, const char *query, size_t qlen,
                     size_t k, motore_risposta_t out[], size_t *n_candidati)
{
    if (ripara(m) != MOTORE_OK)          /* l'indice semantico e'
                                          * derivato puro: stantio,
                                          * risponde a vanvera        */
        return 0;
    if (k > TOPLIM)
        k = TOPLIM;
    if (k == 0)
        return 0;
    if (n_candidati)
        *n_candidati = 0;

    int trovata;
    size_t idx = trova_slot(m, calcolo_hash(query, qlen), query, qlen, &trovata);
    if (trovata) {
        size_t id = (size_t)m->slot[idx].id1 - 1;
        const uint8_t *e = m->data + m->voci[id].off1 - 1;
        uint32_t ttl  = leggi_u32(e + 12);
        uint32_t nato = leggi_u32(e + 16) & ~MORTA_BIT;
        if (ttl != 0 && (uint32_t)(m->adesso - nato) >= ttl) {
            muore(m, id);                 /* l'esatto non mente [I6]   */
        } else {
            out[0].chiave     = e + DIM_HEADER;
            out[0].chiave_len = leggi_u32(e + 4);
            out[0].valore     = e + DIM_HEADER + out[0].chiave_len;
            out[0].valore_len = leggi_u32(e + 8);
            out[0].confidenza = 1.0;
            tocca(m, id);             /* [I14] anche la domanda esatta */
            return 1;
        }
    }

    uint32_t grammi[MAX_GRAMMI];
    uint32_t ng = costruisci_grammi(grammi, query, qlen);
    if (ng == 0)
        return 0;

    uint32_t firma[N_BANKS];
    firma_di_grammi(firma, grammi, ng);

    m->marca++;
    static uint32_t cand[MAX_CANDIDATI];
    uint32_t n_cand = 0;
    for (uint32_t b = 0; b < N_BANKS; b++) {
        size_t bh = firma[b] & (((size_t)1 << m->bucket_bn) - 1);
        for (uint32_t e = m->testa[b][bh]; e != 0;
             e = m->prossimo[b][e - 1]) {
            uint32_t c = e - 1;
            if (m->visto[c] == m->marca)
                continue;
            m->visto[c] = m->marca;
            if (n_cand < MAX_CANDIDATI)
                cand[n_cand++] = c;
        }
    }
    if (n_candidati)
        *n_candidati = n_cand;
    if (n_cand == 0)
        return 0;

    size_t n_ris = 0;
    for (uint32_t c = 0; c < n_cand; c++) {
        uint32_t id = cand[c];
        if (m->voci[id].off1 == VOCE_MORTA)
            continue;                    /* un morto tace [I6]         */
        const uint8_t *e = m->data + m->voci[id].off1 - 1;
        uint32_t ttl  = leggi_u32(e + 12);
        uint32_t nato = leggi_u32(e + 16) & ~MORTA_BIT;
        if (ttl != 0 && (uint32_t)(m->adesso - nato) >= ttl) {
            muore(m, id);                 /* scade al ranking [I3][T8] */
            continue;
        }
        double j = jaccard(grammi, ng,
                           m->gram_arena + m->voci[id].gram_off,
                           m->voci[id].gram_cnt);
        /* ZERO GRAMMI IN COMUNE NON E' UN CANDIDATO: e' una collisione di
         * bucket. Il 18-12 il gate prova-indice.py l'ha pescato — con
         * l'indice piccolo le risposte contenevano una chiave con
         * confidenza 0,000 che con l'indice grande non c'era: un derivato
         * che parla nei risultati. [M4]: senza candidati si torna vuoto, non
         * si inventa una risposta a zero. */
        if (j <= 0.0)
            continue;
        const uint8_t *kq = e + DIM_HEADER;
        size_t kq_len = leggi_u32(e + 4);
        /* entra se batte l'ultimo, o se pareggia e la sua chiave e' minore */
        if (n_ris >= k
            && (j < out[k - 1].confidenza
                || (j == out[k - 1].confidenza
                    && !chiave_precede(kq, kq_len, out[k - 1].chiave,
                                       out[k - 1].chiave_len))))
            continue;
        size_t pos = n_ris < k ? n_ris : k - 1;
        if (n_ris < k)
            n_ris++;
        while (pos > 0
               && (out[pos - 1].confidenza < j
                   || (out[pos - 1].confidenza == j
                       && chiave_precede(kq, kq_len, out[pos - 1].chiave,
                                         out[pos - 1].chiave_len)))) {
            out[pos] = out[pos - 1];
            pos--;
        }
        out[pos].chiave     = e + DIM_HEADER;
        out[pos].chiave_len = leggi_u32(e + 4);
        out[pos].valore     = e + DIM_HEADER + out[pos].chiave_len;
        out[pos].valore_len = leggi_u32(e + 8);
        out[pos].confidenza = j;
    }
    return n_ris;
}

/* ------------------------------------------- la ricerca nel testo [I17] */

/* LE PAROLE, una definizione sola per la domanda e per le note. Scrive in
 * `giu` i byte piegati (uno o due) e torna quanti byte consuma; *n = 0 vuol
 * dire separatore. Un UTF-8 monco non e' un errore: i suoi byte sono lettere
 * e non si confondono con nessuna parola vera. */
static size_t lettera(const uint8_t *p, size_t len, uint8_t giu[2], size_t *n)
{
    uint8_t c = p[0];
    if (c < 0x80) {
        if (c >= 'A' && c <= 'Z')
            c = (uint8_t)(c + ('a' - 'A'));
        *n = (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9');
        giu[0] = c;
        return 1;
    }
    if (c == 0xC2 && len > 1 && (p[1] & 0xC0) == 0x80) {
        *n = 0;                          /* U+0080..U+00BF: « » spazi     */
        return 2;
    }
    if (c == 0xE2 && len > 2 && (p[1] & 0xC0) == 0x80 &&
        (p[2] & 0xC0) == 0x80) {
        *n = 0;                          /* U+2000..U+2FFF: virgolette,
                                          * trattini, frecce, matematica  */
        return 3;
    }
    if (c == 0xC3 && len > 1 && (p[1] & 0xC0) == 0x80) {
        /* U+00C0..U+00DE meno il segno × : le maiuscole latine accentate.
         * Maiuscola e minuscola escono tutte e due a DUE byte: con la sola
         * maiuscola a due, `PERCHÉ` non trovava `perché` */
        int grande = p[1] <= 0x9E && p[1] != 0x97;
        giu[0] = c;
        giu[1] = (uint8_t)(p[1] + (grande ? 0x20 : 0));
        *n = 2;
        return 2;
    }
    giu[0] = c;
    *n = 1;
    return 1;
}

typedef struct {
    size_t   inizio, fine;    /* i byte della parola nel testo        */
    size_t   len;             /* quanti byte ha piegata               */
    uint64_t h;
} parola_t;

/* la prossima parola da *i in poi; 0 = finite */
static int prossima_parola(const uint8_t *p, size_t len, size_t *i,
                           parola_t *w)
{
    uint8_t giu[2];
    size_t n = 0;
    while (*i < len) {
        size_t passo = lettera(p + *i, len - *i, giu, &n);
        if (n)
            break;
        *i += passo;
    }
    if (*i >= len)
        return 0;
    w->inizio = *i;
    w->len = 0;
    w->h = 14695981039346656037ull;
    while (*i < len) {
        size_t passo = lettera(p + *i, len - *i, giu, &n);
        if (!n)
            break;
        for (size_t b = 0; b < n; b++) {
            w->h ^= giu[b];
            w->h *= 1099511628211ull;
        }
        w->len += n;
        *i += passo;
    }
    w->fine = *i;
    return 1;
}

/* le due parole sono la stessa? L'hash propone, i byte decidono: una
 * collisione non e' una parola in comune. */
static int stessa_parola(const uint8_t *p, const parola_t *a,
                         const uint8_t *q, const parola_t *b)
{
    if (a->h != b->h || a->len != b->len)
        return 0;
    size_t i = a->inizio, j = b->inizio;
    while (i < a->fine && j < b->fine) {
        uint8_t x[2] = { 0, 0 }, y[2] = { 0, 0 };
        size_t nx = 0, ny = 0;
        i += lettera(p + i, a->fine - i, x, &nx);
        j += lettera(q + j, b->fine - j, y, &ny);
        if (nx != ny || x[0] != y[0] || (nx == 2 && x[1] != y[1]))
            return 0;
    }
    return i == a->fine && j == b->fine;
}

typedef struct {
    const uint8_t *q;                    /* il testo della domanda       */
    parola_t t[MOTORE_TERMINI_MAX];
    size_t   n;
    uint8_t  setaccio[256];              /* il byte basso dell'hash: quasi
                                          * tutte le parole si fermano qui */
} termini_t;

/* l'indice del termine, o -1 */
static int quale_termine(const termini_t *t, const uint8_t *p,
                         const parola_t *w)
{
    if (!t->setaccio[w->h & 0xFFu])
        return -1;
    for (size_t j = 0; j < t->n; j++)
        if (stessa_parola(p, w, t->q, &t->t[j]))
            return (int)j;
    return -1;
}

typedef struct { uint32_t off, parole; size_t posta; } colpita_t;
typedef struct { uint32_t termine, volte; } posta_t;

/* il vettore con posto per `serve` elementi; NULL = niente memoria, e
 * quello vecchio resta del chiamante */
static void *allunga(void *v, size_t *cap, size_t serve, size_t dim)
{
    if (serve <= *cap)
        return v;
    size_t nuova = *cap ? *cap * 2 : 256;
    while (nuova < serve)
        nuova *= 2;
    void *p = realloc(v, nuova * dim);
    if (p)
        *cap = nuova;
    return p;
}

int motore_cerca_testo(motore_t *m, const char *query, size_t qlen, size_t k,
                       motore_testo_t out[], size_t *n_out, size_t *totali)
{
    *n_out = 0;
    if (totali)
        *totali = 0;
    /* si legge solo l'arena, cioe' la verita' [I1]: i derivati potrebbero
     * anche essere stantii e la risposta sarebbe la stessa. Niente ripara. */
    termini_t t;
    memset(&t, 0, sizeof t);
    t.q = (const uint8_t *)query;
    parola_t w;
    for (size_t i = 0; prossima_parola(t.q, qlen, &i, &w); ) {
        if (quale_termine(&t, t.q, &w) >= 0)
            continue;
        if (t.n == MOTORE_TERMINI_MAX)
            return MOTORE_ERR_TERMINI;   /* non si taglia di nascosto     */
        t.t[t.n++] = w;
        t.setaccio[w.h & 0xFFu] = 1;
    }
    if (t.n == 0 || k == 0)
        return MOTORE_OK;

    /* LA PASSEGGIATA, una: quante parole ha ogni nota viva (serve la media)
     * e quante volte ci sta ogni termine. I pesi si sanno solo alla fine,
     * quindi qui si tengono le presenze e si pesa dopo. */
    colpita_t *col = NULL;
    posta_t   *poste = NULL;
    size_t n_col = 0, cap_col = 0, n_poste = 0, cap_poste = 0;
    size_t vive = 0;
    uint64_t parole = 0;
    uint32_t in_note[MOTORE_TERMINI_MAX] = { 0 };
    int esito = MOTORE_OK;

    for (size_t off = 0; off < m->usato; ) {
        const uint8_t *e = m->data + off;
        size_t qui = off;
        off += entry_dim(e);
        /* oggi la ruota seppellisce al tick esatto, quindi una scaduta e'
         * gia' morta quando si arriva qui: il secondo controllo e' la stessa
         * cintura di motore_intervallo [I8], e nessun gate lo puo' vedere */
        if (entry_morta(e) || entry_scaduta(m, e))
            continue;
        uint32_t volte[MOTORE_TERMINI_MAX] = { 0 };
        uint32_t lunga = 0;
        int presa = 0;
        const uint8_t *p = e + DIM_HEADER;
        size_t pezzo[2] = { leggi_u32(e + 4), leggi_u32(e + 8) };
        for (int z = 0; z < 2; z++) {    /* il nome, poi il testo         */
            for (size_t i = 0; prossima_parola(p, pezzo[z], &i, &w); ) {
                lunga++;
                int j = quale_termine(&t, p, &w);
                if (j >= 0) {
                    volte[j]++;
                    presa = 1;
                }
            }
            p += pezzo[z];
        }
        vive++;
        parole += lunga;
        if (!presa)
            continue;
        colpita_t *c2 = allunga(col, &cap_col, n_col + 1, sizeof *col);
        if (c2)
            col = c2;
        posta_t *p2 = allunga(poste, &cap_poste, n_poste + t.n,
                              sizeof *poste);
        if (p2)
            poste = p2;
        if (!c2 || !p2) {
            esito = MOTORE_ERR_MEMORIA;
            break;
        }
        col[n_col].off = (uint32_t)qui;
        col[n_col].parole = lunga;
        col[n_col].posta = n_poste;
        n_col++;
        for (size_t j = 0; j < t.n; j++)
            if (volte[j]) {
                in_note[j]++;
                poste[n_poste].termine = (uint32_t)j;
                poste[n_poste].volte = volte[j];
                n_poste++;
            }
    }

    if (esito == MOTORE_OK && n_col > 0) {
        double peso[MOTORE_TERMINI_MAX], massimo = 0.0;
        double media = (double)parole / (double)vive;
        for (size_t j = 0; j < t.n; j++) {
            double df = (double)in_note[j];
            peso[j] = log(1.0 + ((double)vive - df + 0.5) / (df + 0.5));
            massimo += peso[j] * (BM25_K1 + 1.0);
        }
        size_t n = 0;
        for (size_t c = 0; c < n_col; c++) {
            size_t fine = c + 1 < n_col ? col[c + 1].posta : n_poste;
            double punti = 0.0;
            for (size_t q = col[c].posta; q < fine; q++) {
                double f = (double)poste[q].volte;
                punti += peso[poste[q].termine] * f * (BM25_K1 + 1.0) /
                         (f + BM25_K1 * (1.0 - BM25_B + BM25_B *
                                         (double)col[c].parole / media));
            }
            motore_risposta_t r;
            const uint8_t *e = m->data + col[c].off;
            r.chiave     = e + DIM_HEADER;
            r.chiave_len = leggi_u32(e + 4);
            r.valore     = r.chiave + r.chiave_len;
            r.valore_len = leggi_u32(e + 8);
            r.confidenza = punti / massimo;
            /* a pari merito vince la chiave minore: il contenuto decide,
             * non l'ordine in cui le note sono state scritte [I16] */
            size_t pos = n;
            while (pos > 0 &&
                   (out[pos - 1].nota.confidenza < r.confidenza ||
                    (out[pos - 1].nota.confidenza == r.confidenza &&
                     chiave_precede(r.chiave, r.chiave_len,
                                    out[pos - 1].nota.chiave,
                                    out[pos - 1].nota.chiave_len))))
                pos--;
            if (pos >= k)
                continue;
            if (n < k)
                n++;
            for (size_t s = n - 1; s > pos; s--)
                out[s] = out[s - 1];
            out[pos].nota = r;
        }
        /* DOVE GUARDARE: la prima comparsa, nel testo, del termine piu'
         * raro che c'e'. Si rileggono solo le k note che escono. */
        for (size_t s = 0; s < n; s++) {
            const motore_risposta_t *r = &out[s].nota;
            double meglio = -1.0;
            out[s].attacco = 0;
            for (size_t i = 0;
                 prossima_parola(r->valore, r->valore_len, &i, &w); ) {
                int j = quale_termine(&t, r->valore, &w);
                if (j >= 0 && peso[j] > meglio) {
                    meglio = peso[j];
                    out[s].attacco = (uint32_t)w.inizio;
                }
            }
        }
        *n_out = n;
        if (totali)
            *totali = n_col;
    }
    free(col);
    free(poste);
    return esito;
}

/* ---------------------------------------------------- intervallo [I7] */

size_t motore_intervallo(motore_t *m, const char *da, size_t da_len,
                         const char *a, size_t a_len, size_t k_max,
                         motore_risposta_t out[], size_t *totali,
                         uint32_t *passi_seek)
{
    if (ripara(m) != MOTORE_OK)          /* il recinto e' derivato: un
                                          * campione stantio porterebbe
                                          * la passeggiata a partire
                                          * dal punto sbagliato       */
        return 0;
    size_t tot = 0, riempite = 0, passi = 0;

    /* range rovesciato: le passeggiate lo scoprirebbero da sole,
     * ma dirlo subito e' gratis */
    /* un intervallo invertito non e' un errore: e' vuoto. Ma "vuoto" si
     * dice anche agli OUTPUT, o il chiamante si tiene i numeri che aveva
     * prima. E il confronto e' lessicografico COMPLETO: col solo memcmp
     * sulla parte comune, "beta" contro "b" passava per un intervallo
     * buono e faceva una passeggiata per niente. */
    {
        size_t comune = da_len < a_len ? da_len : a_len;
        int c = memcmp(da, a, comune);
        if (c > 0 || (c == 0 && da_len > a_len)) {
            if (totali)
                *totali = 0;
            if (passi_seek)
                *passi_seek = 0;
            return 0;
        }
    }

    /* PARTE ORDINATA: il recinto porta a inizio span [I7] */
    size_t off = m->n_recinto > 0 ? cerca_recinto(m, da, da_len) : 0;
    while (off < m->ordinato_fino) {
        const uint8_t *e = m->data + off;
        if (confronta_chiave(e, a, a_len) > 0)
            break;                       /* ordine: stop garantito     */
        if (!entry_morta(e) && !entry_scaduta(m, e) &&
            confronta_chiave(e, da, da_len) >= 0) {
            tot++;
            if (riempite < k_max) {
                out[riempite].chiave     = e + DIM_HEADER;
                out[riempite].chiave_len = leggi_u32(e + 4);
                out[riempite].valore     = e + DIM_HEADER + out[riempite].chiave_len;
                out[riempite].valore_len = leggi_u32(e + 8);
                out[riempite].confidenza = 1.0;
                riempite++;
            }
        }
        off += entry_dim(e);
        passi++;
    }

    /* LA CODA (i giovani: nati dopo l'ultimo merge) */
    off = m->ordinato_fino;
    while (off < m->usato) {
        const uint8_t *e = m->data + off;
        if (!entry_morta(e) && !entry_scaduta(m, e) &&
            confronta_chiave(e, a, a_len) <= 0 &&
            confronta_chiave(e, da, da_len) >= 0) {
            tot++;
            if (riempite < k_max) {
                out[riempite].chiave     = e + DIM_HEADER;
                out[riempite].chiave_len = leggi_u32(e + 4);
                out[riempite].valore     = e + DIM_HEADER + out[riempite].chiave_len;
                out[riempite].valore_len = leggi_u32(e + 8);
                out[riempite].confidenza = 1.0;
                riempite++;
            }
        }
        off += entry_dim(e);
        passi++;
    }

    if (passi_seek)
        *passi_seek = (uint32_t)passi;
    if (totali)
        *totali = tot;
    return riempite;
}

/* ------------------------------------------------ l'auto-audit di [I7] */

/*
 * Il motore sa verificarsi da solo: conta le entry vive camminando la
 * verita' (l'arena) e le confronta col contatore che ogni morte ha
 * aggiornato. Se questi due numeri divergono, o una morte non ha
 * lasciato il segno (rompe [I7]) o un contatore mente (rompe [I3]).
 * L'audit ora guarisce prima (un n_entry stantio dichiarerebbe bugia):
 * il costo del const e' stato pagato volentieri, l'onestà costa di
 * piu'. Su guasto irrisanabile torna (size_t)-1 a tutte e due le uscite:
 * mai dare "0 == 0" per verde.
 */
size_t motore_audit(motore_t *m, size_t *dichiarate)
{
    if (ripara(m) != MOTORE_OK) {
        if (dichiarate)
            *dichiarate = (size_t)-1;
        return (size_t)-1;
    }
    size_t vive = 0, off = 0;
    while (off < m->usato) {
        const uint8_t *e = m->data + off;
        if (!entry_morta(e))
            vive++;
        off += entry_dim(e);
    }
    if (dichiarate)
        *dichiarate = m->n_entry;
    return vive;
}

/* ---------------------------------------------------- statistiche */

void motore_metriche(const motore_t *m, motore_metriche_t *out)
{
    if (!m || !out)
        return;
    out->usato = m->usato;
    out->capacita = m->capacita;
    out->capacita_max = CAPACITA_MAX;
    out->spazzatura = m->spazzatura;
    out->voci = m->n_voci;
    out->vive = m->n_entry;
    out->entry = m->n_entry;
    out->tomb = m->n_tomb;
    out->slot = m->n_slot;
    out->load_factor_x10 = LOAD_FACTOR_10;
    out->ordinato_fino = m->ordinato_fino;
    out->recinto = m->n_recinto;
    out->bloom_m = m->bloom_m;
    out->sonde_risparmiate = m->sonde_risparmiate;
    out->scadute_batch = m->scadute_batch;
    out->promosse = m->promosse;
    out->tick = m->adesso;
    out->guasto = m->guasto ? 1 : 0;
}

void motore_statistiche(const motore_t *m, const char *etichetta)
{
    /* il testo e il visualizzatore leggono la STESSA struct [U1]: se
     * divergessero, uno dei due mentirebbe senza saperlo */
    motore_metriche_t v = { 0 };   /* se il motore e' nullo, zeri e non mondezza */
    motore_metriche(m, &v);
    if (v.guasto)
        fprintf(stderr, "%-14s GUASTO DICHIARATO: i derivati sono stantii,"
                " l'arena e' verita' integra: le cifre di sotto sono"
                " veterane, non bugie fresche\n", etichetta);
    double mn = v.voci ? (double)v.bloom_m / (double)v.voci : 0.0;
    fprintf(stderr, "%-14s %8zu byte, %6zu spazzatura (%4.1f%%), %5zu vive, %5zu voci, "
           "%6zu slot (LF %2.0f%%), ordine %s (%zu/%zu, recinto %zu), "
           "bloom m/n=%.1f, scadute batch %llu, sonde risparmiate %llu\n",
           etichetta, v.usato, v.spazzatura,
           v.usato ? 100.0 * (double)v.spazzatura / (double)v.usato : 0.0,
           v.vive, v.voci, v.slot,
           100.0 * (double)(v.entry + v.tomb) / (double)v.slot,
           v.ordinato_fino ? "si'" : "no",
           v.ordinato_fino, v.usato, v.recinto,
           mn,
           (unsigned long long)v.scadute_batch,
           (unsigned long long)v.sonde_risparmiate);
}
