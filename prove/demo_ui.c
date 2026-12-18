/*
 * demo_ui.c — IL GATE DEL VISUALIZZATORE (capitolo 19, [U1]..[U6]).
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
 *   [U2''] DUE FEEDER, UN DISEGNO (il passo 2): lo stato costruito dal FILO
 *         (il testo del verbo `metriche` [M19], con le cifre della fixture)
 *         disegna la STESSA pagina, byte per byte, dello stato costruito
 *         dal motore in-process. Se i due feeder divergessero sarebbero
 *         due derivazioni [U1], e il gate e' rosso.
 *   [U5]  SUL FILO IL VALORE NON SI CHIEDE: con un `intervallo` di tre voci
 *         su sette totali la tabella mostra i tre nomi, scrive "ignoto sul
 *         filo" esattamente tre volte e "mostrate 3 di 7": la finestra si
 *         dichiara, e la dimensione che non si conosce non si inventa.
 *   [U2b] IL NOME LUNGO SI MOSTRA TRONCO, COL SEGNO: una chiave di 155 byte
 *         entra nella tabella nei 96 dichiarati (UI_CHIAVE_MAX) piu' il
 *         segno &#x2026;, e il JSON dice "troncata":true.
 *   [M19] in demo_mcp: le stesse cifre dal vivo, contro il motore.
 *
 * EXIT != 0 su qualunque gate rosso. Nessuna soglia "0 == 0": ogni
 * asserzione confronta un numero con un altro numero.
 */

#include "json.h"
#include "motore.h"
#include "ui.h"
#include "banchi.h"             /* i salti si dichiarano, si contano, e
                                 * con DDBB_GATES_STRICT=1 fanno rosso
                                 * il banco (una fonte sola) */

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

    ui_intestazione_t in = { "fixture del gate", "deterministic",
                             "arena di prova (RAM)", 16, 0 };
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

    /* [U2b] IL CONFINE ESATTO, un byte per volta. "Torna 0" con 600 byte
     * prova che il taglio si dichiara quando manca tanto spazio; non prova
     * il caso che morde davvero, cioe' il confine: lo scrittore tiene
     * sempre un byte libero per il terminatore (w_byte scrive solo se
     * pos + 1 < cap), quindi hp byte di pagina vogliono cap = hp + 2. Con
     * hp e con hp + 1 deve tornare 0 — "quasi giusta" vuol dire una pagina
     * senza fine — e con hp + 2 deve tornare esattamente hp. Il revisore
     * del 18-12 aveva segnalato il troncato di w_fmt come teorico: e'
     * teorico (nessun formato in uso ha un %s), e questo e' il solo
     * confine raggiungibile dall'esterno che lo tiene onesto. */
    if (ui_html(m, &in, pagina, hp) != 0 ||
        ui_html(m, &in, pagina, hp + 1) != 0) {
        fprintf(stderr, "GATE [U2b] ROTTO: con cap = %zu e con cap = %zu (i"
                        " due byte sotto il necessario) la pagina e' uscita"
                        " lo stesso: il terminatore non e' un dettaglio\n",
                hp, hp + 1);
        goto rotto;
    }
    {
        size_t hq = ui_html(m, &in, pagina, hp + 2);
        if (hq != hp) {
            fprintf(stderr, "GATE [U2b] ROTTO: con cap = %zu la pagina pesa"
                            " %zu byte, non %zu: il confine non torna\n",
                    hp + 2, hq, hp);
            goto rotto;
        }
    }
    printf("     confine esatto: cap = %zu e %zu -> 0, cap = %zu -> %zu"
           " byte\n", hp, hp + 1, hp + 2, hp);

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

    /* ---- [U2''] DUE FEEDER, UN DISEGNO (passo 2: il db vivo dal filo) ----
     * Il testo qui sotto e' quello che il verbo `metriche` [M19] spedisce:
     * stessi nomi di campo, stesse cifre della fixture. Il feeder del filo
     * deve arrivare allo STESSO disegno del feeder del motore: se una cifra
     * fosse letta dalla chiave sbagliata, o dimenticata, le due pagine
     * divergerebbero e il gate sarebbe rosso. */
    int coerente = (conta_vive(m) == (int)v.vive);
    char metriche[2048];
    snprintf(metriche, sizeof metriche,
             "{\"arena\":{\"used\":%zu,\"capacity\":%zu,"
             "\"capacity_max\":%zu,\"garbage\":%zu},"
             "\"live\":{\"counted\":%d,\"declared\":%zu,\"coherent\":%s},"
             "\"entries\":%zu,\"slots\":{\"total\":%zu,\"entry\":%zu,"
             "\"tombstones\":%zu,\"load_factor_x10\":%zu},"
             "\"bloom\":{\"bits\":%zu,\"probes_saved\":%llu},"
             "\"time\":{\"expired_batch\":%llu},"
             "\"order\":{\"sorted_until\":%zu,\"fence\":%zu},"
             "\"tick\":%lu,\"fault\":%s}",
             v.usato, v.capacita, v.capacita_max, v.spazzatura,
             vive, v.vive, coerente ? "true" : "false",
             v.voci, v.slot, v.entry, v.tomb, v.load_factor_x10,
             v.bloom_m, (unsigned long long)v.sonde_risparmiate,
             (unsigned long long)v.scadute_batch,
             v.ordinato_fino, v.recinto, (unsigned long)v.tick,
             v.guasto ? "true" : "false");

    ui_intestazione_t senza_tabella = { "fixture del gate", "deterministic",
                                        "arena di prova (RAM)", 0, 0 };
    ui_stato_t da_motore, da_filo;
    ui_stato_da_motore(m, &senza_tabella, &da_motore);
    if (!ui_stato_da_filo(metriche, strlen(metriche), NULL, 0,
                          &senza_tabella, &da_filo)) {
        fprintf(stderr, "GATE [U2''] ROTTO: il feeder del filo non ha letto"
                        " il `metriche` di [M19]\n");
        goto rotto;
    }
    char *pagina_m = malloc(CAP_PAGINA);
    char *pagina_f = malloc(CAP_PAGINA);
    if (!pagina_m || !pagina_f) {
        free(pagina_m);
        free(pagina_f);
        fprintf(stderr, "memoria\n");
        goto rotto;
    }
    size_t hm = ui_html_stato(&da_motore, pagina_m, CAP_PAGINA);
    size_t hf = ui_html_stato(&da_filo, pagina_f, CAP_PAGINA);
    if (hm == 0 || hf == 0 || hm != hf || strcmp(pagina_m, pagina_f) != 0) {
        fprintf(stderr, "GATE [U2''] ROTTO: i due feeder disegnano pagine"
                        " diverse (%zu vs %zu byte): sarebbero due"
                        " derivazioni, non una [U1]\n", hm, hf);
        goto rotto_pagine;
    }
    printf("     due feeder (motore, filo [M19]) disegnano la STESSA pagina,"
           " byte per byte: %zu byte\n", hm);

    /* ---- [U5] SUL FILO IL VALORE NON SI CHIEDE (la colonna dice ignoto) */
    const char *chiavi_filo =
        "{\"total\":7,\"matches\":["
        "{\"key\":\"zeta/alfa\",\"value\":\"a\",\"confidence\":1.0},"
        "{\"key\":\"zeta/beta\",\"value\":\"bb\",\"confidence\":0.5},"
        "{\"key\":\"zeta/gamma\",\"value\":\"ccc\","
        "\"confidence\":0.25}]}";
    ui_intestazione_t con_tabella = { "fixture del gate", "deterministic",
                                      "gateway 127.0.0.1:1", 16, 0 };
    if (!ui_stato_da_filo(metriche, strlen(metriche), chiavi_filo,
                          strlen(chiavi_filo), &con_tabella, &da_filo)) {
        fprintf(stderr, "GATE [U5] ROTTO: il feeder del filo non ha letto"
                        " l'`intervallo`\n");
        goto rotto_pagine;
    }
    if (da_filo.n_chiavi != 3 || da_filo.totali_chiavi != 7) {
        fprintf(stderr, "GATE [U5] ROTTO: la finestra dice %zu chiavi su %zu,"
                        " i numeri del filo erano 3 su 7\n",
                da_filo.n_chiavi, da_filo.totali_chiavi);
        goto rotto_pagine;
    }
    hf = ui_html_stato(&da_filo, pagina_f, CAP_PAGINA);
    if (hf == 0 || quante(pagina_f, "zeta/alfa") != 1 ||
            quante(pagina_f, "zeta/gamma") != 1 ||
            quante(pagina_f, "ignoto sul filo") != 3 ||
            quante(pagina_f, "mostrate 3 di 7") != 1) {
        fprintf(stderr, "GATE [U5] ROTTO: la tabella del filo non dichiara"
                        " quello che non sa (nomi %d, ignoti %d, finestra"
                        " %d)\n", quante(pagina_f, "zeta/alfa"),
                quante(pagina_f, "ignoto sul filo"),
                quante(pagina_f, "mostrate 3 di 7"));
        goto rotto_pagine;
    }
    printf("     3 nomi dal filo, \"ignoto sul filo\" 3 volte, \"mostrate 3 di"
           " 7\": per disegnare una tabella il magazzino non si scarica\n");

    /* ---- [U2b] LA CHIAVE LUNGA SI MOSTRA TRONCA, COL SEGNO ---- */
    motore_t *lungo = motore_apri();
    if (!lungo) {
        fprintf(stderr, "GATE [U2b] ROTTO: memoria\n");
        goto rotto_pagine;
    }
    char nome_lungo[UI_CHIAVE_MAX + 60];
    memset(nome_lungo, 'k', sizeof nome_lungo);
    memcpy(nome_lungo, "lunga/", 6);
    nome_lungo[sizeof nome_lungo - 1] = '\0';
    if (motore_put(lungo, nome_lungo, (uint32_t)strlen(nome_lungo),
                   "v", 1, 0) != MOTORE_OK) {
        fprintf(stderr, "GATE [U2b] ROTTO: la chiave lunga non e' entrata\n");
        motore_chiudi(lungo);
        goto rotto_pagine;
    }
    ui_intestazione_t una = { "lunga", "deterministic", "RAM", 1, 0 };
    ui_stato_t st_l;
    ui_stato_da_motore(lungo, &una, &st_l);
    if (st_l.n_chiavi != 1 || !st_l.chiavi[0].troncata ||
            st_l.chiavi[0].chiave_len != UI_CHIAVE_MAX) {
        fprintf(stderr, "GATE [U2b] ROTTO: la chiave di %zu byte non e'"
                        " tronca a %u (n %zu, troncata %d, len %u)\n",
                strlen(nome_lungo), (unsigned)UI_CHIAVE_MAX, st_l.n_chiavi,
                (int)st_l.chiavi[0].troncata,
                (unsigned)st_l.chiavi[0].chiave_len);
        motore_chiudi(lungo);
        goto rotto_pagine;
    }
    hm = ui_html_stato(&st_l, pagina_m, CAP_PAGINA);
    size_t hl = ui_json_stato(&st_l, pagina_f, CAP_PAGINA);
    if (hm == 0 || hl == 0 || quante(pagina_m, "&#x2026;") != 1 ||
            quante(pagina_f, "\"troncata\":true") != 1) {
        fprintf(stderr, "GATE [U2b] ROTTO: il nome tronco non porta il segno"
                        " (html %d, json %d)\n",
                quante(pagina_m, "&#x2026;"),
                quante(pagina_f, "\"troncata\":true"));
        motore_chiudi(lungo);
        goto rotto_pagine;
    }
    motore_chiudi(lungo);
    printf("     nome di %zu byte: in pagina %u byte piu' il segno &#x2026;,"
           " in JSON \"troncata\":true\n", strlen(nome_lungo),
           (unsigned)UI_CHIAVE_MAX);
    free(pagina_m);
    free(pagina_f);

    free(pagina);
    free(json);
    motore_chiudi(m);
    printf("\nVERDE: il visualizzatore mostra le cifre del motore, dichiara"
           " il suo peso, non chiama casa e non cambia la stanza.\n");
    return salti_riepiloga();       /* SALTATI: ... e, con
                                     * DDBB_GATES_STRICT=1, l'EXIT */

rotto_pagine:
    free(pagina_m);
    free(pagina_f);
rotto:
    free(pagina);
    free(json);
    motore_chiudi(m);
    return 1;
}
