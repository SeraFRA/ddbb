/*
 * gateway.c — il custode: la lavagna a un solo padrone. CAPITOLO 14.
 *
 * L'implementazione del contratto [L1]..[L6] di gateway.h. Il nucleo
 * non ha Un'opinione: le righe intere vanno a mcp_gestisci (che non
 * cambia di una riga [L3]), le risposte tornano per la stessa porta.
 * Qui vive solo la MECANICA DELLA PORTA: socket portabili (WinSock
 * su Windows, BSD su POSIX — una fonte sola: il banco e i clienti
 * passano da queste funzioni), righe a pezzi che aspettano di essere
 * intere nel buffer del loro cliente [L4], risposte che aspettano
 * il loro cliente nella loro coda di uscita.
 *
 * POST MORTEM DELLA PUTTANATA EVITATA (scritto perche' quasi fatta):
 * il primo abbozzo leggeva col recv BLOCCANTE dal cliente che
 * arrivava prima: un cliente muto congelava il custode e la lavagna
 * intera. No: la lettura e' NON bloccante e gira a eventi — la
 * lentezza di uno resta nel suo buffer [L4], e' il contratto.
 */
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <errno.h>

#include "gateway.h"
#include "json.h"

#if defined(_WIN32)
# pragma GCC diagnostic push
# pragma GCC diagnostic ignored "-Wpedantic"
# include <winsock2.h>
# include <ws2tcpip.h>
# pragma GCC diagnostic pop
#else
# include <sys/types.h>
# include <sys/socket.h>
# include <sys/select.h>              /* select, fd_set: POSIX li sta qui */
# include <netinet/in.h>
# include <netinet/tcp.h>             /* TCP_NODELAY: la cura del Nagle */
# include <arpa/inet.h>
# include <unistd.h>
# include <fcntl.h>
# include <errno.h>
typedef int SOCKET;
# define INVALID_SOCKET (-1)
# define SOCKET_ERROR   (-1)
# define closesocket(fd) close((fd))
#endif

/* il bootstrap dei socket (init/fini) e il TCP_NODELAY vivono nel
 * FILE DEL CLIENTE (gateway_cliente.c): il custode li prende da li'.
 * Il motivo [P10]: l'hook prefetch cliente della lavagna linka il
 * cliente, NON il custode — altrimenti si trascinerebbe
 * mcp_gestisci e il server intero dentro un processo che gira a
 * ogni turno. */

/* il socket non blocca: leggere quando non c'e' niente e' riprovare
 * dopo, non addormentarsi con la lavagna in mano [L4] */
static int sblocca(SOCKET fd)
{
#if defined(_WIN32)
    u_long uno = 1;
    return ioctlsocket(fd, FIONBIO, &uno) == 0 ? 0 : -1;
#else
    int f = fcntl(fd, F_GETFL, 0);
    if (f < 0)
        return -1;
    return fcntl(fd, F_SETFL, f | O_NONBLOCK) == 0 ? 0 : -1;
#endif
}

static int e_di_nuovo_piu_tardi(void)
{
#if defined(_WIN32)
    return WSAGetLastError() == WSAEWOULDBLOCK;
#else
    return errno == EAGAIN || errno == EWOULDBLOCK;
#endif
}

/* NAGLE: la cura vive nel file del cliente (gateway_niente_nagle):
 * stessa pillola per il socket accettato e per chi parte. */

/* --------------------------------------------------------- i clienti */

struct gateway_conn {
    SOCKET   fd;                       /* INVALID = slot libero     */
    char    *in;                       /* la riga in costruzione    */
    size_t   in_cap, in_len;
    char    *out;                      /* la coda di uscita [L4]    */
    size_t   out_cap, out_off, out_len;
    mcp_sessione_t *ses;               /* il SUO turno [L7]         */
    int      salutato;                 /* la prima riga era buona [L8] */
};

struct gateway {
    mcp_t             *mo;
    SOCKET             ascolto;
    struct gateway_conn conn[GATEWAY_CLIENTI_MAX];
    size_t             clienti_tot;
};

static void conn_a_vuoto(struct gateway_conn *c)
{
    if (c->fd != INVALID_SOCKET)
        closesocket(c->fd);
    free(c->in);
    free(c->out);
    mcp_sessione_chiudi(c->ses);
    memset(c, 0, sizeof *c);
    c->fd = INVALID_SOCKET;
}

/* ------------------------------------------------------------ il giro */

/* accoda UNA risposta intera (col suo newline: la riga e' un'unita'
 * [M1]). Ritorna 0 = accodata, 1 = oltre il tetto GATEWAY_CODA_MAX
 * (dichiarato in gateway.h), 2 = memoria finita: la causa si dichiara
 * dove nasce, chi risponde non deve indovinarla. */
static int coda_risposta(struct gateway_conn *c, const char *risposta,
                         size_t n)
{
    size_t pendenti = c->out_len - c->out_off;
    if (n >= GATEWAY_CODA_MAX ||
        pendenti > GATEWAY_CODA_MAX - n - 1)
        return 1;                   /* il tetto, non la memoria */

    size_t necessari = pendenti + n + 1;
    if (c->out_off > 0) {
        if (pendenti > 0)
            memmove(c->out, c->out + c->out_off, pendenti);
        c->out_off = 0;
        c->out_len = pendenti;
    }
    if (necessari > c->out_cap) {
        size_t nuova = c->out_cap ? c->out_cap : 4096;
        while (nuova < necessari) {
            if (nuova > GATEWAY_CODA_MAX / 2) {
                nuova = GATEWAY_CODA_MAX;
                break;
            }
            nuova *= 2;
        }
        char *buf = realloc(c->out, nuova);
        if (!buf)
            return 2;                   /* OOM: non e' il tetto */
        c->out = buf;
        c->out_cap = nuova;
    }
    memcpy(c->out + c->out_len, risposta, n);
    c->out[c->out_len + n] = '\n';
    c->out_len = necessari;
    return 0;
}

/* [L8] la prima riga e' una richiesta del filo? Un oggetto JSON con un
 * `method`: a "POST / HTTP/1.1" basta questo per restare fuori. */
static int riga_buona(const char *riga, size_t len)
{
    jval_t *v = json_parse(riga, len);
    int buona = v && json_str(json_get(v, "method"), NULL) != NULL;
    json_libera(v);
    return buona;
}

/* una riga intera del cliente -> il filo del cap. 11 [L3] */
static size_t serva_riga(gateway_t *g, struct gateway_conn *c,
                         const char *riga, size_t len)
{
    size_t rl = 0;
    char *risposta = NULL;
    /* POST MORTEM (28-12): senza questa porta una richiesta HTTP scriveva
     * nella memoria. Le intestazioni erano righe sbagliate, ognuna col suo
     * errore, e poi il CORPO era una riga giusta: `put` eseguita. Il danno
     * non sta nella riga rotta, sta in quella dopo: per questo si chiude. */
    if (!c->salutato) {
        if (!riga_buona(riga, len)) {
            fprintf(stderr, "[gateway] la prima riga non e' una richiesta:"
                            " cliente chiuso, niente eseguito [L8]\n");
            conn_a_vuoto(c);
            return 0;
        }
        c->salutato = 1;
    }
    mcp_sessione_usa(g->mo, c->ses);     /* parla lui, col suo turno [L7] */
    int esito_filo = mcp_gestisci(g->mo, riga, len, &risposta, &rl);
    mcp_sessione_usa(g->mo, NULL);       /* nessun puntatore resta appeso */
    if (esito_filo != 0) {
        fprintf(stderr, "[gateway] memoria del filo: richiesta persa"
                        " (dichiarato, non taciuto)\n");
        return 0;
    }
    if (risposta) {
        /* il filo parla A RIGHE: la risposta porta il suo newline, o
         * il cliente non la riconosce mai come oggetto finito [M1] */
        int esito = coda_risposta(c, risposta, rl);
        if (esito != 0) {
            /* un controllo solo [morte atomica]: la causa e' gia'
             * nell'esito, qui si dice soltanto */
            if (esito == 1)
                fprintf(stderr, "[gateway] coda di uscita oltre %zu byte:"
                                " cliente espulso\n", GATEWAY_CODA_MAX);
            else
                fprintf(stderr, "[gateway] memoria esaurita accodando la"
                                " risposta: cliente espulso\n");
            conn_a_vuoto(c);
        }
        free(risposta);
        return 1;
    }
    return 0;                           /* notifica: la risposta e'
                                           il silenzio [M1]         */
}

size_t gateway_gira(gateway_t *g, int timeout_ms)
{
    if (!g)
        return 0;
    fd_set leggibili, scrivibili;
    FD_ZERO(&leggibili);
    FD_ZERO(&scrivibili);
    SOCKET massimo = g->ascolto;
    FD_SET(g->ascolto, &leggibili);
    for (int i = 0; i < GATEWAY_CLIENTI_MAX; i++) {
        struct gateway_conn *c = &g->conn[i];
        if (c->fd == INVALID_SOCKET)
            continue;
        FD_SET(c->fd, &leggibili);      /* c'e' sempre da leggere    */
        if (c->out_off < c->out_len)
            FD_SET(c->fd, &scrivibili); /* la coda vuole andare      */
        if (c->fd > massimo)
            massimo = c->fd;
    }
    struct timeval tv;
    struct timeval *attesa = NULL;
    if (timeout_ms >= 0) {
        tv.tv_sec = timeout_ms / 1000;
        tv.tv_usec = (timeout_ms % 1000) * 1000;
        attesa = &tv;
    }
    int rselect = select((int)massimo + 1, &leggibili, &scrivibili, NULL,
                         attesa);
    if (rselect == SOCKET_ERROR)
        return 0;                       /* un giro così; si torna [L4] */

    size_t servite = 0;

    /* la porta: un nuovo cliente prende uno slot, il diciassettesimo
     * si richiude da solo (dichiarato in gateway.h) */
    if (FD_ISSET(g->ascolto, &leggibili)) {
        SOCKET nuovo = accept(g->ascolto, NULL, NULL);
        if (nuovo != INVALID_SOCKET) {
            int buco = -1;
            for (int i = 0; i < GATEWAY_CLIENTI_MAX && buco < 0; i++)
                if (g->conn[i].fd == INVALID_SOCKET)
                    buco = i;
            if (buco < 0 || sblocca(nuovo) != 0) {
                closesocket(nuovo);
            } else {
                gateway_niente_nagle((int)nuovo);
                memset(&g->conn[buco], 0, sizeof g->conn[buco]);
                g->conn[buco].fd = nuovo;
                g->conn[buco].in_cap = 4096;
                g->conn[buco].in = malloc(g->conn[buco].in_cap);
                g->conn[buco].ses = mcp_sessione_apri();
                if (!g->conn[buco].in || !g->conn[buco].ses)
                    conn_a_vuoto(&g->conn[buco]);
                else
                    g->clienti_tot++;
            }
        }
    }

    for (int i = 0; i < GATEWAY_CLIENTI_MAX; i++) {
        struct gateway_conn *c = &g->conn[i];
        if (c->fd == INVALID_SOCKET)
            continue;
        if (FD_ISSET(c->fd, &leggibili)) {
            for (;;) {
                if (c->in_len + 1 >= c->in_cap) {
                    if (c->in_cap >= GATEWAY_RIGA_MAX) {
                        /* il filo non e' un romanzo [M1]: il cliente
                         * che non finisce una riga se ne va */
                        fprintf(stderr, "[gateway] riga oltre %zu byte:"
                                        " cliente espulso\n",
                                GATEWAY_RIGA_MAX);
                        conn_a_vuoto(c);
                        break;
                    }
                    char *buf = realloc(c->in, c->in_cap * 2);
                    if (!buf) {
                        conn_a_vuoto(c);
                        break;
                    }
                    c->in = buf;
                    c->in_cap *= 2;
                }
                int letti = (int)recv(c->fd, c->in + c->in_len,
                                       (int)(c->in_cap - c->in_len - 1), 0);
                if (letti == SOCKET_ERROR) {
                    if (e_di_nuovo_piu_tardi())
                        break;          /* per ora e' tutto [L4]      */
                    conn_a_vuoto(c);      /* rotto: via lui, non tutti */
                    break;
                }
                if (letti == 0) {       /* il cliente ha salutato    */
                    conn_a_vuoto(c);
                    break;
                }
                c->in_len += (size_t)letti;
                c->in[c->in_len] = '\0';
                /* le righe intere che c'erano gia' dentro: servite e
                 * compattate — la coda del cliente e' SUA [L4] */
                size_t inizio = 0;
                for (size_t p = 0; p < c->in_len; p++) {
                    if (c->in[p] != '\n')
                        continue;
                    size_t riga_len = p - inizio;
                    if (p > inizio && c->in[p - 1] == '\r') {
                        riga_len--;
                        c->in[inizio + riga_len] = '\0';
                    } else {
                        c->in[p] = '\0';
                    }
                    const char *riga = c->in + inizio;
                    if (riga_len > 0)  /* la riga vuota e' rumore    */
                        servite += serva_riga(g, c, riga, riga_len);
                    inizio = p + 1;
                    if (c->fd == INVALID_SOCKET)
                        break;
                }
                /* espulsa mentre servivamo (tetto o OOM in
                 * coda_risposta): si ESCE dal giro di recv, non si
                 * continua su una connessione morta — il guard che
                 * salta il cliente e' quello sotto, fuori da qui */
                if (c->fd == INVALID_SOCKET)
                    break;
                if (inizio > 0) {
                    memmove(c->in, c->in + inizio, c->in_len - inizio + 1);
                    c->in_len -= inizio;
                }
            }
        }
        if (c->fd == INVALID_SOCKET)
            continue;                   /* espulso mentre leggevamo  */
        if (FD_ISSET(c->fd, &scrivibili) || c->out_off < c->out_len) {
            for (;;) {
                size_t resto = c->out_len - c->out_off;
                if (resto == 0)
                    break;
                int scritti = (int)send(c->fd, c->out + c->out_off,
                                        (int)resto, 0);
                if (scritti == SOCKET_ERROR) {
                    if (e_di_nuovo_piu_tardi())
                        break;          /* il cliente non legge: la
                                           coda aspetta LUI [L4]     */
                    conn_a_vuoto(c);
                    break;
                }
                c->out_off += (size_t)scritti;
                if (c->out_off == c->out_len)
                    c->out_off = c->out_len = 0;   /* coda vuota, via */
            }
        }
    }
    return servite;
}

size_t gateway_clienti(const gateway_t *g)
{
    if (!g)
        return 0;
    size_t n = 0;
    for (int i = 0; i < GATEWAY_CLIENTI_MAX; i++)
        if (g->conn[i].fd != INVALID_SOCKET)
            n++;
    return n;
}

size_t gateway_clienti_tot(const gateway_t *g)
{
    return g ? g->clienti_tot : 0;
}

/* ------------------------------------------------------------ la porta */

gateway_t *gateway_apri(mcp_t *s, uint32_t *porta)
{
    if (!s)
        return NULL;
    if (gateway_porta_init() != 0)
        return NULL;
    gateway_t *g = calloc(1, sizeof *g);
    if (!g) {
        gateway_porta_fini();
        return NULL;
    }
    g->mo = s;
    for (int i = 0; i < GATEWAY_CLIENTI_MAX; i++)
        g->conn[i].fd = INVALID_SOCKET;

    g->ascolto = socket(AF_INET, SOCK_STREAM, 0);
    if (g->ascolto == INVALID_SOCKET) {
        free(g);
        gateway_porta_fini();
        return NULL;
    }
    struct sockaddr_in mega;
    memset(&mega, 0, sizeof mega);
    mega.sin_family = AF_INET;
    mega.sin_addr.s_addr = htonl(GATEWAY_LOOPBACK);   /* porta stretta [L6] */
    mega.sin_port = 0;                               /* l'OS sceglie      */
    if (bind(g->ascolto, (struct sockaddr *)&mega, sizeof mega) != 0 ||
        listen(g->ascolto, 8) != 0 || sblocca(g->ascolto) != 0) {
        closesocket(g->ascolto);
        free(g);
        gateway_porta_fini();
        return NULL;
    }
    socklen_t l = sizeof mega;
    if (getsockname(g->ascolto, (struct sockaddr *)&mega, &l) != 0) {
        closesocket(g->ascolto);
        free(g);
        gateway_porta_fini();
        return NULL;
    }
    if (porta)
        *porta = (uint32_t)ntohs(mega.sin_port);
    return g;
}

void gateway_chiudi(gateway_t *g)
{
    if (!g)
        return;
    for (int i = 0; i < GATEWAY_CLIENTI_MAX; i++)
        if (g->conn[i].fd != INVALID_SOCKET)
            conn_a_vuoto(&g->conn[i]);
    closesocket(g->ascolto);
    free(g);
    gateway_porta_fini();
}

