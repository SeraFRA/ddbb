/*
 * prefetch.c — il prefetcher speculativo. CAPITOLO 12.
 *
 * Il contratto [P1]..[P9] vive in prefetch.h: qui la meccanica che lo
 * mantiene. Due meta' e un filo: il produttore (traccia -> predizioni
 * -> file di staging) e il consumatore (file -> parcheggio -> colpi ->
 * MISURA). Il filo tra i due e' il JSON dello staging [P3], e json.c
 * resta l'UNICA fonte di verita' sul filo (regola del repo).
 */
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <math.h>
#include <dirent.h>

#include "prefetch.h"
#include "json.h"

/* il tetto del journal letto in un colpo [limiti in testa al .h] */
#define JOURNAL_MAX_BYTE   (16u * 1024u * 1024u)
#define STAGING_MAX_BYTE   (64u * 1024u)
#define CANDIDATI_MAX      128

/* memmem portabile (MinGW non la dichiara): la traccia e' corta,
 * la ricerca e' nuda e onesta */
static int memmem_traccia(const char *pagliaio, size_t n,
                          const char *ago, size_t m)
{
    if (m == 0 || m > n)
        return 0;
    for (size_t i = 0; i + m <= n; i++)
        if (pagliaio[i] == ago[0] &&
            memcmp(pagliaio + i, ago, m) == 0)
            return 1;
    return 0;
}

/* ---------------------------------------------------------- il produttore */

/* un token e' una run di caratteri da chiave: le chiavi della memoria
 * (in-corso/capitolo-12) devono restare INTERE, o la finestra non le
 * vede mai [P1] */
static int char_token(int c)
{
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
           (c >= '0' && c <= '9') ||
           c == '-' || c == '_' || c == '/' || c == '.';
}

/* i bigrammi NON posizionali del layer [P1]: casefold ASCII, il
 * bigramma e' la coppia di caratteri, l'insieme e' ordinato e unico.
 * (POST MORTEM in prefetch.h: i grammi del motore sono posizionali,
 * chiedi e' un fuzzy-prefix — la similarita' per tema vive qui.) */
#define GRAMMI_SET_MAX 256

static double jaccard_u16(const uint16_t *a, size_t na,
                          const uint16_t *b, size_t nb,
                          const double *pesi)
{
    size_t i = 0, j = 0;
    double inter = 0.0, uni = 0.0;
    while (i < na && j < nb) {
        if (a[i] < b[j]) {
            uni += pesi ? pesi[a[i]] : 1.0;
            i++;
        } else if (a[i] > b[j]) {
            uni += pesi ? pesi[b[j]] : 1.0;
            j++;
        } else {
            double w = pesi ? pesi[a[i]] : 1.0;
            uni += w;                   /* il gramma distinto conta UNA */
            inter += w;
            i++;
            j++;
        }
    }
    for (; i < na; i++) uni += pesi ? pesi[a[i]] : 1.0;
    for (; j < nb; j++) uni += pesi ? pesi[b[j]] : 1.0;
    return uni > 0.0 ? inter / uni : 0.0;
}

/* i pesi del corpus [P1]: una passata conta in quante chiavi vive
 * compare ogni bigramma (df), il peso e' log(n_chiavi / df) — il
 * gramma comune a tutto l'elenco pesa quasi zero, il raro guida.
 * Gramma assente dal corpus: peso 0, non puo' discriminare. Il
 * corpus e' l'ELENCO DELLE CHIAVI del turno (mai la traccia, mai
 * stato persistente [P1]): la tabella muore con la chiamata.
 * NULL = corpus muto (OOM): il chiamante resta col nudo, fail-open. */
#define GRAMMI_ALFABETO 65536           /* il gramma e' una coppia u8   */

static size_t set_bigrammi(uint16_t *out, size_t cap,
                           const char *testo, size_t len);

static double *pesi_corpus(const motore_risposta_t chiavi[],
                           size_t n_chiavi)
{
    uint32_t *df = calloc(GRAMMI_ALFABETO, sizeof *df);
    if (!df)
        return NULL;
    uint16_t set[GRAMMI_SET_MAX];
    for (size_t c = 0; c < n_chiavi; c++) {
        size_t kl = chiavi[c].chiave_len;
        if (kl == 0 || kl >= PREFETCH_CHIAVE_MAX)
            continue;
        size_t kn = set_bigrammi(set, GRAMMI_SET_MAX,
                                 (const char *)chiavi[c].chiave, kl);
        for (size_t g = 0; g < kn; g++)
            if (df[set[g]] < n_chiavi)  /* saturo: non serve di piu'  */
                df[set[g]]++;
    }
    double *pesi = malloc(GRAMMI_ALFABETO * sizeof *pesi);
    if (!pesi) {
        free(df);
        return NULL;
    }
    const double peso_muto = log((double)n_chiavi); /* df floor 1 [P1] */
    for (size_t g = 0; g < GRAMMI_ALFABETO; g++)
        pesi[g] = df[g] ? log((double)n_chiavi / (double)df[g])
                        : peso_muto;
    free(df);
    return pesi;
}

/* i bigrammi di un testo in un insieme ordinato e unico; il testo
 * oltre 64 byte si guarda dall'inizio (limite dichiarato) */
static size_t inserisci_grammi(uint16_t *set, size_t n, size_t cap,
                               const char *testo, size_t len)
{
    if (len > 64)
        len = 64;
    for (size_t i = 0; i + 1 < len && n < cap; i++) {
        uint16_t a = (uint8_t)testo[i];
        uint16_t b = (uint8_t)testo[i + 1];
        if (a >= 'A' && a <= 'Z')
            a += 32;
        if (b >= 'A' && b <= 'Z')
            b += 32;
        uint16_t g = (uint16_t)((a << 8) | b);
        size_t j = n;
        while (j > 0 && set[j - 1] > g) {
            set[j] = set[j - 1];
            j--;
        }
        if (j > 0 && set[j - 1] == g)
            continue;                   /* unico: il doppio non conta */
        set[j] = g;
        n++;
    }
    return n;
}

static size_t set_bigrammi(uint16_t *out, size_t cap,
                           const char *testo, size_t len)
{
    return inserisci_grammi(out, 0, cap, testo, len);
}

/* ------------------------------- l'elenco delle chiavi: UNA passata */

/* LA RISERVA DI SESSIONE. L'elenco completo delle chiavi si chiedeva
 * in DUE passeggiate: la prima per contare, la seconda per copiare —
 * due volte gli stessi byte per la stessa informazione (misurato su
 * 20k chiavi: +78/+79% di passi d'arena). motore_intervallo pero' il
 * conto vero lo dice SEMPRE (*totali), anche quando il buffer e'
 * corto: quindi la copia e il conteggio stanno nella stessa
 * passeggiata, e la riserva cresce a potenze di due e RESTA alla
 * sessione — una realloc per crescita, non una malloc per chiamata.
 *
 * Prezzo dichiarato: la riserva vive quanto il processo, e si prende
 * la taglia della memoria piu' grande che ha visto (tetto [P2]: 65536
 * chiavi da 40 byte = 2,6 MiB, lo stesso picco di prima, ma tenuto).
 * E' un DERIVATO di comodo: nessun puntatore dentro la riserva
 * sopravvive, le chiavi puntano all'arena, non a lei. */
static motore_risposta_t *g_riserva;
static size_t             g_riserva_cap;
static size_t             g_riserva_passi;   /* misura: passi dell'ultima */

static motore_risposta_t *riserva_chiedi(size_t n)
{
    if (n <= g_riserva_cap)
        return g_riserva;
    size_t nuova = g_riserva_cap ? g_riserva_cap : 32;
    while (nuova < n)
        nuova *= 2;
    motore_risposta_t *p = realloc(g_riserva, nuova * sizeof *p);
    if (!p)
        return NULL;              /* la riserva vecchia resta viva */
    g_riserva = p;
    g_riserva_cap = nuova;
    return p;
}

size_t prefetch_elenco_chiavi(motore_t *m, size_t tetto,
                              motore_risposta_t **chiavi)
{
    if (chiavi)
        *chiavi = NULL;
    g_riserva_passi = 0;
    if (!m || !chiavi || tetto == 0)
        return 0;
    size_t cap = g_riserva_cap < tetto ? g_riserva_cap : tetto;
    if (cap == 0)
        cap = tetto < 32 ? tetto : 32;
    motore_risposta_t *buf = riserva_chiedi(cap);
    if (!buf)
        return 0;
    size_t totali = 0;
    uint32_t passi = 0;
    size_t n = motore_intervallo(m, "", 0, "\xff\xff\xff\xff", 4, cap, buf,
                                 &totali, &passi);
    g_riserva_passi = passi;
    if (totali > cap) {
        /* la riserva era corta: si allarga UNA volta e si ripete —
         * da qui in poi la sessione paga una passata sola */
        size_t nuovo = totali < tetto ? totali : tetto;
        motore_risposta_t *p = riserva_chiedi(nuovo);
        if (!p)
            return 0;
        n = motore_intervallo(m, "", 0, "\xff\xff\xff\xff", 4, nuovo, p,
                              &totali, &passi);
        g_riserva_passi += passi;
        buf = p;
    }
    *chiavi = buf;
    return n;
}

size_t prefetch_elenco_passi(void)
{
    return g_riserva_passi;
}

void prefetch_riserva_libera(void)
{
    free(g_riserva);
    g_riserva = NULL;
    g_riserva_cap = 0;
    g_riserva_passi = 0;
}

/* predici [P10]: il guscio del motore — l'elenco delle chiavi dallo
 * snapshot (una passata, con la riserva di sessione — l'arena
 * dell'hook e' privata, non si muove), poi il CUORE fa il resto.
 * Il cliente della lavagna chiama il cuore direttamente: la
 * similarita' resta UNA. */
size_t prefetch_predici(motore_t *m, const char *traccia, size_t tlen,
                        prefetch_predizione_t pred[], size_t max_pred)
{
    if (!m || !traccia || !pred || max_pred == 0)
        return 0;
    motore_risposta_t *chiavi = NULL;
    size_t n_chiavi = prefetch_elenco_chiavi(m, PREFETCH_CHIAVI_MAX, &chiavi);
    if (!chiavi)
        return 0;
    return prefetch_predici_da_chiavi(chiavi, n_chiavi, traccia, tlen, pred,
                                      max_pred);
}

/* [P13] gli accompagnatori: definita in fondo, dichiarata qui perche' il
 * cuore la chiama prima (una dichiarazione, non una seconda verita') */
static void associa_vicini(const motore_risposta_t chiavi[], size_t n_chiavi,
                           prefetch_predizione_t cand[], size_t *n_cand,
                           const prefetch_assoc_t *a, uint32_t adesso,
                           const char *traccia, size_t tlen);

static size_t predici_core(const motore_risposta_t chiavi[],
                           size_t n_chiavi, const char *traccia,
                           size_t tlen, prefetch_predizione_t pred[],
                           size_t max_pred, double soglia, int pesa,
                           int relativo,
                           const prefetch_lessico_t *lessico,
                           const prefetch_assoc_t *assoc, uint32_t adesso);

/* [P12] la porta del PREFILL: stesso cuore, decisione relativa al turno.
 * Il parcheggio [P5] resta alla soglia assoluta: la' una handle che non
 * serve costa poco, qui il pacco scrive NEL CONTESTO. */
size_t prefetch_predici_relativo_da_chiavi(const motore_risposta_t chiavi[],
                                           size_t n_chiavi,
                                           const prefetch_lessico_t *lessico,
                                           const char *traccia, size_t tlen,
                                           prefetch_predizione_t pred[],
                                           size_t max_pred)
{
    return predici_core(chiavi, n_chiavi, traccia, tlen, pred, max_pred,
                        PREFETCH_SOGLIA_PREFILL, 1, 1, lessico, NULL, 0);
}

size_t prefetch_predici_relativo(motore_t *m,
                                 const prefetch_lessico_t *lessico,
                                 const char *traccia, size_t tlen,
                                 prefetch_predizione_t pred[],
                                 size_t max_pred)
{
    if (!m || !traccia || !pred || max_pred == 0)
        return 0;
    motore_risposta_t *chiavi = NULL;
    size_t n_chiavi = prefetch_elenco_chiavi(m, PREFETCH_CHIAVI_MAX, &chiavi);
    if (!chiavi)
        return 0;
    return prefetch_predici_relativo_da_chiavi(chiavi, n_chiavi, lessico,
                                               traccia, tlen, pred, max_pred);
}

/* --------------------------------------------------------- [P1] esteso */

/* le PAROLE della chiave sono separate da '/', '-', '_', '.': il token
 * della traccia invece e' una run di char_token (che quei separatori li
 * tiene), perche' le chiavi devono restare intere nella finestra [P1].
 * Qui serve l'altra lettura: la parola nuda. */
static int alnum_ascii(int c)
{
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
           (c >= '0' && c <= '9');
}

static int stesso_token(const char *a, const char *b, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        int x = (unsigned char)a[i], y = (unsigned char)b[i];
        if (x >= 'A' && x <= 'Z')
            x += 'a' - 'A';
        if (y >= 'A' && y <= 'Z')
            y += 'a' - 'A';
        if (x != y)
            return 0;
    }
    return 1;
}

/* [P1] IL PONTE, DEDOTTO, E IL LESSICO DEL CHIAMANTE (18-12).
 *
 * Fino al 18-12 qui c'era una tabella scritta a mano — tre famiglie
 * (password, renewal, email) con le loro grafie — e la tabella era il
 * cablaggio sulla fixture: conteneva esattamente i tre tipi del banco, e
 * sotto, in copertura_e_servizio, erano esclusi a mano esattamente i tre
 * namespace del banco. Un lettore esterno che guardava quei numeri stava
 * guardando il banco, non la memoria.
 *
 * Due cose si DEDUCONO dalla forma del dato, e stanno qui:
 *
 *   1. LA VARIANTE MORFOLOGICA. renew / renewal / renews / renewed, mail /
 *      email, password / password: la parola piu' corta (>= PREFETCH_PONTE_MIN
 *      lettere) vive dentro la piu' lunga. E' il caso che il 5 dicembre aveva
 *      fatto 0/16 sul banco ("renew" contro la chiave "renewal" non si
 *      incontrava mai): con questa sola regola, e ZERO tabelle, il gate
 *      [K5c] passa 6/6.
 *
 *   2. LA CASA. Il primo segmento di una chiave che ne ha almeno due e' il
 *      namespace: dice DOVE la voce abita, non di che cosa parla. Dedotto
 *      dalla forma, non da un elenco: secrets/, subscriptions/, contacts/
 *      (la fixture) e in-corso/, nota/, clienti/ (la memoria vera) valgono
 *      uguale, e un namespace nuovo non va aggiunto a niente.
 *
 * Quello che NON si deduce e' la TRADUZIONE: che "abbonamento" sia
 * "renewal" e' una decisione di chi conosce la propria memoria, non una
 * proprieta' del dato. Per questo vive fuori: e' il lessico del chiamante
 * (prefetch_lessico_*) e senza di lui il ponte resta quello dedotto.
 * Misurato sulla fixture del demo il 18-12: ponte dedotto 14/20, con il
 * lessico dichiarato dal banco 20/20. La differenza e' la traduzione — sei
 * casi su venti — e adesso e' un numero che si legge, non una tabella che
 * nessuno vedeva. */
#define PREFETCH_PONTE_MIN      4
#define PREFETCH_LESSICO_PAROLA 32
/* il tetto del lessico letto da file: oltre e' una tabella, e una tabella non
 * e' un lessico del chiamante. 512 coppie x 64 byte = 32 KB. */
#define PREFETCH_LESSICO_MAX    512

struct prefetch_lessico {
    size_t n, cap;
    struct prefetch_coppia {
        char tipo[PREFETCH_LESSICO_PAROLA];
        char variante[PREFETCH_LESSICO_PAROLA];
    } *coppie;
};

prefetch_lessico_t *prefetch_lessico_apri(size_t coppie_max)
{
    if (coppie_max == 0)
        return NULL;
    prefetch_lessico_t *l = calloc(1, sizeof *l);
    if (!l)
        return NULL;
    l->coppie = calloc(coppie_max, sizeof *l->coppie);
    if (!l->coppie) {
        free(l);
        return NULL;
    }
    l->cap = coppie_max;
    return l;
}

void prefetch_lessico_chiudi(prefetch_lessico_t *l)
{
    if (!l)
        return;
    free(l->coppie);
    free(l);
}

int prefetch_lessico_aggiungi(prefetch_lessico_t *l, const char *tipo,
                              const char *variante)
{
    if (!l || !tipo || !variante || !*tipo || !*variante)
        return -1;
    size_t tt = strlen(tipo), vt = strlen(variante);
    if (tt >= PREFETCH_LESSICO_PAROLA || vt >= PREFETCH_LESSICO_PAROLA)
        return -1;                      /* limite dichiarato            */
    if (l->n == l->cap)
        return -1;                      /* tetto dichiarato             */
    for (size_t i = 0; i < l->n; i++)   /* la stessa coppia due volte  */
        if (!strcmp(l->coppie[i].tipo, tipo)   /* non e' un secondo ponte */
            && !strcmp(l->coppie[i].variante, variante))
            return 0;
    memcpy(l->coppie[l->n].tipo, tipo, tt + 1);
    memcpy(l->coppie[l->n].variante, variante, vt + 1);
    l->n++;
    return 0;
}

size_t prefetch_lessico_coppie(const prefetch_lessico_t *l)
{
    return l ? l->n : 0;
}

prefetch_lessico_t *prefetch_lessico_da_file(const char *percorso)
{
    if (!percorso || !*percorso)
        return NULL;
    FILE *f = fopen(percorso, "r");
    if (!f) {
        fprintf(stderr, "prefetch: lessico illeggibile: %s\n", percorso);
        return NULL;
    }
    prefetch_lessico_t *l = prefetch_lessico_apri(PREFETCH_LESSICO_MAX);
    if (!l) {
        fclose(f);
        return NULL;
    }
    char riga[2 * PREFETCH_LESSICO_PAROLA + 8];
    size_t lette = 0, scartate = 0;
    while (fgets(riga, (int)sizeof riga, f)) {
        /* i due token si leggono LARDI e li giudica il tetto: troncare a 31
         * lettere faceva passare un tipo da 36 come una coppia valida (tipo
         * troncato + troncone), ed e' il caso che il gate [P1e] ha trovato. */
        char tipo[64], variante[64];
        char *inizio_riga = riga;
        while (*inizio_riga == ' ' || *inizio_riga == '\t')
            inizio_riga++;
        if (*inizio_riga == '#' || *inizio_riga == '\n'
            || *inizio_riga == '\r' || *inizio_riga == 0)
            continue;
        /* due token e NIENTE ALTRO: una riga con un terzo pezzo e' ambigua
         * (un tipo piu' lungo del limite si spezza in due e sembra una
         * coppia), e un lessico ambiguo si scarta invece di indovinare. Il
         * caso e' stato trovato dal gate [P1e] del demo, non dal ragionamento:
         * un tipo da 36 lettere veniva letto come tipo+troncone. */
        char avanzo[2];
        if (sscanf(inizio_riga, "%63s %63s %1s", tipo, variante, avanzo) != 2) {
            scartate++;
            continue;
        }
        if (prefetch_lessico_aggiungi(l, tipo, variante) != 0)
            scartate++;
        else
            lette++;
    }
    fclose(f);
    if (lette == 0) {
        fprintf(stderr, "prefetch: lessico vuoto: %s (%zu righe scartate)\n",
                percorso, scartate);
        prefetch_lessico_chiudi(l);
        return NULL;
    }
    if (scartate)
        fprintf(stderr, "prefetch: lessico %s: %zu coppie, %zu righe "
                        "scartate\n", percorso, lette, scartate);
    return l;
}

/* la variante morfologica: la piu' corta delle due (>= PREFETCH_PONTE_MIN
 * lettere) vive dentro la piu' lunga. renew dentro renewal, mail dentro
 * email, password uguale a se stessa. Non e' un lessico: e' la forma. */
static int ponte_dedotto(const char *a, size_t na, const char *b, size_t nb)
{
    const char *corto = a, *lungo = b;
    size_t nc = na, nl = nb;
    if (nc > nl) {
        corto = b;
        lungo = a;
        nc = nb;
        nl = na;
    }
    if (nc < PREFETCH_PONTE_MIN)
        return 0;
    for (size_t i = 0; i + nc <= nl; i++)
        if (stesso_token(lungo + i, corto, nc))
            return 1;
    return 0;
}

/* la variante DICHIARATA dal chiamante per questa parola della chiave: la
 * desinenza fino a tre lettere e' ammessa, come nella vecchia tabella
 * ("rinnov" copre rinnovo/rinnova/rinnovano). */
static int variante_dichiarata(const prefetch_lessico_t *l,
                               const char *parola, size_t n,
                               const size_t *tin, const size_t *tfi,
                               size_t n_tok, const char *traccia)
{
    if (!l)
        return 0;
    for (size_t c = 0; c < l->n; c++) {
        size_t tipo_len = strlen(l->coppie[c].tipo);
        if (tipo_len != n || !stesso_token(parola, l->coppie[c].tipo, n))
            continue;
        size_t vl = strlen(l->coppie[c].variante);
        for (size_t t = 0; t < n_tok; t++) {
            size_t tl = tfi[t] - tin[t];
            if (tl >= vl && tl <= vl + 3
                && stesso_token(traccia + tin[t], l->coppie[c].variante, vl))
                return 1;
        }
    }
    return 0;
}

/* la parola della chiave compare nella traccia, o per forma (morfologia), o
 * per la variante che il chiamante ha dichiarato: tre strade in ordine, la
 * piu' stretta prima e la piu' larga per ultima. */
static int parola_presente(const char *parola, size_t n,
                           const size_t *tin, const size_t *tfi,
                           size_t n_tok, const char *traccia,
                           const prefetch_lessico_t *lessico)
{
    for (size_t t = 0; t < n_tok; t++)
        if (tfi[t] - tin[t] == n
            && stesso_token(traccia + tin[t], parola, n))
            return 1;
    for (size_t t = 0; t < n_tok; t++)
        if (ponte_dedotto(parola, n, traccia + tin[t], tfi[t] - tin[t]))
            return 1;
    return variante_dichiarata(lessico, parola, n, tin, tfi, n_tok, traccia);
}

/* [P1] la feature che mancava: quante parole "utili" della chiave la traccia
 * NOMINA, e se il servizio (l'ultima parola utile) e' fra quelle. La casa —
 * il primo segmento di una chiave a due o piu' segmenti — non e' un tema e
 * non si conta: e' dedotta dalla forma, non da un elenco. Costo: O(parole x
 * token), nessuna allocazione. */
static double copertura_e_servizio(const char *k, size_t kl,
                                   const size_t *tin, const size_t *tfi,
                                   size_t n_tok, const char *traccia,
                                   const prefetch_lessico_t *lessico,
                                   double *servizio)
{
    size_t utili = 0, presi = 0;
    const char *ultima = NULL;
    size_t ultima_len = 0;
    size_t i = 0;
    int prima = 1;
    while (i < kl) {
        while (i < kl && !alnum_ascii((unsigned char)k[i]))
            i++;
        size_t inizio = i;
        while (i < kl && alnum_ascii((unsigned char)k[i]))
            i++;
        size_t n = i - inizio;
        if (n == 0)
            break;
        const char *parola = k + inizio;
        /* `i < kl` dopo la parola vuol dire che un separatore la segue: la
         * chiave ha almeno un altro segmento, quindi questo e' la casa */
        int casa = prima && i < kl;
        prima = 0;
        if (casa)
            continue;
        ultima = parola;
        ultima_len = n;
        utili++;
        if (parola_presente(parola, n, tin, tfi, n_tok, traccia, lessico))
            presi++;
    }
    *servizio = 0.0;
    if (ultima_len
        && parola_presente(ultima, ultima_len, tin, tfi, n_tok, traccia,
                           lessico))
        *servizio = 1.0;
    return utili ? (double)presi / (double)utili : 0.0;
}

/* l'inserimento di un candidato [P2]: la chiave si COPIA (mai un
 * puntatore all'arena), e il migliore tiene al massimo CANDIDATI_MAX. */
static void inserisci_candidato(prefetch_predizione_t cand[], size_t *n_cand,
                                const char *k, size_t kl, double conf,
                                uint64_t costo,
                                int associata)
{
    size_t posto;
    if (*n_cand < CANDIDATI_MAX) {
        posto = (*n_cand)++;
    } else {
        size_t debole = 0;
        for (size_t w = 1; w < *n_cand; w++)
            if (cand[w].confidenza < cand[debole].confidenza)
                debole = w;
        if (conf <= cand[debole].confidenza)
            return;
        posto = debole;
    }
    memcpy(cand[posto].chiave, k, kl);
    cand[posto].chiave[kl] = '\0';
    cand[posto].chiave_len = kl;
    cand[posto].confidenza = conf;
    cand[posto].costo_scoperta = costo;
    cand[posto].associata = associata;
}

/* il cuore [P10]: pesa = 1 attiva i pesi del corpus (l'idf del
 * turno [P1]), pesa = 0 resta col Jaccard nudo (l'ingresso della
 * MISURA). Una sola similarita': il flag non duplica niente.
 * La SOGLIA e' del chiamante [P11]: il default per chi non corregge,
 * quella del custode per il cliente del filo. */
static size_t predici_core(const motore_risposta_t chiavi[],
                           size_t n_chiavi,
                           const char *traccia, size_t tlen,
                           prefetch_predizione_t pred[], size_t max_pred,
                           double soglia,
                           int pesa, int relativo,
                           const prefetch_lessico_t *lessico,
                           const prefetch_assoc_t *assoc, uint32_t adesso);

size_t prefetch_predici_da_chiavi(const motore_risposta_t chiavi[],
                                  size_t n_chiavi,
                                  const char *traccia, size_t tlen,
                                  prefetch_predizione_t pred[],
                                  size_t max_pred)
{
    return predici_core(chiavi, n_chiavi, traccia, tlen,
                        pred, max_pred, PREFETCH_SOGLIA, 1, 0, NULL, NULL, 0);
}

size_t prefetch_predici_da_chiavi_soglia(const motore_risposta_t chiavi[],
                                         size_t n_chiavi,
                                         const char *traccia, size_t tlen,
                                         prefetch_predizione_t pred[],
                                         size_t max_pred,
                                         double soglia)
{
    return predici_core(chiavi, n_chiavi, traccia, tlen,
                        pred, max_pred, soglia, 1, 0, NULL, NULL, 0);
}

size_t prefetch_predici_nudo(const motore_risposta_t chiavi[],
                             size_t n_chiavi,
                             const char *traccia, size_t tlen,
                             prefetch_predizione_t pred[],
                             size_t max_pred)
{
    return predici_core(chiavi, n_chiavi, traccia, tlen,
                        pred, max_pred, PREFETCH_SOGLIA, 0, 0, NULL, NULL, 0);
}

/* il cuore [P10]: UNA sola similarita' — il flag `pesa` decide se i
 * pesi del corpus parlano o se si resta col Jaccard nudo. */
static size_t predici_core(const motore_risposta_t chiavi[],
                           size_t n_chiavi,
                           const char *traccia, size_t tlen,
                           prefetch_predizione_t pred[],
                           size_t max_pred,
                           double soglia, int pesa, int relativo,
                           const prefetch_lessico_t *lessico,
                           const prefetch_assoc_t *assoc, uint32_t adesso)
{
    if (!chiavi || n_chiavi == 0 || !traccia || !pred || max_pred == 0)
        return 0;
    /* i bound [P11] sono del contratto: una soglia fuori dal recinto
     * e' un bug del chiamante, il core la aggancia */
    if (soglia < PREFETCH_SOGLIA_MIN)
        soglia = PREFETCH_SOGLIA_MIN;
    if (soglia > PREFETCH_SOGLIA_MAX)
        soglia = PREFETCH_SOGLIA_MAX;

    /* i pesi del corpus, SE il turno li puo' pagare [P1]: sotto
     * PREFETCH_IDF_MINIMO chiavi l'idf non significa niente e il
     * pesato e' IDENTICO al nudo (pesi tutti 1) — si spegne da solo
     * nel regime dove la gobba e' buona (3 chiavi, hit 1.00). */
    double *pesi = NULL;
    if (pesa && n_chiavi >= PREFETCH_IDF_MINIMO)
        pesi = pesi_corpus(chiavi, n_chiavi);

    /* i token della traccia: inizio e fine, una passata sola */
    size_t cap_tok = 256;
    size_t *tin = malloc(cap_tok * sizeof *tin);
    size_t *tfi = malloc(cap_tok * sizeof *tfi);
    if (!tin || !tfi) {
        free(tin);
        free(tfi);
        free(pesi);
        return 0;
    }
    size_t n_tok = 0, i = 0;
    while (i < tlen) {
        if (!char_token((unsigned char)traccia[i])) {
            i++;
            continue;
        }
        size_t inizio = i;
        while (i < tlen && char_token((unsigned char)traccia[i]))
            i++;
        if (n_tok == cap_tok) {
            cap_tok *= 2;
            size_t *a = realloc(tin, cap_tok * sizeof *tin);
            size_t *b = realloc(tfi, cap_tok * sizeof *tfi);
            if (!a || !b) {
                free(a ? a : tin);
                free(b ? b : tfi);
                free(pesi);
                return 0;
            }
            tin = a;
            tfi = b;
        }
        tin[n_tok] = inizio;
        tfi[n_tok] = i;
        n_tok++;
    }
    if (n_tok == 0) {
        free(tin);
        free(tfi);
        free(pesi);
        return 0;
    }

    /* le finestre: W token consecutive, la CODA della traccia e' la
     * piu' viva [P1]. Pochi token = una finestra sola, comunque. */
    const size_t W = PREFETCH_FINESTRA_PAROLE;
    size_t n_finestre = (n_tok >= W) ? n_tok - W + 1 : 1;
    size_t prima = 0;
    if (n_finestre > PREFETCH_FINESTRE_MAX)
        prima = n_finestre - PREFETCH_FINESTRE_MAX;
    n_finestre -= prima;

    /* i bigrammi NON posizionali di ogni finestra, precomputati:
     * il costo della similarita' si paga una volta, non per chiave */
    uint16_t *wset = malloc(PREFETCH_FINESTRE_MAX * GRAMMI_SET_MAX
                            * sizeof *wset);
    size_t   *wn   = malloc(PREFETCH_FINESTRE_MAX * sizeof *wn);
    if (!wset || !wn) {
        free(wset);
        free(wn);
        free(tin);
        free(tfi);
        free(pesi);
        return 0;
    }
    for (size_t f = 0; f < n_finestre; f++) {
        uint16_t *set = wset + f * GRAMMI_SET_MAX;
        size_t n_set = 0;
        size_t da = prima + f;
        size_t a = (n_tok >= W) ? da + W : n_tok;
        for (size_t t = da; t < a; t++)
            n_set = inserisci_grammi(set, n_set, GRAMMI_SET_MAX,
                                     traccia + tin[t], tfi[t] - tin[t]);
        wn[f] = n_set;
    }

    /* le chiavi arrivano dal CHIAMANTE [P10]: lo snapshot via motore
     * per l'hook stdio, l'arena viva via filo per il cliente della
     * lavagna. Il cervello e' lo stesso: la similarita' non si
     * duplica mai. */

    /* i candidati aggregati: chiave copiata, mai un puntatore
     * all'arena [P2] — le risposte del motore muoiono al giro dopo. */
    prefetch_predizione_t cand[CANDIDATI_MAX];
    size_t n_cand = 0;
    uint16_t kset[GRAMMI_SET_MAX];

    /* [P12] nel regime relativo serve il punteggio di TUTTE le chiavi del
     * turno: la probabilita' e' una QUOTA, e una quota si calcola solo sul
     * totale. calloc: le chiavi scartate dal dedup [P4] restano a zero e
     * non si portano via massa. */
    double *punti = NULL;
    if (relativo) {
        punti = calloc(n_chiavi, sizeof *punti);
        if (!punti) {
            free(wset);
            free(wn);
            free(tin);
            free(tfi);
            free(pesi);
            return 0;
        }
    }
    double massimo = 0.0, secondo = 0.0;

    for (size_t c = 0; c < n_chiavi; c++) {
        size_t kl = chiavi[c].chiave_len;
        const char *k = (const char *)chiavi[c].chiave;
        if (kl == 0 || kl >= PREFETCH_CHIAVE_MAX)
            continue;                   /* limite dichiarato          */
        /* [P4]: gia' in vista nella traccia = dedup, il contesto e'
         * la risorsa cara */
        if (memmem_traccia(traccia, tlen, k, kl))
            continue;
        size_t kn = set_bigrammi(kset, GRAMMI_SET_MAX, k, kl);
        if (kn == 0)
            continue;
        double migliore = 0.0;
        for (size_t f = 0; f < n_finestre; f++) {
            double j = jaccard_u16(kset, kn, wset + f * GRAMMI_SET_MAX,
                                   wn[f], pesi);
            if (j > migliore)
                migliore = j;
        }
        uint64_t costo = 43 + (uint64_t)kl + (uint64_t)chiavi[c].valore_len;

        if (!relativo) {
            /* il parcheggio [P5]: la soglia assoluta di sempre */
            if (migliore < soglia)
                continue;               /* rumore, non "forse" [P5]   */
            inserisci_candidato(cand, &n_cand, k, kl, migliore, costo, 0);
            continue;
        }

        /* [P1] esteso: le due componenti che mancavano, poi il punteggio */
        double serv = 0.0;
        double cop = copertura_e_servizio(k, kl, tin, tfi, n_tok, traccia,
                                          lessico, &serv);
        double punto = PREFETCH_PESO_JACCARD * migliore
                     + PREFETCH_PESO_COPERTURA * cop
                     + PREFETCH_PESO_SERVIZIO * serv;
        punti[c] = punto;
    }

    if (relativo) {
        /* massimo e secondo si leggono DOPO l'attivazione: e' il punteggio
         * finale a decidere chi stacca chi [P12] */
        for (size_t c = 0; c < n_chiavi; c++) {
            if (punti[c] > massimo) {
                secondo = massimo;
                massimo = punti[c];
            } else if (punti[c] > secondo) {
                secondo = punti[c];
            }
        }
        /* [P12] il turno deve STACCARE la prima. Il margine viene prima
         * della probabilita': e' il test che NON dipende da quante chiavi
         * ha la memoria (con tre chiavi la quota uniforme e' 0,33 e una
         * soglia sulla quota direbbe sempre si'). Distribuzione piatta =
         * il turno non parla di nessuna chiave = silenzio [P5]. */
        if (massimo - secondo < PREFETCH_MARGINE_MIN) {
            free(punti);
            free(wset);
            free(wn);
            free(tin);
            free(tfi);
            free(pesi);
            return 0;
        }
        double somma = 0.0;
        for (size_t c = 0; c < n_chiavi; c++)
            somma += exp((punti[c] - massimo) / PREFETCH_TEMPERATURA);
        for (size_t c = 0; c < n_chiavi; c++) {
            size_t kl = chiavi[c].chiave_len;
            const char *k = (const char *)chiavi[c].chiave;
            if (kl == 0 || kl >= PREFETCH_CHIAVE_MAX || somma <= 0.0)
                continue;
            double p = exp((punti[c] - massimo) / PREFETCH_TEMPERATURA) / somma;
            if (p < soglia)
                continue;               /* non ha una quota del turno  */
            inserisci_candidato(cand, &n_cand, k, kl, p,
                                43 + (uint64_t)kl
                                + (uint64_t)chiavi[c].valore_len, 0);
        }
        free(punti);
    }

    free(wset);
    free(wn);
    free(tin);
    free(tfi);
    free(pesi);

    /* [P13] I COMPAGNI: il turno ha gia' deciso i semi [P12], e chi e'
     * stato usato insieme a un seme viene servito con lui. Si aggiungono
     * DOPO la decisione, quindi non possono spegnere il turno ne'
     * scavalcare chi li ha accesi (la confidenza e' quella del seme per la
     * forza del legame); e senza semi non c'e' pacco, quindi nessun
     * allagamento dei turni estranei. */
    if (assoc && n_cand > 0) {
        /* prima l'ordine: i semi sono i primi, e sono quelli che accendono */
        for (size_t i = 1; i < n_cand; i++) {
            prefetch_predizione_t t = cand[i];
            size_t b = i;
            while (b > 0 && cand[b - 1].confidenza < t.confidenza) {
                cand[b] = cand[b - 1];
                b--;
            }
            cand[b] = t;
        }
        associa_vicini(chiavi, n_chiavi, cand, &n_cand, assoc, adesso,
                       traccia, tlen);
    }

    /* ordina per confidenza discendente e taglia: le handle sono
     * poche e one-liner [P5] */
    for (size_t a = 1; a < n_cand; a++) {
        prefetch_predizione_t tmp = cand[a];
        size_t b = a;
        while (b > 0 && cand[b - 1].confidenza < tmp.confidenza) {
            cand[b] = cand[b - 1];
            b--;
        }
        cand[b] = tmp;
    }
    if (n_cand > max_pred)
        n_cand = max_pred;
    memcpy(pred, cand, n_cand * sizeof *pred);
    return n_cand;
}

int prefetch_scrivi_staging(const char *percorso, const char *gen,
                            const prefetch_predizione_t pred[],
                            size_t n, uint64_t handle_byte)
{
    if (!percorso || !gen || (!pred && n > 0))
        return -1;

    jbuf_t b;
    if (jbuf_init(&b) != 0)
        return -1;
    JBUF_LIT(&b, "{\"gen\":\"");
    jbuf_testo(&b, gen, strlen(gen));
    JBUF_LIT(&b, "\",\"handle\":");
    jbuf_num(&b, (double)handle_byte);
    JBUF_LIT(&b, ",\"voci\":[");
    for (size_t i = 0; i < n; i++) {
        if (i)
            JBUF_LIT(&b, ",");
        JBUF_LIT(&b, "{\"k\":\"");
        jbuf_testo(&b, pred[i].chiave, pred[i].chiave_len);
        JBUF_LIT(&b, "\",\"c\":");
        jbuf_num(&b, pred[i].confidenza);
        JBUF_LIT(&b, ",\"b\":");
        jbuf_num(&b, (double)pred[i].costo_scoperta);
        JBUF_LIT(&b, "}");
    }
    JBUF_LIT(&b, "]}");
    if (b.rotto) {
        jbuf_libera(&b);
        return -1;
    }

    /* atomico [P3]: tmp, poi il rename. Il remove prima del rename
     * lascia un istante senza file: il consumatore vede "niente di
     * nuovo", che in quell'istante e' la verita'. */
    char tmp[1024];
    if (snprintf(tmp, sizeof tmp, "%s.tmp", percorso) >= (int)sizeof tmp) {
        jbuf_libera(&b);
        return -1;
    }
    FILE *f = fopen(tmp, "wb");
    if (!f) {
        jbuf_libera(&b);
        return -1;
    }
    int ok = fwrite(b.p, 1, b.n, f) == b.n;
    ok = (fclose(f) == 0) && ok;
    jbuf_libera(&b);
    if (!ok)
        return -1;
    remove(percorso);
    if (rename(tmp, percorso) != 0)
        return -1;
    return 0;
}

void prefetch_percorso_staging(const char *db, char *out, size_t cap)
{
    if (!out || cap == 0)
        return;
    if (!db) {
        out[0] = '\0';
        return;
    }
    snprintf(out, cap, "%s.prefetch", db);
}

/* -------------------------------------------- la traccia dal journal [P1] */

/* l'ultimo file .jsonl del journal: i nomi sono numeri a zeri */
static char *ultimo_journal(const char *dir_sessione)
{
    static char percorso[1024];
    size_t dl = strlen(dir_sessione);
    if (dl == 0)
        return NULL;
    if (snprintf(percorso, sizeof percorso, "%s%sjournal",
                 dir_sessione,
                 dir_sessione[dl - 1] == '/' ? "" : "/")
        >= (int)sizeof percorso)
        return NULL;
    DIR *d = opendir(percorso);
    if (!d)
        return NULL;
    char migliore[280] = "";
    struct dirent *e;
    while ((e = readdir(d)) != NULL) {
        size_t ln = strlen(e->d_name);
        if (ln > 6 && ln < sizeof migliore &&
            strcmp(e->d_name + ln - 6, ".jsonl") == 0 &&
            strcmp(e->d_name, migliore) > 0)
            snprintf(migliore, sizeof migliore, "%s", e->d_name);
    }
    closedir(d);
    if (migliore[0] == '\0')
        return NULL;
    static char completo[1280];
    if (snprintf(completo, sizeof completo, "%s/%s",
                 percorso, migliore) >= (int)sizeof completo)
        return NULL;
    return completo;
}

/* raccoglie i testi dell'assistente da UN record completion */
/* accumula un testo COPIANDOLO, con dedup per testo identico: la
 * memoria e' del chiamante, non dell'albero JSON che sta per morire */
static void accumula_testo(const char *tx, size_t tl,
                            char *testi[], size_t lunghezze[],
                            size_t *n_testi, size_t max_testi)
{
    for (size_t i = 0; i < *n_testi; i++)
        if (lunghezze[i] == tl &&
            memcmp(testi[i], tx, tl) == 0)
            return;                     /* gia' raccolto: un retry non
                                           si conta due volte        */
    if (*n_testi >= max_testi)
        return;
    char *copia = malloc(tl + 1);
    if (!copia)
        return;
    memcpy(copia, tx, tl);
    copia[tl] = '\0';
    testi[*n_testi] = copia;
    lunghezze[*n_testi] = tl;
    (*n_testi)++;
}

/* raccoglie i testi dell'assistente da UN record completion. I testi
 * sono COPIATI (malloc): l'albero JSON muore col record, la traccia
 * no [P2, la stessa regola delle chiavi]. Il dedup e' qui: lo stesso
 * pensiero rispediato da un retry non si conta due volte. */
static void raccogli_testi(const jval_t *root,
                           char *testi[], size_t lunghezze[],
                           size_t *n_testi, size_t max_testi)
{
    const jval_t *msgs = json_get(root, "payload");
    msgs = json_get(msgs, "request");
    msgs = json_get(msgs, "model_input");
    msgs = json_get(msgs, "messages");
    msgs = json_get(msgs, "messages");
    if (!msgs || msgs->tipo != J_ARR)
        return;
    for (size_t i = 0; i < msgs->n && *n_testi < max_testi; i++) {
        const jval_t *msg = msgs->figli[i];
        const char *role = json_str(json_get(msg, "role"), NULL);
        if (!role || strcmp(role, "assistant") != 0)
            continue;
        const jval_t *cont = json_get(msg, "content");
        if (!cont || cont->tipo != J_ARR)
            continue;
        for (size_t c = 0; c < cont->n && *n_testi < max_testi; c++) {
            const jval_t *item = cont->figli[c];
            const char *tipo = json_str(json_get(item, "type"), NULL);
            if (tipo && strcmp(tipo, "reasoning") == 0) {
                /* il ragionamento e' annidato: content[].text */
                const jval_t *interno = json_get(item, "content");
                if (!interno || interno->tipo != J_ARR)
                    continue;
                for (size_t t = 0;
                     t < interno->n && *n_testi < max_testi; t++) {
                    size_t tl = 0;
                    const char *tx = json_str(
                        json_get(interno->figli[t], "text"), &tl);
                    if (tx)
                        accumula_testo(tx, tl, testi, lunghezze,
                                       n_testi, max_testi);
                }
            } else if (tipo && strcmp(tipo, "text") == 0) {
                size_t tl = 0;
                const char *tx = json_str(json_get(item, "text"), &tl);
                if (tx)
                    accumula_testo(tx, tl, testi, lunghezze,
                                   n_testi, max_testi);
            }
        }
    }
}

size_t prefetch_traccia_da_journal(const char *dir_sessione,
                                   char *traccia, size_t cap)
{
    if (!dir_sessione || !traccia || cap == 0)
        return 0;
    traccia[0] = '\0';

    const char *percorso = ultimo_journal(dir_sessione);
    if (!percorso)
        return 0;

    FILE *f = fopen(percorso, "rb");
    if (!f)
        return 0;
    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        return 0;
    }
    long dim = ftell(f);
    if (dim <= 0) {
        fclose(f);
        return 0;
    }
    size_t leggi = (size_t)dim;
    long salta = 0;
    if (leggi > JOURNAL_MAX_BYTE) {
        salta = dim - (long)JOURNAL_MAX_BYTE;
        leggi = JOURNAL_MAX_BYTE;
    }
    if (fseek(f, salta, SEEK_SET) != 0) {
        fclose(f);
        return 0;
    }
    char *buf = malloc(leggi + 1);
    if (!buf) {
        fclose(f);
        return 0;
    }
    if (fread(buf, 1, leggi, f) != leggi) {
        free(buf);
        fclose(f);
        return 0;
    }
    fclose(f);
    buf[leggi] = '\0';
    if (salta > 0) {
        /* si parte dal confine di riga: la prima riga parziale e'
         * spazzatura, non un record */
        char *nl = memchr(buf, '\n', leggi);
        if (!nl) {
            free(buf);
            return 0;
        }
        leggi -= (size_t)(nl - buf) + 1;
        memmove(buf, nl + 1, leggi);
        buf[leggi] = '\0';
    }

    /* i confini di riga, dalla fine verso l'inizio: la coda e' il
     * pensiero piu' recente [P1] */
    size_t *righe = malloc((leggi + 1) * sizeof *righe);
    if (!righe) {
        free(buf);
        return 0;
    }
    size_t n_righe = 0;
    righe[n_righe++] = 0;
    for (size_t i = 0; i < leggi; i++)
        if (buf[i] == '\n') {
            buf[i] = '\0';
            righe[n_righe++] = i + 1;
        }

    /* i testi piu' recenti prima, con dedup: lo stesso pensiero puo'
     * viaggiare in piu' record (i retry lo rispediscono) */
    char *testi[64];
    size_t lunghezze[64];
    size_t n_testi = 0;

    for (size_t r = n_righe; r-- > 0 && n_testi < 64;) {
        const char *riga = buf + righe[r];
        if (*riga == '\0')
            continue;
        if (!strstr(riga, "\"kind\":\"completion\""))
            continue;                   /* pre-filtro: non si parse-a
                                           tutto il journal */
        jval_t *root = json_parse(riga, strlen(riga));
        if (!root)
            continue;
        raccogli_testi(root, testi, lunghezze, &n_testi, 64);
        json_libera(root);
    }
    free(righe);

    /* assembla dal piu' VECCHIO al piu' NUOVO: la coda della traccia
     * e' il pensiero vivo, e le finestre guardano la coda [P1] */
    /* il taglio NON porta via i piu' recenti [P1]: sotto cap, si salta
     * dall'inizio (i testi piu' vecchi, indici alti: testi[0] e' il
     * pensiero piu' nuovo) finche' la coda non ci sta. Pre-scansione
     * dai piu' nuovi: t_max = ultimo indice che entra, e la scrittura
     * resta dall'alba al crepuscolo, con la coda viva [P1].
     * POST MORTEM (giro del 21-11): tagliava la coda — proprio i testi
     * che le finestre guardano — perche' riempiva senza guardare. */
    size_t somma = 0, t_max = (size_t)-1;
    for (size_t t = 0; t < n_testi; t++) {
        somma += lunghezze[t] + 1;      /* il '\n'                         */
        if (somma > cap)
            break;
        t_max = t;
    }
    if (t_max == (size_t)-1)
        return 0;                       /* nemmeno il piu' nuovo entra */
    size_t scritti = 0;
    /* POST MORTEM (secondo giro): il ciclo qui sotto partiva da n_testi
     * fino a t_max+1: cioe' scriveva esattamente i testi SCARTATI e
     * saltava i tenuti (0..t_max); con tutto che entra, il range era
     * vuoto e la traccia usciva di lunghezza zero — il gate [P7] l'ha
     * preso subito. Il range giusto e' il complemento: da t_max al piu'
     * nuovo, sempre dal vecchio verso il nuovo, coda viva [P1]. */
    for (size_t t = t_max + 1; t-- > 0;) {
        size_t resto = cap - scritti;
        if (resto < 2)
            break;
        size_t prendi = lunghezze[t] < resto ? lunghezze[t] : resto;
        memcpy(traccia + scritti, testi[t], prendi);
        scritti += prendi;
        if (scritti < cap)
            traccia[scritti++] = '\n';
    }
    traccia[scritti < cap ? scritti : cap - 1] = '\0';
    for (size_t t = 0; t < n_testi; t++)
        free(testi[t]);                 /* le copie muoiono qui, la
                                           traccia e' assemblata     */
    free(buf);
    return scritti;
}

/* ---------------------------------------------------------- il consumatore */

struct pf_voce {
    char     chiave[PREFETCH_CHIAVE_MAX];
    size_t   chiave_len;
    double   confidenza;
    uint64_t costo_scoperta;
    uint64_t nata;          /* il giro del chiamante [P6]            */
    uint64_t gen;           /* la generazione che l'ha (ri)parcheggiata
                               [P7]: l'handle e' nel contesto finche'
                               questa e' la corrente                  */
    int      colpita;       /* il colpo conta UNA volta [P7]         */
};

struct prefetch_parcheggio {
    struct pf_voce *voci;
    size_t   capacita;
    size_t   n;
    char     ultima_gen[PREFETCH_GEN_MAX];
    uint64_t spesa_handle;
    uint64_t risparmio;
    uint64_t risparmio_libero;   /* la firma del bilancio [P8]      */
    uint64_t parcheggiate;
    uint64_t hit;
    uint64_t hit_libere;         /* arrivato da solo [P7]            */
    uint64_t hit_indotte;        /* l'handle era nel contesto [P7]   */
    uint64_t morte;
    uint64_t gen_seq;            /* le generazioni consumate, contate  */
    uint64_t consumazioni;       /* il passo della correzione [P11]  */
    uint64_t ultima_eval;        /* il dwell: mai flapping [P11]      */
    uint64_t snap_hit;           /* il delta si misura tra evaluationi */
    uint64_t snap_morte;
    double   soglia;             /* quella corrente, corretta [P11]  */
    uint32_t ttl;
};

prefetch_parcheggio_t *prefetch_parcheggio_apri(size_t capacita,
                                                uint32_t ttl)
{
    if (capacita == 0)
        capacita = PREFETCH_PARCHEGGIO_MAX;
    prefetch_parcheggio_t *p = calloc(1, sizeof *p);
    if (!p)
        return NULL;
    p->voci = calloc(capacita, sizeof *p->voci);
    if (!p->voci) {
        free(p);
        return NULL;
    }
    p->capacita = capacita;
    p->ttl = ttl ? ttl : PREFETCH_TTL_RICHIESTE;
    p->soglia = PREFETCH_SOGLIA;
    return p;
}

void prefetch_parcheggio_chiudi(prefetch_parcheggio_t *p)
{
    if (!p)
        return;
    free(p->voci);
    free(p);
}

/* la morte in batch [P6]: chi risponde paga un controllo solo */
static void spazza_morti(prefetch_parcheggio_t *p, uint64_t giro)
{
    size_t vive = 0;
    for (size_t i = 0; i < p->n; i++) {
        if (giro - p->voci[i].nata < p->ttl) {
            p->voci[vive++] = p->voci[i];
        } else if (!p->voci[i].colpita) {
            p->morte++;      /* speculazione inquinante, contata [P7] */
        }
    }
    p->n = vive;
}

/* la correzione della soglia [P11]: FUNZIONE PURA dei contatori.
 * Mai orologio da muro [I8], mai apprendimento persistente [P1]:
 * due run dallo stesso stato di contatori decidono lo stesso passo.
 * La finestra e' il DELTA tra evaluationi (dwell): dopo il
 * riscaldamento, ogni DWELL consumazioni si guarda indietro —
 * inquinamento > 3 x colpi -> piu' severa; colpi con inquinamento
 * a zero -> piu' coraggiosa; altrimenti tiene. */
static void correggi_soglia(prefetch_parcheggio_t *p)
{
    if (p->consumazioni <= PREFETCH_WARMUP)
        return;                         /* riscaldamento: la gobba del
                                           cold start non si tocca     */
    if ((p->consumazioni - PREFETCH_WARMUP) % PREFETCH_DWELL != 0)
        return;                         /* dwell: correzione solo a
                                           WARMUP + n*DWELL, mai flap  */
    p->ultima_eval = p->consumazioni;
    uint64_t d_hit   = p->hit   - p->snap_hit;
    uint64_t d_morte = p->morte - p->snap_morte;
    p->snap_hit   = p->hit;
    p->snap_morte = p->morte;
    if (d_morte > 3u * d_hit) {
        p->soglia += PREFETCH_SOGLIA_PASSO;
        if (p->soglia > PREFETCH_SOGLIA_MAX)
            p->soglia = PREFETCH_SOGLIA_MAX;
    } else if (d_hit > 0 && d_morte == 0) {
        p->soglia -= PREFETCH_SOGLIA_PASSO;
        if (p->soglia < PREFETCH_SOGLIA_MIN)
            p->soglia = PREFETCH_SOGLIA_MIN;
    }
}

size_t prefetch_consuma(prefetch_parcheggio_t *p, const char *percorso,
                        uint64_t giro)
{
    if (!p || !percorso)
        return 0;
    spazza_morti(p, giro);

    FILE *f = fopen(percorso, "rb");
    if (!f)
        return 0;
    char *buf = malloc(STAGING_MAX_BYTE);
    if (!buf) {
        fclose(f);
        return 0;
    }
    size_t letti = fread(buf, 1, STAGING_MAX_BYTE, f);
    fclose(f);
    if (letti == 0) {
        free(buf);
        return 0;
    }
    jval_t *root = json_parse(buf, letti);
    free(buf);
    if (!root)
        return 0;                       /* strappato = silenzio [P3]  */

    size_t gen_len = 0;
    const char *gen = json_str(json_get(root, "gen"), &gen_len);
    if (!gen || gen_len >= PREFETCH_GEN_MAX ||
        strcmp(gen, p->ultima_gen) == 0) {
        json_libera(root);
        return 0;                       /* una generazione, un colpo
                                           solo [P3] */
    }
    /* la generazione accettata: la sua seq marca ogni voce che sta
     * per nascere (o rinfrescarsi) [P7], e la consumazione conta il
     * passo della correzione [P11] */
    p->gen_seq++;
    p->consumazioni++;
    correggi_soglia(p);
    int valido = 0;
    uint64_t handle = (uint64_t)json_num(json_get(root, "handle"),
                                         &valido);
    if (!valido)
        handle = 0;

    const jval_t *voci = json_get(root, "voci");
    size_t parcheggiate = 0;
    if (voci && voci->tipo == J_ARR) {
        for (size_t i = 0; i < voci->n; i++) {
            size_t kl = 0;
            const char *k = json_str(json_get(voci->figli[i], "k"), &kl);
            if (!k || kl == 0 || kl >= PREFETCH_CHIAVE_MAX)
                continue;
            int cv = 0, bv = 0;
            double c = json_num(json_get(voci->figli[i], "c"), &cv);
            uint64_t b = (uint64_t)json_num(json_get(voci->figli[i], "b"),
                                            &bv);
            if (!cv)
                c = 0;
            if (!bv)
                b = 0;

            /* gia' parcheggiata: la ri-conferma rinfresca la nascita
             * (il pensiero la indica DI NUOVO) e tiene il meglio */
            size_t v = 0;
            while (v < p->n &&
                   (p->voci[v].chiave_len != kl ||
                    memcmp(p->voci[v].chiave, k, kl) != 0))
                v++;
            if (v < p->n) {
                if (c > p->voci[v].confidenza) {
                    p->voci[v].confidenza     = c;
                    p->voci[v].costo_scoperta = b;
                }
                p->voci[v].nata = giro;
                p->voci[v].gen  = p->gen_seq;  /* rinfrescata: l'handle
                                                  torna nel contesto [P7] */
                continue;
            }
            if (p->n < p->capacita) {
                v = p->n++;
            } else {
                /* pieno: la speculazione peggiore cede il posto */
                size_t peggiore = 0;
                for (size_t w = 1; w < p->n; w++)
                    if (p->voci[w].confidenza <
                        p->voci[peggiore].confidenza)
                        peggiore = w;
                if (c <= p->voci[peggiore].confidenza)
                    continue;
                v = peggiore;
            }
            memcpy(p->voci[v].chiave, k, kl);
            p->voci[v].chiave[kl] = '\0';
            p->voci[v].chiave_len     = kl;
            p->voci[v].confidenza     = c;
            p->voci[v].costo_scoperta = b;
            p->voci[v].nata           = giro;
            p->voci[v].gen            = p->gen_seq;
            p->voci[v].colpita        = 0;
            parcheggiate++;
        }
    }
    p->parcheggiate += parcheggiate;
    p->spesa_handle += handle;
    snprintf(p->ultima_gen, sizeof p->ultima_gen, "%s", gen);
    json_libera(root);
    return parcheggiate;
}

int prefetch_tocca(prefetch_parcheggio_t *p, const char *chiave,
                   size_t klen, uint64_t giro)
{
    if (!p || !chiave)
        return 0;
    for (size_t i = 0; i < p->n; i++) {
        if (p->voci[i].chiave_len != klen ||
            memcmp(p->voci[i].chiave, chiave, klen) != 0)
            continue;
        if (giro - p->voci[i].nata >= p->ttl)
            return 0;                   /* morta: il colpo non c'e'   */
        if (!p->voci[i].colpita) {
            p->voci[i].colpita = 1;
            p->hit++;
            p->risparmio += p->voci[i].costo_scoperta;
            /* il conto onesto [P7]: la frontiera e' la generazione.
             * Nata o rinfrescata nella corrente = l'handle era nel
             * contesto: la domanda l'ha generata l'hook (INDOTTO);
             * una generazione fa = l'agente e' arrivato da solo
             * (LIBERO, risparmio pieno e firmato [P8]) */
            if (p->voci[i].gen == p->gen_seq) {
                p->hit_indotte++;
            } else {
                p->hit_libere++;
                p->risparmio_libero += p->voci[i].costo_scoperta;
            }
        }
        return 1;
    }
    return 0;
}

void prefetch_stat(const prefetch_parcheggio_t *p, uint64_t giro,
                   uint64_t *parcheggiate, uint64_t *vive,
                   uint64_t *hit, uint64_t *morte,
                   uint64_t *spesa_handle, uint64_t *risparmio,
                   uint64_t *hit_libere, uint64_t *hit_indotte,
                   uint64_t *risparmio_libero)
{
    if (!p) {
        if (parcheggiate) *parcheggiate = 0;
        if (vive)         *vive = 0;
        if (hit)          *hit = 0;
        if (morte)        *morte = 0;
        if (spesa_handle) *spesa_handle = 0;
        if (risparmio)    *risparmio = 0;
        if (hit_libere)   *hit_libere = 0;
        if (hit_indotte)  *hit_indotte = 0;
        if (risparmio_libero) *risparmio_libero = 0;
        return;
    }
    uint64_t v = 0;
    for (size_t i = 0; i < p->n; i++)
        if (giro - p->voci[i].nata < p->ttl)
            v++;
    if (parcheggiate) *parcheggiate = p->parcheggiate;
    if (vive)         *vive = v;
    if (hit)          *hit = p->hit;
    if (morte)        *morte = p->morte;
    if (spesa_handle) *spesa_handle = p->spesa_handle;
    if (risparmio)    *risparmio = p->risparmio;
    if (hit_libere)   *hit_libere = p->hit_libere;
    if (hit_indotte)  *hit_indotte = p->hit_indotte;
    if (risparmio_libero) *risparmio_libero = p->risparmio_libero;
}

double prefetch_soglia_corrente(const prefetch_parcheggio_t *p)
{
    return p ? p->soglia : PREFETCH_SOGLIA;
}

/* ------------------------------------------- [P13] il grafo appreso dall'uso
 *
 * Il contratto sta in prefetch.h, in testa al blocco [P13]: qui la
 * meccanica. Tre operazioni e nient'altro — imparare un turno, decadere
 * con l'eta', accendere i vicini di un seme — perche' un grafo che fa
 * altro e' un motore nuovo, e questo e' un segnale in piu'.
 */

typedef struct {
    char     chiave[PREFETCH_ASSOC_CHIAVE];
    size_t   klen;
    prefetch_vicino_t vicino[PREFETCH_ASSOC_GRADO];
    int      usato;
} assoc_nodo_t;

struct prefetch_assoc {
    assoc_nodo_t *nodo;
    size_t        capacita;   /* potenza di due: maschera, non modulo   */
    size_t        usati;
};

static uint32_t assoc_hash(const char *k, size_t n)
{
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < n; i++) {
        h ^= (uint32_t)(unsigned char)k[i];
        h *= 16777619u;
    }
    return h;
}

/* IL PESO CHE VALE ADESSO. Dimezza a ogni PREFETCH_ASSOC_EMIVITA di eta':
 * intero, deterministico, e l'eta' e' quella del CHIAMANTE [I8]. Un
 * contatore che non decade e' un grafo che ricorda per sempre il primo
 * giorno — e in una memoria di lavoro il primo giorno e' il meno utile.
 * L'eta' "negativa" (orfano, file riavvolto) non decade: si crede al
 * chiamante invece di inventare un decadimento. */
static uint16_t assoc_peso_eff(uint16_t peso, uint32_t ultimo, uint32_t adesso)
{
    if ((int32_t)(adesso - ultimo) <= 0)
        return peso;
    uint32_t eta = (adesso - ultimo) / PREFETCH_ASSOC_EMIVITA;
    if (eta >= 16)
        return 0;                     /* sotto 1/65536: spenta           */
    return (uint16_t)(peso >> eta);
}

/* l'indirizzamento e' aperto, lineare, e NON cancella: un nodo si scrive
 * solo in uno slot vuoto, quindi la catena di ricerca non si spezza mai.
 * Per questo, a tabella piena, il grafo SMETTE di imparare chiavi nuove
 * (dichiarato in prefetch.h) invece di riciclare uno slot: riciclare
 * romperebbe le catene in silenzio, e un grafo che perde vicini senza
 * dirlo e' peggio di un grafo fermo. */
static assoc_nodo_t *assoc_cerca(const prefetch_assoc_t *a,
                                 const char *k, size_t n)
{
    if (!a || !a->capacita || !k || n == 0)
        return NULL;
    size_t i = assoc_hash(k, n) & (a->capacita - 1);
    for (size_t passo = 0; passo < a->capacita; passo++) {
        assoc_nodo_t *nd = &a->nodo[i];
        if (!nd->usato)
            return NULL;
        if (nd->klen == n && memcmp(nd->chiave, k, n) == 0)
            return nd;
        i = (i + 1) & (a->capacita - 1);
    }
    return NULL;
}

static assoc_nodo_t *assoc_nodo(prefetch_assoc_t *a, const char *k, size_t n)
{
    assoc_nodo_t *nd = assoc_cerca(a, k, n);
    if (nd)
        return nd;
    if (a->usati >= a->capacita)
        return NULL;                  /* il grafo e' fermo, e lo dice    */
    size_t i = assoc_hash(k, n) & (a->capacita - 1);
    while (a->nodo[i].usato)
        i = (i + 1) & (a->capacita - 1);
    nd = &a->nodo[i];
    memcpy(nd->chiave, k, n);
    nd->chiave[n] = 0;
    nd->klen = n;
    nd->usato = 1;
    a->usati++;
    return nd;
}

/* il legame da->a_chiave: satura, si rinfresca, e se i vicini sono tutti
 * presi cede il posto a quello PIU' SPENTO adesso (non al primo). */
static void assoc_rinforza(prefetch_assoc_t *a, const char *da, size_t dl,
                           const char *con, size_t cl, uint32_t adesso)
{
    assoc_nodo_t *nd = assoc_nodo(a, da, dl);
    if (!nd)
        return;
    int libero = -1, peggiore = -1;
    uint16_t minimo = 0xFFFF;
    for (size_t v = 0; v < PREFETCH_ASSOC_GRADO; v++) {
        prefetch_vicino_t *vc = &nd->vicino[v];
        if (vc->chiave[0] == 0) {
            if (libero < 0)
                libero = (int)v;
            continue;
        }
        size_t vl = strlen(vc->chiave);
        if (vl == cl && memcmp(vc->chiave, con, cl) == 0) {
            if (vc->peso < PREFETCH_ASSOC_PESO_MAX)
                vc->peso++;
            vc->ultimo = adesso;
            return;
        }
        uint16_t p = assoc_peso_eff(vc->peso, vc->ultimo, adesso);
        if (p <= minimo) {
            minimo = p;
            peggiore = (int)v;
        }
    }
    if (libero < 0)
        libero = peggiore;
    if (libero < 0)
        return;
    memcpy(nd->vicino[libero].chiave, con, cl);
    nd->vicino[libero].chiave[cl] = 0;
    nd->vicino[libero].peso = 1;
    nd->vicino[libero].ultimo = adesso;
}

prefetch_assoc_t *prefetch_assoc_apri(void)
{
    prefetch_assoc_t *a = calloc(1, sizeof *a);
    if (!a)
        return NULL;
    a->capacita = PREFETCH_ASSOC_NODI;
    a->nodo = calloc(a->capacita, sizeof *a->nodo);
    if (!a->nodo) {
        free(a);
        return NULL;
    }
    return a;
}

void prefetch_assoc_chiudi(prefetch_assoc_t *a)
{
    if (!a)
        return;
    free(a->nodo);
    free(a);
}

size_t prefetch_assoc_impara(prefetch_assoc_t *a,
                             const char *const chiavi[], size_t n,
                             uint32_t adesso)
{
    if (!a || !chiavi || n < 2)
        return 0;
    if (n > PREFETCH_ASSOC_TURNO_MAX)
        n = PREFETCH_ASSOC_TURNO_MAX;  /* il turno che si lega e' corto:
                                        * un turno da venti chiavi legherebbe
                                        * tutto con tutto, che e' rumore */
    size_t legami = 0;
    for (size_t i = 0; i < n; i++) {
        size_t dl = chiavi[i] ? strlen(chiavi[i]) : 0;
        if (dl == 0 || dl >= PREFETCH_ASSOC_CHIAVE)
            continue;
        for (size_t j = 0; j < n; j++) {
            if (i == j)
                continue;
            size_t cl = chiavi[j] ? strlen(chiavi[j]) : 0;
            if (cl == 0 || cl >= PREFETCH_ASSOC_CHIAVE)
                continue;
            assoc_rinforza(a, chiavi[i], dl, chiavi[j], cl, adesso);
            legami++;
        }
    }
    return legami;
}

size_t prefetch_assoc_vicini(const prefetch_assoc_t *a,
                             const char *chiave, size_t klen,
                             uint32_t adesso,
                             prefetch_vicino_t out[], size_t max)
{
    if (!a || !chiave || !out || max == 0)
        return 0;
    const assoc_nodo_t *nd = assoc_cerca(a, chiave, klen);
    if (!nd)
        return 0;
    size_t n = 0;
    for (size_t v = 0; v < PREFETCH_ASSOC_GRADO && n < max; v++) {
        if (nd->vicino[v].chiave[0] == 0)
            continue;
        uint16_t p = assoc_peso_eff(nd->vicino[v].peso,
                                    nd->vicino[v].ultimo, adesso);
        if (p == 0)
            continue;                 /* spenta: non si accende niente   */
        out[n] = nd->vicino[v];
        out[n].peso = p;
        n++;
    }
    return n;
}

size_t prefetch_assoc_nodi(const prefetch_assoc_t *a)
{
    return a ? a->usati : 0;
}

/* ------------------------------------------------- [P13] i compagni accesi
 *
 * IL GESTO, IN DUE RIGHE. [P12] ha gia' deciso: il turno ha staccato un
 * seme, altrimenti non saremmo qui. Il seme e' una chiave che ASSOMIGLIA
 * alla domanda; l'associazione porta la chiave che la domanda non puo'
 * nominare — quella che l'utente ha sempre usato insieme a questa, e che
 * nessun confronto di stringhe trovera' mai.
 *
 * LE TRE REGOLE, e perche' ognuna e' un guardiano.
 *  1. Senza semi non si accende niente. E' la ragione per cui il prefill
 *     semantico non puo' allagare i turni estranei: la porta [P12] resta
 *     l'unica porta, e un turno che non stacca nessuno resta muto [C3].
 *  2. Il compagno non scavalca chi l'ha acceso: confidenza = seme * forza,
 *     con forza <= 1. Una voce associata e' un "forse" DICHIARATO, e la
 *     sua confidenza e' confrontabile con le altre perche' viene dalle
 *     stesse due cose (il seme e il legame), non da una scala nuova.
 *  3. Il dedup [P4] e il db restano sovrani: il compagno deve essere una
 *     chiave VIVA adesso (il grafo non e' una seconda verita' [I1]) e non
 *     deve essere gia' nella traccia. Se il budget di byte e' stretto, il
 *     compagno e' il primo a cadere — il seme viene prima per costruzione.
 */
#define PREFETCH_ASSOC_SEMI 4        /* quanti semi accendono, al massimo  */

static void associa_vicini(const motore_risposta_t chiavi[], size_t n_chiavi,
                           prefetch_predizione_t cand[], size_t *n_cand,
                           const prefetch_assoc_t *a, uint32_t adesso,
                           const char *traccia, size_t tlen)
{
    size_t semi = *n_cand < PREFETCH_ASSOC_SEMI ? *n_cand : PREFETCH_ASSOC_SEMI;
    for (size_t s = 0; s < semi; s++) {
        size_t kl = cand[s].chiave_len;
        if (kl == 0 || kl >= PREFETCH_ASSOC_CHIAVE)
            continue;
        prefetch_vicino_t vic[PREFETCH_ASSOC_GRADO];
        size_t nv = prefetch_assoc_vicini(a, cand[s].chiave, kl, adesso,
                                          vic, PREFETCH_ASSOC_GRADO);
        for (size_t v = 0; v < nv; v++) {
            size_t vl = strlen(vic[v].chiave);
            if (vl == 0 || vl >= PREFETCH_CHIAVE_MAX)
                continue;
            if (memmem_traccia(traccia, tlen, vic[v].chiave, vl))
                continue;                     /* [P4] gia' in vista       */
            int gia = 0;
            for (size_t i = 0; i < *n_cand && !gia; i++)
                if (cand[i].chiave_len == vl
                    && memcmp(cand[i].chiave, vic[v].chiave, vl) == 0)
                    gia = 1;
            if (gia)
                continue;
            /* la chiave deve essere VIVA: si cerca fra quelle che il
             * motore ha appena elencato, e si prende il suo costo vero */
            for (size_t c = 0; c < n_chiavi; c++) {
                if (chiavi[c].chiave_len != vl)
                    continue;
                if (memcmp(chiavi[c].chiave, vic[v].chiave, vl) != 0)
                    continue;
                double forza = (double)vic[v].peso
                             / (double)PREFETCH_ASSOC_PESO_PIENO;
                if (forza > 1.0)
                    forza = 1.0;
                inserisci_candidato(cand, n_cand, vic[v].chiave, vl,
                                    cand[s].confidenza * forza,
                                    43 + (uint64_t)vl
                                    + (uint64_t)chiavi[c].valore_len, 1);
                break;
            }
        }
    }
}

size_t prefetch_predici_associativo(motore_t *m, const prefetch_assoc_t *a,
                                    const prefetch_lessico_t *lessico,
                                    uint32_t adesso,
                                    const char *traccia, size_t tlen,
                                    prefetch_predizione_t pred[],
                                    size_t max_pred)
{
    if (!m)
        return 0;
    motore_risposta_t *chiavi = NULL;
    size_t n_chiavi = prefetch_elenco_chiavi(m, PREFETCH_CHIAVI_MAX, &chiavi);
    if (!chiavi)
        return 0;
    return predici_core(chiavi, n_chiavi, traccia, tlen, pred, max_pred,
                        PREFETCH_SOGLIA_PREFILL, 1, 1, lessico, a, adesso);
}
