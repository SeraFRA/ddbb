/*
 * mcp_bridge.c - il PONTE fra un client MCP su stdio e la lavagna.
 *
 * Claude Code e Vibe avviano un programma e gli parlano su una pipe: con
 * mcp_server ogni chat vuole il db per se' [I11], e la seconda resta
 * fuori. Il ponte sta al posto del server: porta le righe al gateway
 * (capitolo 14), e se il gateway non c'e' lo accende, come fa tmux.
 *
 *   mcp_bridge [--exit-empty=SECONDI] file.db [tick]
 *
 * IL CONTRATTO (didattica/preregistrazione-ponte.md):
 *  [L11] Porta le righe e basta: le risposte passano senza essere toccate.
 *        Una riga la ripete: l'`initialize` del client, quando la lavagna e'
 *        ripartita. Chi parla lo sa la sessione [M25], e quella e' nuova.
 *  [L12] Accende la lavagna se e' spenta. Se piu' ponti ci provano insieme
 *        decide il lucchetto [I11]. Entro 5 secondi risponde o dice perche'.
 *  [L13] Sa con chi parla: il segno nel file-porta e quello nel saluto
 *        devono essere uguali, o la porta e' di un altro.
 *  [L14] Non finge: una richiesta partita e rimasta senza risposta ha un
 *        esito SCONOSCIUTO. Si dichiara, e non si rispedisce mai.
 *
 * I LIMITI:
 *  - una riga alla volta: la seconda aspetta la risposta della prima;
 *  - una lavagna viva ma ferma si aspetta per sempre, come un server fermo;
 *  - la lavagna accende i modi (MOTORE_*) dall'ambiente del primo ponte.
 */
#if defined(_WIN32)
# include <windows.h>
#else
# include <errno.h>
# include <fcntl.h>
# include <signal.h>
# include <sys/types.h>
# include <sys/wait.h>
# include <time.h>
# include <unistd.h>
#endif

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gateway.h"
#include "json.h"
#include "riga_stdin.h"

#define COLLEGA_MS     5000   /* [L12] il tetto dichiarato                 */
#define SALUTO_MS      1000   /* quanto si aspetta il segno                */
#define RIPROVA_MS     1000   /* una porta gia' fallita: su Windows bussare
                               * a una porta morta costa circa 2 secondi   */
#define RIAVVIO_MS      300   /* fra due avvii del gateway                 */
#define PASSO_MS         50
#define PERCORSO_MAX   4096

#define ERR_IGNOTO    -32001  /* partita, esito sconosciuto                */
#define ERR_STACCATO  -32002  /* mai partita                               */

typedef struct {
    const char *db, *tick;            /* tick NULL = il default del gateway */
    char        vuoto[40];            /* --exit-empty, com'e' arrivato      */
    char        gateway[PERCORSO_MAX];

    gateway_cliente_t cl;             /* fd < 0 = non collegato             */
    char  *apertura;                  /* l'ultima initialize, col newline   */
    size_t apertura_len;

    uint32_t porta_no;                /* l'ultima coppia che ha fallito     */
    char     segno_no[GATEWAY_SEGNO_MAX];
    uint64_t quando_no;

    int      avviato;                 /* almeno una volta                   */
    uint64_t quando_avvio;
    int      figlio_c_e;              /* c'e' un figlio non ancora raccolto */
    long     figlio_uscita;           /* il codice dell'ultimo, -1 = non so */
#if defined(_WIN32)
    HANDLE   figlio;
#else
    pid_t    figlio;
#endif
} ponte_t;

/* ------------------------------------------------- il lato piattaforma */

/* un orologio che non torna indietro: serve solo a contare le attese */
static uint64_t adesso_ms(void)
{
#if defined(_WIN32)
    return GetTickCount64();
#else
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000 + (uint64_t)t.tv_nsec / 1000000;
#endif
}

static void dormi_ms(unsigned ms)
{
#if defined(_WIN32)
    Sleep(ms);
#else
    struct timespec t = { ms / 1000, (long)(ms % 1000) * 1000000L };
    nanosleep(&t, NULL);
#endif
}

/* il gateway sta accanto al ponte, con lo stesso nome a meno della parola:
 * vale anche per mcp_bridge-0.5.0-windows-x86_64.exe. 0 = trovato. */
static int percorso_gateway(const char *argv0, char *out, size_t cap)
{
    static const char mio[] = "mcp_bridge";
    const char *scelto = getenv("DDBB_GATEWAY");
    int n;
    if (scelto && *scelto) {
        n = snprintf(out, cap, "%s", scelto);
        return n > 0 && (size_t)n < cap ? 0 : -1;
    }
#if defined(_WIN32)
    char io[PERCORSO_MAX];
    DWORD l = GetModuleFileNameA(NULL, io, sizeof io);
    if (l == 0 || l >= sizeof io)
        return -1;
    (void)argv0;
    static const char solito[] = "mcp_gateway.exe";
#else
    const char *io = argv0 ? argv0 : mio;
    static const char solito[] = "mcp_gateway";
#endif
    const char *nome = io;
    for (const char *p = io; *p; p++)
        if (*p == '/' || *p == '\\')
            nome = p + 1;
    const char *qui = strstr(nome, mio);
    if (qui)
        n = snprintf(out, cap, "%.*smcp_gateway%s", (int)(qui - io), io,
                     qui + sizeof mio - 1);
    else
        n = snprintf(out, cap, "%.*s%s", (int)(nome - io), io, solito);
    return n > 0 && (size_t)n < cap ? 0 : -1;
}

/* 1 = il gateway avviato da questo ponte gira ancora. Quando e' uscito lo
 * raccoglie (niente zombie) e ne tiene il codice, per poterlo dire. */
static int figlio_vivo(ponte_t *p)
{
    if (!p->figlio_c_e)
        return 0;
#if defined(_WIN32)
    if (WaitForSingleObject(p->figlio, 0) == WAIT_TIMEOUT)
        return 1;
    DWORD c = 0;
    p->figlio_uscita = GetExitCodeProcess(p->figlio, &c) ? (long)c : -1;
    CloseHandle(p->figlio);
#else
    int stato = 0;
    pid_t r = waitpid(p->figlio, &stato, WNOHANG);
    if (r == 0 || (r < 0 && errno == EINTR))
        return 1;
    p->figlio_uscita = (r > 0 && WIFEXITED(stato)) ? WEXITSTATUS(stato) : -1;
#endif
    p->figlio_c_e = 0;
    return 0;
}

/* accende la lavagna, staccata: deve sopravvivere alla chat che la accende */
static void avvia_gateway(ponte_t *p)
{
    p->avviato = 1;
    p->quando_avvio = adesso_ms();
    p->figlio_uscita = -1;
#if defined(_WIN32)
    char riga[PERCORSO_MAX * 2 + 128];
    int n = snprintf(riga, sizeof riga, "\"%s\" %s \"%s\"%s%s", p->gateway,
                     p->vuoto, p->db, p->tick ? " " : "",
                     p->tick ? p->tick : "");
    if (n < 0 || (size_t)n >= sizeof riga)
        return;
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof si);
    si.cb = sizeof si;
    /* gli handle NON si ereditano: un figlio con in mano lo stdout del
     * ponte lascerebbe il client ad aspettare una fine che non arriva */
    DWORD modi = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP;
    BOOL ok = CreateProcessA(p->gateway, riga, NULL, NULL, FALSE,
                             modi | CREATE_BREAKAWAY_FROM_JOB, NULL, NULL,
                             &si, &pi);
    if (!ok && GetLastError() == ERROR_ACCESS_DENIED)
        ok = CreateProcessA(p->gateway, riga, NULL, NULL, FALSE, modi, NULL,
                            NULL, &si, &pi);
    if (!ok)
        return;
    CloseHandle(pi.hThread);
    p->figlio = pi.hProcess;
    p->figlio_c_e = 1;
#else
    char *arg[5];
    int k = 0;
    arg[k++] = p->gateway;
    arg[k++] = p->vuoto;
    arg[k++] = (char *)(uintptr_t)p->db;
    if (p->tick)
        arg[k++] = (char *)(uintptr_t)p->tick;
    arg[k] = NULL;
    pid_t f = fork();
    if (f < 0)
        return;
    if (f == 0) {
        setsid();
        int nulla = open("/dev/null", O_RDWR);
        if (nulla >= 0) {
            dup2(nulla, 0);
            dup2(nulla, 1);
            dup2(nulla, 2);
            if (nulla > 2)
                close(nulla);
        }
        execvp(arg[0], arg);
        _exit(127);
    }
    p->figlio = f;
    p->figlio_c_e = 1;
#endif
}

/* -------------------------------------------------------- il collegamento */

/* la lavagna e' ripartita: si ripete chi e' il client, e la risposta non si
 * inoltra perche' lui l'ha gia' avuta. 0 = fatto, o niente da ripetere */
static int ripresenta(ponte_t *p)
{
    char riga[1024];
    if (!p->apertura)
        return 0;
    return gateway_cliente_scrivi(&p->cl, p->apertura, p->apertura_len) == 0 &&
           gateway_cliente_leggi(&p->cl, riga, sizeof riga) == 1 ? 0 : -1;
}

/* [L13] bussa e chiede il segno. 1 = e' la nostra lavagna, collegati. */
static int saluta(ponte_t *p, uint32_t porta, const char *segno)
{
    static const char ciao[] =
        "{\"jsonrpc\":\"2.0\",\"id\":0,\"method\":\"" GATEWAY_V_HELLO "\"}\n";
    char riga[512];
    if (gateway_cliente_apri(&p->cl, porta) != 0) {
        p->cl.fd = -1;
        return 0;
    }
    gateway_cliente_pazienza(&p->cl, SALUTO_MS);
    int nostra = 0;
    if (gateway_cliente_scrivi(&p->cl, ciao, sizeof ciao - 1) == 0 &&
            gateway_cliente_leggi(&p->cl, riga, sizeof riga) == 1) {
        jval_t *v = json_parse(riga, strlen(riga));
        const char *suo = v ? json_str(json_get(json_get(v, "result"),
                                                GATEWAY_K_MARK), NULL) : NULL;
        nostra = suo && strcmp(suo, segno) == 0;
        json_libera(v);
    }
    if (!nostra || ripresenta(p) != 0) {
        gateway_cliente_chiudi(&p->cl);
        return 0;
    }
    gateway_cliente_pazienza(&p->cl, 0);
    return 1;
}

/* [L12] 0 = collegato, -1 = non ci si riesce entro il tetto */
static int collega(ponte_t *p)
{
    const uint64_t inizio = adesso_ms();
    for (;;) {
        uint32_t porta = 0;
        char segno[GATEWAY_SEGNO_MAX];
        if (gateway_leggi_porta(p->db, &porta, segno, sizeof segno) == 0 &&
                segno[0] &&
                !(porta == p->porta_no && strcmp(segno, p->segno_no) == 0 &&
                  adesso_ms() - p->quando_no < RIPROVA_MS)) {
            if (saluta(p, porta, segno))
                return 0;
            p->porta_no = porta;
            memcpy(p->segno_no, segno, sizeof segno);
            p->quando_no = adesso_ms();
        }
        if (adesso_ms() - inizio >= COLLEGA_MS)
            return -1;
        /* un figlio gia' uscito puo' aver perso il lucchetto contro una
         * lavagna che si stava spegnendo: si riprova. Se ha vinto un altro
         * ponte, il file-porta nuovo arriva da solo. */
        if (!figlio_vivo(p) && (!p->avviato ||
                adesso_ms() - p->quando_avvio >= RIAVVIO_MS))
            avvia_gateway(p);
        dormi_ms(PASSO_MS);
    }
}

/* ---------------------------------------------------------------- il giro */

static void rispondi(const char *riga, size_t len)
{
    fwrite(riga, 1, len, stdout);
    fputc('\n', stdout);
    fflush(stdout);                   /* il client non aspetta un buffer */
}

/* l'errore del ponte: lo stesso involucro del server, con l'id di chi ha
 * chiesto. 0 = detto, -1 = memoria */
static int rispondi_errore(const jval_t *id, int codice, const char *testo)
{
    jbuf_t b;
    if (jbuf_init(&b) != 0)
        return -1;
    JBUF_LIT(&b, "{\"jsonrpc\":\"2.0\",\"id\":");
    if (id)
        json_scrivi(&b, id);
    else
        JBUF_LIT(&b, "null");
    JBUF_LIT(&b, ",\"error\":{\"code\":");
    jbuf_num(&b, codice);
    JBUF_LIT(&b, ",\"message\":\"");
    jbuf_testo(&b, testo, strlen(testo));
    JBUF_LIT(&b, "\"}}");
    int esito = b.rotto ? -1 : 0;
    if (esito == 0)
        rispondi(b.p, b.n);
    jbuf_libera(&b);
    return esito;
}

/* una riga del client. `riga` ha posto per il newline dopo `len`.
 * 0 = fatto (anche quando la risposta e' un errore), -1 = memoria */
static int porta_riga(ponte_t *p, char *riga, size_t len, char *risposta,
                      size_t cap)
{
    /* si aspetta una risposta quando mcp_gestisci ne da' una: JSON rotto
     * (errore con id null), oppure un messaggio con l'id [M1] */
    jval_t *v = json_parse(riga, len);
    const jval_t *id = v ? json_get(v, "id") : NULL;
    int aspetta = !v || id;
    int esito = 0;

    /* morta mentre nessuno chiedeva: non e' partito nulla, si riaccende */
    if (p->cl.fd >= 0 && !gateway_cliente_vivo(&p->cl))
        gateway_cliente_chiudi(&p->cl);
    if (p->cl.fd < 0 && collega(p) != 0) {
        if (aspetta)
            esito = rispondi_errore(id, ERR_STACCATO,
                "the board cannot be reached: nothing was sent");
        json_libera(v);
        return esito;
    }

    riga[len] = '\n';                 /* una send sola: riga e newline */
    int ok = gateway_cliente_scrivi(&p->cl, riga, len + 1) == 0;
    if (ok && aspetta) {
        ok = gateway_cliente_leggi(&p->cl, risposta, cap) == 1;
        if (ok)
            rispondi(risposta, strlen(risposta));
        const char *metodo = v ? json_str(json_get(v, "method"), NULL) : NULL;
        if (ok && metodo && strcmp(metodo, "initialize") == 0) {
            char *copia = malloc(len + 1);
            if (copia) {
                memcpy(copia, riga, len + 1);
                free(p->apertura);
                p->apertura = copia;
                p->apertura_len = len + 1;
            }
        }
    }
    if (!ok) {
        /* [L14] partita, e poi il silenzio: puo' essere stata eseguita */
        gateway_cliente_chiudi(&p->cl);
        if (aspetta)
            esito = rispondi_errore(id, ERR_IGNOTO,
                "the board went away before answering: the outcome is"
                " unknown, read again before writing");
    }
    json_libera(v);
    return esito;
}

int main(int argc, char **argv)
{
#if !defined(_WIN32)
    signal(SIGPIPE, SIG_IGN);         /* la send torna un errore, e basta */
#endif
    static ponte_t p;
    p.cl.fd = -1;
    p.figlio_uscita = -1;
    snprintf(p.vuoto, sizeof p.vuoto, "--exit-empty");

    for (int i = 1; i < argc; i++) {
        if (strncmp(argv[i], "--exit-empty=", 13) == 0) {
            char *fine = NULL;
            long s = strtol(argv[i] + 13, &fine, 10);
            if (fine == argv[i] + 13 || *fine || s < 1 || s > 86400) {
                fprintf(stderr, "mcp_bridge: --exit-empty vuole da 1 a 86400"
                                " secondi\n");
                return 2;
            }
            snprintf(p.vuoto, sizeof p.vuoto, "--exit-empty=%ld", s);
        } else if (strncmp(argv[i], "--", 2) == 0) {
            fprintf(stderr, "mcp_bridge: opzione sconosciuta: %s\n", argv[i]);
            return 2;
        } else if (!p.db) {
            p.db = argv[i];
        } else if (!p.tick) {
            char *fine = NULL;
            unsigned long t = strtoul(argv[i], &fine, 10);
            if (fine == argv[i] || *fine || t > 4294967295ul) {
                fprintf(stderr, "mcp_bridge: il tick e' un numero di 32 bit:"
                                " %s\n", argv[i]);
                return 2;
            }
            p.tick = argv[i];
        } else {
            fprintf(stderr, "mcp_bridge: un argomento di troppo: %s\n",
                    argv[i]);
            return 2;
        }
    }
    if (!p.db || !*p.db) {
        fprintf(stderr, "uso: mcp_bridge [--exit-empty=SECONDI] file.db"
                        " [tick]\n");
        return 2;
    }
    if (percorso_gateway(argv[0], p.gateway, sizeof p.gateway) != 0) {
        fprintf(stderr, "mcp_bridge: percorso del gateway troppo lungo\n");
        return 1;
    }

    size_t cap = 1 << 16;
    const size_t cap_risposta = GATEWAY_RIGA_MAX + 4096;
    char *riga = malloc(cap);
    char *risposta = malloc(cap_risposta);
    if (!riga || !risposta) {
        fprintf(stderr, "mcp_bridge: memoria\n");
        free(riga);
        free(risposta);
        return 1;
    }

    int esito = 0;
    if (collega(&p) != 0) {
        fprintf(stderr, "mcp_bridge: la lavagna di \"%s\" non risponde entro"
                        " %d secondi.\n  gateway: %s\n", p.db,
                COLLEGA_MS / 1000, p.gateway);
        if (figlio_vivo(&p))
            fprintf(stderr, "  e' partito, ma non ha aperto la porta\n");
        else
            fprintf(stderr, "  non e' partito o e' uscito (codice %ld): di"
                            " solito un altro programma, come mcp_server,"
                            " tiene gia' questo db [I11]\n", p.figlio_uscita);
        esito = 1;
    }
    while (esito == 0) {
        size_t len = 0;
        int r = leggi_riga(&riga, &cap, &len);
        if (r < 0) {
            fprintf(stderr, "mcp_bridge: riga oltre %zu byte o memoria\n",
                    RIGA_MAX);
            esito = 1;
            break;
        }
        if (r == 0)
            break;                    /* la chat e' finita */
        if (len == 0)
            continue;
        if (porta_riga(&p, riga, len, risposta, cap_risposta) != 0) {
            fprintf(stderr, "mcp_bridge: memoria esaurita\n");
            esito = 1;
        }
    }
    gateway_cliente_chiudi(&p.cl);
    free(p.apertura);
    free(riga);
    free(risposta);
    return esito;
}
