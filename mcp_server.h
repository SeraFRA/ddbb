/*
 * mcp_server.h — il layer MCP: il motore come strumento (capitolo 11).
 *
 * L'interfaccia pubblica e' volutamente piccola: un server (handle
 * opaco, come il motore), un modo di aprirlo (vuoto o da file PDB1 o PDB2),
 * e UNA funzione che del filo e' l'unica fonte di verita':
 *
 *   mcp_gestisci(richiesta) -> risposta
 *
 * Il guscio stdio (mcp_stdio.c) e' un adattatore sottile; il banco di
 * prova (demo_mcp.c) chiama il nucleo in process: i gate non parlano
 * con pipe. La risposta e' JSON-RPC 2.0 senza newline; *risposta e'
 * NULL quando la richiesta era una notifica (nessuna risposta e' la
 * risposta giusta). Il buffer va liberato con free().
 */
#ifndef MCP_SERVER_H
#define MCP_SERVER_H

#include <stddef.h>
#include <stdint.h>

typedef struct mcp mcp_t;

/* percorso_db NULL = server vuoto; altrimenti formato PDB2 (o PDB1: si legge ancora) [I10][I13].
 * adesso fissa l'orologio alla nascita [I8]. */
mcp_t *mcp_apri(const char *percorso_db, uint32_t adesso, size_t *scartate);
void   mcp_chiudi(mcp_t *s);

/* una richiesta JSON (NUL-terminata, len = byte utili) -> una
 * risposta JSON (malloc, NUL-terminata) o NULL se notifica.
 * ritorna 0, o -1 su memoria esaurita (nessuna risposta). */
int mcp_gestisci(mcp_t *s, const char *richiesta, size_t len,
                 char **risposta, size_t *risposta_len);

/* [L7] LA SESSIONE: cio' che e' di un cliente e non del db (le note lette in
 * questo turno [P13], l'ultima cerca [S2]). Chi serve UN cliente non se ne
 * accorge: il server nasce con la sua. Chi ne serve N (il gateway) ne apre
 * una a testa e chiama mcp_sessione_usa prima di ogni mcp_gestisci; NULL =
 * quella di casa. Il server non possiede le sessioni altrui: chi le apre le
 * chiude, e prima di chiuderla non deve essere quella in uso. */
typedef struct mcp_sessione mcp_sessione_t;
mcp_sessione_t *mcp_sessione_apri(void);
void            mcp_sessione_chiudi(mcp_sessione_t *ses);
void            mcp_sessione_usa(mcp_t *s, mcp_sessione_t *ses);

/* i contatori della MISURA: quante richieste viste, quanti byte di
 * payload spediti all'agente (cioe' i token che l'LLM paga). */
void mcp_contatori(const mcp_t *s, uint64_t *richieste,
                   uint64_t *byte_payload);

/* [S7] IL MODO DEL DB: la scelta dell'utente, una sola per processo.
 *   DETERMINISTICO  quindici verbi, cerca esatta, NULLA si impara mai
 *                   (un _ricerca/log dentro il db resta inerte);
 *   ADDESTRATA      quindici verbi, cerca addestrata di default, giudica
 *                   e dimentica serviti;
 *   SMALL           tre verbi (cerca, apri, ricorda), nessun giudizio.
 * La verita' e' la variabile d'ambiente MOTORE_MCP_MODO letta da
 * mcp_apri — il modo e' una proprieta' del CLIENTE (quale modello sta
 * dall'altra parte della pipe), non del binario. Queste due porte
 * esistono per il banco di prova (provare i tre modi nella stessa run)
 * e per chi incorpora il nucleo senza ambiente. Un numero che non e' un
 * modo non si indovina: mcp_modo_imposta ritorna -1 e non tocca niente. */
#define MCP_MODO_DETERMINISTICO 0
#define MCP_MODO_ADDESTRATA     1
#define MCP_MODO_SMALL          2

/* la VISTA sul motore che il layer possiede: serve a chi deve GUARDARE il
 * db senza passare dal filo (il visualizzatore, [U1]). Read-only per
 * contratto: chi la riceve legge e non scrive — il padrone resta uno
 * [I11] e la porta resta il layer [M9]. NULL su handle nullo. */
struct motore;   /* senza includere motore.h: la testa resta leggera */
struct motore *mcp_motore(const mcp_t *s);

int  mcp_modo(const mcp_t *s);
int  mcp_modo_imposta(mcp_t *s, int modo);

/* [M17] la VISTA del profilo small sul modo: 1 = small, 0 = gli altri
 * due. Restano perche' il banco del capitolo 16 le usa, e perche' il
 * profilo small e' un sottoinsieme del modo, non un modo a parte. */
int  mcp_profilo(const mcp_t *s);
void mcp_profilo_imposta(mcp_t *s, int small);

#endif /* MCP_SERVER_H */
