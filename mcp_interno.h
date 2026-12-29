/*
 * mcp_interno.h — lo stato privato del layer MCP, condiviso fra le sue unita'.
 *
 * NON e' il confine pubblico: quello resta mcp_server.h, e chi arriva da
 * fuori vede un handle opaco (mcp_t). Questo header esiste perche' il
 * monolite mcp_server.c (~4400 righe) si e' spezzato in unita' che hanno in
 * comune lo stesso stato; chi lo include e' DENTRO il layer (custode.c,
 * catalogo.c, ricerca.c) e nessuno fuori deve farlo.
 *
 * Regola del taglio: qui si SPOSTA la definizione, non si riscrive. I campi
 * arrivano dal monolite byte per byte, commenti compresi: un taglio
 * meccanico che cambia anche una virgola non e' piu' verificabile.
 */
#ifndef MCP_INTERNO_H
#define MCP_INTERNO_H

#include <stddef.h>
#include <stdint.h>

#include "json.h"
#include "motore.h"
#include "mcp_server.h"
#include "prefetch.h"
#include "wal.h"

/* [S] la memoria della ricerca: il TIPO e' completo dove vive la ricerca
 * (ricerca.h); qui serve solo il nome, perche' struct mcp ne tiene un
 * PUNTATORE — e chi non fa ricerca non deve vedere il lessico. */
typedef struct ricerca ricerca_t;

/* [S2] l'ultima cerca di UNA sessione: le chiavi che ha mostrato e la
 * query che le ha prodotte. I tre tetti stanno qui e non in ricerca.h
 * perche' la sessione li deve conoscere per intero. */
#define RICERCA_KEY_MAX        256  /* chiave copiata per il click [S2]  */
#define RICERCA_ULTIMA_MAX       8  /* chiavi dell'ultima cerca          */
#define RICERCA_QUERY_MAX      256

/* [L10] le note che UNA sessione ricorda di aver visto: la tabella delle
 * versioni viste e' fissa, e 512 e' il tetto dichiarato (vedi il
 * commento in struct mcp_sessione). */
#define MCP_VISTE_MAX         512

/* [M25] chi riceve la nota in chiaro. Un nome solo perche' uno solo e' stato
 * misurato: mistral-vibe con due blocchi peggiora, da 5 a 11 sbagliate su 15
 * (didattica/preregistrazione-acapo.md). Un altro nome entra dopo una misura. */
#define MCP_CHIARO_A          "claude-code"

/* [L10] una voce della tabella delle viste: l'impronta FNV-1a a 64 bit
 * della chiave e quella della versione vista. I significati degli zeri
 * (casella libera / vista assente) stanno in struct mcp_sessione. */
typedef struct {
    uint64_t chiave;
    uint64_t versione;
    uint64_t quando;      /* l'ultima vista: la piu' piccola se ne va */
} mcp_vista_t;

/* [L7] CIO' CHE E' DI UN CLIENTE E NON DELLA LAVAGNA. Il motore, il WAL, il
 * grafo e il lessico sono di tutti; il FILO DEL DISCORSO no: quali note ho
 * letto da quando e' cominciato il turno, che cosa mi ha mostrato l'ultima
 * cerca. Fino al 28-12 vivevano in struct mcp, uno per processo: col gateway
 * due clienti riempivano lo stesso turno, e le note di uno si legavano a
 * quelle dell'altro (visto dal vivo: due associazioni inventate). */
struct mcp_sessione {
    /* `turno` e' la finestra fra due `prefill`: le chiavi lette da allora,
     * al massimo PREFETCH_ASSOC_TURNO_MAX. Il turno lo delimita il
     * CHIAMANTE (un prefill = un turno nuovo), perche' il server non sa
     * quando un pensiero finisce e non lo deve indovinare. */
    char      turno[PREFETCH_ASSOC_TURNO_MAX][PREFETCH_ASSOC_CHIAVE];
    size_t    n_turno;
    /* [S2] la generazione del click: le chiavi dell'ULTIMA cerca */
    char      ultima[RICERCA_ULTIMA_MAX][RICERCA_KEY_MAX];
    size_t    n_ultima;
    char      ultima_query[RICERCA_QUERY_MAX];
    /* [L10] CHE COSA HA VISTO QUESTA SESSIONE, nota per nota: serve al
     * controllo ottimistico della concorrenza: una put o una del su una
     * nota cambiata da un ALTRO cliente dopo l'ultima vista qui viene
     * rifiutata, e la risposta porta il valore di adesso
     * (didattica/preregistrazione-ponte.md). `chiave` e' l'impronta
     * FNV-1a a 64 bit della chiave: 0 = casella libera (se l'impronta
     * di una chiave venisse 0, si usa 1). `versione` e' l'impronta del
     * valore visto: 0 = vista ASSENTE (se l'impronta di un valore
     * venisse 0, si usa 1). LIMITI DICHIARATI: sono impronte, non le
     * chiavi: una collisione FNV fa credere vista una nota che non si
     * e' vista; la tabella e' fissa, e quando e' piena la nota vista da
     * piu' tempo lascia il posto e torna senza protezione. */
    mcp_vista_t viste[MCP_VISTE_MAX];
    uint64_t  viste_conto;      /* il contatore dietro `quando`          */
    /* [M25] 1 = all'apertura si e' presentato come MCP_CHIARO_A: le note di
     * piu' righe gli arrivano anche in chiaro. Zero per chi non dice niente */
    int       in_chiaro;
};

struct mcp {
    motore_t *mo;
    uint64_t  richieste;
    uint64_t  byte_payload;
    /* [M25] dove il verbo in corso lascia la nota in chiaro; NULL fuori da
     * una tools/call, e per chi non la riceve */
    jbuf_t   *chiaro;
    /* [P13] IL GRAFO APPRESO DALL'USO: chi e' stato toccato con chi. Vive
     * in RAM, come il calore [I14], e si riapprende al riavvio — dichiarato
     * in prefetch.h. Il turno da cui impara e' della sessione, qui sotto. */
    prefetch_assoc_t *assoc;
    /* IL LESSICO E' DEL CHIAMANTE (18-12): il ponte dei tipi si deduce dalla
     * forma delle parole, la TRADUZIONE no. Il motore non ne ha una propria;
     * il server la legge — se e solo se qualcuno la dichiara — da
     * MOTORE_LESSICO, un file di coppie "tipo variante". Senza la variabile
     * il campo resta NULL e il pacco usa il ponte dedotto: e' il default del
     * prodotto, e il banco che vuole le traduzioni se le dichiara. */
    prefetch_lessico_t *lessico;
    /* [L7] la sessione che sta parlando ADESSO, mai NULL dopo mcp_apri.
     * Chi ha un cliente solo (stdio, i banchi) resta su `casa`. */
    struct mcp_sessione  casa;
    struct mcp_sessione *ses;

    /* il parcheggio del prefetcher (capitolo 12): vive dove vive
     * il motore, consuma lo staging derivato dal db [P3][P6] */
    prefetch_parcheggio_t *pf;
    char      staging[512];
    /* il write-ahead log (capitolo 13): la durabilita' fra due salva.
     * Vive accanto al db (<db>.wal), e si taglia quando lo snapshot
     * torna SULLO STESSO file [W5] */
    wal_t    *wal;
    char      percorso_db[512];
    /* il lucchetto del padrone [I11]: il manico dell'OS dietro
     * <db>.lock. NULL / -1 = db in memoria (o gia' restituito) */
#ifdef _WIN32
    void     *lucchetto;
#else
    int       lucchetto;
#endif
    /* [S7] il modo del db: MCP_MODO_*. Si legge UNA volta, alla nascita,
     * e non cambia piu' (tranne che per la porta del banco) */
    int       modo;
    /* [S] la memoria della ricerca: i contatori dei giudizi. Creata da
     * mcp_apri; NULL solo su memoria esaurita (e allora mcp_apri fallisce) */
    ricerca_t *ric;
};

#endif /* MCP_INTERNO_H */
