/*
 * custode.c — IL PADRONE DEL DB [I11]: il lucchetto, e chi lo tiene.
 *
 * Nato dal taglio del monolite mcp_server.c: il codice qui sotto e' quello
 * di prima, spostato senza riscritture (la storia completa sta in
 * didattica/post-mortem.md, il contratto in mcp_server.h e nelle docs).
 *
 * LA MECCANICA, in una riga: un db ha UN padrone, e il padrone lo dice il
 * sistema operativo (<db>.lock), non la buona volonta' dei processi.
 *  - il lucchetto dell'OS esclude i PROCESSI: se un secondo processo apre
 *    lo stesso file, esce ad alta voce invece di aprire un secondo WAL
 *    sullo stesso `.wal`;
 *  - il registro in-process (padroni[]) esclude i DOPPI OPEN INTERNI:
 *    fcntl non blocca mai un processo contro se' stesso (POSIX), e quello
 *    e' proprio il caso del banco di prova.
 * I due non sono la stessa cosa e servono entrambi: il primo e' il
 * contratto, il secondo e' la sua ombra dentro un processo.
 *
 * UN FILE HA UNA SOLA GRAFIA: il confronto fra padroni e' per stringa,
 * quindi la stringa deve essere canonica PRIMA di arrivare qui —
 * percorso_canonico, chiamata da mcp_apri. Senza, `p.db` e `./p.db` erano
 * due voci del registro e lo stesso file al disco (provato su Linux; su
 * Windows il lock dell'OS lo maschera, perche' LockFileEx vale anche fra
 * handle dello stesso processo).
 *
 * LIMITI dichiarati: la proprieta' e' del PROCESSO, non della sessione; il
 * cartellino col pid e' diagnostica (finestra di microsecondi fra lucchetto
 * e penna, e i pid si riciclano); e il registro in-process tiene al massimo
 * PADRONI_MAX db.
 */
#ifndef _WIN32
/* realpath e' POSIX.1-2008, ma glibc la dichiara in <stdlib.h> solo se e'
 * attiva __USE_MISC oppure __USE_XOPEN_EXTENDED: il solo
 * _POSIX_C_SOURCE=200809L attiva __USE_XOPEN2K8, che per realpath non
 * basta, e senza questa riga la build muore in percorso_canonico con
 * "implicit declaration of function 'realpath'" (segnalato da
 * SeraFRA/business il 19-12, glibc 2.41/gcc 14; riprodotto in WSL su
 * glibc 2.43 senza -O: a -O2 lo maschera il _FORTIFY_SOURCE di default
 * della gcc Ubuntu, che la dichiara dal blocco fortify di bits/stdlib.h).
 * _XOPEN_SOURCE=700 accende __USE_XOPEN_EXTENDED in features.h, catena
 * presente in ogni glibc: la dichiarazione non dipende piu' dal
 * toolchain. Storia completa in didattica/post-mortem.md. Su MinGW non
 * cambia nulla: il ramo _WIN32 qui sotto usa GetFullPathNameA. */
#define _XOPEN_SOURCE 700
#endif
#include <stdlib.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>

#ifdef _WIN32
# pragma GCC diagnostic push
# pragma GCC diagnostic ignored "-Wpedantic"
# include <windows.h>
# pragma GCC diagnostic pop
#else
# include <fcntl.h>
# include <unistd.h>
# include <sys/types.h>
#endif

#include "custode.h"
#include "mcp_interno.h"

/* ----------------------------------------------- il padrone del db [I11] */

/* UN PERCORSO, UNA FORMA: la sola funzione di normalizzazione [I11].
 *
 * Il 18-12 l'audit ha dimostrato il buco: il registro dei padroni confrontava
 * la stringa, quindi `p.db` e `./p.db` risultavano due db diversi al registro
 * e lo STESSO file al disco — tre padroni vivi con due `motore_t` e due `wal_t`
 * sullo stesso `.wal` (provato su Linux; su Windows il lock dell'OS lo
 * maschera, perche' LockFileEx vale anche fra handle dello stesso processo).
 *
 * La forma canonica e' una sola: percorso assoluto, nessun ".", nessun ".."
 * rimasto, una barra sola fra i pezzi. Su POSIX si parte da realpath quando il
 * file esiste (scioglie anche i link simbolici); su Windows GetFullPathNameA.
 * Il caso che NON si canonizza con realpath — il file che deve ancora nascere —
 * si risolve sui pezzi, che e' quello che serve al custode, il quale il file lo
 * crea. 0 = scritto in out, -1 = percorso impossibile o troppo lungo. */
int percorso_canonico(const char *in, char *out, size_t cap)
{
    if (!in || !*in || !out || cap < 2)
        return -1;
    char pieno[512];
#ifdef _WIN32
    DWORD n = GetFullPathNameA(in, (DWORD)sizeof pieno, pieno, NULL);
    if (n == 0 || n >= sizeof pieno)
        return -1;
    char sep = '\\';
#else
    if (in[0] == '/') {
        if (snprintf(pieno, sizeof pieno, "%s", in) >= (int)sizeof pieno)
            return -1;
    } else {
        char cwd[400];
        if (!getcwd(cwd, sizeof cwd))
            return -1;
        if (snprintf(pieno, sizeof pieno, "%s/%s", cwd, in)
                >= (int)sizeof pieno)
            return -1;
    }
    /* se esiste, la verita' e' realpath: scioglie i link simbolici. Il buffer
     * lo alloca lui (NULL): realpath scrive fino a PATH_MAX, e dargli 512 byte
     * e' il modo di scoprire l'errore solo in produzione — glibc lo ha detto
     * subito, girando il gate in WSL: "buffer overflow detected". */
    {
        char *risolto = realpath(pieno, NULL);
        if (risolto) {
            int tronco = snprintf(pieno, sizeof pieno, "%s", risolto)
                         >= (int)sizeof pieno;
            free(risolto);
            if (tronco)
                return -1;
        }
    }
    char sep = '/';
#endif
    /* i pezzi: si copiano in avanti, e ".." toglie l'ultimo scritto */
    size_t uscita = 0;
    size_t i = 0;
    if (sep != '/' && pieno[0] && pieno[1] == ':') {   /* "C:" su Windows */
        out[uscita++] = pieno[0];
        out[uscita++] = pieno[1];
        i = 2;                      /* l'unita' e' scritta: si riparte dopo */
    }
    while (pieno[i]) {
        while (pieno[i] == '/' || pieno[i] == '\\')
            i++;
        if (!pieno[i])
            break;
        size_t inizio = i;
        while (pieno[i] && pieno[i] != '/' && pieno[i] != '\\')
            i++;
        size_t len = i - inizio;
        if (len == 1 && pieno[inizio] == '.')
            continue;
        if (len == 2 && pieno[inizio] == '.' && pieno[inizio + 1] == '.') {
            while (uscita > 0 && out[uscita - 1] != sep)
                uscita--;
            if (uscita > 0)
                uscita--;                /* via anche la barra */
            continue;
        }
        if (uscita + 1 + len >= cap)
            return -1;
        out[uscita++] = sep;
        memcpy(out + uscita, pieno + inizio, len);
        uscita += len;
    }
    if (uscita == 0) {
        out[0] = sep;
        out[1] = 0;
        return 0;
    }
    out[uscita] = 0;
    return 0;
}

/* il registro dei db che QUESTO processo possiede: fcntl esclude i
 * processi, non i doppi open interni (POSIX: un processo non si
 * blocca mai da solo); il registro chiude anche il caso in-process,
 * che e' poi quello del banco di prova. Il confronto e' per STRINGA
 * di percorso, e la stringa arriva gia' canonica da mcp_apri
 * (percorso_canonico, la stessa che usa `salva` per il taglio del WAL):
 * senza quella porta, `p.db` e `./p.db` erano due voci qui e lo stesso
 * file al disco. */
#define PADRONI_MAX 16
static char padroni[PADRONI_MAX][512];
static int  padroni_vivi[PADRONI_MAX];

static unsigned long pid_nostro(void)
{
#ifdef _WIN32
    return (unsigned long)GetCurrentProcessId();
#else
    return (unsigned long)getpid();
#endif
}

/* il secondo arriva e la porta e' chiusa: gli si dice chi la tiene.
 * Il pid sta nel cartellino ALL'OFFSET 64: la zona chiusa dal
 * lucchetto e' solo la testa del file (i primi 16 byte), cosi' il
 * secondo padrone PUO' leggere chi tiene la porta anche mentre la
 * tiene — la lezione dell'hook [P3] vale anche qui. E' diagnostica
 * onesta, non verita' [I11]: finestra di microsecondi tra lucchetto
 * e penna, e i pid si riciclano */
#define CARTELLINO_OFFSET 64

static void custode_annuncia_occupato(const char *percorso_lock,
                                      const char *percorso_db)
{
    char pid[32] = "?";
    FILE *c = fopen(percorso_lock, "rb");
    if (c) {
        if (fseek(c, CARTELLINO_OFFSET, SEEK_SET) == 0 && fgets(pid, sizeof pid, c)) {
            size_t l = strlen(pid);
            while (l && (pid[l - 1] == '\n' || pid[l - 1] == '\r'))
                pid[--l] = '\0';
            if (l == 0)
                snprintf(pid, sizeof pid, "?");
        } else {
            snprintf(pid, sizeof pid, "?");
        }
        fclose(c);
    }
    fprintf(stderr, "[I11] \"%s\" e' gia' posseduto (cartellino: pid %s):"
                    " un db, un solo padrone — chiudi l'altro server o"
                    " apri un altro file\n", percorso_db, pid);
}

/* ------------------------------------- il lucchetto dell'OS, una fonte sola
 *
 * Lo prendono DUE porta con due scopi diversi, e la meccanica e' UNA:
 *  - custode_prendi   -> il PADRONE del db [I11];
 *  - custode_trattieni-> chi CREA un file nuovo (unpack [PA4]) e deve
 *    essere certa che nessun altro lo possieda nel frattempo.
 * Ritorna 0 = lucchetto in *hdl, -1 = il file di lucchetto non si
 * crea/apre, -2 = la porta e' chiusa (luchetto altrui). */
static int lucchetto_OS_prendi(const char *percorso_lock, void **hdl)
{
#ifdef _WIN32
    HANDLE h = CreateFileA(percorso_lock, GENERIC_READ | GENERIC_WRITE,
                           FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                           OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE)
        return -1;
    /* si chiude SOLO la testa del file (16 byte): il cartellino a
     * offset 64 resta leggibile al secondo che arrivera' */
    OVERLAPPED ov;
    memset(&ov, 0, sizeof ov);
    if (!LockFileEx(h, LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY,
                    0, 16, 0, &ov)) {
        CloseHandle(h);
        return -2;
    }
    *hdl = (void *)h;
#else
    int fd = open(percorso_lock, O_RDWR | O_CREAT, 0644);
    if (fd < 0)
        return -1;
    /* fcntl, non flock: e' POSIX del 1990, dichiarato con
     * -std=c11 + _POSIX_C_SOURCE, e i conflitti sono per processo —
     * il registro qui sopra copre il caso dentro questo processo.
     * TRAPPOLA (catturata dal banco due-processi in CI): i lock
     * fcntl muoiono quando il processo chiude UN fd qualunque dello
     * stesso file — quindi dopo di qui il cartellino va scritto
     * col MEDESIMO fd, mai con una fopen/fclose che chiuderebbe
     * la porta appena chiusa */
    struct flock lk;
    memset(&lk, 0, sizeof lk);
    lk.l_type = F_WRLCK;
    lk.l_whence = SEEK_SET;
    lk.l_start = 0;
    lk.l_len = 16;                      /* la testa: il resto si legge */
    if (fcntl(fd, F_SETLK, &lk) == -1) {
        close(fd);
        return -2;
    }
    *hdl = (void *)(intptr_t)fd;
#endif
    return 0;
}

static void lucchetto_OS_lascia(void *hdl)
{
#ifdef _WIN32
    CloseHandle((HANDLE)hdl);
#else
    close((int)(intptr_t)hdl);
#endif
}

/* il cartellino col pid, scritto col MEDESIMO manico del lucchetto
 * (la trappola fcntl di sopra vale anche qui) */
static void cartellino_scrivi(void *hdl)
{
    char pid_buf[32];
    int n = snprintf(pid_buf, sizeof pid_buf, "%lu\n", pid_nostro());
#ifdef _WIN32
    LARGE_INTEGER pos;
    DWORD scritti = 0;
    pos.QuadPart = CARTELLINO_OFFSET;
    if (SetFilePointerEx((HANDLE)hdl, pos, NULL, FILE_BEGIN))
        WriteFile((HANDLE)hdl, pid_buf, (DWORD)n, &scritti, NULL);
#else
    if (lseek((int)(intptr_t)hdl, CARTELLINO_OFFSET, SEEK_SET) != (off_t)-1 &&
            write((int)(intptr_t)hdl, pid_buf, (size_t)n) < 0) {
        /* muto di proposito: il cartellino e' diagnostica, il
         * lucchetto e' il contratto */
    }
#endif
}

/* prende il lucchetto: 0 = padrone, -1 = la porta era chiusa (e la
 * riga l'ha gia' detto ad alta voce). Al SO tocca il resto: chi muore
 * rilascia da solo, il crash incluso [I11] */
int custode_prendi(mcp_t *s, const char *percorso_db)
{
    if (!s || !percorso_db)
        return -1;
    if (strlen(percorso_db) >= sizeof s->percorso_db) {
        fprintf(stderr, "[I11] percorso del db oltre %zu byte\n",
                sizeof s->percorso_db);
        return -1;
    }
    int buco = -1;
    for (int i = 0; i < PADRONI_MAX; i++) {
        if (padroni_vivi[i]) {
            if (strcmp(padroni[i], percorso_db) == 0) {
                fprintf(stderr, "[I11] \"%s\" e' gia' posseduto da QUESTO"
                                " processo: un db, un solo padrone\n",
                        percorso_db);
                return -1;
            }
        } else if (buco < 0) {
            buco = i;
        }
    }
    if (buco < 0) {
        fprintf(stderr, "[I11] questo processo possiede gia' %d db:"
                        " il tetto del registro\n", PADRONI_MAX);
        return -1;
    }
    char percorso_lock[512 + 8];
    if ((size_t)snprintf(percorso_lock, sizeof percorso_lock,
                         "%s.lock", percorso_db) >= sizeof percorso_lock) {
        fprintf(stderr, "[I11] percorso del lucchetto troppo lungo\n");
        return -1;
    }
    void *hdl = NULL;
    int esito_lucchetto = lucchetto_OS_prendi(percorso_lock, &hdl);
    if (esito_lucchetto == -1) {
        fprintf(stderr, "[I11] il lucchetto \"%s\" non si crea/apro:"
                        " niente proprieta', niente server\n",
                percorso_lock);
        return -1;
    }
    if (esito_lucchetto == -2) {
        custode_annuncia_occupato(percorso_lock, percorso_db);
        return -1;
    }
    /* il cartellino, col MEDESIMO manico del lucchetto: qui un
     * secondo handle aperto/chiuso non libererebbe nulla (LockFileEx
     * e' per-handle), ma il cammino unico evita di trascinare
     * l'analoga trappola POSIX */
    cartellino_scrivi(hdl);
#ifdef _WIN32
    s->lucchetto = hdl;
#else
    s->lucchetto = (int)(intptr_t)hdl;
#endif
    snprintf(padroni[buco], sizeof padroni[buco], "%s", percorso_db);
    padroni_vivi[buco] = 1;
    return 0;
}

/* restituisce il lucchetto: OS e registro nello stesso gesto, perche'
 * la proprieta' muore atomica o non muore [I11] */
void custode_lascia(mcp_t *s)
{
    if (!s)
        return;
#ifdef _WIN32
    if (s->lucchetto) {
        lucchetto_OS_lascia(s->lucchetto);
        s->lucchetto = NULL;
    }
#else
    if (s->lucchetto >= 0) {
        lucchetto_OS_lascia((void *)(intptr_t)s->lucchetto);
        s->lucchetto = -1;
    }
#endif
    if (s->percorso_db[0]) {
        for (int i = 0; i < PADRONI_MAX; i++) {
            if (padroni_vivi[i] &&
                    strcmp(padroni[i], s->percorso_db) == 0) {
                padroni_vivi[i] = 0;
                break;
            }
        }
    }
}

/* ----------------------- [PA4][I11] trattenere una destinazione che deve nascere
 *
 * unpack CREA un file nuovo e deve essere certa che nessun altro lo
 * possieda fra il controllo e la creazione: trattiene il lucchetto OS
 * di <dest>.lock per TUTTA l'operazione, SENZA registrarne la
 * proprieta' (il server non possiede la destinazione: la crea e
 * basta, il padrone sara' chi la aprira'). Il registro in-process si
 * controlla lo stesso: fcntl non blocca mai un processo contro se'
 * stesso (POSIX), e due mcp_t vivi nello stesso processo sono il caso
 * del banco. 0 = lucchetto in *hdl (da restituire con
 * custode_rilascia); -1 = posseduto o impossibile — la riga l'ha gia'
 * detta ad alta voce. Finestra residua dichiarata: uno scrittore che
 * non prende il lucchetto (un `cp`) resta fuori contratto, come in
 * [I11]. */
int custode_trattieni(const char *percorso_db, void **hdl)
{
    if (!percorso_db || !hdl)
        return -1;
    *hdl = NULL;
    for (int i = 0; i < PADRONI_MAX; i++) {
        if (padroni_vivi[i] && strcmp(padroni[i], percorso_db) == 0) {
            fprintf(stderr, "[I11] \"%s\" e' gia' posseduto da QUESTO"
                            " processo: un db, un solo padrone\n",
                    percorso_db);
            return -1;
        }
    }
    char percorso_lock[512 + 8];
    if ((size_t)snprintf(percorso_lock, sizeof percorso_lock,
                         "%s.lock", percorso_db) >= sizeof percorso_lock) {
        fprintf(stderr, "[I11] percorso del lucchetto troppo lungo\n");
        return -1;
    }
    int esito = lucchetto_OS_prendi(percorso_lock, hdl);
    if (esito == -1) {
        fprintf(stderr, "[I11] il lucchetto \"%s\" non si crea/apro:\n"
                        " niente creazione sicura, niente unpack\n",
                percorso_lock);
        return -1;
    }
    if (esito == -2) {
        custode_annuncia_occupato(percorso_lock, percorso_db);
        return -1;
    }
    return 0;
}

void custode_rilascia(const char *percorso_db, void *hdl)
{
    (void)percorso_db;      /* il registro non e' stato toccato */
    if (hdl)
        lucchetto_OS_lascia(hdl);
}
