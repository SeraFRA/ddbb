/*
 * banchi.h — i salti dei banchi si DICHIARANO e si CONTANO.
 *
 * La regola del repo vale per i fallimenti ("stampare non e' bloccare":
 * un gate che stampa l'errore senza far fallire il processo non e' un
 * gate) e vale anche per i SALTI, che erano l'ultimo posto dove la
 * copertura poteva calare in silenzio: un gate che non gira su una
 * piattaforma lo diceva solo un commento o una stampa, e nessuno se ne
 * accorgeva se un giorno si fosse saltato anche dove non doveva.
 *
 * Qui il salto diventa un fatto contato, in tre gesti:
 *
 *   salto_dichiara("P10", "il custode e' un figlio fork (POSIX)");
 *       -> si chiama NELLO STESSO PUNTO in cui il gate non gira (dentro
 *          l'#else della piattaforma, accanto al codice che salta), non
 *          in fondo al main: un conto rifatto a mano in coda e' una
 *          seconda verita' che prima o poi divergera' da quella vera;
 *       -> stampa subito "     SALTO DICHIARATO [P10]: ...", cosi' chi
 *          legge il log vede il salto dove accade;
 *       -> incrementa il contatore, che e' l'unica fonte del riepilogo.
 *
 *   return salti_riepiloga();
 *       -> ULTIMA istruzione del main: stampa
 *              "SALTATI: nessuno"                  (nessun salto)
 *              "SALTATI: 1 (P10: ...)"             (col nome e il motivo)
 *          e restituisce l'EXIT del banco.
 *
 *   DDBB_GATES_STRICT=1 (ambiente)
 *       -> se c'e' anche un solo salto, il riepilogo scrive su stderr
 *          quale gate e perche', e l'EXIT del banco diventa != 0. La
 *          riga "SALTATI:" resta stampata lo stesso: prima il fatto,
 *          poi il verdetto. E' il passo della CI ("il banco nudo gira")
 *          a chiederlo: su Linux oggi non c'e' nessun salto, quindi il
 *          passo resta verde — e il giorno che uno si salta per sbaglio
 *          diventa rosso invece di perdere copertura in silenzio.
 *
 * Una fonte sola: il contatore vive qui, i banchi lo chiamano e basta.
 * static inline: nessun simbolo esterno e nessun link in piu', e il
 * banco che non ha salti da dichiarare non paga un -Wunused-function.
 */
#ifndef BANCHI_H
#define BANCHI_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* i salti dichiarati da un banco: oggi al massimo due (P10 e MISURA),
 * con margine; oltre il tetto il riepilogo lo dice invece di tacere */
#define BANCHI_SALTI_MAX 8

typedef struct {
    int n;                              /* i salti DICHIARATI           */
    const char *gate[BANCHI_SALTI_MAX];
    const char *motivo[BANCHI_SALTI_MAX];
} banchi_salti_t;

/* lo stato vive nella translation unit del banco (ogni banco e' un
 * eseguibile solo, quindi la copia interna e' LA copia) */
static inline banchi_salti_t *banchi_stato(void)
{
    static banchi_salti_t s;
    return &s;
}

/* lo strict e' dell'ambiente, non del codice: la CI lo accende per
 * chiedere "qui non si salta niente" senza ricompilare */
static inline int banchi_strict(void)
{
    const char *v = getenv("DDBB_GATES_STRICT");
    return v != NULL && strcmp(v, "1") == 0;
}

/* il salto si dichiara NEL PUNTO in cui il gate non gira */
static inline void salto_dichiara(const char *gate, const char *motivo)
{
    banchi_salti_t *s = banchi_stato();
    if (s->n < BANCHI_SALTI_MAX) {
        s->gate[s->n] = gate;
        s->motivo[s->n] = motivo;
    }
    s->n++;
    printf("     SALTO DICHIARATO [%s]: %s\n", gate, motivo);
}

/* la coda del banco: il conteggio, l'elenco, e il verdetto per l'EXIT */
static inline int salti_riepiloga(void)
{
    banchi_salti_t *s = banchi_stato();
    int i;

    if (s->n == 0) {
        printf("SALTATI: nessuno\n");
        return 0;
    }
    printf("SALTATI: %d (", s->n);
    for (i = 0; i < s->n && i < BANCHI_SALTI_MAX; i++)
        printf("%s%s: %s", i ? ", " : "", s->gate[i], s->motivo[i]);
    if (s->n > BANCHI_SALTI_MAX)
        printf(", e altri %d non registrati", s->n - BANCHI_SALTI_MAX);
    printf(")\n");

    if (!banchi_strict())
        return 0;

    fflush(stdout);
    for (i = 0; i < s->n && i < BANCHI_SALTI_MAX; i++)
        fprintf(stderr, "GATE SALTATO con DDBB_GATES_STRICT=1:"
                        " [%s] %s\n", s->gate[i], s->motivo[i]);
    fprintf(stderr, "DDBB_GATES_STRICT=1: %d gate saltati, il banco"
                    " esce != 0 (il salto si dichiara, ma non si"
                    " perdona)\n", s->n);
    return 1;
}

#endif /* BANCHI_H */
