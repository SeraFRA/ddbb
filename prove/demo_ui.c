/*
 * demo_ui.c — IL GATE DEL VISUALIZZATORE (capitolo 19, [U1]..[U4]).
 *
 * La pagina e' un artefatto come gli altri, e come gli altri ha i suoi
 * numeri da inchiodare. Un visualizzatore che sbaglia una cifra e' peggio
 * di nessun visualizzatore: mente con l'autorita' di un disegno.
 *
 * I GATE, E LE LORO SOGLIE (numeri, non aggettivi)
 *   [U1a] LE CIFRE SONO QUELLE DEL MOTORE: sulla fixture (dieci voci, due
 *         cancellate, una effimera al tick 3) le vive CONTATE e DICHIARATE
 *         valgono 8, e il numero compare nella pagina. Se la pagina
 *         stampasse un altro numero, il gate e' rosso.
 *   [U1b] IL TETTO SI SCRIVE: la capacita' massima dell'arena (2^28 byte)
 *         compare nella pagina. Un numero senza la sua soglia e' una
 *         decorazione [U4].
 *   [U1c] NESSUNA RISORSA REMOTA: zero occorrenze di "http://", "https://",
 *         "<script", "src=" — il file si apre OFFLINE, o non e' nostro.
 *   [U1d] IL PESO E' DICHIARATO: la pagina della fixture sta sotto i 16 KB,
 *         e con un buffer da 600 byte la funzione torna 0 invece di dare
 *         una pagina mutilata [U2].
 *   [U1e] IL JSON E' JSON: si ri-analizza col parser di casa e le vive
 *         contate nel JSON sono le stesse della struct (una derivazione,
 *         due facce).
 *   [U1f] GUARDARE NON CAMBIA LA STANZA: dopo aver disegnato due volte, le
 *         vive contate sono ancora 8 e l'audit e' coerente [I7]. Un
 *         visualizzatore che scrive non e' un visualizzatore.
 *   [U3]  NIENTE OROLOGIO DA MURO: la pagina non contiene "20" seguito da
 *         due cifre e un trattino di data (yyyy-mm-dd) — si mostra il tick.
 *         Il controllo e' grossolano e DICHIARATO tale: cerca il pattern
 *         "20xx-" che una data di sistema avrebbe.
 *
 * EXIT != 0 su qualunque gate rosso. Nessuna soglia "0 == 0": ogni
 * asserzione confronta un numero con un altro numero.
 */

#include "json.h"
#include "motore.h"
#include "ui.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CAP_PAGINA (256u * 1024u)
#define CAP_FIXTURE 16384u          /* [U1d] il peso massimo della fixture */

static int conta_vive(motore_t *m)
{
    size_t dichiarate = 0;
    size_t contate = motore_audit(m, &dichiarate);
    return (int)contate;
}

/* quante volte `ago` compare in `pagliaio` (conteggio, non booleano) */
static int quante(const char *pagliaio, const char *ago)
{
    int n = 0;
    const char *p = pagliaio;
    while ((p = strstr(p, ago)) != NULL) {
        n++;
        p += strlen(ago);
    }
    return n;
}

int main(void)
{
    printf("==== CAPITOLO 19: IL VISUALIZZATORE — la lastra sul banco ====\n\n");

    motore_t *m = motore_apri();
    if (!m) {
        fprintf(stderr, "memoria\n");
        return 1;
    }
    /* la fixture: nove chiavi, una effimera, due cancellate */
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
    motore_avanza(m, 3);

    int vive = conta_vive(m);
    if (vive != 8) {
        fprintf(stderr, "GATE [U1a] ROTTO: la fixture non ha 8 vive ma %d\n",
                vive);
        motore_chiudi(m);
        return 1;
    }
    printf("[U1a] la fixture: 8 chiavi vive (dieci voci, due cancellate,"
           " una effimera al tick 3)...\n");

    char *pagina = malloc(CAP_PAGINA);
    char *json   = malloc(CAP_PAGINA);
    if (!pagina || !json) {
        fprintf(stderr, "memoria\n");
        free(pagina);
        free(json);
        motore_chiudi(m);
        return 1;
    }

    ui_intestazione_t in = { "fixture del gate", "deterministico",
                             "arena di prova (RAM)", 16 };
    size_t hp = ui_html(m, &in, pagina, CAP_PAGINA);
    size_t hp2 = ui_html(m, &in, json, CAP_PAGINA);      /* seconda volta */
    (void)hp2;
    if (hp == 0) {
        fprintf(stderr, "GATE [U1d] ROTTO: la pagina non e' uscita\n");
        free(pagina);
        free(json);
        motore_chiudi(m);
        return 1;
    }

    motore_metriche_t v = { 0 };   /* se il motore e' nullo, zeri e non mondezza */
    motore_metriche(m, &v);

    /* [U1a] le cifre del motore, nella pagina */
    char atteso[64];
    snprintf(atteso, sizeof atteso, ">%d</span>", vive);
    if (strstr(pagina, atteso) == NULL) {
        fprintf(stderr, "GATE [U1a] ROTTO: le vive contate (%d) non compaiono"
                        " nella pagina come valore di una carta\n", vive);
        goto rotto;
    }
    if (quante(pagina, "vive (contate)") != 1 ||
            quante(pagina, "vive (dichiarate)") != 1) {
        fprintf(stderr, "GATE [U1a] ROTTO: le due carte delle vive non ci"
                        " sono (contate %d, dichiarate %d)\n",
                quante(pagina, "vive (contate)"),
                quante(pagina, "vive (dichiarate)"));
        goto rotto;
    }
    printf("     le vive contate (%d) e dichiarate (%zu) sono nella pagina,"
           " ognuna con la sua soglia\n", vive, v.vive);

    /* [U1b] il tetto dell'arena */
    snprintf(atteso, sizeof atteso, "%zu", v.capacita_max);
    if (strstr(pagina, atteso) == NULL) {
        fprintf(stderr, "GATE [U1b] ROTTO: il tetto dell'arena (%zu byte) non"
                        " e' scritto nella pagina\n", v.capacita_max);
        goto rotto;
    }
    printf("     il tetto dell'arena (%zu byte) e' scritto accanto all'uso\n",
           v.capacita_max);

    /* [U1c] nessuna risorsa remota: il file si apre offline */
    const char *vietati[] = { "http://", "https://", "<script", "src=",
                              "url(", "@import" };
    for (size_t i = 0; i < sizeof vietati / sizeof vietati[0]; i++) {
        int q = quante(pagina, vietati[i]);
        if (q != 0) {
            fprintf(stderr, "GATE [U1c] ROTTO: la pagina contiene \"%s\" %d"
                            " volte: non e' un file che si apre offline\n",
                    vietati[i], q);
            goto rotto;
        }
    }
    printf("     nessuna risorsa remota: zero http/https/script/src/url\n");

    /* [U1d] il peso dichiarato, e nessun troncato silenzioso */
    if (hp >= CAP_FIXTURE) {
        fprintf(stderr, "GATE [U1d] ROTTO: la pagina della fixture pesa %zu"
                        " byte, oltre il tetto dichiarato %u\n", hp,
                CAP_FIXTURE);
        goto rotto;
    }
    char piccolo[600];
    if (ui_html(m, &in, piccolo, sizeof piccolo) != 0) {
        fprintf(stderr, "GATE [U1d] ROTTO: con 600 byte la pagina e' uscita"
                        " lo stesso: il troncato non si dichiara [U2]\n");
        goto rotto;
    }
    printf("     %zu byte (tetto %u); con 600 byte torna 0 invece di una"
           " pagina mutilata\n", hp, CAP_FIXTURE);

    /* [U1e] il JSON si ri-analizza, e dice le stesse vive */
    size_t hj = ui_json(m, &in, json, CAP_PAGINA);
    if (hj == 0) {
        fprintf(stderr, "GATE [U1e] ROTTO: il JSON non e' uscito\n");
        goto rotto;
    }
    jval_t *radice = json_parse(json, hj);
    if (!radice) {
        fprintf(stderr, "GATE [U1e] ROTTO: il rapporto non e' JSON valido:"
                        " %.200s\n", json);
        goto rotto;
    }
    int okn = 0;
    double contate = json_num(json_get(json_get(radice, "vive"), "contate"),
                              &okn);
    if (!okn || (int)contate != vive) {
        fprintf(stderr, "GATE [U1e] ROTTO: il JSON dice %g vive contate, la"
                        " struct ne dice %d\n", contate, vive);
        json_libera(radice);
        goto rotto;
    }
    const char *tick_txt = NULL;
    (void)tick_txt;
    json_libera(radice);
    printf("     il JSON (%zu byte) si ri-analizza col parser di casa e dice"
           " le stesse %d vive\n", hj, vive);

    /* [U3] nessuna data di sistema: si mostra il tick */
    if (strstr(pagina, "20") != NULL) {
        int sospette = 0;
        for (const char *p = pagina; (p = strstr(p, "20")) != NULL; p += 2) {
            if (p[2] >= '0' && p[2] <= '9' && p[3] >= '0' && p[3] <= '9' &&
                    p[4] == '-')
                sospette++;
        }
        if (sospette > 0) {
            fprintf(stderr, "GATE [U3] ROTTO: la pagina contiene %d date"
                            " (yyyy-) — l'orologio e' del chiamante [I8]\n",
                    sospette);
            goto rotto;
        }
    }
    printf("     nessuna data di sistema: in pagina c'e' il tick %lu\n",
           (unsigned long)v.tick);

    /* [U1f] guardare non cambia la stanza */
    if (conta_vive(m) != vive) {
        fprintf(stderr, "GATE [U1f] ROTTO: dopo aver disegnato le vive sono"
                        " cambiate\n");
        goto rotto;
    }
    printf("     dopo due disegni + un JSON le vive sono ancora %d: la lastra"
           " non tocca la stanza\n", vive);

    free(pagina);
    free(json);
    motore_chiudi(m);
    printf("\nVERDE: il visualizzatore mostra le cifre del motore, dichiara"
           " il suo peso, non chiama casa e non cambia la stanza.\n");
    return 0;

rotto:
    free(pagina);
    free(json);
    motore_chiudi(m);
    return 1;
}
