/*
 * demo_motore.c — il banco di prova del motore unico.
 *
 * Non e' solo una demo: ogni INVARIANTE ha un gate. Se un gate salta,
 * il processo restituisce 1 e la riga colpevole dice quale legge e'
 * caduta. (La lezione del decimo file, fatta politica: un test che
 * stampa senza bloccare non e' un test.)
 *
 *   GATE [I5/I6] round trip: 60000 valori, versioni e cancellazioni
 *   GATE [I7]    intervallo == conteggio indipendente + merge coda
 *   GATE [I7]    audit: le vive a vista == contatore interno
 *   GATE [I9]    bloom: zero falsi negativi sulle vive
 *   GATE [I1]    stesse 500 query pre/post reload: confidenze identiche
 *   GATE [I8]    anello: scadenze deterministiche senza un get
 *   GATE [I10]   corruzione e troncamento: prefisso sicuro
 *   GATE [I12]   lo snapshot e' tutto o nulla: sostituzione con
 *                una mossa (lettore POSIX aperto: il vecchio file
 *                resta COMPLETO), e il fallimento non lascia ne'
 *                meta' salva ne' tmp orfane
 *   GATE [I13]   il tempo va a disco con i dati: uno snapshot riaperto
 *                con un tick piu' basso non torna indietro, il TTL
 *                scade AL SUO tick anche dopo il riavvio, e un file
 *                PDB1 si legge ancora — col prezzo dichiarato (il
 *                clock riparte dal chiamante, e le nate sopra muoiono)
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
# include <direct.h>             /* _mkdir: il gate [I12] prova il fallimento */
#else
# include <sys/stat.h>           /* mkdir */
# include <unistd.h>             /* rmdir: in unistd.h, per la CI */
#endif

#include "motore.h"
#include "banchi.h"             /* i salti si dichiarano, si contano, e
                                 * con DDBB_GATES_STRICT=1 fanno rosso
                                 * il banco (una fonte sola) */

#define KCH 8                   /* il top-k di ogni chiedi della demo */

/* il top-k di ifade non serve qui: la teoria del banding e' nel
 * corpus (file 7 e 10); il motore si misura, non si spiegacima */

static double ora_ms(void)
{
#ifdef _WIN32
    static LARGE_INTEGER freq = { { 0, 0 } };
    LARGE_INTEGER c;
    if (freq.QuadPart == 0)
        QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&c);
    return (double)c.QuadPart * 1000. / (double)freq.QuadPart;
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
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

static void genera_sostituzione(char *dest, size_t cap, const char *originale,
                               uint32_t errori)
{
    snprintf(dest, cap, "%s", originale);
    size_t l = strlen(dest);
    for (uint32_t e = 0; e < errori; e++) {
        size_t p = (size_t)(prng() % (uint32_t)l);
        if (dest[p] < '0' || dest[p] > '9')
            continue;
        dest[p] = (char)('a' + (prng() % 26));
    }
}

static void genera_lettere(char *dest, size_t cap)
{
    for (size_t i = 0; i < 8 && i < cap - 1; i++)
        dest[i] = (char)('a' + (prng() % 26));
    dest[8] = '\0';
}

static long dimensione_file(const char *nome)
{
    FILE *f = fopen(nome, "rb");
    if (!f) return -1;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fclose(f);
    return n;
}

static int corrompi_byte(const char *nome, long off)
{
    FILE *f = fopen(nome, "r+b");
    if (!f) return -1;
    if (fseek(f, off, SEEK_SET) != 0) { fclose(f); return -1; }
    int c = fgetc(f);
    if (c == EOF) { fclose(f); return -1; }
    fseek(f, off, SEEK_SET);
    fputc(c ^ 0x5A, f);
    fclose(f);
    return 0;
}

/* un bersaglio impossibile per il gate [I12]: la sostituzione su una
 * directory esistente deve fallire, pulita */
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

static int tronca_file(const char *nome, long togli)
{
    long n = dimensione_file(nome);
    if (n < togli) return -1;
    FILE *f = fopen(nome, "rb");
    if (!f) return -1;
    uint8_t *buf = malloc((size_t)n);
    if (!buf) { fclose(f); return -1; }
    if (fread(buf, 1, (size_t)n, f) != (size_t)n)
        { free(buf); fclose(f); return -1; }
    fclose(f);
    f = fopen(nome, "wb");
    if (!f) { free(buf); return -1; }
    fwrite(buf, 1, (size_t)(n - togli), f);
    fclose(f);
    free(buf);
    return 0;
}

static int test_intervallo(motore_t *m);
static int autotest(void);

/* ----------------------------------------------------------------- main */

enum { N_CHIAVI = 60000, N_QUERY = 10000 };

int main(void)
{
    static char kbuf[40], vbuf[64];
    printf("==== IL MOTORE UNICO: dieci file, un sistema ====\n\n");

    motore_t *m = motore_apri();
    if (!m) {
        fprintf(stderr, "memoria\n");
        return 1;
    }
    motore_avanza(m, 1000);                    /* l'orologio e' nostro */

    printf("riempio l'arena: %d chiavi coi loro valori...\n", N_CHIAVI);
    double t0 = ora_ms();
    for (uint32_t i = 0; i < N_CHIAVI; i++) {
        int kl = snprintf(kbuf, sizeof kbuf, "u%07u", i);
        int vl = snprintf(vbuf, sizeof vbuf, "valore-di-%u", i);
        if (motore_put(m, kbuf, (size_t)kl, vbuf, (size_t)vl, 0) != MOTORE_OK)
            { fprintf(stderr, "put fallita\n"); return 1; }
    }
    printf("pieno: %d chiavi in %.0f ms\n", N_CHIAVI, ora_ms() - t0);
    motore_statistiche(m, "dopo carico");

    /* il passato sporco: sovrascrivo le pari, cancello le seste */
    for (uint32_t i = 0; i < N_CHIAVI; i += 2) {
        int kl = snprintf(kbuf, sizeof kbuf, "u%07u", i);
        int vl = snprintf(vbuf, sizeof vbuf, "valore-nuovo-di-%u", i);
        motore_put(m, kbuf, (size_t)kl, vbuf, (size_t)vl, 0);
    }
    for (uint32_t i = 0; i < N_CHIAVI; i += 6) {
        int kl = snprintf(kbuf, sizeof kbuf, "u%07u", i);
        motore_del(m, kbuf, (size_t)kl);
    }
    motore_statistiche(m, "dopo upd+del");

    /* ---------- la compattazione che impara ---------- */
    t0 = ora_ms();
    if (motore_compatta(m) != MOTORE_OK)
        { fprintf(stderr, "compattazione fallita\n"); return 1; }
    printf("\nmotore_compatta: svuota, ORDINA l'arena per chiave e rideriva "
           "tutto in %.0f ms — il \"merge\" che produce la geometria\n",
           ora_ms() - t0);
    motore_statistiche(m, "ordinata");

    /* ---------- il disco [I10] ---------- */
    t0 = ora_ms();
    if (motore_salva(m, "motore.db") != MOTORE_OK)
        { fprintf(stderr, "salva fallito\n"); return 1; }
    printf("motore_salva: %ld byte in %.0f ms\n",
           dimensione_file("motore.db"), ora_ms() - t0);

    t0 = ora_ms();
    motore_t *n2 = motore_apri_da("motore.db", 1000, NULL);
    if (!n2)
        { fprintf(stderr, "apri_da fallito\n"); return 1; }
    printf("motore_apri_da: %.0f ms (LSH + bloom + anello + recinto "
           "ricostruiti dal solo arena+CRC [I1])\n", ora_ms() - t0);
    motore_statistiche(n2, "ricaricato");

    if (test_intervallo(n2) != 0)
        return 1;

    /* ---------- i valori tornano dal disco ---------- */
    uint32_t sbagliate = 0;
    size_t dichiarate = 0;
    size_t audit_vive = motore_audit(n2, &dichiarate);
    if (audit_vive != dichiarate) {
        fprintf(stderr, "GATE [I7] ROTTO: audit %zu != contatore %zu\n",
                audit_vive, dichiarate);
        return 1;
    }
    for (uint32_t i = 0; i < N_CHIAVI; i++) {
        uint32_t id = (i * 7919u) % N_CHIAVI;
        int kl = snprintf(kbuf, sizeof kbuf, "u%07u", id);
        if (id % 6 == 0 || id == 2755) {             /* il merge-coda ha
                                                      * cancellato 2755  */
            if (motore_get(n2, kbuf, (size_t)kl, NULL) != NULL)
                sbagliate++;                          /* risorta!   */
        } else {
            /* e ha sovrascritto 2505: il valore atteso e' quello nuovo */
            int vl;
            if (id == 2505)
                vl = snprintf(vbuf, sizeof vbuf, "aggiornato-in-coda");
            else
                vl = snprintf(vbuf, sizeof vbuf,
                              id % 2 == 0 ? "valore-nuovo-di-%u" : "valore-di-%u",
                              id);
            uint32_t dl;
            const uint8_t *g = motore_get(n2, kbuf, (size_t)kl, &dl);
            if (!g || dl != (uint32_t)vl || memcmp(g, vbuf, dl) != 0)
                sbagliate++;
        }
    }
    printf("verifica dal disco: %u sbagliate su %d verifiche (valori, "
           "versioni, cancellazioni) + audit %zu vive == contatore: "
           "[I7] regge\n\n", sbagliate, N_CHIAVI, audit_vive);
    if (sbagliate != 0) {
        fprintf(stderr, "GATE [I5/I6] ROTTO: %u sbagliate dal disco\n",
                sbagliate);
        return 1;
    }

    /* ---------- esatti, e la porta del certamente-no ---------- */
    {
        enum { CAMPIONI = 100000 };
        static double t[CAMPIONI];
        double media = 0;
        for (int i = 0; i < CAMPIONI; i++) {
            int kl = snprintf(kbuf, sizeof kbuf, "u%07u",
                              (uint32_t)((i * 7919) % N_CHIAVI));
            double a = ora_ms();
            motore_get(n2, kbuf, (size_t)kl, NULL);
            t[i] = ora_ms() - a;
            media += t[i];
        }
        qsort(t, CAMPIONI, sizeof t[0], cmp_double);
        printf("esatti: media %.3f us  p50 %.3f  p99 %.3f  max %.1f us\n",
               media / CAMPIONI * 1000.0,
               t[CAMPIONI / 2] * 1000.0,
               t[CAMPIONI * 99 / 100] * 1000.0,
               t[CAMPIONI - 1] * 1000.0);

        uint32_t forse = 0;
        for (int i = 0; i < CAMPIONI; i++) {
            int kl = snprintf(kbuf, sizeof kbuf, "a%07u", (uint32_t)i);
            if (motore_presente(n2, kbuf, (size_t)kl))
                forse++;                              /* il bloom dice "va' a vedere" */
            if (motore_get(n2, kbuf, (size_t)kl, NULL) != NULL) {
                fprintf(stderr, "GATE [I6] ROTTO: un alieno ha risposto\n");
                return 1;
            }
        }
        printf("alieni: la porta bloom ha detto \"certamente no\" senza "
               "toccare lo slot nel %.2f%% dei casi; falsi \"forse\" "
               "misurati: %.3f%% (la teoria vive nella m/n di statistiche)\n\n",
               100.0 * (1.0 - (double)forse / CAMPIONI),
               100.0 * (double)forse / CAMPIONI);
    }

    /* ---------- la domanda probabile ---------- */
    {
        static char qs[N_QUERY][16], veri[N_QUERY][16];
        static double lat[N_QUERY];
        static motore_risposta_t ris[KCH];
        uint32_t top1 = 0, topk = 0, dichiarate_q = 0;
        double somma_conf = 0, somma_pari = 0;
        size_t somma_cand = 0;

        for (int q = 0; q < N_QUERY; q++) {
            uint32_t id = prng() % N_CHIAVI;
            if (id % 6 == 0)
                id = (id + 1) % N_CHIAVI;             /* le seste morte */
            snprintf(veri[q], sizeof veri[q], "u%07u", id);
            genera_sostituzione(qs[q], sizeof qs[q], veri[q], 1);
        }

        printf("== %d refusi di sostituzione, sul RICARICATO ==\n", N_QUERY);
        for (int q = 0; q < N_QUERY; q++) {
            size_t n_cand;
            double a = ora_ms();
            size_t n = motore_chiedi(n2, qs[q], strlen(qs[q]), KCH, ris,
                                     &n_cand);
            lat[q] = ora_ms() - a;
            somma_cand += n_cand;

            int vv1 = n > 0 && ris[0].chiave_len == strlen(veri[q]) &&
                      memcmp(ris[0].chiave, veri[q], ris[0].chiave_len) == 0;
            int vvk = vv1;
            for (size_t r = 1; r < n; r++)
                if (ris[r].chiave_len == strlen(veri[q]) &&
                    memcmp(ris[r].chiave, veri[q], ris[r].chiave_len) == 0)
                    vvk = 1;
            top1 += (uint32_t)vv1;
            topk += (uint32_t)vvk;

            size_t pari = 0;
            for (size_t r = 0; r < n; r++)
                if (ris[r].confidenza >= ris[0].confidenza - 1e-9)
                    pari++;
            somma_pari += (double)pari;
            if (n > 0 && ris[0].confidenza >= 0.40) {
                dichiarate_q++;
                somma_conf += ris[0].confidenza;
            }
        }
        qsort(lat, N_QUERY, sizeof lat[0], cmp_double);
        printf("   verita' al 1o posto: %4.1f%%   nel top-%d: %4.1f%%   "
               "(candidati medi: %zu)\n",
               100.0 * top1 / N_QUERY, KCH, 100.0 * topk / N_QUERY,
               somma_cand / N_QUERY);
        printf("   dichiarate sopra 0.40: %4.1f%% (confidenza media %.2f), "
               "gruppo dei pari-merito: %.1f\n",
               100.0 * dichiarate_q / N_QUERY,
               dichiarate_q ? somma_conf / dichiarate_q : 0.0,
               somma_pari / N_QUERY);
        printf("   latenza: p50 %.3f ms   p99 %.3f ms\n\n",
               lat[N_QUERY / 2], lat[N_QUERY * 99 / 100]);
        if ((uint64_t)topk * 100 < (uint64_t)N_QUERY * 80) {
            fprintf(stderr, "GATE [recall] ROTTO: top-%d %.1f%% sotto 80%%\n",
                    KCH, 100.0 * topk / N_QUERY);
            return 1;
        }

        uint32_t spurie = 0;
        for (int q = 0; q < N_QUERY; q++) {
            char aliena[16];
            genera_lettere(aliena, sizeof aliena);
            size_t n = motore_chiedi(n2, aliena, 8, KCH, ris, NULL);
            if (n > 0 && ris[0].confidenza >= 0.40)
                spurie++;
        }
        printf("alieni semantici con risposta spuria sopra soglia: %u su %d\n\n",
               spurie, N_QUERY);
        if (spurie > 100) {
            fprintf(stderr, "GATE [I6-precisione] ROTTO: %u spurie su %d\n",
                    spurie, N_QUERY);
            return 1;
        }
    }

    /* ---------- l'anello: la tempesta senza un get ---------- */
    {
        motore_t *st = motore_apri();
        if (!st)
            { fprintf(stderr, "memoria\n"); return 1; }
        motore_avanza(st, 100);
        enum { N_STESSA = 20000 };
        t0 = ora_ms();
        for (uint32_t i = 0; i < N_STESSA; i++) {
            int kl = snprintf(kbuf, sizeof kbuf, "s%06u", i);
            motore_put(st, kbuf, (size_t)kl, "v", 1, 500);
        }
        printf("l'anello: %d chiavi con la STESSA scadenza inserite in "
               "%.0f ms\n", N_STESSA, ora_ms() - t0);

        t0 = ora_ms();
        motore_avanza(st, 600);                       /* il tick mortale */
        size_t dich = 0;
        size_t vive = motore_audit(st, &dich);
        printf("avanza al tick mortale: %.1f ms per %d scadenze in batch, "
               "SENZA leggere una chiave: restano %zu vite (attese 0)\n",
               ora_ms() - t0, N_STESSA, vive);
        if (vive != 0 || dich != 0) {
            fprintf(stderr, "GATE [I8] ROTTO: restano %zu vite "
                    "(dichiarate %zu)\n", vive, dich);
            return 1;
        }
        motore_statistiche(st, "post-tempesta");

        uint32_t ripopolate = 0;
        for (uint32_t i = 0; i < 200; i++) {
            int kl = snprintf(kbuf, sizeof kbuf, "s%06u", i);
            motore_put(st, kbuf, (size_t)kl, "v2", 2, 400);
        }
        for (uint32_t i = 0; i < 200; i++) {
            int kl = snprintf(kbuf, sizeof kbuf, "s%06u", i);
            uint32_t dl;
            const uint8_t *g = motore_get(st, kbuf, (size_t)kl, &dl);
            if (g && dl == 2 && memcmp(g, "v2", 2) == 0)
                ripopolate++;
        }
        printf("riciclo: %u/200 chiavi subito ripopolate coi valori "
               "giusti (nodi dell'anello riciclati con loro)\n\n",
               ripopolate);
        if (ripopolate != 200) {
            fprintf(stderr, "GATE [I8] ROTTO: riciclo parziale %u/200\n",
                    ripopolate);
            return 1;
        }
        motore_chiudi(st);
    }

    /* ---------- il banco degli invarianti ---------- */
    if (autotest() != 0)
        return 1;

    remove("motore.db");
    motore_chiudi(n2);
    motore_chiudi(m);
    printf("verde: il motore unico tiene le promesse di motore.h, e ogni "
           "contratto rotto avrebbe fermato la demo prima.\n");
    return salti_riepiloga();       /* SALTATI: ... e, con
                                     * DDBB_GATES_STRICT=1, l'EXIT */
}

/* -------------------------------------------------------------- intervallo */

/*
 * [I7] in tre atti:
 *  1. l'intervallo conta esattamente cio' che conta un giro di get
 *     indipendente (un get per chiave dell'intervallo);
 *  2. merge con la coda: overwrite dopo l'ultimo ordine => valore
 *     nuovo; nata in coda dentro il range => trovata; cancellata =>
 *     assente;
 *  3. l'audit: le vive a vista == il contatore interno.
 */
static int test_intervallo(motore_t *m)
{
    static motore_risposta_t out[4096];
    const char *da = "u0002500", *a = "u0003499";
    char kbuf[16];

    size_t attese = 0;
    for (uint32_t i = 2500; i <= 3499; i++) {
        snprintf(kbuf, sizeof kbuf, "u%07u", i);
        if (motore_get(m, kbuf, 8, NULL))
            attese++;
    }
    size_t totali = 0;
    uint32_t passi = 0;
    size_t n = motore_intervallo(m, da, 8, a, 8, 4096, out, &totali, &passi);
    printf("intervallo [%s .. %s]: indipendente %zu, scan %zu totali "
           "(%zu in out) in %u passi\n",
           da, a, attese, totali, n, passi);
    if (totali != attese || n != attese || attese == 0) {
        fprintf(stderr, "GATE [I7] ROTTO: scan %zu != conteggio %zu\n",
                totali, attese);
        return 1;
    }

    /* il merge vivo: la coda dopo l'ultimo merge */
    motore_put(m, "u0002505", 8, "aggiornato-in-coda", 18, 0);
    motore_del(m, "u0002755", 8);
    motore_put(m, "u00029zz", 8, "nata-in-coda", 13, 0);

    attese = 0;
    for (uint32_t i = 2500; i <= 3499; i++) {
        snprintf(kbuf, sizeof kbuf, "u%07u", i);
        if (motore_get(m, kbuf, 8, NULL))
            attese++;
    }
    attese += 1;                                     /* u00029zz, in coda */

    size_t totale2 = 0;
    n = motore_intervallo(m, da, 8, a, 8, 4096, out, &totale2, &passi);
    printf("dopo il merge coda: scan %zu, indipendente %zu\n", totale2, attese);
    if (totale2 != attese) {
        fprintf(stderr, "GATE [I7] ROTTO: merge coda %zu != attese %zu\n",
                totale2, attese);
        return 1;
    }

    int trovata_coda = 0, valore_nuovo = 0, cancellata_risorta = 0;
    for (size_t r = 0; r < n; r++) {
        if (out[r].chiave_len == 8 && memcmp(out[r].chiave, "u00029zz", 8) == 0 &&
            out[r].valore_len == 13 &&
            memcmp(out[r].valore, "nata-in-coda", 13) == 0)
            trovata_coda = 1;
        if (out[r].chiave_len == 8 && memcmp(out[r].chiave, "u0002505", 8) == 0 &&
            out[r].valore_len == 18 &&
            memcmp(out[r].valore, "aggiornato-in-coda", 18) == 0)
            valore_nuovo = 1;
        if (out[r].chiave_len == 8 && memcmp(out[r].chiave, "u0002755", 8) == 0)
            cancellata_risorta = 1;
    }
    if (!trovata_coda || !valore_nuovo || cancellata_risorta) {
        fprintf(stderr, "GATE [I7] ROTTO: coda nata %d, valore nuovo %d, "
                "cancellata risorta %d\n",
                trovata_coda, valore_nuovo, cancellata_risorta);
        return 1;
    }
    printf("merge della coda: la nata in coda e' dentro col suo valore, "
           "l'overwrite ha il valore NUOVO, la cancellata non risorge: "
           "[I7] regge su tutti i conti\n\n");

    /* IL RANGE ROVESCIATO NON E' UN ERRORE: E' VUOTO — ma "vuoto" va detto
     * anche agli OUTPUT. Un revisore esterno aveva accusato questo punto
     * (il 18-12): "motore_intervallo su da > a ritorna 0 prima di azzerare
     * *totali e *passi_seek", e chi chiama si teneva i numeri di prima. Il
     * codice era gia' sano; quello che mancava era la riga che lo prova.
     * Due casi: un range invertito all'ingrosso, e il caso subdolo del
     * confronto lessicografico COMPLETO — "beta" contro "b": con il solo
     * memcmp sulla parte comune i due sembrano ordinati ("b" e' prefisso di
     * "beta"), e la passeggiata partiva per niente. */
    {
        size_t tot_r = 123;
        uint32_t passi_r = 456;
        motore_risposta_t out_r[4];
        size_t n_r = motore_intervallo(m, "u0009", 5, "u0001", 5, 4, out_r,
                                       &tot_r, &passi_r);
        if (n_r != 0 || tot_r != 0 || passi_r != 0) {
            fprintf(stderr, "GATE [I7] ROTTO: range invertito (da > a) ->"
                            " n=%zu totali=%zu passi=%u (attesi 0/0/0:"
                            " il vuoto si dice anche agli output)\n",
                    n_r, tot_r, passi_r);
            return 1;
        }
        motore_put(m, "zz-prefisso", 11, "1", 1, 0);
        motore_put(m, "zz-prefisso-lungo", 17, "2", 1, 0);
        size_t tot_p = 777;
        uint32_t passi_p = 888;
        n_r = motore_intervallo(m, "zz-prefisso-lungo", 17, "zz-prefisso", 11,
                                4, out_r, &tot_p, &passi_p);
        if (n_r != 0 || tot_p != 0 || passi_p != 0) {
            fprintf(stderr, "GATE [I7] ROTTO: \"...-lungo\" contro il suo"
                            " prefisso non e' un range: n=%zu totali=%zu"
                            " passi=%u (attesi 0/0/0 — col solo memcmp"
                            " sulla parte comune sembrerebbe ordinato)\n",
                    n_r, tot_p, passi_p);
            return 1;
        }
        size_t tot_o = 0;
        n_r = motore_intervallo(m, "zz-prefisso", 11, "zz-prefisso-lungo", 17,
                                4, out_r, &tot_o, NULL);
        if (n_r != 2 || tot_o != 2) {
            fprintf(stderr, "GATE [I7] ROTTO: il verso giusto deve trovarle"
                            " entrambe: n=%zu totali=%zu (attese 2)\n",
                    n_r, tot_o);
            return 1;
        }
        motore_del(m, "zz-prefisso", 11);
        motore_del(m, "zz-prefisso-lungo", 17);
        printf("range rovesciato: il vuoto si dichiara anche negli output"
               " (totali e passi a 0, non i numeri di prima), e il prefisso"
               " non inganna il confronto: [I7] regge\n\n");
    }
    return 0;
}

/* ------------------------------------------------------------- autotest */

enum { N_CASI = 500, NK = 3000 };

/*
 * A esatto+valori [I6]
 * B stesse 500 query pre/post reload: le confidenze del top-k sono una
 *   multiset IDENTICA — il file porta solo l'arena: se ricostruisse una
 *   memoria diversa, qui cadrebbe tutto [I1]
 * C bloom mai bugiardo in negativo sulle vive [I9]
 * D la cancellata non risponde MAI [I3][I6]
 * E l'anello deterministico: scadenze al tick, tempesta, ttl risorto
 *   dal disco e bruciato nel ricaricato [I8]
 * F corruzione 1 byte: persa SOLO l'ultima [I5]
 * G troncamento: il prefisso resta [I5]
 */

/* [I13] un file v2 riscritto con l'header v1: stessa arena, nessun
 * tick. Serve al gate per provare due cose in un colpo solo — che i
 * PDB1 si leggono ancora, e quanto costa (il clock riparte dal
 * chiamante, quindi le voci nate sopra di lui sembrano nate nel futuro
 * e la sottrazione va in wrap: muoiono al caricamento). Il file che ne
 * esce e' un PDB1 legittimo, non un file rotto. */
static int ripiega_a_v1(const char *sorgente, const char *destinazione)
{
    FILE *in = fopen(sorgente, "rb");
    if (!in)
        return -1;
    if (fseek(in, 0, SEEK_END) != 0) { fclose(in); return -1; }
    long dim = ftell(in);
    if (dim < 16) { fclose(in); return -1; }
    rewind(in);
    uint8_t *tutto = malloc((size_t)dim);
    if (!tutto) { fclose(in); return -1; }
    size_t letti = fread(tutto, 1, (size_t)dim, in);
    fclose(in);
    if (letti != (size_t)dim || memcmp(tutto, "PDB2", 4) != 0) {
        free(tutto);
        return -1;
    }
    FILE *out = fopen(destinazione, "wb");
    if (!out) { free(tutto); return -1; }
    uint8_t header[12];
    memcpy(header, "PDB1", 4);
    memcpy(header + 4, tutto + 4, 4);       /* la versione dei record  */
    memcpy(header + 8, tutto + 8, 4);       /* quante ne dichiara      */
    int ok = fwrite(header, 1, sizeof header, out) == sizeof header &&
             fwrite(tutto + 16, 1, (size_t)dim - 16, out) == (size_t)dim - 16;
    fclose(out);
    free(tutto);
    return ok ? 0 : -1;
}

/* ------------------------------------------------- [PACK] il gate dell'archivio
 *
 * Le ipotesi H1-H8 di didattica/preregistrazione-pack.md. Ogni
 * asserzione quantitativa ha la sua soglia numerata stampata; un gate
 * che salta incrementa errori e l'EXIT del banco diventa != 0. I file
 * vivi e le COPIE manomesse stanno in <temp>/ddbb_pack_gate, FUORI
 * dall'albero di lavoro: la regola di casa vuole il rosso visto su una
 * copia fuori, non sull'originale.
 */

static void via_temp(char *out, size_t cap, const char *dir, const char *nome)
{
#ifdef _WIN32
    snprintf(out, cap, "%s\\%s", dir, nome);
#else
    snprintf(out, cap, "%s/%s", dir, nome);
#endif
}

/* 1 = i due file sono byte-identici (stessa dimensione, stesso contenuto) */
static int file_identici(const char *a, const char *b)
{
    long da = dimensione_file(a), db = dimensione_file(b);
    if (da < 0 || db < 0 || da != db)
        return 0;
    FILE *fa = fopen(a, "rb"), *fb = fopen(b, "rb");
    if (!fa || !fb) {
        if (fa) fclose(fa);
        if (fb) fclose(fb);
        return 0;
    }
    int identici = 1;
    for (long i = 0; i < da; i++) {
        if (fgetc(fa) != fgetc(fb)) { identici = 0; break; }
    }
    fclose(fa);
    fclose(fb);
    return identici;
}

/* legge n byte da offset off; 0 = ok, -1 = non li ha letti */
static int leggi_da(const char *nome, long off, uint8_t *buf, size_t n)
{
    FILE *f = fopen(nome, "rb");
    if (!f)
        return -1;
    if (fseek(f, off, SEEK_SET) != 0) { fclose(f); return -1; }
    size_t letti = fread(buf, 1, n, f);
    fclose(f);
    return letti == n ? 0 : -1;
}

/* [I17] LA RICERCA NEL TESTO: il contratto di
 * didattica/preregistrazione-testo.md, un punto per volta. La classifica
 * intera la confronta con un BM25 scritto a parte strumenti/prova-testo.py;
 * qui stanno le cose che un corpus di domande non chiede mai: i morti, gli
 * scaduti, l'ordine di scrittura, il calore. Mutanti visti rossi: vedi il
 * commit. */
static int testo_e(motore_t *m, const char *q, const char *attese[],
                   size_t n_attese, const char *cosa)
{
    motore_testo_t r[8];
    size_t n = 0, tot = 0;
    int e = motore_cerca_testo(m, q, strlen(q), 8, r, &n, &tot);
    int ok = e == MOTORE_OK && n == n_attese && tot == n_attese;
    for (size_t i = 0; ok && i < n; i++) {
        ok = r[i].nota.chiave_len == strlen(attese[i]) &&
             memcmp(r[i].nota.chiave, attese[i], r[i].nota.chiave_len) == 0 &&
             r[i].nota.confidenza > 0.0 && r[i].nota.confidenza < 1.0;
    }
    if (!ok)
        printf("ERRORE [I17]: %s: '%s' ha dato %zu note (attese %zu), esito"
               " %d\n", cosa, q, n, n_attese, e);
    return ok ? 0 : 1;
}

static int gate_testo(void)
{
    int rotti = 0;
    motore_t *m = motore_apri();
    if (!m)
        return 1;
#define METTI(k, v, ttl) motore_put(m, (k), strlen(k), (v), strlen(v), (ttl))
    /* scritte in ordine CONTRARIO alla chiave: a pari merito decide il
     * contenuto, non la nascita */
    METTI("n/3", "il gateway chiude dopo trenta secondi", 0);
    METTI("n/2", "il gateway chiude dopo trenta secondi", 0);
    METTI("n/1", "vecchio testo sul gateway", 0);
    METTI("n/1", "ora parla di gatti", 0);                 /* sorpassata   */
    METTI("n/4", "gateway cancellato", 0);
    motore_del(m, "n/4", 3);
    METTI("n/5", "gateway effimero", 5);
    METTI("n/6", "Perch\xC3\xA9 \xE2\x80\x9Clento\xE2\x80\x9D", 0);
    motore_avanza(m, 10);                                  /* n/5 scade    */

    const char *due[] = { "n/2", "n/3" }, *uno[] = { "n/1" },
               *sei[] = { "n/6" };
    rotti += testo_e(m, "GATEWAY", due, 2, "vive, in ordine di chiave");
    rotti += testo_e(m, "gatti", uno, 1, "la versione corrente");
    rotti += testo_e(m, "PERCH\xC3\x89", sei, 1, "la maiuscola accentata");
    rotti += testo_e(m, "lento", sei, 1, "le virgolette separano");
    rotti += testo_e(m, "gatewa", NULL, 0, "solo parole intere");
    rotti += testo_e(m, "zanzibar", NULL, 0, "silenzio se non c'e'");
    rotti += testo_e(m, " ...", NULL, 0, "domanda senza parole");

    /* una parola che non c'e' abbassa la confidenza, non la nasconde */
    motore_testo_t r[8];
    size_t n = 0;
    motore_cerca_testo(m, "gatti", 5, 8, r, &n, NULL);
    double sola = n == 1 ? r[0].nota.confidenza : 0.0;
    motore_cerca_testo(m, "gatti zanzibar", 14, 8, r, &n, NULL);
    double mista = n == 1 ? r[0].nota.confidenza : 1.0;
    if (!(mista < sola)) {
        printf("ERRORE [I17]: la parola assente non abbassa la confidenza"
               " (%.3f contro %.3f)\n", mista, sola);
        rotti++;
    }

    /* la compattazione e' un trasloco: stessa risposta */
    motore_compatta(m);
    rotti += testo_e(m, "gateway", due, 2, "dopo la compattazione");

    /* guardare non scalda [I14] */
    uint32_t t0 = 0, u0 = 0, t1 = 0, u1 = 0;
    motore_calore(m, "n/2", 3, &t0, &u0);
    motore_cerca_testo(m, "gateway", 7, 8, r, &n, NULL);
    motore_calore(m, "n/2", 3, &t1, &u1);
    if (t0 != t1 || u0 != u1) {
        printf("ERRORE [I17]: la ricerca ha scaldato la nota (%u -> %u)\n",
               t0, t1);
        rotti++;
    }

    /* 64 parole diverse passano, 65 no; la stessa parola conta una volta */
    char q[1024];
    size_t l = 0;
    for (int i = 0; i < MOTORE_TERMINI_MAX; i++)
        l += (size_t)snprintf(q + l, sizeof q - l, "w%d gateway ", i);
    int troppe = motore_cerca_testo(m, q, l, 8, r, &n, NULL);
    size_t taglio = l - strlen("w63 gateway ");
    int giuste = motore_cerca_testo(m, q, taglio, 8, r, &n, NULL);
    if (troppe != MOTORE_ERR_TERMINI || giuste != MOTORE_OK || n != 2) {
        printf("ERRORE [I17]: il muro delle %d parole (65: %d, 64: %d)\n",
               MOTORE_TERMINI_MAX, troppe, giuste);
        rotti++;
    }
#undef METTI
    motore_chiudi(m);
    if (rotti == 0)
        printf("autotest [I17]: ricerca nel testo: solo le vive, parole"
               " intere, pari merito per chiave, calore fermo: OK\n");
    return rotti;
}

static int gate_pack(void)
{
    int errori = 0;
    char tmp[512], dir[600];
#ifdef _WIN32
    DWORD n = GetTempPathA((DWORD)sizeof tmp, tmp);
    if (n == 0 || n >= sizeof tmp)
        snprintf(tmp, sizeof tmp, ".");
#else
    const char *t = getenv("TMPDIR");
    snprintf(tmp, sizeof tmp, "%s", (t && *t) ? t : "/tmp");
#endif
    via_temp(dir, sizeof dir, tmp, "ddbb_pack_gate");
    crea_dir(dir);

    char p_vuoto[700], p_uno[700], p_a[700], p_b[700], p_rt[700],
         p_db[700], p_new[700], p_new2[700], p_copia[700], p_copia2[700],
         p_ines[700], p_tick[700], p_new3[700], p_new4[700], p_x[700];
    via_temp(p_vuoto, sizeof p_vuoto, dir, "vuoto.ddbp");
    via_temp(p_uno, sizeof p_uno, dir, "uno.ddbp");
    via_temp(p_a, sizeof p_a, dir, "a.ddbp");
    via_temp(p_b, sizeof p_b, dir, "b.ddbp");
    via_temp(p_rt, sizeof p_rt, dir, "roundtrip.ddbp");
    via_temp(p_db, sizeof p_db, dir, "snapshot.db");
    via_temp(p_new, sizeof p_new, dir, "nuovo.db");
    via_temp(p_new2, sizeof p_new2, dir, "nuovo2.db");
    via_temp(p_copia, sizeof p_copia, dir, "copia_payload.ddbp");
    via_temp(p_copia2, sizeof p_copia2, dir, "copia_manifesto.ddbp");
    via_temp(p_ines, sizeof p_ines, dir, "esistente.db");
    via_temp(p_tick, sizeof p_tick, dir, "tick.ddbp");
    via_temp(p_new3, sizeof p_new3, dir, "nuovo3.db");
    via_temp(p_new4, sizeof p_new4, dir, "nuovo4.db");
    via_temp(p_x, sizeof p_x, dir, "mai_nato.db");

    printf("\n[PACK] l'archivio portabile .ddbp: determinismo, catena di"
           " integrita', refusal — le ipotesi H1-H8 del preregistro\n");

    /* ---- H6: lo sha256 e' VERO, non un hash di fantasia ------------
     * Vettori calcolati con un'implementazione INDIPENDENTE (hashlib di
     * Python) e scritti qui a letterale: i banchi restano a letterali
     * di proposito. Soglia: 32/32 byte esatti per digest, 26/26 per il
     * payload del vettore. */
    {
        static const uint8_t SHA_VUOTO[32] = {
            0xe3,0xb0,0xc4,0x42,0x98,0xfc,0x1c,0x14,0x9a,0xfb,0xf4,0xc8,
            0x99,0x6f,0xb9,0x24,0x27,0xae,0x41,0xe4,0x64,0x9b,0x93,0x4c,
            0xa4,0x95,0x99,0x1b,0x78,0x52,0xb8,0x55 };
        static const uint8_t PAYLOAD_UNO[26] = {
            0xea,0x38,0x0c,0xee, 0x01,0x00,0x00,0x00, 0x01,0x00,0x00,0x00,
            0x00,0x00,0x00,0x00, 0x07,0x00,0x00,0x00, 0xb2,0xf8,0x39,0x2d,
            0x6b,0x76 };
        static const uint8_t SHA_UNO[32] = {
            0xe6,0xbb,0xdb,0x66,0xb0,0xc7,0x98,0xcc,0x83,0x11,0xfd,0x28,
            0xef,0x60,0xbc,0xb0,0x33,0xb2,0xee,0x8c,0xd0,0xdf,0xb6,0x6c,
            0x6a,0xe6,0xc2,0x23,0x6c,0xf0,0x40,0x8f };
        uint8_t buf[32];
        int giusti = 0;

        motore_t *e = motore_apri();
        motore_avanza(e, 7);
        if (motore_pack(e, p_vuoto, NULL) == MOTORE_OK &&
            leggi_da(p_vuoto, 36, buf, 32) == 0 &&
            memcmp(buf, SHA_VUOTO, 32) == 0)
            giusti++;
        else
            printf("ERRORE [PACK] H6: sha256 del payload vuoto diverso da"
                   " sha256(\"\") noto\n");
        motore_chiudi(e);

        motore_t *u = motore_apri();
        motore_avanza(u, 7);
        motore_put(u, "k", 1, "v", 1, 0);
        if (motore_pack(u, p_uno, NULL) == MOTORE_OK &&
            leggi_da(p_uno, 100, buf, 26) == 0 &&
            memcmp(buf, PAYLOAD_UNO, 26) == 0 &&
            leggi_da(p_uno, 36, buf, 32) == 0 &&
            memcmp(buf, SHA_UNO, 32) == 0)
            giusti++;
        else
            printf("ERRORE [PACK] H6: payload o digest del vettore di una"
                   " chiave diversi dai valori attesi (hashlib)\n");
        motore_chiudi(u);

        if (giusti != 2) {
            printf("ERRORE [PACK] H6 ROTTO: %d/2 vettori esatti (soglia"
                   " 2/2)\n", giusti);
            errori++;
        } else {
            printf("     H6: sha256 vero — 2/2 vettori esatti (payload"
                   " vuoto = sha256(\"\"), una chiave = digest hashlib)\n");
        }
    }

    /* ---- H2, H1, H5, H8: il giro completo su un db sporco ---------- */
    {
        motore_t *m = motore_apri();
        motore_avanza(m, 100);
        motore_put(m, "pack/alpha", 10, "A", 1, 0);
        motore_put(m, "pack/beta", 9, "B", 1, 0);
        motore_put(m, "pack/gamma", 10, "C", 1, 10);   /* muore a 110 */
        motore_put(m, "pack/alpha", 10, "A2", 2, 0);   /* spazzatura */
        motore_del(m, "pack/beta", 9);                 /* tombstone */
        for (int i = 0; i < 50; i++)                   /* calore [I14] */
            motore_get(m, "pack/gamma", 10, NULL);

        /* la misura dello spam (decision 1): byte arena prima della
         * compattazione contro byte del payload — dichiarato, non un
         * gate */ 
        motore_metriche_t met;
        motore_metriche(m, &met);
        motore_archivio_t info_a, info_b, info_u;
        size_t scartate = 99;

        if (motore_pack(m, p_a, &info_a) != MOTORE_OK) {
            printf("ERRORE [PACK]: il pack non riesce\n");
            errori++;
            motore_chiudi(m);
            return errori;
        }
        printf("     spam dichiarato: arena %zu byte (di cui %zu"
               " spazzatura) -> payload %zu byte, %zu voci vive\n",
               met.usato, met.spazzatura, info_a.byte_payload, info_a.voci);

        /* H2: due pack di fila -> byte-identici (soglia: 0 byte diversi) */
        if (motore_pack(m, p_b, &info_b) != MOTORE_OK ||
            !file_identici(p_a, p_b) ||
            memcmp(info_a.sha256, info_b.sha256, 32) != 0) {
            printf("ERRORE [PACK] H2 ROTTO: due pack dello stesso db non"
                   " sono byte-identici (soglia 0 byte diversi)\n");
            errori++;
        } else {
            printf("     H2: due pack di fila byte-identici (0 byte"
                   " diversi, stesso sha256)\n");
        }

        /* H1: pack -> unpack (tick richiesto = tick del file) ->
         * riapri -> pack: byte-identico (soglia: 0 byte diversi) */
        if (motore_unpack(p_a, p_new, 100, &scartate, &info_u) != MOTORE_OK) {
            printf("ERRORE [PACK] H1: l'unpack non riesce\n");
            errori++;
        } else {
            motore_t *n = motore_apri_da(p_new, 100, NULL);
            if (!n) {
                printf("ERRORE [PACK] H1: il db spacchettato non si riapre\n");
                errori++;
            } else {
                /* H8: il calore NON viaggia — si legge PRIMA di qualsiasi
                 * get, che toccherebbe la chiave. Soglia: tocchi == 1,
                 * il tocco di NASCE del loader (derivo: «nasce calda di
                 * un tocco»), IDENTICO a una riapertura PDB2 — verificato
                 * sul comportamento esistente: 50 tocchi prima del salva,
                 * 1 dopo la riapertura. La storia (51) non viaggia. */
                uint32_t tocchi = 99, ultimo = 99;
                int presente = motore_calore(n, "pack/gamma", 10,
                                             &tocchi, &ultimo);
                if (!presente || tocchi != 1) {
                    printf("ERRORE [PACK] H8 ROTTO: tocchi=%u dopo la"
                           " riapertura (soglia 1 = il tocco di nascita"
                           " del loader, come da PDB2; la storia di 50"
                           " tocchi non deve viaggiare)\n", tocchi);
                    errori++;
                } else {
                    printf("     H8: il calore non viaggia (50 tocchi"
                           " prima del pack, 1 dopo la riapertura — il"
                           " tocco di nascita del loader, come da PDB2)\n");
                }
                uint32_t vl = 0;
                const uint8_t *v = motore_get(n, "pack/alpha", 10, &vl);
                int alpha_ok = v && vl == 2 && memcmp(v, "A2", 2) == 0;
                v = motore_get(n, "pack/gamma", 10, &vl);
                int gamma_ok = v && vl == 1 && memcmp(v, "C", 1) == 0;
                int beta_ok = motore_get(n, "pack/beta", 9, NULL) == NULL;
                if (!alpha_ok || !gamma_ok || !beta_ok) {
                    printf("ERRORE [PACK] H1: il contenuto non e' tornato"
                           " (alpha=%d gamma=%d beta-assente=%d)\n",
                           alpha_ok, gamma_ok, beta_ok);
                    errori++;
                }
                if (motore_tick_salvato(n) != 100) {
                    printf("ERRORE [PACK] H5: il tick del file non e'"
                           " 100 (e' %u)\n", motore_tick_salvato(n));
                    errori++;
                }
                if (motore_pack(n, p_rt, NULL) != MOTORE_OK ||
                    !file_identici(p_a, p_rt)) {
                    printf("ERRORE [PACK] H1 ROTTO: il roundtrip non e'"
                           " byte-identico (soglia 0 byte diversi)\n");
                    errori++;
                } else {
                    printf("     H1: roundtrip pack->unpack->pack"
                           " byte-identico (0 byte diversi)\n");
                }
                motore_chiudi(n);
            }
        }

        /* H5: il loader legge ENTRAMBI i formati — lo stesso contenuto
         * come PDB2 (salva) e come DDBP (pack), aperto direktamente.
         * Soglia: N/N chiavi uguali, 0 divergenze. */
        if (motore_salva(m, p_db) != MOTORE_OK) {
            printf("ERRORE [PACK] H5: il salva non riesce\n");
            errori++;
        } else {
            motore_t *da_pdb2 = motore_apri_da(p_db, 100, NULL);
            motore_t *da_ddbp = motore_apri_da(p_a, 100, NULL);
            if (!da_pdb2 || !da_ddbp) {
                printf("ERRORE [PACK] H5 ROTTO: il loader non apre entrambi"
                       " i formati (PDB2=%p DDBP=%p)\n",
                       (void *)da_pdb2, (void *)da_ddbp);
                errori++;
            } else {
                const char *chiavi[] = { "pack/alpha", "pack/gamma" };
                int divergenze = 0;
                for (size_t i = 0; i < 2; i++) {
                    uint32_t v1 = 0, v2 = 0;
                    const uint8_t *a = motore_get(da_pdb2, chiavi[i],
                                                  strlen(chiavi[i]), &v1);
                    const uint8_t *b = motore_get(da_ddbp, chiavi[i],
                                                  strlen(chiavi[i]), &v2);
                    if (!a || !b || v1 != v2 || memcmp(a, b, v1) != 0)
                        divergenze++;
                }
                if (divergenze != 0 ||
                    motore_tick_salvato(da_ddbp) != 100) {
                    printf("ERRORE [PACK] H5 ROTTO: %d divergenze fra PDB2"
                           " e DDBP (soglia 0)\n", divergenze);
                    errori++;
                } else {
                    printf("     H5: il loader legge entrambi i formati"
                           " (2/2 chiavi uguali, tick 100 da entrambi)\n");
                }
                motore_chiudi(da_pdb2);
                motore_chiudi(da_ddbp);
            }
        }
        motore_chiudi(m);
    }

    /* ---- H3: unpack rifiuta la destinazione esistente ---------------
     * Soglia: 1 refusal su 1, e il file esistente resta byte-identico
     * (0 byte toccati). */
    {
        FILE *f = fopen(p_ines, "wb");
        if (!f || fwrite("SENTINEL", 1, 8, f) != 8) {
            printf("ERRORE [PACK] H3: non riesco a preparare la"
                   " destinazione\n");
            errori++;
            if (f) fclose(f);
        } else {
            fclose(f);
            size_t sc = 0;
            int r = motore_unpack(p_a, p_ines, 100, &sc, NULL);
            uint8_t buf[8];
            int intatto = leggi_da(p_ines, 0, buf, 8) == 0 &&
                          memcmp(buf, "SENTINEL", 8) == 0;
            if (r != MOTORE_ERR_ESISTE || !intatto) {
                printf("ERRORE [PACK] H3 ROTTO: r=%d (atteso %d), file"
                       " intatto=%d (soglia: refusal + 0 byte toccati)\n",
                       r, MOTORE_ERR_ESISTE, intatto);
                errori++;
            } else {
                printf("     H3: unpack rifiuta la destinazione esistente"
                       " (codice %d) e il file resta intatto\n",
                       MOTORE_ERR_ESISTE);
            }
        }
    }

    /* ---- H4: unpack e loader rifiutano l'archivio manomesso --------
     * Su COPIE fuori dall'albero: (a) byte flippato nel payload,
     * (b) byte flippato nel manifesto. Soglia: 2/2 refusal di unpack,
     * 2/2 NULL del loader, 0 file creati; l'originale funziona ancora. */
    {
        int refusal = 0, loader_null = 0, files_creati = 0;
        FILE *in = fopen(p_a, "rb"), *out = fopen(p_copia, "wb");
        if (in && out) {
            int c;
            while ((c = fgetc(in)) != EOF)
                fputc(c, out);
        }
        if (in) fclose(in);
        if (out) fclose(out);
        in = fopen(p_a, "rb"); out = fopen(p_copia2, "wb");
        if (in && out) {
            int c;
            while ((c = fgetc(in)) != EOF)
                fputc(c, out);
        }
        if (in) fclose(in);
        if (out) fclose(out);

        corrompi_byte(p_copia, 100 + 5);      /* nel payload */
        corrompi_byte(p_copia2, 30);          /* nel manifesto (tick) */

        size_t sc = 0;
        if (motore_unpack(p_copia, p_x, 100, &sc, NULL) == MOTORE_ERR_FORMATO)
            refusal++;
        if (motore_unpack(p_copia2, p_x, 100, &sc, NULL) == MOTORE_ERR_FORMATO)
            refusal++;
        if (!motore_apri_da(p_copia, 100, NULL))
            loader_null++;
        if (!motore_apri_da(p_copia2, 100, NULL))
            loader_null++;
        if (dimensione_file(p_x) >= 0)
            files_creati++;
        /* l'originale intatto deve ancora funzionare */
        int originale_ok = motore_unpack(p_a, p_new2, 100, &sc, NULL)
                           == MOTORE_OK;
        if (refusal != 2 || loader_null != 2 || files_creati != 0 ||
            !originale_ok) {
            printf("ERRORE [PACK] H4 ROTTO: refusal=%d/2 loader_null=%d/2"
                   " file_creati=%d originale_ok=%d (soglia 2/2, 2/2, 0,"
                   " 1)\n", refusal, loader_null, files_creati, originale_ok);
            errori++;
        } else {
            printf("     H4: byte flippato nel payload e nel manifesto"
                   " rifiutati (2/2 unpack, 2/2 loader, 0 file creati);"
                   " l'originale funziona\n");
        }
    }

    /* ---- H5b: il tick viaggia e non torna indietro [PA5] -----------
     * Soglia: unpack a tick 200 su archivio di tick 100 -> tick 200,
     * 1 voce scaduta contata; unpack a tick 50 -> tick 100 (mai
     * indietro). */
    {
        motore_t *m = motore_apri();
        motore_avanza(m, 100);
        motore_put(m, "effimera/1", 10, "x", 1, 5);   /* muore a 105 */
        motore_put(m, "durevole/1", 10, "y", 1, 0);
        if (motore_pack(m, p_tick, NULL) != MOTORE_OK) {
            printf("ERRORE [PACK] H5b: il pack non riesce\n");
            errori++;
        } else {
            size_t sc = 0, sc1 = 0;
            motore_archivio_t info;
            int r1 = motore_unpack(p_tick, p_new3, 200, &sc1, &info);
            motore_t *n3 = r1 == MOTORE_OK ? motore_apri_da(p_new3, 200, NULL)
                                           : NULL;
            int r2 = motore_unpack(p_tick, p_new4, 50, &sc, NULL);
            motore_t *n4 = r2 == MOTORE_OK ? motore_apri_da(p_new4, 50, NULL)
                                           : NULL;
            int ok_avanti = r1 == MOTORE_OK && n3 && sc1 == 1 &&
                            info.tick == 200 &&
                            motore_tick_salvato(n3) == 200 &&
                            motore_get(n3, "effimera/1", 10, NULL) == NULL &&
                            motore_get(n3, "durevole/1", 10, NULL) != NULL;
            int ok_indietro = r2 == MOTORE_OK && n4 &&
                              motore_tick_salvato(n4) == 100;
            if (!ok_avanti || !ok_indietro) {
                printf("ERRORE [PACK] H5b ROTTO: avanti=%d indietro=%d"
                       " (soglia: tick 200 con 1 scartata; tick 100 mai"
                       " indietro)\n", ok_avanti, ok_indietro);
                errori++;
            } else {
                printf("     H5b: il tick viaggia e non torna indietro"
                       " (200 con 1 scaduta contata; richiesto 50 -> 100)\n");
            }
            if (n3) motore_chiudi(n3);
            if (n4) motore_chiudi(n4);
        }
        motore_chiudi(m);
    }

    /* pulizia: i file del gate non restano in giro */
    {
        const char *nomi[] = { "vuoto.ddbp", "uno.ddbp", "a.ddbp", "b.ddbp",
            "roundtrip.ddbp", "snapshot.db", "nuovo.db", "nuovo2.db",
            "copia_payload.ddbp", "copia_manifesto.ddbp", "esistente.db",
            "tick.ddbp", "nuovo3.db", "nuovo4.db", "mai_nato.db" };
        char p[700];
        for (size_t i = 0; i < sizeof nomi / sizeof nomi[0]; i++) {
            via_temp(p, sizeof p, dir, nomi[i]);
            remove(p);
        }
        rimuovi_dir(dir);
    }

    if (!errori)
        printf("autotest [PACK]: archivio deterministico, catena di"
               " integrita' che morde, refusal dichiarati — H1-H8 OK\n");
    return errori;
}

static int autotest(void)
{
    static char kbuf[32], vbuf[32];
    int errori = 0;

    motore_t *db = motore_apri();
    if (!db)
        return 1;
    for (uint32_t i = 0; i < NK; i++) {
        snprintf(kbuf, sizeof kbuf, "k%06u", i);
        snprintf(vbuf, sizeof vbuf, "val%06u", i);
        motore_put(db, kbuf, strlen(kbuf), vbuf, strlen(vbuf), 0);
    }

    /* A */
    for (uint32_t i = 0; i < NK; i++) {
        snprintf(kbuf, sizeof kbuf, "k%06u", i);
        snprintf(vbuf, sizeof vbuf, "val%06u", i);
        uint32_t dl;
        const uint8_t *g = motore_get(db, kbuf, strlen(kbuf), &dl);
        if (!g || dl != strlen(vbuf) ||
            memcmp(g, vbuf, strlen(vbuf)) != 0) {
            printf("autotest FALLITO [A]: %s sbagliata\n", kbuf);
            errori++;
            break;
        }
    }
    if (!errori)
        printf("autotest [A]: 3000 esatte col valore giusto: OK\n");
    if (errori)
        { motore_chiudi(db); return errori; }

    /* B: le STESSE query prima e dopo il reload */
    static struct { uint32_t id; char q[16]; } casi[N_CASI];
    static double conf_prima[N_CASI][KCH];
    static size_t n_prima[N_CASI];
    for (int t = 0; t < N_CASI; t++) {
        casi[t].id = prng() % NK;
        snprintf(kbuf, sizeof kbuf, "k%06u", casi[t].id);
        genera_sostituzione(casi[t].q, sizeof casi[t].q, kbuf, 1);
    }
    uint32_t ripresi_prima = 0;
    for (int t = 0; t < N_CASI; t++) {
        motore_risposta_t ris[KCH];
        size_t n = motore_chiedi(db, casi[t].q, strlen(casi[t].q), KCH, ris,
                                 NULL);
        n_prima[t] = n;
        for (size_t r = 0; r < n; r++)
            conf_prima[t][r] = ris[r].confidenza;
        snprintf(kbuf, sizeof kbuf, "k%06u", casi[t].id);
        for (size_t r = 0; r < n; r++)
            if (ris[r].chiave_len == 7 && memcmp(ris[r].chiave, kbuf, 7) == 0)
                { ripresi_prima++; break; }
    }

    if (motore_salva(db, "prova_m.db") != MOTORE_OK) {
        printf("autotest FALLITO: salva\n");
        motore_chiudi(db);
        return 1;
    }
    motore_t *car = motore_apri_da("prova_m.db", 0, NULL);
    if (!car) {
        printf("autotest FALLITO: apri_da\n");
        motore_chiudi(db);
        return 1;
    }
    size_t dich = 0;
    size_t vive_car = motore_audit(car, &dich);
    uint32_t ripresi_dopo = 0;
    for (int t = 0; t < N_CASI; t++) {
        motore_risposta_t ris[KCH];
        size_t n = motore_chiedi(car, casi[t].q, strlen(casi[t].q), KCH, ris,
                                 NULL);
        int pari = (n == n_prima[t]);
        for (size_t r = 0; pari && r < n; r++)
            if (fabs(conf_prima[t][r] - ris[r].confidenza) > 1e-9)
                pari = 0;
        if (!pari) {
            printf("autotest FALLITO [B]: il reload propone un'altra "
                   "memoria su \"%s\"\n", casi[t].q);
            errori++;
            break;
        }
        snprintf(kbuf, sizeof kbuf, "k%06u", casi[t].id);
        for (size_t r = 0; r < n; r++)
            if (ris[r].chiave_len == 7 && memcmp(ris[r].chiave, kbuf, 7) == 0)
                { ripresi_dopo++; break; }
    }
    if (ripresi_prima != ripresi_dopo || vive_car != NK || dich != NK) {
        printf("autotest FALLITO [B]: ripresi %u/%u, audit del ricaricato "
               "%zu (dichiarate %zu)\n",
               ripresi_dopo, ripresi_prima, vive_car, dich);
        errori++;
    }
    /* la soglia: un gate senza soglia lascia passare perfino lo zero
     * (nel primo run questo gate era verde con 0/500: la stessa
     * lezione del decimo, di nuovo) */
    if (ripresi_prima < 300) {
        printf("autotest FALLITO [B]: %u/%d refusi ripresi sotto la "
               "soglia (300): il layer semantico non sta pescando\n",
               ripresi_prima, N_CASI);
        errori++;
    }
    if (!errori)
        printf("autotest [B]: %u/%d refusi ripresi PRIMA e DOPO, "
               "confidenze identiche multiset: il disco ridia' la stessa "
               "memoria: OK\n", ripresi_prima, N_CASI);

    /* C: il bloom non mente in negativo */
    for (uint32_t i = 0; i < NK; i++) {
        snprintf(kbuf, sizeof kbuf, "k%06u", i);
        if (!motore_presente(car, kbuf, strlen(kbuf))) {
            printf("autotest FALLITO [C]: falso negativo bloom su %s\n",
                   kbuf);
            errori++;
            break;
        }
    }
    if (!errori)
        printf("autotest [C]: bloom, zero falsi negativi su 3000 vive: OK\n");
    motore_chiudi(car);
    if (errori)
        { motore_chiudi(db); return errori; }

    /* D: la cancellata non risponde mai */
    motore_del(db, "k000010", 7);
    if (motore_get(db, "k000010", 7, NULL) != NULL) {
        printf("autotest FALLITO [D]: risorta al get\n");
        errori++;
    } else {
        motore_risposta_t ris[KCH];
        size_t n = motore_chiedi(db, "h000010", 7, KCH, ris, NULL);
        int risorta = 0;
        for (size_t r = 0; r < n; r++)
            if (ris[r].chiave_len == 7 &&
                memcmp(ris[r].chiave, "k000010", 7) == 0)
                risorta = 1;
        if (risorta) {
            printf("autotest FALLITO [D]: proposta dalla via semantica\n");
            errori++;
        } else {
            printf("autotest [D]: cancellata: get muto, semantica muta, "
                   "e la porta bloom dice ancora \"%s\" (un forse, non una "
                   "verita': il filtro non cancella, la compattazione "
                   "riassetta): OK\n",
                   motore_presente(db, "k000010", 7) ? "forse" : "no");
        }
    }
    motore_chiudi(db);
    if (errori)
        return errori;

    /* E: l'anello deterministico */
    {
        motore_t *st = motore_apri();
        if (!st)
            return 1;
        motore_put(st, "breve", 5, "vb", 2, 5);
        motore_put(st, "media", 5, "vm", 2, 10);
        motore_put(st, "eterna", 6, "ve", 2, 0);
        motore_avanza(st, 4);
        if (motore_get(st, "breve", 5, NULL) == NULL) {
            printf("autotest FALLITO [E]: breve morta al tick 4 "
                   "(scade a 5)\n");
            errori++;
        }
        motore_avanza(st, 5);                      /* il tick della morte */
        if (motore_get(st, "breve", 5, NULL) != NULL) {
            printf("autotest FALLITO [E]: breve viva alla scadenza\n");
            errori++;
        }
        if (motore_get(st, "media", 5, NULL) == NULL) {
            printf("autotest FALLITO [E]: media morta in anticipo\n");
            errori++;
        }
        motore_avanza(st, 10);
        if (motore_get(st, "media", 5, NULL) != NULL) {
            printf("autotest FALLITO [E]: media viva oltre la scadenza\n");
            errori++;
        }
        if (motore_get(st, "eterna", 6, NULL) == NULL) {
            printf("autotest FALLITO [E]: l'eterna trascinata nella "
                   "tempesta\n");
            errori++;
        }
        enum { NT = 4000 };
        char kb[24];
        for (uint32_t i = 0; i < NT; i++) {
            int kl = snprintf(kb, sizeof kb, "x%05u", i);
            motore_put(st, kb, (size_t)kl, "v", 1, 30);
        }
        motore_avanza(st, 40);
        size_t dich_e = 0;
        size_t vive_e = motore_audit(st, &dich_e);
        if (vive_e != 1 || dich_e != 1) {
            printf("autotest FALLITO [E]: tempesta, restano %zu vite "
                   "(dichiarate %zu)\n", vive_e, dich_e);
            errori++;
        }

        /* il ttl viaggia nel formato: l'anello risorge dal disco */
        motore_put(st, "con-ttl", 7, "vv", 2, 40);   /* nato=40, scade a 80 */
        if (motore_salva(st, "prova_m.db") != MOTORE_OK) {
            printf("autotest FALLITO [E]: salva con ttl\n");
            errori++;
        }
        motore_t *bi = motore_apri_da("prova_m.db", 40, NULL);
        if (!bi) {
            printf("autotest FALLITO [E]: apri_da con ttl\n");
            errori++;
        } else {
            size_t dich2 = 0;
            size_t cariche = motore_audit(bi, &dich2);
            motore_avanza(bi, 80);                   /* il fuoco del ricaricato */
            size_t vive2 = motore_audit(bi, NULL);
            if (cariche != 2 || dich2 != 2 || vive2 != 1) {
                printf("autotest FALLITO [E]: l'anello del ricaricato: "
                       "caricate %zu (dich %zu), dopo il fuoco %zu\n",
                       cariche, dich2, vive2);
                errori++;
            } else {
                printf("autotest [E]: breve/media/eterna ai tick giusti, "
                       "tempesta di 4000 senza un get, il ttl risorge dal "
                       "disco e brucia al suo tick: OK\n");
            }
            motore_chiudi(bi);
        }
        motore_chiudi(st);
    }
    if (errori)
        return errori;

    /* F+G: le regole del disco */
    {
        motore_t *p = motore_apri();
        if (!p)
            return 1;
        enum { M = 2000 };
        char pk[16], pv[16];
        for (int i = 0; i < M; i++) {
            snprintf(pk, sizeof pk, "p%04d", i);
            snprintf(pv, sizeof pv, "vp%04d", i);
            motore_put(p, pk, strlen(pk), pv, strlen(pv), 0);
        }
        for (int i = 0; i < M; i += 4) {
            snprintf(pk, sizeof pk, "p%04d", i);
            motore_del(p, pk, strlen(pk));
        }
        if (motore_salva(p, "prova_m.db") != MOTORE_OK) {
            printf("autotest FALLITO [F]: salva\n");
            motore_chiudi(p);
            return 1;
        }
        corrompi_byte("prova_m.db", dimensione_file("prova_m.db") - 10);

        motore_t *c = motore_apri_da("prova_m.db", 0, NULL);
        if (!c) {
            printf("autotest FALLITO [F]: apri_da del corrotto\n");
            errori++;
        } else {
            size_t vive_f = motore_audit(c, NULL);
            int solo_ultima = vive_f == (size_t)(M - M / 4 - 1) &&
                              motore_get(c, "p1999", 5, NULL) == NULL;
            for (int i = 1; i < M - 1 && solo_ultima; i += 2) {
                snprintf(pk, sizeof pk, "p%04d", i);
                snprintf(pv, sizeof pv, "vp%04d", i);
                uint32_t dl;
                const uint8_t *g = motore_get(c, pk, strlen(pk), &dl);
                if (!g || dl != strlen(pv) || memcmp(g, pv, dl) != 0)
                    solo_ultima = 0;
            }
            if (!solo_ultima) {
                printf("autotest FALLITO [F]: corruzione: %zu vive "
                       "(attese %d, persa SOLO p1999)\n",
                       vive_f, M - M / 4 - 1);
                errori++;
            } else {
                printf("autotest [F]: 1 byte corrotto in coda: persa SOLO "
                       "p1999, %zu vive col valore giusto: OK\n", vive_f);
            }
            motore_chiudi(c);
        }

        motore_salva(p, "prova_m.db");
        tronca_file("prova_m.db", 2000);
        motore_t *tt = motore_apri_da("prova_m.db", 0, NULL);
        if (!tt) {
            printf("autotest FALLITO [G]: troncamento non gestito\n");
            errori++;
        } else {
            size_t vive_g = motore_audit(tt, NULL);
            if (vive_g < (size_t)(M - M / 4 - 60) ||
                vive_g >= (size_t)(M - M / 4)) {
                printf("autotest FALLITO [G]: troncamento: %zu vive\n",
                       vive_g);
                errori++;
            } else {
                printf("autotest [G]: coda di 2000 byte persa: %zu vive, "
                       "prefisso intatto: OK\n", vive_g);
            }
            motore_chiudi(tt);
        }
        motore_chiudi(p);
    }

    /* H: [I12] lo snapshot e' tutto o nulla */
    {
        motore_t *a = motore_apri();
        if (!a)
            return 1;
        motore_put(a, "chiave-a", 8, "vecchio", 7, 0);
        if (motore_salva(a, "prova_atomica.db") != MOTORE_OK) {
            printf("autotest FALLITO [H]: il primo salva\n");
            errori++;
        }
#ifndef _WIN32
        long dim_vecchio = dimensione_file("prova_atomica.db");
#else
        /* [I12] ha due meta': la sostituzione atomica (che gira qui
         * anche su Windows) e il lettore POSIX aperto sul vecchio nome
         * (che su Windows non esiste, il rename non rimappa l'inode).
         * La seconda meta' si salta in QUESTO punto, e lo dichiara: la
         * copertura che manca non deve sparire in silenzio. */
        salto_dichiara("I12",
                       "il lettore aperto durante la sostituzione e' un"
                       " rename POSIX: su Windows la geometria e' l'altra");
#endif
        motore_put(a, "chiave-a", 8, "nuovo", 6, 0);
        motore_put(a, "chiave-b", 8, "bb", 2, 0);

#ifndef _WIN32
        /* il lettore aperto sul vecchio inode: il rename POSIX rimappa
         * il nome e non lo tocca — il vecchio file resta COMPLETO sotto
         * i suoi occhi mentre il nuovo ne piglia il posto. Su Windows la
         * geometria e' l'altra e sta dichiarata in [I12] */
        FILE *lett = fopen("prova_atomica.db", "rb");
#endif
        if (motore_salva(a, "prova_atomica.db") != MOTORE_OK) {
            printf("autotest FALLITO [H]: la sostituzione con una mossa\n");
            errori++;
        }
#ifndef _WIN32
        if (lett) {
            fseek(lett, 0, SEEK_END);
            long vista = ftell(lett);
            if (vista != dim_vecchio) {
                printf("autotest FALLITO [H]: il lettore ha visto il"
                       " file cambiargli sotto i piedi: %ld su %ld\n",
                       vista, dim_vecchio);
                errori++;
            }
            fclose(lett);
        }
#endif
        motore_chiudi(a);

        size_t sc_h = 1;
        motore_t *v = motore_apri_da("prova_atomica.db", 0, &sc_h);
        if (v) {
            uint32_t dl = 0;
            const uint8_t *val = motore_get(v, "chiave-a", 8, &dl);
            if (sc_h != 0 || !val || dl != 6 ||
                    memcmp(val, "nuovo", 6) != 0 ||
                    motore_get(v, "chiave-b", 8, NULL) == NULL) {
                printf("autotest FALLITO [H]: il sostituito non e' il"
                       " nuovo INTERO (scartate %zu)\n", sc_h);
                errori++;
            } else if (!errori) {
                printf("autotest [H]: la sostituzione e' una mossa sola:"
                       " il bersaglio cambia nome in toto: OK\n");
            }
            motore_chiudi(v);
        } else {
            printf("autotest FALLITO [H]: il sostituito non ricarica\n");
            errori++;
        }

        /* il fallimento: sostituire una DIRECTORY non si puo' — e il
         * contratto dice che il bersaglio resta com'era e la tmp muore */
        crea_dir("unadir.db");
        motore_t *a2 = motore_apri();
        if (a2) {
            motore_put(a2, "x", 1, "y", 1, 0);
            int r_salva = motore_salva(a2, "unadir.db");
            int tmp_viva = (fopen("unadir.db.tmp", "rb") != NULL);
            if (r_salva != MOTORE_ERR_IO || tmp_viva) {
                printf("autotest FALLITO [H]: salva impossibile -> %d,"
                       " tmp orfana %d (attesi -4 e 0)\n",
                       r_salva, tmp_viva);
                errori++;
            } else if (!errori) {
                printf("autotest [H]: il fallimento e' pulito: errore"
                       " dichiarato, tmp morta, nessuna meta' salva: OK\n");
            }
            motore_chiudi(a2);
        }
        /* gate implicito: se il salva avesse toccato il bersaglio, la
         * directory non sarebbe piu' una directory e _rmdir fallirebbe */
        rimuovi_dir("unadir.db");
        remove("prova_atomica.db");
        remove("prova_atomica.db.tmp");
    }

    /* I: nessun lettore mente sulla scaduta [I8]. La morte resta pigra
     * e UNA [I3] (la spara la ruota, al tick): ma quando il confine e'
     * passato, get e intervallo devono darle lo stesso verdetto. */
    {
        motore_t *v = motore_apri();
        if (!v) {
            printf("autotest FALLITO [I]: apri\n");
            errori++;
        } else {
            motore_put(v, "viva/alpha", 10, "1", 1, 100);
            motore_put(v, "viva/beta",   9, "2", 1, 5);    /* muore al 5 */
            motore_put(v, "viva/gamma", 10, "3", 1, 0);    /* eterna     */
            motore_avanza(v, 4);                           /* tutte vive */
            motore_risposta_t ris[8];
            size_t tot = 0;
            motore_intervallo(v, "viva/", 5, "viva0", 6, 8, ris, &tot, NULL);
            if (tot != 3) {
                printf("autotest FALLITO [I]: prima del termine"
                       " l'intervallo conta %zu vive (attese 3)\n", tot);
                errori++;
            }
            motore_avanza(v, 5);                           /* beta muore */
            motore_intervallo(v, "viva/", 5, "viva0", 6, 8, ris, &tot, NULL);
            uint32_t dl = 0;
            if (!errori && tot == 2 &&
                motore_get(v, "viva/beta", 9, &dl) == NULL) {
                printf("autotest [I]: dopo il termine intervallo e get"
                       " dicono entrambe morta: OK\n");
            } else {
                printf("autotest FALLITO [I]: dopo il termine totale=%zu"
                       " (atteso 2) o get che la da viva: %d\n",
                       tot, errori);
                errori++;
            }
            motore_chiudi(v);
        }
    }

    /* J: i fantasmi non bloccano la tabella [I7]. Il post mortem del
     * 21-11: le morti pigre tengono lo slot, la crescita contava solo
     * n_entry+n_tomb e una raffica di ttl=1 riempiva la tabella di
     * fantasmi col load-factor cieco — trova_slot girava per sempre.
     * Ora n_fantasma conta: la raffica passa e l'audit resta coerente. */
    {
        motore_t *v = motore_apri();
        if (!v) {
            printf("autotest FALLITO [J]: apri\n");
            errori++;
        } else {
            int ok = 1;
            for (uint32_t i = 0; i < 3000 && ok; i++) {
                static char kf[24], vf[8];
                snprintf(kf, sizeof kf, "fantasma/%05u", i);
                snprintf(vf, sizeof vf, "v%03u", i);
                if (motore_put(v, kf, strlen(kf), vf, strlen(vf), 1) != MOTORE_OK)
                    ok = 0;
            }
            motore_avanza(v, 2);          /* tutte scadute: solo fantasmi */
            for (uint32_t i = 0; i < 2000 && ok; i++) {
                static char kn[24];
                snprintf(kn, sizeof kn, "fresco/%05u", i);
                if (motore_put(v, kn, strlen(kn), "nuovo", 4, 0) != MOTORE_OK)
                    ok = 0;
            }
            size_t dic = 0, con = motore_audit(v, &dic);
            if (ok && con == 2000 && dic == 2000) {
                printf("autotest [J]: 3000 fantasmi, 2000 fresche"
                       " senza impantanarsi, audit 2000/2000: OK\n");
            } else {
                printf("autotest FALLITO [J]: ok=%d audit %zu/%zu"
                       " (2000 attesi)\n", ok, con, dic);
                errori++;
            }
            motore_chiudi(v);
        }
    }

#ifdef MOTORE_COLLAUDO
    /* K: il protocollo del danno. Inietta derivati stantii (come un
     * compatta cascato dopo lo swap) su un motore VERO e pretende che
     * ogni porta si ripari da sola dall'arena integra [I1] prima di
     * rispondere — e che l'audit torni esatto. */
    {
        motore_t *v = motore_apri();
        if (!v) {
            printf("autotest FALLITO [K]: apri\n");
            errori++;
        } else {
            motore_put(v, "danno/a", 7, "1", 1, 0);
            motore_put(v, "danno/b", 7, "2", 1, 10);
            motore_collaudo_guasto(v);   /* derivati stantii, arena OK */
            /* put/get/intervallo guariscono per strada */
            int ok = 1;
            uint32_t dl = 0;
            const uint8_t *g = motore_get(v, "danno/b", 7, &dl);
            if (!g || dl != 1 || memcmp(g, "2", 1) != 0)
                ok = 0;
            if (motore_put(v, "danno/c", 7, "3", 1, 0) != MOTORE_OK)
                ok = 0;
            motore_risposta_t ris[8];
            size_t tot = 0;
            motore_intervallo(v, "danno/", 6, "danno0", 7, 8, ris, &tot, NULL);
            size_t dic = 0, con = motore_audit(v, &dic);
            if (!ok || tot != 3 || con != 3 || dic != 3) {
                printf("autotest FALLITO [K]: get=%d put tot=%zu (3)"
                       " audit %zu/%zu\n", !!g, tot, con, dic);
                errori++;
            } else {
                printf("autotest [K]: guasto iniettato, tre porte"
                       " guarite dall'arena, audit 3/3: OK\n");
            }
            motore_chiudi(v);
        }
    }

    /* K2: il guasto non entra nel FILE. `motore_salva` scrive header + arena
     * e nient'altro: i derivati (banchi, bloom, firme, recinto) sono una
     * ricetta, non un dato, e il loader li ricostruisce dall'arena senza
     * fidarsi dell'header (che conta le voci, e viene ricontato). Quindi un
     * motore con i derivati STANTII — il guasto iniettato qui — deve salvare
     * un file che si riapre con le stesse chiavi e un audit coerente: se il
     * guasto finisse su disco, il danno sarebbe durevole per un difetto di
     * RAM. Accusa respinta il 18-12, ma senza questa riga era un'opinione. */
    {
        motore_t *v = motore_apri();
        if (!v) {
            printf("autotest FALLITO [K2]: apri\n");
            errori++;
        } else {
            int ok = 1;
            for (int i = 0; i < 5; i++) {
                char k[32];
                snprintf(k, sizeof k, "guasto/%d", i);
                if (motore_put(v, k, strlen(k), "valore", 6, 0) != MOTORE_OK)
                    ok = 0;
            }
            motore_collaudo_guasto(v);       /* derivati stantii, arena OK */
            if (ok && motore_salva(v, "guasto_salva.db") != MOTORE_OK)
                ok = 0;
            motore_chiudi(v);
            size_t scartate = 0;
            motore_t *r = ok ? motore_apri_da("guasto_salva.db", 1,
                                               &scartate) : NULL;
            size_t dice = 0, con = 0;
            uint32_t dl = 0;
            ok = ok && r && motore_get(r, "guasto/3", 8, &dl) &&
                 dl == 6;
            if (r) {
                con = motore_audit(r, &dice);
                motore_chiudi(r);
            }
            remove("guasto_salva.db");
            if (!ok || con != 5 || dice != 5) {
                printf("autotest FALLITO [K2]: salva sotto guasto — riaperto"
                       " %d, audit %zu/%zu (attesi 5/5)\n", ok, con, dice);
                errori++;
            } else {
                printf("autotest [K2]: guasto iniettato, il file salvato si"
                       " riapre con le sue cinque chiavi e l'audit torna"
                       " 5/5 — il guasto vive in RAM, non su disco: OK\n");
            }
        }
    }
#endif

    /* L: la scadenza di UNA chiave, il contratto del futuro "tutto_di":
     * tick assoluto di morte per la viva (nata a 5 col ttl 10 -> 15),
     * 0 per l'eterna (il server parte a tick 1: lo 0 non si raggiunge),
     * MANCA per l'assente e per la gia' scaduta — e tick_morte si deve
     * poter lasciare intatto su errore. Soglie esatte, niente medie. */
    {
        motore_t *v = motore_apri();
        if (!v) {
            printf("autotest FALLITO [L]: apri\n");
            errori++;
        } else {
            motore_avanza(v, 5);                     /* il tick di nascita */
            motore_put(v, "scadenza/viva", 12, "1", 1, 10);   /* muore al 15 */
            motore_put(v, "scadenza/eterna", 14, "2", 1, 0);  /* per sempre  */
            uint32_t tv = 0;
            int rv = motore_scadenza(v, "scadenza/viva", 12, &tv);
            if (rv != MOTORE_OK || tv != 15) {
                printf("autotest FALLITO [L]: nata a 5 col ttl 10, "
                       "scadenza %u (attesa 15), errore %d\n", tv, rv);
                errori++;
            }
            uint32_t te = 0;
            int re = motore_scadenza(v, "scadenza/eterna", 14, &te);
            if (re != MOTORE_OK || te != 0) {
                printf("autotest FALLATO [L]: ttl 0, scadenza %u "
                       "(attesa 0 = per sempre), errore %d\n", te, re);
                errori++;
            }
            uint32_t ta = 0x5A5A5A5A;
            if (motore_scadenza(v, "scadenza/assente", 16, &ta)
                    != MOTORE_ERR_MANCA || ta != 0x5A5A5A5A) {
                printf("autotest FALLATO [L]: l'assente non dice MANCA "
                       "o tocca tick_morte (%u)\n", ta);
                errori++;
            }
            motore_put(v, "scadenza/breve", 13, "3", 1, 3);  /* muore all'8 */
            motore_avanza(v, 9);                      /* oltre la morte    */
            uint32_t tb = 0x5A5A5A5A;
            if (motore_scadenza(v, "scadenza/breve", 13, &tb)
                    != MOTORE_ERR_MANCA || tb != 0x5A5A5A5A) {
                printf("autotest FALLATO [L]: la gia' scaduta non dice "
                       "MANCA o tocca tick_morte (%u)\n", tb);
                errori++;
            }
            /* le altre non sono state trascinate dalla morte altrui:
             * la viva resta al 15 anche dopo il tick 9 */
            uint32_t tv2 = 0;
            int rv2 = motore_scadenza(v, "scadenza/viva", 12, &tv2);
            if (rv2 != MOTORE_OK || tv2 != 15) {
                printf("autotest FALLATO [L]: la viva spostata al tick 9: "
                       "scadenza %u (attesa 15), errore %d\n", tv2, rv2);
                errori++;
            }
            if (!errori) {
                printf("autotest [L]: viva 15, eterna 0, assente e"
                       " scaduta MANCA (tick_morte intatto): OK\n");
            }
            motore_chiudi(v);
        }
    }

    /* M: [I13] il tempo va a disco con i dati. Uno snapshot porta il
     * tick con cui e' stato scritto: riaprendo a un tick piu' basso il
     * motore non torna indietro (le voci nate sopra sembrerebbero nate
     * nel futuro e la sottrazione andrebbe in wrap: morirebbero al
     * caricamento), e il TTL scade AL SUO tick assoluto anche dopo il
     * riavvio. Un PDB1 — il formato di prima — si legge ancora, e li'
     * si vede il prezzo che il v2 paga per esistere. */
    {
        motore_t *a = motore_apri();
        if (!a) {
            printf("autotest FALLITO [M]: apri\n");
            errori++;
        } else {
            motore_avanza(a, 500);
            motore_put(a, "tempo/ttl", 9, "vivo", 4, 100);   /* muore a 600 */
            motore_put(a, "tempo/eterna", 12, "sempre", 6, 0);
            if (motore_salva(a, "prova_tempo.db") != MOTORE_OK) {
                printf("autotest FALLITO [M]: salva\n");
                errori++;
            }
            motore_chiudi(a);

            size_t scartate = 0;
            motore_t *r = motore_apri_da("prova_tempo.db", 1, &scartate);
            if (!r) {
                printf("autotest FALLITO [M]: apri_da\n");
                errori++;
            } else {
                if (motore_adesso(r) != 500 || motore_tick_salvato(r) != 500) {
                    printf("autotest FALLITO [M]: riaperto a tick 1 il motore "
                           "dice %u (atteso 500), il file dichiarava %u\n",
                           motore_adesso(r), motore_tick_salvato(r));
                    errori++;
                }
                if (scartate != 0) {
                    printf("autotest FALLITO [M]: il riaperto ha scartato "
                           "%zu voci\n", scartate);
                    errori++;
                }
                uint32_t dl = 0;
                if (!motore_get(r, "tempo/ttl", 9, &dl)) {
                    printf("autotest FALLITO [M]: la viva non e' sopravvissuta "
                           "al riavvio\n");
                    errori++;
                }
                motore_avanza(r, 599);
                if (!motore_get(r, "tempo/ttl", 9, &dl)) {
                    printf("autotest FALLITO [M]: morta prima del suo tick\n");
                    errori++;
                }
                motore_avanza(r, 600);
                if (motore_get(r, "tempo/ttl", 9, &dl)) {
                    printf("autotest FALLITO [M]: ancora viva al tick di morte\n");
                    errori++;
                }
                motore_chiudi(r);
            }

            /* il formato di prima: stessa arena, header senza tick */
            if (ripiega_a_v1("prova_tempo.db", "prova_tempo_v1.db") != 0) {
                printf("autotest FALLITO [M]: non riesco a riscrivere in v1\n");
                errori++;
            } else {
                size_t sc1 = 0;
                motore_t *v = motore_apri_da("prova_tempo_v1.db", 1, &sc1);
                if (!v) {
                    printf("autotest FALLITO [M]: il PDB1 non si apre piu'\n");
                    errori++;
                } else {
                    if (motore_tick_salvato(v) != 0) {
                        printf("autotest FALLITO [M]: un PDB1 dichiara tick %u\n",
                               motore_tick_salvato(v));
                        errori++;
                    }
                    if (motore_adesso(v) != 1) {
                        printf("autotest FALLITO [M]: il PDB1 non parte dal tick "
                               "chiesto (%u)\n", motore_adesso(v));
                        errori++;
                    }
                    if (sc1 < 1) {
                        printf("autotest FALLITO [M]: il PDB1 ha scartato %zu "
                               "voci, attese almeno 1 (nate sopra il tick di "
                               "riapertura)\n", sc1);
                        errori++;
                    }
                    if (!errori)
                        printf("autotest [M]: riaperto a 500 (chiesto 1), TTL "
                               "morto al 600, PDB1 letto ancora con %zu scarti "
                               "dichiarati: OK\n", sc1);
                    motore_chiudi(v);
                }
            }
            remove("prova_tempo.db");
            remove("prova_tempo.db.tmp");
            remove("prova_tempo_v1.db");
        }
    }

    /* N: [I14] il muro e' una politica. Tetto piccolo (il minimo), il
     * registro durevole pieno di immortali, cinque effimere di cui UNA
     * calda (letta cinquanta volte). Si spinge finche' non si arriva al
     * muro: le effimere fredde si sacrificano, la calda per ultima, le
     * immortali mai — e quando non resta niente da sacrificare il muro
     * torna a dire MOTORE_ERR_PIENO, dichiarato.
     *
     * Le effimere sono CINQUE, sotto il campione di sedici: qui la
     * scelta e' esatta, non approssimata, quindi l'asserzione «una
     * fredda non sopravvive alla calda» puo' essere categorica. In
     * un'arena piena la politica campiona, e lo dichiara [I14]. */
    {
        motore_t *e = motore_apri();
        if (!e) {
            printf("autotest FALLITO [N]: apri\n");
            errori++;
        } else {
            if (motore_tetto(e, (size_t)1 << 16) != MOTORE_OK) {
                printf("autotest FALLITO [N]: il tetto minimo e' rifiutato\n");
                errori++;
            }
            char k[40], v[80];
            motore_put(e, "fame/immortale", 14, "sempre", 6, 0);
            for (unsigned i = 0; i < 5; i++) {
                snprintf(k, sizeof k, "fame/eff-%u", i);
                snprintf(v, sizeof v, "vive poco %u", i);
                motore_put(e, k, strlen(k), v, strlen(v), 4000);
            }
            for (int i = 0; i < 50; i++) {          /* la calda: 50 tocchi */
                uint32_t dl = 0;
                motore_get(e, "fame/eff-0", 10, &dl);
            }
            uint32_t t_hot = 0, u_hot = 0;
            if (!motore_calore(e, "fame/eff-0", 10, &t_hot, &u_hot)
                    || t_hot < 51) {
                printf("autotest FALLITO [N]: il calore della calda e' %u "
                       "(attesi >= 51: 1 put + 50 get)\n", t_hot);
                errori++;
            }

            /* il riempimento: immortali finche' il muro non dice basta */
            int finito_con_pieno = 0;
            for (unsigned i = 1; i <= 4000 && !finito_con_pieno; i++) {
                snprintf(k, sizeof k, "fame/peso-%04u", i);
                memset(v, 'x', sizeof v);
                if (motore_put(e, k, strlen(k), v, sizeof v, 0) != MOTORE_OK) {
                    finito_con_pieno = 1;
                    break;
                }
                /* la politica, guardata ad ogni spinta: una fredda non
                 * puo' sopravvivere alla calda — se una fredda e' ancora
                 * viva, la calda deve esserlo */
                uint32_t dl = 0;
                int calda_viva = motore_get(e, "fame/eff-0", 10, &dl) != NULL;
                if (!calda_viva) {
                    for (unsigned j = 1; j < 5; j++) {
                        snprintf(k, sizeof k, "fame/eff-%u", j);
                        if (motore_get(e, k, strlen(k), &dl)) {
                            printf("autotest FALLITO [N]: la fredda %s e' "
                                   "viva mentre la calda e' stata "
                                   "sacrificata\n", k);
                            errori++;
                            break;
                        }
                    }
                }
            }

            uint32_t dl2 = 0;
            int immortale_viva = motore_get(e, "fame/immortale", 14, &dl2) != NULL;
            int calda_viva = motore_get(e, "fame/eff-0", 10, &dl2) != NULL;
            uint64_t evitte = motore_evitte(e);

            if (!immortale_viva) {
                printf("autotest FALLITO [N]: la put ha sacrificato "
                       "un'immortale\n");
                errori++;
            }
            if (calda_viva) {
                printf("autotest FALLITO [N]: la calda e' sopravvissuta a "
                       "tutte le fredde e al muro\n");
                errori++;
            }
            if (evitte < 5) {
                printf("autotest FALLITO [N]: sacrificate %llu effimere, "
                       "attese almeno 5\n", (unsigned long long)evitte);
                errori++;
            }
            if (!finito_con_pieno) {
                printf("autotest FALLITO [N]: il muro non ha mai detto "
                       "PIENO su un tetto da 64 KB\n");
                errori++;
            }
            if (!errori)
                printf("autotest [N]: muro=politica, %llu effimere "
                       "sacrificate (la calda per ultima), immortale viva, "
                       "e senza candidate il muro torna PIENO: OK\n",
                       (unsigned long long)evitte);
            motore_chiudi(e);
        }
    }

    /* O: [I15] la promozione — il testimone passa al registro durevole.
     *
     * Quattro voci in un tetto minimo, tutte effimere tranne una:
     *  - `calda`    sei tocchi, l'ultimo ADESSO           -> promossa;
     *  - `vecchia`  sei tocchi, l'ultimo 2999 tick fa     -> NON promossa
     *               (servita, ma fuori finestra: l'assenza vale freddo);
     *  - `fredda`   un tocco solo                          -> NON promossa;
     *  - `immortale` ttl 0, gia' durevole                  -> non conta.
     * Poi: idempotenza, la promossa che sopravvive all'evizione [I14], e
     * il giro su disco (`salva` + `apri_da`) che la ritrova con ttl 0 —
     * il formato non e' cambiato, una promossa e' una PDB2 con ttl 0.
     *
     * I numeri sono esatti, non "almeno": quattro voci stanno sotto il
     * campione della fame [I14], quindi qui non c'e' approssimazione. */
    {
        motore_t *g = motore_apri();
        if (!g) {
            printf("autotest FALLITO [O]: apri\n");
            errori++;
        } else {
            if (motore_tetto(g, (size_t)1 << 16) != MOTORE_OK) {
                printf("autotest FALLITO [O]: il tetto minimo e' rifiutato\n");
                errori++;
            }
            motore_put(g, "reg/immortale", 13, "sempre", 6, 0);
            motore_put(g, "reg/vecchia", 11, "servita ieri", 12, 4000);
            for (int i = 0; i < 5; i++) {
                uint32_t dl = 0;
                motore_get(g, "reg/vecchia", 11, &dl);
            }
            motore_put(g, "reg/fredda", 10, "mai letta", 9, 4000);

            motore_avanza(g, 3000);         /* il tempo passa: l'ultimo
                                             * tocco della vecchia resta
                                             * indietro di 2999 tick */
            motore_put(g, "reg/calda", 9, "servitissima", 12, 4000);
            for (int i = 0; i < 5; i++) {
                uint32_t dl = 0;
                motore_get(g, "reg/calda", 9, &dl);   /* 1 put + 5 get = 6 */
            }

            size_t salite = motore_promuovi(g, 5, 1000);
            if (salite != 1) {
                printf("autotest FALLITO [O]: promosse %zu, attesa 1 (la "
                       "calda; la vecchia e' fuori finestra, la fredda sotto "
                       "soglia)\n", salite);
                errori++;
            }
            if (motore_promosse(g) != 1) {
                printf("autotest FALLITO [O]: il contatore dice %llu, "
                       "atteso 1\n",
                       (unsigned long long)motore_promosse(g));
                errori++;
            }

            motore_carta_t carta;
            if (motore_carta(g, "reg/calda", 9, &carta) != MOTORE_OK ||
                carta.stato != MOTORE_CARTA_VIVA || carta.ttl != 0) {
                printf("autotest FALLITO [O]: la promossa non risulta "
                       "durevole (ttl %u, stato %d)\n",
                       carta.ttl, carta.stato);
                errori++;
            }
            if (motore_carta(g, "reg/vecchia", 11, &carta) != MOTORE_OK ||
                carta.ttl != 4000) {
                printf("autotest FALLITO [O]: la vecchia e' stata promossa "
                       "lo stesso (ttl %u)\n", carta.ttl);
                errori++;
            }
            uint32_t morte = 12345;
            if (motore_scadenza(g, "reg/calda", 9, &morte) != MOTORE_OK ||
                morte != 0) {
                printf("autotest FALLITO [O]: la promossa ha ancora una "
                       "scadenza (%u)\n", morte);
                errori++;
            }

            /* idempotenza: la seconda chiamata non inventa promozioni */
            if (motore_promuovi(g, 5, 1000) != 0 || motore_promosse(g) != 1) {
                printf("autotest FALLITO [O]: la promozione non e' "
                       "idempotente\n");
                errori++;
            }

            /* la promossa e' immortale: l'evizione [I14] non la tocca,
             * nemmeno quando il muro arriva. Il riempimento e' di
             * IMMORTALI (ttl 0), che nessuno puo' sacrificare: prima
             * cadono le effimere fredde — cosi' si vede che la politica
             * e' passata di li' — e quando non resta piu' niente da
             * dare, il muro torna a dire PIENO, dichiarato. */
            char k[40], v[80];
            int finito_con_pieno = 0;
            for (unsigned i = 1; i <= 4000 && !finito_con_pieno; i++) {
                snprintf(k, sizeof k, "reg/peso-%04u", i);
                memset(v, 'x', sizeof v);
                if (motore_put(g, k, strlen(k), v, sizeof v, 0) != MOTORE_OK)
                    finito_con_pieno = 1;
            }
            uint32_t dl2 = 0;
            if (!motore_get(g, "reg/calda", 9, &dl2)) {
                printf("autotest FALLITO [O]: la promossa e' stata "
                       "sacrificata dal muro\n");
                errori++;
            }
            if (motore_evitte(g) < 1) {
                printf("autotest FALLITO [O]: nessuna effimera sacrificata, "
                       "il muro non ha fatto il suo mestiere\n");
                errori++;
            }
            if (!finito_con_pieno) {
                printf("autotest FALLITO [O]: il muro non ha mai detto PIENO "
                       "dopo 4000 put\n");
                errori++;
            }
            size_t dichiarate = 0;
            size_t vive = motore_audit(g, &dichiarate);
            if (vive != dichiarate) {
                printf("autotest FALLITO [O]: audit %zu vive contro %zu "
                       "dichiarate dopo la promozione\n", vive, dichiarate);
                errori++;
            }

            /* il giro su disco: il testimone viaggia col file, e il
             * formato non e' cambiato */
            remove("prova_promozione.db");
            remove("prova_promozione.db.tmp");
            if (motore_salva(g, "prova_promozione.db") != MOTORE_OK) {
                printf("autotest FALLITO [O]: salva\n");
                errori++;
            } else {
                size_t scartate = 0;
                motore_t *rip = motore_apri_da("prova_promozione.db", 3000,
                                               &scartate);
                if (!rip) {
                    printf("autotest FALLITO [O]: apri_da\n");
                    errori++;
                } else {
                    motore_carta_t c2;
                    if (motore_carta(rip, "reg/calda", 9, &c2) != MOTORE_OK ||
                        c2.stato != MOTORE_CARTA_VIVA || c2.ttl != 0) {
                        printf("autotest FALLITO [O]: la promossa non e' "
                               "durevole dopo il riavvio (ttl %u, stato %d)\n",
                               c2.ttl, c2.stato);
                        errori++;
                    }
                    motore_chiudi(rip);
                }
                remove("prova_promozione.db");
            }
            if (!errori)
                printf("autotest [O]: promozione = regola pura (calda "
                       "salita, vecchia fuori finestra no, fredda sotto "
                       "soglia no), idempotente, %llu promosse, e la "
                       "promossa sopravvive a muro e riavvio: OK\n",
                       (unsigned long long)motore_promosse(g));
            motore_chiudi(g);
        }
    }

    /* O2: [I14] IL CALORE PASSA LA COMPATTAZIONE (26-12). La tabella delle
     * voci si rifa' da zero, e fino a quel giorno il calore si rifaceva con
     * lei: tutte a un tocco. Un `salva` con un byte da buttare bastava a
     * negare la promozione [I15] e a livellare la classifica della fame.
     *  - tocchi e ultimo tocco DIVERSI per chiave, scritti in ordine non
     *    alfabetico: l'arena si riordina, e un calore attaccato alla
     *    posizione invece che alla chiave qui si vede;
     *  - la promozione dopo la compattazione;
     *  - al muro la calda sopravvive a 3000 put effimere. */
    {
        int prima = errori;
        motore_t *g = motore_apri();
        if (!g) {
            printf("autotest FALLITO [O2]: apri\n");
            errori++;
        } else {
            static const char *const nomi[4] = { "o2/d", "o2/b", "o2/a",
                                                 "o2/c" };
            static const uint32_t attesi[4] = { 7, 1, 4, 2 };
            uint32_t dl = 0;
            for (uint32_t i = 0; i < 4; i++) {
                motore_avanza(g, 10 * (i + 1));
                motore_put(g, nomi[i], 4, "v", 1, 4000);
                for (uint32_t t = 1; t < attesi[i]; t++)
                    motore_get(g, nomi[i], 4, &dl);
            }
            motore_put(g, "o2/scarto", 9, "1", 1, 0);
            motore_del(g, "o2/scarto", 9);          /* c'e' da buttare */
            motore_avanza(g, 100);
            if (motore_compatta(g) != MOTORE_OK) {
                printf("autotest FALLITO [O2]: compatta\n");
                errori++;
            }
            for (uint32_t i = 0; i < 4; i++) {
                uint32_t tocchi = 0, ultimo = 0;
                if (!motore_calore(g, nomi[i], 4, &tocchi, &ultimo) ||
                    tocchi != attesi[i] || ultimo != 10 * (i + 1)) {
                    printf("autotest FALLITO [O2]: '%s' dopo la "
                           "compattazione ha %u tocchi (ultimo %u), attesi "
                           "%u (ultimo %u)\n", nomi[i], tocchi, ultimo,
                           attesi[i], 10 * (i + 1));
                    errori++;
                }
            }
            size_t salite = motore_promuovi(g, 3, 4096);
            if (salite != 2) {
                printf("autotest FALLITO [O2]: promosse %zu dopo la "
                       "compattazione, attese 2\n", salite);
                errori++;
            }
            motore_chiudi(g);
        }

        g = motore_apri();
        if (!g || motore_tetto(g, (size_t)1 << 16) != MOTORE_OK) {
            printf("autotest FALLITO [O2]: il tetto minimo\n");
            errori++;
        } else {
            uint32_t dl = 0;
            char k[24], v[200];
            memset(v, 'w', sizeof v);
            motore_put(g, "o2/calda", 8, "v", 1, 4000);
            for (int i = 0; i < 50; i++)
                motore_get(g, "o2/calda", 8, &dl);
            unsigned n = 0;
            while (n < 3000 && motore_calore(g, "o2/calda", 8, NULL, NULL)) {
                int l = snprintf(k, sizeof k, "o2/f%06u", n++);
                if (motore_put(g, k, (size_t)l, v, sizeof v, 4000)
                        != MOTORE_OK)
                    break;
            }
            if (n != 3000 || motore_evitte(g) == 0 ||
                !motore_calore(g, "o2/calda", 8, NULL, NULL)) {
                printf("autotest FALLITO [O2]: la calda (51 tocchi) e' "
                       "caduta dopo %u put al muro, attese 3000\n", n);
                errori++;
            }
        }
        if (g)
            motore_chiudi(g);
        if (errori == prima)
            printf("autotest [O2]: il calore passa la compattazione (tocchi "
                   "e ultimo tocco per chiave, promozione, muro): OK\n");
    }

    /* ---- [I16] L'INDICE E' PROPORZIONATO AI DATI -----------------
     * Il 18-12 l'indice semantico costava 16 MiB FISSI: 32 banchi x 2^17
     * bucket allocati a ogni apertura, anche per una memoria di lavoro da tre
     * chiavi. Misurato prima della cura: 21,9 MB di Working Set a db vuoto;
     * dopo: 5,8 MB, con l'indice a 160 KiB. Il gate asserisce due cose che
     * insieme vogliono dire "proporzionato": si parte piccoli, e si cresce
     * quando i dati crescono.
     * Visto ROSSO prima della cura: 16,8 MB alla prima asserzione.
     */
    printf("[I16] l'indice si dimensiona sui dati...\n");
    {
        enum { BANCHI_TETTO_INIZIALE = 256 * 1024 };   /* 256 KiB          */
        motore_t *idx = motore_apri();
        if (!idx) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        unsigned bn_piccolo = motore_banchi_bn(idx);
        uint64_t byte_piccolo = motore_banchi_byte(idx);
        for (int i = 0; i < 3; i++) {
            char k[32];
            snprintf(k, sizeof k, "prova/tre-%d", i);
            motore_put(idx, k, (uint32_t)strlen(k), "un valore", 9, 0);
        }
        unsigned bn_tre = motore_banchi_bn(idx);
        uint64_t byte_tre = motore_banchi_byte(idx);
        for (int i = 0; i < 600; i++) {
            char k[32];
            snprintf(k, sizeof k, "prova/mille-%04d", i);
            motore_put(idx, k, (uint32_t)strlen(k), "un valore", 9, 0);
        }
        unsigned bn_grande = motore_banchi_bn(idx);
        uint64_t byte_grande = motore_banchi_byte(idx);
        printf("     tre chiavi: 2^%u bucket = %llu byte; dopo 603 chiavi:"
               " 2^%u = %llu byte (tetto 2^17 = 16,8 MB)\n", bn_tre,
               (unsigned long long)byte_tre, bn_grande,
               (unsigned long long)byte_grande);
        int rompe = 0;
        if (byte_piccolo > BANCHI_TETTO_INIZIALE) {
            printf("ERRORE [I16]: a db vuoto l'indice costa %llu byte, tetto"
                   " %d — la tabella e' fissa, non proporzionata\n",
                   (unsigned long long)byte_piccolo, BANCHI_TETTO_INIZIALE);
            rompe = 1;
        }
        if (bn_piccolo != bn_tre) {
            printf("ERRORE [I16]: tre chiavi hanno gia' cambiato la taglia"
                   " (2^%u -> 2^%u)\n", bn_piccolo, bn_tre);
            rompe = 1;
        }
        if (bn_grande <= bn_tre) {
            printf("ERRORE [I16]: con 603 chiavi la taglia e' ancora 2^%u:"
                   " l'indice non cresce coi dati\n", bn_grande);
            rompe = 1;
        }
        /* la ricostruzione non perde nessuno: la verita' sono le firme */
        motore_risposta_t ris_i16[KCH];
        const char *cerco = "prova/mille-0000";
        size_t trovati = motore_chiedi(idx, cerco, strlen(cerco), KCH,
                                       ris_i16, NULL);
        int primo = trovati > 0 && ris_i16[0].chiave_len == strlen(cerco)
                    && memcmp(ris_i16[0].chiave, cerco,
                              ris_i16[0].chiave_len) == 0;
        if (!primo) {
            printf("ERRORE [I16]: dopo la ricostruzione la chiave %s non e'"
                   " piu' la prima risposta\n", cerco);
            rompe = 1;
        }
        motore_chiudi(idx);
        if (rompe)
            errori++;
        else
            printf("autotest [I16]: indice proporzionato (parte a 2^10,"
                   " cresce coi dati) e la ricostruzione non perde chiavi:"
                   " OK\n");
    }

    /* ---- [PACK] l'archivio portabile .ddbp -------------------------
     * Le ipotesi H1-H8 di didattica/preregistrazione-pack.md, ognuna
     * col suo numero e la sua soglia. I file vivi (e le COPIE
     * manomesse) stanno in una cartella temporanea FUORI dall'albero:
     * un gate che non si e' visto mordere su una copia fuori non e'
     * un gate. */
    errori += gate_pack();

    /* ---- [I17] la ricerca nel testo ------------------------------- */
    errori += gate_testo();

    if (errori)
        return errori;
    remove("prova_m.db");
    return errori;
}
