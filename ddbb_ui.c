/*
 * ddbb_ui — il visualizzatore del database. PASSO 1: il rapporto statico.
 * Capitolo 19, [U1]..[U4] in ui.h.
 *
 * USO
 *   ddbb_ui --db memoria.db --html rapporto.html
 *   ddbb_ui --db memoria.db --json                (sul filo, per il passo 2)
 *   ddbb_ui --prova --html prova.html             (arena sintetica, per il
 *                                                  golden test e per chi
 *                                                  vuole vedere senza un db)
 *
 * LE DUE REGOLE CHE VENGONO PRIMA DELLE ALTRE
 *   (1) IL VISUALIZZATORE NON E' UN PADRONE [I11]. Se il db e' posseduto da
 *       un processo vivo, `mcp_apri` non riesce e noi lo DICIAMO invece di
 *       insistere: aprire a forza vorrebbe dire due WAL che si scrivono
 *       addosso. Il passo 2 (attaccarsi al gateway come CLIENTE) esiste
 *       proprio per quel caso.
 *   (2) NIENTE OROLOGIO DA MURO [I8]: a mcp_apri passa 0 come tick, che e'
 *       il tick del chiamante. La pagina mostra quel numero e non una data.
 *
 * EXIT: 0 successo · 1 uso sbagliato · 2 il rapporto non ci sta nel buffer
 *       (nessun troncato silenzioso [U2]) · 3 db posseduto o illeggibile.
 */

#include "mcp_server.h"
#include "motore.h"
#include "ui.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define UI_BUFFER   (256u * 1024u)   /* il tetto del rapporto, dichiarato */

static const char *nome_modo(int modo)
{
    switch (modo) {
    case MCP_MODO_ADDESTRATA: return "addestrata";
    case MCP_MODO_SMALL:      return "small";
    default:                  return "deterministico";
    }
}

static void uso(void)
{
    fprintf(stderr,
        "uso: ddbb_ui [--db FILE | --prova] [--html FILE | --json] "
        "[--voci N]\n"
        "  --db FILE    il database da guardare (se e' posseduto, lo dice)\n"
        "  --prova      arena sintetica in RAM (nessun file, nessun lucchetto)\n"
        "  --html FILE  il rapporto HTML (default: -, cioe' stdout)\n"
        "  --json       il rapporto JSON (una derivazione, due facce)\n"
        "  --voci N     quante chiavi viventi mostrare (default 16, max 64)\n");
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

int main(int argc, char **argv)
{
    const char *db = NULL;
    const char *uscita = "-";
    int prova = 0, json = 0;
    size_t voci = 16;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--db") == 0 && i + 1 < argc) {
            db = argv[++i];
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
        } else {
            uso();
            return 1;
        }
    }
    if (!db && !prova) {
        uso();
        return 1;
    }

    char *pagina = malloc(UI_BUFFER);
    if (!pagina) {
        fprintf(stderr, "ddbb_ui: memoria\n");
        return 1;
    }

    mcp_t   *s = NULL;
    motore_t *m = NULL;
    const char *modo = "deterministico";
    const char *fonte = "arena di prova (RAM)";
    const char *titolo = "arena di prova";

    if (db) {
        size_t scartate = 0;
        s = mcp_apri(db, 0, &scartate);   /* tick 0: l'orologio e' del chiamante */
        if (!s) {
            fprintf(stderr,
                "ddbb_ui: '%s' non si apre: file illeggibile, o db GIA' "
                "POSSEDUTO da un altro padrone [I11].\n"
                "         Un visualizzatore non e' un padrone: due WAL sullo "
                "stesso db si scrivono addosso. Ferma l'altro processo, "
                "oppure guarda il db vivo dal gateway (passo 2).\n", db);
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

    ui_intestazione_t in = { titolo, modo, fonte, voci };
    size_t n = json ? ui_json(m, &in, pagina, UI_BUFFER)
                    : ui_html(m, &in, pagina, UI_BUFFER);
    int codice = 0;
    if (n == 0) {
        fprintf(stderr,
            "ddbb_ui: il rapporto non ci sta in %u byte: nessun troncato "
            "silenzioso [U2] — alza UI_BUFFER o chiedi meno voci\n",
            UI_BUFFER);
        codice = 2;
    } else if (strcmp(uscita, "-") == 0) {
        fwrite(pagina, 1, n, stdout);
        fputc('\n', stdout);
    } else {
        FILE *f = fopen(uscita, "wb");
        if (!f) {
            fprintf(stderr, "ddbb_ui: non riesco a scrivere '%s'\n", uscita);
            codice = 1;
        } else {
            fwrite(pagina, 1, n, f);
            fputc('\n', f);
            fclose(f);
            fprintf(stderr, "ddbb_ui: %zu byte in '%s' (%s, %zu chiavi in "
                            "tabella)\n", n, uscita,
                    json ? "JSON" : "HTML", voci);
        }
    }

    free(pagina);
    if (s)
        mcp_chiudi(s);
    else
        motore_chiudi(m);
    return codice;
}
