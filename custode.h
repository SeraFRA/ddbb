/*
 * custode.h — IL PADRONE DEL DB [I11]: il confine del lock manager.
 *
 * Il monolite mcp_server.c teneva dentro tre mestieri; questo e' il primo
 * che esce, perche' e' il piu' piccolo e il piu' pericoloso: chi apre un db
 * si prende il file, e due padroni vivi sullo stesso file sono due `wal_t`
 * che si scrivono addosso — corruzione silenziosa, non un errore rumoroso.
 *
 * Attraversano questo confine solo le tre porte che il layer usa davvero:
 *  - percorso_canonico: UNA grafia per UN file (`./x.db`, `sub/../x.db` e
 *    `.//./x.db` sono lo stesso db). La usa mcp_apri per il registro dei
 *    padroni e `salva` per sapere se lo snapshot torna sullo stesso file;
 *  - custode_prendi / custode_lascia: il lucchetto dell'OS piu' il registro
 *    in-process nello stesso gesto — la proprieta' muore atomica o non
 *    muore.
 *
 * Il resto vive dentro custode.c e non e' contratto: il cartellino del pid
 * (diagnostica onesta, non verita': c'e' una finestra di microsecondi fra
 * lucchetto e penna, e i pid si riciclano) e il tetto del registro.
 */
#ifndef CUSTODE_H
#define CUSTODE_H

#include <stddef.h>

#include "mcp_server.h"

/* 0 = la forma canonica e' scritta in out, -1 = percorso impossibile o
 * troppo lungo. Su POSIX parte da realpath quando il file esiste (scioglie
 * anche i link simbolici); su Windows da GetFullPathNameA. */
int  percorso_canonico(const char *in, char *out, size_t cap);

/* prende il lucchetto e la voce nel registro: 0 = padrone, -1 = la porta
 * era chiusa (e la riga l'ha gia' detta ad alta voce su stderr). */
int  custode_prendi(mcp_t *s, const char *percorso_db);

/* restituisce il lucchetto e libera la voce: dopo, il db e' senza padrone
 * (e un altro processo puo' prenderlo). */
void custode_lascia(mcp_t *s);

/* [PA4][I11] trattiene il lucchetto OS di <percorso_db>.lock SENZA
 * prenderne la proprieta': serve a unpack, che crea un file nuovo e
 * deve escludere che qualcun altro lo possieda nel frattempo. 0 =
 * lucchetto in *hdl (da restituire con custode_rilascia), -1 =
 * posseduto (registro in-process o OS altrui) o impossibile — la riga
 * l'ha gia' detta ad alta voce su stderr. */
int  custode_trattieni(const char *percorso_db, void **hdl);
void custode_rilascia(const char *percorso_db, void *hdl);

#endif /* CUSTODE_H */
