/* c_fixture.c — generates the differential-gate corpus base with the REAL
 * C engine: a .ddbp archive packed by motore_pack, a second pack of the
 * same db (byte-identity check, preregistered H2), and a PDB2 snapshot
 * (wrong-magic case). Fixture content (fixed ticks, declared):
 *   tick 100: put alpha="uno"      ttl 0
 *             put al="due"        ttl 1000  (expires at tick 1100)
 *             put beta=<00 FF 41> ttl 0     (binary value)
 *   tick 500: put gamma="quattro" ttl 0
 *   pack at tick 500 -> 4 live records, canonical order al, alpha, beta, gamma
 */
#include <stdio.h>
#include "motore.h"

int main(int argc, char **argv)
{
    if (argc < 4) {
        fprintf(stderr, "usage: c_fixture <out1.ddbp> <out2.ddbp> <snapshot.pdb2>\n");
        return 2;
    }
    motore_t *m = motore_apri();
    if (!m) { fprintf(stderr, "motore_apri failed\n"); return 1; }
    char binval[3] = { 0x00, (char)0xFF, 0x41 };
    motore_avanza(m, 100);
    if (motore_put(m, "alpha", 5, "uno", 3, 0) != MOTORE_OK) return 1;
    if (motore_put(m, "al", 2, "due", 3, 1000) != MOTORE_OK) return 1;
    if (motore_put(m, "beta", 4, binval, 3, 0) != MOTORE_OK) return 1;
    motore_avanza(m, 500);
    if (motore_put(m, "gamma", 5, "quattro", 7, 0) != MOTORE_OK) return 1;
    motore_archivio_t out1, out2;
    int r1 = motore_pack(m, argv[1], &out1);
    int r2 = motore_pack(m, argv[2], &out2);
    int r3 = motore_salva(m, argv[3]);
    printf("pack1=%d pack2=%d salva=%d tick=%u voci=%zu byte=%zu\n",
           r1, r2, r3, out1.tick, out1.voci, out1.byte_payload);
    motore_chiudi(m);
    return (r1 == MOTORE_OK && r2 == MOTORE_OK && r3 == MOTORE_OK) ? 0 : 1;
}
