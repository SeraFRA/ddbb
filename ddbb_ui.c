/*
 * ddbb_ui — il visualizzatore del database. Capitolo 19, [U1]..[U6].
 *
 * USO
 *   ddbb_ui --db memoria.db --html rapporto.html      (passo 1: statico)
 *   ddbb_ui --prova --html prova.html                 (arena sintetica)
 *   ddbb_ui --gateway 54123 --html rapporto.html --ogni 2
 *                                                     (passo 2: il VIVO)
 *
 * LE DUE REGOLE CHE VENGONO PRIMA DELLE ALTRE
 *   (1) IL VISUALIZZATORE NON E' UN PADRONE [I11]. Con `--db` se il file e'
 *       posseduto da un processo vivo, `mcp_apri` non riesce e noi lo
 *       DICIAMO invece di insistere: aprire a forza vorrebbe dire due WAL
 *       che si scrivono addosso. Con `--gateway` non tocchiamo nemmeno il
 *       file: siamo CLIENTI della lavagna [L2][U5], il padrone resta uno.
 *   (2) NIENTE OROLOGIO DA MURO [I8]: a mcp_apri passa 0 come tick, che e'
 *       il tick del chiamante. La pagina mostra quel numero e non una data.
 *
 * IL PASSO 2 — LO SCHERMO E' UN FILE, NON UN SERVER [U6]
 *   Con `--ogni N` il processo RISCRIVE il file ogni N secondi e la pagina
 *   porta `<meta http-equiv="refresh" content="N">`: il browser si ricarica
 *   da solo, senza una porta HTTP in ascolto e senza una dipendenza in piu'.
 *   La frequenza la decide chi lancia: la lastra non ha un orologio suo.
 *
 * EXIT: 0 successo · 1 uso sbagliato · 2 il rapporto non ci sta nel buffer
 *       (nessun troncato silenzioso [U2]) · 3 db posseduto/illeggibile, o
 *       filo muto (il custode non risponde: lo diciamo, non disegniamo zeri).
 */

#include "gateway.h"
#include "filo.h"
#include "json.h"
#include "mcp_server.h"
#include "motore.h"
#include "ui.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
# pragma GCC diagnostic push
# pragma GCC diagnostic ignored "-Wpedantic"
# include <windows.h>
# pragma GCC diagnostic pop
#else
# include <time.h>
#endif

#define UI_BUFFER        (256u * 1024u)   /* il tetto del rapporto, dichiarato */
#define FILO_RISPOSTA_MAX (256u * 1024u)  /* il cap del filo [M1]             */

static const char *nome_modo(int modo)
{
    switch (modo) {
    case MCP_MODO_ADDESTRATA: return "trained";
    case MCP_MODO_SMALL:      return "small";
    default:                  return "deterministic";
    }
}

static void uso(void)
{
    fprintf(stderr,
        "uso: ddbb_ui [--db FILE | --prova | --gateway PORTA] "
        "[--html FILE | --json] [--voci N] [--ogni SECONDI]\n"
        "  --db FILE        il database da guardare (se e' posseduto, lo dice)\n"
        "  --prova          arena sintetica in RAM (nessun file, nessun lucchetto)\n"
        "  --gateway PORTA  il db VIVO, come clienti della lavagna [L2][U5]\n"
        "  --html FILE      il rapporto HTML (default: -, cioe' stdout)\n"
        "  --json           il rapporto JSON (una derivazione, due facce)\n"
        "  --voci N         quante chiavi viventi mostrare (default 16, max 64)\n"
        "  --ogni SECONDI   riscrive il file ogni N secondi, e la pagina si\n"
        "                   ricarica da sola [U6]: serve --html FILE\n");
}

/* l'arena di prova: nove chiavi, due cancellate, una che scade al tick 10.
 * Non e' decorativa: e' la fixture che il gate [U1] usa per sapere in
 * anticipo quali cifre deve trovare nella pagina. */
static int arena_di_prova(motore_t **uscita)
{
    motore_t *m = motore_apri();
    if (!m)
        return 0;
    for (int i = 0; i < 9; i++) {
        char k[32], v[32];
        snprintf(k, sizeof k, "prova/chiave-%02d", i);
        snprintf(v, sizeof v, "valore-%02d", i);
        motore_put(m, k, (uint32_t)strlen(k), v, (uint32_t)strlen(v), 0);
    }
    motore_put(m, "prova/effimera", 14, "presto-morta", 12, 10);
    for (int i = 0; i < 2; i++) {
        char k[32];
        snprintf(k, sizeof k, "prova/chiave-%02d", i);
        motore_del(m, k, (uint32_t)strlen(k));
    }
    motore_avanza(m, 3);            /* un tick qualunque: lo decide chi chiama */
    *uscita = m;
    return 1;
}

/* ------------------------------------------------------------- il lato filo
 * Una chiamata, il testo dentro. `argomenti` e' l'oggetto JSON degli
 * argomenti (gia' costruito: le stringhe col loro escape, i byte nudi dove
 * il filo e' trasparente [L3]). Il testo torna in un buffer del chiamante:
 * l'albero JSON della busta muore qui, i puntatori dentro morirebbero con
 * lui. 0 = filo muto, e chi chiama lo dichiara invece di disegnare zeri. */
static int filo_chiama(gateway_cliente_t *cl, const char *verbo,
                       const char *argomenti, char **testo, size_t *testo_n)
{
    *testo = NULL;
    *testo_n = 0;
    jbuf_t req;
    if (jbuf_init(&req) != 0)
        return 0;
    JBUF_LIT(&req, "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\","
                   "\"params\":{\"name\":\"");
    jbuf_add(&req, verbo, strlen(verbo));  /* NON JBUF_LIT: e' un
                                              puntatore, e sizeof
                                              mentirebbe (il post mortem
                                              del capitolo 11) */
    JBUF_LIT(&req, "\",\"arguments\":");
    jbuf_add(&req, argomenti, strlen(argomenti));
    JBUF_LIT(&req, "}}\n");
    int scritto = gateway_cliente_scrivi(cl, req.p, req.n);
    jbuf_libera(&req);
    if (scritto != 0)
        return 0;

    char *riga = malloc(FILO_RISPOSTA_MAX);
    if (!riga)
        return 0;
    if (gateway_cliente_leggi(cl, riga, FILO_RISPOSTA_MAX) != 1) {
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
        json_libera(busta);            /* errore del filo: non e' un disegno */
        return 0;
    }
    size_t t_n = 0;
    const char *t = json_str(json_get(contenuto->figli[0], "text"), &t_n);
    if (!t || t_n == 0) {
        json_libera(busta);
        return 0;
    }
    char *copia = malloc(t_n + 1);
    if (!copia) {
        json_libera(busta);
        return 0;
    }
    memcpy(copia, t, t_n);
    copia[t_n] = '\0';
    json_libera(busta);
    *testo = copia;
    *testo_n = t_n;
    return 1;
}

/* il modo del db, dal saluto [S7]: chi si collega sa quale promessa sta
 * guardando. Filo muto = "ignoto", che e' un dato, non un default finto. */
static void filo_modo(gateway_cliente_t *cl, char *out, size_t cap)
{
    snprintf(out, cap, "ignoto");
    jbuf_t req;
    if (jbuf_init(&req) != 0)
        return;
    JBUF_LIT(&req, "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\","
                   "\"params\":{}}\n");
    int scritto = gateway_cliente_scrivi(cl, req.p, req.n);
    jbuf_libera(&req);
    if (scritto != 0)
        return;
    char *riga = malloc(FILO_RISPOSTA_MAX);
    if (!riga)
        return;
    if (gateway_cliente_leggi(cl, riga, FILO_RISPOSTA_MAX) != 1) {
        free(riga);
        return;
    }
    jval_t *busta = json_parse(riga, strlen(riga));
    free(riga);
    if (!busta)
        return;
    const jval_t *info = json_get(json_get(busta, "result"), "serverInfo");
    const char *modo = json_str(json_get(info, FILO_K_MODE), NULL);
    if (modo)
        snprintf(out, cap, "%s", modo);
    json_libera(busta);
}

/* i numeri del db vivo: `metriche` [M19] + la finestra delle chiavi */
static int filo_stato(gateway_cliente_t *cl, size_t voci,
                      const ui_intestazione_t *in, ui_stato_t *out)
{
    char  *metriche = NULL, *chiavi = NULL;
    size_t m_n = 0, c_n = 0;
    int    ok = 0;

    if (!filo_chiama(cl, FILO_V_METRICS, "{}", &metriche, &m_n))
        return 0;
    if (voci > 0) {
        /* l'intervallo: il range copre tutto lo spazio delle chiavi (il
         * tetto e' quattro 0xFF, l'idioma di casa), e la finestra la
         * decidiamo noi [U2] */
        jbuf_t ar;
        if (jbuf_init(&ar) != 0) {
            free(metriche);
            return 0;
        }
        JBUF_LIT(&ar, "{\"" FILO_A_FROM "\":\"\",\"" FILO_A_TO "\":\"");
        jbuf_add(&ar, "\xff\xff\xff\xff", 4);
        JBUF_LIT(&ar, "\",\"" FILO_A_K "\":");
        jbuf_num(&ar, (double)(voci > UI_CHIAVI_MAX ? UI_CHIAVI_MAX : voci));
        JBUF_LIT(&ar, "}");
        ok = filo_chiama(cl, FILO_V_RANGE, ar.p, &chiavi, &c_n);
        jbuf_libera(&ar);
        if (!ok) {
            free(metriche);
            return 0;
        }
    }
    ok = ui_stato_da_filo(metriche, m_n, chiavi, c_n, in, out);
    free(metriche);
    free(chiavi);
    return ok;
}

static void riposa(size_t secondi)
{
#if defined(_WIN32)
    Sleep((DWORD)(secondi * 1000u));
#else
    struct timespec ts;
    ts.tv_sec = (time_t)secondi;
    ts.tv_nsec = 0;
    nanosleep(&ts, NULL);
#endif
}

int main(int argc, char **argv)
{
    const char *db = NULL;
    const char *uscita = "-";
    int prova = 0, json = 0, con_gateway = 0;
    size_t voci = 16, ogni = 0;
    unsigned long porta = 0;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--db") == 0 && i + 1 < argc) {
            db = argv[++i];
        } else if (strcmp(argv[i], "--gateway") == 0 && i + 1 < argc) {
            char *fine = NULL;
            porta = strtoul(argv[++i], &fine, 10);
            if (!fine || *fine != '\0' || porta == 0 || porta > 65535) {
                fprintf(stderr, "ddbb_ui: '--gateway' vuole una porta 1..65535,"
                                " non '%s'\n", argv[i]);
                return 1;
            }
            con_gateway = 1;
        } else if (strcmp(argv[i], "--prova") == 0) {
            prova = 1;
        } else if (strcmp(argv[i], "--html") == 0 && i + 1 < argc) {
            uscita = argv[++i];
        } else if (strcmp(argv[i], "--json") == 0) {
            json = 1;
        } else if (strcmp(argv[i], "--voci") == 0 && i + 1 < argc) {
            voci = (size_t)strtoul(argv[++i], NULL, 10);
            if (voci > 64)
                voci = 64;
        } else if (strcmp(argv[i], "--ogni") == 0 && i + 1 < argc) {
            ogni = (size_t)strtoul(argv[++i], NULL, 10);
        } else {
            uso();
            return 1;
        }
    }
    int fonti = (db ? 1 : 0) + (prova ? 1 : 0) + (con_gateway ? 1 : 0);
    if (fonti != 1) {
        uso();
        return 1;
    }
    if (ogni > 0 && strcmp(uscita, "-") == 0) {
        /* [U6] la pagina che si ricarica e' un FILE: l'uscita standard
         * non torna indietro a ricaricarsi, e fingere il contrario
         * sarebbe una pagina che promette un refresh che non ha */
        fprintf(stderr, "ddbb_ui: '--ogni' vuole '--html FILE': la pagina che"
                        " si ricarica da sola e' un file, non stdout\n");
        return 1;
    }

    char *pagina = malloc(UI_BUFFER);
    if (!pagina) {
        fprintf(stderr, "ddbb_ui: memoria\n");
        return 1;
    }

    mcp_t      *s = NULL;
    motore_t   *m = NULL;
    gateway_cliente_t cl = { 0 };
    const char *modo = "deterministic";
    const char *fonte = "arena di prova (RAM)";
    const char *titolo = "arena di prova";
    char        fonte_filo[64], modo_filo[32];

    if (con_gateway) {
        cl.fd = -1;
        if (gateway_cliente_apri(&cl, (uint32_t)porta) != 0) {
            fprintf(stderr,
                "ddbb_ui: nessun custode sulla porta %lu (127.0.0.1). Il"
                " visualizzatore e' un CLIENTE [U5]: senza lavagna non c'e'"
                " niente da guardare, e gli zeri non si inventano.\n", porta);
            free(pagina);
            return 3;
        }
        filo_modo(&cl, modo_filo, sizeof modo_filo);
        snprintf(fonte_filo, sizeof fonte_filo, "gateway 127.0.0.1:%lu", porta);
        modo = modo_filo;
        fonte = fonte_filo;
        titolo = fonte_filo;
    } else if (db) {
        size_t scartate = 0;
        s = mcp_apri(db, 0, &scartate);   /* tick 0: l'orologio e' del chiamante */
        if (!s) {
            fprintf(stderr,
                "ddbb_ui: '%s' non si apre: file illeggibile, o db GIA' "
                "POSSEDUTO da un altro padrone [I11].\n"
                "         Un visualizzatore non e' un padrone: due WAL sullo "
                "stesso db si scrivono addosso. Ferma l'altro processo, "
                "oppure guarda il db vivo dal gateway:\n"
                "           ddbb_ui --gateway PORTA --html rapporto.html"
                " --ogni 2\n", db);
            free(pagina);
            return 3;
        }
        if (scartate > 0)
            fprintf(stderr, "ddbb_ui: %zu entry scartate al caricamento [I5]\n",
                    scartate);
        m = mcp_motore(s);
        modo = nome_modo(mcp_modo(s));
        fonte = db;
        titolo = db;
        if (!m) {
            fprintf(stderr, "ddbb_ui: il layer non espone il motore\n");
            mcp_chiudi(s);
            free(pagina);
            return 3;
        }
    } else if (!arena_di_prova(&m)) {
        fprintf(stderr, "ddbb_ui: memoria\n");
        free(pagina);
        return 1;
    }

    ui_intestazione_t in = { titolo, modo, fonte, voci, ogni };
    int codice = 0;

    do {
        size_t n = 0;
        if (con_gateway) {
            ui_stato_t st;
            if (!filo_stato(&cl, voci, &in, &st)) {
                fprintf(stderr,
                    "ddbb_ui: il filo non ha risposto (metriche/intervallo):"
                    " il custode e' vivo ma muto, o la porta e' caduta. Non"
                    " disegno zeri inventati.\n");
                codice = 3;
                break;
            }
            n = json ? ui_json_stato(&st, pagina, UI_BUFFER)
                     : ui_html_stato(&st, pagina, UI_BUFFER);
        } else {
            n = json ? ui_json(m, &in, pagina, UI_BUFFER)
                     : ui_html(m, &in, pagina, UI_BUFFER);
        }
        if (n == 0) {
            fprintf(stderr,
                "ddbb_ui: il rapporto non ci sta in %u byte: nessun troncato "
                "silenzioso [U2] — alza UI_BUFFER o chiedi meno voci\n",
                (unsigned)UI_BUFFER);
            codice = 2;
            break;
        }
        if (strcmp(uscita, "-") == 0) {
            fwrite(pagina, 1, n, stdout);
            fputc('\n', stdout);
        } else {
            FILE *f = fopen(uscita, "wb");
            if (!f) {
                fprintf(stderr, "ddbb_ui: non riesco a scrivere '%s'\n", uscita);
                codice = 1;
                break;
            }
            size_t scritti = fwrite(pagina, 1, n, f);
            fputc('\n', f);
            if (fclose(f) != 0 || scritti != n) {
                fprintf(stderr, "ddbb_ui: scrittura incompleta su '%s'\n",
                        uscita);
                codice = 1;
                break;
            }
            fprintf(stderr, "ddbb_ui: %zu byte in '%s' (%s, %zu chiavi in "
                            "tabella)%s\n", n, uscita,
                    json ? "JSON" : "HTML", voci,
                    ogni > 0 ? ", riscritto a ogni giro" : "");
        }
        if (ogni == 0)
            break;
        fflush(stdout);
        riposa(ogni);
    } while (1);

    if (con_gateway)
        gateway_cliente_chiudi(&cl);
    free(pagina);
    if (s)
        mcp_chiudi(s);
    else if (m)
        motore_chiudi(m);
    return codice;
}
