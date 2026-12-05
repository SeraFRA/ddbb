/*
 * ui.h — il visualizzatore del database. Capitolo 19, [U1]..[U6].
 *
 * LA METAFORA: la lastra di vetro sul banco. Non tocca niente, non prende
 * il lucchetto [I11], non muove l'orologio [I8]: legge l'arena e la
 * disegna. Un'occhiata non cambia la stanza.
 *
 * DUE FEEDER, UN DISEGNO
 *   I numeri possono arrivare da DUE posti, e devono finire nello stesso
 *   disegno:
 *     (a) dal MOTORE in-process (passo 1: `ddbb_ui --db FILE`), quando
 *         nessuno possiede il db;
 *     (b) dal FILO [M19] (passo 2: `ddbb_ui --gateway PORTA`), quando il
 *         db ha gia' il suo padrone e noi siamo CLIENTI [L2].
 *   Per questo esiste `ui_stato_t`: si riempie da una parte o dall'altra, e
 *   `ui_html_stato` non sa ne' gli importa da dove viene. Due feeder, un
 *   renderer: se il disegno avesse due copie, la seconda invecchierebbe.
 *
 * IL CONTRATTO
 *  [U1] IL DISEGNO LEGGE LE METRICHE, NON LE INVENTA. Ogni cifra viene da
 *       motore_metriche() — la stessa struct che stampa motore_statistiche
 *       — piu' motore_audit() per il CONTEGGIO indipendente [I7]. Via filo,
 *       le stesse cifre arrivano dal verbo `metriche` [M19], che le prende
 *       dalla stessa funzione. Nessuna seconda derivazione.
 *  [U2] LA PAGINA DICHIARA IL PROPRIO PESO. Il tetto di byte e' del
 *       chiamante e il troncato si dichiara: 0 invece di una pagina
 *       mutilata in silenzio. Anche la tabella e' una FINESTRA: le chiavi
 *       si copiano in un'arena di lunghezza fissa, e una chiave che non
 *       ci sta si mostra tronca col segno, mai muta.
 *  [U3] NIENTE OROLOGIO DA MURO. Si mostra il TICK del chiamante [I8].
 *  [U4] LE SOGLIE SI SCRIVONO ACCANTO AI NUMERI: fattore di carico
 *       dichiarato, tetto dell'arena, coerenza [I7] verde o rossa.
 *  [U5] IL DATO VIVO PASSA DAL PADRONE [I11]. In modo `--gateway` il
 *       visualizzatore e' un CLIENTE della lavagna [L1][L2]: N clienti,
 *       un solo custode. Non apre il file, non prende il lucchetto. E sul
 *       filo la dimensione del valore NON si chiede (sarebbe scaricare il
 *       magazzino per disegnare una tabella): la colonna dice "ignoto",
 *       perche' "ignoto" e' un dato e "0 byte" sarebbe una bugia.
 *  [U6] LA CADENZA E' DEL CHIAMANTE. Con `--ogni N` la pagina si
 *       ricarica da sola ogni N secondi (`meta refresh`) e il file viene
 *       RISCRITTO dal processo che gira: nessun server HTTP, nessuna
 *       porta in ascolto, nessuna dipendenza in piu'. Lo schermo e' un
 *       file, la fonte e' il gateway, l'orologio e' di chi lancia.
 */

#ifndef UI_H
#define UI_H

#include <stddef.h>
#include <stdint.h>

#include "motore.h"

/* quante chiavi al massimo nella tabella */
#define UI_CHIAVI_MAX 64

/* quanti byte di nomi stanno nell'arena dello stato (tutte le voci insieme) */
#define UI_TESTI_MAX 4096

/* quanto lungo al massimo un singolo nome mostrato */
#define UI_CHIAVE_MAX 96

/* il valore che nessuno ti ha detto: sul filo la dimensione non si chiede */
#define UI_VALORE_IGNOTO 0xFFFFFFFFu

/* una voce della tabella, gia' risolta: il nome vive nell'arena dello
 * stato (`testi`), la dimensione del valore e' un numero o IGNOTO */
typedef struct {
    uint32_t off;          /* inizio del nome dentro ui_stato_t::testi   */
    uint32_t chiave_len;   /* quanti byte del nome sono veri             */
    uint32_t valore_byte;  /* byte del valore, o UI_VALORE_IGNOTO        */
    uint8_t  troncata;     /* il nome non ci stava tutto: si dichiara    */
    double   confidenza;
} ui_voce_t;

/* la testata: chi si sta guardando. Le stringhe non si copiano. */
typedef struct {
    const char *titolo;    /* il nome del db, o "arena di prova"          */
    const char *modo;      /* deterministico | addestrata | small         */
    const char *fonte;     /* da dove viene il dato (db, gateway, prova)  */
    size_t      voci_tabella;  /* quante chiavi viventi mostrare (0 = no) */
    size_t      ogni;          /* secondi di auto-ricarica: 0 = fermo     */
} ui_intestazione_t;

/* lo stato gia' raccolto: il renderer non sa da dove viene [U1] */
typedef struct {
    motore_metriche_t m;       /* i numeri, dalla fonte                   */
    size_t            contate; /* vive contate [I7]                       */
    int               coerente;/* contate == dichiarate                   */
    const char *titolo, *modo, *fonte;
    size_t      ogni;
    size_t      n_chiavi;
    ui_voce_t   chiavi[UI_CHIAVI_MAX];
    size_t      totali_chiavi; /* quante vive ci sono davvero             */
    size_t      testi_usati;   /* byte consumati dell'arena dei nomi      */
    char        testi[UI_TESTI_MAX];
} ui_stato_t;

/* (a) il feeder del motore: legge l'arena in-process */
void ui_stato_da_motore(const motore_t *m, const ui_intestazione_t *in,
                        ui_stato_t *out);

/* (b) il feeder del filo [M19]: `metriche` + `intervallo`. Ritorna 1 se i
 *     due testi sono JSON leggibili, 0 se no (e allora non si disegna:
 *     una pagina con zeri inventati e' peggio di nessuna pagina). */
int ui_stato_da_filo(const char *metriche, size_t metriche_len,
                     const char *chiavi, size_t chiavi_len,
                     const ui_intestazione_t *in, ui_stato_t *out);

/* il disegno: una pagina sola, autocontenuta, senza risorse remote.
 * Torna i byte scritti, o 0 se non ci stanno nella capienza [U2]. */
size_t ui_html_stato(const ui_stato_t *st, char *out, size_t cap);
size_t ui_json_stato(const ui_stato_t *st, char *out, size_t cap);

/* le due scorciatoie del passo 1: motore -> stato -> disegno */
size_t ui_html(const motore_t *m, const ui_intestazione_t *in,
               char *out, size_t cap);
size_t ui_json(const motore_t *m, const ui_intestazione_t *in,
               char *out, size_t cap);

#endif /* UI_H */
