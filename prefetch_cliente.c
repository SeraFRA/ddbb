/*
 * prefetch_cliente.c — il produttore CLIENTE della lavagna (cap. 14).
 *
 * L'hook cliente non ha l'arena: la CHIEDE al custode via filo [L3]
 * e cammina l'elenco a pagine dell'intervallo — il cursore e' l'
 * ultima chiave vista, il successore lessicografico apre la pagina
 * dopo. Prima di questo cammino l'hook cliente vedeva UN batch
 * (k=64): su una lavagna piu' larga era cieco su tutto il resto
 * dell'alfabeto — il rumore non era nella pagina, era nella finestra.
 *
 * FAIL-OPEN SEMPRE [P3]: ogni errore del filo e' silenzio — zero
 * predizioni, mai un turno bloccato.
 */
#include <stdlib.h>
#include <string.h>
#include <stdio.h>

#include "gateway.h"
#include "json.h"
#include "prefetch.h"
#include "filo.h"

/* le pagine dell'intervallo: k per chiamata, e il tetto delle pagine
 * (64 * 1024 = il tetto delle chiavi vive [P10]) */
#define PAGINA_K        64
#define PAGINE_MAX    1024
#define RISPOSTA_MAX  (256u * 1024u)   /* il cap del filo, [M1]      */
/* il pool dei byte copiati [P2]: le chiavi si possiedono, l'albero
 * JSON muore a fine pagina. Il tetto e' dichiarato: se il pool si
 * riempie la camminata si ferma e predice su cio' che ha (fail-open). */
#define POOL_BYTE_MAX  (4u * 1024u * 1024u)

/* una pagina dell'elenco: torna le voci NUOVE (0 = niente di nuovo). Il
 * cursore entra in `da` (byte nudi: il filo e' trasparente) e la
 * prima voce della pagina e' di solito LUI (l'intervallo e'
 * inclusivo): si scarta, e l'ultima chiave vista aggiorna il
 * cursore per la pagina dopo. Le chiavi si COPIANO nel pool [P2]:
 * l'albero JSON muore a fine pagina, un puntatore dentro morirebbe
 * con lui. *basta = 1 quando il cammino si ferma: batch corto
 * (l'elenco e' finito) o chiave oltre il cursore (il buco non si
 * salta). */
static size_t pagina(gateway_cliente_t *cl, const char *da, size_t da_n,
                     motore_risposta_t voci[], size_t cap_voci,
                     char *pool, size_t pool_cap, size_t *pool_n,
                     char *cursore, size_t cap_cursore, size_t *cursore_n,
                     int *basta)
{
    jbuf_t req;
    if (jbuf_init(&req) != 0)
        return 0;
    /* la virgoletta di apertura la scrive il LITERALE, non il testo:
     * con il cursore vuoto jbuf_testo non emette NULLA, e "from": senza
     * la sua stringa e' JSON rotto — il primo giro del cammino moriva
     * di -32700 (fail-open: niente predizioni, il bug invisibile). */
    JBUF_LIT(&req, "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":"
                   "\"tools/call\",\"params\":{\"name\":\"" FILO_V_RANGE "\","
                   "\"arguments\":{\"" FILO_A_FROM "\":\"");
    jbuf_testo(&req, da, da_n);
    JBUF_LIT(&req, "\",\"" FILO_A_TO "\":\"");
    jbuf_testo(&req, "\xff\xff\xff\xff", 4);
    JBUF_LIT(&req, "\",\"" FILO_A_K "\":");
    jbuf_num(&req, (double)PAGINA_K);
    JBUF_LIT(&req, "}}}\n");

    size_t ok_scrivi = gateway_cliente_scrivi(cl, req.p, req.n);
    jbuf_libera(&req);
    if (ok_scrivi != 0)               /* 0 = scritto, -1 = rotto [L3] */
        return 0;

    /* la risposta del filo: una riga, con i byte dei valori dentro */
    char *riga = malloc(RISPOSTA_MAX);
    if (!riga)
        return 0;
    if (gateway_cliente_leggi(cl, riga, RISPOSTA_MAX) != 1) {
        free(riga);
        return 0;
    }
    jval_t *busta = json_parse(riga, strlen(riga));
    free(riga);
    if (!busta)
        return 0;
    const jval_t *res = json_get(busta, "result");
    const jval_t *contenuto = res ? json_get(res, "content") : NULL;
    if (!contenuto || contenuto->tipo != J_ARR || contenuto->n == 0) {
        json_libera(busta);
        return 0;
    }
    size_t t_n = 0;
    const char *testo = json_str(json_get(contenuto->figli[0], "text"),
                                 &t_n);
    if (!testo || t_n == 0) {
        json_libera(busta);
        return 0;
    }
    jval_t *dentro = json_parse(testo, t_n);
    json_libera(busta);
    if (!dentro)
        return 0;
    const jval_t *trovate = json_get(dentro, FILO_K_MATCHES);
    if (!trovate || trovate->tipo != J_ARR) {
        json_libera(dentro);
        return 0;
    }

    size_t n = 0;
    for (size_t i = 0; i < trovate->n && n < cap_voci; i++) {
        size_t kl = 0;
        const char *k = json_str(json_get(trovate->figli[i], FILO_K_KEY),
                                 &kl);
        if (!k || kl == 0)
            continue;
        /* il cursore non si ripete: la pagina parte DA lui */
        if (*cursore_n > 0 && kl == *cursore_n &&
            memcmp(k, cursore, kl) == 0)
            continue;
        /* [P2] la chiave si COPIA nel pool del chiamante: l'albero
         * JSON muore alla fine della pagina, e i puntatori dentro
         * morirebbero con lui. Il valore non si copia (il costo di
         * scoperta resta stimato: Issue 3 lo paga per bene). */
        if (*pool_n + kl > pool_cap) {
            *basta = 1;                /* pool pieno: cap dichiarato */
            break;
        }
        memset(&voci[n], 0, sizeof voci[n]);
        memcpy(pool + *pool_n, k, kl);
        voci[n].chiave = (const uint8_t *)(pool + *pool_n);
        voci[n].chiave_len = (uint32_t)kl;
        voci[n].valore = (const uint8_t *)"";
        voci[n].valore_len = 0;
        voci[n].confidenza = 1.0;
        *pool_n += kl;
        n++;
    }
    /* l'ultima chiave vista aggiorna il cursore (l'albero JSON muore
     * qui: la pagina dopo riparte dai byte copiati). Se la chiave e'
     * oltre il cursore il cammino si ferma qui: un cursore che non
     * avanza e' un giro infinito, e il buco non si salta. */
    if (n > 0) {
        size_t kl = voci[n - 1].chiave_len;
        if (kl < cap_cursore) {
            memcpy(cursore, voci[n - 1].chiave, kl);
            *cursore_n = kl;
        } else {
            *basta = 1;
        }
    }
    /* la fine dell'elenco e' il batch CORTO, non il conto delle voci
     * nuove: la pagina parte DA lui, quindi una pagina piena rende
     * PAGINA_K-1 voci nuove — fermarsi sul conto era ciechi da meta'
     * alfabeto in poi (il gate [P10] l'ha visto rosso). */
    if (trovate->n < PAGINA_K)
        *basta = 1;
    json_libera(dentro);
    return n;
}

/* la soglia del custode [P11]: la telemetria vive nel processo
 * consumatore, il produttore cliente la CHIEDE sul filo [L3] con
 * una tools/call a prefetch_stat — niente canali nuovi, lo stesso
 * filo del cammino. Fail-open SEMPRE [P3]: stat muto, parso rotto,
 * soglia assente -> il default, e si predice comunque. */
static double chiedi_soglia(gateway_cliente_t *cl)
{
    jbuf_t req;
    if (jbuf_init(&req) != 0)
        return PREFETCH_SOGLIA;
    JBUF_LIT(&req, "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":"
                   "\"tools/call\",\"params\":{\"name\":\"" FILO_V_PREFETCH_STAT "\","
                   "\"arguments\":{}}}\n");
    size_t ok = gateway_cliente_scrivi(cl, req.p, req.n);
    jbuf_libera(&req);
    if (ok != 0)
        return PREFETCH_SOGLIA;         /* filo rotto: il default [P3] */

    char *riga = malloc(RISPOSTA_MAX);
    if (!riga)
        return PREFETCH_SOGLIA;
    if (gateway_cliente_leggi(cl, riga, RISPOSTA_MAX) != 1) {
        free(riga);
        return PREFETCH_SOGLIA;
    }
    jval_t *busta = json_parse(riga, strlen(riga));
    free(riga);
    if (!busta)
        return PREFETCH_SOGLIA;         /* -32602 (niente parcheggio
                                           su questo db): il default   */
    const jval_t *res = json_get(busta, "result");
    const jval_t *contenuto = res ? json_get(res, "content") : NULL;
    double soglia = PREFETCH_SOGLIA;
    if (contenuto && contenuto->tipo == J_ARR && contenuto->n > 0) {
        size_t t_n = 0;
        const char *testo = json_str(json_get(contenuto->figli[0],
                                               "text"), &t_n);
        if (testo && t_n > 0) {
            jval_t *dentro = json_parse(testo, t_n);
            if (dentro) {
                int v = 0;
                /* `threshold`, non `soglia`: il server ha emesso in inglese
                 * dal 12-12 e questo lettore e' restato all'italiano per
                 * tre giorni. Il guasto era MUTO per costruzione — soglia
                 * assente -> il default, e si predice lo stesso — quindi il
                 * parcheggio non si e' mai adattato perche' "non c'era": non
                 * lo vedeva nessuno. L'ha visto il gate del filo
                 * (strumenti/prova-filo.py) nel primo giro. Da qui in poi il
                 * nome del campo e' la costante di filo.h, e un rinomina non
                 * puo' lasciare un lettore a leggere il vuoto in silenzio. */
                double s = json_num(json_get(dentro, FILO_K_THRESHOLD), &v);
                if (v && s > 0.0)
                    soglia = s;
                json_libera(dentro);
            }
        }
    }
    json_libera(busta);
    return soglia;
}

size_t prefetch_cliente_predici(const char *db, const char *traccia,
                                size_t tlen,
                                prefetch_predizione_t pred[],
                                size_t max_pred)
{
    if (!db || !traccia || !pred || max_pred == 0)
        return 0;

    /* la porta del custode: file-porta derivato, letto cittadino */
    char pporta[1024];
    gateway_percorso_porta(db, pporta, sizeof pporta);
    FILE *fp = fopen(pporta, "r");
    if (!fp)
        return 0;
    char rigap[32];
    int letta = (fgets(rigap, sizeof rigap, fp) != NULL);
    fclose(fp);
    uint32_t porta = letta ? (uint32_t)strtoul(rigap, NULL, 10) : 0;
    if (porta == 0)
        return 0;

    gateway_cliente_t cl;
    if (gateway_cliente_apri(&cl, porta) != 0)
        return 0;

    /* PRIMA la soglia del custode [P11] — una chiamata sola, il filo
     * e' gia' aperto — poi il cammino: chi predice e' chi correge */
    double soglia = chiedi_soglia(&cl);

    /* l'elenco cammina a pagine finche' il custode ne ha: il corpus
     * della predizione e' l'elenco INTERO, non la prima pagina. Le
     * chiavi si COPIANO nel pool [P2]: l'albero JSON muore a fine
     * pagina, e un puntatore dentro morirebbe con lui. */
    motore_risposta_t *voci = malloc(PREFETCH_CHIAVI_MAX *
                                     sizeof *voci);
    char *pool = malloc(POOL_BYTE_MAX);
    size_t n_voci = 0;
    size_t pool_n = 0;
    char cursore[PREFETCH_CHIAVE_MAX];
    size_t cursore_n = 0;
    /* Due allocazioni, due guardie: il pool e' 4 MiB e puo' fallire da
     * solo mentre l'elenco ce la fa. Con `pool` NULL il controllo di
     * capienza dentro pagina() non scatta (0 + klen < 4 MiB) e il memcpy
     * scrive su NULL: il hook moriva con un SIGSEGV, non con un silenzio.
     * Verificato: `pagina(..., NULL, POOL_BYTE_MAX, ...)` = segmentation
     * fault. Fail-open [P3]: senza pool, zero predizioni e nessun crash. */
    if (voci && pool) {
        for (size_t p = 0; p < PAGINE_MAX; p++) {
            int basta = 0;
            size_t n = pagina(&cl, cursore, cursore_n, voci + n_voci,
                              PREFETCH_CHIAVI_MAX - n_voci,
                              pool, POOL_BYTE_MAX, &pool_n,
                              cursore, PREFETCH_CHIAVE_MAX, &cursore_n,
                              &basta);
            if (n > 0)
                n_voci += n;
            if (n == 0 || basta)
                break;                 /* finite, o il buco non si salta */
        }
    }
    gateway_cliente_chiudi(&cl);

    size_t predette = 0;
    if (n_voci > 0)
        predette = prefetch_predici_da_chiavi_soglia(voci, n_voci,
                                                     traccia, tlen,
                                                     pred, max_pred,
                                                     soglia);
    free(voci);
    free(pool);
    return predette;
}
