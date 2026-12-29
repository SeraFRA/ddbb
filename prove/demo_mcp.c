/*
 * demo_mcp.c — il banco di prova del layer MCP (capitolo 11).
 *
 * Non e' una demo: ogni regola del contratto [M1]..[M11] ha un gate
 * con soglia numerata, e un gate che salta ferma tutto con EXIT!=0.
 * Il banco chiama il NUCLEO in process [M9]: niente pipe, niente
 * "forse funziona" — ogni risposta torna indietro dallo stesso filo
 * JSON che userebbe un client vero, e viene verificata col solo
 * parser che il filo merita (json.c: una fonte di verita').
 *
 *   GATE [M1]  initialize: spec pinnata 2025-06-18; metodo sconosciuto
 *              -> -32601; JSON rotto -> -32700; tool sconosciuto
 *              -> -32602; notifica -> nessuna risposta
 *   GATE [M2]  chiedi/intervallo tornano il VALORE, mai solo chiavi;
 *              intervallo torna il batch + il totale
 *   GATE [M3]  ogni risposta di get/chiedi/intervallo porta la
 *              confidenza (1.0 l'esatto, (0,1] il refuso)
 *   GATE [M4]  get miss -> null, non un errore
 *   GATE [M5]  presente batch: N chiavi -> N verdetti, le vive TUTTE
 *              a 1 (zero falsi negativi [I9])
 *   GATE [M6]  TTL: put+avanza+get senza orologio da muro
 *   GATE [M7]  audit: vive == contatore indipendente del banco,
 *              coerente == true
 *   GATE [M8]  le description dichiarano i limiti (SINTATTICA,
 *              "certamente", il forse del bloom); il catalogo del
 *              modo di casa (deterministico) e' di QUINDICI verbi,
 *              e l'assenza di giudica e' un'affermazione come la
 *              presenza [S7]
 *   GATE [M9]  la put che il motore rifiuta non risorge: la
 *              compensazione WAL non risponde per lui, la viva
 *              resta viva
 *   GATE [M10] i numeri sporchi (ttl/k: frazioni, negativi, 1e999)
 *              si rifiutano col codice -32602, non si troncano
 *   GATE [M11] il non-finito non sale sul filo: jbuf_num rifiuta
 *              inf/nan, il round-trip di 1e999 muore ad alta voce
 *   GATE [M12] sbircia (capitolo 15): anteprima bounded 128/3584 col
 *              troncato DICHIARATO e byte_totali esatti, payload
 *              < 400 byte (la get cieca e' impossibile per
 *              contratto); byte_max 4096 -> valore intero, troncato
 *              falso; il default senza byte_max e' 128
 *   GATE [M13] il budget byte_max su chiedi/intervallo: payload
 *              <= cap con omissioni/troncamenti dichiarati (omessi,
 *              troncato per voce); budget largo = identico a oggi
 *   GATE [M14] il parsing indulgente SOLO semantico: l'errore che
 *              insegna nomina l'argomento e RIMANDA il valore (k
 *              2.5); il required mancante lo nomina (chiave); chi
 *              manca prende il default, la sintassi resta severa
 *              (il JSON rotto e' il gate [M1], e non si tocca)
 *   GATE [M15] tutto_di (capitolo 15): UNA risposta con valore,
 *              byte_totali, troncato, scadenza assoluta (1010 col
 *              clock a 1000 e ttl 10) e i vicini del namespace
 *              (solo i nomi, la forestiera esclusa, totale 4);
 *              byte_max taglia e dichiara; il cap dei vicini non
 *              mente sul totale; chiave assente -> null
 *   GATE [M16] la ricerca permissiva (capitolo 16): i tre fallimenti
 *              MISURATI in gBench fase 2 — query "aws" ->
 *              secrets/password-aws in testa, "password-grafana" e
 *              "grafana" -> secrets/password-grafana — con posizione
 *              in classifica e confidenza dichiarata (>= 0.90 in
 *              testa, mai 1.0); namespace omesso, refuso di un
 *              carattere tollerato con confidenza PIU' BASSA, query
 *              che non c'e' -> array vuoto (silenzio scelto); N e
 *              byte_max rispettati (omessi dichiarati)
 *   GATE [M17] il profilo small (capitolo 16): tools/list elenca
 *              ESATTAMENTE 3 verbi coi nomi esatti (cerca, apri,
 *              ricorda); il verbo escluso risponde l'errore che
 *              INSEGNA e nomina il gemello giusto (get -> apri,
 *              chiedi -> cerca, put -> ricorda, salva -> profilo
 *              pieno); ricorda/apri/cerca funzionano davvero nel
 *              profilo
 *   GATE [M18] il pacco del braccio prefill (capitolo 12, la
 *              decisione relativa [P12]): sul turno che nomina il
 *              servizio la chiave giusta e' fra le voci col suo
 *              valore e la confidenza DICHIARATA (0 < c < 1, mai
 *              1.0); sul turno estraneo voci VUOTE e byte 0 (il
 *              silenzio e' il risultato); byte_max piccolo -> il
 *              payload intero sta nel budget col troncato SEMPRE
 *              scritto e il taglio per voce dichiarato (troncato +
 *              byte_totali); traccia mancante -> l'errore che la
 *              nomina, byte_max fuori range -> l'errore che rimanda
 *              il valore; con UNA sola chiave viva la quota vale
 *              1.000 per costruzione, e il limite e' provato
 *   GATE [S7]  il MODO del db (capitolo 18), tre promesse su un
 *              interruttore solo: alla nascita deterministico
 *              (quattordici verbi, initialize lo dichiara); in
 *              deterministico la cerca torna l'array di sempre,
 *              giudica e modo=addestrata sono due ERRORI CHE
 *              INSEGNANO il modo giusto; passando ad addestrata (a
 *              db vivo) la risposta e' sempre l'oggetto con modo_db,
 *              cinque giudizi portano la chiave giudicata in testa
 *              con confidenza 0.950 contro 0.930 esatta, e
 *              modo=esatta resta la via di fuga (ordine freddo);
 *              tornando al deterministico il fattore e' INERTE
 *              (classifica fredda per uguaglianza) mentre dimentica
 *              resta servito; in small tre verbi e il giudizio manda
 *              al modo addestrata; mcp_modo_imposta(7) -> -1 e lo
 *              stato non si muove
 *   GATE [I11] il secondo opener dello stesso db cade ad alta voce;
 *              la sua caduta non acceca il primo; chiuso il primo,
 *              il secondo ci riesce (il caso due-processi lo prova
 *              la CI, con due server veri)
 *   GATE [MISURA] p99 di ogni tool sotto il tetto di complessita';
 *              risposta media sotto il tetto di byte (i token si
 *              pagano in contesto)
 *   GATE [M21] gli alias: il canonico e' il nome inglese, e i nomi
 *              (search/cerca, open/apri), con la risposta IDENTICA byte
 *              per byte; un alias che porta a un verbo escluso eredita
 *              l'errore che insegna (write -> remember in small); un
 *              nome inglese inventato resta -32602; tools/list non
 *              annuncia nessun alias (tre voci in small, sempre tre)
 *   GATE [M23] il nome del salva: senza `nome` scrive il file che il
 *              server POSSIEDE (non la cwd del processo), taglia il WAL
 *              [W5] e il dato si rilegge dopo la riapertura; un nome
 *              relativo si risolve accanto al db; un db in memoria senza
 *              nome riceve l'errore che insegna
 *   GATE [I13] come_vive: la carta d'identita' di una chiave. Viva:
 *              byte.record == 24 + chiave + valore, dove dichiarato,
 *              bloom vero, scadenza 0 col ttl 0 e nato+ttl col ttl
 *              (1010 col clock a 1000 e ttl 10). Assente: stato
 *              "absent" e nessun byte inventato. Cancellata: torna
 *              "absent" (nessuna resurrezione). READ-ONLY: due
 *              chiamate non muovono tick, vive contate ne'
 *              sonde_risparmiate (la diagnosi non falsa la misura)
 *
 * La MISURA (il capitolo vive anche qui): latenza per tool al p50/p99
 * in MICROSECONDI lato motore, byte medi per risposta (proxy token:
 * byte/4), round-trip per compito tipico. Il confronto onesto: una
 * chiamata LLM costa 10^2..10^3 ms di generazione — il motore sta
 * sotto la soglia di millisecondo, quindi il costo di OGNI compito e'
 * il giro, e il layer lo minimizza (un compito = una chiamata).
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
#endif

#include "motore.h"
#include "mcp_server.h"
#include "json.h"
#include "banchi.h"             /* i salti si dichiarano, si contano, e
                                 * con DDBB_GATES_STRICT=1 fanno rosso
                                 * il banco (una fonte sola) */

#define N_CHIAVI   2000
#define N_REFUSI   200
#define N_BATCH     200

static uint64_t chiamate = 0;   /* il conto indipendente del banco    */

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
    return ts.tv_sec * 1e6 + ts.tv_nsec / 1e3;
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

static double percentile(const double *ordinato, size_t n, double q)
{
    size_t i = (size_t)(q * (double)(n - 1) + 0.5);
    if (i >= n)
        i = n - 1;
    return ordinato[i];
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

/* ------------------------------------------------- il filo del banco */

/* una richiesta grezza: ritorna la risposta (NULL = notifica) */
static char *grezzo(mcp_t *s, const char *req, size_t *risposta_len)
{
    char *r = NULL;
    size_t rl = 0;
    chiamate++;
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

/* il payload di tools/call: il JSON dentro il testo del content */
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

static int codice_errore(jval_t *risp)
{
    int valido = 0;
    double c = json_num(json_get(json_get(risp, "error"), "code"), &valido);
    return valido ? (int)c : 0;
}

/* una chiamata di tool: ritorna il payload, dichiara l'errore */
static jval_t *tool_e(mcp_t *s, const char *nome, const char *args,
                      int *is_error)
{
    char req[4096];
    snprintf(req, sizeof req,
             "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\","
             "\"params\":{\"name\":\"%s\",\"arguments\":%s}}",
             nome, args);
    jval_t *risp = chiama(s, req);
    const jval_t *ie = json_get(json_get(risp, "result"), "isError");
    if (is_error)
        *is_error = (ie && ie->tipo == J_BOOL && ie->booleano) ? 1 : 0;
    jval_t *p = payload_di(risp);
    json_libera(risp);
    return p;
}

static jval_t *tool(mcp_t *s, const char *nome, const char *args)
{
    int ie = 0;
    jval_t *p = tool_e(s, nome, args, &ie);
    if (ie) {
        fprintf(stderr, "GATE ROTTO: %s ha dichiarato errore inatteso\n",
                nome);
        exit(1);
    }
    return p;
}

/* [S6] la posizione (1-based) di una chiave nei risultati di una cerca in
 * modo addestrata; 0 = non c'e'. E' il metro del corpus aziendale. */
static int s6_posizione(mcp_t *s, const char *query, const char *bersaglio)
{
    char args[256];
    snprintf(args, sizeof args,
             "{\"query\":\"%s\",\"k\":32,\"mode\":\"trained\"}", query);
    jval_t *p = tool(s, "search", args);
    const jval_t *tr = json_get(p, "matches");
    int pos = 0;
    for (size_t i = 0; tr && i < tr->n; i++) {
        const char *k = json_str(json_get(tr->figli[i], "key"), NULL);
        if (k && strcmp(k, bersaglio) == 0) {
            pos = (int)i + 1;
            break;
        }
    }
    json_libera(p);
    return pos;
}

/* [S7] il primo nome di una risposta di cerca, nelle DUE forme: l'array
 * di sempre [M16] e l'oggetto (col modo [S1] o col budget [M13]) */
static const char *s7_primo(const jval_t *p)
{
    if (!p)
        return NULL;
    if (p->tipo == J_ARR)
        return p->n > 0 ? json_str(json_get(p->figli[0], "key"), NULL)
                        : NULL;
    const jval_t *tr = json_get(p, "matches");
    return (tr && tr->tipo == J_ARR && tr->n > 0)
         ? json_str(json_get(tr->figli[0], "key"), NULL) : NULL;
}

/* [S7] la confidenza di UNA chiave nella risposta di cerca, o -1: il
 * metro con cui si misura se il fattore ha mosso il punteggio o solo
 * l'ordine */
static double s7_conf(const jval_t *p, const char *chiave)
{
    if (!p || !chiave)
        return -1.0;
    const jval_t *tr = (p->tipo == J_ARR) ? p : json_get(p, "matches");
    if (!tr || tr->tipo != J_ARR)
        return -1.0;
    for (size_t i = 0; i < tr->n; i++) {
        const char *k = json_str(json_get(tr->figli[i], "key"), NULL);
        if (k && strcmp(k, chiave) == 0) {
            int ok = 0;
            double c = json_num(json_get(tr->figli[i], "confidence"), &ok);
            return ok ? c : -1.0;
        }
    }
    return -1.0;
}

/* [S2] due liste di risultati sono UGUALI quando ogni voce ha la stessa
 * chiave e la stessa confidenza, nello stesso ordine: il confronto che
 * rende "addestrata == esatta a freddo" un fatto e non un'impressione */
static int stesse_voci(const jval_t *a, const jval_t *b)
{
    if (!a || !b || a->tipo != J_ARR || b->tipo != J_ARR || a->n != b->n)
        return 0;
    for (size_t i = 0; i < a->n; i++) {
        const char *ka = json_str(json_get(a->figli[i], "key"), NULL);
        const char *kb = json_str(json_get(b->figli[i], "key"), NULL);
        int oka = 0, okb = 0;
        double ca = json_num(json_get(a->figli[i], "confidence"), &oka);
        double cb = json_num(json_get(b->figli[i], "confidence"), &okb);
        if (!ka || !kb || strcmp(ka, kb) != 0 || !oka || !okb || ca != cb)
            return 0;
    }
    return 1;
}

/* il payload di un tool CON LA SUA MISURA: la lunghezza del testo
 * dentro il content. E' il metro del capitolo 15 — i byte che salgono
 * nella finestra del modello sono la risorsa cara [M12][M13] */
static jval_t *tool_misurato(mcp_t *s, const char *nome, const char *args,
                             int *is_error, size_t *byte_payload)
{
    char req[4096];
    snprintf(req, sizeof req,
             "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\","
             "\"params\":{\"name\":\"%s\",\"arguments\":%s}}",
             nome, args);
    size_t rl = 0;
    char *grez = grezzo(s, req, &rl);
    if (!grez) {
        fprintf(stderr, "GATE ROTTO: nessuna risposta a: %.80s\n", req);
        exit(1);
    }
    jval_t *risp = json_parse(grez, rl);
    free(grez);
    if (!risp) {
        fprintf(stderr, "GATE ROTTO: risposta non-JSON\n");
        exit(1);
    }
    const jval_t *ie = json_get(json_get(risp, "result"), "isError");
    if (is_error)
        *is_error = (ie && ie->tipo == J_BOOL && ie->booleano) ? 1 : 0;
    const jval_t *content = json_get(json_get(risp, "result"), "content");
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
    if (byte_payload)
        *byte_payload = tl;
    jval_t *p = json_parse(testo, tl);
    if (!p) {
        fprintf(stderr, "GATE ROTTO: payload non-JSON: %.*s\n",
                (int)tl, testo);
        exit(1);
    }
    json_libera(risp);
    return p;
}

static int e_vero(const jval_t *oggetto, const char *chiave)
{
    const jval_t *v = json_get(oggetto, chiave);
    return v && v->tipo == J_BOOL && v->booleano;
}

/* [S9] il testo di un campo di un tool da tools/list (schema o
 * descrizione): la ricerca e' sempre la stessa e una copia sola evita che
 * il banco verifichi se stesso in tre modi diversi. Vuoto se il tool o il
 * campo non ci sono. */
static void testo_di_tool(jbuf_t *out, const jval_t *tools, const char *nome,
                          const char *campo)
{
    out->n = 0;
    if (out->p)
        out->p[0] = '\0';
    const jval_t *v = NULL;
    for (size_t i = 0; tools && i < tools->n; i++) {
        const char *n = json_str(json_get(tools->figli[i], "name"), NULL);
        if (n && strcmp(n, nome) == 0) {
            v = json_get(tools->figli[i], campo);
            break;
        }
    }
    if (!v)
        return;
    if (v->tipo == J_STR) {
        size_t l = 0;
        const char *s = json_str(v, &l);
        if (s)
            jbuf_add(out, s, l);
        return;
    }
    json_scrivi(out, v);
}

/* [M17] un argomento annunciato, scritto in un oggetto JSON che si sta
 * costruendo (`n` e' il cursore, cap la capacita'): il valore e'
 * plausibile per il tipo dichiarato, perche' il gate deve provare che il
 * server ACCOGLIE l'annuncio, non che indovina i dati giusti. Se il
 * buffer non basta il cursore va a cap e chi chiama se ne accorge. */
static void appendi_arg(char *dst, size_t cap, size_t *n, const char *nome,
                        const char *tipo)
{
    const char *valore = "\"secrets/password-aws\"";
    if (tipo && strcmp(tipo, "integer") == 0)
        valore = "1";
    else if (tipo && strcmp(tipo, "boolean") == 0)
        valore = "true";
    else if (tipo && strcmp(tipo, "array") == 0)
        valore = "[]";
    else if (tipo && strcmp(tipo, "object") == 0)
        valore = "{}";
    if (*n >= cap)
        return;
    int scritti = snprintf(dst + *n, cap - *n, "%s\"%s\":%s",
                           *n > 1 ? "," : "", nome, valore);
    if (scritti < 0 || (size_t)scritti >= cap - *n)
        *n = cap;                  /* traboccato */
    else
        *n += (size_t)scritti;
}

/* ------------------------------------------------------------- main */

int main(void)
{
    printf("==== CAPITOLO 11: IL LAYER MCP — il motore come strumento ====\n\n");

    mcp_t *s = mcp_apri(NULL, 0, NULL);
    if (!s) {
        fprintf(stderr, "memoria\n");
        return 1;
    }

    /* ---- [M1] il filo e' un contratto: initialize e la spec pinnata */
    printf("[M1] initialize e la spec del filo...\n");
    jval_t *r = chiama(s, "{\"jsonrpc\":\"2.0\",\"id\":1,"
                          "\"method\":\"initialize\",\"params\":{}}");
    size_t vl = 0;
    const char *spec = json_str(json_get(json_get(r, "result"),
                                         "protocolVersion"), &vl);
    if (!spec || strcmp(spec, "2025-06-18") != 0) {
        fprintf(stderr, "GATE [M1] ROTTO: protocolVersion != 2025-06-18\n");
        return 1;
    }
    json_libera(r);

    /* ---- [M8] i limiti sono la description */
    printf("[M8] tools/list: i limiti dichiarati nella description...\n");
    r = chiama(s, "{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/list\"}");
    const jval_t *tools = json_get(json_get(r, "result"), "tools");
    /* il numero CABLATO e' il contratto: DICIASSETTE verbi ELENCATI nel
     * modo DETERMINISTICO — i quattordici di prima (i dodici del
     * capitolo 11-15, cerca [M16] e dimentica [S2][S5]) piu' pack e
     * unpack [PA], l'archivio portabile, piu' search_text [I17], la
     * ricerca nel testo. `giudica` NON c'e' [S7]: dove
     * l'apprendimento e' spento il verbo che insegna non si serve (nel
     * modo addestrata sono diciotto). `prefill` non entra nel
     * conto in NESSUN modo: e' un verbo di SERVIZIO [M18], servito
     * e mai elencato — la prova sta nel gate [M18] (f). */
    if (!tools || tools->tipo != J_ARR || tools->n != 17) {
        fprintf(stderr, "GATE ROTTO: attesi 17 tool in modo deterministico,"
                        " trovati %zu\n", tools ? tools->n : (size_t)0);
        return 1;
    }
    int chiedi_visto = 0, presente_visto = 0, sbircia_visto = 0;
    int cerca_visto = 0, giudica_visto = 0, dimentica_visto = 0;
    for (size_t i = 0; i < tools->n; i++) {
        const jval_t *t = tools->figli[i];
        const char *nome = json_str(json_get(t, "name"), NULL);
        const char *desc = json_str(json_get(t, "description"), NULL);
        if (!nome || !desc || !json_get(t, "inputSchema")) {
            fprintf(stderr, "GATE [M8] ROTTO: tool senza description"
                            " o inputSchema\n");
            return 1;
        }
        /* [M21] i nomi del filo sono inglesi: il gate li legge dal
         * catalogo, non dalla memoria di chi scrive la prova */
        if (strcmp(nome, "search") == 0 && strstr(desc, "PERMISSIVE"))
            cerca_visto = 1;
        if (strcmp(nome, "ask") == 0 && strstr(desc, "SYNTACTIC"))
            chiedi_visto = 1;
        if (strcmp(nome, "exists") == 0 && strstr(desc, "certainly"))
            presente_visto = 1;
        /* [M12]: il limite dell'anteprima dichiarato in testa, nel
         * canale che l'LLM legge davvero */
        if (strcmp(nome, "peek") == 0 &&
                strstr(desc, "PREVIEW, NOT THE WHOLE VALUE"))
            sbircia_visto = 1;
        /* [S2][S5]: il limite dei due verbi dell'apprendimento sta nella
         * description, dove l'LLM la legge davvero */
        if (strcmp(nome, "judge") == 0 && strstr(desc, "TEACHES"))
            giudica_visto = 1;
        if (strcmp(nome, "forget") == 0 && strstr(desc, "WIPES"))
            dimentica_visto = 1;
    }
    /* [S7] l'assenza e' un'affermazione come la presenza: in modo
     * deterministico `giudica` non si serve, nemmeno con la description
     * giusta */
    if (giudica_visto) {
        fprintf(stderr, "GATE [M8][S7] ROTTO: giudica e' servito in modo"
                        " deterministico\n");
        return 1;
    }
    if (!chiedi_visto || !presente_visto || !sbircia_visto || !cerca_visto ||
            !dimentica_visto) {
        fprintf(stderr, "GATE [M8] ROTTO: i limiti non sono nella"
                        " description\n");
        return 1;
    }
    json_libera(r);

    /* ---- riempio col tool put: 2000 round-trip di scrittura */
    printf("riempio via MCP: %d put (altrettanti round-trip: il costo"
           " onesto del modello)...\n", N_CHIAVI);
    for (uint32_t i = 0; i < N_CHIAVI; i++) {
        char args[128];
        snprintf(args, sizeof args,
                 "{\"key\":\"u%05u\",\"value\":\"valore-di-u%05u\"}",
                 i, i);
        jval_t *p = tool(s, "put", args);
        if (!e_vero(p, "written")) {
            fprintf(stderr, "GATE ROTTO: put %u non ha scritto\n", i);
            return 1;
        }
        json_libera(p);
    }

    /* ---- [M3][M2] get esatto: valore e confidenza 1.0 */
    printf("[M3][M2] get esatto: il valore con la confidenza...\n");
    {
        jval_t *p = tool(s, "get", "{\"key\":\"u00100\"}");
        const char *v = json_str(json_get(p, "value"), &vl);
        int valido = 0;
        double conf = json_num(json_get(p, "confidence"), &valido);
        if (!v || strcmp(v, "valore-di-u00100") != 0) {
            fprintf(stderr, "GATE [M2] ROTTO: get senza il valore giusto\n");
            return 1;
        }
        if (!valido || conf != 1.0) {
            fprintf(stderr, "GATE [M3] ROTTO: get senza confidenza 1.0\n");
            return 1;
        }
        json_libera(p);
    }

    /* ---- [M4] get miss: null, non un errore */
    printf("[M4] get miss: il silenzio onesto...\n");
    {
        jval_t *p = tool(s, "get", "{\"key\":\"zzzz-inesistente\"}");
        if (p->tipo != J_NULL) {
            fprintf(stderr, "GATE [M4] ROTTO: il miss non e' null\n");
            return 1;
        }
        json_libera(p);
    }

    /* ---- [M3][M6] chiedi col refuso: la confidenza dichiarata */
    printf("[M3] chiedi: %d refusi di una cifra, verita' nel top-%d...\n",
           N_REFUSI, 8);
    uint32_t ricordo = 0;
    for (int t = 0; t < N_REFUSI; t++) {
        char originale[16], refuso[16], args[96];
        snprintf(originale, sizeof originale, "u%05u", prng() % N_CHIAVI);
        genera_sostituzione(refuso, sizeof refuso, originale, 1);
        snprintf(args, sizeof args, "{\"query\":\"%s\",\"k\":8}", refuso);
        jval_t *p = tool(s, "ask", args);
        if (p->tipo != J_ARR) {
            fprintf(stderr, "GATE ROTTO: chiedi non torna un array\n");
            return 1;
        }
        int trovata = 0;
        for (size_t i = 0; i < p->n; i++) {
            int valido = 0;
            double conf = json_num(json_get(p->figli[i], "confidence"),
                                   &valido);
            size_t vlen = 0;
            const char *val = json_str(json_get(p->figli[i], "value"),
                                      &vlen);
            if (!valido || conf <= 0.0 || conf > 1.0) {
                fprintf(stderr, "GATE [M3] ROTTO: confidenza assente o"
                                " fuori (0,1]\n");
                return 1;
            }
            if (!val || vlen == 0) {
                fprintf(stderr, "GATE [M2] ROTTO: chiedi torna chiavi"
                                " senza valore\n");
                return 1;
            }
            const char *chiave = json_str(json_get(p->figli[i], "key"),
                                          NULL);
            if (chiave && strcmp(chiave, originale) == 0)
                trovata = 1;
        }
        ricordo += (uint32_t)trovata;
        json_libera(p);
    }
    printf("     verita' nel top-8: %u/%d (%.1f%%)\n",
           ricordo, N_REFUSI, 100.0 * (double)ricordo / N_REFUSI);
    if (ricordo * 100 < 80 * N_REFUSI) {
        fprintf(stderr, "GATE [recall] ROTTO: %u/%d sotto 80%%\n",
                ricordo, N_REFUSI);
        return 1;
    }

    /* ---- [M2] intervallo: il batch PIU' il totale */
    printf("[M2] intervallo u00100..u00199: batch + totale...\n");
    {
        jval_t *p = tool(s, "range",
                         "{\"from\":\"u00100\",\"to\":\"u00199\",\"k\":32}");
        int valido = 0;
        double totali = json_num(json_get(p, "total"), &valido);
        const jval_t *trovate = json_get(p, "matches");
        if (!valido || totali != 100.0) {
            fprintf(stderr, "GATE [M2] ROTTO: totali %.0f != 100\n",
                    totali);
            return 1;
        }
        if (!trovate || trovate->tipo != J_ARR || trovate->n != 32) {
            fprintf(stderr, "GATE [M2] ROTTO: attese 32 coppie nel batch\n");
            return 1;
        }
        const char *precedente = NULL;
        for (size_t i = 0; i < trovate->n; i++) {
            double conf = json_num(json_get(trovate->figli[i], "confidence"),
                                   &valido);
            const char *chiave = json_str(json_get(trovate->figli[i],
                                                   "key"), NULL);
            if (!valido || conf != 1.0) {
                fprintf(stderr, "GATE [M3] ROTTO: intervallo senza"
                                " confidenza 1.0\n");
                return 1;
            }
            if (!chiave || (precedente && strcmp(precedente, chiave) >= 0)) {
                fprintf(stderr, "GATE [M7] ROTTO: intervallo non in"
                                " ordine di chiave\n");
                return 1;
            }
            precedente = chiave;
        }
        json_libera(p);
    }

    /* ---- [M5] presente batch: N chiavi, N verdetti, vive tutte a 1 */
    printf("[M5] presente batch: 32 vive + 32 alieni, una chiamata...\n");
    {
        char args[2048];
        size_t pos = 0;
        pos += (size_t)snprintf(args + pos, sizeof args - pos,
                                "{\"keys\":[");
        char chiave[16];
        for (int i = 0; i < 32; i++) {
            snprintf(chiave, sizeof chiave, "u%05u", prng() % N_CHIAVI);
            pos += (size_t)snprintf(args + pos, sizeof args - pos,
                                    "\"%s\",", chiave);
        }
        for (int i = 0; i < 32; i++) {
            genera_lettere(chiave, sizeof chiave);
            pos += (size_t)snprintf(args + pos, sizeof args - pos,
                                    "\"%s\",", chiave);
        }
        snprintf(args + pos - 1, sizeof args - pos + 1, "]}");
        jval_t *p = tool(s, "exists", args);
        if (p->tipo != J_ARR || p->n != 64) {
            fprintf(stderr, "GATE [M5] ROTTO: 64 chiavi -> %zu verdetti\n",
                    p->tipo == J_ARR ? p->n : (size_t)0);
            return 1;
        }
        int vive_a_uno = 0, alieni_forse = 0;
        for (size_t i = 0; i < p->n; i++) {
            int valido = 0;
            double v = json_num(p->figli[i], &valido);
            if (!valido || (v != 0.0 && v != 1.0)) {
                fprintf(stderr, "GATE [M5] ROTTO: verdetto non 0/1\n");
                return 1;
            }
            if (i < 32) {
                if (v != 1.0) {
                    fprintf(stderr, "GATE [M5][I9] ROTTO: una chiave viva"
                                    " detta \"certamente no\"\n");
                    return 1;
                }
                vive_a_uno++;
            } else if (v == 1.0) {
                alieni_forse++;          /* il forse del bloom: MISURA  */
            }
        }
        printf("     vive 32/32 a \"1\"; alieni \"forse\": %d/32"
               " (%.1f%%)\n", alieni_forse, 100.0 * alieni_forse / 32.0);
        printf("     (bloom stantio: nasce a 3072 bit e si raddrizza"
               " alla ricomposizione [I9] —\n      la seconda misura,"
               " dopo il giro del disco, lo dimostra)\n");
        (void)vive_a_uno;
        json_libera(p);
    }

    /* ---- [M6] TTL: l'orologio e' del chiamante, mai da muro */
    printf("[M6] TTL: put + avanza + get, senza orologio da muro...\n");
    {
        jval_t *p = tool(s, "put",
                         "{\"key\":\"effimera\",\"value\":\"muore\","
                         "\"ttl\":50}");
        json_libera(p);
        p = tool(s, "advance", "{\"now\":60}");
        int valido = 0;
        double adesso = json_num(json_get(p, "now"), &valido);
        if (!valido || adesso != 60.0) {
            fprintf(stderr, "GATE [M6] ROTTO: avanza non torna il tick\n");
            return 1;
        }
        json_libera(p);
        p = tool(s, "get", "{\"key\":\"effimera\"}");
        if (p->tipo != J_NULL) {
            fprintf(stderr, "GATE [M6] ROTTO: la scaduta risponde\n");
            return 1;
        }
        json_libera(p);
    }

    /* ---- del: la morte dichiarata, il secondo del e' MANCA */
    printf("del: la cancellazione e il suo errore onesto...\n");
    {
        jval_t *p = tool(s, "put",
                         "{\"key\":\"tmp-x\",\"value\":\"via\"}");
        json_libera(p);
        p = tool(s, "delete", "{\"key\":\"tmp-x\"}");
        if (!e_vero(p, "deleted")) {
            fprintf(stderr, "GATE ROTTO: del non ha cancellato\n");
            return 1;
        }
        json_libera(p);
        int ie = 0;
        p = tool_e(s, "delete", "{\"key\":\"tmp-x\"}", &ie);
        int valido = 0;
        double cod = json_num(json_get(p, "code"), &valido);
        if (!ie || !valido || cod != (double)MOTORE_ERR_MANCA) {
            fprintf(stderr, "GATE ROTTO: il secondo del non dice MANCA\n");
            return 1;
        }
        json_libera(p);
    }

    /* ---- [M10] i numeri sporchi si rifiutano, non si troncano
     * (gialli della review: il NaN passava i range e moriva nel cast,
     * le frazioni si troncavano in silenzio) */
    printf("[M10] ttl e k sporchi: rifiutati ad alta voce...\n");
    {
        static const struct { const char *nome; const char *args; } casi[] = {
            { "put",
              "{\"key\":\"sporca\",\"value\":\"v\",\"ttl\":2.5}" },
            { "put",
              "{\"key\":\"sporca\",\"value\":\"v\",\"ttl\":-1}" },
            { "put",
              "{\"key\":\"sporca\",\"value\":\"v\",\"ttl\":1e999}" },
            { "ask",
              "{\"query\":\"sporca\",\"k\":2.5}" },
            { "ask",
              "{\"query\":\"sporca\",\"k\":-2}" },
            { "range",
              "{\"from\":\"a\",\"to\":\"z\",\"k\":1.5}" },
        };
        size_t rifiutati = 0;
        for (size_t i = 0; i < sizeof casi / sizeof casi[0]; i++) {
            int ie = 0;
            jval_t *p = tool_e(s, casi[i].nome, casi[i].args, &ie);
            int valido = 0;
            double cod = json_num(json_get(p, "code"), &valido);
            json_libera(p);
            if (ie && valido && cod == -32602)
                rifiutati++;
        }
        if (rifiutati != 6) {
            fprintf(stderr, "GATE [M10] ROTTO: rifiutati %zu su 6"
                            " (i numeri sporchi devono tornare -32602,"
                            " non entrare troncati)\n", rifiutati);
            return 1;
        }
        /* la porta ai numeri onesti resta aperta, e la sporca non ha
         * lasciato niente dietro di se' */
        jval_t *p = tool(s, "put",
                         "{\"key\":\"sana\",\"value\":\"v\",\"ttl\":7}");
        if (!e_vero(p, "written")) {
            fprintf(stderr, "GATE [M10] ROTTO: il ttl onesto non"
                            " scrive piu'\n");
            return 1;
        }
        json_libera(p);
        p = tool(s, "get", "{\"key\":\"sporca\"}");
        if (p->tipo != J_NULL) {
            fprintf(stderr, "GATE [M10] ROTTO: la put sporca ha scritto"
                            " comunque\n");
            return 1;
        }
        json_libera(p);
        /* e la sana si riporta via: [M7] dopo difende il conto ESATTO
         * delle vive e una chiave in piu' lo farebbe urlare */
        p = tool(s, "delete", "{\"key\":\"sana\"}");
        if (!e_vero(p, "deleted")) {
            fprintf(stderr, "GATE [M10] ROTTO: la sana non si pulisce\n");
            return 1;
        }
        json_libera(p);
        printf("     sei sporchi rifiutati col codice, il sano passa,"
               " la sporca non ha lasciato traccia\n");
    }

    /* ---- [M11] il non-finito non sale sul filo (rosso della review
     * dei subagent del 22-11: 1e999 e' grammatica RFC 8259 valida,
     * strtod lo fa inf, e jbuf_num lo metteva in filo come token
     * "inf" non-JSON — oggi il layer tool lo ferma coi range [M10],
     * ma la LIBRERIA non puo' dipendere dalla cortesia dei chiamanti:
     * il filo resta JSON o niente) */
    printf("[M11] il non-finito si rifiuta sul filo, non si scrive...\n");
    {
        jbuf_t b;
        size_t rifiutati = 0;
        const double sporchi[3] = { INFINITY, -INFINITY, NAN };
        for (size_t i = 0; i < 3; i++) {
            if (jbuf_init(&b) != 0) {
                fprintf(stderr, "GATE [M11] ROTTO: jbuf_init\n");
                return 1;
            }
            if (jbuf_num(&b, sporchi[i]) != 0)
                rifiutati++;
            jbuf_libera(&b);
        }
        if (rifiutati != 3) {
            fprintf(stderr, "GATE [M11] ROTTO: rifiutati %zu su 3"
                            " (inf/nan NON sono token JSON, non si"
                            " scrivono)\n", rifiutati);
            return 1;
        }
        /* la porta ai numeri onesti resta aperta */
        if (jbuf_init(&b) != 0
            || jbuf_num(&b, 42.0) != 0 || strcmp(b.p, "42") != 0
            || jbuf_num(&b, 0.5) != 0 || strcmp(b.p, "420.5") != 0) {
            fprintf(stderr, "GATE [M11] ROTTO: la guardia ha chiuso"
                            " la porta ai numeri onesti\n");
            jbuf_libera(&b);
            return 1;
        }
        jbuf_libera(&b);
        /* il round-trip intero: il parse ACCETTA 1e999 (grammatica
         * valida, il valore arriva inf), il serialize RIFIUTA
         * l'albero — l'onestà e' divisa: il filo d'ingresso non
         * inventa divieti, il filo d'uscita non corrompe */
        jval_t *v = json_parse("{\"x\":1e999}",
                               sizeof("{\"x\":1e999}") - 1);
        if (!v) {
            fprintf(stderr, "GATE [M11] ROTTO: il parse deve accettare"
                            " 1e999 (grammatica RFC valida)\n");
            return 1;
        }
        int valido = 0;
        double x = json_num(json_get(v, "x"), &valido);
        if (!valido || !isinf(x)) {
            fprintf(stderr, "GATE [M11] ROTTO: il parse ha perso il"
                            " valore non-finito lungo la strada\n");
            json_libera(v);
            return 1;
        }
        if (jbuf_init(&b) != 0) {
            fprintf(stderr, "GATE [M11] ROTTO: jbuf_init\n");
            json_libera(v);
            return 1;
        }
        int rc = json_scrivi(&b, v);
        int inf_sul_filo = (b.p != NULL && strstr(b.p, "inf") != NULL);
        jbuf_libera(&b);
        json_libera(v);
        if (rc == 0 || inf_sul_filo) {
            fprintf(stderr, "GATE [M11] ROTTO: il round-trip di 1e999"
                            " non muore ad alta voce (rc=%d,"
                            " inf sul filo=%d)\n", rc, inf_sul_filo);
            return 1;
        }
        printf("     tre non-finiti rifiutati, i sani passano, il"
               " round-trip di 1e999 muore senza scrivere inf\n");
    }

    /* ---- [M7] audit: il contratto visibile all'agente */
    printf("[M7] audit: il contratto visibile anche da fuori...\n");
    {
        jval_t *p = tool(s, "audit", "{}");
        int valido = 0;
        double vive = json_num(json_get(p, "live"), &valido);
        double dich = json_num(json_get(p, "declared"), &valido);
        if (!valido || vive != (double)N_CHIAVI) {
            fprintf(stderr, "GATE [M7] ROTTO: vive %.0f != attese %d"
                            " (il conto indipendente del banco)\n",
                    vive, N_CHIAVI);
            return 1;
        }
        if (dich != vive || !e_vero(p, "coherent")) {
            fprintf(stderr, "GATE [M7] ROTTO: audit non coerente\n");
            return 1;
        }
        json_libera(p);
    }

    /* ---- [M12] sbircia: l'anteprima bounded (capitolo 15) — la
     * finestra di contesto la decide il LAYER, non il modello */
    printf("[M12] sbircia: 3584 byte di valore, 128 di anteprima...\n");
    {
        /* un valore che la get cieca spedirebbe intero nella finestra */
        char grande[3585];
        for (size_t i = 0; i < 3584; i++)
            grande[i] = (char)('a' + (int)(i % 26));
        grande[3584] = '\0';
        char args[4096];
        snprintf(args, sizeof args,
                 "{\"key\":\"cap15/grande\",\"value\":\"%s\"}",
                 grande);
        jval_t *p = tool(s, "put", args);
        if (!e_vero(p, "written")) {
            fprintf(stderr, "GATE ROTTO: la put del valore grande\n");
            return 1;
        }
        json_libera(p);

        int ie = 0;
        size_t plen = 0;
        p = tool_misurato(s, "peek",
                          "{\"key\":\"cap15/grande\",\"byte_max\":128}",
                          &ie, &plen);
        if (ie) {
            fprintf(stderr, "GATE [M12] ROTTO: sbircia ha detto errore\n");
            return 1;
        }
        size_t vlen = 0;
        (void)json_str(json_get(p, "value"), &vlen);
        int valido = 0;
        double bt = json_num(json_get(p, "total_bytes"), &valido);
        if (vlen != 128 || !valido || bt != 3584.0 ||
                !e_vero(p, "truncated")) {
            fprintf(stderr, "GATE [M12] ROTTO: anteprima %zu byte,"
                            " totali %.0f, troncato %d\n",
                    vlen, bt, e_vero(p, "truncated"));
            return 1;
        }
        if (plen >= 400) {
            fprintf(stderr, "GATE [M12] ROTTO: payload %zu byte >= 400:"
                            " la finestra non e' bounded, la get cieca"
                            " e' gratis\n", plen);
            return 1;
        }
        printf("     anteprima 128/3584, troncato dichiarato:"
               " payload %zu byte\n", plen);
        json_libera(p);

        /* il confronto onesto: la get cieca paga TUTTO il valore */
        p = tool_misurato(s, "get", "{\"key\":\"cap15/grande\"}",
                          &ie, &plen);
        if (ie || plen < 3584) {
            fprintf(stderr, "GATE [M12] ROTTO: la get non paga il"
                            " valore intero\n");
            return 1;
        }
        printf("     la get cieca della stessa chiave: %zu byte di"
               " payload — l'economia del capitolo e' questa\n", plen);
        json_libera(p);

        /* byte_max 4096: il valore intero, e troncato FALSO — una
         * risposta dichiarata, non un'assenza */
        p = tool(s, "peek",
                 "{\"key\":\"cap15/grande\",\"byte_max\":4096}");
        vlen = 0;
        (void)json_str(json_get(p, "value"), &vlen);
        bt = json_num(json_get(p, "total_bytes"), &valido);
        if (vlen != 3584 || !valido || bt != 3584.0 ||
                json_get(p, "truncated") == NULL ||
                e_vero(p, "truncated")) {
            fprintf(stderr, "GATE [M12] ROTTO: il valore intero non si"
                            " dichiara non troncato\n");
            return 1;
        }
        json_libera(p);

        /* il default dichiarato: senza byte_max, 128 */
        p = tool(s, "peek", "{\"key\":\"cap15/grande\"}");
        vlen = 0;
        (void)json_str(json_get(p, "value"), &vlen);
        if (vlen != 128 || !e_vero(p, "truncated")) {
            fprintf(stderr, "GATE [M12] ROTTO: il default di byte_max"
                            " non e' 128\n");
            return 1;
        }
        json_libera(p);

        /* e il silenzio resta onesto: chiave assente -> null [M4] */
        p = tool(s, "peek", "{\"key\":\"cap15/inesistente\"}");
        if (p->tipo != J_NULL) {
            fprintf(stderr, "GATE [M12] ROTTO: il miss non e' null\n");
            return 1;
        }
        json_libera(p);
    }

    /* ---- [M13] il budget: chiedi e intervallo si adattano e lo
     * dichiarano (omessi + troncato per voce, mai bugie) */
    printf("[M13] il budget byte_max: adattarsi e dichiararlo...\n");
    {
        int ie = 0;
        size_t plen = 0;

        /* il riferimento di chiedi: senza budget, il comportamento di
         * sempre — stesse condizioni, stessa lista. La query e' un
         * refuso a una cifra: 8 candidati vicini, come nel gate
         * [M3] (la chiave esatta ne torna uno solo, e l'omissione
         * non si puo' provare) */
        jval_t *rif = tool(s, "ask", "{\"query\":\"u0010a\",\"k\":8}");
        if (rif->tipo != J_ARR) {
            fprintf(stderr, "GATE [M13] ROTTO: chiedi senza budget non"
                            " e' piu' l'array di sempre\n");
            return 1;
        }
        size_t n_rif = rif->n;
        json_libera(rif);

        /* budget piccolo: omissioni dichiarate, payload sotto il cap */
        jval_t *p = tool_misurato(s, "ask",
                "{\"query\":\"u0010a\",\"k\":8,\"byte_max\":200}",
                &ie, &plen);
        if (ie) {
            fprintf(stderr, "GATE [M13] ROTTO: chiedi col budget ha"
                            " detto errore\n");
            return 1;
        }
        int valido = 0;
        double om = json_num(json_get(p, "omitted"), &valido);
        const jval_t *trovate = json_get(p, "matches");
        if (!valido || !trovate || trovate->tipo != J_ARR) {
            fprintf(stderr, "GATE [M13] ROTTO: senza omessi/trovate"
                            " la sagoma mente\n");
            return 1;
        }
        if (plen > 200) {
            fprintf(stderr, "GATE [M13] ROTTO: payload %zu oltre il"
                            " budget 200\n", plen);
            return 1;
        }
        if (trovate->n + (size_t)om != n_rif || om < 1.0) {
            fprintf(stderr, "GATE [M13] ROTTO: mostrate %zu + omessi"
                            " %.0f != candidati %zu (o niente"
                            " omissione)\n",
                    trovate->n, om, n_rif);
            return 1;
        }
        printf("     chiedi budget 200: %zu voci, %.0f omesse,"
               " payload %zu byte\n", trovate->n, om, plen);
        json_libera(p);

        /* il valore grande: la voce entra TRONCATA e lo dichiara */
        p = tool_misurato(s, "ask",
                "{\"query\":\"cap15/grande\",\"k\":8,\"byte_max\":300}",
                &ie, &plen);
        if (ie) {
            fprintf(stderr, "GATE [M13] ROTTO: chiedi sul grande ha"
                            " detto errore\n");
            return 1;
        }
        trovate = json_get(p, "matches");
        if (!trovate || trovate->tipo != J_ARR || trovate->n == 0 ||
                !e_vero(trovate->figli[0], "truncated")) {
            fprintf(stderr, "GATE [M13] ROTTO: la voce grande non"
                            " dichiara il troncamento\n");
            return 1;
        }
        {
            int v2 = 0;
            double bt = json_num(json_get(trovate->figli[0],
                                          "total_bytes"), &v2);
            size_t vl = 0;
            (void)json_str(json_get(trovate->figli[0], "value"), &vl);
            if (!v2 || bt != 3584.0 || vl == 0 || vl >= 3584) {
                fprintf(stderr, "GATE [M13] ROTTO: il taglio non"
                                " dichiara quanto resta\n");
                return 1;
            }
            printf("     la voce grande: %zu/%.0f byte mostrati,"
                   " troncato vero, payload %zu byte\n", vl, bt, plen);
        }
        if (plen > 300) {
            fprintf(stderr, "GATE [M13] ROTTO: payload %zu oltre il"
                            " budget 300\n", plen);
            return 1;
        }
        json_libera(p);

        /* budget largo: identico a oggi — stesse voci, valori interi,
         * zero omissioni, nessun troncato dichiarato */
        rif = tool(s, "ask", "{\"query\":\"cap15/grande\",\"k\":8}");
        size_t n2 = rif->n;
        size_t vl2 = 0;
        if (n2 > 0)
            (void)json_str(json_get(rif->figli[0], "value"), &vl2);
        json_libera(rif);
        p = tool_misurato(s, "ask",
                "{\"query\":\"cap15/grande\",\"k\":8,\"byte_max\":1048576}",
                &ie, &plen);
        if (ie) {
            fprintf(stderr, "GATE [M13] ROTTO: chiedi col budget largo"
                            " ha detto errore\n");
            return 1;
        }
        om = json_num(json_get(p, "omitted"), &valido);
        trovate = json_get(p, "matches");
        size_t vl = 0;
        if (!valido || om != 0.0 || !trovate || trovate->n != n2) {
            fprintf(stderr, "GATE [M13] ROTTO: budget largo != oggi"
                            " (omessi %.0f, %zu vs %zu voci)\n",
                    om, trovate ? trovate->n : (size_t)0, n2);
            return 1;
        }
        (void)json_str(json_get(trovate->figli[0], "value"), &vl);
        if (json_get(trovate->figli[0], "truncated") != NULL ||
                vl != vl2) {
            fprintf(stderr, "GATE [M13] ROTTO: col budget largo la"
                            " prima voce non e' quella di sempre\n");
            return 1;
        }
        printf("     budget largo: identico a oggi (%d %s, valori"
               " interi, zero omissioni)\n",
               (int)n2, n2 == 1 ? "voce" : "voci");
        json_libera(p);

        /* intervallo col budget: il totale c'e' ancora, il batch si
         * adatta e le omissioni si contano */
        p = tool_misurato(s, "range",
                "{\"from\":\"u00100\",\"to\":\"u00199\",\"k\":32,"
                "\"byte_max\":600}",
                &ie, &plen);
        if (ie) {
            fprintf(stderr, "GATE [M13] ROTTO: intervallo col budget"
                            " ha detto errore\n");
            return 1;
        }
        double tot = json_num(json_get(p, "total"), &valido);
        om = json_num(json_get(p, "omitted"), &valido);
        trovate = json_get(p, "matches");
        if (!valido || tot != 100.0 || !trovate ||
                trovate->tipo != J_ARR) {
            fprintf(stderr, "GATE [M13] ROTTO: intervallo senza totale"
                            " o senza trovate\n");
            return 1;
        }
        if (plen > 600) {
            fprintf(stderr, "GATE [M13] ROTTO: payload %zu oltre il"
                            " budget 600\n", plen);
            return 1;
        }
        if (trovate->n + (size_t)om != 32 || om < 1.0) {
            fprintf(stderr, "GATE [M13] ROTTO: intervallo %zu voci +"
                            " %.0f omesse != 32\n", trovate->n, om);
            return 1;
        }
        printf("     intervallo budget 600: %zu voci, %.0f omesse,"
               " totali %.0f, payload %zu byte\n",
                trovate->n, om, tot, plen);
        json_libera(p);

        /* e col budget largo l'intervallo resta quello di sempre */
        rif = tool(s, "range",
                   "{\"from\":\"u00100\",\"to\":\"u00199\",\"k\":32}");
        size_t nr = json_get(rif, "matches")->n;
        json_libera(rif);
        p = tool_misurato(s, "range",
                "{\"from\":\"u00100\",\"to\":\"u00199\",\"k\":32,"
                "\"byte_max\":1048576}",
                &ie, &plen);
        om = json_num(json_get(p, "omitted"), &valido);
        trovate = json_get(p, "matches");
        if (!valido || om != 0.0 || !trovate || trovate->n != nr) {
            fprintf(stderr, "GATE [M13] ROTTO: intervallo col budget"
                            " largo != oggi\n");
            return 1;
        }
        json_libera(p);
        printf("     intervallo budget largo: identico a oggi"
               " (%zu voci, zero omissioni)\n", nr);

        /* il banco lascia il db come l'ha trovato */
        p = tool(s, "delete", "{\"key\":\"cap15/grande\"}");
        if (!e_vero(p, "deleted")) {
            fprintf(stderr, "GATE ROTTO: la pulizia del valore grande\n");
            return 1;
        }
        json_libera(p);
    }

    /* ---- [M14] il parsing indulgente: SOLO semantico, mai sintattico */
    printf("[M14] il parsing indulgente: l'errore che insegna...\n");
    {
        /* il frazionario: l'errore nomina l'argomento E rimanda il
         * valore ricevuto — auto-correzione a un giro */
        int ie = 0;
        jval_t *p = tool_e(s, "ask",
                           "{\"query\":\"u00100\",\"k\":2.5}", &ie);
        const char *err = json_str(json_get(p, "error"), NULL);
        if (!ie || !err || !strstr(err, "'k'") || !strstr(err, "2.5")) {
            fprintf(stderr, "GATE [M14] ROTTO: k=2.5 non insegna:"
                            " %s\n", err ? err : "(niente errore)");
            return 1;
        }
        json_libera(p);

        /* il required mancante: l'errore lo nomina */
        p = tool_e(s, "get", "{}", &ie);
        err = json_str(json_get(p, "error"), NULL);
        if (!ie || !err || !strstr(err, "key")) {
            fprintf(stderr, "GATE [M14] ROTTO: il get senza chiave non"
                            " nomina il colpevole\n");
            return 1;
        }
        json_libera(p);

        /* il range sbagliato insegna pure: il tetto dichiarato */
        p = tool_e(s, "peek",
                   "{\"key\":\"u00100\",\"byte_max\":5000}", &ie);
        err = json_str(json_get(p, "error"), NULL);
        if (!ie || !err || !strstr(err, "byte_max") ||
                !strstr(err, "5000")) {
            fprintf(stderr, "GATE [M14] ROTTO: byte_max=5000 non"
                            " insegna: %s\n", err ? err : "(niente)");
            return 1;
        }
        json_libera(p);

        /* e il tipo sbagliato pure: una stringa dove serve un intero */
        p = tool_e(s, "ask",
                   "{\"query\":\"u00100\",\"k\":\"otto\"}", &ie);
        err = json_str(json_get(p, "error"), NULL);
        if (!ie || !err || !strstr(err, "'k'") || !strstr(err, "otto")) {
            fprintf(stderr, "GATE [M14] ROTTO: k=\"otto\" non insegna:"
                            " %s\n", err ? err : "(niente)");
            return 1;
        }
        json_libera(p);

        /* la cortesia e' solo per chi MANCA: senza k il default
         * dichiarato, e nessun errore */
        p = tool(s, "ask", "{\"query\":\"u00100\"}");
        if (p->tipo != J_ARR) {
            fprintf(stderr, "GATE [M14] ROTTO: il default di k rompe"
                            " la risposta di sempre\n");
            return 1;
        }
        json_libera(p);
        printf("     k=2.5, k=\"otto\", chiave e byte_max fuori: quattro"
               " errori che insegnano;\n     chi manca prende il default;"
               " la sintassi resta severa (-32700: gate [M1])\n");
    }

    /* ---- [M15] tutto_di: la scoperta completa in UN giro (cap. 15) */
    printf("[M15] tutto_di: valore, dimensione, scadenza e vicini"
           " in UNA chiamata...\n");
    {
        int ie = 0;
        /* l'orologio e' del chiamante [I8]: il gate lo fissa, cosi' la
         * scadenza attesa e' un numero, non una speranza */
        jval_t *p = tool(s, "advance", "{\"now\":1000}");
        json_libera(p);
        p = tool_e(s, "put",
                   "{\"key\":\"in-corso/cap15-x\",\"value\":"
                   "\"il verbo composito\",\"ttl\":10}", &ie);
        if (ie) {
            fprintf(stderr, "GATE [M15] ROTTO: la put di cap15-x\n");
            return 1;
        }
        json_libera(p);
        const char *fratelli[3] = { "cap15-a", "cap15-b", "cap15-c" };
        for (int i = 0; i < 3; i++) {
            char args[128];
            snprintf(args, sizeof args,
                     "{\"key\":\"in-corso/%s\",\"value\":"
                     "\"fratello %d\"}", fratelli[i], i);
            p = tool_e(s, "put", args, &ie);
            if (ie) {
                fprintf(stderr, "GATE [M15] ROTTO: la put del fratello"
                                " %s\n", fratelli[i]);
                return 1;
            }
            json_libera(p);
        }
        p = tool_e(s, "put",
                   "{\"key\":\"nota/forestiera-cap15\",\"value\":"
                   "\"non e' un vicino\"}", &ie);
        if (ie) {
            fprintf(stderr, "GATE [M15] ROTTO: la put della forestiera"
                            "\n");
            return 1;
        }
        json_libera(p);

        size_t plen = 0;
        p = tool_misurato(s, "describe",
                          "{\"key\":\"in-corso/cap15-x\"}",
                          &ie, &plen);
        if (ie) {
            fprintf(stderr, "GATE [M15] ROTTO: tutto_di rifiuta\n");
            return 1;
        }
        size_t vlen = 0;
        (void)json_str(json_get(p, "value"), &vlen);
        int v = 0;
        double bt = json_num(json_get(p, "total_bytes"), &v);
        double scad = json_num(json_get(p, "expires"), NULL);
        if (vlen != 18 || !v || bt != 18.0 || e_vero(p, "truncated") ||
                scad != 1010.0) {
            fprintf(stderr, "GATE [M15] ROTTO: il patto del valore non"
                    " tiene (vlen %zu, bt %f, scadenza %f)\n",
                    vlen, bt, scad);
            return 1;
        }
        const jval_t *vic = json_get(p, "neighbours");
        size_t plen_pref = 0;
        const char *pref = json_str(json_get(vic, "prefix"),
                                   &plen_pref);
        const jval_t *tro = json_get(vic, "matches");
        double tot = json_num(json_get(vic, "total"), NULL);
        if (!pref || plen_pref != 9 || strncmp(pref, "in-corso/", 9) ||
                !tro || tro->tipo != J_ARR || tro->n != 4 ||
                tot != 4.0) {
            fprintf(stderr, "GATE [M15] ROTTO: i vicini non sono il"
                            " namespace dichiarato\n");
            return 1;
        }
        for (size_t i = 0; i < tro->n; i++) {
            size_t cl = 0;
            const char *ck = json_str(tro->figli[i], &cl);
            if (!ck || strncmp(ck, "in-corso/", 9) != 0) {
                fprintf(stderr, "GATE [M15] ROTTO: un vicino fuori"
                                " namespace: %s\n", ck ? ck : "(niente)");
                return 1;
            }
        }
        printf("     scadenza 1010, prefisso in-corso/, 4 vicini:"
               " UNA risposta di %zu byte contro i 3+ giri di get +"
               " intervallo + niente scadenza\n", plen);
        json_libera(p);

        /* il valore bounded anche qui: byte_max taglia E dichiara */
        p = tool(s, "describe",
                 "{\"key\":\"in-corso/cap15-x\",\"byte_max\":8}");
        vlen = 0;
        (void)json_str(json_get(p, "value"), &vlen);
        bt = json_num(json_get(p, "total_bytes"), &v);
        if (vlen != 8 || !v || bt != 18.0 || !e_vero(p, "truncated")) {
            fprintf(stderr, "GATE [M15] ROTTO: byte_max non taglia e"
                            " non dichiara\n");
            return 1;
        }
        json_libera(p);

        /* il cap dei vicini: 2 nomi, ma il totale vero resta 4 */
        p = tool(s, "describe",
                 "{\"key\":\"in-corso/cap15-x\",\"neighbours\":2}");
        tro = json_get(json_get(p, "neighbours"), "matches");
        tot = json_num(json_get(json_get(p, "neighbours"), "total"), NULL);
        if (!tro || tro->tipo != J_ARR || tro->n != 2 || tot != 4.0) {
            fprintf(stderr, "GATE [M15] ROTTO: il cap dei vicini mente"
                            " sul totale\n");
            return 1;
        }
        json_libera(p);

        /* chiave assente -> null, come get [M4] */
        p = tool(s, "describe", "{\"key\":\"in-corso/mai-nata\"}");
        if (p->tipo != J_NULL) {
            fprintf(stderr, "GATE [M15] ROTTO: il silenzio del nulla"
                            " non e' onesto\n");
            return 1;
        }
        json_libera(p);

        /* pulizia: il banco non lascia figli nell'arena */
        const char *pulizia[5] = { "in-corso/cap15-x", "in-corso/cap15-a",
                                  "in-corso/cap15-b", "in-corso/cap15-c",
                                  "nota/forestiera-cap15" };
        for (int i = 0; i < 5; i++) {
            char args[96];
            snprintf(args, sizeof args, "{\"key\":\"%s\"}", pulizia[i]);
            p = tool_e(s, "delete", args, &ie);
            json_libera(p);
            if (ie) {
                fprintf(stderr, "GATE [M15] ROTTO: la pulizia di %s\n",
                        pulizia[i]);
                return 1;
            }
        }
    }

    /* ---- [M1] i casi ostili del filo */
    printf("[M1] i casi ostili: metodo, JSON, tool, notifica...\n");
    {
        r = chiama(s, "{\"jsonrpc\":\"2.0\",\"id\":3,"
                      "\"method\":\"metodo/inventato\"}");
        if (codice_errore(r) != -32601) {
            fprintf(stderr, "GATE [M1] ROTTO: metodo sconosciuto != -32601\n");
            return 1;
        }
        json_libera(r);

        size_t rl = 0;
        char *grez = grezzo(s, "{nope", &rl);
        jval_t *brutto = json_parse(grez, rl);
        free(grez);
        if (!brutto || codice_errore(brutto) != -32700) {
            fprintf(stderr, "GATE [M1] ROTTO: JSON rotto != -32700\n");
            return 1;
        }
        json_libera(brutto);

        r = chiama(s, "{\"jsonrpc\":\"2.0\",\"id\":4,"
                      "\"method\":\"tools/call\",\"params\":"
                      "{\"name\":\"non_esiste\",\"arguments\":{}}}");
        if (codice_errore(r) != -32602) {
            fprintf(stderr, "GATE [M1] ROTTO: tool sconosciuto != -32602\n");
            return 1;
        }
        json_libera(r);

        char *nuda = grezzo(s, "{\"jsonrpc\":\"2.0\","
                              "\"method\":\"notifications/initialized\"}",
                            NULL);
        if (nuda) {
            fprintf(stderr, "GATE [M1] ROTTO: la notifica ha risposto\n");
            free(nuda);
            return 1;
        }
    }

    /* ---- il contatore del server non mente */
    {
        uint64_t rich = 0, bytep = 0;
        mcp_contatori(s, &rich, &bytep);
        if (rich != chiamate) {
            fprintf(stderr, "GATE ROTTO: il contatore dice %llu, il banco"
                            " ha contato %llu\n",
                    (unsigned long long)rich,
                    (unsigned long long)chiamate);
            return 1;
        }
        printf("contatore onesto: %llu richieste, %llu byte di payload"
               " spediti all'agente\n\n",
               (unsigned long long)rich, (unsigned long long)bytep);
    }

    /* ---- [M16] la ricerca permissiva (capitolo 16) */
    printf("[M16] cerca: la permissivita' e' la cura — i fallimenti"
           " misurati di gBench fase 2...\n");
    {
        /* le chiavi del caso misurato, coi distrattori VERI: chi cerca
         * "aws" vuole secrets/password-aws, non in-corso/aws-migration */
        const char *seed[][2] = {
            { "secrets/password-aws",     "valore-esempio-ruotato" },
            { "secrets/password-grafana", "gf-admin-2026" },
            { "secrets/password-aurora",  "aurora-pg-01" },
            { "in-corso/aws-migration",   "spostare gli indici" },
            { "note/grafana-dashboard",   "la dashboard rotta" },
        };
        int ie = 0;
        for (size_t i = 0; i < sizeof seed / sizeof seed[0]; i++) {
            char args[192];
            snprintf(args, sizeof args,
                     "{\"key\":\"%s\",\"value\":\"%s\"}",
                     seed[i][0], seed[i][1]);
            jval_t *p = tool_e(s, "put", args, &ie);
            if (ie) {
                fprintf(stderr, "GATE [M16] ROTTO: la put di %s\n",
                        seed[i][0]);
                return 1;
            }
            json_libera(p);
        }

        /* 1. i TRE casi misurati: chiave giusta in testa, confidenza
         * dichiarata >= 0.90 e MAI 1.0 (quello e' dell'esatto) */
        const struct {
            const char *query;
            const char *attesa;
        } casi[] = {
            { "aws",              "secrets/password-aws" },
            { "password-grafana", "secrets/password-grafana" },
            { "grafana",          "secrets/password-grafana" },
        };
        for (size_t i = 0; i < sizeof casi / sizeof casi[0]; i++) {
            char args[192];
            snprintf(args, sizeof args, "{\"query\":\"%s\"}", casi[i].query);
            jval_t *p = tool(s, "search", args);
            if (p->tipo != J_ARR || p->n == 0) {
                fprintf(stderr, "GATE [M16] ROTTO: cerca \"%s\" non trova"
                                " niente\n", casi[i].query);
                return 1;
            }
            size_t kl = 0;
            const char *ck = json_str(json_get(p->figli[0], "key"), &kl);
            int ok = 0;
            double conf = json_num(json_get(p->figli[0], "confidence"), &ok);
            if (!ck || strcmp(ck, casi[i].attesa) != 0) {
                fprintf(stderr, "GATE [M16] ROTTO: cerca \"%s\" mette in"
                                " testa \"%s\", non \"%s\"\n",
                        casi[i].query, ck ? ck : "(niente)", casi[i].attesa);
                return 1;
            }
            if (!ok || conf < 0.90 || conf > 0.95) {
                fprintf(stderr, "GATE [M16] ROTTO: la confidenza di \"%s\""
                                " e' %.3f (attesa 0.90..0.95)\n",
                        casi[i].query, conf);
                return 1;
            }
            printf("     \"%s\" -> posizione 1: %s, confidenza %.3f"
                   " (%zu voci)\n", casi[i].query, ck, conf, p->n);
            json_libera(p);
        }

        /* 2a. il NAMESPACE OMESSO: la traccia del 0.5B mandava "aws"
         * senza "secrets/"; qui il namespace manca del tutto */
        {
            jval_t *p = tool(s, "search", "{\"query\":\"password-aws\"}");
            size_t kl = 0;
            const char *ck = (p->tipo == J_ARR && p->n > 0)
                           ? json_str(json_get(p->figli[0], "key"), &kl)
                           : NULL;
            if (!ck || strcmp(ck, "secrets/password-aws") != 0) {
                fprintf(stderr, "GATE [M16] ROTTO: il namespace omesso non"
                                " si ricuce\n");
                return 1;
            }
            printf("     namespace omesso: \"password-aws\" -> %s in testa\n",
                   ck);
            json_libera(p);
        }

        /* 2b. il REFUSO di un carattere: la chiave si trova, ma la
         * confidenza scende e lo DICHIARA (e batte il match in
         * mezzo alla chiave: grafana e' il NOME, non un pezzo) */
        {
            jval_t *p = tool(s, "search", "{\"query\":\"grafna\"}");
            size_t kl = 0;
            int ok = 0;
            const jval_t *primo = (p->tipo == J_ARR && p->n > 0)
                                ? p->figli[0] : NULL;
            const char *ck = json_str(json_get(primo, "key"), &kl);
            double conf = json_num(json_get(primo, "confidence"), &ok);
            if (!ck || strcmp(ck, "secrets/password-grafana") != 0 ||
                    !ok || conf < 0.60 || conf >= 0.90) {
                fprintf(stderr, "GATE [M16] ROTTO: il refuso \"grafna\" non"
                                " trova la chiave, o la confidenza non"
                                " scende (%.3f in testa: %s)\n",
                        ok ? conf : -1.0, ck ? ck : "(niente)");
                return 1;
            }
            printf("     refuso di un carattere: \"grafna\" -> %s,"
                   " confidenza %.3f (piu' bassa, e lo dice)\n", ck, conf);
            json_libera(p);
        }

        /* 2b-bis. la query del 3B (48 chiamate su 48 a chiedi con
         * query fuzzy, 25 portate a casa): "aws-contraseno" — il
         * token inventato NON azzera la permissivita': la chiave
         * giusta entra lo stesso, con la confidenza DICHIARATA bassa.
         * E' il "forse" del filtro, distinto dal "si'" */
        {
            jval_t *p = tool(s, "search",
                             "{\"query\":\"aws-contraseno\"}");
            size_t kl = 0;
            int ok = 0;
            const jval_t *primo = (p->tipo == J_ARR && p->n > 0)
                                ? p->figli[0] : NULL;
            const char *ck = json_str(json_get(primo, "key"), &kl);
            double conf = json_num(json_get(primo, "confidence"), &ok);
            if (!ck || strcmp(ck, "secrets/password-aws") != 0 ||
                    !ok || conf >= 0.60) {
                fprintf(stderr, "GATE [M16] ROTTO: la query del 3B non"
                                " trova piu' la chiave, o la confidenza"
                                " non e' bassa (%.3f: %s)\n",
                        ok ? conf : -1.0, ck ? ck : "(niente)");
                return 1;
            }
            printf("     la query del 3B \"aws-contraseno\" -> %s,"
                   " confidenza %.3f: il forse si dichiara\n", ck, conf);
            json_libera(p);
        }

        /* 2c. la query che NON c'e': la scelta dichiarata e' il
         * SILENZIO (array vuoto), non un errore e non una lista
         * d'occasione per fare numero [M4] */
        {
            jval_t *p = tool(s, "search",
                             "{\"query\":\"zanzibar-quarzo\"}");
            if (p->tipo != J_ARR || p->n != 0) {
                fprintf(stderr, "GATE [M16] ROTTO: la query che non c'e'"
                                " non tace (%zu voci)\n",
                        p->tipo == J_ARR ? p->n : (size_t)0);
                return 1;
            }
            printf("     query che non c'e': array vuoto — il silenzio e'"
                   " la risposta scelta\n");
            json_libera(p);
        }

        /* 3. N e byte_max rispettati: k taglia la classifica, il
         * budget TAGLIA E CONTA (omessi dichiarati [M13]) */
        {
            jval_t *p = tool(s, "search",
                             "{\"query\":\"password\",\"k\":2}");
            if (p->tipo != J_ARR || p->n != 2) {
                fprintf(stderr, "GATE [M16] ROTTO: k=2 -> %zu voci\n",
                        p->tipo == J_ARR ? p->n : (size_t)0);
                return 1;
            }
            json_libera(p);
            p = tool(s, "search", "{\"query\":\"password\",\"k\":32}");
            size_t totali = p->tipo == J_ARR ? p->n : 0;
            if (totali != 3) {
                fprintf(stderr, "GATE [M16] ROTTO: \"password\" ha %zu"
                                " chiavi, attese 3\n", totali);
                return 1;
            }
            json_libera(p);
            size_t plen = 0;
            int ie2 = 0;
            p = tool_misurato(s, "search",
                              "{\"query\":\"password\",\"byte_max\":120}",
                              &ie2, &plen);
            const jval_t *tro = json_get(p, "matches");
            double om = json_num(json_get(p, "omitted"), NULL);
            if (ie2 || !tro || tro->tipo != J_ARR ||
                    (double)tro->n + om != 3.0) {
                fprintf(stderr, "GATE [M16] ROTTO: il budget non conta le"
                                " omesse (%zu + %.0f != 3)\n",
                        tro && tro->tipo == J_ARR ? tro->n : (size_t)0, om);
                return 1;
            }
            if (plen > 120) {
                fprintf(stderr, "GATE [M16] ROTTO: payload %zu byte oltre"
                                " il budget di 120\n", plen);
                return 1;
            }
            printf("     k=2 -> 2 voci; byte_max 120 -> %zu voci + %.0f"
                   " omesse dichiarate, %zu byte\n", tro->n, om, plen);
            json_libera(p);
        }

        /* 4. la classifica e' DETERMINISTICA [M16]: la stessa domanda
         * due volte, byte per byte la stessa risposta (nessun hash,
         * nessun orologio) */
        {
            const char *req =
                "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\","
                "\"params\":{\"name\":\"search\",\"arguments\":"
                "{\"query\":\"password\"}}}";
            char *r1 = grezzo(s, req, NULL);
            char *r2 = grezzo(s, req, NULL);
            int diversi = (!r1 || !r2 || strcmp(r1, r2) != 0);
            free(r1);
            free(r2);
            if (diversi) {
                fprintf(stderr, "GATE [M16] ROTTO: la classifica non e'"
                                " deterministica\n");
                return 1;
            }
            printf("     due run identiche: la stessa classifica, byte per"
                   " byte\n");
        }

        /* 5. IL LIMITE SUPERIORE E' IN BYTE, NON IN LETTERE (17-12).
         * Il range completo si scriveva con quattro lettere U+00FF — otto
         * byte in UTF-8 — passate con lunghezza 4: il limite vero era
         * 0xC3 0xBF 0xC3 0xBF, quindi ogni chiave il cui PRIMO byte sta
         * sopra 0xC4 (greco, cirillico, CJK, emoji) restava fuori
         * dall'intervallo per sempre. Non un errore: `search` rispondeva
         * `[]`, `open` rispondeva `null`, e il `get` esatto la trovava.
         * Cecita' silenziosa della ricerca, non perdita di dato. Le chiavi
         * si scrivono con le escape universali C11 (`\u03A9` = omega): il
         * file resta ASCII e sul filo viaggiano UTF-8 veri. */
        {
            static const char OMEGA[] = "\u03A9mega-prima";
            static const char ALFA[]  = "\u0391lfa-seconda";
            static const char *greche[][2] = {
                { OMEGA, "prima-della-omega" },
                { ALFA,  "alfa-seconda" },
            };
            int ieg = 0;
            for (size_t i = 0; i < 2; i++) {
                char args[192];
                snprintf(args, sizeof args,
                         "{\"key\":\"%s\",\"value\":\"%s\"}",
                         greche[i][0], greche[i][1]);
                jval_t *pg = tool_e(s, "put", args, &ieg);
                json_libera(pg);
                if (ieg) {
                    fprintf(stderr, "GATE [M16] ROTTO: la put di una chiave"
                                    " che comincia sopra U+00FF\n");
                    return 1;
                }
            }
            /* a. `search` la trova: la query e' la coda della chiave */
            {
                jval_t *pg = tool(s, "search",
                                  "{\"query\":\"omega-prima\"}");
                int vista = 0;
                if (pg && pg->tipo == J_ARR) {
                    for (size_t i = 0; i < pg->n; i++) {
                        size_t kl = 0;
                        const char *ck = json_str(json_get(pg->figli[i], "key"),
                                                  &kl);
                        if (ck && kl == strlen(OMEGA) &&
                                memcmp(ck, OMEGA, kl) == 0)
                            vista = 1;
                    }
                }
                json_libera(pg);
                if (!vista) {
                    fprintf(stderr, "GATE [M16] ROTTO: una chiave che comincia"
                                    " sopra U+00FF non torna da search — il"
                                    " limite superiore dell'intervallo taglia"
                                    " l'alfabeto\n");
                    return 1;
                }
                printf("     search trova la chiave che comincia sopra"
                       " U+00FF\n");
            }
            /* b. `open` esiste solo nel profilo small [M17]: il secondo
             *    salto si prova li', su un server suo in RAM. */
            {
                mcp_t *sg = mcp_apri(NULL, 0, NULL);
                if (!sg) {
                    fprintf(stderr, "GATE [M16] ROTTO: il server small per il"
                                    " gate\n");
                    return 1;
                }
                mcp_profilo_imposta(sg, 1);
                char args[192];
                snprintf(args, sizeof args,
                         "{\"key\":\"%s\",\"value\":\"%s\"}",
                         OMEGA, "prima-della-omega");
                int ies = 0;
                jval_t *pg = tool_e(sg, "remember", args, &ies);
                json_libera(pg);
                int risolta = 0;
                if (!ies) {
                    pg = tool(sg, "open", "{\"key\":\"omega-prima\"}");
                    size_t kl = 0;
                    const char *ck = json_str(json_get(pg, "key"), &kl);
                    risolta = (ck && kl == strlen(OMEGA) &&
                               memcmp(ck, OMEGA, kl) == 0);
                    json_libera(pg);
                }
                mcp_chiudi(sg);
                if (!risolta) {
                    fprintf(stderr, "GATE [M16] ROTTO: open non risolve una"
                                    " chiave che comincia sopra U+00FF\n");
                    return 1;
                }
                printf("     open risolve la chiave col namespace omesso\n");
            }
            for (size_t i = 0; i < 2; i++) {
                char args[96];
                snprintf(args, sizeof args, "{\"key\":\"%s\"}", greche[i][0]);
                jval_t *pg = tool_e(s, "delete", args, &ieg);
                json_libera(pg);
            }
        }

        /* pulizia: il banco non lascia chiavi di scena nell'arena */
        for (size_t i = 0; i < sizeof seed / sizeof seed[0]; i++) {
            char args[96];
            snprintf(args, sizeof args, "{\"key\":\"%s\"}", seed[i][0]);
            jval_t *p = tool_e(s, "delete", args, &ie);
            json_libera(p);
            if (ie) {
                fprintf(stderr, "GATE [M16] ROTTO: la pulizia di %s\n",
                        seed[i][0]);
                return 1;
            }
        }
    }

    /* ---- [M17] il profilo small: tre verbi, e l'errore che insegna */
    printf("[M16][M17] il profilo small: tre verbi, e l'errore che"
           " insegna...\n");
    {
        /* un server SUO, in RAM: il profilo small e' una connessione
         * diversa, e non si contende il db col padrone [I11] */
        mcp_t *sm = mcp_apri(NULL, 0, NULL);
        if (!sm) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        mcp_profilo_imposta(sm, 1);
        if (mcp_profilo(sm) != 1) {
            fprintf(stderr, "GATE [M17] ROTTO: il profilo non si imposta\n");
            return 1;
        }
        jval_t *p = chiama(sm, "{\"jsonrpc\":\"2.0\",\"id\":1,"
                               "\"method\":\"tools/list\"}");
        const jval_t *tl = json_get(json_get(p, "result"), "tools");
        if (!tl || tl->tipo != J_ARR || tl->n != 3) {
            fprintf(stderr, "GATE [M17] ROTTO: tools/list in profilo small"
                            " elenca %zu verbi, non 3\n",
                    tl && tl->tipo == J_ARR ? tl->n : (size_t)0);
            return 1;
        }
        /* il valore scritto qui sotto, e la sua lunghezza VERA: il gate
         * non incolla un 12 a memoria (un valore cambiato non deve poter
         * far passare in silenzio un byte_totali sbagliato) */
        static const char valore_scritto[] = "valore-esempio";
        const char *attesi[3] = { "search", "open", "remember" };
        int visti[3] = { 0, 0, 0 };
        for (size_t i = 0; i < tl->n; i++) {
            const char *nome = json_str(json_get(tl->figli[i], "name"), NULL);
            int quale = -1;
            for (int j = 0; j < 3; j++)
                if (nome && strcmp(nome, attesi[j]) == 0)
                    quale = j;
            if (quale < 0) {
                fprintf(stderr, "GATE [M17] ROTTO: nel profilo small c'e'"
                                " \"%s\", che non e' dei tre\n",
                        nome ? nome : "(niente)");
                return 1;
            }
            visti[quale] = 1;
        }
        if (!visti[0] || !visti[1] || !visti[2]) {
            fprintf(stderr, "GATE [M17] ROTTO: manca un verbo dei tre"
                            " (cerca %d, apri %d, ricorda %d)\n",
                    visti[0], visti[1], visti[2]);
            return 1;
        }
        printf("     tools/list in profilo small: 3 voci,"
               " cerca + apri + ricorda\n");
        json_libera(p);

        /* i tre verbi servono DAVVERO: ricorda scrive, cerca trova,
         * apri apre col budget (get e sbircia in un verbo solo) */
        int ie = 0;
        char args_ricorda[128];
        snprintf(args_ricorda, sizeof args_ricorda,
                 "{\"key\":\"secrets/password-aws\","
                 "\"value\":\"%s\"}", valore_scritto);
        p = tool_e(sm, "remember", args_ricorda, &ie);
        if (ie || !e_vero(p, "written")) {
            fprintf(stderr, "GATE [M17] ROTTO: ricorda non scrive\n");
            return 1;
        }
        json_libera(p);
        p = tool_e(sm, "search", "{\"query\":\"aws\"}", &ie);
        size_t kl = 0;
        const char *ck = (p->tipo == J_ARR && p->n > 0)
                       ? json_str(json_get(p->figli[0], "key"), &kl)
                       : NULL;
        if (ie || !ck || strcmp(ck, "secrets/password-aws") != 0) {
            fprintf(stderr, "GATE [M17] ROTTO: cerca in profilo small non"
                            " trova la chiave appena scritta\n");
            return 1;
        }
        json_libera(p);
        /* [S9] apri non ha manopole: il budget lo mette il layer (tetto
         * fisso 128 byte). Sotto il tetto il valore esce INTERO e troncato
         * falso (il gesto di get); la manopola rifiutata e il taglio
         * dichiarato sono i gate [S9] */
        p = tool_e(sm, "open", "{\"key\":\"secrets/password-aws\"}", &ie);
        size_t vlen = 0;
        int ok = 0;
        (void)json_str(json_get(p, "value"), &vlen);
        double bt = json_num(json_get(p, "total_bytes"), &ok);
        if (ie || vlen != sizeof valore_scritto - 1 || !ok ||
                bt != (double)(sizeof valore_scritto - 1) ||
                e_vero(p, "truncated")) {
            fprintf(stderr, "GATE [M17] ROTTO: apri non da' il valore intero"
                            " sotto il tetto del layer (vlen %zu, bt %.0f)\n",
                    vlen, bt);
            return 1;
        }
        json_libera(p);
        printf("     ricorda scrive, cerca trova, apri apre il valore esatto"
               " (il tetto e' del layer: gate [S9])\n");

        /* 3b. IN SMALL LA MANOPOLA CHE SPEGNE LA RISPOSTA NON ESISTE.
         * `with_values` era l'unica manopola dei valori lasciata al
         * modello, ed e' l'unica che spegne la risposta: il 17-12, in fase
         * 10, lo 0.5B l'ha messa a false da solo in 22 campioni su 48 e ha
         * risposto con la CHIAVE al posto del valore (39,58% contro
         * l'83,33% dei lettori lessicali). Il layer decide, come per i
         * budget [S9](2): se il modello la chiede, l'errore lo dice; e la
         * stessa ricerca, senza la manopola, deve portare il valore. */
        {
            const char *con_valori_spenti =
                "{\"query\":\"aws\",\"with_values\":false}";
            p = tool_e(sm, "search", con_valori_spenti, &ie);
            size_t el = 0;
            const char *err = json_str(json_get(p, "error"), &el);
            if (!ie || !err || !strstr(err, "with_values")) {
                fprintf(stderr, "GATE [M17] ROTTO: in small `with_values` non"
                                " e' rifiutata con un errore che la nomina\n");
                return 1;
            }
            json_libera(p);
            p = tool_e(sm, "search", "{\"query\":\"aws\"}", &ie);
            size_t vl = 0;
            const char *valore = (p->tipo == J_ARR && p->n > 0)
                               ? json_str(json_get(p->figli[0], "value"), &vl)
                               : NULL;
            if (ie || !valore || vl == 0) {
                fprintf(stderr, "GATE [M17] ROTTO: in small la ricerca non"
                                " porta il valore (e' il senso del profilo)\n");
                return 1;
            }
            json_libera(p);
            printf("     in small `with_values` e' del layer: chiesta,"
                   " rifiutata; la ricerca porta il valore\n");
        }

        /* 3c. L'ANNUNCIO E IL RIFIUTO NON POSSONO CONTRADDIRSI.
         * `tools/list` e' il contratto che il modello legge, e la faccia
         * small annunciava `with_values` mentre il server la RIFIUTAVA:
         * il 17-12 (fase 10, 0.5B) lo schema gliel'ha messa in mano e il
         * modello l'ha mandata in 22 campioni su 48, perdendo il turno in
         * tutti e 22 — 39,58% contro 83,33% dei lettori lessicali. Una
         * manopola annunciata e poi negata non e' una manopola: e' una
         * trappola, e questo gate la smonta. Il gate NON conosce i nomi:
         * legge gli argomenti ANNUNCIATI da ciascun verbo e prova a
         * mandarli, uno per uno; se il profilo ne rifiuta uno, cade. La
         * lista qui sotto nomina solo i quattro storici, per dire in
         * chiaro che l'annuncio non deve tornarci. */
        {
            static const char *mai_annunciate[] = {
                "with_values", "byte_max", "value_max", "mode"
            };
            p = chiama(sm, "{\"jsonrpc\":\"2.0\",\"id\":3,"
                           "\"method\":\"tools/list\"}");
            const jval_t *tools = json_get(json_get(p, "result"), "tools");
            size_t provati = 0;
            for (size_t i = 0; tools && i < tools->n; i++) {
                const char *nome = json_str(json_get(tools->figli[i],
                                                     "name"), NULL);
                const jval_t *schema = json_get(tools->figli[i],
                                                "inputSchema");
                const jval_t *props = json_get(schema, "properties");
                const jval_t *req = json_get(schema, "required");
                if (!nome || !props || props->tipo != J_OBJ)
                    continue;
                for (size_t j = 0; j < props->n && props->chiavi; j++) {
                    const char *arg = props->chiavi[j];
                    const char *tipo = json_str(json_get(props->figli[j],
                                                         "type"), NULL);
                    if (!arg)
                        continue;
                    for (size_t m = 0; m < sizeof mai_annunciate /
                                             sizeof mai_annunciate[0]; m++)
                        if (strcmp(arg, mai_annunciate[m]) == 0) {
                            fprintf(stderr, "GATE [M17] ROTTO: la faccia"
                                    " small ANNUNCIA \"%s\" per \"%s\" e il"
                                    " profilo lo rifiuta: l'annuncio e il"
                                    " rifiuto non possono contraddirsi\n",
                                    arg, nome);
                            return 1;
                        }
                    /* gli obbligatori, poi questo: cosi' la chiamata e'
                     * valida e l'unica cosa che puo' dire di no e'
                     * l'argomento in prova */
                    char corpo[512];
                    size_t n = 0;
                    corpo[n++] = '{';
                    for (size_t r = 0; req && req->tipo == J_ARR &&
                             r < req->n; r++) {
                        const char *rn = json_str(req->figli[r], NULL);
                        if (!rn)
                            continue;
                        appendi_arg(corpo, sizeof corpo, &n, rn,
                                    json_str(json_get(json_get(props, rn),
                                                      "type"), NULL));
                    }
                    int obbligatorio = 0;
                    for (size_t r = 0; req && req->tipo == J_ARR &&
                             r < req->n; r++) {
                        const char *rn = json_str(req->figli[r], NULL);
                        if (rn && strcmp(rn, arg) == 0)
                            obbligatorio = 1;
                    }
                    if (!obbligatorio)
                        appendi_arg(corpo, sizeof corpo, &n, arg, tipo);
                    if (n + 1 >= sizeof corpo) {
                        fprintf(stderr, "GATE [M17] ROTTO: l'annuncio di"
                                " \"%s\" non sta in %zu byte\n", nome,
                                sizeof corpo);
                        return 1;
                    }
                    corpo[n++] = '}';
                    corpo[n] = '\0';

                    int e2 = 0;
                    jval_t *p2 = tool_e(sm, nome, corpo, &e2);
                    size_t el = 0;
                    const char *err = json_str(json_get(p2, "error"), &el);
                    int rifiutato = e2 && err &&
                                    strstr(err, "absent in this profile");
                    if (rifiutato) {
                        fprintf(stderr, "GATE [M17] ROTTO: \"%s\" annuncia"
                                " \"%s\" e poi lo rifiuta: %s\n",
                                nome, arg, err);
                        return 1;
                    }
                    json_libera(p2);
                    provati++;
                }
            }
            json_libera(p);
            if (provati < 5) {
                fprintf(stderr, "GATE [M17] ROTTO: annunciati %zu argomenti"
                        " nei tre verbi, non 5 (query, k, key, value): il"
                        " gate non ha letto lo schema\n", provati);
                return 1;
            }
            printf("     %zu argomenti annunciati, %zu accettati: nessun"
                   " annuncio che il profilo rifiuta\n", provati, provati);
        }

        /* 4. il verbo ESCLUSO: l'errore che insegna, col gemello
         * giusto dentro — e senza gemello, dice il profilo pieno */
        const struct {
            const char *verbo;
            const char *gemello;     /* NULL = nessun gemello */
            const char *args;
        } esclusi[] = {
            { "get",    "open",    "{\"key\":\"secrets/password-aws\"}" },
            { "ask", "search",   "{\"query\":\"aws\"}" },
            { "search_text", "search", "{\"query\":\"aws\"}" },
            { "put",    "remember", "{\"key\":\"k\",\"value\":\"v\"}" },
            { "save",  NULL,      "{\"name\":\"mai.db\"}" },
        };
        for (size_t i = 0; i < sizeof esclusi / sizeof esclusi[0]; i++) {
            p = tool_e(sm, esclusi[i].verbo, esclusi[i].args, &ie);
            if (!ie) {
                fprintf(stderr, "GATE [M17] ROTTO: \"%s\" non ha dichiarato"
                                " errore in profilo small\n",
                        esclusi[i].verbo);
                return 1;
            }
            size_t el = 0;
            const char *err = json_str(json_get(p, "error"), &el);
            /* l'ago e' la FRASE intera, non le lettere del verbo: `ask`
             * e `get` sono tre lettere e combacerebbero per caso dentro
             * un'altra parola — il verbo deve stare fra gli apici della
             * frase che insegna, o il gate non prova niente */
            char ago[96];
            snprintf(ago, sizeof ago, "the verb '%s' is not served",
                     esclusi[i].verbo);
            if (!err || !strstr(err, ago)) {
                fprintf(stderr, "GATE [M17] ROTTO: l'errore di \"%s\" non"
                                " nomina il verbo chiesto\n",
                        esclusi[i].verbo);
                return 1;
            }
            if (esclusi[i].gemello) {
                const char *sug = json_str(json_get(p, "hint"), &el);
                char ago_gemello[64];
                snprintf(ago_gemello, sizeof ago_gemello, "use '%s'",
                         esclusi[i].gemello);
                if (!sug || strcmp(sug, esclusi[i].gemello) != 0 ||
                        !strstr(err, ago_gemello)) {
                    fprintf(stderr, "GATE [M17] ROTTO: l'errore di \"%s\""
                                    " non rimanda a \"%s\"\n",
                            esclusi[i].verbo, esclusi[i].gemello);
                    return 1;
                }
                printf("     \"%s\" escluso -> l'errore insegna: usa"
                       " \"%s\"\n", esclusi[i].verbo, esclusi[i].gemello);
            } else {
                if (!strstr(err, "full profile")) {
                    fprintf(stderr, "GATE [M17] ROTTO: l'errore di \"%s\""
                                    " non dice che serve il profilo"
                                    " pieno\n", esclusi[i].verbo);
                    return 1;
                }
                printf("     \"%s\" escluso e senza gemello -> l'errore"
                       " dice: profilo pieno\n", esclusi[i].verbo);
            }
            json_libera(p);
        }

        /* il verbo che non esiste affatto resta lo sconosciuto di
         * [M1] (-32602 nel filo), non un errore di profilo */
        p = chiama(sm, "{\"jsonrpc\":\"2.0\",\"id\":9,\"method\":"
                       "\"tools/call\",\"params\":{\"name\":\"non_esiste\","
                       "\"arguments\":{}}}");
        if (codice_errore(p) != -32602) {
            fprintf(stderr, "GATE [M17] ROTTO: il verbo inventato non e'"
                            " lo sconosciuto di [M1]\n");
            return 1;
        }
        json_libera(p);

        mcp_chiudi(sm);
    }

    /* ---- [M18] il pacco del braccio prefill (capitolo 12, [P12]).
     * Il turno si serve da solo: le chiavi le sceglie il prefetcher, e
     * il layer non ha una soglia sua. Le soglie di questo gate sono
     * numeri: 1 voci al minimo e 4 al massimo (PREFETCH_PREDIZIONI_MAX),
     * confidenza strettamente dentro (0,1), payload intero <= byte_max,
     * e sul turno estraneo ZERO voci e ZERO byte — il silenzio e' il
     * risultato, non l'assenza di risultato [M4]. */
    printf("[M18] il pacco del braccio prefill: predizione, silenzio,"
           " budget...\n");
    {
        /* in RAM e con la SOLA fixture del banco: la predizione e'
         * relativa al turno e si spartisce fra TUTTE le chiavi vive,
         * quindi le 2000 chiavi del riempimento sarebbero rumore che
         * cambia la quota (non un caso piu' difficile: un caso falso) */
        mcp_t *sp = mcp_apri(NULL, 0, NULL);
        if (!sp) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        int ie = 0;
        /* la fixture del banco (demo_prefetch, [K5]/[C3]): venti chiavi
         * nella forma di banco/ddbb_memory.py — password, rinnovi,
         * contatti. Un valore LUNGO (300 byte) sul bersaglio del primo
         * gate: e' quello che il budget deve saper tagliare, e il taglio
         * deve dichiararsi (byte_totali) */
        char lungo[301];
        memset(lungo, 'k', 300);
        lungo[300] = '\0';
        const struct { const char *chiave; const char *valore; } fix[] = {
            { "secrets/password-github",     lungo },
            { "secrets/password-aws",        "aws-9931" },
            { "secrets/password-gitlab",     "gl-7712" },
            { "secrets/password-heroku",     "hk-3320" },
            { "secrets/password-netlify",    "nf-8842" },
            { "secrets/password-shopify",    "sh-5590" },
            { "secrets/password-twilio",     "tw-2201" },
            { "secrets/password-sentry",     "sn-6614" },
            { "subscriptions/github-renewal",  "2027-03-14" },
            { "subscriptions/aws-renewal",     "2027-01-09" },
            { "subscriptions/gitlab-renewal",  "2026-11-30" },
            { "subscriptions/heroku-renewal",  "2027-05-02" },
            { "subscriptions/netlify-renewal", "2026-12-18" },
            { "subscriptions/shopify-renewal", "2027-02-27" },
            { "contacts/john-smith-email",     "john@example.com" },
            { "contacts/maria-garcia-email",   "maria@example.com" },
            { "contacts/li-wei-email",         "li@example.com" },
            { "contacts/anna-mueller-email",   "anna@example.com" },
            { "contacts/yuki-tanaka-email",    "yuki@example.com" },
            { "contacts/omar-hassan-email",    "omar@example.com" },
        };
        enum { N_FIX = sizeof fix / sizeof fix[0] };   /* venti [M18] */
        for (size_t i = 0; i < N_FIX; i++) {
            char argf[512];
            snprintf(argf, sizeof argf,
                     "{\"key\":\"%s\",\"value\":\"%s\"}",
                     fix[i].chiave, fix[i].valore);
            jval_t *pf = tool_e(sp, "put", argf, &ie);
            json_libera(pf);
            if (ie) {
                fprintf(stderr, "GATE [M18] ROTTO: la put di %s\n",
                        fix[i].chiave);
                return 1;
            }
        }

        /* (a) IL RECALL: il turno che nomina il servizio porta la
         * chiave giusta, col valore del motore e la confidenza
         * dichiarata — che qui non e' mai 1.0 (quello e' l'esatto) */
        jval_t *pp = tool_e(sp, "prefill",
                            "{\"trace\":\"qual e' la password del mio"
                            " account github\"}", &ie);
        const jval_t *voci = json_get(pp, "entries");
        int okp = 0;
        double byte_a = json_num(json_get(pp, "byte"), &okp);
        int pos = 0;
        double conf = 0.0;
        size_t vlen = 0;
        if (!ie && voci && voci->tipo == J_ARR) {
            for (size_t i = 0; i < voci->n; i++) {
                const char *k = json_str(
                    json_get(voci->figli[i], "key"), NULL);
                if (k && strcmp(k, "secrets/password-github") == 0) {
                    pos = (int)i + 1;
                    int okc = 0;
                    conf = json_num(json_get(voci->figli[i], "confidence"),
                                    &okc);
                    if (!okc)
                        conf = 0.0;
                    const char *v = json_str(
                        json_get(voci->figli[i], "value"), &vlen);
                    if (!v)
                        vlen = 0;
                    break;
                }
            }
        }
        if (ie || !voci || voci->tipo != J_ARR || voci->n < 1 ||
                voci->n > 4 || pos < 1 || pos > 4) {
            fprintf(stderr, "GATE [M18] ROTTO: la chiave giusta non e' fra"
                            " le voci del pacco (posizione %d, %zu voci,"
                            " errore %d)\n",
                    pos, voci && voci->tipo == J_ARR ? voci->n : (size_t)0,
                    ie);
            return 1;
        }
        if (!(conf > 0.0 && conf < 1.0)) {
            fprintf(stderr, "GATE [M18] ROTTO: la confidenza dichiarata e'"
                            " %.3f, non un \"forse\" dentro (0,1)\n", conf);
            return 1;
        }
        if (vlen != 300) {
            fprintf(stderr, "GATE [M18] ROTTO: il valore nel pacco e' %zu"
                            " byte, non i 300 del motore\n", vlen);
            return 1;
        }
        if (!okp || byte_a <= 0.0 || e_vero(pp, "truncated")) {
            fprintf(stderr, "GATE [M18] ROTTO: il pacco senza budget non"
                            " dichiara il suo peso (byte %s, troncato %d)\n",
                    okp ? "letto" : "absent", e_vero(pp, "truncated"));
            return 1;
        }
        printf("     (a) \"...password del mio account github\" -> %d. %s,"
               " confidenza %.3f, valore 300 byte, pacco %.0f byte\n",
               pos, "secrets/password-github", conf, byte_a);
        json_libera(pp);

        /* (b) IL SILENZIO: il turno estraneo non riceve niente. La
         * distribuzione piatta non stacca la prima chiave [P12] e il
         * pacco vuoto e' il risultato — mai un'invenzione [M4] */
        pp = tool_e(sp, "prefill",
                    "{\"trace\":\"quanto fa diciassette per ventitre\"}",
                    &ie);
        voci = json_get(pp, "entries");
        int okb = 0;
        double byte_b = json_num(json_get(pp, "byte"), &okb);
        if (ie || !voci || voci->tipo != J_ARR || voci->n != 0 ||
                !okb || byte_b != 0.0 || e_vero(pp, "truncated")) {
            fprintf(stderr, "GATE [M18] ROTTO: il turno estraneo ha ricevuto"
                            " un pacco (%zu voci, %.0f byte, troncato %d)\n",
                    voci && voci->tipo == J_ARR ? voci->n : (size_t)1,
                    okb ? byte_b : -1.0, e_vero(pp, "truncated"));
            return 1;
        }
        printf("     (b) turno estraneo -> 0 voci, 0 byte: il silenzio e'"
               " il risultato\n");
        json_libera(pp);

        /* (c1) IL BUDGET STRETTO: 80 byte. Nella cornice non entra
         * nessuna voce intera, e il pacco del silenzio troncato e' la
         * risposta onesta: payload <= 80, troncato SEMPRE scritto */
        size_t bp1 = 0;
        pp = tool_misurato(sp, "prefill",
                           "{\"trace\":\"qual e' la password del mio"
                           " account github\",\"byte_max\":80}", &ie, &bp1);
        voci = json_get(pp, "entries");
        int ok1 = 0;
        double byte1 = json_num(json_get(pp, "byte"), &ok1);
        int voci_intere = 0;
        for (size_t i = 0; voci && voci->tipo == J_ARR && i < voci->n; i++)
            if (!e_vero(voci->figli[i], "truncated"))
                voci_intere++;
        if (ie || bp1 > 80 || !ok1 || byte1 > 80.0 ||
                !e_vero(pp, "truncated") || voci_intere != 0) {
            fprintf(stderr, "GATE [M18] ROTTO: con byte_max 80 il payload e'"
                            " %zu byte, byte %.0f, troncato %d, voci intere"
                            " %d\n", bp1, ok1 ? byte1 : -1.0,
                    e_vero(pp, "truncated"), voci_intere);
            return 1;
        }
        printf("     (c1) byte_max 80 -> payload %zu byte <= 80, byte %.0f,"
               " troncato vero (%zu voci, nessuna intera)\n",
               bp1, byte1, voci && voci->tipo == J_ARR ? voci->n : (size_t)0);
        json_libera(pp);

        /* (c2) IL TAGLIO PER VOCE: 250 byte per una voce che ne pesa
         * ~370 intera. Entra tagliata e lo DICHIARA — troncato vero e
         * byte_totali 300, la dimensione vera del valore nel motore */
        size_t bp2 = 0;
        pp = tool_misurato(sp, "prefill",
                           "{\"trace\":\"qual e' la password del mio"
                           " account github\",\"byte_max\":250}", &ie, &bp2);
        voci = json_get(pp, "entries");
        int ok2 = 0;
        double byte2 = json_num(json_get(pp, "byte"), &ok2);
        int tagliata = 0, bt_ok = 0;
        size_t vlen2 = 0;
        for (size_t i = 0; voci && voci->tipo == J_ARR && i < voci->n; i++) {
            const char *k = json_str(json_get(voci->figli[i], "key"),
                                     NULL);
            if (!k || strcmp(k, "secrets/password-github") != 0)
                continue;
            int okbt = 0;
            double bt = json_num(json_get(voci->figli[i], "total_bytes"),
                                 &okbt);
            const char *v = json_str(json_get(voci->figli[i], "value"),
                                     &vlen2);
            if (e_vero(voci->figli[i], "truncated") && okbt && bt == 300.0 &&
                    v && vlen2 < 300)
                tagliata = 1;
            if (okbt)
                bt_ok = 1;
        }
        if (ie || bp2 > 250 || !ok2 || byte2 > 250.0 || !tagliata ||
                !e_vero(pp, "truncated")) {
            fprintf(stderr, "GATE [M18] ROTTO: con byte_max 250 il payload e'"
                            " %zu byte, byte %.0f, la voce da 300 byte"
                            " tagliata %d (byte_totali dichiarati %d),"
                            " troncato %d\n", bp2, ok2 ? byte2 : -1.0,
                    tagliata, bt_ok, e_vero(pp, "truncated"));
            return 1;
        }
        printf("     (c2) byte_max 250 -> payload %zu byte <= 250, byte %.0f,"
               " la voce da 300 byte entra tagliata (%zu mostrati) e lo"
               " dichiara: byte_totali 300\n", bp2, byte2, vlen2);
        json_libera(pp);

        /* (d) L'ERRORE CHE INSEGNA [M14]: la traccia mancante si nomina,
         * e un byte_max fuori range RIMANDA il valore ricevuto */
        pp = tool_e(sp, "prefill", "{}", &ie);
        size_t el = 0;
        const char *err = json_str(json_get(pp, "error"), &el);
        if (!ie || !err || !strstr(err, "trace")) {
            fprintf(stderr, "GATE [M18] ROTTO: la traccia mancante non e'"
                            " un errore che la nomina\n");
            return 1;
        }
        printf("     (d) traccia mancante -> l'errore la nomina\n");
        json_libera(pp);
        pp = tool_e(sp, "prefill",
                    "{\"trace\":\"ciao\",\"byte_max\":5000}", &ie);
        err = json_str(json_get(pp, "error"), &el);
        if (!ie || !err || !strstr(err, "byte_max") ||
                !strstr(err, "5000")) {
            fprintf(stderr, "GATE [M18] ROTTO: byte_max 5000 non insegna"
                            " (l'errore deve nominarlo e rimandare il"
                            " valore)\n");
            return 1;
        }
        printf("     (d) byte_max 5000 -> l'errore lo nomina e rimanda"
               " 5000\n");
        json_libera(pp);

        /* (e) IL LIMITE DICHIARATO della confidenza: la quota si
         * spartisce fra le chiavi DEL TURNO, quindi con UNA sola chiave
         * viva vale 1.000 per costruzione — e non e' la certezza
         * dell'esatto. Il contratto lo scrive; il banco lo prova,
         * perche' un limite non provato e' un limite scoperto in
         * produzione. */
        for (size_t i = 1; i < N_FIX; i++) {
            char argd[128];
            snprintf(argd, sizeof argd, "{\"key\":\"%s\"}",
                     fix[i].chiave);
            pp = tool_e(sp, "delete", argd, &ie);
            json_libera(pp);
            if (ie) {
                fprintf(stderr, "GATE [M18] ROTTO: la del di %s\n",
                        fix[i].chiave);
                return 1;
            }
        }
        pp = tool_e(sp, "prefill",
                    "{\"trace\":\"qual e' la password del mio"
                    " account github\"}", &ie);
        voci = json_get(pp, "entries");
        pos = 0;
        conf = 0.0;
        if (!ie && voci && voci->tipo == J_ARR && voci->n == 1) {
            const char *k = json_str(json_get(voci->figli[0], "key"),
                                     NULL);
            int okc = 0;
            conf = json_num(json_get(voci->figli[0], "confidence"), &okc);
            if (k && strcmp(k, "secrets/password-github") == 0 && okc)
                pos = 1;
        }
        if (pos != 1 || conf != 1.0) {
            fprintf(stderr, "GATE [M18] ROTTO: con una sola chiave viva la"
                            " quota deve valere 1.000 (e' la quota, non la"
                            " certezza): %d voce, confidenza %.3f\n",
                    pos, conf);
            return 1;
        }
        printf("     (e) una sola chiave viva -> la quota e' 1.000 per"
               " costruzione (il limite e' dichiarato, non scoperto)\n");
        json_libera(pp);

        /* (f) IL VERBO DI SERVIZIO in modo SMALL: `prefill` RISponde e NON
         * compare in tools/list. E' la porta che serve al braccio prefill
         * per misurare [C1] a parita' di catalogo piccolo (senza, il
         * confronto si farebbe con due cataloghi diversi) e il silenzio
         * nella lista e' cio' che tiene in piedi la promessa [S7]/[M17]
         * dei tre verbi. Tre numeri, tre asserzioni: 3 elencati, 0 dei
         * quali `prefill`, 1 pacco che risponde. */
        {
            mcp_t *sl = mcp_apri(NULL, 0, NULL);
            if (!sl || mcp_modo_imposta(sl, MCP_MODO_SMALL) != MCP_MODO_SMALL) {
                fprintf(stderr, "GATE [M18] ROTTO: la sessione small non"
                                " nasce\n");
                return 1;
            }
            jval_t *pj = tool(sl, "remember",
                              "{\"key\":\"secrets/password-grafana\","
                              "\"value\":\"7781\"}");
            json_libera(pj);
            jval_t *elenco = chiama(sl, "{\"jsonrpc\":\"2.0\",\"id\":2,"
                                        "\"method\":\"tools/list\"}");
            const jval_t *tl = json_get(json_get(elenco, "result"), "tools");
            int elencato = 0;
            for (size_t i = 0; tl && tl->tipo == J_ARR && i < tl->n; i++) {
                const char *n2 = json_str(json_get(tl->figli[i], "name"),
                                         NULL);
                if (n2 && strcmp(n2, "prefill") == 0)
                    elencato = 1;
            }
            if (!tl || tl->tipo != J_ARR || tl->n != 3 || elencato) {
                fprintf(stderr, "GATE [M18] ROTTO: in small tools/list deve"
                                " elencare 3 verbi e nessun `prefill`"
                                " (elenca %zu, prefill elencato %d)\n",
                        tl ? tl->n : (size_t)0, elencato);
                return 1;
            }
            json_libera(elenco);
            int ie2 = 0;
            pj = tool_e(sl, "prefill",
                        "{\"trace\":\"qual e' la password di"
                        " grafana?\"}", &ie2);
            const jval_t *voci2 = json_get(pj, "entries");
            size_t tot2 = voci2 && voci2->tipo == J_ARR ? voci2->n : 0;
            if (ie2 || tot2 == 0) {
                fprintf(stderr, "GATE [M18] ROTTO: in small `prefill` non"
                                " risponde (errore %d, %zu voci)\n",
                        ie2, tot2);
                return 1;
            }
            printf("     (f) verbo di servizio: in small 3 verbi elencati,"
                   " `prefill` NON c'e' e risponde lo stesso (%zu voci)\n",
                   tot2);
            json_libera(pj);
            mcp_chiudi(sl);
        }
        mcp_chiudi(sp);
    }

    /* ---- [M19] le metriche dell'arena sul filo (capitolo 19, [U1]).
     * Il visualizzatore del passo 2 NON apre il file: e' un CLIENTE e
     * chiede `metriche` al padrone [U5]. Qui il filo si confronta con
     * una SECONDA fonte — motore_metriche + motore_audit in-process —
     * e le soglie sono numeri:
     *   (a) vive.contate == motore_audit (il conto indipendente [I7])
     *   (b) vive.dichiarate == met.vive, e coerente vero
     *   (c) tick == 7: l'orologio che abbiamo MOSSO noi [I8]
     *   (d) arena.capacita_max e slot.totale == la struct del motore
     *   (e) `metriche` non e' in tools/list (14 elencati, zero
     *       metriche) ma RISponde: verbo di SERVIZIO [M18]
     *   (f) non prende ordini: un argomento in piu' non cambia la
     *       risposta (le due risposte, identiche byte per byte) */
    printf("[M19] le metriche dell'arena sul filo: il visualizzatore dal"
           " vivo...\n");
    {
        mcp_t *sm = mcp_apri(NULL, 0, NULL);   /* in RAM: nessun padrone */
        if (!sm) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        int ie = 0;
        for (int i = 0; i < 3; i++) {
            char args[128], k[32];
            snprintf(k, sizeof k, "m19/chiave-%d", i);
            snprintf(args, sizeof args,
                     "{\"key\":\"%s\",\"value\":\"v%d\"}", k, i);
            jval_t *p = tool_e(sm, "put", args, &ie);
            json_libera(p);
            if (ie) {
                fprintf(stderr, "GATE [M19] ROTTO: la put di %s\n", k);
                return 1;
            }
        }
        jval_t *p = tool_e(sm, "delete", "{\"key\":\"m19/chiave-1\"}", &ie);
        json_libera(p);
        if (ie) {
            fprintf(stderr, "GATE [M19] ROTTO: la del\n");
            return 1;
        }
        p = tool_e(sm, "advance", "{\"now\":7}", &ie);
        json_libera(p);
        if (ie) {
            fprintf(stderr, "GATE [M19] ROTTO: l'avanza al tick 7\n");
            return 1;
        }

        /* la seconda fonte: il motore, letto in-process */
        motore_metriche_t met;
        motore_metriche(mcp_motore(sm), &met);
        size_t dichiarate = 0;
        size_t contate = motore_audit(mcp_motore(sm), &dichiarate);

        jval_t *pm = tool_e(sm, "metrics", "{}", &ie);
        const jval_t *vive = json_get(pm, "live");
        const jval_t *arena = json_get(pm, "arena");
        const jval_t *slot = json_get(pm, "slots");
        int okc = 0, okd = 0, okt = 0, okk = 0, oks = 0;
        double c_contate = json_num(json_get(vive, "counted"), &okc);
        double c_dich = json_num(json_get(vive, "declared"), &okd);
        double tick = json_num(json_get(pm, "tick"), &okt);
        double cap_max = json_num(json_get(arena, "capacity_max"), &okk);
        double slot_tot = json_num(json_get(slot, "total"), &oks);
        if (ie || !vive || !arena || !slot) {
            fprintf(stderr, "GATE [M19] ROTTO: `metriche` non ha risposto\n");
            return 1;
        }
        if (!okc || (size_t)c_contate != contate || contate != 2) {
            fprintf(stderr, "GATE [M19] ROTTO: il filo conta %.0f vive, il"
                            " motore in-process %zu (attese 2: tre put, una"
                            " del)\n", okc ? c_contate : -1.0, contate);
            return 1;
        }
        if (!okd || (size_t)c_dich != met.vive || !e_vero(vive, "coherent")) {
            fprintf(stderr, "GATE [M19] ROTTO: dichiarate %.0f contro %zu del"
                            " motore, coerente %d\n", okd ? c_dich : -1.0,
                    met.vive, e_vero(vive, "coherent"));
            return 1;
        }
        if (!okt || tick != 7.0) {
            fprintf(stderr, "GATE [M19] ROTTO: il tick sul filo e' %.0f, non"
                            " i 7 che abbiamo mosso [I8]\n",
                    okt ? tick : -1.0);
            return 1;
        }
        if (!okk || (size_t)cap_max != met.capacita_max || !oks ||
                (size_t)slot_tot != met.slot) {
            fprintf(stderr, "GATE [M19] ROTTO: tetto %.0f contro %zu, slot"
                            " %.0f contro %zu\n", okk ? cap_max : -1.0,
                    met.capacita_max, oks ? slot_tot : -1.0, met.slot);
            return 1;
        }
        printf("     (a)(b)(c)(d) il filo e il motore sono d'accordo: %zu"
               " vive (contate e dichiarate), tick 7, tetto %zu, slot %zu\n",
               contate, met.capacita_max, met.slot);
        json_libera(pm);

        /* (e) servito e non elencato */
        jval_t *elenco = chiama(sm, "{\"jsonrpc\":\"2.0\",\"id\":3,\"method\":"
                                    "\"tools/list\"}");
        const jval_t *tl = json_get(json_get(elenco, "result"), "tools");
        int elencato = 0;
        for (size_t i = 0; tl && tl->tipo == J_ARR && i < tl->n; i++) {
            const char *n = json_str(json_get(tl->figli[i], "name"), NULL);
            if (n && strcmp(n, "metrics") == 0)
                elencato = 1;
        }
        if (!tl || tl->tipo != J_ARR || tl->n != 17 || elencato) {
            fprintf(stderr, "GATE [M19] ROTTO: tools/list deve elencare 17"
                            " verbi e nessun `metriche` (elenca %zu, elencato"
                            " %d)\n", tl ? tl->n : (size_t)0, elencato);
            return 1;
        }
        json_libera(elenco);
        printf("     (e) verbo di servizio: 17 elencati, `metriche` non c'e'"
               " e risponde lo stesso [M18]\n");

        /* (f) la misura non prende ordini: due risposte identiche */
        jval_t *p1 = tool_e(sm, "metrics", "{}", &ie);
        jval_t *p2 = tool_e(sm, "metrics", "{\"pinolo\":\"inutile\"}", &ie);
        jbuf_t b1, b2;
        int id1 = jbuf_init(&b1), id2 = jbuf_init(&b2);
        int uguali = 0;
        if (id1 == 0 && id2 == 0 && json_scrivi(&b1, p1) == 0 &&
                json_scrivi(&b2, p2) == 0 && b1.n == b2.n &&
                memcmp(b1.p, b2.p, b1.n) == 0)
            uguali = 1;
        jbuf_libera(&b1);
        jbuf_libera(&b2);
        json_libera(p1);
        json_libera(p2);
        if (!uguali) {
            fprintf(stderr, "GATE [M19] ROTTO: un argomento in piu' cambia la"
                            " risposta: `metriche` avrebbe preso ordini\n");
            return 1;
        }
        printf("     (f) un argomento in piu' non cambia la risposta: la"
               " misura non prende ordini\n");

        /* (g) LA MISURA NOMINA L'ALLOCAZIONE PIU' GRANDE [I16]. Fino al
         * 18-12 `metrics` taceva i 16 MiB della tabella LSH: la voce piu'
         * grossa del motore era l'unica invisibile a chi misura. Ora c'e', e
         * su un db appena aperto deve essere piccola. */
        {
            int okb = 0, okn = 0;
            jval_t *qm = tool_e(sm, "metrics", "{}", &ie);
            const jval_t *indice = json_get(qm, "index");
            double banchi = json_num(json_get(indice, "banks_bytes"), &okb);
            double bit = json_num(json_get(indice, "banks_bn"), &okn);
            int ok_gate = (ie == 0 && indice && okb && okn
                           && banchi > 0 && banchi <= 256.0 * 1024.0
                           && bit >= 10 && bit <= 17);
            if (!ok_gate)
                fprintf(stderr, "GATE [M19] ROTTO: `metrics` dice indice"
                                " %.0f byte / 2^%.0f — o non lo dice, o e' la"
                                " tabella fissa di prima\n", banchi, bit);
            else
                printf("     (g) la misura nomina l'indice: %.0f byte, 2^%.0f"
                       " bucket per banco a db vuoto\n", banchi, bit);
            json_libera(qm);
            if (!ok_gate)
                return 1;
        }
        mcp_chiudi(sm);
    }

    /* ---- [S7] il modo del db: tre promesse, un interruttore */
    printf("[S7] il modo del db: deterministico | addestrata | small —"
           " tre promesse sullo STESSO db...\n");
    {
        mcp_t *mo = mcp_apri(NULL, 0, NULL);   /* in RAM: nessun padrone
                                                * da contendere [I11] */
        if (!mo) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        int ie = 0;

        /* 1. alla nascita il modo e' DETERMINISTICO, e i verbi serviti
         * sono quattordici: giudica non c'e' (l'ha gia' preteso [M8]) */
        if (mcp_modo(mo) != MCP_MODO_DETERMINISTICO) {
            fprintf(stderr, "GATE [S7] ROTTO: alla nascita il modo non e'"
                            " deterministico\n");
            return 1;
        }
        jval_t *pi = chiama(mo, "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":"
                                "\"initialize\"}");
        const char *modo_init = json_str(
            json_get(json_get(json_get(pi, "result"), "serverInfo"), "mode"),
            NULL);
        if (!modo_init || strcmp(modo_init, "deterministic") != 0) {
            fprintf(stderr, "GATE [S7] ROTTO: initialize non dichiara il"
                            " modo (\"%s\")\n",
                    modo_init ? modo_init : "(niente)");
            return 1;
        }
        json_libera(pi);
        printf("     initialize dichiara il modo: \"deterministico\"\n");

        /* 2. la scena: due chiavi che si contendono il token \"tastiera\"
         * e la piu' CORTA vince col lessico di [M16] (17 caratteri
         * contro 21): l'ordine a freddo e' un fatto, non un'impressione */
        static const char *const scena7[][2] = {
            { "s7/tastiera-meccanica", "60 euro" },   /* 21 caratteri */
            { "s7/tastiera-memb",      "25 euro" },   /* 17 caratteri */
            { "s7/mouse-ottico",       "18 euro" },
        };
        for (size_t i = 0; i < sizeof scena7 / sizeof scena7[0]; i++) {
            char args[192];
            snprintf(args, sizeof args,
                     "{\"key\":\"%s\",\"value\":\"%s\"}",
                     scena7[i][0], scena7[i][1]);
            jval_t *p = tool_e(mo, "put", args, &ie);
            json_libera(p);
            if (ie) {
                fprintf(stderr, "GATE [S7] ROTTO: la put di %s\n",
                        scena7[i][0]);
                return 1;
            }
        }

        /* 3. DETERMINISTICO: la risposta e' l'array di sempre [M16] (il
         * modo non si paga in token quando e' quello di casa) e la
         * classifica e' quella fredda */
        jval_t *pfreddo = tool_e(mo, "search", "{\"query\":\"tastiera\"}",
                                 &ie);
        if (ie || pfreddo->tipo != J_ARR) {
            fprintf(stderr, "GATE [S7] ROTTO: in modo deterministico la"
                            " cerca non torna l'array di sempre\n");
            return 1;
        }
        const char *primo_freddo = s7_primo(pfreddo);
        if (!primo_freddo || strcmp(primo_freddo, "s7/tastiera-memb") != 0) {
            fprintf(stderr, "GATE [S7] ROTTO: la testa a freddo e' %s, non"
                            " la chiave piu' corta\n",
                    primo_freddo ? primo_freddo : "(niente)");
            return 1;
        }
        printf("     a freddo la testa e' la piu' corta: %s\n", primo_freddo);
        json_libera(pfreddo);

        /* 4. il giudizio e' SPENTO, e lo dice: la frase nomina il modo
         * che lo accende (un errore che insegna, non un silenzio) */
        jval_t *pg = tool_e(mo, "judge",
                            "{\"key\":\"s7/tastiera-meccanica\","
                            "\"useful\":true,\"query\":\"tastiera\"}", &ie);
        size_t el = 0;
        const char *err = json_str(json_get(pg, "error"), &el);
        if (!ie || !err || !strstr(err, "trained")) {
            fprintf(stderr, "GATE [S7] ROTTO: giudica in modo deterministico"
                            " non insegna il modo giusto\n");
            return 1;
        }
        json_libera(pg);
        /* e nemmeno una CHIAMATA puo' accendere l'apprendimento da sola */
        pg = tool_e(mo, "search",
                    "{\"query\":\"tastiera\",\"mode\":\"trained\"}", &ie);
        err = json_str(json_get(pg, "error"), &el);
        if (!ie || !err || !strstr(err, "deterministic")) {
            fprintf(stderr, "GATE [S7] ROTTO: cerca modo=addestrata su un db"
                            " deterministico non insegna\n");
            return 1;
        }
        json_libera(pg);
        /* e l'insegnamento vale nelle DUE direzioni: i verbi che esistono
         * solo nel modo small, chiesti a un db deterministico, rimandano
         * al gemello del profilo pieno (il pacchetto Python l'ha chiesto
         * e si e' sentito "serve il profilo pieno" mentre c'era) */
        const struct { const char *verbo; const char *gemello; } rovescio[] = {
            { "remember", "put" },
            { "open",    "get" },
        };
        for (size_t i = 0; i < sizeof rovescio / sizeof rovescio[0]; i++) {
            pg = tool_e(mo, rovescio[i].verbo,
                        "{\"key\":\"s7/x\",\"value\":\"1\"}", &ie);
            err = json_str(json_get(pg, "error"), &el);
            const char *sug = json_str(json_get(pg, "hint"), &el);
            if (!ie || !err || !sug || strcmp(sug, rovescio[i].gemello) != 0) {
                fprintf(stderr, "GATE [S7] ROTTO: \"%s\" in modo"
                                " deterministico non rimanda a \"%s\"\n",
                        rovescio[i].verbo, rovescio[i].gemello);
                return 1;
            }
            json_libera(pg);
        }
        printf("     e al rovescio: ricorda -> put, apri -> get\n");

        /* 5. ADDESTRATA: il modo si cambia a db vivo, senza perdere il
         * contenuto, e la risposta e' SEMPRE la forma a oggetto perche'
         * il modo c'e' sempre */
        if (mcp_modo_imposta(mo, MCP_MODO_ADDESTRATA) !=
                MCP_MODO_ADDESTRATA) {
            fprintf(stderr, "GATE [S7] ROTTO: il modo addestrata non si"
                            " imposta\n");
            return 1;
        }
        jval_t *pa = tool_e(mo, "search", "{\"query\":\"tastiera\"}", &ie);
        size_t ml = 0;
        const char *md = json_str(json_get(pa, "mode"), &ml);
        const char *mdb = json_str(json_get(pa, "db_mode"), &ml);
        if (ie || pa->tipo != J_OBJ || !md || strcmp(md, "trained") != 0 ||
                !mdb || strcmp(mdb, "trained") != 0) {
            fprintf(stderr, "GATE [S7] ROTTO: nel modo addestrata la cerca"
                            " non dichiara (modo \"%s\", modo_db \"%s\")\n",
                    md ? md : "(niente)", mdb ? mdb : "(niente)");
            return 1;
        }
        if (strcmp(s7_primo(pa), "s7/tastiera-memb") != 0) {
            fprintf(stderr, "GATE [S7] ROTTO: senza giudizi l'ordine"
                            " addestrato non e' quello freddo\n");
            return 1;
        }
        json_libera(pa);
        printf("     modo addestrata: la cerca dichiara modo_db, e senza"
               " giudizi l'ordine non si muove\n");

        /* 6. cinque giudizi: il fattore si accende, e senza ripetere il
         * modo a ogni chiamata (la promessa e' del db, non del cliente) */
        for (int i = 0; i < 5; i++) {
            jval_t *p = tool_e(mo, "judge",
                               "{\"key\":\"s7/tastiera-meccanica\","
                               "\"useful\":true,\"query\":\"tastiera\"}", &ie);
            json_libera(p);
            if (ie) {
                fprintf(stderr, "GATE [S7] ROTTO: il giudizio %d nel modo"
                                " addestrata\n", i);
                return 1;
            }
        }
        pa = tool_e(mo, "search", "{\"query\":\"tastiera\"}", &ie);
        jval_t *pe = tool_e(mo, "search",
                            "{\"query\":\"tastiera\",\"mode\":\"exact\"}",
                            &ie);
        const char *primo_add = s7_primo(pa);
        double c_add = s7_conf(pa, "s7/tastiera-meccanica");
        double c_esa = s7_conf(pe, "s7/tastiera-meccanica");
        if (ie || !primo_add || strcmp(primo_add, "s7/tastiera-meccanica")
                != 0) {
            fprintf(stderr, "GATE [S7] ROTTO: dopo 5 giudizi la testa e' %s,"
                            " non la chiave giudicata\n",
                    primo_add ? primo_add : "(niente)");
            return 1;
        }
        if (c_add < 0 || c_esa < 0 || !(c_add > c_esa)) {
            fprintf(stderr, "GATE [S7] ROTTO: la confidenza non sale per"
                            " default (%.3f addestrata vs %.3f esatta)\n",
                    c_add, c_esa);
            return 1;
        }
        /* la via di fuga: sullo STESSO db, la stessa domanda in esatta */
        if (!s7_primo(pe) || strcmp(s7_primo(pe), "s7/tastiera-memb") != 0) {
            fprintf(stderr, "GATE [S7] ROTTO: modo=esatta non riporta"
                            " l'ordine freddo\n");
            return 1;
        }
        printf("     col default del modo: meccanica in testa, confidenza"
               " %.3f (esatta %.3f); modo=esatta resta la via di fuga\n",
               c_add, c_esa);
        json_libera(pa);
        json_libera(pe);

        /* 7. TORNARE al deterministico SPEGNE il fattore: il log resta
         * nel db, ma e' INERTE — e la classifica torna quella fredda per
         * uguaglianza, non a occhio */
        if (mcp_modo_imposta(mo, MCP_MODO_DETERMINISTICO) !=
                MCP_MODO_DETERMINISTICO) {
            fprintf(stderr, "GATE [S7] ROTTO: il ritorno al"
                            " deterministico\n");
            return 1;
        }
        jval_t *pdop = tool_e(mo, "search", "{\"query\":\"tastiera\"}", &ie);
        if (ie || pdop->tipo != J_ARR) {
            fprintf(stderr, "GATE [S7] ROTTO: tornati al deterministico la"
                            " cerca non torna l'array di sempre\n");
            return 1;
        }
        if (!s7_primo(pdop) ||
                strcmp(s7_primo(pdop), "s7/tastiera-memb") != 0) {
            fprintf(stderr, "GATE [S7] ROTTO: il fattore imparato non e'"
                            " inerte (testa %s)\n",
                    s7_primo(pdop) ? s7_primo(pdop) : "(niente)");
            return 1;
        }
        json_libera(pdop);
        printf("     tornati al deterministico: la classifica e' quella"
               " fredda, il log imparato resta INERTE\n");

        /* 8. cancellare si puo' sempre: dimentica non e' un modo */
        jval_t *pdim = tool_e(mo, "forget", "{}", &ie);
        int okd = 0;
        double voci = json_num(json_get(pdim, "entries_forgotten"), &okd);
        if (ie || !okd || voci < 1) {
            fprintf(stderr, "GATE [S7] ROTTO: dimentica non e' servito in"
                            " modo deterministico (%.0f voci)\n", voci);
            return 1;
        }
        json_libera(pdim);
        printf("     dimentica e' servito anche qui: %.0f voci cancellate\n",
               voci);

        /* 9. SMALL: tre verbi, e il giudizio non c'e' */
        if (mcp_modo_imposta(mo, MCP_MODO_SMALL) != MCP_MODO_SMALL ||
                mcp_profilo(mo) != 1) {
            fprintf(stderr, "GATE [S7] ROTTO: il modo small e la vista del"
                            " profilo non coincidono\n");
            return 1;
        }
        jval_t *p = chiama(mo, "{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":"
                               "\"tools/list\"}");
        const jval_t *tl = json_get(json_get(p, "result"), "tools");
        if (!tl || tl->tipo != J_ARR || tl->n != 3) {
            fprintf(stderr, "GATE [S7] ROTTO: tools/list in modo small"
                            " elenca %zu verbi, non 3\n",
                    tl && tl->tipo == J_ARR ? tl->n : (size_t)0);
            return 1;
        }
        json_libera(p);
        pg = tool_e(mo, "judge",
                    "{\"key\":\"s7/tastiera-mecca\",\"useful\":true}",
                    &ie);
        err = json_str(json_get(pg, "error"), &el);
        if (!ie || !err || !strstr(err, "trained")) {
            fprintf(stderr, "GATE [S7] ROTTO: giudica in modo small non"
                            " manda al modo addestrata\n");
            return 1;
        }
        json_libera(pg);
        printf("     modo small: tre verbi, e il giudizio manda al modo"
               " addestrata\n");

        /* 10. un numero che non e' un modo non si indovina: -1, e lo
         * stato resta quello di prima (niente default silenziosi) */
        if (mcp_modo_imposta(mo, 7) != -1 ||
                mcp_modo(mo) != MCP_MODO_SMALL) {
            fprintf(stderr, "GATE [S7] ROTTO: un modo inventato e' stato"
                            " accettato\n");
            return 1;
        }
        printf("     modo 7: rifiutato (-1), lo stato resta small\n");

        mcp_chiudi(mo);
    }

    /* ---- [S8] la ricerca che risponde, l'apertura che risolve */
    printf("[S8] cerca che risponde e apri che risolve: il secondo salto"
           " non si chiede a un piccolo...\n");
    {
        mcp_t *m8 = mcp_apri(NULL, 0, NULL);
        if (!m8) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        mcp_modo_imposta(m8, MCP_MODO_SMALL);
        int ie8 = 0;
        static const char *const scena8[] = {
            "{\"key\":\"secrets/password-aws\","
            "\"value\":\"kadogalo\"}",
            "{\"key\":\"subscriptions/aws-renewal\","
            "\"value\":\"2027-03-14\"}",
        };
        for (size_t i = 0; i < sizeof scena8 / sizeof scena8[0]; i++) {
            jval_t *p8 = tool_e(m8, "remember", scena8[i], &ie8);
            json_libera(p8);
            if (ie8) {
                fprintf(stderr, "GATE [S8] ROTTO: la ricorda della scena\n");
                return 1;
            }
        }

        /* 1. nel modo small la ricerca RISPONDE: il valore c'e', col
         * patto [M12] scritto accanto (byte_totali + troncato) */
        jval_t *p8 = tool_e(m8, "search", "{\"query\":\"aws\"}", &ie8);
        const jval_t *prima = (p8 && p8->tipo == J_ARR && p8->n > 0)
                            ? p8->figli[0] : NULL;
        size_t vl8 = 0;
        const char *v8 = prima ? json_str(json_get(prima, "value"), &vl8)
                               : NULL;
        int ok8 = 0;
        double bt8 = prima ? json_num(json_get(prima, "total_bytes"), &ok8)
                           : 0.0;
        if (ie8 || !v8 || strcmp(v8, "kadogalo") != 0 ||
                !ok8 || bt8 != 8.0 || e_vero(prima, "truncated")) {
            fprintf(stderr, "GATE [S8] ROTTO: in small la cerca non porta"
                            " il valore della prima voce (%s)\n",
                    v8 ? v8 : "(niente)");
            return 1;
        }
        printf("     small: la prima voce porta il valore (\"%s\", %ld byte,"
               " troncato false)\n", v8, (long)bt8);
        json_libera(p8);


        /* 2. il budget per voce NON e' una manopola del modello [S9]: il
         * tetto e' FISSO a 128 byte e lo mette il layer. Un valore lungo
         * esce troncato, col troncato e i byte_totali VERI accanto */
        char lunga8[301];
        memset(lunga8, 'x', 300);
        lunga8[300] = '\0';
        char argl8[512];
        snprintf(argl8, sizeof argl8,
                 "{\"key\":\"secrets/s8-lungo\",\"value\":\"%s\"}",
                 lunga8);
        p8 = tool_e(m8, "remember", argl8, &ie8);
        json_libera(p8);
        if (ie8) {
            fprintf(stderr, "GATE [S8] ROTTO: la ricorda del valore lungo\n");
            return 1;
        }
        p8 = tool_e(m8, "search", "{\"query\":\"s8-lungo\"}", &ie8);
        prima = (p8 && p8->tipo == J_ARR && p8->n > 0) ? p8->figli[0] : NULL;
        vl8 = 0;
        v8 = prima ? json_str(json_get(prima, "value"), &vl8) : NULL;
        int ok8t = 0;
        double bt8t = prima ? json_num(json_get(prima, "total_bytes"), &ok8t)
                            : 0.0;
        if (ie8 || !v8 || vl8 != 128 || !ok8t || bt8t != 300.0 ||
                !e_vero(prima, "truncated")) {
            fprintf(stderr, "GATE [S8] ROTTO: il tetto del layer non taglia"
                            " a 128 byte o non lo dichiara (vlen %zu su"
                            " %.0f, troncato %d)\n", vl8,
                    ok8t ? bt8t : -1.0, prima ? e_vero(prima, "truncated") : 0);
            return 1;
        }
        printf("     300 byte -> %zu mostrati, byte_totali %.0f, troncato"
               " vero: il tetto e' del layer\n", vl8, bt8t);
        json_libera(p8);

        /* 3. con_valori:false NON e' piu' una manopola del modello.
         * Fino al 17-12 questo punto pretendeva il contrario — che in
         * small `with_values:false` togliesse il valore — e il gate
         * fissava un comportamento che fa MALE: la fase 10 ha misurato lo
         * 0.5B che se la spegneva da solo in 22 campioni su 48 e
         * rispondeva con la chiave al posto del valore (39,58% contro
         * l'83,33% dei lettori lessicali). Le altre due manopole dei byte
         * erano gia' vietate [S9](2); questa era l'unica che spegne la
         * risposta, ed e' la lezione del capitolo: **un gate che fissa il
         * comportamento sbagliato e' peggio di nessun gate** — era verde, e
         * difendeva il difetto. */
        p8 = tool_e(m8, "search",
                    "{\"query\":\"aws\",\"with_values\":false}", &ie8);
        {
            const char *err8 = p8 ? json_str(json_get(p8, "error"), NULL) : NULL;
            if (!ie8 || !err8 || !strstr(err8, "with_values")) {
                fprintf(stderr, "GATE [S8] ROTTO: in small con_valori:false"
                                " non e' rifiutata con un errore che la"
                                " nomina\n");
                json_libera(p8);
                return 1;
            }
        }
        printf("     con_valori:false: rifiutata con l'errore che insegna"
               " (il layer decide)\n");
        json_libera(p8);

        /* 4. apri RISOLVE la chiave col namespace omesso, e lo dichiara */
        p8 = tool_e(m8, "open", "{\"key\":\"aws-renewal\"}", &ie8);
        const char *k8 = p8 ? json_str(json_get(p8, "key"), NULL) : NULL;
        const char *r8 = p8 ? json_str(json_get(p8, "resolved_from"), NULL)
                            : NULL;
        const char *vv8 = p8 ? json_str(json_get(p8, "value"), NULL) : NULL;
        double c8 = p8 ? json_num(json_get(p8, "confidence"), &ok8) : 0.0;
        if (ie8 || !k8 || strcmp(k8, "subscriptions/aws-renewal") != 0 ||
                !r8 || strcmp(r8, "aws-renewal") != 0 ||
                !vv8 || strcmp(vv8, "2027-03-14") != 0 ||
                !ok8 || !(c8 > 0.0 && c8 <= 1.0)) {
            fprintf(stderr, "GATE [S8] ROTTO: apri non risolve la chiave"
                            " senza namespace (%s)\n", k8 ? k8 : "(niente)");
            return 1;
        }
        printf("     apri(\"aws-renewal\") -> %s, risolto_da \"%s\","
               " confidenza %.3f, valore \"%s\"\n", k8, r8, c8, vv8);
        json_libera(p8);

        /* 5. risolvi:false torna l'apertura esatta (null), e una chiave
         * che non esiste davvero resta null: non si inventa niente */
        p8 = tool_e(m8, "open",
                    "{\"key\":\"aws-renewal\",\"resolve\":false}",
                    &ie8);
        int nullo = (p8 && p8->tipo == J_NULL) ||
                    (p8 && p8->tipo == J_STR &&
                     strcmp(json_str(p8, NULL), "null") == 0);
        if (ie8 || !nullo) {
            fprintf(stderr, "GATE [S8] ROTTO: risolvi:false non torna"
                            " l'apertura esatta\n");
            return 1;
        }
        json_libera(p8);
        p8 = tool_e(m8, "open", "{\"key\":\"zzz-nulla\"}", &ie8);
        nullo = (p8 && p8->tipo == J_NULL) ||
                (p8 && p8->tipo == J_STR &&
                 strcmp(json_str(p8, NULL), "null") == 0);
        if (ie8 || !nullo) {
            fprintf(stderr, "GATE [S8] ROTTO: una chiave che non c'e' e'"
                            " stata inventata\n");
            return 1;
        }
        printf("     risolvi:false -> null; chiave inesistente -> null"
               " (l'invenzione non e' un servizio)\n");
        json_libera(p8);

        /* 6. nel modo DETERMINISTICO la risposta resta identica a prima:
         * nessun valore, a meno che non lo si chieda */
        mcp_modo_imposta(m8, MCP_MODO_DETERMINISTICO);
        p8 = tool_e(m8, "search", "{\"query\":\"aws\"}", &ie8);
        prima = (p8 && p8->tipo == J_ARR && p8->n > 0) ? p8->figli[0] : NULL;
        if (ie8 || !prima || json_get(prima, "value") != NULL) {
            fprintf(stderr, "GATE [S8] ROTTO: in deterministico la cerca"
                            " e' cambiata sotto i piedi\n");
            return 1;
        }
        json_libera(p8);
        p8 = tool_e(m8, "search",
                    "{\"query\":\"aws\",\"with_values\":true}", &ie8);
        prima = (p8 && p8->tipo == J_ARR && p8->n > 0) ? p8->figli[0] : NULL;
        if (ie8 || !prima || json_get(prima, "value") == NULL) {
            fprintf(stderr, "GATE [S8] ROTTO: con_valori:true non porta il"
                            " valore nei modi pieni\n");
            return 1;
        }
        printf("     deterministico: forma di sempre, e con_valori:true"
               " accende i valori\n");
        json_libera(p8);

        /* 7. le description dichiarano le promesse nuove [M8] — e si
         * leggono nel profilo dove i due verbi esistono: in small */
        mcp_modo_imposta(m8, MCP_MODO_SMALL);
        p8 = chiama(m8, "{\"jsonrpc\":\"2.0\",\"id\":3,\"method\":"
                        "\"tools/list\"}");
        const jval_t *tl8 = json_get(json_get(p8, "result"), "tools");
        int cerca_dice = 0, apri_dice = 0;
        for (size_t i = 0; tl8 && i < tl8->n; i++) {
            const char *nome8 = json_str(json_get(tl8->figli[i], "name"),
                                         NULL);
            const char *desc8 = json_str(json_get(tl8->figli[i],
                                                  "description"), NULL);
            if (!nome8 || !desc8)
                continue;
            if (strcmp(nome8, "search") == 0 && strstr(desc8, "CARRIES THE VALUE"))
                cerca_dice = 1;
            if (strcmp(nome8, "open") == 0 && strstr(desc8, "RESOLVES"))
                apri_dice = 1;
        }
        json_libera(p8);
        if (!cerca_dice || !apri_dice) {
            fprintf(stderr, "GATE [S8] ROTTO: le description non dichiarano"
                            " le promesse (cerca %d, apri %d)\n",
                    cerca_dice, apri_dice);
            return 1;
        }
        printf("     le description dichiarano le due promesse [M8]\n");
        mcp_chiudi(m8);
    }

    /* ---- [S9] due casi d'uso, due cataloghi */
    printf("[S9] il profilo small non annuncia ne' accetta le manopole:\n"
           "     ne' 'mode' ne' i budget (value_max, byte_max)...\n");
    {
        mcp_t *m9 = mcp_apri(NULL, 0, NULL);
        if (!m9) {
            fprintf(stderr, "memoria\n");
            return 1;
        }

        /* 1. nel profilo small il catalogo serve la faccia small: per
         * cerca e per apri NESSUNA manopola del budget e nessun 'modo',
         * nessuna parola 'addestrata', e in sua vece il tetto DICHIARATO
         * (128 byte, il numero del layer) */
        mcp_modo_imposta(m9, MCP_MODO_SMALL);
        jval_t *p9 = chiama(m9, "{\"jsonrpc\":\"2.0\",\"id\":7,"
                               "\"method\":\"tools/list\"}");
        const jval_t *tl9 = json_get(json_get(p9, "result"), "tools");
        jbuf_t sc9, de9, sa9, da9;
        if (jbuf_init(&sc9) != 0 || jbuf_init(&de9) != 0 ||
                jbuf_init(&sa9) != 0 || jbuf_init(&da9) != 0) {
            fprintf(stderr, "GATE [S9] ROTTO: memoria per gli schemi\n");
            return 1;
        }
        testo_di_tool(&sc9, tl9, "search", "inputSchema");
        testo_di_tool(&de9, tl9, "search", "description");
        testo_di_tool(&sa9, tl9, "open", "inputSchema");
        testo_di_tool(&da9, tl9, "open", "description");
        json_libera(p9);
        const char *st9 = sc9.p ? sc9.p : "";
        const char *dt9 = de9.p ? de9.p : "";
        const char *st9a = sa9.p ? sa9.p : "";
        const char *dt9a = da9.p ? da9.p : "";
        if (!*st9 || !*dt9 || !*st9a || !*dt9a) {
            fprintf(stderr, "GATE [S9] ROTTO: senza cerca o apri in"
                            " tools/list\n");
            return 1;
        }
        /* le manopole rimosse: ZERO occorrenze, schema E descrizione,
         * in entrambe le facce (una manopola annunciata e' una manopola
         * chiesta: e' il difetto che questa soglia inchioda) */
        int manopole = (strstr(st9, "value_max") != NULL) +
                       (strstr(st9, "byte_max") != NULL) +
                       (strstr(dt9, "value_max") != NULL) +
                       (strstr(dt9, "byte_max") != NULL) +
                       (strstr(st9a, "byte_max") != NULL) +
                       (strstr(dt9a, "byte_max") != NULL);
        int modo_nello_schema = strstr(st9, "\"mode\"") != NULL;
        int addestrata_in_desc = strstr(dt9, "trained") != NULL;
        int profilo_in_desc = strstr(dt9, "small profile") != NULL;
        int tetto_in_desc = (strstr(dt9, "128") != NULL) +
                            (strstr(dt9a, "128") != NULL);
        /* gli argomenti che il profilo HA davvero: due, non tre. Il
         * 17-12 (fase 10) qui c'era anche `with_values`, annunciata nello
         * schema di small e RIFIUTATA dal server: lo 0.5B l'ha presa
         * dallo schema e mandata in 22 campioni su 48, perdendo il turno
         * in tutti e 22 (39,58% invece di 83,33%). Il terzo argomento non
         * e' un argomento: era la trappola, e la soglia qui sotto la
         * tiene fuori dal catalogo. */
        int arg_cerca = (strstr(st9, "\"query\"") != NULL) +
                        (strstr(st9, "\"k\"") != NULL);
        int valori_nello_schema = strstr(st9, "\"with_values\"") != NULL;
        int arg_apri = (strstr(st9a, "\"key\"") != NULL) +
                       (strstr(st9a, "\"resolve\"") != NULL);
        jbuf_libera(&sc9);
        jbuf_libera(&de9);
        jbuf_libera(&sa9);
        jbuf_libera(&da9);
        if (manopole != 0 || modo_nello_schema || addestrata_in_desc ||
                !profilo_in_desc || tetto_in_desc != 2 ||
                valori_nello_schema || arg_cerca != 2 || arg_apri != 2) {
            fprintf(stderr, "GATE [S9] ROTTO: la faccia small e' sbagliata"
                            " (manopole %d su 6, 'modo' %d, 'addestrata' %d,"
                            " 'profilo small' %d, '128' nelle descrizioni"
                            " %d su 2, 'with_values' nello schema %d,"
                            " argomenti cerca %d su 2, apri %d su"
                            " 2)\n", manopole, modo_nello_schema,
                    addestrata_in_desc, profilo_in_desc, tetto_in_desc,
                    valori_nello_schema, arg_cerca, arg_apri);
            return 1;
        }
        printf("     small: cerca e apri senza valore_max ne' byte_max,"
               " senza 'modo', col tetto di 128 byte dichiarato\n");

        /* 2. LA POLITICA, UNA SOLA per tutta la faccia: chi manda lo
         * stesso una manopola che il profilo non ha riceve l'errore che
         * INSEGNA — la nomina, dice che decide il layer e il numero — e
         * non un silenzio che finge di averla girata */
        int ie9 = 0;
        static const char *const manopole9[][2] = {
            { "search", "value_max" },
            { "search", "byte_max" },
            { "open",  "byte_max" },
        };
        int insegnate = 0;
        for (size_t i = 0; i < sizeof manopole9 / sizeof manopole9[0]; i++) {
            char argh[128];
            if (strcmp(manopole9[i][0], "open") == 0)
                snprintf(argh, sizeof argh,
                         "{\"key\":\"s9/nota\",\"%s\":0}",
                         manopole9[i][1]);
            else
                snprintf(argh, sizeof argh, "{\"query\":\"x\",\"%s\":0}",
                         manopole9[i][1]);
            p9 = tool_e(m9, manopole9[i][0], argh, &ie9);
            const char *e9 = p9 ? json_str(json_get(p9, "error"), NULL)
                                : NULL;
            if (ie9 && e9 && strstr(e9, manopole9[i][1]) &&
                    strstr(e9, "128") && strstr(e9, "layer"))
                insegnate++;
            json_libera(p9);
        }
        if (insegnate != 3) {
            fprintf(stderr, "GATE [S9] ROTTO: le manopole mandate lo stesso"
                            " non ricevono l'errore che insegna (%d su 3)\n",
                    insegnate);
            return 1;
        }
        printf("     small: valore_max/byte_max -> errore che nomina"
               " l'argomento, il layer e i 128 byte (3 su 3)\n");

        /* 3. IL TETTO E' 128, e lo decide il layer: un valore di 300 byte
         * esce troncato a 128 col patto VERO accanto (byte_totali 300,
         * troncato vero) — nella voce di cerca e nel valore di apri */
        char lunga9[301];
        memset(lunga9, 'x', 300);
        lunga9[300] = '\0';
        char argl9[512];
        snprintf(argl9, sizeof argl9,
                 "{\"key\":\"s9lungo/prova\",\"value\":\"%s\"}", lunga9);
        p9 = tool_e(m9, "remember", argl9, &ie9);
        json_libera(p9);
        if (ie9) {
            fprintf(stderr, "GATE [S9] ROTTO: la ricorda del valore lungo\n");
            return 1;
        }
        p9 = tool_e(m9, "search", "{\"query\":\"s9lungo\"}", &ie9);
        const jval_t *v9 = (p9 && p9->tipo == J_ARR && p9->n > 0)
                         ? p9->figli[0] : NULL;
        const char *k9 = v9 ? json_str(json_get(v9, "key"), NULL) : NULL;
        size_t vl9 = 0;
        const char *val9 = v9 ? json_str(json_get(v9, "value"), &vl9) : NULL;
        int okt9 = 0;
        double bt9 = v9 ? json_num(json_get(v9, "total_bytes"), &okt9) : 0.0;
        if (ie9 || !k9 || strcmp(k9, "s9lungo/prova") != 0 || !val9 ||
                vl9 != 128 || !okt9 || bt9 != 300.0 ||
                !e_vero(v9, "truncated")) {
            fprintf(stderr, "GATE [S9] ROTTO: la voce di cerca non e'"
                            " troncata al tetto di 128 (%zu mostrati su"
                            " %.0f, troncato %d)\n", vl9, okt9 ? bt9 : -1.0,
                    v9 ? e_vero(v9, "truncated") : 0);
            return 1;
        }
        json_libera(p9);
        p9 = tool_e(m9, "open", "{\"key\":\"s9lungo/prova\"}", &ie9);
        vl9 = 0;
        val9 = p9 ? json_str(json_get(p9, "value"), &vl9) : NULL;
        okt9 = 0;
        bt9 = p9 ? json_num(json_get(p9, "total_bytes"), &okt9) : 0.0;
        if (ie9 || !val9 || vl9 != 128 || !okt9 || bt9 != 300.0 ||
                !e_vero(p9, "truncated")) {
            fprintf(stderr, "GATE [S9] ROTTO: apri non e' troncato al tetto"
                            " di 128 (%zu mostrati su %.0f)\n", vl9,
                    okt9 ? bt9 : -1.0);
            return 1;
        }
        json_libera(p9);
        printf("     small: 300 byte -> 128 mostrati e 300 dichiarati, in"
               " cerca e in apri: il tetto e' del layer\n");

        /* 4. la ricerca normale del profilo small continua a funzionare
         * (il verbo non e' stato rotto dalla faccia nuova) */
        p9 = tool_e(m9, "remember", "{\"key\":\"s9/nota\","
                                   "\"value\":\"trentaquattro\"}", &ie9);
        json_libera(p9);
        if (ie9) {
            fprintf(stderr, "GATE [S9] ROTTO: la ricorda della scena\n");
            return 1;
        }
        p9 = tool_e(m9, "search", "{\"query\":\"s9\"}", &ie9);
        v9 = (p9 && p9->tipo == J_ARR && p9->n > 0) ? p9->figli[0] : NULL;
        val9 = v9 ? json_str(json_get(v9, "value"), NULL) : NULL;
        if (ie9 || !val9 || strcmp(val9, "trentaquattro") != 0) {
            fprintf(stderr, "GATE [S9] ROTTO: la cerca del profilo small non "
                            "trova piu' il valore\n");
            return 1;
        }
        printf("     small: cerca senza 'modo' risponde col valore (%s)\n",
               val9);
        json_libera(p9);

        /* 5. i modi PIENI non cambiano: le tre manopole restano
         * PUBBLICATE (lo schema) E IN FUNZIONE (il comportamento).
         * Due casi d'uso separati, non uno solo per tutti */
        mcp_modo_imposta(m9, MCP_MODO_DETERMINISTICO);
        p9 = chiama(m9, "{\"jsonrpc\":\"2.0\",\"id\":8,"
                        "\"method\":\"tools/list\"}");
        tl9 = json_get(json_get(p9, "result"), "tools");
        jbuf_t sp9;
        if (jbuf_init(&sp9) != 0) {
            fprintf(stderr, "GATE [S9] ROTTO: memoria per lo schema pieno\n");
            return 1;
        }
        testo_di_tool(&sp9, tl9, "search", "inputSchema");
        json_libera(p9);
        const char *sp = sp9.p ? sp9.p : "";
        int modo_pieno = strstr(sp, "\"mode\"") != NULL;
        int vmax_pieno = strstr(sp, "value_max") != NULL;
        int bmax_pieno = strstr(sp, "byte_max") != NULL;
        jbuf_libera(&sp9);
        if (!modo_pieno || !vmax_pieno || !bmax_pieno) {
            fprintf(stderr, "GATE [S9] ROTTO: nei modi pieni le manopole"
                            " sono sparite dallo schema di cerca (modo %d,"
                            " valore_max %d, byte_max %d)\n",
                    modo_pieno, vmax_pieno, bmax_pieno);
            return 1;
        }
        /* 5bis. e girano davvero: valore_max 4 taglia la voce a 4 byte su
         * 13 ("trentaquattro", troncato vero), byte_max 120 fa la forma a
         * OGGETTO con le omesse dichiarate [M13] */
        p9 = tool_e(m9, "search",
                    "{\"query\":\"s9/nota\",\"with_values\":true,"
                    "\"value_max\":4}", &ie9);
        v9 = (p9 && p9->tipo == J_ARR && p9->n > 0) ? p9->figli[0] : NULL;
        vl9 = 0;
        val9 = v9 ? json_str(json_get(v9, "value"), &vl9) : NULL;
        okt9 = 0;
        bt9 = v9 ? json_num(json_get(v9, "total_bytes"), &okt9) : 0.0;
        if (ie9 || !val9 || vl9 != 4 || !okt9 || bt9 != 13.0 ||
                !e_vero(v9, "truncated")) {
            fprintf(stderr, "GATE [S9] ROTTO: nei modi pieni valore_max non"
                            " taglia piu' (vlen %zu su %.0f)\n", vl9,
                    okt9 ? bt9 : -1.0);
            return 1;
        }
        json_libera(p9);
        p9 = tool_e(m9, "search",
                    "{\"query\":\"s9/nota\",\"byte_max\":120}", &ie9);
        const jval_t *tro9 = json_get(p9, "matches");
        okt9 = 0;
        double om9 = json_num(json_get(p9, "omitted"), &okt9);
        if (ie9 || !tro9 || tro9->tipo != J_ARR || !okt9 || om9 < 0.0) {
            fprintf(stderr, "GATE [S9] ROTTO: nei modi pieni byte_max non"
                            " fa piu' la forma a oggetto\n");
            return 1;
        }
        json_libera(p9);
        printf("     deterministico: 'modo', valore_max e byte_max restano"
               " nello schema E in funzione\n"
               "     (voce a %zu byte su %.0f, forma a oggetto con %.0f"
               " omesse)\n", vl9, bt9, om9);
        mcp_chiudi(m9);
    }

    /* ---- [S] la ricerca addestrata: il lessico che impara dai giudizi */
    /* [S7] il capitolo [S] parla DEL modo addestrata: qui il server di
     * scena cambia promessa, e la rimette a posto quando ha finito (i
     * gate che seguono — [I10], [W1], [M9], [I11] — tornano al
     * deterministico di casa). Nota che il cambio e' anche la prova che
     * il modo si cambia a db vivo senza perdere il contenuto. */
    if (mcp_modo_imposta(s, MCP_MODO_ADDESTRATA) != MCP_MODO_ADDESTRATA) {
        fprintf(stderr, "GATE [S7] ROTTO: il modo addestrata non si"
                        " imposta\n");
        return 1;
    }
    printf("[S] la ricerca addestrata: due modi, un giudizio, una versione...\n");
    {
        /* l'arena di scena: due prodotti che si contendono un token e un
         * terzo che non c'entra (il distrattore vero) */
        static const char *const scena[][2] = {
            { "prodotti/tastiera-meccanica", "60 euro" },
            { "prodotti/tastiera-membrana",  "25 euro" },
            { "prodotti/mouse-ottico",       "18 euro" },
        };
        for (size_t i = 0; i < sizeof scena / sizeof scena[0]; i++) {
            char args[256];
            snprintf(args, sizeof args,
                     "{\"key\":\"%s\",\"value\":\"%s\"}",
                     scena[i][0], scena[i][1]);
            int ie = 0;
            jval_t *p = tool_e(s, "put", args, &ie);
            json_libera(p);
            if (ie) {
                fprintf(stderr, "GATE [S] ROTTO: la put di %s\n", scena[i][0]);
                return 1;
            }
        }

        char indice_freddo[16] = "";
        /* [S2] a freddo i due modi sono IDENTICI: senza giudizi il fattore
         * vale 1.0, e non "circa 1.0" */
        jval_t *pe = tool(s, "search",
                          "{\"query\":\"tastiera\",\"mode\":\"exact\"}");
        jval_t *pa = tool(s, "search",
                          "{\"query\":\"tastiera\",\"mode\":\"trained\"}");
        const jval_t *te = json_get(pe, "matches");
        const jval_t *ta = json_get(pa, "matches");
        if (!stesse_voci(te, ta) || !te || te->n == 0) {
            fprintf(stderr, "GATE [S2] ROTTO: a freddo addestrata != esatta\n");
            return 1;
        }
        const char *ie1 = json_str(json_get(pe, "index"), NULL);
        const char *ia1 = json_str(json_get(pa, "index"), NULL);
        if (ia1)                 /* COPIA: il JSON muore al libera, e un
                                  * puntatore che gli sopravvive e' il bug
                                  * che questo gate ha preso al primo run */
            snprintf(indice_freddo, sizeof indice_freddo, "%s", ia1);
        if (!ie1 || !ia1 || strcmp(ie1, ia1) != 0) {
            fprintf(stderr, "GATE [S2] ROTTO: l'indice non e' lo stesso"
                            " dei due modi (%s vs %s)\n",
                    ie1 ? ie1 : "?", ia1 ? ia1 : "?");
            return 1;
        }
        printf("     a freddo: addestrata == esatta, indice %s\n", ia1);
        json_libera(pe);
        json_libera(pa);

        /* [S3] il giudizio RIORDINA: cinque colpi su "tastiera" ->
         * "meccanica", e meccanica sale sopra membrana che parte pari */
        for (int i = 0; i < 5; i++) {
            jval_t *p = tool(s, "judge",
                             "{\"query\":\"tastiera\",\"useful\":true,"
                             "\"key\":\"prodotti/tastiera-meccanica\"}");
            json_libera(p);
        }
        pe = tool(s, "search", "{\"query\":\"tastiera\",\"mode\":\"exact\"}");
        pa = tool(s, "search", "{\"query\":\"tastiera\",\"mode\":\"trained\"}");
        te = json_get(pe, "matches");
        ta = json_get(pa, "matches");
        const char *primo = (ta && ta->n > 0)
                          ? json_str(json_get(ta->figli[0], "key"), NULL)
                          : NULL;
        int ok1 = 0, ok2 = 0;
        double c_add = (ta && ta->n > 0)
                     ? json_num(json_get(ta->figli[0], "confidence"), &ok1)
                     : 0.0;
        double c_esa = (ta && ta->n > 0) ? 0.0 : 0.0;
        for (size_t i = 0; te && i < te->n; i++)
            if (primo && strcmp(json_str(json_get(te->figli[i], "key"),
                                         NULL), primo) == 0)
                c_esa = json_num(json_get(te->figli[i], "confidence"), &ok2);
        if (!primo || strcmp(primo, "prodotti/tastiera-meccanica") != 0) {
            fprintf(stderr, "GATE [S3] ROTTO: dopo i giudizi il primo e' %s,"
                            " non prodotti/tastiera-meccanica\n",
                    primo ? primo : "(niente)");
            return 1;
        }
        if (!ok1 || !ok2 || !(c_add > c_esa)) {
            fprintf(stderr, "GATE [S3] ROTTO: la confidenza non sale"
                            " (%.3f addestrata vs %.3f esatta)\n", c_add, c_esa);
            return 1;
        }
        const char *ia3 = json_str(json_get(pa, "index"), NULL);
        printf("     dopo 5 giudizi: \"tastiera\" -> meccanica in testa,"
               " confidenza %.3f (era %.3f), indice %s\n",
               c_add, c_esa, ia3 ? ia3 : "?");
        json_libera(pe);
        json_libera(pa);

        /* [S4] il click implicito: cerca, poi apri, e il colpo insegna
         * senza che nessuno giudichi a parole */
        jval_t *pc = tool(s, "search", "{\"query\":\"mouse\"}");
        const char *idc = json_str(json_get(pc, "index"), NULL);
        (void)idc;
        json_libera(pc);
        jval_t *pg = tool(s, "get", "{\"key\":\"prodotti/mouse-ottico\"}");
        json_libera(pg);
        jval_t *pc2 = tool(s, "search",
                           "{\"query\":\"mouse\",\"mode\":\"trained\"}");
        jval_t *pc3 = tool(s, "search",
                           "{\"query\":\"mouse\",\"mode\":\"exact\"}");
        int oka = 0, okb = 0;
        const jval_t *t2 = json_get(pc2, "matches");
        const jval_t *t3 = json_get(pc3, "matches");
        double ca = (t2 && t2->n > 0)
                  ? json_num(json_get(t2->figli[0], "confidence"), &oka) : 0.0;
        double cb = (t3 && t3->n > 0)
                  ? json_num(json_get(t3->figli[0], "confidence"), &okb) : 0.0;
        if (!oka || !okb || !(ca > cb)) {
            fprintf(stderr, "GATE [S4] ROTTO: il click non ha insegnato"
                            " (%.3f addestrata vs %.3f esatta)\n", ca, cb);
            return 1;
        }
        printf("     click implicito (get dopo cerca): confidenza %.3f"
               " (era %.3f)\n", ca, cb);
        json_libera(pc2);
        json_libera(pc3);

        /* [S5] dimenticare e' un verbo e si prova: indice e classifica
         * tornano quelli di PRIMA di imparare, per uguaglianza */
        jval_t *pd = tool(s, "forget", "{}");
        const char *idp = json_str(json_get(pd, "index"), NULL);
        char indice_dopo[16] = "";
        if (idp)                 /* copia PRIMA del libera: un puntatore
                                  * che sopravvive al json_libera e' il bug
                                  * che questo gate ha preso al primo run */
            snprintf(indice_dopo, sizeof indice_dopo, "%s", idp);
        json_libera(pd);
        /* il confronto si fa sulla COPIA: `idp` puntava DENTRO `pd`, e
         * dopo il libera e' memoria restituita (l'ha preso ASan, non
         * l'occhio: il commento qui sopra diceva la cosa giusta e il
         * codice faceva quella sbagliata — post mortem nel registro) */
        if (indice_dopo[0] == '\0' ||
                strcmp(indice_dopo, indice_freddo) != 0) {
            fprintf(stderr, "GATE [S5] ROTTO: dopo dimentica l'indice e' %s,"
                            " non %s (il db senza giudizi)\n",
                    indice_dopo[0] ? indice_dopo : "?", indice_freddo);
            return 1;
        }
        pe = tool(s, "search", "{\"query\":\"tastiera\",\"mode\":\"exact\"}");
        pa = tool(s, "search", "{\"query\":\"tastiera\",\"mode\":\"trained\"}");
        if (!stesse_voci(json_get(pe, "matches"), json_get(pa, "matches"))) {
            fprintf(stderr, "GATE [S5] ROTTO: dopo dimentica i due modi"
                            " non tornano uguali\n");
            return 1;
        }
        printf("     dimentica: indice %s (quello di prima), classifica"
               " identica: la privacy e' un test\n", indice_dopo);
        json_libera(pe);
        json_libera(pa);

        /* pulizia: la scena non resta nell'arena */
        for (size_t i = 0; i < sizeof scena / sizeof scena[0]; i++) {
            char args[256];
            int ie = 0;
            snprintf(args, sizeof args, "{\"key\":\"%s\"}", scena[i][0]);
            jval_t *p = tool_e(s, "delete", args, &ie);
            json_libera(p);
            if (ie) {
                fprintf(stderr, "GATE [S] ROTTO: la pulizia di %s\n",
                        scena[i][0]);
                return 1;
            }
        }
    }

    /* ---- [S6] l'esperimento aziendale: il guadagno, misurato */
    printf("[S6] il corpus aziendale: quanto compra l'apprendimento...\n");
    {
        /* sei famiglie, quattro varianti: il token della famiglia compare
         * in TUTTE le varianti, quindi nessuna regola lessicale puo'
         * preferire una variante all'altra. Solo il feedback lo fa. La
         * variante bersaglio e' l'ULTIMA per il lessico (nome piu' lungo:
         * finisce in fondo alla classifica a parita' di punteggio), quindi
         * prima dell'apprendimento non e' ne' prima ne' in top-3. */
        enum { FAM = 6, VAR = 4, COLPI = 3, BERSAGLIO = 3 };
        static const char *const fam[FAM] = {
            "tastiera", "monitor", "cavo", "stampante", "sedia", "lampada"
        };
        static const char *const var[VAR] = { "base", "pro", "max", "mini" };
        int ie = 0;
        for (int f = 0; f < FAM; f++) {
            for (int v = 0; v < VAR; v++) {
                char args[256];
                snprintf(args, sizeof args,
                         "{\"key\":\"prodotti/%s-%s\",\"value\":\"x\"}",
                         fam[f], var[v]);
                jval_t *p = tool_e(s, "put", args, &ie);
                json_libera(p);
                if (ie) {
                    fprintf(stderr, "GATE [S6] ROTTO: la put di %s-%s\n",
                            fam[f], var[v]);
                    return 1;
                }
            }
        }
        jval_t *pd = tool(s, "forget", "{}");   /* si parte puliti */
        json_libera(pd);

        int prima1 = 0, prima3 = 0, dopo1 = 0, dopo3 = 0;
        for (int f = 0; f < FAM; f++) {
            char bersaglio[128];
            snprintf(bersaglio, sizeof bersaglio, "prodotti/%s-%s",
                     fam[f], var[BERSAGLIO]);
            int pos = s6_posizione(s, fam[f], bersaglio);
            if (pos == 1)
                prima1++;
            if (pos >= 1 && pos <= 3)
                prima3++;
        }
        /* l'apprendimento: COLPI giudizi per famiglia, dal "cliente" */
        for (int f = 0; f < FAM; f++) {
            for (int r = 0; r < COLPI; r++) {
                char args[256];
                snprintf(args, sizeof args,
                         "{\"query\":\"%s\",\"useful\":true,"
                         "\"key\":\"prodotti/%s-%s\"}",
                         fam[f], fam[f], var[BERSAGLIO]);
                jval_t *p = tool(s, "judge", args);
                json_libera(p);
            }
        }
        for (int f = 0; f < FAM; f++) {
            char bersaglio[128];
            snprintf(bersaglio, sizeof bersaglio, "prodotti/%s-%s",
                     fam[f], var[BERSAGLIO]);
            int pos = s6_posizione(s, fam[f], bersaglio);
            if (pos == 1)
                dopo1++;
            if (pos >= 1 && pos <= 3)
                dopo3++;
        }
        /* le soglie sono scritte PRIMA del run: la testa si conquista
         * tutta, e il top-3 guadagna almeno due famiglie */
        if (dopo1 != FAM) {
            fprintf(stderr, "GATE [S6] ROTTO: dopo %d giudizi la testa e'"
                            " %d/%d, non %d/%d\n",
                    FAM * COLPI, dopo1, FAM, FAM, FAM);
            return 1;
        }
        if (dopo3 - prima3 < 2) {
            fprintf(stderr, "GATE [S6] ROTTO: recall@3 %d -> %d: il guadagno"
                            " dichiarato e' almeno 2\n", prima3, dopo3);
            return 1;
        }
        printf("     recall@1 %d/%d -> %d/%d | recall@3 %d/%d -> %d/%d"
               " (%d giudizi, %d chiavi)\n",
               prima1, FAM, dopo1, FAM, prima3, FAM, dopo3, FAM,
               FAM * COLPI, FAM * VAR);

        /* pulizia: la scena non resta nell'arena, e la tabella nemmeno */
        for (int f = 0; f < FAM; f++) {
            for (int v = 0; v < VAR; v++) {
                char args[128];
                snprintf(args, sizeof args,
                         "{\"key\":\"prodotti/%s-%s\"}", fam[f], var[v]);
                jval_t *p = tool_e(s, "delete", args, &ie);
                json_libera(p);
                if (ie) {
                    fprintf(stderr, "GATE [S6] ROTTO: la pulizia\n");
                    return 1;
                }
            }
        }
        pd = tool(s, "forget", "{}");
        json_libera(pd);
    }
    /* [S7] fine del capitolo [S]: il server di scena torna alla promessa
     * di casa, e la tabella e' vuota — nessun giudizio resta in giro */
    if (mcp_modo_imposta(s, MCP_MODO_DETERMINISTICO) !=
            MCP_MODO_DETERMINISTICO) {
        fprintf(stderr, "GATE [S7] ROTTO: il ritorno al deterministico\n");
        return 1;
    }

    /* ---- LA MISURA: il capitolo vive anche qui */
    printf("==== LA MISURA: il motore in microsecondi, il giro in"
           " millisecondi ====\n");
    {
        /* get: 2000 chiavi */
        size_t n = 2000;
        char **reqs = malloc(n * sizeof *reqs);
        if (!reqs) { fprintf(stderr, "memoria\n"); return 1; }
        for (size_t i = 0; i < n; i++) {
            reqs[i] = malloc(256);
            if (!reqs[i]) { fprintf(stderr, "memoria\n"); return 1; }
            snprintf(reqs[i], 256,
                     "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\","
                     "\"params\":{\"name\":\"get\",\"arguments\":"
                     "{\"key\":\"u%05u\"}}}",
                     (unsigned)(prng() % N_CHIAVI));
        }
        double *camp = malloc(n * sizeof *camp);
        if (!camp) { fprintf(stderr, "memoria\n"); return 1; }
        size_t byte_tot = 0;
        for (size_t i = 0; i < n; i++) {
            char *risp = NULL;
            size_t rl = 0;
            double t0 = ora_us();
            chiamate++;
            if (mcp_gestisci(s, reqs[i], strlen(reqs[i]), &risp, &rl) != 0) {
                fprintf(stderr, "memoria MCP\n");
                return 1;
            }
            camp[i] = ora_us() - t0;
            byte_tot += rl;
            free(risp);
        }
        qsort(camp, n, sizeof *camp, cmp_double);
        double p50 = percentile(camp, n, 0.50);
        double p99 = percentile(camp, n, 0.99);
        printf("get          p50 %8.2f us  p99 %8.2f us  "
               "risposta media %4zu byte (~%zu token)\n",
               p50, p99, byte_tot / n, byte_tot / n / 4);
        if (p99 > 10000.0) {
            fprintf(stderr, "GATE [MISURA] ROTTO: p99 get %.2f us oltre"
                            " il tetto di 10000 us\n", p99);
            return 1;
        }
        if (byte_tot / n > 512) {
            fprintf(stderr, "GATE [MISURA] ROTTO: risposta get oltre"
                            " 512 byte: il contesto non e' gratis\n");
            return 1;
        }
        for (size_t i = 0; i < n; i++) free(reqs[i]);
        free(reqs);
        free(camp);
    }
    {
        /* chiedi: 500 refusi */
        size_t n = 500;
        char **reqs = malloc(n * sizeof *reqs);
        if (!reqs) { fprintf(stderr, "memoria\n"); return 1; }
        for (size_t i = 0; i < n; i++) {
            reqs[i] = malloc(256);
            if (!reqs[i]) { fprintf(stderr, "memoria\n"); return 1; }
            char originale[16], refuso[16];
            snprintf(originale, sizeof originale, "u%05u",
                     prng() % N_CHIAVI);
            genera_sostituzione(refuso, sizeof refuso, originale, 1);
            snprintf(reqs[i], 256,
                     "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\","
                     "\"params\":{\"name\":\"ask\",\"arguments\":"
                     "{\"query\":\"%s\",\"k\":8}}}", refuso);
        }
        double *camp = malloc(n * sizeof *camp);
        if (!camp) { fprintf(stderr, "memoria\n"); return 1; }
        size_t byte_tot = 0;
        for (size_t i = 0; i < n; i++) {
            char *risp = NULL;
            size_t rl = 0;
            double t0 = ora_us();
            chiamate++;
            if (mcp_gestisci(s, reqs[i], strlen(reqs[i]), &risp, &rl) != 0) {
                fprintf(stderr, "memoria MCP\n");
                return 1;
            }
            camp[i] = ora_us() - t0;
            byte_tot += rl;
            free(risp);
        }
        qsort(camp, n, sizeof *camp, cmp_double);
        printf("chiedi       p50 %8.2f us  p99 %8.2f us  "
               "risposta media %4zu byte (~%zu token)\n",
               percentile(camp, n, 0.50), percentile(camp, n, 0.99),
               byte_tot / n, byte_tot / n / 4);
        if (percentile(camp, n, 0.99) > 50000.0) {
            fprintf(stderr, "GATE [MISURA] ROTTO: p99 chiedi oltre"
                            " 50000 us\n");
            return 1;
        }
        for (size_t i = 0; i < n; i++) free(reqs[i]);
        free(reqs);
        free(camp);
    }
    {
        /* presente: 200 batch da 64 chiavi */
        size_t n = N_BATCH;
        char **reqs = malloc(n * sizeof *reqs);
        if (!reqs) { fprintf(stderr, "memoria\n"); return 1; }
        for (size_t i = 0; i < n; i++) {
            reqs[i] = malloc(2048);
            if (!reqs[i]) { fprintf(stderr, "memoria\n"); return 1; }
            size_t pos = (size_t)snprintf(reqs[i], 2048,
                    "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\","
                    "\"params\":{\"name\":\"exists\",\"arguments\":"
                    "{\"keys\":[");
            for (int c = 0; c < 64; c++)
                pos += (size_t)snprintf(reqs[i] + pos, 2048 - pos,
                                        "\"u%05u\",", prng() % N_CHIAVI);
            snprintf(reqs[i] + pos - 1, 2048 - pos + 1, "]}}}");
        }
        double *camp = malloc(n * sizeof *camp);
        if (!camp) { fprintf(stderr, "memoria\n"); return 1; }
        size_t byte_tot = 0;
        for (size_t i = 0; i < n; i++) {
            char *risp = NULL;
            size_t rl = 0;
            double t0 = ora_us();
            chiamate++;
            if (mcp_gestisci(s, reqs[i], strlen(reqs[i]), &risp, &rl) != 0) {
                fprintf(stderr, "memoria MCP\n");
                return 1;
            }
            camp[i] = ora_us() - t0;
            byte_tot += rl;
            free(risp);
        }
        qsort(camp, n, sizeof *camp, cmp_double);
        printf("presente(64) p50 %8.2f us  p99 %8.2f us  "
               "risposta media %4zu byte (~%zu token)\n",
               percentile(camp, n, 0.50), percentile(camp, n, 0.99),
               byte_tot / n, byte_tot / n / 4);
        if (percentile(camp, n, 0.99) > 20000.0) {
            fprintf(stderr, "GATE [MISURA] ROTTO: p99 presente oltre"
                            " 20000 us\n");
            return 1;
        }
        for (size_t i = 0; i < n; i++) free(reqs[i]);
        free(reqs);
        free(camp);
    }
    {
        /* intervallo: 100 finestre da 100 chiavi */
        size_t n = 100;
        char **reqs = malloc(n * sizeof *reqs);
        if (!reqs) { fprintf(stderr, "memoria\n"); return 1; }
        for (size_t i = 0; i < n; i++) {
            reqs[i] = malloc(256);
            if (!reqs[i]) { fprintf(stderr, "memoria\n"); return 1; }
            uint32_t da = prng() % (N_CHIAVI - 100);
            snprintf(reqs[i], 256,
                     "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\","
                     "\"params\":{\"name\":\"range\",\"arguments\":"
                     "{\"from\":\"u%05u\",\"to\":\"u%05u\",\"k\":32}}}",
                     da, da + 99);
        }
        double *camp = malloc(n * sizeof *camp);
        if (!camp) { fprintf(stderr, "memoria\n"); return 1; }
        size_t byte_tot = 0;
        for (size_t i = 0; i < n; i++) {
            char *risp = NULL;
            size_t rl = 0;
            double t0 = ora_us();
            chiamate++;
            if (mcp_gestisci(s, reqs[i], strlen(reqs[i]), &risp, &rl) != 0) {
                fprintf(stderr, "memoria MCP\n");
                return 1;
            }
            camp[i] = ora_us() - t0;
            byte_tot += rl;
            free(risp);
        }
        qsort(camp, n, sizeof *camp, cmp_double);
        printf("intervallo   p50 %8.2f us  p99 %8.2f us  "
               "risposta media %4zu byte (~%zu token)\n",
               percentile(camp, n, 0.50), percentile(camp, n, 0.99),
               byte_tot / n, byte_tot / n / 4);
        if (percentile(camp, n, 0.99) > 50000.0) {
            fprintf(stderr, "GATE [MISURA] ROTTO: p99 intervallo oltre"
                            " 50000 us\n");
            return 1;
        }
        for (size_t i = 0; i < n; i++) free(reqs[i]);
        free(reqs);
        free(camp);
    }
    {
        /* [M16] cerca: 500 ricerche permissive sulle chiavi del banco.
         * Il costo e' il SCAN (la permissivita' non si compra con un
         * indice, [M16]): il tetto e' quello di chiedi, 50000 us al
         * p99, perche' anche lei guarda tutta l'arena — e resta due
         * ordini di grandezza sotto un giro di LLM */
        size_t n = 500;
        char **reqs = malloc(n * sizeof *reqs);
        if (!reqs) { fprintf(stderr, "memoria\n"); return 1; }
        for (size_t i = 0; i < n; i++) {
            reqs[i] = malloc(256);
            if (!reqs[i]) { fprintf(stderr, "memoria\n"); return 1; }
            snprintf(reqs[i], 256,
                     "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\","
                     "\"params\":{\"name\":\"search\",\"arguments\":"
                     "{\"query\":\"u%04u\",\"k\":5}}}",
                     (unsigned)(prng() % 1000));
        }
        double *camp = malloc(n * sizeof *camp);
        if (!camp) { fprintf(stderr, "memoria\n"); return 1; }
        size_t byte_tot = 0;
        for (size_t i = 0; i < n; i++) {
            char *risp = NULL;
            size_t rl = 0;
            double t0 = ora_us();
            chiamate++;
            if (mcp_gestisci(s, reqs[i], strlen(reqs[i]), &risp, &rl) != 0) {
                fprintf(stderr, "memoria MCP\n");
                return 1;
            }
            camp[i] = ora_us() - t0;
            byte_tot += rl;
            free(risp);
        }
        qsort(camp, n, sizeof *camp, cmp_double);
        double p50c = percentile(camp, n, 0.50);
        double p99c = percentile(camp, n, 0.99);
        printf("cerca        p50 %8.2f us  p99 %8.2f us  "
               "risposta media %4zu byte (~%zu token)\n",
               p50c, p99c, byte_tot / n, byte_tot / n / 4);
        if (p99c > 50000.0) {
            fprintf(stderr, "GATE [MISURA] ROTTO: p99 cerca %.2f us oltre"
                            " il tetto di 50000 us\n", p99c);
            return 1;
        }
        if (byte_tot / n > 1024) {
            fprintf(stderr, "GATE [MISURA] ROTTO: risposta cerca oltre"
                            " 1024 byte: cinque nomi, non cinque"
                            " valori\n");
            return 1;
        }
        for (size_t i = 0; i < n; i++) free(reqs[i]);
        free(reqs);
        free(camp);
    }
    printf("round-trip per compito tipico: refuso -> 1 chiedi;"
           " finestra -> 1 intervallo; 64 chiavi -> 1 presente.\n");
    printf("il confronto onesto: una chiamata LLM costa 10^2..10^3 ms di"
           " generazione;\nil motore sta sotto il millisecondo al p99:"
           " il costo e' il giro, e il layer lo minimizza.\n\n");

    /* ---- il disco dal filo: salva, ricarica, chiedi ancora */
    printf("[I10] il disco parlato via MCP: salva, ricarica, verifica...\n");
    {
        jval_t *p = tool(s, "save", "{\"name\":\"banco_mcp.db\"}");
        if (!e_vero(p, "saved")) {
            fprintf(stderr, "GATE ROTTO: salva fallito\n");
            return 1;
        }
        json_libera(p);
    }
    mcp_chiudi(s);
    {
        size_t scartate = 1;             /* parte colpevole: deve uscire 0 */
        s = mcp_apri("banco_mcp.db", 0, &scartate);
        if (!s) {
            fprintf(stderr, "GATE ROTTO: il ricaricato non apre\n");
            return 1;
        }
        if (scartate != 0) {
            fprintf(stderr, "GATE [I5] ROTTO: %zu scartate su un file"
                            " appena scritto\n", scartate);
            return 1;
        }
        jval_t *p = tool(s, "get", "{\"key\":\"u00100\"}");
        const char *v = json_str(json_get(p, "value"), &vl);
        if (!v || strcmp(v, "valore-di-u00100") != 0) {
            fprintf(stderr, "GATE [I10] ROTTO: il valore non sopravvive"
                            " al giro del disco\n");
            return 1;
        }
        json_libera(p);

        /* il bloom raddrizzato: la ricomposizione lo ha ridimensionato
         * a 10 bit/chiave [I9] — gli alieni tornano al "forse" raro */
        char args[2048];
        size_t pos = (size_t)snprintf(args, sizeof args,
                                      "{\"keys\":[");
        char chiave[16];
        for (int i = 0; i < 32; i++) {
            genera_lettere(chiave, sizeof chiave);
            pos += (size_t)snprintf(args + pos, sizeof args - pos,
                                    "\"%s\",", chiave);
        }
        snprintf(args + pos - 1, sizeof args - pos + 1, "]}");
        p = tool(s, "exists", args);
        if (p->tipo != J_ARR || p->n != 32) {
            fprintf(stderr, "GATE [M5] ROTTO: 32 chiavi -> %zu verdetti\n",
                    p->tipo == J_ARR ? p->n : (size_t)0);
            return 1;
        }
        int forse = 0;
        for (size_t i = 0; i < p->n; i++) {
            int valido = 0;
            if (json_num(p->figli[i], &valido) == 1.0 && valido)
                forse++;
        }
        printf("     bloom raddrizzato dal disco: alieni \"forse\" %d/32"
               " (%.1f%%, atteso ~0.8%%)\n",
               forse, 100.0 * forse / 32.0);
        json_libera(p);
    }

    /* ---- il WAL dal filo (capitolo 13): la put DOPO il salva
     * sopravvive al crash senza salva, perche' e' inchiostrata nel
     * segmento [W1][W2]. Il crash e' il mcp_chiudi senza salva. */
    printf("[W1] il WAL parlato via MCP: put dopo il salva, crash, replay...\n");
    {
        jval_t *p = tool(s, "put",
                         "{\"key\":\"dopo-salva\",\"value\":\"sopravvive\"}");
        if (!e_vero(p, "written")) {
            fprintf(stderr, "GATE ROTTO: la put dopo il salva fallisce\n");
            return 1;
        }
        json_libera(p);
    }
    mcp_chiudi(s);                       /* il crash: nessun salva */
    {
        s = mcp_apri("banco_mcp.db", 0, NULL);
        if (!s) {
            fprintf(stderr, "GATE ROTTO: il ricaricato col WAL non apre\n");
            return 1;
        }
        jval_t *p = tool(s, "get", "{\"key\":\"dopo-salva\"}");
        const char *v = json_str(json_get(p, "value"), &vl);
        if (!v || strcmp(v, "sopravvive") != 0) {
            fprintf(stderr, "GATE [W1] ROTTO: la put inchiostrata non"
                            " sopravvive al crash\n");
            return 1;
        }
        printf("     la put era solo nel WAL: il replay l'ha riapplicata"
               " — nessun salva in mezzo\n");
        json_libera(p);
    }
#ifdef MOTORE_COLLAUDO
    /* ---- [M9] la put rifiutata non risorge: la compensazione tira
     * l'intenzione fuori dal WAL (i rossi della review, giro 22-11) */
    printf("[M9] la put che il motore rifiuta non risorge dal"
           " WAL...\n");
    {
        mcp_chiudi(s);                    /* crash: resta il WAL        */
        s = mcp_apri("banco_mcp.db", 0, NULL);
        if (!s) {
            fprintf(stderr, "GATE ROTTO: il ricaricato non apre\n");
            return 1;
        }
        jval_t *p = tool(s, "put",
                         "{\"key\":\"viva/compensata\",\"value\":\"resta\"}");
        if (!e_vero(p, "written")) {
            fprintf(stderr, "GATE ROTTO: la put viva non scrive\n");
            return 1;
        }
        json_libera(p);
        motore_collaudo_rifiuta_put = 1;  /* il banco finge l'OOM      */
        int ie = 0;
        jval_t *rifiutata = tool_e(s, "put",
                                   "{\"key\":\"veleno/risorta\","
                                   "\"value\":\"non-doveva\"}", &ie);
        if (!ie) {
            fprintf(stderr, "GATE [M9] ROTTO: la put doveva cadere"
                            " e ha risposto viva\n");
            return 1;
        }
        json_libera(rifiutata);
        mcp_chiudi(s);                    /* il secondo crash: il WAL
                                           * ha put+del del veleno     */
        s = mcp_apri("banco_mcp.db", 0, NULL);
        if (!s) {
            fprintf(stderr, "GATE ROTTO: il ricaricato non apre\n");
            return 1;
        }
        p = tool(s, "get", "{\"key\":\"veleno/risorta\"}");
        if (p->tipo != J_NULL) {
            fprintf(stderr, "GATE [M9] ROTTO: la put rifiutata e'"
                            " RISORTA dal replay: il WAL custodiva"
                            " il veleno\n");
            return 1;
        }
        json_libera(p);
        p = tool(s, "get", "{\"key\":\"viva/compensata\"}");
        const char *vc = json_str(json_get(p, "value"), &vl);
        if (!vc || strcmp(vc, "resta") != 0) {
            fprintf(stderr, "GATE [M9] ROTTO: la viva e' sparita"
                            " nella compensazione altrui\n");
            return 1;
        }
        json_libera(p);
        printf("     la caduta e' compensata: il replay resuscita"
               " solo cio' che il vivo aveva accettato\n");
    }
#endif
    /* ---- [I11] il db ha un solo padrone, e lo dice */
    printf("[I11] il padrone: un secondo opener sullo stesso db"
           " deve cadere ad alta voce...\n");
    {
        /* stesso processo, stesso db: lo dichiara il registro. Il
         * caso vero — due PROCESSI che si contendono il lucchetto —
         * lo prova la CI con due server vivi [I11] */
        mcp_t *s2 = mcp_apri("banco_mcp.db", 0, NULL);
        if (s2) {
            fprintf(stderr, "GATE [I11] ROTTO: il secondo padrone e'"
                            " partito lo stesso\n");
            mcp_chiudi(s2);
            return 1;
        }
        /* e la caduta del secondo non tocca il primo: chi risponde
         * dopo una porta sbattuta in faccia a un altro e' il padrone */
        jval_t *p = tool(s, "get", "{\"key\":\"dopo-salva\"}");
        const char *v = json_str(json_get(p, "value"), &vl);
        if (!v || strcmp(v, "sopravvive") != 0) {
            fprintf(stderr, "GATE [I11] ROTTO: la caduta del secondo"
                            " ha accecato il primo\n");
            return 1;
        }
        json_libera(p);
        printf("     il secondo e' caduto, il primo serve ancora:"
               " il lucchetto gli e' rimasto addosso\n");

        /* LE GRAFIE DELLO STESSO FILE. Il registro dei padroni confrontava la
         * STRINGA: il 18-12 l'audit ha dimostrato che `./banco_mcp.db` e
         * `sub/../banco_mcp.db` passavano tutti e tre, lasciando tre padroni
         * vivi con due WAL sullo stesso file (su Linux; su Windows il lock
         * dell'OS mascherava il buco). Ogni grafia deve cadere ad alta voce:
         * una forma sola per percorso ([I11]).
         *
         * Visto ROSSO prima della normalizzazione, su POSIX. */
        static const char *grafie[] = {
            "./banco_mcp.db",
            "sub/../banco_mcp.db",
            ".//./banco_mcp.db",
        };
        int cadute = 0;
        for (size_t g = 0; g < sizeof grafie / sizeof grafie[0]; g++) {
            mcp_t *sg = mcp_apri(grafie[g], 0, NULL);
            if (sg) {
                fprintf(stderr, "GATE [I11] ROTTO: \"%s\" e' lo stesso file di"
                                " \"banco_mcp.db\" ma il registro l'ha preso"
                                " per un altro db: due padroni, due WAL\n",
                        grafie[g]);
                mcp_chiudi(sg);
                return 1;
            }
            cadute++;
        }
        printf("     %d grafie dello stesso percorso (%s) cadono tutte: la"
               " forma del percorso e' una sola\n", cadute,
               "./x.db, sub/../x.db, .//./x.db");
    }
    mcp_chiudi(s);                       /* il padrone se ne va */
    {
        mcp_t *s2 = mcp_apri("banco_mcp.db", 0, NULL);
        if (!s2) {
            fprintf(stderr, "GATE [I11] ROTTO: partito il primo, il"
                            " lucchetto non e' stato restituito\n");
            return 1;
        }
        mcp_chiudi(s2);
        printf("     partito il primo, il secondo ci riesce: il"
               " lucchetto segue la vita del padrone\n");
    }
    remove("banco_mcp.db");
    remove("banco_mcp.db.wal");
    remove("banco_mcp.db.lock");

    /* ---- [M20] il db appena battezzato: il primo padrone lo CREA, e un
     * file che c'e' ma non si legge NON si sovrascrive.
     *
     * Il difetto (6-12): `motore_apri_da` sa leggere un file che esiste, e
     * su un percorso NUOVO tornava NULL, quindi il server moriva con "file
     * non leggibile" su ogni db appena creato — cioe' al primo comando di
     * chiunque provi il quickstart (`mcp_server memoria.db`, `python -m
     * ddbb --db memoria.db call ricorda ...`). Le due meta' di questo gate
     * sono la stessa scelta vista dai due lati: assente = si crea; presente
     * e illeggibile = si tace niente e si esce, perche' potrebbe contenere
     * dati veri e non e' nostro diritto decidere di perderli. */
    printf("[M20] il db nuovo: il primo padrone lo crea, e un file che"
           " non legge non lo sovrascrive...\n");
    {
        remove("nuovo_mcp.db");
        remove("nuovo_mcp.db.wal");
        remove("nuovo_mcp.db.lock");
        mcp_t *s2 = mcp_apri("nuovo_mcp.db", 0, NULL);
        if (!s2) {
            fprintf(stderr, "GATE [M20] ROTTO: su un percorso nuovo il"
                            " server non e' partito\n");
            return 1;
        }
        /* il file deve essere uno snapshot nostro: la MAGIA e' la prima
         * cosa che un lettore guarda, e dal formato v2 e' PDB2 [I13] */
        char magia[4] = { 0, 0, 0, 0 };
        long dim2 = -1;
        FILE *f2 = fopen("nuovo_mcp.db", "rb");
        if (f2) {
            if (fseek(f2, 0, SEEK_END) == 0)
                dim2 = ftell(f2);
            rewind(f2);
            if (fread(magia, 1, sizeof magia, f2) != sizeof magia)
                magia[0] = 0;
            fclose(f2);
        }
        if (dim2 < 16 || memcmp(magia, "PDB2", 4) != 0) {
            fprintf(stderr, "GATE [M20] ROTTO: il file creato non e' un"
                            " PDB2 (dimensione %ld byte)\n", dim2);
            mcp_chiudi(s2);
            return 1;
        }
        jval_t *p2 = tool(s2, "put",
                          "{\"key\":\"primo/giro\",\"value\":\"1\"}");
        json_libera(p2);
        mcp_chiudi(s2);
        mcp_t *s3 = mcp_apri("nuovo_mcp.db", 0, NULL);
        if (!s3) {
            fprintf(stderr, "GATE [M20] ROTTO: il db appena creato non si"
                            " riapre\n");
            return 1;
        }
        size_t vl2 = 0;
        jval_t *g3 = tool(s3, "get", "{\"key\":\"primo/giro\"}");
        const char *v3 = json_str(json_get(g3, "value"), &vl2);
        if (!v3 || strcmp(v3, "1") != 0) {
            fprintf(stderr, "GATE [M20] ROTTO: la put sul db nuovo non e'"
                            " sopravvissuta alla riapertura\n");
            json_libera(g3);
            mcp_chiudi(s3);
            return 1;
        }
        json_libera(g3);
        mcp_chiudi(s3);
        printf("     percorso nuovo: creato, scritto, riaperto e riletto\n");

        /* l'altra meta': un file che c'e' e non si legge non si tocca */
        FILE *r2 = fopen("rotto_mcp.db", "wb");
        if (!r2) {
            fprintf(stderr, "GATE [M20] ROTTO: non riesco a preparare il"
                            " file rotto\n");
            return 1;
        }
        fwrite("XXXX", 1, 4, r2);
        fclose(r2);
        mcp_t *s4 = mcp_apri("rotto_mcp.db", 0, NULL);
        if (s4) {
            fprintf(stderr, "GATE [M20] ROTTO: un file illeggibile e' stato"
                            " accettato (e forse sovrascritto)\n");
            mcp_chiudi(s4);
            return 1;
        }
        FILE *r3 = fopen("rotto_mcp.db", "rb");
        char quattro[5] = {0};
        size_t letti = r3 ? fread(quattro, 1, 4, r3) : 0;
        if (r3)
            fclose(r3);
        if (letti != 4 || memcmp(quattro, "XXXX", 4) != 0) {
            fprintf(stderr, "GATE [M20] ROTTO: il file illeggibile e' stato"
                            " modificato invece di lasciato stare\n");
            return 1;
        }
        printf("     file illeggibile: rifiutato, e intatto com'era\n");
        remove("nuovo_mcp.db");
        remove("nuovo_mcp.db.wal");
        remove("nuovo_mcp.db.lock");
        remove("rotto_mcp.db");
        remove("rotto_mcp.db.lock");
    }

    /* ---- [M21] gli alias: il nome straniero e il nome di casa, lo stesso
     * verbo --- il canonico e' l'inglese (quello che tools/list
     * annuncia), l'italiano resta la porta di chi ha in mano i log
     * della 0.1 */
    printf("\n[M21] gli alias: `search` e' `cerca`, `open` e' `apri`...\n");
    {
        mcp_t *sa = mcp_apri(NULL, 1000, NULL);
        if (!sa) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        int ie = 0;

        /* la stessa domanda con due nomi: la risposta deve essere la
         * stessa, byte per byte. Non "simile": identica, perche' l'alias
         * non e' una scorciatoia con regole proprie, e' un altro nome */
        jval_t *pa = tool(sa, "put",
                          "{\"key\":\"alfa/uno\",\"value\":\"primo\"}");
        json_libera(pa);
        pa = tool(sa, "put",
                  "{\"key\":\"alfa/due\",\"value\":\"secondo\"}");
        json_libera(pa);
        pa = tool(sa, "put",
                  "{\"key\":\"beta/tre\",\"value\":\"terzo\"}");
        json_libera(pa);

        size_t ra = 0, rb = 0;
        char *ia = grezzo(sa, "{\"jsonrpc\":\"2.0\",\"id\":7,\"method\":"
                              "\"tools/call\",\"params\":{\"name\":\"cerca\","
                              "\"arguments\":{\"query\":\"alfa\",\"k\":2}}}",
                          &ra);
        char *ib = grezzo(sa, "{\"jsonrpc\":\"2.0\",\"id\":7,\"method\":"
                              "\"tools/call\",\"params\":{\"name\":\"search\","
                              "\"arguments\":{\"query\":\"alfa\",\"k\":2}}}",
                          &rb);
        if (!ia || !ib || ra != rb || memcmp(ia, ib, ra) != 0) {
            fprintf(stderr, "GATE [M21] ROTTO: `cerca` non e' `search`"
                            " (%zu contro %zu byte)\n", ra, rb);
            free(ia);
            free(ib);
            mcp_chiudi(sa);
            return 1;
        }
        free(ia);
        free(ib);
        printf("     `cerca` e `search`: stessa risposta, byte per byte\n");

        /* l'alias non inventa: un nome inglese che non esiste resta un
         * tool sconosciuto, col codice di sempre */
        jval_t *rr = chiama(sa, "{\"jsonrpc\":\"2.0\",\"id\":9,\"method\":"
                                "\"tools/call\",\"params\":{\"name\":"
                                "\"frobnicate\",\"arguments\":{}}}");
        if (codice_errore(rr) != -32602) {
            fprintf(stderr, "GATE [M21] ROTTO: un nome inventato non da'"
                            " -32602\n");
            json_libera(rr);
            mcp_chiudi(sa);
            return 1;
        }
        json_libera(rr);
        printf("     nome inventato: -32602, l'alias non allarga il catalogo\n");

        /* in small: `write` porta a `put`, che ha il suo gemello, quindi
         * l'errore che insegna nomina `ricorda` — l'alias eredita le
         * regole del verbo canonico invece di averne di sue */
        mcp_t *sp = mcp_apri(NULL, 0, NULL);
        if (!sp || mcp_modo_imposta(sp, MCP_MODO_SMALL) != MCP_MODO_SMALL) {
            fprintf(stderr, "GATE [M21] ROTTO: il profilo small non si"
                            " imposta\n");
            if (sp)
                mcp_chiudi(sp);
            mcp_chiudi(sa);
            return 1;
        }
        /* `open` e `apri`: nel profilo dove serve — il piccolo modello
         * scrive la lingua che sa e trova lo stesso valore del verbo di
         * casa, perche' l'alias e' il verbo */
        jval_t *ps = tool(sp, "remember",
                          "{\"key\":\"beta/tre\",\"value\":\"terzo\"}");
        json_libera(ps);
        jval_t *ga = tool(sp, "open", "{\"key\":\"beta/tre\"}");
        jval_t *gb = tool(sp, "apri", "{\"key\":\"beta/tre\"}");
        size_t la = 0, lb = 0;
        const char *va = json_str(json_get(ga, "value"), &la);
        const char *vb = json_str(json_get(gb, "value"), &lb);
        if (!va || !vb || la != lb || memcmp(va, vb, la) != 0) {
            fprintf(stderr, "GATE [M21] ROTTO: `apri` non e' `open`\n");
            json_libera(ga);
            json_libera(gb);
            mcp_chiudi(sp);
            mcp_chiudi(sa);
            return 1;
        }
        json_libera(ga);
        json_libera(gb);
        printf("     in small `apri` e `open`: lo stesso valore\n");

        jval_t *ew = tool_e(sp, "write",
                            "{\"key\":\"x\",\"value\":\"y\"}", &ie);
        jbuf_t tw;
        if (jbuf_init(&tw) != 0) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        json_scrivi(&tw, ew);
        int nomina_ricorda = tw.p && strstr(tw.p, "remember") != NULL;
        if (!ie || !nomina_ricorda) {
            fprintf(stderr, "GATE [M21] ROTTO: `write` nel profilo small non"
                            " ha insegnato `ricorda` (%s)\n",
                    tw.p ? tw.p : "(null)");
            jbuf_libera(&tw);
            json_libera(ew);
            mcp_chiudi(sp);
            mcp_chiudi(sa);
            return 1;
        }
        jbuf_libera(&tw);
        json_libera(ew);
        printf("     in small `write` -> \"usa remember\": l'errore e'"
               " quello del verbo vero\n");

        /* e il catalogo non si allarga: tre voci in small, e nessuna si
         * chiama col nome inglese (l'alias si accetta, non si annuncia) */
        jval_t *lst = chiama(sp, "{\"jsonrpc\":\"2.0\",\"id\":11,\"method\":"
                                 "\"tools/list\",\"params\":{}}");
        const jval_t *tools = json_get(json_get(lst, "result"), "tools");
        if (!tools || tools->tipo != J_ARR || tools->n != 3) {
            fprintf(stderr, "GATE [M21] ROTTO: tools/list in small non ha"
                            " tre voci\n");
            json_libera(lst);
            mcp_chiudi(sp);
            mcp_chiudi(sa);
            return 1;
        }
        for (size_t i = 0; i < tools->n; i++) {
            const char *n = json_str(json_get(tools->figli[i], "name"), NULL);
            if (!n || strcmp(n, "cerca") == 0 || strcmp(n, "apri") == 0 ||
                    strcmp(n, "ricorda") == 0) {
                fprintf(stderr, "GATE [M21] ROTTO: tools/list annuncia un"
                                " alias (%s)\n", n ? n : "(null)");
                json_libera(lst);
                mcp_chiudi(sp);
                mcp_chiudi(sa);
                return 1;
            }
        }
        json_libera(lst);
        printf("     tools/list: tre voci, nessun nome italiano\n");
        mcp_chiudi(sp);
        mcp_chiudi(sa);
    }

    /* ---- [I13] come_vive: la carta d'identita' di una chiave -------- */
    printf("\n[I13] come_vive: come vive una chiave, dentro l'arena...\n");
    {
        mcp_t *sc = mcp_apri(NULL, 1000, NULL);
        if (!sc) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        int ie = 0;
        jval_t *p = tool(sc, "put",
                         "{\"key\":\"carta/uno\",\"value\":\"0123456789\"}");
        json_libera(p);
        p = tool(sc, "put", "{\"key\":\"carta/ttl\",\"value\":\"v\","
                            "\"ttl\":10}");
        json_libera(p);

        jval_t *c = tool(sc, "encoding", "{\"key\":\"carta/uno\"}");
        size_t sl = 0;
        const char *stato = json_str(json_get(c, "state"), &sl);
        const jval_t *byte = json_get(c, "byte");
        int okl = 0, okr = 0, okv = 0, okm = 0;
        double bc = json_num(json_get(byte, "key"), &okl);
        double brec = json_num(json_get(byte, "record"), &okr);
        double bval = json_num(json_get(byte, "value"), &okv);
        double bmille = json_num(json_get(byte, "arena_per_mille"), &okm);
        int okt = 0;
        double tick = json_num(json_get(c, "tick"), &okt);
        if (!stato || strcmp(stato, "alive") != 0 || !okl || !okr || !okv ||
                bc != 9.0 || bval != 10.0 || brec != 43.0 || !okm ||
                bmille <= 0.0 || !okt || tick != 1000.0 ||
                !e_vero(c, "bloom") ||
                !json_str(json_get(c, "region"), NULL)) {
            fprintf(stderr, "GATE [I13] ROTTO: la carta della viva non torna"
                            " (stato %s, record %.0f, atteso 43 = 24+9+10)\n",
                    stato ? stato : "(null)", okr ? brec : -1.0);
            json_libera(c);
            mcp_chiudi(sc);
            return 1;
        }
        json_libera(c);
        printf("     viva: record 43 byte = header 24 + chiave 9 + valore 10,"
               " bloom vero, quota dichiarata\n");

        /* la scadenza e' nato + ttl, non un numero decorativo */
        c = tool(sc, "encoding", "{\"key\":\"carta/ttl\"}");
        int okn = 0, oks = 0, oktt = 0;
        double nato = json_num(json_get(c, "born"), &okn);
        double scad = json_num(json_get(c, "expires"), &oks);
        double ttl = json_num(json_get(c, "ttl"), &oktt);
        if (!okn || !oks || !oktt || nato != 1000.0 || ttl != 10.0 ||
                scad != 1010.0) {
            fprintf(stderr, "GATE [I13] ROTTO: nato+ttl non fa la scadenza"
                            " (%.0f + %.0f != %.0f)\n",
                    okn ? nato : -1.0, oktt ? ttl : -1.0, oks ? scad : -1.0);
            json_libera(c);
            mcp_chiudi(sc);
            return 1;
        }
        json_libera(c);
        printf("     ttl: nato 1000 + ttl 10 = scadenza 1010, dichiarata\n");

        /* assente: la diagnosi e' la risposta, e non si inventa un byte */
        c = tool(sc, "encoding", "{\"key\":\"non/c-e\"}");
        stato = json_str(json_get(c, "state"), &sl);
        if (!stato || strcmp(stato, "absent") != 0 || json_get(c, "byte")) {
            fprintf(stderr, "GATE [I13] ROTTO: la chiave assente non ha la"
                            " sua carta onesta\n");
            json_libera(c);
            mcp_chiudi(sc);
            return 1;
        }
        json_libera(c);
        printf("     assente: stato dichiarato, e nessun byte inventato\n");

        /* cancellata: nessuna resurrezione, la carta dice assente */
        p = tool(sc, "delete", "{\"key\":\"carta/ttl\"}");
        json_libera(p);
        c = tool(sc, "encoding", "{\"key\":\"carta/ttl\"}");
        stato = json_str(json_get(c, "state"), &sl);
        if (!stato || strcmp(stato, "absent") != 0) {
            fprintf(stderr, "GATE [I13] ROTTO: la cancellata non e'"
                            " \"assente\" (%s)\n", stato ? stato : "(null)");
            json_libera(c);
            mcp_chiudi(sc);
            return 1;
        }
        json_libera(c);
        printf("     cancellata: nessuna resurrezione, la carta lo dice\n");

        /* READ-ONLY: la diagnosi non cambia la stanza — tick, vive e
         * sonde del bloom identici prima e dopo tre occhiate */
        jval_t *m1 = tool(sc, "metrics", "{}");
        c = tool(sc, "encoding", "{\"key\":\"carta/uno\"}");
        json_libera(c);
        c = tool(sc, "encoding", "{\"key\":\"mai/vista\"}");
        json_libera(c);
        c = tool(sc, "encoding", "{\"key\":\"carta/uno\"}");
        json_libera(c);
        jval_t *m2 = tool(sc, "metrics", "{}");
        int ok1 = 0, ok2 = 0, ok3 = 0, ok4 = 0;
        double t1 = json_num(json_get(m1, "tick"), &ok1);
        double t2 = json_num(json_get(m2, "tick"), &ok2);
        const jval_t *ar1 = json_get(m1, "arena");
        const jval_t *ar2 = json_get(m2, "arena");
        double u1 = json_num(json_get(ar1, "used"), &ok3);
        double u2 = json_num(json_get(ar2, "used"), &ok4);
        if (!ok1 || !ok2 || t1 != t2 || !ok3 || !ok4 || u1 != u2 ||
                !e_vero(json_get(m1, "live"), "coherent") ||
                !e_vero(json_get(m2, "live"), "coherent")) {
            fprintf(stderr, "GATE [I13] ROTTO: leggere la carta ha cambiato"
                            " la stanza (tick %.0f -> %.0f, usato %.0f ->"
                            " %.0f)\n", t1, t2, u1, u2);
            json_libera(m1);
            json_libera(m2);
            mcp_chiudi(sc);
            return 1;
        }
        json_libera(m1);
        json_libera(m2);
        printf("     read-only: tre occhiate, tick e arena identici,"
               " coerenza [I7] intatta\n");

        /* e il verbo non finge di essere del modello: fuori da tools/list */
        jval_t *elenco2 = chiama(sc, "{\"jsonrpc\":\"2.0\",\"id\":13,\"method\":"
                                  "\"tools/list\",\"params\":{}}");
        const jval_t *tl2 = json_get(json_get(elenco2, "result"), "tools");
        int elencato = 0;
        for (size_t i = 0; tl2 && i < tl2->n; i++) {
            const char *n = json_str(json_get(tl2->figli[i], "name"), NULL);
            if (n && strcmp(n, "encoding") == 0)
                elencato = 1;
        }
        json_libera(elenco2);
        if (elencato) {
            fprintf(stderr, "GATE [I13] ROTTO: `come_vive` e' nel catalogo"
                            " del modello invece di essere di servizio\n");
            mcp_chiudi(sc);
            return 1;
        }
        printf("     verbo di servizio: risponde, e non sta in tools/list\n");
        (void)ie;
        mcp_chiudi(sc);
    }

    /* ---- [M23] il nome del salva: il default e' il file del padrone --- */
    printf("\n[M23] salva senza nome: scrive il file che il server"
           " possiede...\n");
    {
        mcp_t *sv = mcp_apri("salva_mcp.db", 0, NULL);
        if (!sv) {
            fprintf(stderr, "GATE [M23] ROTTO: il db di prova non si apre\n");
            return 1;
        }
        int ie = 0;
        jval_t *p = tool(sv, "put", "{\"key\":\"salva/uno\","
                                    "\"value\":\"portami sul disco\"}");
        json_libera(p);

        /* senza `nome`: il file che il server possiede, non la cwd del
         * processo — il guasto del 10-12 e' nato esattamente li' */
        p = tool_e(sv, "save", "{}", &ie);
        int salvato = e_vero(p, "saved");
        if (ie || !salvato) {
            fprintf(stderr, "GATE [M23] ROTTO: `salva` senza nome non ha"
                            " salvato sul file del db\n");
            json_libera(p);
            mcp_chiudi(sv);
            return 1;
        }
        json_libera(p);

        /* [W5] il taglio del WAL avviene solo quando lo snapshot e' il
         * file del db: qui deve essere a zero byte */
        FILE *w = fopen("salva_mcp.db.wal", "rb");
        long wl = -1;
        if (w) {
            fseek(w, 0, SEEK_END);
            wl = ftell(w);
            fclose(w);
        }
        if (wl != 0) {
            fprintf(stderr, "GATE [M23] ROTTO: il WAL non e' stato tagliato"
                            " (%ld byte)\n", wl);
            mcp_chiudi(sv);
            return 1;
        }
        printf("     senza nome: snapshot sul file del db, WAL tagliato\n");

        /* e la prova che conta: riaperto, il dato c'e' */
        mcp_chiudi(sv);
        mcp_t *sv2 = mcp_apri("salva_mcp.db", 1, NULL);
        if (!sv2) {
            fprintf(stderr, "GATE [M23] ROTTO: lo snapshot scritto senza nome"
                            " non si riapre\n");
            return 1;
        }
        size_t vl = 0;
        jval_t *g = tool(sv2, "get", "{\"key\":\"salva/uno\"}");
        const char *v = json_str(json_get(g, "value"), &vl);
        if (!v || strcmp(v, "portami sul disco") != 0) {
            fprintf(stderr, "GATE [M23] ROTTO: il valore non e' tornato dallo"
                            " snapshot senza nome\n");
            json_libera(g);
            mcp_chiudi(sv2);
            return 1;
        }
        json_libera(g);

        /* il nome relativo si risolve nella cartella del DB: qui la cwd e'
         * la stessa, quindi il gate prova che la strada non si rompe */
        p = tool_e(sv2, "save", "{\"name\":\"vicino_mcp.db\"}", &ie);
        if (ie || !e_vero(p, "saved")) {
            fprintf(stderr, "GATE [M23] ROTTO: un nome relativo non ha"
                            " salvato accanto al db\n");
            json_libera(p);
            mcp_chiudi(sv2);
            return 1;
        }
        json_libera(p);
        FILE *vicino = fopen("vicino_mcp.db", "rb");
        if (!vicino) {
            fprintf(stderr, "GATE [M23] ROTTO: il nome relativo non ha"
                            " prodotto un file accanto al db\n");
            mcp_chiudi(sv2);
            return 1;
        }
        fclose(vicino);
        printf("     nome relativo: risolto accanto al db, non alla cwd\n");
        mcp_chiudi(sv2);

        /* un db in memoria non ha un file: li' il nome mancante e' un
         * errore che insegna, non un default inventato */
        mcp_t *sm = mcp_apri(NULL, 0, NULL);
        if (!sm) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        p = tool_e(sm, "save", "{}", &ie);
        jbuf_t tm;
        if (jbuf_init(&tm) != 0) {
            fprintf(stderr, "memoria\n");
            return 1;
        }
        json_scrivi(&tm, p);
        int insegna = tm.p && strstr(tm.p, "name") != NULL &&
                      strstr(tm.p, "memory") != NULL;
        if (!ie || !insegna) {
            fprintf(stderr, "GATE [M23] ROTTO: sul db in memoria `salva`"
                            " senza nome non insegna (%s)\n",
                    tm.p ? tm.p : "(null)");
            jbuf_libera(&tm);
            json_libera(p);
            mcp_chiudi(sm);
            return 1;
        }
        jbuf_libera(&tm);
        json_libera(p);
        mcp_chiudi(sm);
        printf("     db in memoria: senza nome e' un errore che insegna\n");

        remove("salva_mcp.db");
        remove("salva_mcp.db.wal");
        remove("salva_mcp.db.lock");
        remove("vicino_mcp.db");
        remove("vicino_mcp.db.wal");
        remove("vicino_mcp.db.lock");
    }

    /* ---- [M24][PA] pack e unpack sul filo ---------------------------
     * H7 del preregistro (3/3 comportamenti attesi) piu' le guard [PA4]:
     * pack sul db aperto rifiutato, unpack su destinazione posseduta
     * rifiutato, archivio manomesso rifiutato con l'errore che insegna.
     * I letterali sono del banco: e' il cliente esterno. */
    printf("\n[M24] pack/unpack sul filo: l'archivio portabile e"
           " verificabile...\n");
    {
        mcp_t *sv = mcp_apri("pack_mcp.db", 0, NULL);
        if (!sv) {
            fprintf(stderr, "GATE [M24] ROTTO: il db di prova non si apre\n");
            return 1;
        }
        int ie = 0;
        jval_t *p = tool(sv, "put", "{\"key\":\"pack/uno\","
                                    "\"value\":\"valore uno\"}");
        json_libera(p);
        p = tool(sv, "put", "{\"key\":\"pack/due\","
                            "\"value\":\"valore due\"}");
        json_libera(p);

        /* H7.1: pack senza isError, packed:true, sha256 di 64 esadecimali,
         * entries 2 (soglia: 3/3 campi esatti) */
        p = tool_e(sv, "pack", "{\"name\":\"pack_mcp.ddbp\"}", &ie);
        size_t sl = 0;
        const char *sha = json_str(json_get(p, "sha256"), &sl);
        const jval_t *jen = json_get(p, "entries");
        int h71 = !ie && e_vero(p, "packed") && sha && sl == 64 &&
                  jen && jen->tipo == J_NUM && jen->num == 2;
        if (!h71) {
            fprintf(stderr, "GATE [M24] ROTTO H7.1: pack non ha risposto"
                            " come atteso (ie=%d packed=%d sha_len=%zu)\n",
                    ie, e_vero(p, "packed"), sl);
            json_libera(p);
            mcp_chiudi(sv);
            return 1;
        }
        json_libera(p);
        printf("     H7.1: pack -> packed:true, sha256 di 64 esadecimali,"
               " entries 2\n");

        /* H7.2: unpack sul file appena packtato -> unpacked:true */
        p = tool_e(sv, "unpack", "{\"archive\":\"pack_mcp.ddbp\","
                                 "\"name\":\"pack_mcp_new.db\"}", &ie);
        int h72 = !ie && e_vero(p, "unpacked");
        if (!h72) {
            fprintf(stderr, "GATE [M24] ROTTO H7.2: unpack non ha"
                            " spacchettato (ie=%d)\n", ie);
            json_libera(p);
            mcp_chiudi(sv);
            return 1;
        }
        json_libera(p);
        printf("     H7.2: unpack -> unpacked:true sul file appena"
               " packtato\n");

        /* H7.3: unpack con destinazione ESISTENTE -> isError che insegna */
        p = tool_e(sv, "unpack", "{\"archive\":\"pack_mcp.ddbp\","
                                 "\"name\":\"pack_mcp_new.db\"}", &ie);
        jbuf_t tm;
        if (jbuf_init(&tm) != 0) { fprintf(stderr, "memoria\n"); return 1; }
        json_scrivi(&tm, p);
        int h73 = ie && tm.p && strstr(tm.p, "already exists") != NULL;
        jbuf_libera(&tm);
        json_libera(p);
        if (!h73) {
            fprintf(stderr, "GATE [M24] ROTTO H7.3: la destinazione"
                            " esistente non e' stata rifiutata con"
                            " l'errore che insegna\n");
            mcp_chiudi(sv);
            return 1;
        }
        printf("     H7.3: unpack su destinazione esistente -> isError"
               " che insegna (3/3 comportamenti H7)\n");

        /* [PA4] pack sul db APERTO -> rifiutato (l'archivio e' un
         * derivato, non sovrascrive la fonte) */
        p = tool_e(sv, "pack", "{\"name\":\"pack_mcp.db\"}", &ie);
        if (jbuf_init(&tm) != 0) { fprintf(stderr, "memoria\n"); return 1; }
        json_scrivi(&tm, p);
        int guard1 = ie && tm.p && strstr(tm.p, "DERIVATIVE") != NULL;
        jbuf_libera(&tm);
        json_libera(p);
        if (!guard1) {
            fprintf(stderr, "GATE [M24] ROTTO [PA4]: pack sul db aperto"
                            " non rifiutato\n");
            mcp_chiudi(sv);
            return 1;
        }
        printf("     [PA4]: pack sul db aperto rifiutato (derivato, non"
               " fonte)\n");

        /* [PA4][I11] unpack su destinazione POSSEDUTA (da un altro mcp_t
         * di questo processo: il registro in-process la vede, fcntl no) */
        mcp_t *altra = mcp_apri("pack_mcp_owned.db", 0, NULL);
        if (!altra) {
            fprintf(stderr, "GATE [M24] ROTTO: il secondo db non si apre\n");
            mcp_chiudi(sv);
            return 1;
        }
        p = tool_e(sv, "unpack", "{\"archive\":\"pack_mcp.ddbp\","
                                 "\"name\":\"pack_mcp_owned.db\"}", &ie);
        if (jbuf_init(&tm) != 0) { fprintf(stderr, "memoria\n"); return 1; }
        json_scrivi(&tm, p);
        int guard2 = ie && tm.p && strstr(tm.p, "owned") != NULL;
        jbuf_libera(&tm);
        json_libera(p);
        mcp_chiudi(altra);
        if (!guard2) {
            fprintf(stderr, "GATE [M24] ROTTO [PA4]: unpack su"
                            " destinazione posseduta non rifiutato\n");
            mcp_chiudi(sv);
            return 1;
        }
        printf("     [PA4][I11]: unpack su destinazione posseduta"
               " rifiutato (un db, un padrone)\n");

        /* archivio MANOMESSO (copia con un byte flippato) -> isError con
         * la catena di integrita' nominata */
        {
            FILE *in = fopen("pack_mcp.ddbp", "rb");
            FILE *out = fopen("pack_mcp_bad.ddbp", "wb");
            if (!in || !out) {
                fprintf(stderr, "GATE [M24] ROTTO: copia impossibbile\n");
                if (in) fclose(in);
                if (out) fclose(out);
                mcp_chiudi(sv);
                return 1;
            }
            int c;
            while ((c = fgetc(in)) != EOF)
                fputc(c, out);
            fclose(in);
            fclose(out);
            FILE *b = fopen("pack_mcp_bad.ddbp", "r+b");
            if (!b || fseek(b, 120, SEEK_SET) != 0) {
                fprintf(stderr, "GATE [M24] ROTTO: flip impossibbile\n");
                if (b) fclose(b);
                mcp_chiudi(sv);
                return 1;
            }
            int byte = fgetc(b);
            fseek(b, 120, SEEK_SET);
            fputc(byte ^ 0x5A, b);
            fclose(b);
        }
        p = tool_e(sv, "unpack", "{\"archive\":\"pack_mcp_bad.ddbp\","
                                 "\"name\":\"pack_mcp_bad.db\"}", &ie);
        if (jbuf_init(&tm) != 0) { fprintf(stderr, "memoria\n"); return 1; }
        json_scrivi(&tm, p);
        int guard3 = ie && tm.p && strstr(tm.p, "integrity chain") != NULL;
        jbuf_libera(&tm);
        json_libera(p);
        FILE *mai = fopen("pack_mcp_bad.db", "rb");
        if (mai) fclose(mai);
        if (!guard3 || mai) {
            fprintf(stderr, "GATE [M24] ROTTO: archivio manomesso non"
                            " rifiutato (guard3=%d, file creato=%d)\n",
                    guard3, mai != NULL);
            mcp_chiudi(sv);
            return 1;
        }
        printf("     archivio manomesso: rifiutato con la catena di"
               " integrita' nominata, nessun file creato\n");

        /* la prova che conta: il db spacchettato si riapre col contenuto
         * giusto (un gate che prova un cammino solo non e' un gate) */
        mcp_chiudi(sv);
        mcp_t *sv2 = mcp_apri("pack_mcp_new.db", 1, NULL);
        if (!sv2) {
            fprintf(stderr, "GATE [M24] ROTTO: il db spacchettato non si"
                            " riapre\n");
            return 1;
        }
        p = tool(sv2, "get", "{\"key\":\"pack/uno\"}");
        size_t vl = 0;
        const char *v = json_str(json_get(p, "value"), &vl);
        int tornato = v && vl == 10 && strcmp(v, "valore uno") == 0;
        json_libera(p);
        mcp_chiudi(sv2);
        if (!tornato) {
            fprintf(stderr, "GATE [M24] ROTTO: il valore non e' tornato"
                            " dal db spacchettato\n");
            return 1;
        }
        printf("     il db spacchettato si riapre col valore giusto\n");

        remove("pack_mcp.db");
        remove("pack_mcp.db.wal");
        remove("pack_mcp.db.lock");
        remove("pack_mcp.ddbp");
        remove("pack_mcp_new.db");
        remove("pack_mcp_new.db.wal");
        remove("pack_mcp_new.db.lock");
        remove("pack_mcp_owned.db");
        remove("pack_mcp_owned.db.wal");
        remove("pack_mcp_owned.db.lock");
        remove("pack_mcp_bad.ddbp");
        remove("pack_mcp_bad.db");
    }

    /* ---- [P16] il pacco nella forma di un hook di Claude Code */
    printf("[P16] prefill con format hook: stesso pacco, altra busta...\n");
    {
        mcp_t *hk = mcp_apri(NULL, 1, NULL);
        json_libera(tool(hk, "put", "{\"key\":\"nota/gateway-timeout\","
                                    "\"value\":\"trenta \\\"secondi\\\"\"}"));
        json_libera(tool(hk, "put", "{\"key\":\"clienti/bianchi\","
                                    "\"value\":\"B-7\"}"));
        json_libera(tool(hk, "put", "{\"key\":\"secrets/password-zoom\","
                                    "\"value\":\"z\"}"));
        jval_t *nudo = tool(hk, "prefill",
                            "{\"trace\":\"quanto vale il gateway timeout?\"}");
        jval_t *p = tool(hk, "prefill",
                         "{\"trace\":\"quanto vale il gateway timeout?\","
                         "\"format\":\"hook\"}");
        const jval_t *h = json_get(p, "hookSpecificOutput");
        const char *ev = json_str(json_get(h, "hookEventName"), NULL);
        size_t cl = 0;
        const char *ctx = json_str(json_get(h, "additionalContext"), &cl);
        const char *graffa = ctx ? strstr(ctx, "{\"entries\"") : NULL;
        jval_t *dentro = graffa ? json_parse(graffa, strlen(graffa)) : NULL;
        const jval_t *e1 = json_get(nudo, "entries");
        const jval_t *e2 = json_get(dentro, "entries");
        const char *v1 = e1 && e1->n ? json_str(json_get(e1->figli[0],
                                                "value"), NULL) : NULL;
        const char *v2 = e2 && e2->n ? json_str(json_get(e2->figli[0],
                                                "value"), NULL) : NULL;
        int ok = ev && strcmp(ev, "UserPromptSubmit") == 0 && v1 && v2 &&
                 e1->n == e2->n && strcmp(v1, v2) == 0 &&
                 strcmp(v2, "trenta \"secondi\"") == 0;
        json_libera(dentro);
        json_libera(p);
        json_libera(nudo);
        p = tool(hk, "prefill", "{\"trace\":\"quanto fa due piu' due?\","
                                "\"format\":\"hook\"}");
        ok = ok && p->tipo == J_OBJ && p->n == 0;
        json_libera(p);
        int ie = 0;
        p = tool_e(hk, "prefill", "{\"trace\":\"x\",\"format\":\"boh\"}", &ie);
        ok = ok && ie;
        json_libera(p);

        /* il compagno associato entra anche se il seme e' lungo: due note
         * lette nello stesso turno, poi si nomina solo la prima */
        char put[1400], lungo[1001];
        memset(lungo, 'x', 1000);
        lungo[1000] = '\0';
        snprintf(put, sizeof put, "{\"key\":\"nota/gateway-timeout\","
                                  "\"value\":\"%s\"}", lungo);
        json_libera(tool(hk, "put", put));
        json_libera(tool(hk, "prefill", "{\"trace\":\"zzz\"}"));
        json_libera(tool(hk, "get", "{\"key\":\"nota/gateway-timeout\"}"));
        json_libera(tool(hk, "get", "{\"key\":\"clienti/bianchi\"}"));
        p = tool(hk, "prefill",
                 "{\"trace\":\"quanto vale il gateway timeout?\","
                 "\"byte_max\":600,\"format\":\"hook\"}");
        ctx = json_str(json_get(json_get(p, "hookSpecificOutput"),
                                "additionalContext"), &cl);
        int insieme = ctx && strstr(ctx, "nota/gateway-timeout") &&
                      strstr(ctx, "clienti/bianchi") && cl < 1000 &&
                      strstr(ctx, "\"learned\":true") >
                          strstr(ctx, "clienti/bianchi");
        json_libera(p);
        if (!insieme) {
            fprintf(stderr, "GATE [P16] ROTTO: il compagno associato non"
                            " entra nella busta\n");
            return 1;
        }
        mcp_chiudi(hk);
        if (!ok) {
            fprintf(stderr, "GATE [P16] ROTTO: la busta dell'hook non porta"
                            " lo stesso pacco, o il turno muto non e' {}\n");
            return 1;
        }
        printf("     stesso pacco nella busta, turno muto = {}, formato"
               " ignoto rifiutato\n");
    }

    /* ---- [I17] search_text: l'estratto e la sua dichiarazione */
    printf("[I17] search_text: l'estratto attorno alla parola trovata...\n");
    {
        mcp_t *st = mcp_apri(NULL, 1, NULL);
        /* 60 volte "è " (3 byte), la parola, altre 60: qualunque taglio a
         * numero fisso di byte cade prima o poi in mezzo a una lettera */
        char testo[512] = "";
        for (int i = 0; i < 60; i++)
            strcat(testo, "\xC3\xA8 ");
        strcat(testo, "zookeeper ");
        for (int i = 0; i < 60; i++)
            strcat(testo, "\xC3\xA8 ");
        char args[700];
        snprintf(args, sizeof args, "{\"key\":\"nome-povero\",\"value\":"
                 "\"%s\"}", testo);
        json_libera(tool(st, "put", args));
        for (int vm = 0; vm <= 400; vm++) {
            snprintf(args, sizeof args, "{\"query\":\"ZOOKEEPER\","
                     "\"value_max\":%d}", vm);
            jval_t *p = tool(st, "search_text", args);
            const jval_t *tr = json_get(p, "matches");
            const jval_t *v = tr && tr->n == 1 ? tr->figli[0] : NULL;
            size_t el = 0;
            const char *es = json_str(json_get(v, "excerpt"), &el);
            const char *k = json_str(json_get(v, "key"), NULL);
            size_t da = (size_t)json_num(json_get(v, "offset"), NULL);
            size_t tot = (size_t)json_num(json_get(v, "total_bytes"), NULL);
            const jval_t *tg = json_get(v, "truncated");
            int ok = k && strcmp(k, "nome-povero") == 0 &&
                     tot == strlen(testo);
            if (vm == 0)
                ok = ok && !es;
            else
                ok = ok && es && el <= (size_t)vm && da + el <= tot &&
                     memcmp(es, testo + da, el) == 0 &&
                     ((unsigned char)testo[da] & 0xC0) != 0x80 &&
                     ((unsigned char)testo[da + el] & 0xC0) != 0x80 &&
                     tg && tg->booleano == (el < tot) &&
                     (vm < 16 || strstr(es, "zookeeper"));
            json_libera(p);
            if (!ok) {
                fprintf(stderr, "GATE [I17] ROTTO: value_max %d, estratto non"
                                " fedele (offset %zu, %zu byte)\n", vm, da,
                        el);
                return 1;
            }
        }
        /* il nome e' povero: `search` non la trova, ed e' il motivo per cui
         * il verbo esiste. E resta com'era. */
        jval_t *p = tool(st, "search", "{\"query\":\"zookeeper\"}");
        if (p->tipo != J_ARR || p->n != 0) {
            fprintf(stderr, "GATE [I17] ROTTO: search guarda nel testo\n");
            return 1;
        }
        json_libera(p);
        mcp_chiudi(st);
        printf("     401 larghezze: mai un carattere spezzato, offset e taglio"
               " dichiarati\n");
    }

    printf("\n[M25] la nota in chiaro: un a capo non si legge come una n...\n");
    {
        mcp_t *st = mcp_apri(NULL, 1, NULL);
        mcp_sessione_t *altra = mcp_sessione_apri();
        if (!st || !altra)
            return 1;
        size_t grande = 90000;           /* 180000 byte: raddoppiata sfora */
        char *req = malloc(grande * 3 + 200);
        if (!req)
            return 1;
        /* a mano: il buffer di tool() e' per richieste piccole */
        size_t n = (size_t)sprintf(req, "{\"jsonrpc\":\"2.0\",\"id\":1,"
            "\"method\":\"tools/call\",\"params\":{\"name\":\"put\","
            "\"arguments\":{\"key\":\"grande\",\"value\":\"");
        for (size_t i = 0; i < grande; i++)
            n += (size_t)sprintf(req + n, "%s", i % 2 ? "\\n" : "x");
        sprintf(req + n, "\"}}}");
        json_libera(chiama(st, req));
        free(req);
        json_libera(tool(st, "put", "{\"key\":\"n/lista\",\"value\":"
                                    "\"latte\\nuova \\\"6\\\"\\n\"}"));
        json_libera(tool(st, "put", "{\"key\":\"n/riga\",\"value\":\"uova\"}"));
        const char *lista = "\nvalue as plain text:\nlatte\nuova \"6\"\n";
        /* verbo, argomenti, il secondo blocco atteso (NULL = non c'e') */
        const char *casi[][3] = {
            { "get",      "{\"key\":\"n/lista\"}", lista },
            { "describe", "{\"key\":\"n/lista\"}", lista },
            { "describe", "{\"key\":\"n/lista\",\"byte_max\":7}", NULL },
            { "peek",     "{\"key\":\"n/lista\"}", NULL },
            { "range",    "{\"from\":\"n/\",\"to\":\"n/z\"}", NULL },
            { "get",      "{\"key\":\"n/riga\"}",  NULL },
            { "get",      "{\"key\":\"n/niente\"}", NULL },
            { "exists",   "{\"keys\":[\"grande\"]}", NULL },
            { "get",      "{\"key\":\"grande\"}",  NULL },
            /* un altro ha cambiato la nota: il rifiuto porta il testo */
            { "put",      "{\"key\":\"n/lista\",\"value\":\"mia\"}",
              "\nvalue as plain text:\nlatte\nuova\nmele\n" },
            { "open",     "{\"key\":\"lista\"}",
              "\nvalue as plain text:\nlatte\nuova\nmele\n" },
        };
        /* chi si presenta come claude-code, e solo lui */
        json_libera(chiama(st, "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":"
            "\"initialize\",\"params\":{\"clientInfo\":{\"name\":"
            "\"claude-code\",\"version\":\"1\"}}}"));
        for (size_t i = 0; i < sizeof casi / sizeof casi[0]; i++) {
            if (strcmp(casi[i][0], "put") == 0) {
                mcp_sessione_usa(st, altra);
                json_libera(tool(st, "put", "{\"key\":\"n/lista\",\"value\":"
                                            "\"latte\\nuova\\nmele\\n\"}"));
                mcp_sessione_usa(st, NULL);
            }
            if (strcmp(casi[i][0], "open") == 0)
                mcp_modo_imposta(st, MCP_MODO_SMALL);
            char r[256];
            snprintf(r, sizeof r, "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":"
                     "\"tools/call\",\"params\":{\"name\":\"%s\","
                     "\"arguments\":%s}}", casi[i][0], casi[i][1]);
            jval_t *risp = chiama(st, r);
            json_libera(payload_di(risp));   /* il primo e' JSON, sempre */
            const jval_t *c = json_get(json_get(risp, "result"), "content");
            const char *t2 = c->n > 1
                ? json_str(json_get(c->figli[1], "text"), NULL) : NULL;
            const char *atteso = casi[i][2];
            if (c->n != (atteso ? 2u : 1u) ||
                (atteso && (!t2 || strcmp(t2, atteso) != 0))) {
                fprintf(stderr, "GATE [M25] ROTTO: %s %s, %zu blocchi, il"
                                " secondo: %s\n", casi[i][0], casi[i][1],
                        c->n, t2 ? t2 : "(manca)");
                return 1;
            }
            json_libera(risp);
        }
        /* lo stesso server, un altro nome: la risposta di sempre. NULL = una
         * sessione che non ha detto chi e' */
        mcp_modo_imposta(st, MCP_MODO_DETERMINISTICO);
        const char *nomi[] = { NULL, "claude-code", "mistral-vibe",
                               "claude-code-2", "Claude-Code", "",
                               "claude-code" };
        mcp_sessione_usa(st, altra);
        for (size_t i = 0; i < sizeof nomi / sizeof nomi[0]; i++) {
            char r[256];
            snprintf(r, sizeof r, "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":"
                     "\"initialize\",\"params\":{\"clientInfo\":{\"name\":"
                     "\"%s\"}}}", nomi[i] ? nomi[i] : "");
            if (nomi[i])
                json_libera(chiama(st, r));
            jval_t *risp = chiama(st, "{\"jsonrpc\":\"2.0\",\"id\":1,"
                "\"method\":\"tools/call\",\"params\":{\"name\":\"get\","
                "\"arguments\":{\"key\":\"n/lista\"}}}");
            size_t n2 = json_get(json_get(risp, "result"), "content")->n;
            json_libera(risp);
            if (n2 != (nomi[i] && strcmp(nomi[i], "claude-code") == 0
                       ? 2u : 1u)) {
                fprintf(stderr, "GATE [M25] ROTTO: a \"%s\" %zu blocchi\n",
                        nomi[i] ? nomi[i] : "(nessun nome)", n2);
                return 1;
            }
        }
        mcp_sessione_usa(st, NULL);
        mcp_sessione_chiudi(altra);
        mcp_chiudi(st);
        printf("     %zu casi: c'e' quando la nota e' una, intera e di piu'"
               " righe; %zu nomi: solo a claude-code\n",
               sizeof casi / sizeof casi[0], sizeof nomi / sizeof nomi[0]);
    }

    printf("\nTUTTI I GATE VERDI: il motore e' uno strumento onesto.\n");
    return salti_riepiloga();       /* SALTATI: ... e, con
                                     * DDBB_GATES_STRICT=1, l'EXIT */
}
