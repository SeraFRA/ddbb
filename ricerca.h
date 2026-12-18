/*
 * ricerca.h — LA RICERCA: il contratto [S] e [M16], e i suoi numeri.
 *
 * Nata dal taglio del monolite mcp_server.c. Qui vive tutto cio' che la
 * ricerca e' — la normalizzazione, la scala di specificita', il lessico
 * adattivo che impara dai giudizi, la classifica sotto soglia — e qui
 * vivono i suoi NUMERI: chi cambia la scala la cambia in questo file, e il
 * commento accanto dice perche' (le soglie senza un perche' sono gusto).
 *
 * Il confine e' quello che il layer usa davvero:
 *  - i tipi (la voce del log, il log, la voce della classifica);
 *  - `normalizza`, una sola per query e chiavi — la stessa funzione che
 *    `salva` non usa e `giudica` si': due normalizzazioni sarebbero due
 *    memorie;
 *  - il log del lessico ([S]): contatori di giudizi per (namespace, token,
 *    nome), serializzato nella chiave riservata `_ricerca/log` e riletto
 *    all'apertura (fail-open: un log rotto non ferma il server);
 *  - `cerca_classifica` ([S8]): UNA classifica per `cerca` e per `apri`.
 *
 * LIMITI dichiarati in testa al contratto: la somiglianza e' SINTATTICA
 * (refusi si', sinonimi no), la ricerca e' ASCII per scelta, e sotto la
 * soglia il silenzio e' la risposta onesta [M4].
 */
#ifndef RICERCA_H
#define RICERCA_H

#include <stddef.h>
#include <stdint.h>

#include "mcp_interno.h"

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

struct ricerca {
    ricerca_voce_t voce[RICERCA_LOG_MAX];
    size_t   n;
    /* [S2] la generazione del click: le chiavi dell'ULTIMA cerca */
    char     ultima[RICERCA_ULTIMA_MAX][RICERCA_KEY_MAX];
    size_t   n_ultima;
    char     ultima_query[RICERCA_QUERY_MAX];
};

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

/* una voce della classifica: la chiave COPIATA per offset (puntatore
 * all'arena, viva finche' vive la chiamata) e il suo punteggio */
typedef struct {
    const uint8_t *chiave;
    uint32_t       chiave_len;
    const uint8_t *valore;       /* [S8] serve alla ricerca che risponde */
    uint32_t       valore_len;
    double         confidenza;
} cerca_voce_t;

/* LE PORTE DELLA RICERCA: quelle che mcp_apri e i verbi chiamano.
 *
 * Il resto (il punteggio, i pesi del lessico, l'ordine della classifica)
 * e' privato di ricerca.c: chi chiama decide COSA chiedere, non come si
 * calcola — e una scala che si legge da fuori e' una scala che qualcuno
 * aggiustera' da fuori. */

/* [M16] la normalizzazione: casefold ASCII, alfanumerici tenuti, ogni
 * altra sequenza e' UN separatore. Torna la lunghezza, out e' NUL-terminata. */
size_t normalizza(const char *in, size_t len, char *out, size_t cap);

/* la query nei token (al massimo CERCA_TOKENS_MAX): la stessa funzione per
 * la query e per le chiavi, perche' devono parlare la stessa lingua */
size_t ricerca_tokenizza(const char *q, size_t ql,
                         char tok[][RICERCA_TOKEN_MAX], size_t tl[],
                         size_t max);

/* [S3] si impara dove si e' giudicato: +1 a utili/inutili per ogni token
 * del namespace della chiave. `utile` 0 = il giudizio e' negativo. */
void ricerca_conta(ricerca_t *r, const char *chiave, size_t kl,
                   char tok[][RICERCA_TOKEN_MAX], const size_t tl[],
                   size_t nt, int utile);

/* l'impronta del log: cambia se e solo se cambia cio' che si e' imparato
 * (e' il numero che il filo chiama `index`) */
unsigned long ricerca_indice(const ricerca_t *r);

/* [S3] il log su disco: si serializza nella chiave riservata e si rilegge
 * all'apertura; la riga storta si scarta (fail-open) */
size_t ricerca_serializza(const ricerca_t *r, char *out, size_t cap);
void   ricerca_parsa(ricerca_t *r, const char *buf, size_t len);

/* [S2] il click implicito: la chiave aperta era nella generazione corrente
 * (le chiavi dell'ULTIMA cerca)? Allora la query ha portato a un colpo. */
void ricerca_click(mcp_t *s, const char *chiave, size_t kl);

/* [S8] LA CLASSIFICA, UNA VOLTA: prende la query GIA' normalizzata, riempie
 * le prime k voci. 0 = fatto, -1 = memoria finita. La usano `cerca` (la sua
 * lista) e `apri` (la risoluzione permissiva): nessuno riscrive il
 * punteggio da capo. */
int cerca_classifica(mcp_t *s, const char *qnorm, size_t qn,
                     size_t k, int addestrata,
                     cerca_voce_t voci[], size_t *nv);

#endif /* RICERCA_H */
