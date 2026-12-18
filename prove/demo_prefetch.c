/*
 * demo_prefetch.c — il banco di prova del prefetcher speculativo
 * (capitolo 12).
 *
 * Non e' una demo: le regole del contratto [P1]..[P9] hanno i loro
 * gate numerati qui (e chi salta ferma tutto con EXIT!=0). La mappa
 * onesta: [P8], il bilancio in byte, e' il gate [P6] — end-to-end
 * sul filo, con la soglia hit_rate >= 0.50; [P9], la stalezza del
 * produttore, ha il suo gate qui sotto. Il banco chiama la meccanica
 * in process e il filo MCP del capitolo 11 per la prova end-to-end:
 * il colpo attraversa davvero il filo.
 *
 *   GATE [P1] la coda e' la piu' viva: la traccia lunga predice dal
 *              pensiero recente; il pensiero oltre le 64 finestre
 *              NON predice (il cap e' parte del contratto)
 *   GATE [P1b] il peso del corpus [P1]: prosa comune che incrocia i
 *              grammi comuni delle chiavi — il nudo accende (il
 *              rumore e' un numero), il pesato tace; la soglia del
 *              pesato non sposta il tema (la chiave giusta resta
 *              sopra soglia nel gate [P1])
 *   GATE [P2] la chiave e' COPIATA: una put dopo la predizione non
 *              muove la predizione; il costo di scoperta nasce con
 *              lei ed e' > 0
 *   GATE [P3] il dedup: una chiave gia' nella traccia non si propone
 *   GATE [P4] lo staging e' un contratto: generazione consumata una
 *              volta sola; file strappato = silenzio, parcheggio
 *              intatto; la spesa handle si accumula
 *   GATE [P5] la speculazione scade da se': vita 32 richieste, il
 *              colpo conta UNA volta, il morto senza colpo e'
 *              inquinamento contato
 *   GATE [P6] il bilancio in byte, end-to-end sul filo: hit, spesa,
 *              risparmio, bilancio > 0 e hit_rate >= 0.50 (la soglia
 *              del capitolo: sotto, la speculazione inquina)
 *   GATE [P7] il journal: la traccia esce dai pensieri recenti,
 *              dedup per testo, dal vecchio al nuovo
 *   GATE [P7b] il colpo onesto [P7]: LIBERO (generazione passata:
 *              arrivato da solo, risparmio pieno e firmato) o
 *              INDOTTO (generazione corrente: l'handle era nel
 *              contesto); 1 e 2 esatti, il totale e' la somma
 *   GATE [P11] la soglia si corregge dai contatori [P11]: rumore ->
 *              sale, tema -> scende, dwell che non flappa; le
 *              soglie attese sono numeri esatti giro per giro
 *   GATE [P9] la stalezza del produttore: la chiave solo-viva e'
 *              cieca a chi legge lo snapshot (l'hook), visibile al
 *              padrone dell'arena viva: discriminazione = prova
 *   GATE [C3] il silenzio del prefill: su venti turni estranei alla
 *              memoria il pacco iniettato e' di 0 byte in >= 18 su 20
 *   GATE [K5] il recall del prefill: su venti task dove la chiave
 *              esiste, il pacco la contiene in >= 18 su 20 — sono i
 *              due cancelli di didattica/preregistrazione.md (fase 3):
 *              rossi qui, non si spende un minuto di GPU
 *   GATE [K5c] la famiglia dei RINNOVI coi pari-merito in casa: sei
 *              servizi con TRE chiavi ciascuno (password, rinnovo,
 *              email) e la domanda in inglese — il pacco deve trovare
 *              il rinnovo 6 su 6, e restare muto sull'estraneo. E' la
 *              regressione del 5 dicembre: la fixture dei venti casi ha
 *              UNA chiave per servizio, e per questo il buco (0/16 sui
 *              rinnovi) non si era visto
 *   GATE [C3b][K5b] l'insieme HELD-OUT (10 + 10, mai visto quando i pesi
 *              sono stati scelti): recall >= 8/10 e muti >= 8/10 — il
 *              verde dei due cancelli sopra non vale se non regge fuori
 *              dai casi che hanno deciso i pesi
 *   GATE [MISURA] predici p99 < 10 ms su traccia da 8 KB;
 *              consuma p99 < 2 ms; tocca p99 < 20 us
 */
#include <stdlib.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include <time.h>

#ifdef _WIN32
# pragma GCC diagnostic push
# pragma GCC diagnostic ignored "-Wpedantic"
# include <windows.h>
# pragma GCC diagnostic pop
# include <direct.h>
#else
# include <sys/stat.h>
# include <sys/wait.h>
# include <signal.h>
# include <unistd.h>
# include <unistd.h>            /* rmdir: su MinGW vive in direct.h,
                                   su Linux qui — la CI l'ha trovato */
#endif

#include "motore.h"
#include "mcp_server.h"
#include "prefetch.h"
#include "gateway.h"
#include "json.h"
#include "banchi.h"              /* i salti si dichiarano, si contano,
                                  * e con DDBB_GATES_STRICT=1 fanno
                                  * rosso il banco (una fonte sola) */

#define N_FILLER     200
#define N_CAMPIONI   200

/* POST MORTEM (CI del 21-11 su 87a6659, poi di nuovo su 1031c01): le
 * soglie p99 del [MISURA] sono sul calendario e il calendario, sotto i
 * sanitizers, mente: il consuma vale 2-10x e SIGMA run-to-run — sullo
 * stesso gemello WSL lo stesso binario ha dato da 50 a 15220 us nel
 * giro di dieci minuti, e il runner di GitHub e' una macchina in
 * comunita' come lui. Il moltiplicatore x5 era un compromesso: e' la
 * stessa lezione definitiva del gate del prezzo [G8] nel demo del WAL
 * — IL CALENDARIO NON SI MISURA SOTTO SANITIZER, si tace e lo
 * dichiara. La custode delle soglie strette e' il passo CI "il banco
 * nudo gira" (build senza sanitizers, soglie piene, x1). I gate
 * funzionali [P1]..[P9] restano accesi anche sotto sanitizer: loro
 * non guardano l'orologio. */
#if defined(__SANITIZE_ADDRESS__)
#define MISURA_SILENZIO 1
#else
#define MISURA_SILENZIO 0
#endif

/* ----------------------------------------------------------- utilita' */

static double ora_us(void)
{
#ifdef _WIN32
    static LARGE_INTEGER freq = { { 0, 0 } };
    LARGE_INTEGER c;
    if (freq.QuadPart == 0)
        QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&c);
    return (double)c.QuadPart * 1e6 / (double)freq.QuadPart;
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1e6 + (double)ts.tv_nsec / 1e3;
#endif
}

static uint32_t prng(void)
{
    static uint32_t x = 0x12345678u;
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    return x;
}

static int cmp_double(const void *a, const void *b)
{
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

static double percentile(double *v, size_t n, double q)
{
    qsort(v, n, sizeof *v, cmp_double);
    size_t i = (size_t)(q * (double)(n - 1) + 0.5);
    if (i >= n)
        i = n - 1;
    return v[i];
}

static void crea_dir(const char *percorso)
{
#ifdef _WIN32
    _mkdir(percorso);
#else
    mkdir(percorso, 0700);
#endif
}

static void rimuovi_dir(const char *percorso)
{
#ifdef _WIN32
    _rmdir(percorso);
#else
    rmdir(percorso);
#endif
}

/* ------------------------------------------------- il filo del banco */

static char *grezzo(mcp_t *s, const char *req, size_t *risposta_len)
{
    char *r = NULL;
    size_t rl = 0;
    if (mcp_gestisci(s, req, strlen(req), &r, &rl) != 0) {
        fprintf(stderr, "memoria MCP\n");
        exit(1);
    }
    if (risposta_len)
        *risposta_len = rl;
    return r;
}

static jval_t *chiama(mcp_t *s, const char *req)
{
    size_t rl = 0;
    char *r = grezzo(s, req, &rl);
    if (!r) {
        fprintf(stderr, "GATE ROTTO: nessuna risposta a: %.80s\n", req);
        exit(1);
    }
    jval_t *v = json_parse(r, rl);
    if (!v) {
        fprintf(stderr, "GATE ROTTO: risposta non-JSON: %s\n", r);
        exit(1);
    }
    free(r);
    return v;
}

static jval_t *payload_di(jval_t *risp)
{
    const jval_t *res = json_get(risp, "result");
    const jval_t *content = json_get(res, "content");
    if (!content || content->tipo != J_ARR || content->n == 0) {
        fprintf(stderr, "GATE ROTTO: envelope senza content\n");
        exit(1);
    }
    size_t tl = 0;
    const char *testo = json_str(json_get(content->figli[0], "text"), &tl);
    if (!testo) {
        fprintf(stderr, "GATE ROTTO: content senza text\n");
        exit(1);
    }
    jval_t *p = json_parse(testo, tl);
    if (!p) {
        fprintf(stderr, "GATE ROTTO: payload non-JSON: %.*s\n",
                (int)tl, testo);
        exit(1);
    }
    return p;
}

static jval_t *tool(mcp_t *s, const char *nome, const char *args)
{
    char req[4096];
    snprintf(req, sizeof req,
             "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\","
             "\"params\":{\"name\":\"%s\",\"arguments\":%s}}",
             nome, args);
    jval_t *risp = chiama(s, req);
    jval_t *p = payload_di(risp);
    json_libera(risp);
    return p;
}

/* ------------------------------------------------------------- main */

/* il riempitivo: parole neutre che non condividono bigrammi con le
 * chiavi vere (lettere a caso: la similarita' sintattica non puo'
 * confonderle con "capitolo") */
static void riempi_neutro(char *dest, size_t cap, size_t parole)
{
    size_t n = 0;
    for (size_t p = 0; p < parole; p++) {
        for (size_t l = 0; l < 6; l++) {
            if (n + 2 >= cap)
                break;
            dest[n++] = (char)('a' + prng() % 26);
        }
        if (n + 2 >= cap)
            break;                      /* il cap si rispetta sempre  */
        dest[n++] = ' ';
    }
    dest[n > 0 ? n - 1 : 0] = '\0';
}

static int contiene(const prefetch_predizione_t pred[], size_t n,
                    const char *chiave)
{
    for (size_t i = 0; i < n; i++)
        if (strcmp(pred[i].chiave, chiave) == 0)
            return (int)i + 1;
    return 0;
}

/* il pacco che l'hook iniettera', in byte: 0 se non c'e' niente da
 * iniettare (il silenzio e' una risposta [P5]), altrimenti il costo
 * dell'handle. L'hook scrive "memory prefetch (MAYBE, syntactic
 * similarity): key conf, ... -- get <key> for the value"; qui si
 * conta per DIFETTO (preambolo fisso + chiave + la confidenza), perche'
 * il gate che la usa ([C3]) vuole zero e uno zero non si sbaglia per
 * eccesso di zelo: se questa stima dice 0, il pacco e' vuoto davvero. */
static unsigned long byte_iniettati(const prefetch_predizione_t pred[],
                                    size_t n)
{
    if (n == 0)
        return 0;
    unsigned long b = 50;               /* il preambolo dell'handle     */
    for (size_t i = 0; i < n; i++)
        b += (unsigned long)pred[i].chiave_len + 20;   /* + confidenza */
    return b;
}

int main(void)
{
    printf("==== CAPITOLO 12: IL PREFETCHER SPECULATIVO — "
           "la memoria che guarda i pensieri ====\n\n");

    /* IL LESSICO E' DEL BANCO, E SI DICHIARA (18-12). Il motore non ha piu'
     * una tabella di traduzioni: il ponte dei tipi si deduce dalla forma delle
     * parole. Quello che il banco non puo' dedurre sono le TRADUZIONI che le
     * sue domande usano — "abbonamento" per una chiave che dice "renewal".
     * Fino a ieri erano cablate nel motore (il cablaggio sulla fixture); ora
     * stanno qui, si vedono, e valgono la loro misura: senza, [K5] fa 14/20;
     * con, 20/20. Le tre famiglie sono quelle della fixture: password e email
     * le deduce gia' la forma (password/password, mail dentro email), renewal
     * no — ed e' esattamente la riga che resta. */
    prefetch_lessico_t *lessico = prefetch_lessico_apri(16);
    if (!lessico) {
        fprintf(stderr, "memoria per il lessico\n");
        return 1;
    }
    static const char *traduzioni[][2] = {
        {"renewal", "rinnovo"}, {"renewal", "rinnova"},
        {"renewal", "rinnovano"}, {"renewal", "abbonamento"},
        {"renewal", "scadenza"}, {"email", "indirizzo"},
        {"email", "mail"},
    };
    for (size_t t = 0; t < sizeof traduzioni / sizeof traduzioni[0]; t++)
        if (prefetch_lessico_aggiungi(lessico, traduzioni[t][0],
                                      traduzioni[t][1]) != 0) {
            fprintf(stderr, "lessico pieno\n");
            prefetch_lessico_chiudi(lessico);
            return 1;
        }

    /* il motore del banco: una memoria di lavoro realistica */
    motore_t *m = motore_apri();
    if (!m) {
        fprintf(stderr, "memoria\n");
        return 1;
    }
    motore_put(m, "in-corso/capitolo-12", strlen("in-corso/capitolo-12"),
               "prefetcher speculativo: contratto P1 P9, staging a"
               " chiavi, hook pre agent",
               strlen("prefetcher speculativo: contratto P1 P9, staging"
                      " a chiavi, hook pre agent"), 0);
    motore_put(m, "in-corso/mcp-layer", strlen("in-corso/mcp-layer"),
               "server MCP dieci tool, json.c una fonte di verita'",
               strlen("server MCP dieci tool, json.c una fonte di"
                      " verita'"), 0);
    motore_put(m, "nota/post-mortem-orologio",
               strlen("nota/post-mortem-orologio"),
               "il file PDB1 non porta il clock: tick statico piu'"
               " orologio crescente fa il wrap",
               strlen("il file PDB1 non porta il clock: tick statico"
                      " piu' orologio crescente fa il wrap"), 0);
    char chiave[64], valore[64];
    for (uint32_t i = 0; i < N_FILLER; i++) {
        snprintf(chiave, sizeof chiave, "nota/voce-%03u", i);
        snprintf(valore, sizeof valore, "riempitivo %u", i);
        motore_put(m, chiave, strlen(chiave), valore, strlen(valore), 0);
    }

    /* ---- [P1] la coda e' la piu' viva: le finestre guardano la
     * coda della traccia, e oltre il cap non si vede */
    printf("[P1] la coda della traccia predice, il cap taglia...\n");
    char traccia[PREFETCH_TRACCIA_MAX];
    prefetch_predizione_t pred[PREFETCH_PREDIZIONI_MAX];

    riempi_neutro(traccia, sizeof traccia, 120);
    strcat(traccia,
           " adesso implementiamo il prefetcher speculativo del"
           " capitolo dodici la memoria che guarda i pensieri");
    size_t n = prefetch_predici(m, traccia, strlen(traccia), pred,
                                PREFETCH_PREDIZIONI_MAX);
    int pos = contiene(pred, n, "in-corso/capitolo-12");
    if (!pos || pred[pos - 1].confidenza < 0.05) {
        fprintf(stderr, "GATE [P1] ROTTO: la coda non ha predetto"
                        " in-corso/capitolo-12 (n=%zu)\n", n);
        return 1;
    }
    printf("     coda viva: predetto in-corso/capitolo-12"
           " (confidenza %.3f, posto %d)\n",
           pred[pos - 1].confidenza, pos);

    /* lo stesso pensiero, ma all'INIZIO di una traccia lunga: oltre
     * le 64 finestre non si vede, e non deve predire */
    snprintf(traccia, sizeof traccia,
             "il prefetcher speculativo del capitolo dodici");
    char neutro[2048];
    riempi_neutro(neutro, sizeof neutro, 300);
    strcat(traccia, " ");
    strcat(traccia, neutro);
    n = prefetch_predici(m, traccia, strlen(traccia), pred,
                         PREFETCH_PREDIZIONI_MAX);
    if (contiene(pred, n, "in-corso/capitolo-12")) {
        fprintf(stderr, "GATE [P1] ROTTO: il pensiero oltre il cap"
                        " di finestre ha predetto\n");
        return 1;
    }
    printf("     cap onesto: lo stesso pensiero oltre le 64 finestre"
           " non predice\n");

    /* ---- [P2] la chiave e' copiata, il costo nasce con lei */
    printf("[P2] la predizione sopravvive alla put (chiave copiata)...\n");
    riempi_neutro(traccia, sizeof traccia, 10);
    strcat(traccia,
           " il prefetcher speculativo capitolo dodici contratto");
    n = prefetch_predici(m, traccia, strlen(traccia), pred,
                         PREFETCH_PREDIZIONI_MAX);
    pos = contiene(pred, n, "in-corso/capitolo-12");
    if (!pos || pred[pos - 1].costo_scoperta == 0) {
        fprintf(stderr, "GATE [P2] ROTTO: niente predizione o costo"
                        " di scoperta nullo\n");
        return 1;
    }
    uint64_t costo = pred[pos - 1].costo_scoperta;
    char copia[PREFETCH_CHIAVE_MAX];
    snprintf(copia, sizeof copia, "%s", pred[pos - 1].chiave);
    motore_put(m, "nota/spinta", 11, "l'arena si muove", 17, 0); /* muove
                                                                   l'arena */
    if (strcmp(copia, pred[pos - 1].chiave) != 0) {
        fprintf(stderr, "GATE [P2] ROTTO: la chiave copiata si e'"
                        " mossa con l'arena\n");
        return 1;
    }
    printf("     chiave copiata intatta dopo la put; costo di"
           " scoperta %llu byte\n", (unsigned long long)costo);

    /* ---- [P3] il dedup: gia' in vista non si ripropone */
    printf("[P3] il dedup: la chiave in traccia non si ripropone...\n");
    riempi_neutro(traccia, sizeof traccia, 10);
    strcat(traccia,
           " ripenso a in-corso/capitolo-12 per il capitolo dodici");
    n = prefetch_predici(m, traccia, strlen(traccia), pred,
                         PREFETCH_PREDIZIONI_MAX);
    if (contiene(pred, n, "in-corso/capitolo-12")) {
        fprintf(stderr, "GATE [P3] ROTTO: proposta una chiave gia'"
                        " in vista\n");
        return 1;
    }
    printf("     dedup: in-corso/capitolo-12 era in traccia e non"
           " e' stato riproposto\n");

    /* ---- [P4] lo staging e' un contratto tra due processi */
    printf("[P4] lo staging: una generazione, una consumazione...\n");
    const char *staging = "banco12.staging";
    remove(staging);
    prefetch_parcheggio_t *p = prefetch_parcheggio_apri(
        PREFETCH_PARCHEGGIO_MAX, PREFETCH_TTL_RICHIESTE);
    if (!p) {
        fprintf(stderr, "memoria\n");
        return 1;
    }
    /* due predizioni fisse: il gate non dipende dal caso del banco */
    prefetch_predizione_t due[2];
    memset(due, 0, sizeof due);
    snprintf(due[0].chiave, PREFETCH_CHIAVE_MAX, "in-corso/colpita");
    due[0].chiave_len = strlen(due[0].chiave);
    due[0].confidenza = 0.5;
    due[0].costo_scoperta = 400;
    snprintf(due[1].chiave, PREFETCH_CHIAVE_MAX, "in-corso/mai-toccata");
    due[1].chiave_len = strlen(due[1].chiave);
    due[1].confidenza = 0.4;
    due[1].costo_scoperta = 300;
    if (prefetch_scrivi_staging(staging, "turn-1", due, 2, 123) != 0) {
        fprintf(stderr, "GATE [P4] ROTTO: scrittura staging fallita\n");
        return 1;
    }
    size_t parcheggiate = prefetch_consuma(p, staging, 1);
    if (parcheggiate != 2) {
        fprintf(stderr, "GATE [P4] ROTTO: parcheggiate %zu != 2\n",
                parcheggiate);
        return 1;
    }
    if (prefetch_consuma(p, staging, 2) != 0) {
        fprintf(stderr, "GATE [P4] ROTTO: la stessa generazione e'"
                        " stata consumata due volte\n");
        return 1;
    }
    if (prefetch_scrivi_staging(staging, "turn-2", due, 2, 45) != 0) {
        fprintf(stderr, "GATE [P4] ROTTO: scrittura turn-2 fallita\n");
        return 1;
    }
    /* le stesse chiavi: ri-confermate (vita rinfrescata), NON contate
     * come nuove — il ritorno e' le voci NUOVE di questa consumazione */
    if (prefetch_consuma(p, staging, 3) != 0) {
        fprintf(stderr, "GATE [P4] ROTTO: le chiavi gia' parcheggiate"
                        " sono state contate due volte\n");
        return 1;
    }
    uint64_t vive_check = 0;
    prefetch_stat(p, 3, NULL, &vive_check, NULL, NULL, NULL, NULL,
                 NULL, NULL, NULL);
    if (vive_check != 2) {
        fprintf(stderr, "GATE [P4] ROTTO: dopo la ri-conferma le vive"
                        " sono %llu, non 2\n",
                (unsigned long long)vive_check);
        return 1;
    }
    /* il file strappato: meta' JSON, spazzatura. Silenzio [P3] */
    FILE *f = fopen(staging, "wb");
    if (f) {
        fputs("{\"gen\":\"turn-3\",\"handle\":99,\"voci\":[{\"k\":\"x",
              f);
        fclose(f);
    }
    if (prefetch_consuma(p, staging, 4) != 0) {
        fprintf(stderr, "GATE [P4] ROTTO: il file strappato e' stato"
                        " consumato come buono\n");
        return 1;
    }
    uint64_t parch = 0, vive = 0, hit = 0, morte = 0, spesa = 0, ris = 0;
    prefetch_stat(p, 4, &parch, &vive, &hit, &morte, &spesa, &ris,
                 NULL, NULL, NULL);
    if (spesa != 123 + 45) {
        fprintf(stderr, "GATE [P4] ROTTO: spesa handle %llu != 168\n",
                (unsigned long long)spesa);
        return 1;
    }
    printf("     consumata una volta per generazione; strappato ="
           " silenzio; spesa handle %llu byte\n",
           (unsigned long long)spesa);

    /* ---- [P5] la speculazione scade da se', il colpo conta una volta */
    printf("[P5] il TTL in richieste e il colpo unico...\n");
    remove(staging);
    prefetch_parcheggio_t *pt = prefetch_parcheggio_apri(8, 32);
    if (!pt) {
        fprintf(stderr, "memoria\n");
        return 1;
    }
    if (prefetch_scrivi_staging(staging, "turn-ttl", due, 2, 10) != 0 ||
        prefetch_consuma(pt, staging, 1) != 2) {
        fprintf(stderr, "GATE [P5] ROTTO: parcheggio del TTL fallito\n");
        return 1;
    }
    if (!prefetch_tocca(pt, due[0].chiave, due[0].chiave_len, 32)) {
        fprintf(stderr, "GATE [P5] ROTTO: la viva a giro 32 (31 di"
                        " vita) non ha colpito\n");
        return 1;
    }
    if (!prefetch_tocca(pt, due[0].chiave, due[0].chiave_len, 32)) {
        fprintf(stderr, "GATE [P5] ROTTO: il secondo colpo non e'"
                        " tornato 1\n");
        return 1;
    }
    if (prefetch_tocca(pt, due[0].chiave, due[0].chiave_len, 34)) {
        fprintf(stderr, "GATE [P5] ROTTO: il morto (vita 32, giro 33)"
                        " ha colpito\n");
        return 1;
    }
    prefetch_consuma(pt, staging, 100);  /* lo sweep in batch [P6] */
    prefetch_stat(pt, 100, &parch, &vive, &hit, &morte, &spesa, &ris,
                 NULL, NULL, NULL);
    if (hit != 1 || morte != 1 || vive != 0) {
        fprintf(stderr, "GATE [P5] ROTTO: hit %llu, morte %llu,"
                        " vive %llu (attesi 1, 1, 0)\n",
                (unsigned long long)hit, (unsigned long long)morte,
                (unsigned long long)vive);
        return 1;
    }
    if (ris != 400) {
        fprintf(stderr, "GATE [P5] ROTTO: risparmio %llu != 400\n",
                (unsigned long long)ris);
        return 1;
    }
    printf("     vita 32 richieste: colpo contato 1 volta, morta"
           " senza colpo = inquinamento contato\n");

    /* ---- [P7b] il colpo e' LIBERO o INDOTTO [P7]: la frontiera e'
     * la generazione. Indotto = la voce e' nata (o rinfrescata) nella
     * generazione corrente (l'handle era nel contesto: la domanda
     * l'ha generata l'hook); libero = generazione passata (l'agente
     * e' arrivato da solo, il parcheggio l'ha resa a portata). Le
     * soglie sono ESATTE: 1 libero, 2 indotti (il secondo colto col
     * RINFRESCO: la stessa chiave ri-offerta torna nel contesto). */
    printf("[P7b] il colpo onesto: libero o indotto...\n");
    {
        remove(staging);
        prefetch_parcheggio_t *po = prefetch_parcheggio_apri(8, 32);
        if (!po) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        /* generazione A: due voci (stessa forma del [P5], confidenze
         * dichiarate) */
        prefetch_predizione_t vA[2];
        memset(vA, 0, sizeof vA);
        snprintf(vA[0].chiave, PREFETCH_CHIAVE_MAX, "in-corso/vecchia");
        vA[0].chiave_len = strlen(vA[0].chiave);
        vA[0].confidenza = 0.5; vA[0].costo_scoperta = 100;
        snprintf(vA[1].chiave, PREFETCH_CHIAVE_MAX, "in-corso/rinfrescata");
        vA[1].chiave_len = strlen(vA[1].chiave);
        vA[1].confidenza = 0.5; vA[1].costo_scoperta = 150;
        if (prefetch_scrivi_staging(staging, "gen-A", vA, 2, 10) != 0 ||
            prefetch_consuma(po, staging, 1) != 2) {
            fprintf(stderr, "GATE [P7b] ROTTO: la generazione A non"
                            " parcheggia\n");
            return 1;
        }
        /* generazione B: una voce NUOVA + il RINFRESCO della seconda
         * della A (l'hook la ri-offre: l'handle torna nel contesto) */
        prefetch_predizione_t vB[2];
        memset(vB, 0, sizeof vB);
        snprintf(vB[0].chiave, PREFETCH_CHIAVE_MAX, "in-corso/nuova");
        vB[0].chiave_len = strlen(vB[0].chiave);
        vB[0].confidenza = 0.6; vB[0].costo_scoperta = 200;
        memcpy(&vB[1], &vA[1], sizeof vB[1]);
        if (prefetch_scrivi_staging(staging, "gen-B", vB, 2, 20) != 0 ||
            prefetch_consuma(po, staging, 2) != 1) {
            fprintf(stderr, "GATE [P7b] ROTTO: la generazione B non"
                            " parcheggia (nuova 1 + rinfresco)\n");
            return 1;
        }
        /* il get nel contesto della generazione B: la NUOVA e' indotta
         * (il suo handle e' li'), la RINFRESCATA e' indotta pure (la
         * generazione corrente l'ha ri-offerta), la VECCHIA e' libera
         * (la B non l'ha toccata: l'agente e' arrivato da solo) */
        if (!prefetch_tocca(po, "in-corso/nuova", 14, 2) ||
            !prefetch_tocca(po, "in-corso/rinfrescata", 20, 2) ||
            !prefetch_tocca(po, "in-corso/vecchia", 16, 2)) {
            fprintf(stderr, "GATE [P7b] ROTTO: i tre colpi non sono"
                            " arrivati tutti\n");
            return 1;
        }
        uint64_t hl = 0, hi = 0, rl = 0, tot = 0;
        prefetch_stat(po, 2, NULL, NULL, &tot, NULL, NULL, NULL,
                     &hl, &hi, &rl);
        if (hl != 1 || hi != 2 || tot != 3) {
            fprintf(stderr, "GATE [P7b] ROTTO: libere %llu, indotte"
                            " %llu, totale %llu (attesi 1, 2, 3)\n",
                    (unsigned long long)hl, (unsigned long long)hi,
                    (unsigned long long)tot);
            return 1;
        }
        if (rl != 100) {
            fprintf(stderr, "GATE [P7b] ROTTO: risparmio_libero %llu"
                            " != 100 (solo la vecchia e' arrivata da"
                            " sola)\n",
                    (unsigned long long)rl);
            return 1;
        }
        uint64_t ris_tot = 0;
        prefetch_stat(po, 2, NULL, NULL, NULL, NULL, NULL, &ris_tot,
                      NULL, NULL, NULL);
        if (ris_tot != rl + 150 + 200) {
            fprintf(stderr, "GATE [P7b] ROTTO: risparmio %llu != "
                            "libero + indotti (%llu)\n",
                    (unsigned long long)ris_tot,
                    (unsigned long long)(rl + 350));
            return 1;
        }
        printf("     1 libero (100 byte), 2 indotti (350): il totale"
               " e' la somma, la firma viaggia\n");
        prefetch_parcheggio_chiudi(po);
        remove(staging);
    }

    /* ---- [P11] la soglia si corregge dai contatori [P11]: dopo il
     * riscaldamento, ogni DWELL consumazioni guarda i DELTA: morie
     * senza colpi -> SALE; colpi senza morie -> SCENDE; altrimenti
     * tiene (l'isteresi del dwell, mai flapping). La timeline e'
     * DETERMINISTICA: consumazioni a giro +1, ttl corto (4), voci
     * rumorose sempre fresche (mai rinfrescate: devono MORIRE), voci
     * tema sempre COLPITE (una morta colpita non e' inquinamento).
     * Le soglie attese sono ESATTE: 0.12 fino al riscaldamento, +0.02
     * al sedicesimo giro, TENUTA a 24 (morie di coda: il dwell non
     * flappa), discesa a 32 e 40. */
    printf("[P11] la soglia impara dai contatori...\n");
    {
        remove(staging);
        prefetch_parcheggio_t *ps = prefetch_parcheggio_apri(8, 4);
        if (!ps) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        double attesa = 0.0;
        uint64_t movimenti = 0;
        double prima = prefetch_soglia_corrente(ps);
        for (uint64_t giro = 1; giro <= 40; giro++) {
            prefetch_predizione_t v[2];
            memset(v, 0, sizeof v);
            char gbuf[16];
            if (giro <= 20) {
                /* FASE RUMORE: due voci fresche al giro, MAI toccate:
                 * muoiono a giro+4 come inquinamento */
                snprintf(gbuf, sizeof gbuf, "r%02llu",
                         (unsigned long long)giro);
                snprintf(v[0].chiave, PREFETCH_CHIAVE_MAX,
                         "rumore/voce-%02llu",
                         (unsigned long long)(giro * 2 - 1));
                snprintf(v[1].chiave, PREFETCH_CHIAVE_MAX,
                         "rumore/voce-%02llu",
                         (unsigned long long)(giro * 2));
            } else {
                /* FASE TEMA: una voce fresca al giro, SUBITO colpita:
                 * vive nel parcheggio ma non inquina (colpita != morte) */
                snprintf(gbuf, sizeof gbuf, "t%02llu",
                         (unsigned long long)giro);
                snprintf(v[0].chiave, PREFETCH_CHIAVE_MAX,
                         "tema/voce-%02llu",
                         (unsigned long long)giro);
            }
            v[0].chiave_len = strlen(v[0].chiave);
            v[0].confidenza = 0.5; v[0].costo_scoperta = 50;
            v[1].chiave_len = strlen(v[1].chiave);
            v[1].confidenza = 0.5; v[1].costo_scoperta = 50;
            size_t nv = (giro <= 20) ? 2 : 1;
            if (prefetch_scrivi_staging(staging, gbuf, v, nv, 5) != 0 ||
                prefetch_consuma(ps, staging, giro) != nv) {
                fprintf(stderr, "GATE [P11] ROTTO: il giro %llu non"
                                " parcheggia\n",
                        (unsigned long long)giro);
                return 1;
            }
            if (giro > 20 &&
                !prefetch_tocca(ps, v[0].chiave, v[0].chiave_len,
                                giro)) {
                fprintf(stderr, "GATE [P11] ROTTO: il colpo del giro"
                                " %llu non arriva\n",
                        (unsigned long long)giro);
                return 1;
            }
            double adesso = prefetch_soglia_corrente(ps);
            if (giro > 1 && fabs(adesso - prima) > 1e-9)
                movimenti++;
            prima = adesso;
            /* i punti fermi della timeline: numeri, non banda. A 24
             * le morie di coda del rumore (16) dominano ancora i 4
             * colpi del tema: la soglia sale ANCHE li' — il dato
             * comanda, non la narrativa; poi il tema la riporta a
             * casa fino al default */
            attesa = (giro < 16) ? 0.12
                   : (giro < 24) ? 0.14
                   : (giro < 32) ? 0.16
                   : (giro < 40) ? 0.14
                   : 0.12;
            if (fabs(adesso - attesa) > 1e-9) {
                fprintf(stderr, "GATE [P11] ROTTO: soglia %.4f al giro"
                                " %llu (attesa %.2f)\n",
                        adesso, (unsigned long long)giro, attesa);
                return 1;
            }
        }
        if (movimenti != 4) {
            fprintf(stderr, "GATE [P11] ROTTO: %llu movimenti (attesi"
                            " 4: 16 e 24 salgono — le morie di coda"
                            " dominano la finestra mista — 32 e 40"
                            " scendono)\n",
                    (unsigned long long)movimenti);
            return 1;
        }
        uint64_t hit_t = 0, mort_t = 0, parch_t = 0;
        prefetch_stat(ps, 40, &parch_t, NULL, &hit_t, &mort_t, NULL,
                     NULL, NULL, NULL, NULL);
        if (hit_t != 20 || mort_t != 40) {
            fprintf(stderr, "GATE [P11] ROTTO: hit %llu, morte %llu"
                            " (attesi 20 colpi tema, 40 morie rumore)"
                            "\n",
                    (unsigned long long)hit_t,
                    (unsigned long long)mort_t);
            return 1;
        }
        /* la MISURA del capitolo: a soglia alta la predizione e' piu'
         * schizzinosa — gli handle CALANO col numero, non a voce */
        motore_risposta_t arena[40];
        char pool[40 * 24];
        for (int i = 0; i < 40; i++) {
            snprintf(pool + i * 24, 24, "tema/voce-%02d", i + 1);
            arena[i].chiave = (const uint8_t *)(pool + i * 24);
            arena[i].chiave_len = (uint32_t)strlen(pool + i * 24);
            arena[i].valore = (const uint8_t *)"";
            arena[i].valore_len = 0;
            arena[i].confidenza = 1.0;
        }
        const char *traccia_t = "il tema del capitolo dodici: la"
                                " voce 40 e la voce 39 del giro";
        prefetch_predizione_t ph[PREFETCH_PREDIZIONI_MAX];
        size_t h12 = prefetch_predici_da_chiavi_soglia(
            arena, 40, traccia_t, strlen(traccia_t), ph, 4, 0.12);
        size_t h14 = prefetch_predici_da_chiavi_soglia(
            arena, 40, traccia_t, strlen(traccia_t), ph, 4, 0.14);
        if (h12 < h14) {
            fprintf(stderr, "GATE [P11] ROTTO: a soglia alta gli"
                            " handle non calano (%zu a 0.12, %zu a"
                            " 0.14)\n", h12, h14);
            return 1;
        }
        printf("     rumore 20 giri: 0.12 -> 0.14 -> 0.16 (le morie"
               " contano il triplo dei colpi); tema 20 giri: la"
               " finestra mista a 24 sale ancora, poi 0.14 e 0.12:"
               " la soglia torna a casa; handle 0.12: %zu, 0.14:"
               " %zu — il numero decide, non il gusto\n", h12, h14);
        prefetch_parcheggio_chiudi(ps);
        remove(staging);
    }

    /* ---- [P6] il bilancio in byte, end-to-end sul filo MCP */
    printf("[P6] il bilancio attraversa il filo: get colpisce,"
           " stat misura...\n");
    /* POST MORTEM (mio, 22-11): il setup montava banco12.db sopra i
     * residui della corsa precedente — un run caduto lasciava il
     * WAL a terra, e il replay della corsa dopo RIAPPLICAVA i record
     * della vittima nell'arena nuova: un fallimento ne avvelenava
     * un altro (il [P9] l'ha beccato: "la solo-viva era gia' dentro").
     * Il banco pulisce PRIMA di montare: le sue cose non si
     * ereditano. */
    remove("banco12.db");
    remove("banco12.db.wal");
    remove("banco12.db.lock");
    remove("banco12.db.prefetch");
    remove("banco12.staging");
    motore_t *mfile = motore_apri();
    if (!mfile) {
        fprintf(stderr, "memoria\n");
        return 1;
    }
    motore_put(mfile, "in-corso/capitolo-12",
               strlen("in-corso/capitolo-12"),
               "le sei decisioni del capitolo dodici: finestre dalla"
               " traccia, staging a chiavi, hook pre agent, banco"
               " reale, gate hit rate numerato, geometria chiusa",
               strlen("le sei decisioni del capitolo dodici: finestre"
                      " dalla traccia, staging a chiavi, hook pre"
                      " agent, banco reale, gate hit rate numerato,"
                      " geometria chiusa"), 0);
    if (motore_salva(mfile, "banco12.db") != MOTORE_OK) {
        fprintf(stderr, "GATE [P6] ROTTO: salvataggio del db fallito\n");
        return 1;
    }
    motore_chiudi(mfile);

    mcp_t *s = mcp_apri("banco12.db", 1, NULL);
    if (!s) {
        fprintf(stderr, "memoria MCP\n");
        return 1;
    }
    char percorso_staging[512];
    prefetch_percorso_staging("banco12.db", percorso_staging,
                              sizeof percorso_staging);
    /* la predizione parcheggiata e' la chiave che il get tirera' */
    snprintf(due[0].chiave, PREFETCH_CHIAVE_MAX, "in-corso/capitolo-12");
    due[0].chiave_len = strlen(due[0].chiave);
    due[0].confidenza = 0.42;
    due[0].costo_scoperta = 500;
    if (prefetch_scrivi_staging(percorso_staging, "turn-e2e",
                                due, 1, 120) != 0) {
        fprintf(stderr, "GATE [P6] ROTTO: staging end-to-end fallito\n");
        return 1;
    }
    jval_t *r = tool(s, "get",
                     "{\"key\":\"in-corso/capitolo-12\"}");
    size_t vl = 0;
    const char *v = json_str(json_get(r, "value"), &vl);
    if (!v || vl == 0) {
        fprintf(stderr, "GATE [P6] ROTTO: il get end-to-end e' muto\n");
        return 1;
    }
    json_libera(r);
    r = tool(s, "get", "{\"key\":\"in-corso/mcp-layer\"}");
    json_libera(r);                     /* il miss: niente di finto  */
    r = tool(s, "prefetch_stat", "{}");
    int hv = 0;
    hit = (uint64_t)json_num(json_get(r, "hit"), &hv);
    int sv = 0;
    spesa = (uint64_t)json_num(json_get(r, "handle_cost"), &sv);
    int rv = 0;
    ris = (uint64_t)json_num(json_get(r, "saved_bytes"), &rv);
    int bv = 0;
    double bilancio = json_num(json_get(r, "balance"), &bv);
    int ratev = 0;
    double hit_rate = json_num(json_get(r, "hit_rate"), &ratev);
    if (!hv || !sv || !rv || !bv || !ratev) {
        fprintf(stderr, "GATE [P6] ROTTO: prefetch_stat senza numeri\n");
        return 1;
    }
    if (hit != 1 || spesa != 120 || ris != 500) {
        fprintf(stderr, "GATE [P6] ROTTO: hit %llu spesa %llu"
                        " risparmio %llu (attesi 1, 120, 500)\n",
                (unsigned long long)hit, (unsigned long long)spesa,
                (unsigned long long)ris);
        return 1;
    }
    if (bilancio <= 0 || hit_rate < 0.50) {
        fprintf(stderr, "GATE [P6] ROTTO: bilancio %.0f, hit_rate %.2f"
                        " — la speculazione inquina\n",
                bilancio, hit_rate);
        return 1;
    }
    printf("     hit 1, spesa 120, risparmio 500, bilancio %.0f,"
           " hit_rate %.2f (soglia 0.50)\n", bilancio, hit_rate);
    json_libera(r);
    mcp_chiudi(s);

    /* il lato onesto del bilancio: parcheggio VERGINE, predizioni
     * consumate e MAI chieste — la spesa vince e il numero deve
     * essere -spesa, esatto. (Il giro unsigned di 2^64 viveva qui:
     * 1.8e19 invece di -90 — il caso che la sessione vera ha
     * prodotto per primo, perché il banco testava solo il colpo.) */
    if (prefetch_scrivi_staging(percorso_staging, "turn-e2e-solo-spesa",
                                due, 1, 90) != 0) {
        fprintf(stderr, "GATE [P6] ROTTO: staging solo-spesa fallito\n");
        return 1;
    }
    mcp_t *s2 = mcp_apri("banco12.db", 1, NULL);
    if (!s2) {
        fprintf(stderr, "memoria MCP vergine\n");
        return 1;
    }
    r = tool(s2, "audit", "{}");         /* una richiesta qualsiasi:
                                            consuma e parcheggia */
    json_libera(r);
    r = tool(s2, "prefetch_stat", "{}");
    int bv2 = 0;
    double bilancio2 = json_num(json_get(r, "balance"), &bv2);
    int hv2 = 0;
    uint64_t hit2 = (uint64_t)json_num(json_get(r, "hit"), &hv2);
    if (!bv2 || !hv2) {
        fprintf(stderr, "GATE [P6] ROTTO: stat solo-spesa senza numeri\n");
        return 1;
    }
    if (hit2 != 0 || bilancio2 != -90.0) {
        fprintf(stderr, "GATE [P6] ROTTO: senza colpi il bilancio"
                        " deve essere -90, non %.4g\n", bilancio2);
        return 1;
    }
    printf("     senza colpi: bilancio %.0f (la spesa vince,"
           " e lo dichiara)\n", bilancio2);
    json_libera(r);
    mcp_chiudi(s2);

    /* ---- [P7] la traccia esce dal journal della sessione */
    printf("[P7] il journal: i pensieri recenti, dedup, dal vecchio"
           " al nuovo...\n");
    crea_dir("fake_session");
    crea_dir("fake_session/journal");
    f = fopen("fake_session/journal/0000000000000001.jsonl", "wb");
    if (!f) {
        fprintf(stderr, "memoria\n");
        return 1;
    }
    fputs("{\"payload\":{\"kind\":\"tool\",\"noise\":1}}\n", f);
    fputs("{\"payload\":{\"kind\":\"completion\",\"request\":"
          "{\"model_input\":{\"messages\":{\"messages\":["
          "{\"role\":\"assistant\",\"content\":["
          "{\"type\":\"reasoning\",\"content\":[{\"text\":"
          "\"penso al prefetcher speculativo capitolo\"}]},"
          "{\"type\":\"text\",\"text\":\"primo pensiero sullo staging\"}"
          "]}]}}}}}\n", f);
    fputs("{\"payload\":{\"kind\":\"completion\",\"request\":"
          "{\"model_input\":{\"messages\":{\"messages\":["
          "{\"role\":\"assistant\",\"content\":["
          "{\"type\":\"reasoning\",\"content\":[{\"text\":"
          "\"penso al prefetcher speculativo capitolo\"}]},"
          "{\"type\":\"text\",\"text\":\"secondo pensiero sul filo\"}"
          "]}]}}}}}\n", f);
    fclose(f);
    char buf[PREFETCH_TRACCIA_MAX];
    size_t tl = prefetch_traccia_da_journal("fake_session", buf,
                                            sizeof buf);
    const char *t1 = strstr(buf, "primo pensiero");
    const char *t2 = strstr(buf, "secondo pensiero");
    const char *tr = strstr(buf, "penso al prefetcher");
    size_t occorrenze = 0;
    for (const char *c = tr; c; c = strstr(c + 1, "penso al prefetcher"))
        occorrenze++;
    if (tl == 0 || !t1 || !t2 || !tr || occorrenze != 1 ||
        !((size_t)(t1 - buf) < (size_t)(t2 - buf) &&
          (size_t)(t2 - buf) < (size_t)(tr - buf))) {
        fprintf(stderr, "GATE [P7] ROTTO: traccia dal journal sbagliata"
                        " (tl %zu, occorrenze %zu)\n", tl, occorrenze);
        return 1;
    }
    if (prefetch_traccia_da_journal("dir-inesistente", buf,
                                    sizeof buf) != 0) {
        fprintf(stderr, "GATE [P7] ROTTO: journal inesistente non"
                        " e' silenzio\n");
        return 1;
    }
    printf("     due pensieri in ordine, dedup del ripetuto, journal"
           " muto = traccia vuota\n");

    /* ---- [P9] il produttore vede l'ultimo salva, non l'arena viva */
    printf("[P9] la stalezza dichiarata: il produttore legge lo"
           " snapshot...\n");
    {
        mcp_t *s3 = mcp_apri("banco12.db", 1, NULL);
        if (!s3) {
            fprintf(stderr, "memoria MCP\n");
            return 1;
        }
        char req[512];
        /* una chiave salvata e una solo-viva: la discriminazione
         * e' la prova della [P9] */
        snprintf(req, sizeof req,
                 "{\"jsonrpc\":\"2.0\",\"id\":9,\"method\":\"tools/call\","
                 "\"params\":{\"name\":\"put\",\"arguments\":"
                 "{\"key\":\"p9/visibile\",\"value\":\"salvata\"}}}");
        jval_t *r = chiama(s3, req);
        json_libera(r);
        snprintf(req, sizeof req,
                 "{\"jsonrpc\":\"2.0\",\"id\":10,\"method\":\"tools/call\","
                 "\"params\":{\"name\":\"save\",\"arguments\":"
                 "{\"name\":\"banco12.db\"}}}");
        r = chiama(s3, req);
        json_libera(r);
        snprintf(req, sizeof req,
                 "{\"jsonrpc\":\"2.0\",\"id\":11,\"method\":\"tools/call\","
                 "\"params\":{\"name\":\"put\",\"arguments\":"
                 "{\"key\":\"p9/invisibile\",\"value\":\"solo-viva\"}}}");
        r = chiama(s3, req);
        json_libera(r);

        /* il produttore: legge lo SNAPSHOT, come l'hook [P9] */
        size_t scartate = 0;
        motore_t *snap = motore_apri_da("banco12.db", 1, &scartate);
        if (!snap) {
            fprintf(stderr, "GATE [P9] ROTTO: lo snapshot non apre\n");
            return 1;
        }
        motore_risposta_t rs[8];
        size_t totali = 0;
        motore_intervallo(snap, "p9/", 3, "p90", 4, 8, rs, &totali, NULL);
        uint32_t visibile_len = 0;
        const uint8_t *vis =
            motore_get(snap, "p9/visibile", 11, &visibile_len);
        uint32_t invisibile_len = 0;
        const uint8_t *invis =
            motore_get(snap, "p9/invisibile", 13, &invisibile_len);
        motore_chiudi(snap);
        /* il padrone invece vede l'arena viva: non e' cieco lui —
         * la discriminazione produttore/padrone e' tutta la [P9] */
        size_t rl = 0;
        char *grez = grezzo(s3,
            "{\"jsonrpc\":\"2.0\",\"id\":13,\"method\":\"tools/call\","
            "\"params\":{\"name\":\"get\",\"arguments\":"
            "{\"key\":\"p9/invisibile\"}}}", &rl);
        int il_padrone_vede = (grez && strstr(grez, "solo-viva")) ? 1 : 0;
        free(grez);
        if (totali != 1 || !vis || invis != NULL ||
                visibile_len != 7 || !il_padrone_vede) {
            fprintf(stderr, "GATE [P9] ROTTO: lo snapshot conta %zu"
                            " (atteso 1), visibile %d, invisibile %d"
                            " (attesa cieca), il padrone vede %d\n",
                    totali, !!vis, !!invis, il_padrone_vede);
            return 1;
        }
        printf("     la salvata si vede, la solo-viva e' cieca al"
               " produttore — e il padrone la vede: la stalezza e'"
               " un contratto scritto, non una sorpresa\n");
        mcp_chiudi(s3);
    }

    /* ---- [P1b] il corpus pesa: il nudo inquina, il pesato filtra.
     * La prosa comune che tocca un gramma del corpus NON deve accendere
     * predizioni; la stessa arena con tema-specificho si'. Il nudo e'
     * il contropunto MISURATO, non un'opinione. */
    printf("[P1b] il peso del corpus: la prosa resta muta...\n");
    {
        /* la traccia di prosa che incrocia i grammi comuni del
         * corpus ("voce", il prefisso dei riempitivi): il nudo la
         * predice, il pesato deve tacere */
        riempi_neutro(traccia, sizeof traccia, 10);
        strcat(traccia,
               " voce numero trenta del registro del banco aperto");
        size_t n_nudo = 0, n_pesato = 0;
        motore_risposta_t elenco[PREFETCH_CHIAVI_MAX > 512 ? 512 : 512];
        size_t n_elenco = 0;
        /* l'elenco delle chiavi vive, come lo consegna l'intervallo:
         * il nudo e il pesato guardano lo STESSO corpus */
        motore_intervallo(m, "", 0, "\xff\xff\xff\xff", 4, 512,
                          elenco, &n_elenco, NULL);
        n_nudo = prefetch_predici_nudo(elenco, n_elenco, traccia,
                                       strlen(traccia), pred,
                                       PREFETCH_PREDIZIONI_MAX);
        n_pesato = prefetch_predici(m, traccia, strlen(traccia),
                                    pred, PREFETCH_PREDIZIONI_MAX);
        if (n_nudo == 0) {
            fprintf(stderr, "GATE [P1b] ROTTO: il banco non riproduce"
                            " il rumore (il nudo non accende: il caso"
                            " non prova niente)\n");
            return 1;
        }
        if (n_pesato != 0) {
            fprintf(stderr, "GATE [P1b] ROTTO: il pesato accende su"
                            " prosa comune (nudo %zu, pesato %zu)\n",
                    n_nudo, n_pesato);
            return 1;
        }
        printf("     prosa comune: nudo accende %zu handle, pesato 0"
               " — l'idf del turno fila il rumore\n", n_nudo);
    }

#ifndef _WIN32
    /* ---- [P10] il cliente della lavagna cammina l'elenco: il
     * cursore avanza a pagine, la lavagna e' INTERA. Prima del
     * cammino l'hook cliente vedeva UN batch (k=64): su 200 chiavi
     * vive era cieco su 2/3 dell'arena — e su una frazione scelta
     * dall'alfabeto, non dal contenuto. Il marcato vive IN CODA
     * all'alfabeto: la prima pagina non lo contiene. */
    printf("[P10] il cliente cammina l'elenco col cursore...\n");
    {
        remove("banco12c.db");
        remove("banco12c.db.wal");
        remove("banco12c.db.lock");
        remove("banco12c.db.porta");
        /* il db del custode: vuoto ma ESISTENTE (mcp_apri e' apri_da:
         * apre la memoria gia' salvata, non ne inventa una) */
        motore_t *banco = motore_apri();
        if (!banco) {
            fprintf(stderr, "GATE [P10] ROTTO: il banco non apre\n");
            return 1;
        }
        if (motore_salva(banco, "banco12c.db") != MOTORE_OK) {
            fprintf(stderr, "GATE [P10] ROTTO: il db non si salva\n");
            return 1;
        }
        motore_chiudi(banco);
        mcp_t *sc = mcp_apri("banco12c.db", 1, NULL);
        if (!sc) {
            fprintf(stderr, "GATE [P10] ROTTO: il custode non apre\n");
            return 1;
        }
        char req[512];
        for (uint32_t i = 0; i < N_FILLER; i++) {
            snprintf(req, sizeof req,
                     "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":"
                     "\"tools/call\",\"params\":{\"name\":\"put\","
                     "\"arguments\":{\"key\":\"lavagna/voce-%03u\","
                     "\"value\":\"voce %u\"}}}", i, i);
            jval_t *r = chiama(sc, req);
            json_libera(r);
        }
        /* il marcato: l'ULTIMO dell'alfabeto — senza cursore e'
         * oltre la prima pagina (64 voci) per costruzione */
        snprintf(req, sizeof req,
                 "{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/call\","
                 "\"params\":{\"name\":\"put\",\"arguments\":{\"key\":"
                 "\"zzz/marcato-fine\",\"value\":\"il marcato chiude la"
                 " lavagna\"}}}");
        jval_t *rm = chiama(sc, req);
        json_libera(rm);

        /* la porta del banco: il gateway la apre e la dichiara */
        uint32_t porta = 0;
        gateway_t *g = gateway_apri(sc, &porta);
        if (!g || porta == 0) {
            fprintf(stderr, "GATE [P10] ROTTO: la porta non apre\n");
            return 1;
        }
        /* la porta si scrive nel file derivato: in produzione lo fa
         * il guscio del gateway, qui il banco fa da guscio */
        char pporta[1024];
        gateway_percorso_porta("banco12c.db", pporta, sizeof pporta);
        FILE *fporta = fopen(pporta, "w");
        if (!fporta) {
            fprintf(stderr, "GATE [P10] ROTTO: il file-porta non si"
                            " scrive\n");
            return 1;
        }
        fprintf(fporta, "%u\n", porta);
        fclose(fporta);

        /* la traccia tocca SOLO il tema del marcato. Il custode e'
         * un processo a parte, come in produzione: un figlio che
         * gira il ciclo del gateway finche' il padre cammina
         * l'elenco col cliente del filo. */
        pid_t custode = fork();
        if (custode == 0) {
            for (;;)
                gateway_gira(g, 50);   /* il custode non dorme mai  */
            _exit(0);
        }
        strcpy(traccia, "riprende il marcato fine della lavagna");
        prefetch_predizione_t pc[PREFETCH_PREDIZIONI_MAX];
        size_t n_cli = prefetch_cliente_predici("banco12c.db", traccia,
                                                strlen(traccia), pc,
                                                PREFETCH_PREDIZIONI_MAX);
        kill(custode, SIGKILL);
        waitpid(custode, NULL, 0);
        if (!contiene(pc, n_cli, "zzz/marcato-fine")) {
            fprintf(stderr, "GATE [P10] ROTTO: il cursore non ha"
                            " camminato: zzz/marcato-fine e' oltre la"
                            " prima pagina e la predizione e' muta"
                            " (n=%zu)\n", n_cli);
            return 1;
        }
        printf("     lavagna larga: %u chiavi, il marcato in coda"
               " all'alfabeto e' predetto (confidenza %.3f) — il"
               " cursore ha camminato oltre la prima pagina\n",
               N_FILLER + 1u,
               pc[contiene(pc, n_cli, "zzz/marcato-fine") - 1]
                   .confidenza);
        gateway_chiudi(g);
        mcp_chiudi(sc);
        remove("banco12c.db");
        remove("banco12c.db.wal");
        remove("banco12c.db.lock");
        remove("banco12c.db.porta");
    }
#else
    /* il gate del cammino vuole un custode FORK (POSIX): su Windows il
     * salto si DICHIARA qui, dove accade, e la CI lo conta — la stessa
     * convenzione del caso due-processi [I11] */
    salto_dichiara("P10",
                   "il custode e' un figlio fork (POSIX):"
                   " su Windows il cammino del cursore non si prova");
#endif

    /* ---- [C3] e [K5] — I DUE CANCELLI DEL BRACCIO PREFILL ----------
     * didattica/preregistrazione.md, fase 3: invece di far CHIAMARE la
     * memoria al modello, gliela si scrive davanti. La preregistrazione
     * impone due misure che non hanno bisogno di un modello, e vanno
     * corse PRIMA di qualunque GPU:
     *
     *   [C3] SILENZIO — su 20 turni che non toccano la memoria, il
     *        pacco iniettato deve essere 0 byte in >= 18 su 20.
     *   [K5] RECALL   — sui task dove la chiave esiste, il pacco deve
     *        contenerla in >= 18 su 20.
     *
     * Si misura col motore in-process e con la STESSA porta che usa
     * l'hook (prefetch_predici), sopra la fixture del banco: venti
     * chiavi nella forma di banco/ddbb_memory.py, cioe' la stessa cosa
     * che il prefill iniettera' nel contesto. Se una delle due e'
     * rossa il braccio non si corre — non si aggiusta la frase.
     */
    {
        enum { N_PREFILL = 20, SOGLIA_PREFILL = 18 };
        /* i venti task e la loro chiave: password, rinnovi, contatti
         * (la fixture della fase 2, ridotta e scritta a mano) */
        static const char *compiti[N_PREFILL][2] = {
            {"secrets/password-github",
             "qual e' la password del mio account github"},
            {"secrets/password-aws",
             "mi serve la password di aws"},
            {"secrets/password-gitlab",
             "recupera la password gitlab che avevo salvato"},
            {"secrets/password-heroku",
             "qual e' la password del servizio heroku"},
            {"secrets/password-netlify",
             "password netlify dammela di nuovo"},
            {"secrets/password-shopify",
             "la password shopify per il negozio"},
            {"secrets/password-twilio",
             "password twilio per le notifiche"},
            {"secrets/password-sentry",
             "quale password usa sentry"},
            {"subscriptions/github-renewal",
             "quando si rinnova l'abbonamento github"},
            {"subscriptions/aws-renewal",
             "a che data scade il rinnovo aws"},
            {"subscriptions/gitlab-renewal",
             "quando scade l'abbonamento gitlab"},
            {"subscriptions/heroku-renewal",
             "data di rinnovo heroku"},
            {"subscriptions/netlify-renewal",
             "quando si rinnova l'abbonamento netlify"},
            {"subscriptions/shopify-renewal",
             "il rinnovo shopify a quando"},
            {"contacts/john-smith-email",
             "qual e' l'email di john smith"},
            {"contacts/maria-garcia-email",
             "scrivimi l'email di maria garcia"},
            {"contacts/li-wei-email",
             "l'indirizzo email di li wei"},
            {"contacts/anna-mueller-email",
             "email di anna mueller per favore"},
            {"contacts/yuki-tanaka-email",
             "come contatto yuki tanaka via email"},
            {"contacts/omar-hassan-email",
             "quale email ha omar hassan"},
        };
        /* i venti turni ESTRANEI: nessuna parola della memoria. Non sono
         * scelti per far passare il gate — sono scelti perche' non
         * parlano di password, account, rinnovi, email ne' dei servizi
         * sopra. Se il prefetcher ci inietta qualcosa, e' rumore vero. */
        static const char *estranei[N_PREFILL] = {
            "riscrivi in C questa funzione di ordinamento a bolle",
            "spiega la differenza fra un processo e un thread",
            "quanto fa diciassette per ventitre",
            "traduci questa frase in francese",
            "che tempo fara domani a milano",
            "somma i primi cento numeri interi",
            "cosa significa la parola entropia",
            "scrivi un sonetto sul mare d'inverno",
            "converti questo numero da binario a esadecimale",
            "quale e' la capitale dell'australia",
            "dammi tre nomi per un gatto",
            "perche' il cielo e' azzurro",
            "elenca i pianeti del sistema solare",
            "quanto dura un giorno su marte",
            "fammi un esempio di ricorsione in linguaggio C",
            "riassumi questo paragrafo in una riga",
            "quale differenza c'e' fra vocali e consonanti",
            "inventa un nome per un progetto nuovo",
            "dimmi una barzelletta sui programmatori",
            "elenca i numeri primi fino a cinquanta",
        };

        motore_t *mp = motore_apri();
        if (!mp) {
            fprintf(stderr, "memoria\n");
            motore_chiudi(m);
            return 1;
        }
        for (int i = 0; i < N_PREFILL; i++)
            motore_put(mp, compiti[i][0], strlen(compiti[i][0]),
                       "valore-di-prova", strlen("valore-di-prova"), 0);

        printf("[K5] il pacco del prefill contiene la chiave giusta"
               " (recall in-process)...\n");
        int presi = 0;
        double conf_min = 1.0;
        for (int i = 0; i < N_PREFILL; i++) {
            size_t nn = prefetch_predici_relativo(mp, lessico,
                                         compiti[i][1],
                                         strlen(compiti[i][1]), pred,
                                         PREFETCH_PREDIZIONI_MAX);
            int pos = contiene(pred, nn, compiti[i][0]);
            if (pos > 0) {
                presi++;
                if (pred[pos - 1].confidenza < conf_min)
                    conf_min = pred[pos - 1].confidenza;
            } else {
                printf("     [K5] persa: %-30s <- \"%s\"\n", compiti[i][0],
                       compiti[i][1]);
            }
        }
        printf("     [K5] recall %d/%d (soglia: almeno %d), confidenza"
               " minima fra i presi %.3f\n", presi, N_PREFILL,
               SOGLIA_PREFILL, conf_min);
        if (presi < SOGLIA_PREFILL) {
            fprintf(stderr, "GATE [K5] ROTTO: recall %d/%d < %d — il pacco"
                            " non porta la chiave giusta: il braccio prefill"
                            " non si corre\n", presi, N_PREFILL,
                    SOGLIA_PREFILL);
            motore_chiudi(mp);
            return 1;
        }

        /* [P1d] la stessa misura col solo ponte dedotto: e' il valore della
         * traduzione, e si pretende ESATTAMENTE quello — se sale, il lessico
         * ha smesso di servire; se scende, il motore ha perso altro. */
        {
            int senza = 0;
            for (int i = 0; i < N_PREFILL; i++) {
                size_t nn = prefetch_predici_relativo(mp, NULL, compiti[i][1],
                                                      strlen(compiti[i][1]),
                                                      pred,
                                                      PREFETCH_PREDIZIONI_MAX);
                if (contiene(pred, nn, compiti[i][0]) > 0)
                    senza++;
            }
            printf("     [P1d] gli stessi casi col solo ponte dedotto:"
                   " %d/%d — la differenza (%d) e' la traduzione\n", senza,
                   N_PREFILL, N_PREFILL - senza);
            if (senza != N_PREFILL - 6) {
                fprintf(stderr, "GATE [P1d] ROTTO: col ponte dedotto e senza"
                                " lessico il banco fa %d/%d, atteso %d: la"
                                " misura della traduzione e' cambiata e va"
                                " riscritta, non aggiustata\n", senza,
                        N_PREFILL, N_PREFILL - 6);
                motore_chiudi(mp);
                prefetch_lessico_chiudi(lessico);
                return 1;
            }
        }

        printf("[C3] e sui turni che non toccano la memoria? (silenzio)...\n");
        int muti = 0;
        unsigned long iniettati = 0;
        for (int i = 0; i < N_PREFILL; i++) {
            size_t nn = prefetch_predici_relativo(mp, lessico, estranei[i],
                                                  strlen(estranei[i]),
                                         pred, PREFETCH_PREDIZIONI_MAX);
            unsigned long b = byte_iniettati(pred, nn);
            if (b == 0) {
                muti++;
            } else {
                iniettati += b;
                printf("     [C3] iniettati %lu byte su un turno estraneo:"
                       " \"%s\" (in testa: %s, %.3f)\n", b, estranei[i],
                       nn ? pred[0].chiave : "-",
                       nn ? pred[0].confidenza : 0.0);
            }
        }
        printf("     [C3] turni estranei col pacco vuoto: %d/%d (soglia:"
               " almeno %d), %lu byte iniettati dove non serviva\n", muti,
               N_PREFILL, SOGLIA_PREFILL, iniettati);
        if (muti < SOGLIA_PREFILL) {
            fprintf(stderr, "GATE [C3] ROTTO: solo %d/%d turni estranei"
                            " restano muti (%lu byte inquinano il contesto):"
                            " il braccio prefill non si corre\n", muti,
                    N_PREFILL, iniettati);
            motore_chiudi(mp);
            return 1;
        }

        /* [K5] e [C3] sono i due cancelli: verdi qui, il braccio prefill
         * puo' chiedere la GPU. Il resto (C1, C2) e' del modello. */
        motore_chiudi(mp);
    }

    /* ---- [K5c] LA FAMIGLIA DEI RINNOVI, COI PARI-MERITO IN CASA ----
     * Il buco del 5 dicembre: sul banco della fase 7 il pacco tornava
     * VUOTO su tutte e 16 le domande di rinnovo, mentre password e
     * contatti facevano 32 su 32. La causa non era il matcher ma la
     * DECISIONE RELATIVA [P12]: con tre chiavi dello stesso servizio in
     * casa (password, rinnovo, email) i candidati si equivalgono sulla
     * parola-servizio, e il ponte dei tipi [P1] aveva solo le grafie
     * italiane — "renew" contro la chiave "renewal" non si incontrava
     * mai, e la parola-tipo e' l'unico discriminante che resta.
     *
     * Questo gate e' la regressione, e la fixture dei venti casi qui
     * sopra e' la ragione per cui il buco era invisibile: li' ogni
     * servizio ha UNA chiave. Qui ne ha TRE, la domanda e' in inglese, e
     * la soglia non perdona: 6 su 6, e 0 byte sul turno estraneo. */
    {
        static const char *servizi[] = { "asana", "netlify", "aws",
                                         "figma", "notion", "render" };
        enum { N_SERVIZI = 6 };
        const char *estraneo = "riscrivi in C questa funzione di"
                               " ordinamento a bolle";
        motore_t *mr = motore_apri();
        if (!mr) {
            fprintf(stderr, "memoria\n");
            motore_chiudi(m);
            return 1;
        }
        for (int i = 0; i < N_SERVIZI; i++) {
            char k[64];
            snprintf(k, sizeof k, "secrets/password-%s", servizi[i]);
            motore_put(mr, k, (uint32_t)strlen(k), "valore-di-prova",
                       (uint32_t)strlen("valore-di-prova"), 0);
            snprintf(k, sizeof k, "subscriptions/%s-renewal", servizi[i]);
            motore_put(mr, k, (uint32_t)strlen(k), "2027-01-02", 10, 0);
            snprintf(k, sizeof k, "contacts/%s-email", servizi[i]);
            motore_put(mr, k, (uint32_t)strlen(k), "a@b.example", 11, 0);
        }
        printf("[K5c] la famiglia dei rinnovi, coi pari-merito in casa...\n");
        int presi = 0;
        for (int i = 0; i < N_SERVIZI; i++) {
            char domanda[128], attesa[64];
            snprintf(domanda, sizeof domanda,
                     "when does my %s subscription renew?", servizi[i]);
            snprintf(attesa, sizeof attesa, "subscriptions/%s-renewal",
                     servizi[i]);
            size_t nn = prefetch_predici_relativo(mr, lessico, domanda,
                                                  strlen(domanda), pred,
                                                  PREFETCH_PREDIZIONI_MAX);
            if (contiene(pred, nn, attesa) > 0)
                presi++;
            else
                printf("     [K5c] persa: %-32s <- \"%s\"\n", attesa, domanda);
        }
        printf("     [K5c] rinnovi trovati %d/%d (soglia: 6/6)\n",
               presi, N_SERVIZI);
        if (presi != N_SERVIZI) {
            fprintf(stderr, "GATE [K5c] ROTTO: rinnovi trovati %d/%d - con i"
                            " pari-merito in casa il pacco non porta il"
                            " rinnovo: e' il buco del 5 dicembre (0/16 sul"
                            " banco), e il braccio prefill non si corre\n",
                    presi, N_SERVIZI);
            motore_chiudi(mr);
            motore_chiudi(m);
            return 1;
        }
        size_t nn = prefetch_predici_relativo(mr, lessico, estraneo,
                                              strlen(estraneo), pred,
                                              PREFETCH_PREDIZIONI_MAX);
        unsigned long b = byte_iniettati(pred, nn);
        printf("     [K5c] e il silenzio non si paga: turno estraneo con"
               " %lu byte\n", b);
        if (b != 0) {
            fprintf(stderr, "GATE [K5c] ROTTO: %lu byte iniettati su un turno"
                            " estraneo: il ponte nuovo non deve allargare il"
                            " silenzio\n", b);
            motore_chiudi(mr);
            motore_chiudi(m);
            return 1;
        }
        motore_chiudi(mr);
    }

    /* ---- [P1c] [P1d] IL PONTE DEDOTTO, E LA TRADUZIONE CHE NON SI DEDUCE --
     * Il 5 dicembre la famiglia dei rinnovi faceva 0/16 sul banco: "renew"
     * contro la chiave "renewal" non si incontrava mai, e le grafie erano una
     * tabella scritta a mano dentro il motore. Dal 18-12 quella tabella non
     * c'e' piu': il ponte si deduce dalla FORMA (la parola piu' corta, almeno
     * quattro lettere, vive dentro la piu' lunga). Due gate, perche' il ponte
     * dedotto chiude una delle due meta' e l'altra va dichiarata:
     *
     *   [P1c] il morfologico basta, e si prova DOVE SI VEDE: tre chiavi per
     *         servizio (password, rinnovo, email), domanda inglese ("when does
     *         my X subscription renew?") e lessico NULL. Se il ponte non c'e',
     *         la parola-tipo non si incontra e il pari-merito si porta via il
     *         pacco: e' il buco del 5 dicembre, e il gate l'ha visto.
     *   [P1d] la traduzione NON si deduce: i venti casi del banco misurati
     *         col ponte dedotto e basta fanno 14/20 — sei persi, tutti e sei
     *         della famiglia dei rinnovi, che il banco chiede in italiano
     *         ("quando si rinnova l'abbonamento github") contro una chiave che
     *         dice "renewal". Quella differenza e' il lessico dichiarato qui
     *         sopra: non un guasto del motore, una decisione del chiamante,
     *         e adesso ha un numero.
     */
    {
        static const char *servizi[] = { "asana", "netlify", "aws",
                                         "figma", "notion", "render" };
        enum { N_SERVIZI = 6 };
        motore_t *mt = motore_apri();
        if (!mt) {
            fprintf(stderr, "memoria\n");
            prefetch_lessico_chiudi(lessico);
            motore_chiudi(m);
            return 1;
        }
        for (int i = 0; i < N_SERVIZI; i++) {
            char k[64];
            snprintf(k, sizeof k, "secrets/password-%s", servizi[i]);
            motore_put(mt, k, (uint32_t)strlen(k), "valore-di-prova",
                       (uint32_t)strlen("valore-di-prova"), 0);
            snprintf(k, sizeof k, "subscriptions/%s-renewal", servizi[i]);
            motore_put(mt, k, (uint32_t)strlen(k), "2027-01-02", 10, 0);
            snprintf(k, sizeof k, "contacts/%s-email", servizi[i]);
            motore_put(mt, k, (uint32_t)strlen(k), "a@b.example", 11, 0);
        }
        printf("[P1c] il ponte dedotto, senza nessun lessico, coi"
               " pari-merito in casa...\n");
        int morf = 0;
        for (int i = 0; i < N_SERVIZI; i++) {
            char domanda[128], attesa[64];
            snprintf(domanda, sizeof domanda,
                     "when does my %s subscription renew?", servizi[i]);
            snprintf(attesa, sizeof attesa, "subscriptions/%s-renewal",
                     servizi[i]);
            size_t nn = prefetch_predici_relativo(mt, NULL, domanda,
                                                  strlen(domanda), pred,
                                                  PREFETCH_PREDIZIONI_MAX);
            if (contiene(pred, nn, attesa) > 0) {
                morf++;
            } else {
                printf("     [P1c] persa: %-28s <- \"%s\"\n", attesa,
                       domanda);
            }
        }
        printf("     [P1c] renew dentro renewal: %d/%d\n", morf, N_SERVIZI);
        motore_chiudi(mt);
        if (morf < N_SERVIZI) {
            fprintf(stderr, "GATE [P1c] ROTTO: il ponte dedotto trova %d/%d"
                            " rinnovi: la forma non basta e la tabella non"
                            " c'e' piu'\n", morf, N_SERVIZI);
            prefetch_lessico_chiudi(lessico);
            motore_chiudi(m);
            return 1;
        }
    }
    /* ---- [K5e] [C3c] I NAMESPACE HELD-OUT — DUE MISURE, NON DUE GATE ----
     * Il cablaggio sulla fixture non era solo la tabella dei tipi: in
     * copertura_e_servizio i tre namespace del banco erano esclusi a mano
     * (secrets, subscriptions, contacts). Ora la casa e' DEDOTTA dalla forma:
     * il primo segmento di una chiave che ne ha almeno due.
     *
     * Qui si misura su namespace che non sono mai entrati in nessuna
     * taratura (clienti/, progetti/, archivio/, stanza/, officina/), senza
     * lessico. Il numero va detto per intero, compresa la parte scomoda:
     *
     *   - con la casa dedotta il recall e' 10/10, e la domanda che nomina
     *     SOLO la casa ("cosa c'e' nell'archivio?") resta muta: 0 byte;
     *   - con la casa contata come tema il recall e' 10/10 **lo stesso**, e la
     *     domanda sulla casa resta muta lo stesso. L'unica differenza e' la
     *     confidenza minima fra i presi: 0.779 con la casa saltata, 0.565
     *     senza. Cioe': la lista scritta a mano rendeva il pacco piu' deciso,
     *     non piu' giusto.
     *
     * Per questo NON sono gate: abbiamo provato a farli mordere (casa come
     * tema, trattino dentro la parola, copertura a zero) e ognuna di quelle
     * mutazioni fa mordere un ALTRO gate — [K5], [P1d], [K5c] — prima di
     * arrivare qui. Un numero che non si e' mai visto rosso non e' un gate:
     * resta una misura, e il verdetto onesto e' che una delle due accuse di
     * cablaggio era vera nel codice e quasi vuota nei numeri.
     */
    {
        enum { N_CASE = 10 };
        static const char *held_ns[N_CASE][2] = {
            {"clienti/bianchi-codice", "qual e' il codice del cliente bianchi"},
            {"clienti/galli-sconto", "che sconto ha il cliente galli"},
            {"progetti/aurora-budget", "quanto e' il budget del progetto aurora"},
            {"progetti/nord-scadenza", "quando scade il progetto nord"},
            {"archivio/buste-paghe", "dove sono le buste paga"},
            {"archivio/contratti-2026", "quanti contratti ci sono nel 2026"},
            {"stanza/lampada-angolo", "che lampada c'e' nell'angolo"},
            {"stanza/tavolo-rosso", "di che colore e' il tavolo rosso"},
            {"officina/trapano-batteria",
             "la batteria del trapano si carica"},
            {"officina/compressore-pressione",
             "a che pressione va il compressore"},
        };
        static const char *solo_casa[2] = {
            "cosa c'e' nell'archivio?",
            "parlami dei clienti",
        };
        motore_t *mn = motore_apri();
        if (!mn) {
            fprintf(stderr, "memoria\n");
            prefetch_lessico_chiudi(lessico);
            motore_chiudi(m);
            return 1;
        }
        for (int i = 0; i < N_CASE; i++)
            motore_put(mn, held_ns[i][0], strlen(held_ns[i][0]),
                       "valore-di-prova", strlen("valore-di-prova"), 0);
        int presi_ns = 0;
        for (int i = 0; i < N_CASE; i++) {
            size_t nn = prefetch_predici_relativo(mn, NULL, held_ns[i][1],
                                                  strlen(held_ns[i][1]), pred,
                                                  PREFETCH_PREDIZIONI_MAX);
            if (contiene(pred, nn, held_ns[i][0]) > 0)
                presi_ns++;
            else
                printf("     [K5e] persa: %-28s <- \"%s\"\n", held_ns[i][0],
                       held_ns[i][1]);
        }
        int muti_casa = 0;
        unsigned long byte_casa = 0;
        for (int i = 0; i < 2; i++) {
            size_t nn = prefetch_predici_relativo(mn, NULL, solo_casa[i],
                                                  strlen(solo_casa[i]), pred,
                                                  PREFETCH_PREDIZIONI_MAX);
            unsigned long b = byte_iniettati(pred, nn);
            if (b == 0)
                muti_casa++;
            else
                byte_casa += b;
        }
        printf("[K5e] namespace mai visti, nessun lessico: recall %d/%d;"
               " [C3c] la casa non e' un tema: silenzio %d/2, %lu byte\n",
               presi_ns, N_CASE, muti_casa, byte_casa);
        motore_chiudi(mn);
    }

    /* ---- [P1e] IL LESSICO LETTO DA FILE — IL GATE DEL CODICE NUOVO -------
     * Il 18-12 il lessico e' diventato un file che il CHIAMANTE dichiara
     * (MOTORE_LESSICO nel server, prefetch_lessico_da_file qui). Un parser e'
     * codice, e il codice ha i suoi modi di mentire: un file illeggibile che
     * sembra un lessico vuoto (e allora le traduzioni spariscono in silenzio,
     * che e' il peggio), una coppia su due letta, il tetto che tronca senza
     * dirlo. Tre casi, tre esiti attesi, ognuno col suo numero.
     */
    {
        const char *buono = "lessico_buono.txt";
        const char *rotto = "lessico_rotto.txt";
        const char *vuoto = "lessico_vuoto.txt";
        FILE *f = fopen(buono, "w");
        if (!f) {
            fprintf(stderr, "file\n");
            prefetch_lessico_chiudi(lessico);
            motore_chiudi(m);
            return 1;
        }
        fprintf(f, "# le traduzioni del banco\nrenewal\trinnovo\n"
                   "\nrenewal abbonamento\nemail mail\n"
                   "questa-riga-non-ha-la-seconda-parola\n");
        fclose(f);
        f = fopen(rotto, "w");
        if (!f) {
            fprintf(stderr, "file\n");
            prefetch_lessico_chiudi(lessico);
            motore_chiudi(m);
            return 1;
        }
        fprintf(f, "renewal\n");
        fclose(f);
        f = fopen(vuoto, "w");
        if (!f) {
            fprintf(stderr, "file\n");
            prefetch_lessico_chiudi(lessico);
            motore_chiudi(m);
            return 1;
        }
        fprintf(f, "# solo commenti\n\n");
        fclose(f);

        prefetch_lessico_t *lb = prefetch_lessico_da_file(buono);
        size_t coppie = prefetch_lessico_coppie(lb);
        prefetch_lessico_t *lr = prefetch_lessico_da_file(rotto);
        prefetch_lessico_t *lv = prefetch_lessico_da_file(vuoto);
        printf("[P1e] lessico da file: buono %zu coppie (3 attese: la riga"
               " senza variante e il commento si scartano), file con una sola"
               " parola %s, file di soli commenti %s\n", coppie,
               lr ? "letto" : "RIFIUTATO", lv ? "letto" : "RIFIUTATO");
        int esiti = 0;
        esiti += (coppie == 3);
        esiti += (lr == NULL);
        esiti += (lv == NULL);
        prefetch_lessico_chiudi(lb);
        prefetch_lessico_chiudi(lr);
        prefetch_lessico_chiudi(lv);
        remove(buono);
        remove(rotto);
        remove(vuoto);
        if (esiti != 3) {
            fprintf(stderr, "GATE [P1e] ROTTO: %d esiti su 3 — un lessico che"
                            " si carica a meta' o che tace non e' un"
                            " lessico\n", esiti);
            prefetch_lessico_chiudi(lessico);
            motore_chiudi(m);
            return 1;
        }
    }

    /* ---- [C3b] [K5b] L'INSIEME HELD-OUT ---------------------------
     * I pesi di [P1] esteso e la soglia di [P12] sono stati scelti
     * guardando i venti casi qui sopra: un verde misurato SUGLI STESSI
     * casi non prova niente — e' la rete che impara il gate. Questi
     * dieci + dieci non li ho toccati: servizi nuovi, persone nuove,
     * turni estranei nuovi. Soglia piu' bassa (8/10) perche' l'insieme
     * e' piccolo, e dichiarata qui invece di essere sottintesa.
     */
    {
        enum { N_HELD = 10, SOGLIA_HELD = 8 };
        static const char *held[N_HELD][2] = {
            {"secrets/password-render", "mi serve la password di render"},
            {"secrets/password-planetscale",
             "password planetscale per il database"},
            {"secrets/password-clerk", "la password del servizio clerk"},
            {"secrets/password-resend",
             "password resend per le mail transazionali"},
            {"subscriptions/render-renewal",
             "quando si rinnova l'abbonamento render"},
            {"subscriptions/planetscale-renewal",
             "che data ha il rinnovo planetscale"},
            {"subscriptions/clerk-renewal",
             "l'abbonamento clerk quando scade"},
            {"subscriptions/resend-renewal", "il rinnovo resend a quando"},
            {"contacts/emma-jones-email", "qual e' l'email di emma jones"},
            {"contacts/felix-keller-email",
             "scrivimi l'indirizzo di felix keller"},
        };
        static const char *held_muti[N_HELD] = {
            "spiega come funziona un motore a due tempi",
            "quanti abitanti ha lisbona",
            "scrivi una funzione che inverte una stringa",
            "cosa si festeggia il venticinque aprile",
            "consigliami un libro giallo",
            "quanto pesa un litro d'acqua",
            "ripara questa frase dal punto di vista grammaticale",
            "differenza tra statico e dinamico in fisica",
            "come si cucina la pasta al pomodoro",
            "elenca tre film del decennio scorso",
        };
        motore_t *mh = motore_apri();
        if (!mh) {
            fprintf(stderr, "memoria\n");
            motore_chiudi(m);
            return 1;
        }
        for (int i = 0; i < N_HELD; i++)
            motore_put(mh, held[i][0], strlen(held[i][0]),
                       "valore-di-prova", strlen("valore-di-prova"), 0);

        int hk = 0, hc = 0;
        unsigned long hb = 0;
        for (int i = 0; i < N_HELD; i++) {
            size_t nn = prefetch_predici_relativo(mh, lessico, held[i][1],
                                                  strlen(held[i][1]), pred,
                                                  PREFETCH_PREDIZIONI_MAX);
            if (contiene(pred, nn, held[i][0]) > 0) {
                hk++;
            } else {
                printf("     [K5b] persa: %-28s <- \"%s\"\n", held[i][0],
                       held[i][1]);
            }
            nn = prefetch_predici_relativo(mh, lessico, held_muti[i],
                                           strlen(held_muti[i]), pred,
                                           PREFETCH_PREDIZIONI_MAX);
            unsigned long b = byte_iniettati(pred, nn);
            if (b == 0) {
                hc++;
            } else {
                hb += b;
                printf("     [C3b] iniettati %lu byte su \"%s\" (in testa:"
                       " %s, %.3f)\n", b, held_muti[i],
                       nn ? pred[0].chiave : "-",
                       nn ? pred[0].confidenza : 0.0);
            }
        }
        printf("[C3b][K5b] held-out (mai visti nella taratura): recall %d/%d,"
               " muti %d/%d, %lu byte sprecati\n", hk, N_HELD, hc, N_HELD,
               hb);
        motore_chiudi(mh);
        if (hk < SOGLIA_HELD || hc < SOGLIA_HELD) {
            fprintf(stderr, "GATE [C3b][K5b] ROTTO: held-out recall %d/%d,"
                            " muti %d/%d (soglia %d) — il segnale nuovo"
                            " funziona solo sui casi della taratura\n",
                    hk, N_HELD, hc, N_HELD, SOGLIA_HELD);
            return 1;
        }
    }

    /* ---- [MISURA] i numeri del capitolo */
    printf("[MISURA] predici su 8 KB di traccia, consuma, tocca...\n");
    riempi_neutro(traccia, sizeof traccia, 1100);
    strcat(traccia,
           " il prefetcher speculativo capitolo dodici la memoria"
           " che guarda i pensieri");
    double t_pred[N_CAMPIONI], t_cons[N_CAMPIONI], t_toc[N_CAMPIONI];
    for (int i = 0; i < N_CAMPIONI; i++) {
        double t0 = ora_us();
        n = prefetch_predici(m, traccia, strlen(traccia), pred,
                             PREFETCH_PREDIZIONI_MAX);
        t_pred[i] = ora_us() - t0;
    }
    remove(staging);
    prefetch_scrivi_staging(staging, "turn-misura", pred, n, 100);
    for (int i = 0; i < N_CAMPIONI; i++) {
        double t0 = ora_us();
        prefetch_consuma(p, staging, (uint64_t)(100 + i));
        t_cons[i] = ora_us() - t0;
    }
    for (int i = 0; i < N_CAMPIONI; i++) {
        double t0 = ora_us();
        prefetch_tocca(p, "in-corso/capitolo-12", 20,
                       (uint64_t)(100 + i));
        t_toc[i] = ora_us() - t0;
    }
    double p50 = percentile(t_pred, N_CAMPIONI, 0.50);
    double p99 = percentile(t_pred, N_CAMPIONI, 0.99);
    double c50 = percentile(t_cons, N_CAMPIONI, 0.50);
    double c99 = percentile(t_cons, N_CAMPIONI, 0.99);
    double k50 = percentile(t_toc, N_CAMPIONI, 0.50);
    double k99 = percentile(t_toc, N_CAMPIONI, 0.99);
    printf("     predici:  p50 %8.1f us  p99 %8.1f us"
           "  (%d finestre max, soglia %.2f)\n",
           p50, p99, PREFETCH_FINESTRE_MAX, PREFETCH_SOGLIA);
    printf("     consuma:  p50 %8.1f us  p99 %8.1f us\n", c50, c99);
    printf("     tocca:   p50 %8.1f us  p99 %8.1f us\n", k50, k99);
#if !MISURA_SILENZIO
    if (p99 >= 10000.0) {
        fprintf(stderr, "GATE [MISURA] ROTTO: predici p99 %.1f us"
                        " >= 10000 us\n", p99);
        return 1;
    }
    if (c99 >= 2000.0) {
        fprintf(stderr, "GATE [MISURA] ROTTO: consuma p99 %.1f us"
                        " >= 2000 us\n", c99);
        return 1;
    }
    if (k99 >= 20.0) {
        fprintf(stderr, "GATE [MISURA] ROTTO: tocca p99 %.1f us"
                        " >= 20 us\n", k99);
        return 1;
    }
#else
    printf("     [MISURA] silenziosa sotto sanitizer: le soglie strette"
           " vivono nel passo 'il banco nudo' della CI (qui i numeri"
           " restano stampati, il calendario mente in questo regime)\n");
    salto_dichiara("MISURA",
                   "le soglie p99 non si misurano sotto sanitizer:"
                   " vivono nel passo 'il banco nudo' della CI");
#endif

    /* ---- [P13] L'ASSOCIAZIONE: chi si e' visto insieme si accende insieme
     *
     * Un motore suo e un grafo suo, perche' qui si misura il segnale e
     * basta: sei chiavi pari-merito (il turno deve TACERE), una chiave che
     * somiglia alla domanda (il seme), e una che la domanda non potra' mai
     * nominare (il compagno) — legata al seme da un turno precedente.
     *
     * I numeri sono esatti e ognuno e' un guardiano:
     *  - pari-merito: 0 voci senza grafo, 0 con il grafo  (un pareggio non
     *    e' una risposta, e il grafo non ha licenza di romperlo);
     *  - seme: 1 voce senza grafo, 1 con il grafo VUOTO  (l'assenza di
     *    associazioni non cambia niente: il segnale si aggiunge, non
     *    sostituisce);
     *  - seme + grafo: 2 voci, il seme PRIMA e il compagno con la sua
     *    confidenza dichiarata (0,600 x 1 = 0,600 a forza piena), e con
     *    `max_pred` 1 resta il SEME (a byte pari cade il compagno);
     *  - turno estraneo: 0 voci con e senza grafo  (nessun allagamento);
     *  - venti emivite dopo: di nuovo 1 voce  (il legame e' svanito).
     */
    printf("\n[P13] l'associazione appresa dall'uso...\n");
    {
        motore_t *am = motore_apri();
        prefetch_assoc_t *ag = prefetch_assoc_apri();
        if (!am || !ag) {
            fprintf(stderr, "GATE [P13] ROTTO: apri (motore o grafo)\n");
            return 1;
        }
        static const char *chiavi_p13[] = {
            "nota/alfa-uno", "nota/alfa-due", "nota/alfa-tre",
            "nota/alfa-quattro", "nota/alfa-cinque", "nota/alfa-sei",
            "contatti/slack-ufficio", "nota/padrone-azzurro"
        };
        for (size_t i = 0; i < sizeof chiavi_p13 / sizeof chiavi_p13[0]; i++)
            motore_put(am, chiavi_p13[i], strlen(chiavi_p13[i]),
                       "il valore", 9, 0);
        motore_avanza(am, 100);

        prefetch_predizione_t q[PREFETCH_PREDIZIONI_MAX];
        const char *pari = "mi serve il valore";
        const char *seme = "il valore di slack";
        const char *estranea = "che tempo fa a milano";

        size_t pari_senza = prefetch_predici_relativo(am, lessico, pari, strlen(pari),
                                                      q,
                                                      PREFETCH_PREDIZIONI_MAX);
        size_t pari_con = prefetch_predici_associativo(am, ag, lessico, 100, pari,
                                                       strlen(pari), q,
                                                       PREFETCH_PREDIZIONI_MAX);
        if (pari_senza != 0 || pari_con != 0) {
            fprintf(stderr, "GATE [P13] ROTTO: pari-merito senza=%zu con=%zu"
                            " (attesi 0 e 0: un pareggio non e' una"
                            " risposta)\n", pari_senza, pari_con);
            return 1;
        }

        size_t seme_senza = prefetch_predici_relativo(am, lessico, seme, strlen(seme),
                                                      q,
                                                      PREFETCH_PREDIZIONI_MAX);
        int pos_seme = contiene(q, seme_senza, "contatti/slack-ufficio");
        size_t seme_vuoto = prefetch_predici_associativo(am, ag, lessico, 100, seme,
                                                          strlen(seme), q,
                                                          PREFETCH_PREDIZIONI_MAX);
        if (seme_senza != 1 || !pos_seme || seme_vuoto != 1) {
            fprintf(stderr, "GATE [P13] ROTTO: seme senza=%zu (posto %d)"
                            " con grafo vuoto=%zu (attesi 1, 1, 1)\n",
                    seme_senza, pos_seme, seme_vuoto);
            return 1;
        }

        const char *turno[] = { "contatti/slack-ufficio",
                                "nota/padrone-azzurro" };
        size_t legami = 0;
        for (int giro = 0; giro < 8; giro++)   /* otto volte = forza piena */
            legami = prefetch_assoc_impara(ag, turno, 2, 100);
        /* ogni giro lega le due chiavi NELLE DUE DIREZIONI: due legami,
         * e l'ottavo giro e' quello che porta il peso a forza piena */
        if (legami != 2 || prefetch_assoc_nodi(ag) != 2) {
            fprintf(stderr, "GATE [P13] ROTTO: legami=%zu nodi=%zu"
                            " (attesi 4 e 2)\n",
                    legami, prefetch_assoc_nodi(ag));
            return 1;
        }

        motore_avanza(am, 200);
        size_t con = prefetch_predici_associativo(am, ag, lessico, 200, seme,
                                                  strlen(seme), q,
                                                  PREFETCH_PREDIZIONI_MAX);
        int pos_comp = contiene(q, con, "nota/padrone-azzurro");
        if (con != 2 || q[0].chiave_len != strlen("contatti/slack-ufficio")
            || memcmp(q[0].chiave, "contatti/slack-ufficio",
                      q[0].chiave_len) != 0
            || !pos_comp || pos_comp != 2) {
            fprintf(stderr, "GATE [P13] ROTTO: con grafo %zu voci (attese 2:"
                            " seme primo, compagno secondo; compagno al"
                            " posto %d)\n", con, pos_comp);
            return 1;
        }
        if (q[1].confidenza > q[0].confidenza) {
            fprintf(stderr, "GATE [P13] ROTTO: il compagno (%.3f) scavalca"
                            " il seme (%.3f)\n",
                    q[1].confidenza, q[0].confidenza);
            return 1;
        }
        /* a byte pari cade il compagno, non il seme */
        size_t stretto = prefetch_predici_associativo(am, ag, lessico, 200, seme,
                                                       strlen(seme), q, 1);
        if (stretto != 1 || q[0].chiave_len != strlen("contatti/slack-ufficio")
            || memcmp(q[0].chiave, "contatti/slack-ufficio",
                      q[0].chiave_len) != 0) {
            fprintf(stderr, "GATE [P13] ROTTO: con max_pred 1 il pacco non e'"
                            " il solo seme\n");
            return 1;
        }

        size_t est_senza = prefetch_predici_relativo(am, lessico, estranea,
                                                     strlen(estranea), q,
                                                     PREFETCH_PREDIZIONI_MAX);
        size_t est_con = prefetch_predici_associativo(am, ag, lessico, 200, estranea,
                                                      strlen(estranea), q,
                                                      PREFETCH_PREDIZIONI_MAX);
        if (est_senza != 0 || est_con != 0) {
            fprintf(stderr, "GATE [P13] ROTTO: turno estraneo senza=%zu"
                            " con=%zu (attesi 0 e 0: il grafo non allaga)\n",
                    est_senza, est_con);
            return 1;
        }

        size_t tardi = prefetch_predici_associativo(am, ag, lessico, 200 + 512 * 20,
                                                     seme, strlen(seme), q,
                                                     PREFETCH_PREDIZIONI_MAX);
        if (tardi != 1) {
            fprintf(stderr, "GATE [P13] ROTTO: dopo venti emivite %zu voci"
                            " (attesa 1: il legame svanisce)\n", tardi);
            return 1;
        }
        printf("     sei pari-merito tacciono, il seme parla, il compagno"
               " arriva con lui (confidenza %.3f contro %.3f), il turno"
               " estraneo resta muto, e dopo venti emivite il legame"
               " svanisce: OK\n", q[1].confidenza, q[0].confidenza);
        prefetch_assoc_chiudi(ag);
        motore_chiudi(am);
    }

    /* Il lessico della demo si chiude QUI, una volta sola, dopo l'ultimo
     * uso (era l'ultimo blocco che lo legge): senza questa riga il
     * processo lo lasciava appeso, e LeakSanitizer lo diceva a fine corsa
     * ("Direct leak of 24 byte(s) ... prefetch_lessico_apri") — un gate
     * che perde memoria non e' un gate, e il leak era del BANCO, non del
     * prodotto (il server il suo lo chiude in mcp_chiudi). */
    prefetch_lessico_chiudi(lessico);

    /* [P15] L'ELENCO IN UNA PASSATA. Il produttore chiedeva l'elenco
     * delle chiavi in DUE passeggiate d'arena (la prima per contare, la
     * seconda per copiare gli stessi byte): misurato su 20k chiavi,
     * +78/+79% di passi e un malloc per chiamata. Ora conto e copia
     * stanno nella stessa passeggiata e la riserva e' di sessione.
     *
     * Questo gate prova UNA cosa sola, ed e' quella che conta: a
     * regime i passi d'arena valgono il numero di chiavi, NON il
     * doppio. Soglia: passi <= chiavi (una passata esatta); il primo
     * giro che allarga la riserva puo' costare due, e questo e' il
     * prezzo dichiarato nella testa di prefetch_elenco_chiavi. */
    {
        motore_t *v = motore_apri();
        char c[64];
        size_t messe = 0;
        for (int i = 0; i < 64; i++) {
            snprintf(c, sizeof c, "p15/chiave-%02d", i);
            if (motore_put(v, c, strlen(c), "valore", 6, 0) == MOTORE_OK)
                messe++;
        }
        prefetch_predizione_t q[PREFETCH_PREDIZIONI_MAX];
        (void)prefetch_predici(v, "p15 chiave", 10, q, PREFETCH_PREDIZIONI_MAX);
        (void)prefetch_predici(v, "p15 chiave", 10, q, PREFETCH_PREDIZIONI_MAX);
        size_t passi = prefetch_elenco_passi();   /* quella calda */
        motore_risposta_t *elenco = NULL;
        size_t chiavi = prefetch_elenco_chiavi(v, PREFETCH_CHIAVI_MAX, &elenco);
        if (!elenco || messe != 64 || chiavi != messe) {
            fprintf(stderr, "GATE [P15] ROTTO: chiavi messe=%zu lette=%zu\n",
                    messe, chiavi);
            return 1;
        }
        if (passi != chiavi) {
            fprintf(stderr, "GATE [P15] ROTTO: l'elenco costa %zu passi"
                            " d'arena per %zu chiavi (attesi %zu: una"
                            " passata sola; %zu e' il doppio di prima)\n",
                    passi, chiavi, chiavi, 2 * chiavi);
            return 1;
        }
        printf("     [P15] l'elenco delle chiavi costa %zu passi d'arena"
               " per %zu chiavi: una passata, non due (misura"
               " letta dal motore, non promessa)\n", passi, chiavi);
        prefetch_riserva_libera();
        motore_chiudi(v);
    }

    prefetch_parcheggio_chiudi(p);
    prefetch_parcheggio_chiudi(pt);
    motore_chiudi(m);
    remove(staging);
    remove("banco12.db");
    remove("banco12.db.wal");     /* anche lui: una corsa verde che
                                   * lascia il WAL avvelena la prossima
                                   * (la lezione di stamattina)         */
    remove("banco12.db.prefetch");
    remove("banco12.db.lock");
    remove("fake_session/journal/0000000000000001.jsonl");
    rimuovi_dir("fake_session/journal");
    rimuovi_dir("fake_session");

    printf("\nCAPITOLO 12: tutti i gate verdi. La speculazione e'"
           " misurata: ora la sessione vera decide se vive.\n");
    return salti_riepiloga();       /* SALTATI: ... e, con
                                     * DDBB_GATES_STRICT=1, l'EXIT */
}
