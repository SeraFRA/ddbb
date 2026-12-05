/*
 * ui.c — il rapporto statico del database. Capitolo 19, [U1]..[U4].
 *
 * COME E' FATTO, E PERCHE' COSI' POCCO
 *   Un solo scrittore (w_t) con capienza e "pieno" dichiarato: ogni byte
 *   che entra lo sa se c'e' posto, e chi chiama riceve 0 invece di una
 *   pagina mutilata in silenzio [U2]. Niente allocazioni, niente file
 *   temporanei, niente stringhe costruite a mano: il buffer lo da' il
 *   chiamante e la pagina o ci sta o non esce.
 *
 * COSA LA PAGINA NON FA
 *   Non legge l'orologio del sistema [U3]: mostra il TICK dell'arena, che
 *   e' quello del chiamante. Non calcola cifre: le prende da
 *   motore_metriche() e da motore_audit() [U1]. Non tocca il db: nessuna
 *   put, nessun del, nessuna compattazione, nessun lucchetto [I11].
 */

#include "ui.h"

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
    char     tmp[512];
    va_list  ap;
    va_start(ap, fmt);
    int n = vsnprintf(tmp, sizeof tmp, fmt, ap);
    va_end(ap);
    if (n < 0) {
        w->pieno = 1;
        return;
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

/* ------------------------------------------------------------- le chiavi */

/* le prime `quante` vive, in ordine di chiave: la finestra si chiede, non
 * si prende tutta [U2]. Il tetto superiore e' lo stesso idioma di casa
 * (quattro 0xFF coprono lo spazio delle chiavi ASCII). */
#define UI_CHIAVI_MAX 64

static size_t prime_vive(const motore_t *m, size_t quante,
                         motore_risposta_t voci[], size_t *totali)
{
    static const char coda[4] = { '\xFF', '\xFF', '\xFF', '\xFF' };
    if (quante > UI_CHIAVI_MAX)
        quante = UI_CHIAVI_MAX;
    return motore_intervallo((motore_t *)m, "", 0, coda, sizeof coda,
                             quante, voci, totali, NULL);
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

size_t ui_html(const motore_t *m, const ui_intestazione_t *in,
               char *out, size_t cap)
{
    if (!m || !out || cap < 512)
        return 0;

    motore_metriche_t v = { 0 };   /* se il motore e' nullo, zeri e non mondezza */
    motore_metriche(m, &v);
    size_t dichiarate = 0;
    size_t contate = motore_audit((motore_t *)m, &dichiarate);
    int coerente = (contate == dichiarate);

    w_t w = { out, cap, 0, 0 };
    char num[64];

    w_lit(&w, "<!DOCTYPE html>\n<html lang=\"it\"><head><meta charset=\"utf-8\">"
              "<meta name=\"viewport\" content=\"width=device-width,"
              "initial-scale=1\">");
    w_lit(&w, "<title>ddbb — ");
    w_testo_html(&w, in->titolo, strlen(in->titolo));
    w_lit(&w, "</title><style>");
    w_lit(&w, "*{box-sizing:border-box}"
              "body{margin:0;padding:24px;font:15px/1.5ui-monospace,"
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
              "min-width:220px;text-align:right}"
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
    w_testo_html(&w, in->titolo, strlen(in->titolo));
    w_lit(&w, " · modo <b>");
    w_testo_html(&w, in->modo, strlen(in->modo));
    w_lit(&w, "</b> · fonte ");
    w_testo_html(&w, in->fonte, strlen(in->fonte));
    w_fmt(&w, " · tick <b>%lu</b>", (unsigned long)v.tick);
    w_lit(&w, "</p>\n</header>\n");

    if (v.guasto)
        w_lit(&w, "<p class=\"ko\"><b>GUASTO DICHIARATO</b>: i derivati sono"
                  " stantii, l'arena e' verita' integra. Le cifre qui sotto"
                  " sono veterane, non bugie fresche.</p>\n");

    /* l'arena: quanto e' pieno il magazzino, col tetto accanto [U4] */
    double pct = v.capacita ? 100.0 * (double)v.usato / (double)v.capacita
                            : 0.0;
    const char *classe = pct >= 95.0 ? "pieno" : (pct >= 80.0 ? "caldo" : "");
    w_lit(&w, "<div class=\"barra\"><span>arena</span><div "
              "class=\"binario\"><div class=\"riempito ");
    w_lit(&w, classe);
    w_fmt(&w, "\" style=\"width:%.1f%%\"></div></div>", pct);
    w_fmt(&w, "<em>%zu / %zu byte (%.1f%%) · tetto %zu</em></div>\n",
          v.usato, v.capacita, pct, v.capacita_max);

    double spaz = v.usato ? 100.0 * (double)v.spazzatura / (double)v.usato
                          : 0.0;
    size_t lf_x10 = v.slot ? (size_t)(1000 * (v.entry + v.tomb) / v.slot / 10)
                           : 0;
    w_lit(&w, "<section class=\"carte\">\n");

    snprintf(num, sizeof num, "%zu", contate);
    html_carta(&w, "vive (contate)", num,
               coerente ? "coerente col contatore [I7]" : "DIVERGENTI [I7]");
    snprintf(num, sizeof num, "%zu", dichiarate);
    html_carta(&w, "vive (dichiarate)", num, "il contatore dell'arena");
    snprintf(num, sizeof num, "%zu", v.voci);
    html_carta(&w, "voci", num, "il derivato semantico");
    snprintf(num, sizeof num, "%.1f%%", spaz);
    html_carta(&w, "spazzatura", num, "byte morti non compattati");
    snprintf(num, sizeof num, "%zu / %zu", v.entry + v.tomb, v.slot);
    snprintf(num + strlen(num), sizeof num - strlen(num), " (LF %zu%%)", lf_x10);
    html_carta(&w, "slot", num, "il fattore di carico DICHIARATO: 70%");
    snprintf(num, sizeof num, "%zu", v.bloom_m);
    html_carta(&w, "bloom (bit)", num,
               v.voci ? "m/n dichiarato: si allarga da solo [I9]" : "vuoto");
    snprintf(num, sizeof num, "%llu",
             (unsigned long long)v.sonde_risparmiate);
    html_carta(&w, "sonde risparmiate", num, "i negativi che il bloom evita");
    snprintf(num, sizeof num, "%llu", (unsigned long long)v.scadute_batch);
    html_carta(&w, "scadute in blocco", num, "la ruota del tempo [I8]");
    snprintf(num, sizeof num, "%zu", v.recinto);
    html_carta(&w, "passi del recinto", num,
               v.ordinato_fino ? "ordine: fino a qui, verificato [I7]"
                               : "ordine: nessun confine ancora");
    w_lit(&w, "</section>\n");

    /* le chiavi: una FINESTRA dichiarata, non il magazzino [U2] */
    if (in->voci_tabella > 0) {
        motore_risposta_t voci[UI_CHIAVI_MAX];
        size_t totali = 0;
        size_t n = prime_vive(m, in->voci_tabella, voci, &totali);
        w_lit(&w, "<table><thead><tr><th>chiave</th><th>valore</th>"
                  "<th>confidenza</th></tr></thead><tbody>\n");
        for (size_t i = 0; i < n; i++) {
            w_lit(&w, "<tr><td>");
            w_testo_html(&w, (const char *)voci[i].chiave,
                         voci[i].chiave_len);
            w_fmt(&w, "</td><td class=\"num\">%lu byte</td>"
                      "<td class=\"num\">%.3f</td></tr>\n",
                  (unsigned long)voci[i].valore_len,
                  voci[i].confidenza);
        }
        w_lit(&w, "</tbody></table>\n");
        w_fmt(&w, "<p class=\"sub\">mostrate %zu di %zu chiavi vive "
                  "(la finestra e' dichiarata, non e' il magazzino)</p>\n",
              n, totali);
    }

    w_lit(&w, "<footer>L'orologio e' il TICK del chiamante [I8]: questa "
              "pagina non legge l'orologio del sistema, e non prende il "
              "lucchetto [I11] — e' una lastra, non un padrone.<br>"
              "Le cifre vengono da motore_metriche() e da motore_audit(): "
              "le stesse che stampa motore_statistiche [U1].</footer>\n");
    w_lit(&w, "</body></html>\n");
    w_byte(&w, '\0');
    return w.pieno ? 0 : w.pos - 1;
}

/* ---------------------------------------------------------------- JSON */

size_t ui_json(const motore_t *m, const ui_intestazione_t *in,
               char *out, size_t cap)
{
    if (!m || !out || cap < 256)
        return 0;

    motore_metriche_t v = { 0 };   /* se il motore e' nullo, zeri e non mondezza */
    motore_metriche(m, &v);
    size_t dichiarate = 0;
    size_t contate = motore_audit((motore_t *)m, &dichiarate);

    w_t w = { out, cap, 0, 0 };
    w_lit(&w, "{\"titolo\":\"");
    w_testo_json(&w, in->titolo, strlen(in->titolo));
    w_lit(&w, "\",\"modo\":\"");
    w_testo_json(&w, in->modo, strlen(in->modo));
    w_lit(&w, "\",\"fonte\":\"");
    w_testo_json(&w, in->fonte, strlen(in->fonte));
    w_fmt(&w, "\",\"tick\":%lu,\"guasto\":%s",
          (unsigned long)v.tick, v.guasto ? "true" : "false");
    w_fmt(&w, ",\"arena\":{\"usato\":%zu,\"capacita\":%zu,"
              "\"capacita_max\":%zu,\"spazzatura\":%zu}",
          v.usato, v.capacita, v.capacita_max, v.spazzatura);
    w_fmt(&w, ",\"vive\":{\"contate\":%zu,\"dichiarate\":%zu,"
              "\"coerente\":%s}", contate, dichiarate,
          contate == dichiarate ? "true" : "false");
    w_fmt(&w, ",\"voci\":%zu", v.voci);
    w_fmt(&w, ",\"slot\":{\"totale\":%zu,\"entry\":%zu,\"tomb\":%zu,"
              "\"load_factor_x10\":%zu}", v.slot, v.entry, v.tomb,
          v.load_factor_x10);
    w_fmt(&w, ",\"bloom\":{\"bit\":%zu,\"sonde_risparmiate\":%llu}",
          v.bloom_m, (unsigned long long)v.sonde_risparmiate);
    w_fmt(&w, ",\"tempo\":{\"scadute_batch\":%llu}",
          (unsigned long long)v.scadute_batch);
    w_fmt(&w, ",\"ordine\":{\"fino\":%zu,\"recinto\":%zu}",
          v.ordinato_fino, v.recinto);

    if (in->voci_tabella > 0) {
        motore_risposta_t voci[UI_CHIAVI_MAX];
        size_t totali = 0;
        size_t n = prime_vive(m, in->voci_tabella, voci, &totali);
        w_fmt(&w, ",\"chiavi\":{\"mostrate\":%zu,\"totali\":%zu,\"voci\":[",
              n, totali);
        for (size_t i = 0; i < n; i++) {
            if (i)
                w_byte(&w, ',');
            w_lit(&w, "{\"chiave\":\"");
            w_testo_json(&w, (const char *)voci[i].chiave,
                         voci[i].chiave_len);
            w_fmt(&w, "\",\"valore_byte\":%lu,\"confidenza\":%.3f}",
                  (unsigned long)voci[i].valore_len, voci[i].confidenza);
        }
        w_lit(&w, "]}");
    }
    w_byte(&w, '}');
    w_byte(&w, '\0');
    return w.pieno ? 0 : w.pos - 1;
}
