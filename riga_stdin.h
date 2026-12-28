/*
 * riga_stdin.h — la lettura di una riga da stdin, UNA fonte sola.
 *
 * Vive in un header perche' la usano due gusci (mcp_stdio.c e
 * mcp_bridge.c) e la regola del repo e' una fonte sola: duplicare la
 * funzione nei due file sarebbe due copie che possono divergere.
 * E' `static` perche' ogni guscio si porta la sua copia in fase di
 * compilazione, senza esportare nessun simbolo.
 *
 * Il comportamento e' quello di sempre di mcp_stdio.c, non e'
 * cambiato di una riga: il newline non fa parte della riga, il \r di
 * chiusura si tollera (i client Windows esistono), una riga oltre
 * RIGA_MAX e' rifiutata.
 */
#ifndef RIGA_STDIN_H
#define RIGA_STDIN_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define RIGA_MAX ((size_t)1 << 22)   /* 4 MiB: il filo non e' un romanzo */

/* 1 = riga letta, 0 = EOF pulito, -1 = riga oltre il tetto o memoria */
static int leggi_riga(char **buf, size_t *cap, size_t *len)
{
    *len = 0;
    for (;;) {
        if (*len + 2 > *cap) {
            if (*cap >= RIGA_MAX)
                return -1;
            *cap *= 2;
            char *nuovo = realloc(*buf, *cap);
            if (!nuovo)
                return -1;
            *buf = nuovo;
        }
        if (!fgets(*buf + *len, (int)(*cap - *len), stdin)) {
            if (*len == 0)
                return 0;               /* EOF: nessuna riga parziale  */
            break;                       /* ultima riga senza newline  */
        }
        size_t letti = strlen(*buf + *len);
        *len += letti;
        if (letti > 0 && (*buf)[*len - 1] == '\n') {
            (*len)--;                    /* il newline non e' JSON     */
            (*buf)[*len] = '\0';
            break;
        }
    }
    if (*len > 0 && (*buf)[*len - 1] == '\r')
        (*buf)[--(*len)] = '\0';         /* client Windows: tollerato  */
    return 1;
}

#endif /* RIGA_STDIN_H */
