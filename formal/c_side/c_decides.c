/* c_decides.c — C side of the differential gate: decide ACCETTA/RIFIUTA on
 * an archive via the real motore_unpack (the whole integrity chain [PA3]
 * plus the record walk of PASSO 1), printing the same line shape as the
 * Lean validator (formal/Main.lean):
 *
 *   ACCETTA vive=<n> scartate=<k> tick=<t>   (exit 0)
 *   RIFIUTA code=<n>                          (exit 1)
 *
 * The destination must be a fresh path (unpack refuses existing ones,
 * [PA4]); on success the produced PDB2 is removed again.
 */
#include <stdio.h>
#include <stdlib.h>
#include "motore.h"

int main(int argc, char **argv)
{
    if (argc < 4) {
        fprintf(stderr, "usage: c_decides <archive> <dest> <tick>\n");
        return 2;
    }
    uint32_t adesso = (uint32_t)strtoul(argv[3], NULL, 10);
    size_t scartate = 0;
    motore_archivio_t out;
    int r = motore_unpack(argv[1], argv[2], adesso, &scartate, &out);
    if (r == MOTORE_OK) {
        printf("ACCETTA vive=%zu scartate=%zu tick=%u\n",
               out.voci, scartate, out.tick);
        remove(argv[2]);
        return 0;
    }
    printf("RIFIUTA code=%d\n", r);
    return 1;
}
