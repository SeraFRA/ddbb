/*
 * catalogo.h — IL CATALOGO DEI TOOL [M8]: il contratto che il modello legge.
 *
 * Nato dal taglio del monolite mcp_server.c. La tabella `CATALOGO[]` — i
 * venti verbi, le loro descrizioni e gli schemi JSON inline — vive in
 * catalogo.c; le implementazioni restano dove vive il filo (mcp_server.c).
 * Questo header e' la giuntura e dichiara le tre cose che attraversano il
 * confine: il TIPO della voce, il catalogo come dato (col suo conto) e le
 * venti funzioni che il catalogo nomina.
 *
 * Perche' il catalogo e' una unita' a se': e' l'unica cosa che il modello
 * legge davvero, e nel monolite erano ~350 righe di letterali JSON in mezzo
 * alla logica. La regola del repo non cambia: il commento racconta la storia,
 * il CATALOGO[] e' il contratto — e quando i due divergono vince il
 * contratto, perche' e' l'unica cosa che il modello vede.
 */
#ifndef CATALOGO_H
#define CATALOGO_H

#include <stddef.h>

#include "json.h"
#include "mcp_server.h"

/* la forma comune dei verbi: (server, argomenti, buffer della risposta).
 * 0 = risposta scritta, 1 = errore gia' scritto nel buffer. */
typedef int (*tool_fn)(mcp_t *, const jval_t *, jbuf_t *);

typedef struct {
    const char *nome;
    const char *descrizione;
    const char *schema;
    tool_fn     gira;
} tool_t;

/* LE IMPLEMENTAZIONI CHE IL CATALOGO NOMINA: vivono in mcp_server.c,
 * dove vive il filo; qui solo la dichiarazione, perche' il catalogo
 * le nomina. Tutte hanno la stessa forma: (server, argomenti,
 * buffer), 0 = risposta scritta, 1 = errore gia' scritto. */
int tool_put(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_get(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_sbircia(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_tutto_di(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_chiedi(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_intervallo(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_presente(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_del(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_avanza(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_audit(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_salva(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_prefetch_stat(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_metriche(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_come_vive(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_prefill(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_cerca(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_giudica(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_dimentica(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_apri(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_ricorda(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_pack(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_unpack(mcp_t *s, const jval_t *arg, jbuf_t *out);
int tool_cerca_testo(mcp_t *s, const jval_t *arg, jbuf_t *out);

/* il catalogo e il suo conto. N_TOOL e' una variabile e non una macro
 * perche' `sizeof` su un array dichiarato `extern` (tipo incompleto) non e'
 * un'espressione compilabile: il conto si fa dove la tabella si vede
 * intera, cioe' in catalogo.c, e qui si annuncia. */
extern const tool_t CATALOGO[];
extern const size_t N_TOOL;

#endif /* CATALOGO_H */
