/*
 * ui.h — il visualizzatore del database. PASSO 1: il rapporto STATICO.
 *
 * LA METAFORA: la lastra di vetro sul banco. Non tocca niente, non prende
 * il lucchetto [I11], non muove l'orologio [I8]: legge l'arena e la
 * disegna. Un'occhiata non cambia la stanza.
 *
 * PERCHE' STATICO, E PERCHE' IL BROWSER E' IL SOLO CLIENTE
 *   Il repo promette zero dipendenze oltre libc/libm, e questa pagina non
 *   ne aggiunge: HTML, CSS e (nel passo 2) un po' di JS nudo, generati in
 *   C. La dipendenza e' il BROWSER, che e' del desktop dell'utente, non
 *   del build — lo stesso stato che ha il terminale. Nessuna risorsa
 *   remota: il file si apre OFFLINE, e il gate [U1] lo pretende.
 *
 * IL CONTRATTO
 *  [U1] IL DISEGNO LEGGE LE METRICHE, NON LE INVENTA. Ogni cifra viene da
 *       motore_metriche() — la stessa struct che stampa motore_statistiche
 *       — piu' motore_audit() per il CONTEGGIO indipendente [I7]. Nessuna
 *       seconda derivazione: la pagina non calcola numeri, li mostra (le
 *       percentuali sono il rapporto fra due campi, dichiarato).
 *  [U2] LA PAGINA DICHIARA IL PROPRIO PESO. Il tetto di byte e' del
 *       chiamante e il troncato si dichiara: se le voci non ci stanno
 *       tutte nella tabella, la pagina lo scrive invece di fingere di
 *       averle mostrate.
 *  [U3] NIENTE OROLOGIO DA MURO. Si mostra il TICK del chiamante [I8]:
 *       una data di sistema dentro la pagina sarebbe l'orologio che
 *       decide, e qui decide solo chi chiama.
 *  [U4] LE SOGLIE SI SCRIVONO ACCANTO AI NUMERI. Il fattore di carico
 *       dichiarato, il tetto dell'arena, la coerenza [I7] verde o rossa:
 *       un numero senza la sua soglia e' una decorazione, non una misura.
 */

#ifndef UI_H
#define UI_H

#include <stddef.h>

#include "motore.h"

/* la testata: chi si sta guardando. Le stringhe non si copiano. */
typedef struct {
    const char *titolo;    /* il nome del db, o "arena di prova"          */
    const char *modo;      /* deterministico | addestrata | small         */
    const char *fonte;     /* da dove viene il dato (db, snapshot, prova) */
    size_t      voci_tabella;  /* quante chiavi viventi mostrare (0 = no) */
} ui_intestazione_t;

/* il rapporto in HTML: una pagina sola, autocontenuta, senza risorse
 * remote. Torna i byte scritti, o 0 se non ci stanno nella capienza
 * (il chiamante non indovina: passa un buffer piu' grande). */
size_t ui_html(const motore_t *m, const ui_intestazione_t *in,
               char *out, size_t cap);

/* lo stesso contenuto in JSON, per il passo 2 (un endpoint da
 * interrogare) e per il golden test: UNA derivazione, due facce. */
size_t ui_json(const motore_t *m, const ui_intestazione_t *in,
               char *out, size_t cap);

#endif /* UI_H */
