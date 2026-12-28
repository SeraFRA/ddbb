/* per-nome.c: le note scelte per il NOME, senza la decisione relativa [P12].
 *
 * E' il cammino di prefetch_hook.c (Vibe) e delle misure di wwrr: fino a 4
 * note sopra la soglia. Il verbo `prefill`, che serve Claude Code, passa anche
 * da [P12] e ne propone molte meno. Serve solo a osserva-ripartenze.py.
 *
 * Ingresso: la prima riga e' il messaggio, le altre sono le chiavi.
 * Uscita: le chiavi scelte, una per riga. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "prefetch.h"

enum { NOTE_MAX = 4096, RIGA_MAX = 8192 };

int main(void)
{
    static motore_risposta_t note[NOTE_MAX];
    static char messaggio[RIGA_MAX], riga[RIGA_MAX];
    prefetch_predizione_t p[PREFETCH_PREDIZIONI_MAX];
    size_t n = 0;
    if (!fgets(messaggio, sizeof messaggio, stdin))
        return 1;
    while (fgets(riga, sizeof riga, stdin)) {
        size_t k = strcspn(riga, "\r\n");
        uint8_t *chiave = malloc(k + 1);
        if (!chiave || n == NOTE_MAX)
            return 1;
        memcpy(chiave, riga, k);
        note[n].chiave = chiave;
        note[n].chiave_len = (uint32_t)k;
        note[n].valore_len = 1;
        note[n].confidenza = 1.0;
        n++;
    }
    size_t q = prefetch_predici_da_chiavi(note, n, messaggio,
                                          strcspn(messaggio, "\r\n"), p,
                                          PREFETCH_PREDIZIONI_MAX);
    for (size_t i = 0; i < q; i++)
        printf("%.*s\n", (int)p[i].chiave_len, p[i].chiave);
    for (size_t i = 0; i < n; i++)
        free((void *)note[i].chiave);
    return 0;
}
