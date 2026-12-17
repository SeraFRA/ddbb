/*
 * ui.c — il disegno del database. Capitolo 19, [U1]..[U6].
 *
 * COME E' FATTO, E PERCHE' COSI' POCCO
 *   Un solo scrittore (w_t) con capienza e "pieno" dichiarato: ogni byte
 *   che entra sa se c'e' posto, e chi chiama riceve 0 invece di una
 *   pagina mutilata in silenzio [U2]. Niente allocazioni nel renderer,
 *   niente file temporanei, niente stringhe costruite a mano.
 *
 * DUE FEEDER, UN DISEGNO
 *   `ui_stato_da_motore` legge l'arena con motore_metriche + motore_audit;
 *   `ui_stato_da_filo` legge lo stesso contenuto dal JSON del verbo
 *   `metriche` [M19] + `intervallo`. Da li' in poi il codice e' UNO: se il
 *   disegno avesse una copia per il vivo e una per lo statico, la seconda
 *   invecchierebbe — e nessuno se ne accorgerebbe finche' non mentono in
 *   due modi diversi.
 *
 *   I NOMI DELLE CHIAVI SI COPIANO in un'arena di lunghezza fissa dentro
 *   lo stato. Due ragioni, entrambe contrattuali: le chiavi dell'arena del
 *   motore non sono NUL-terminate (hanno la loro lunghezza), e quelle del
 *   filo vivono dentro un JSON che sparisce alla fine del parse. Copiare
 *   taglia la terza via — i puntatori morti — che e' la peggiore.
 */

#include "ui.h"

#include "json.h"
#include "filo.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

/* ------------------------------------------------------------ lo scrittore */

typedef struct {
    char  *out;
    size_t cap, pos;
    int    pieno;
} w_t;

static void w_byte(w_t *w, char c)
{
    if (w->pos + 1 >= w->cap) {          /* un byte per il '\0' finale */
        w->pieno = 1;
        return;
    }
    w->out[w->pos++] = c;
}

static void w_lit(w_t *w, const char *s)
{
    while (*s)
        w_byte(w, *s++);
}

static void w_fmt(w_t *w, const char *fmt, ...)
{
    char    tmp[512];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(tmp, sizeof tmp, fmt, ap);
    va_end(ap);
    if (n < 0) {
        w->pieno = 1;
        return;
    }
    if ((size_t)n >= sizeof tmp) {
        /* il "vorrei" era piu' lungo del "posso": si scrive il pezzo che
         * c'e' e si DICHIARA il taglio [U2]. Nessun formato di oggi arriva
         * a 512 byte (numeri ed etichette corte), ma un `%s` lungo domani
         * troncherebbe in silenzio. */
        w->pieno = 1;
        n = (int)sizeof tmp - 1;
    }
    for (int i = 0; i < n && tmp[i]; i++)
        w_byte(w, tmp[i]);
}

/* il testo che viene dall'utente (chiavi): si scrive, non si interpreta */
static void w_testo_html(w_t *w, const char *s, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        switch (c) {
        case '&':  w_lit(w, "&amp;");  break;
        case '<':  w_lit(w, "&lt;");   break;
        case '>':  w_lit(w, "&gt;");   break;
        case '"':  w_lit(w, "&quot;"); break;
        case '\'': w_lit(w, "&#39;");  break;
        default:
            if (c >= 0x20 && c < 0x7F)
                w_byte(w, (char)c);
            else
                w_fmt(w, "&#x%02X;", (unsigned)c);
        }
    }
}

static void w_testo_json(w_t *w, const char *s, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c == '"' || c == '\\')
            w_fmt(w, "\\%c", (char)c);
        else if (c < 0x20)
            w_fmt(w, "\\u%04x", (unsigned)c);
        else
            w_byte(w, (char)c);
    }
}

/* ------------------------------------------------------------ i nomi */

/* copia un nome nell'arena dello stato, dichiarando il troncato [U2] */
static void nome_copia(ui_stato_t *st, size_t i, const char *s, size_t n)
{
    ui_voce_t *v = &st->chiavi[i];
    v->off = (uint32_t)st->testi_usati;
    v->troncata = 0;
    if (n > UI_CHIAVE_MAX) {
        n = UI_CHIAVE_MAX;
        v->troncata = 1;
    }
    size_t posto = UI_TESTI_MAX - st->testi_usati;
    if (n > posto) {
        n = posto;
        v->troncata = 1;
    }
    if (n) {
        memcpy(st->testi + st->testi_usati, s, (size_t)n);
        st->testi_usati += n;
    }
    v->chiave_len = (uint32_t)n;
    st->n_chiavi = i + 1;
}

/* ------------------------------------------------------------- i feeders */

/* le prime `quante` vive, in ordine di chiave: la finestra si chiede, non
 * si prende tutta [U2]. Il tetto superiore e' lo stesso idioma di casa
 * (quattro 0xFF coprono lo spazio delle chiavi ASCII). */
static void prime_vive(const motore_t *m, size_t quante, ui_stato_t *st)
{
    static const char coda[4] = { '\xFF', '\xFF', '\xFF', '\xFF' };
    motore_risposta_t voci[UI_CHIAVI_MAX];
    if (quante > UI_CHIAVI_MAX)
        quante = UI_CHIAVI_MAX;
    size_t totali = 0;
    (void)motore_intervallo((motore_t *)m, "", 0, coda, sizeof coda,
                            quante, voci, &totali, NULL);
    st->totali_chiavi = totali;
    size_t n = totali < quante ? totali : quante;   /* quante ce ne stanno  */
    for (size_t i = 0; i < n; i++) {
        st->chiavi[i].valore_byte = voci[i].valore_len;
        st->chiavi[i].confidenza = voci[i].confidenza;
        st->n_chiavi = i;                            /* lo scrive nome_copia */
        nome_copia(st, i, (const char *)voci[i].chiave, voci[i].chiave_len);
    }
}

void ui_stato_da_motore(const motore_t *m, const ui_intestazione_t *in,
                        ui_stato_t *out)
{
    memset(out, 0, sizeof *out);
    out->titolo = in->titolo;
    out->modo = in->modo;
    out->fonte = in->fonte;
    out->ogni = in->ogni;
    motore_metriche(m, &out->m);
    size_t dichiarate = 0;
    out->contate = motore_audit((motore_t *)m, &dichiarate);
    out->coerente = (out->contate == dichiarate);
    out->m.vive = dichiarate;
    if (in->voci_tabella > 0)
        prime_vive(m, in->voci_tabella, out);
}

/* un numero dal JSON: 0 se manca (un campo assente e' zero, e la pagina
 * lo mostra come zero — non lo inventa) */
static size_t num_da(const jval_t *o, const char *chiave)
{
    double v = json_num(json_get(o, chiave), NULL);
    return v > 0 ? (size_t)v : 0;
}

/* lo zero che serve a `vive.dichiarate`: puo' essere zero davvero */
static size_t num_zero(const jval_t *o, const char *chiave)
{
    int ok = 0;
    double v = json_num(json_get(o, chiave), &ok);
    return ok && v > 0 ? (size_t)v : 0;
}

/* un verdetto dal JSON: il filo manda `true`/`false` (J_BOOL), e json_num
 * su un booleano risponde zero — che qui sarebbe "contratto rotto" per
 * sbaglio. Il booleano si legge come booleano; i numeri restano numeri. */
static int vero(const jval_t *o, const char *chiave)
{
    const jval_t *v = json_get(o, chiave);
    if (!v)
        return 0;
    if (v->tipo == J_BOOL)
        return v->booleano != 0;
    int ok = 0;
    double d = json_num(v, &ok);
    return ok && d != 0.0;
}

int ui_stato_da_filo(const char *metriche, size_t metriche_len,
                     const char *chiavi, size_t chiavi_len,
                     const ui_intestazione_t *in, ui_stato_t *out)
{
    memset(out, 0, sizeof *out);
    out->titolo = in->titolo;
    out->modo = in->modo;
    out->fonte = in->fonte;
    out->ogni = in->ogni;

    jval_t *radice = json_parse(metriche, metriche_len);
    if (!radice)
        return 0;
    const jval_t *arena = json_get(radice, FILO_K_ARENA);
    const jval_t *vive = json_get(radice, FILO_K_LIVE);
    const jval_t *slot = json_get(radice, FILO_K_SLOTS);
    const jval_t *bloom = json_get(radice, FILO_K_BLOOM);
    const jval_t *tempo = json_get(radice, FILO_K_TIME);
    const jval_t *ordine = json_get(radice, FILO_K_ORDER);
    if (!arena || !vive || !slot || !bloom || !tempo || !ordine) {
        json_libera(radice);   /* non e' il JSON di [M19]: non si disegna */
        return 0;
    }
    out->m.usato = num_da(arena, FILO_K_USED);
    out->m.capacita = num_da(arena, FILO_K_CAPACITY);
    out->m.capacita_max = num_da(arena, FILO_K_CAPACITY_MAX);
    out->m.spazzatura = num_da(arena, FILO_K_GARBAGE);
    out->contate = num_da(vive, FILO_K_COUNTED);
    out->m.vive = num_zero(vive, FILO_K_DECLARED);
    out->coerente = vero(vive, FILO_K_COHERENT);
    out->m.voci = num_da(radice, FILO_K_ENTRIES);
    out->m.entry = num_da(slot, FILO_K_ENTRY);
    out->m.tomb = num_da(slot, FILO_K_TOMBSTONES);
    out->m.slot = num_da(slot, FILO_K_TOTAL);
    out->m.load_factor_x10 = num_da(slot, FILO_K_LOAD_X10);
    out->m.bloom_m = num_da(bloom, FILO_K_BITS);
    out->m.sonde_risparmiate = (uint64_t)num_da(bloom, FILO_K_PROBES_SAVED);
    out->m.scadute_batch = (uint64_t)num_da(tempo, FILO_K_EXPIRED_BATCH);
    out->m.ordinato_fino = num_da(ordine, FILO_K_SORTED_UNTIL);
    out->m.recinto = num_da(ordine, FILO_K_FENCE);
    out->m.tick = (uint32_t)num_da(radice, FILO_K_TICK);
    out->m.guasto = vero(radice, FILO_K_FAULT);

    if (chiavi && chiavi_len) {
        jval_t *elenco = json_parse(chiavi, chiavi_len);
        if (elenco) {
            const jval_t *trovate = json_get(elenco, FILO_K_MATCHES);
            out->totali_chiavi = num_da(elenco, FILO_K_TOTAL);
            for (size_t i = 0; trovate && trovate->tipo == J_ARR &&
                               i < UI_CHIAVI_MAX && i < trovate->n; i++) {
                const jval_t *voce = trovate->figli[i];
                size_t kl = 0;
                const char *k = json_str(json_get(voce, FILO_K_KEY), &kl);
                if (!k)
                    continue;
                out->chiavi[out->n_chiavi].valore_byte = UI_VALORE_IGNOTO;
                out->chiavi[out->n_chiavi].confidenza =
                    json_num(json_get(voce, FILO_K_CONFIDENCE), NULL);
                nome_copia(out, out->n_chiavi, k, kl);
            }
            json_libera(elenco);
        }
    }
    json_libera(radice);
    return 1;
}

/* ---------------------------------------------------------------- HTML */

static void html_carta(w_t *w, const char *nome, const char *valore,
                       const char *soglia)
{
    w_lit(w, "<div class=\"carta\"><span class=\"nome\">");
    w_lit(w, nome);
    w_lit(w, "</span><span class=\"valore\">");
    w_lit(w, valore);
    w_lit(w, "</span><span class=\"soglia\">");
    w_lit(w, soglia ? soglia : "");
    w_lit(w, "</span></div>\n");
}

size_t ui_html_stato(const ui_stato_t *st, char *out, size_t cap)
{
    if (!st || !out || cap < 1024)
        return 0;

    w_t  w = { out, cap, 0, 0 };
    char num[80];

    w_lit(&w, "<!DOCTYPE html>\n<html lang=\"it\"><head><meta charset=\"utf-8\">"
              "<meta name=\"viewport\" content=\"width=device-width,"
              "initial-scale=1\">");
    if (st->ogni > 0)                     /* [U6] la cadenza e' del chiamante */
        w_fmt(&w, "<meta http-equiv=\"refresh\" content=\"%zu\">", st->ogni);
    w_lit(&w, "<title>ddbb — ");
    w_testo_html(&w, st->titolo, strlen(st->titolo));
    w_lit(&w, "</title><style>");
    w_lit(&w, "*{box-sizing:border-box}"
              "body{margin:0;padding:24px;font:15px/1.5 ui-monospace,"
              "SFMono-Regular,Menlo,Consolas,monospace;background:#0f1115;"
              "color:#e6e6e6}"
              "header{border-bottom:1px solid #2a2f3a;padding-bottom:12px;"
              "margin-bottom:20px}"
              "h1{margin:0 0 4px;font-size:20px;letter-spacing:.5px}"
              "h1 span{color:#7c8798;font-weight:400}"
              ".sub{margin:0;color:#98a2b3;font-size:13px}"
              ".sub b{color:#e6e6e6}"
              ".barra{display:flex;align-items:center;gap:10px;margin:10px 0}"
              ".barra .binario{flex:1;height:14px;background:#1b2030;"
              "border-radius:7px;overflow:hidden}"
              ".barra .riempito{height:100%;background:#3b82f6}"
              ".barra .riempito.caldo{background:#f59e0b}"
              ".barra .riempito.pieno{background:#ef4444}"
              ".barra em{color:#98a2b3;font-style:normal;font-size:12px;"
              "min-width:240px;text-align:right}"
              ".carte{display:grid;grid-template-columns:repeat(auto-fit,"
              "minmax(190px,1fr));gap:10px;margin:18px 0 22px}"
              ".carta{background:#161a22;border:1px solid #232936;"
              "border-radius:8px;padding:10px 12px;display:flex;"
              "flex-direction:column;gap:2px}"
              ".carta .nome{color:#98a2b3;font-size:12px;text-transform:"
              "uppercase;letter-spacing:.6px}"
              ".carta .valore{font-size:19px}"
              ".carta .soglia{color:#6b7686;font-size:11px}"
              ".ok{color:#34d399}.ko{color:#f87171}"
              "table{width:100%;border-collapse:collapse;font-size:13px}"
              "th,td{text-align:left;padding:5px 8px;"
              "border-bottom:1px solid #1e232d}"
              "th{color:#98a2b3;font-weight:500;font-size:11px;"
              "text-transform:uppercase;letter-spacing:.6px}"
              "td.num{text-align:right;color:#98a2b3}"
              "footer{margin-top:22px;color:#6b7686;font-size:12px;"
              "border-top:1px solid #2a2f3a;padding-top:12px}");
    w_lit(&w, "</style></head><body>\n<header>\n<h1>ddbb <span>— la lastra"
              " sul banco</span></h1>\n<p class=\"sub\">");
    w_testo_html(&w, st->titolo, strlen(st->titolo));
    w_lit(&w, " · modo <b>");
    w_testo_html(&w, st->modo, strlen(st->modo));
    w_lit(&w, "</b> · fonte ");
    w_testo_html(&w, st->fonte, strlen(st->fonte));
    w_fmt(&w, " · tick <b>%lu</b>", (unsigned long)st->m.tick);
    if (st->ogni > 0)
        w_fmt(&w, " · ricarica ogni <b>%zu s</b>", st->ogni);
    w_lit(&w, "</p>\n</header>\n");

    if (st->m.guasto)
        w_lit(&w, "<p class=\"ko\"><b>GUASTO DICHIARATO</b>: i derivati sono"
                  " stantii, l'arena e' verita' integra. Le cifre qui sotto"
                  " sono veterane, non bugie fresche.</p>\n");

    /* l'arena: quanto e' pieno il magazzino, col tetto accanto [U4] */
    double pct = st->m.capacita
                     ? 100.0 * (double)st->m.usato / (double)st->m.capacita
                     : 0.0;
    const char *classe = pct >= 95.0 ? "pieno" : (pct >= 80.0 ? "caldo" : "");
    w_lit(&w, "<div class=\"barra\"><span>arena</span><div "
              "class=\"binario\"><div class=\"riempito ");
    w_lit(&w, classe);
    w_fmt(&w, "\" style=\"width:%.1f%%\"></div></div>", pct);
    w_fmt(&w, "<em>%zu / %zu byte (%.1f%%) · tetto %zu</em></div>\n",
          st->m.usato, st->m.capacita, pct, st->m.capacita_max);

    double spaz = st->m.usato
                      ? 100.0 * (double)st->m.spazzatura / (double)st->m.usato
                      : 0.0;
    w_lit(&w, "<section class=\"carte\">\n");

    snprintf(num, sizeof num, "%zu", st->contate);
    html_carta(&w, "vive (contate)", num,
               st->coerente ? "coerente col contatore [I7]"
                            : "DIVERGENTI: contratto rotto [I7]");
    snprintf(num, sizeof num, "%zu", st->m.vive);
    html_carta(&w, "vive (dichiarate)", num, "il contatore dell'arena");
    snprintf(num, sizeof num, "%zu", st->m.voci);
    html_carta(&w, "voci", num, "il derivato semantico");
    snprintf(num, sizeof num, "%.1f%%", spaz);
    html_carta(&w, "spazzatura", num, "byte morti non compattati");
    snprintf(num, sizeof num, "%zu / %zu", st->m.entry + st->m.tomb,
             st->m.slot);
    html_carta(&w, "slot usati", num, "il fattore di carico dichiarato: 70%");
    snprintf(num, sizeof num, "%zu", st->m.bloom_m);
    html_carta(&w, "bloom (bit)", num,
               st->m.voci ? "m/n dichiarato: si allarga da solo [I9]"
                          : "vuoto: nessun negativo da evitare");
    snprintf(num, sizeof num, "%llu",
             (unsigned long long)st->m.sonde_risparmiate);
    html_carta(&w, "sonde risparmiate", num, "i negativi che il bloom evita");
    snprintf(num, sizeof num, "%llu",
             (unsigned long long)st->m.scadute_batch);
    html_carta(&w, "scadute in blocco", num, "la ruota del tempo [I8]");
    snprintf(num, sizeof num, "%zu", st->m.recinto);
    html_carta(&w, "passi del recinto", num,
               st->m.ordinato_fino ? "ordine: fino a qui, verificato [I7]"
                                   : "ordine: nessun confine ancora");
    w_lit(&w, "</section>\n");

    /* le chiavi: una FINESTRA dichiarata, non il magazzino [U2] */
    if (st->n_chiavi > 0) {
        w_lit(&w, "<table><thead><tr><th>chiave</th><th>valore</th>"
                  "<th>confidenza</th></tr></thead><tbody>\n");
        for (size_t i = 0; i < st->n_chiavi; i++) {
            const ui_voce_t *v = &st->chiavi[i];
            w_lit(&w, "<tr><td>");
            w_testo_html(&w, st->testi + v->off, v->chiave_len);
            if (v->troncata)
                w_lit(&w, "&#x2026;");
            if (v->valore_byte == UI_VALORE_IGNOTO)
                w_lit(&w, "</td><td class=\"num\">ignoto sul filo</td>");
            else
                w_fmt(&w, "</td><td class=\"num\">%lu byte</td>",
                      (unsigned long)v->valore_byte);
            w_fmt(&w, "<td class=\"num\">%.3f</td></tr>\n", v->confidenza);
        }
        w_lit(&w, "</tbody></table>\n");
        w_fmt(&w, "<p class=\"sub\">mostrate %zu di %zu chiavi vive"
                  " (la finestra e' dichiarata, non e' il magazzino)</p>\n",
              st->n_chiavi, st->totali_chiavi);
    }

    w_lit(&w, "<footer>L'orologio e' il TICK del chiamante [I8]: questa"
              " pagina non legge l'orologio del sistema, e non prende il"
              " lucchetto [I11] — e' una lastra, non un padrone.<br>"
              "Le cifre vengono dalla stessa derivazione di"
              " motore_statistiche [U1]: in-process da motore_metriche(),"
              " dal vivo dal verbo `metriche` [M19].</footer>\n");
    w_lit(&w, "</body></html>\n");
    w_byte(&w, '\0');
    return w.pieno ? 0 : w.pos - 1;
}

size_t ui_html(const motore_t *m, const ui_intestazione_t *in,
               char *out, size_t cap)
{
    ui_stato_t st;
    ui_stato_da_motore(m, in, &st);
    return ui_html_stato(&st, out, cap);
}

/* ---------------------------------------------------------------- JSON */

size_t ui_json_stato(const ui_stato_t *st, char *out, size_t cap)
{
    if (!st || !out || cap < 256)
        return 0;

    w_t w = { out, cap, 0, 0 };
    w_lit(&w, "{\"titolo\":\"");
    w_testo_json(&w, st->titolo, strlen(st->titolo));
    w_lit(&w, "\",\"modo\":\"");
    w_testo_json(&w, st->modo, strlen(st->modo));
    w_lit(&w, "\",\"fonte\":\"");
    w_testo_json(&w, st->fonte, strlen(st->fonte));
    w_fmt(&w, "\",\"tick\":%lu,\"guasto\":%s",
          (unsigned long)st->m.tick, st->m.guasto ? "true" : "false");
    w_fmt(&w, ",\"arena\":{\"usato\":%zu,\"capacita\":%zu,"
              "\"capacita_max\":%zu,\"spazzatura\":%zu}",
          st->m.usato, st->m.capacita, st->m.capacita_max, st->m.spazzatura);
    w_fmt(&w, ",\"vive\":{\"contate\":%zu,\"dichiarate\":%zu,"
              "\"coerente\":%s}", st->contate, st->m.vive,
          st->coerente ? "true" : "false");
    w_fmt(&w, ",\"voci\":%zu", st->m.voci);
    w_fmt(&w, ",\"slot\":{\"totale\":%zu,\"entry\":%zu,\"tomb\":%zu,"
              "\"load_factor_x10\":%zu}", st->m.slot, st->m.entry, st->m.tomb,
          st->m.load_factor_x10);
    w_fmt(&w, ",\"bloom\":{\"bit\":%zu,\"sonde_risparmiate\":%llu}",
          st->m.bloom_m, (unsigned long long)st->m.sonde_risparmiate);
    w_fmt(&w, ",\"tempo\":{\"scadute_batch\":%llu}",
          (unsigned long long)st->m.scadute_batch);
    w_fmt(&w, ",\"ordine\":{\"fino\":%zu,\"recinto\":%zu}",
          st->m.ordinato_fino, st->m.recinto);
    if (st->n_chiavi > 0) {
        w_fmt(&w, ",\"chiavi\":{\"mostrate\":%zu,\"totali\":%zu,\"voci\":[",
              st->n_chiavi, st->totali_chiavi);
        for (size_t i = 0; i < st->n_chiavi; i++) {
            const ui_voce_t *v = &st->chiavi[i];
            if (i)
                w_byte(&w, ',');
            w_lit(&w, "{\"chiave\":\"");
            w_testo_json(&w, st->testi + v->off, v->chiave_len);
            w_fmt(&w, "\",\"troncata\":%s,\"valore_byte\":",
                  v->troncata ? "true" : "false");
            if (v->valore_byte == UI_VALORE_IGNOTO)
                w_lit(&w, "null");
            else
                w_fmt(&w, "%lu", (unsigned long)v->valore_byte);
            w_fmt(&w, ",\"confidenza\":%.3f}", v->confidenza);
        }
        w_lit(&w, "]}");
    }
    w_byte(&w, '}');
    w_byte(&w, '\0');
    return w.pieno ? 0 : w.pos - 1;
}

size_t ui_json(const motore_t *m, const ui_intestazione_t *in,
               char *out, size_t cap)
{
    ui_stato_t st;
    ui_stato_da_motore(m, in, &st);
    return ui_json_stato(&st, out, cap);
}
