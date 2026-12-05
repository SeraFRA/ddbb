/*
 * motore.h — il motore unico del progetto: dieci file, un sistema.
 *
 * Il contratto completo (invarianti [I1]..[I10], obituario dei port
 * esclusi, decisioni) vive nell'header di motore.c: questa e' solo
 * la_interfaccia, cioe' le promesse che il resto del mondo puo'
 * pretendere. Handle OPACO: chi chiama non vede l'arena, le voci, le
 * firme, l'anello o il recinto — e per questo il motore puo' cambiare
 * geometria interna (vedi la compattazione che ha reso l'arena
 * ordinata) senza che il chiamante se ne accorga.
 *
 * LA PROMESSA CENTRALE (in stile "risposta viva"):
 *   motore_get     -> il valore corrente o NULL (mai bugie)
 *   motore_presente-> 1 "probabilmente" (bloom) / 0 "certamente no"
 *   motore_chiedi  -> la chiave E il valore, con la confidenza dichiarata
 *   motore_intervallo-> tutte le chiavi vive in [da, a] in ordine,
 *                      il lavoro che nessun indice a hash sa fare
 *
 * L'OROLOGIO E' DEL CHIAMANTE [I8]: niente orologio da muro dentro il
 * motore, mai. avanza() muove il tempo (e le scadenze), apri_da() lo
 * fissa alla nascita del ricaricato. Semantica TTL inclusiva: la entry
 * nata a t con ttl T e' morta quando adesso >= t + T.
 */
#ifndef MOTORE_H
#define MOTORE_H

#include <stddef.h>
#include <stdint.h>

enum {
    MOTORE_OK          =  0,
    MOTORE_ERR_MEMORIA = -1,
    MOTORE_ERR_PIENO   = -2,   /* arena al tetto di sicurezza        */
    MOTORE_ERR_MANCA   = -3,   /* chiave assente alla delete         */
    MOTORE_ERR_IO      = -4,
    MOTORE_ERR_FORMATO = -5,
    MOTORE_ERR_TTL     = -6    /* ttl oltre la finestra dell'anello  */
};

/* i bytes puntati vivono nell'arena del motore: validi fino alla
 * prossima put/compattazione (le realloc della verita' girano) */
typedef struct {
    const uint8_t *chiave;
    uint32_t       chiave_len;
    const uint8_t *valore;
    uint32_t       valore_len;
    double         confidenza;   /* 1.0 esatta, altrimenti Jaccard   */
} motore_risposta_t;

typedef struct motore motore_t;

motore_t *motore_apri(void);
void      motore_chiudi(motore_t *m);

int             motore_put(motore_t *m, const char *chiave, size_t klen,
                          const char *valore, size_t vlen, uint32_t ttl);
const uint8_t  *motore_get(motore_t *m, const char *chiave, size_t klen,
                           uint32_t *valore_len);
int             motore_del(motore_t *m, const char *chiave, size_t klen);

/* il verdetto sulla morte di UNA chiave viva, senza leggerne il valore
 * (il prossimo verbo composito "tutto_di" dovra' dichiararla). Per una
 * chiave VIVA scrive in tick_morte il tick ASSOLUTO di morte, nato+ttl
 * secondo la semantica inclusiva [I8]. Una fonte di verita' sola [I1]:
 * il dato vive nell'entry dell'arena (nato e ttl), non si duplica —
 * l'anello tiene solo la prenotazione, che qui non si tocca. Con ttl 0
 * scrive 0 = "per sempre": il server parte a tick 1, quindi lo 0 non
 * e' un tick raggiungibile e non puo' fingere una morte vera. Chiave
 * assente o gia' scaduta: MOTORE_ERR_MANCA, e tick_morte resta
 * intatto. Come ogni lettura, paga un controllo solo sul guasto e,
 * come ogni lettore [I3], porta alle esequie una scaduta mai tumulata:
 * per il chiamante nulla cambia, era gia' morta per tutti gli altri. */
int motore_scadenza(motore_t *m, const char *chiave, size_t klen,
                    uint32_t *tick_morte);

/* il tempo del motore [I8]: avanza il tick ASSOLUTO (non un delta) e
 * fa scadere in batch (timing wheel: O(1) ammortizzato per scadenza) */
void     motore_avanza(motore_t *m, uint32_t adesso);
uint32_t motore_adesso(const motore_t *m);

/* 1 = probabilmente c'e' (bloom: mai falso negativo sulle vive);
 * 0 = certamente non c'e' dall'ultima ricomposizione [I9] */
int motore_presente(motore_t *m, const char *chiave, size_t klen);

/* compatta: butta la spazzatura, ORDINA l'arena per chiave (il merge
 * che impara la geometria), riallena ogni derivato */
int motore_compatta(motore_t *m);

/* snapshot compattato, formato del decimo file (PDB1): i due mondi
 * si leggono a vicenda [I10]. Tutto o nulla [I12]: si compone in
 * <nome>.tmp e si sostituisce con una mossa — chi legge vede o il
 * file vecchio intero o quello nuovo intero, mai meta' salva */
int       motore_salva(motore_t *m, const char *nome);
motore_t *motore_apri_da(const char *nome, uint32_t adesso,
                         size_t *scartate);

/* la domanda probabile: esatta -> 1 risposta a confidenza 1.0;
 * miss -> top-k semantico, ognuno col SUO valore [I6] */
size_t motore_chiedi(motore_t *m, const char *query, size_t qlen,
                     size_t k, motore_risposta_t risposte[],
                     size_t *n_candidati);

/* tutte le vive in [da, a]: parte ordinata in ordine di chiave, poi
 * le giovani in ordine di nascita; riempie risposte fino a k_max e
 * ritorna il numero TOTALE di corrispondenze (conta anche oltre il
 * cap). *passi_seek (se non NULL) riceve la spesa del recinto [I7] */
size_t motore_intervallo(motore_t *m, const char *da, size_t da_len,
                         const char *a, size_t a_len, size_t k_max,
                         motore_risposta_t risposte[], size_t *totali,
                         uint32_t *passi_seek);

/* l'invariante [I7] resa API: conta le vive camminando l'arena e le
 * confronta col contatore interno. Divergenza = contratto rotto.
 * Guarisce il motore prima (un contatore stantio sara' bugia): su
 * guasto irrisanabile torna (size_t)-1 su TUTTE le uscite. */
size_t motore_audit(motore_t *m, size_t *dichiarate);

/* [U1] LE METRICHE: l'arena che si guarda. UNA fonte sola per il testo
 * (motore_statistiche) e per il visualizzatore (ui.c): se i due potessero
 * divergere, il numero sullo schermo sarebbe una SECONDA derivazione, e in
 * questo repo le seconde derivazioni sono bug che aspettano. Tutti i campi
 * sono letture dell'arena viva; nessuna muove l'orologio [I8] e nessuna
 * prende il lucchetto [I11]. */
typedef struct {
    size_t   usato;             /* byte vivi nell'arena                  */
    size_t   capacita;          /* byte allocati adesso                  */
    size_t   capacita_max;      /* il tetto: oltre, MOTORE_ERR_PIENO     */
    size_t   spazzatura;        /* byte morti, non ancora compattati     */
    size_t   voci;              /* voci del derivato semantico           */
    size_t   vive;              /* il contatore interno delle vive [I7]  */
    size_t   entry;             /* slot che portano una voce             */
    size_t   tomb;              /* tombstone                             */
    size_t   slot;              /* slot totali                           */
    size_t   load_factor_x10;   /* il fattore DICHIARATO (x10: 7 = 70%)  */
    size_t   ordinato_fino;     /* [I7] il confine dell'ordine           */
    size_t   recinto;           /* [I7] i passi spesi dal recinto        */
    size_t   bloom_m;           /* bit del bloom [I9]                    */
    uint64_t sonde_risparmiate; /* [I9] i negativi evitati               */
    uint64_t scadute_batch;     /* [I8] quante morti in un colpo solo    */
    uint32_t tick;              /* l'orologio del CHIAMANTE [I8]         */
    int      guasto;            /* derivati stantii: l'arena e' integra  */
} motore_metriche_t;

/* riempie *out leggendo l'arena. Non alloca, non scrive, non butta
 * spazzatura: e' un'occhiata, e un'occhiata non cambia la stanza. */
void motore_metriche(const motore_t *m, motore_metriche_t *out);

void motore_statistiche(const motore_t *m, const char *etichetta);

#ifdef MOTORE_COLLAUDO
/* SOLO il banco (ci.yml lo accende nel collaudo ASan): inietta il
 * protocollo del danno — derivati stantii, arena integra — per provare
 * la guarigione senza aspettare un OOM vero. */
void motore_collaudo_guasto(motore_t *m);
/* gancio n.2: 1 = la PROSSIMA put cade con finto OOM, una volta sola.
 * Per provare la compensazione del layer MCP senza l'arena piena. */
extern int motore_collaudo_rifiuta_put;
#endif

#endif /* MOTORE_H */
