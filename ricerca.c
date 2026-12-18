/*
 * ricerca.c — LA RICERCA: la forma delle parole, il lessico, la classifica.
 *
 * Nata dal taglio del monolite mcp_server.c: il codice qui sotto e' quello
 * di prima, spostato senza riscritture.
 *
 * LA MECCANICA, in tre righe:
 *  1. `normalizza` riduce query e chiavi alla stessa forma (casefold ASCII,
 *     un separatore per ogni sequenza): una funzione sola, perche' due
 *     normalizzazioni sono due memorie che divergono;
 *  2. `confidenza_cerca` da' un punteggio alla FORMA — nome esatto, inizio,
 *     dentro, refuso — con una scala di specificita' numerata: non e'
 *     semantica, e il limite e' dichiarato nella description [M8];
 *  3. il lessico adattivo ([S]) sposta il punteggio di un fattore agganciato
 *     (0.60..1.40) secondo i giudizi ricevuti, per namespace: si impara dove
 *     si e' giudicato, e senza dati il fattore e' 1.0 esatto.
 *
 * L'ORDINE E' UN CONTRATTO: confidenza decrescente, poi la chiave piu'
 * corta, poi i byte. Nessun hash, nessun orologio: due run dallo stesso db
 * danno la stessa classifica, e il gate lo verifica per uguaglianza.
 *
 * CIO' CHE NON E' QUI, di proposito: come la risposta si scrive sul filo
 * (troncamento sotto budget [M12][M13], JSON) resta in mcp_server.c — la
 * ricerca decide CHI entra, il layer decide come si dice.
 */
#include <stdio.h>
#include <string.h>

#include "ricerca.h"

/* [M16] la normalizzazione: UNA funzione per query e chiavi.
 * casefold ASCII, alfanumerici tenuti, tutto il resto e' UN separatore
 * solo (le sequenze collassano, niente separatori orfani in testa o in
 * coda). Torna la lunghezza; out e' NUL-terminata. Un byte >= 0x80 e'
 * un separatore: la ricerca e' ASCII, e il limite e' dichiarato. */
size_t normalizza(const char *in, size_t len, char *out, size_t cap)
{
    size_t n = 0;
    if (!out || cap == 0)
        return 0;
    int separatore = 1;              /* "in testa" = nessun separatore */
    for (size_t i = 0; i < len && n + 1 < cap; i++) {
        unsigned char c = (unsigned char)in[i];
        if (c >= 'A' && c <= 'Z')
            c = (unsigned char)(c - 'A' + 'a');
        if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
            out[n++] = (char)c;
            separatore = 0;
        } else if (!separatore) {
            out[n++] = ' ';
            separatore = 1;
        }
    }
    while (n > 0 && out[n - 1] == ' ')
        n--;
    out[n] = '\0';
    return n;
}

/* [M16] distanza di edit <= 1, senza tabella: |len| diversi di piu' di
 * uno = no; un salto, una sostituzione, una cancellazione = si'. */
static int dist_uno(const char *a, size_t al, const char *b, size_t bl)
{
    if (al > bl) {
        const char *ta = a;
        size_t tl = al;
        a = b;
        al = bl;
        b = ta;
        bl = tl;
    }
    if (bl - al > 1)
        return 0;
    size_t i = 0, j = 0;
    int saltato = 0;
    while (i < al && j < bl) {
        if (a[i] == b[j]) {
            i++;
            j++;
            continue;
        }
        if (saltato)
            return 0;
        saltato = 1;
        if (al == bl) {
            i++;                     /* sostituzione: consuma entrambi */
            j++;
        } else {
            j++;                     /* b ha un byte in piu' */
        }
    }
    return 1;
}

static int dentro(const char *s, size_t sl, const char *tok, size_t tl)
{
    if (tl == 0 || tl > sl)
        return 0;
    for (size_t i = 0; i + tl <= sl; i++)
        if (memcmp(s + i, tok, tl) == 0)
            return 1;
    return 0;
}

/* il refuso [M16]: distanza 1 sul segmento INTERO o sulla sua TESTA
 * della lunghezza del token — mai su ogni finestra: tre caratteri
 * distano uno da mezzo vocabolario, e la permissivita' diventerebbe
 * rumore (misurato: "aws" pescava "ass" dentro "password", e si
 * portava dietro mezza arena a confidenza 0.62) */
static int refuso_in(const char *s, size_t sl, const char *tok, size_t tl)
{
    if (dist_uno(tok, tl, s, sl))
        return 1;
    if (sl > tl && dist_uno(tok, tl, s, tl))
        return 1;                    /* la testa del segmento */
    return 0;
}

/* [M16] il punteggio di UN token contro una chiave normalizzata: si
 * prende il match MIGLIORE (i match non si sommano), e l'ULTIMO
 * segmento — il NOME — pesa di piu' di tutti gli altri. */
static double punteggio_token(const char *tok, size_t tl,
                              const char *norm, size_t nl)
{
    size_t nome = 0;                 /* l'offset dell'ultimo segmento */
    for (size_t i = nl; i > 0; i--)
        if (norm[i - 1] == ' ') {
            nome = i;
            break;
        }
    double migliore = 0.0;
    size_t inizio = 0;
    for (size_t conta = 0; ; conta++) {
        size_t fine = inizio;
        while (fine < nl && norm[fine] != ' ')
            fine++;
        size_t sl = fine - inizio;
        int ultimo = (inizio == nome);
        if (sl > 0) {
            double p = 0.0;
            if (sl == tl && memcmp(norm + inizio, tok, tl) == 0)
                p = ultimo ? CERCA_P_NOME_ESATTO : CERCA_P_ESATTO;
            else if (sl > tl && memcmp(norm + inizio, tok, tl) == 0)
                p = ultimo ? CERCA_P_NOME_INIZIO : CERCA_P_INIZIO;
            else if (dentro(norm + inizio, sl, tok, tl))
                p = ultimo ? CERCA_P_NOME_DENTRO : CERCA_P_DENTRO;
            else if (tl >= CERCA_TOK_MIN_REFUSO &&
                     refuso_in(norm + inizio, sl, tok, tl))
                p = ultimo ? CERCA_P_NOME_REFUSO : CERCA_P_REFUSO;
            if (p > migliore)
                migliore = p;
        }
        if (fine >= nl)
            break;
        inizio = fine + 1;
        if (conta + 1 >= CERCA_SEG_MAX && inizio < nome)
            inizio = nome;           /* il tetto: si salta al NOME, che
                                          e' il segmento che conta */
    }
    return migliore;
}

/* [M16] la confidenza dichiarata: media dei migliori x (0.55 + 0.45 x
 * copertura), agganciata a CERCA_CONF_MAX — il "forse" non arriva mai
 * al "si'" dell'esatto */
static double confidenza_cerca(const char *norm, size_t nl,
                               const char *const tok[], const size_t tl[],
                               size_t nt)
{
    double somma = 0.0;
    size_t trovati = 0;
    for (size_t i = 0; i < nt; i++) {
        double p = punteggio_token(tok[i], tl[i], norm, nl);
        somma += p;
        if (p > 0.0)
            trovati++;
    }
    if (nt == 0)
        return 0.0;
    double base = somma / (double)nt;
    double cop = (double)trovati / (double)nt;
    double conf = base * (0.55 + 0.45 * cop);
    if (conf > CERCA_CONF_MAX)
        conf = CERCA_CONF_MAX;
    return conf;
}

/* [S2] il namespace di una chiave: il PRIMO segmento normalizzato */
static void ricerca_ns_di(const char *norm, size_t nl, char *out, size_t cap)
{
    size_t n = 0;
    while (n < nl && norm[n] != ' ' && n + 1 < cap) {
        out[n] = norm[n];
        n++;
    }
    out[n] = '\0';
}

/* [S3] il NOME di una chiave: l'ULTIMO segmento normalizzato. E' la
 * colonna che rende il fattore capace di RIORDINARE (senza, ogni chiave
 * dello stesso namespace prenderebbe lo stesso fattore) */
static void ricerca_nome_di(const char *norm, size_t nl, char *out, size_t cap)
{
    size_t inizio = 0;
    for (size_t i = 0; i < nl; i++)
        if (norm[i] == ' ')
            inizio = i + 1;
    size_t n = 0;
    while (inizio + n < nl && n + 1 < cap) {
        out[n] = norm[inizio + n];
        n++;
    }
    out[n] = '\0';
}

/* [S2] la query in token: la STESSA normalizzazione delle chiavi */
size_t ricerca_tokenizza(const char *q, size_t ql,
                                char tok[][RICERCA_TOKEN_MAX],
                                size_t tl[], size_t max)
{
    char norm[RICERCA_QUERY_MAX];
    size_t n = normalizza(q, ql, norm, sizeof norm);
    size_t nt = 0, i = 0;
    while (i < n && nt < max) {
        while (i < n && norm[i] == ' ')
            i++;
        size_t a = i;
        while (i < n && norm[i] != ' ')
            i++;
        size_t l = i - a;
        if (l < CERCA_TOKEN_MIN_LEN || l >= RICERCA_TOKEN_MAX)
            continue;
        memcpy(tok[nt], norm + a, l);
        tok[nt][l] = '\0';
        tl[nt] = l;
        nt++;
    }
    return nt;
}

/* [S3] la voce del log: se manca e crea, entra; col tetto pieno esce la
 * voce con MENO giudizi (a parita' la prima: deterministico) */
static ricerca_voce_t *ricerca_voce(ricerca_t *r, const char *ns,
                                    const char *tok, const char *nome,
                                    int crea)
{
    for (size_t i = 0; i < r->n; i++)
        if (strcmp(r->voce[i].ns, ns) == 0 &&
            strcmp(r->voce[i].token, tok) == 0 &&
            strcmp(r->voce[i].nome, nome) == 0)
            return &r->voce[i];
    if (!crea)
        return NULL;
    size_t posto = r->n;
    if (posto >= RICERCA_LOG_MAX) {
        posto = 0;
        for (size_t i = 1; i < r->n; i++) {
            uint32_t a = r->voce[i].utili + r->voce[i].inutili;
            uint32_t b = r->voce[posto].utili + r->voce[posto].inutili;
            if (a < b)
                posto = i;
        }
    }
    ricerca_voce_t *v = &r->voce[posto];
    memset(v, 0, sizeof *v);
    snprintf(v->ns, RICERCA_NS_MAX, "%.*s", RICERCA_NS_MAX - 1, ns);
    snprintf(v->token, RICERCA_TOKEN_MAX, "%.*s", RICERCA_TOKEN_MAX - 1, tok);
    snprintf(v->nome, RICERCA_TOKEN_MAX, "%.*s", RICERCA_TOKEN_MAX - 1, nome);
    if (posto == r->n)
        r->n++;
    return v;
}

/* [S2] l'unica porta che scrive nel log: i token della query attribuiti
 * al namespace della CHIAVE. Il namespace e' la difesa contro
 * l'avvelenamento incrociato: si impara dove si e' giudicato */
void ricerca_conta(ricerca_t *r, const char *chiave, size_t kl,
                          char tok[][RICERCA_TOKEN_MAX],
                          const size_t tl[], size_t nt, int utile)
{
    (void)tl;
    if (!r || nt == 0)
        return;
    char knorm[CERCA_CHIAVE_MAX];
    size_t nl = normalizza(chiave, kl, knorm, sizeof knorm);
    char ns[RICERCA_NS_MAX];
    ricerca_ns_di(knorm, nl, ns, sizeof ns);
    char nome[RICERCA_TOKEN_MAX];
    ricerca_nome_di(knorm, nl, nome, sizeof nome);
    if (!ns[0] || !nome[0])
        return;
    for (size_t i = 0; i < nt; i++) {
        ricerca_voce_t *v = ricerca_voce(r, ns, tok[i], nome, 1);
        if (!v)
            return;
        if (utile) {
            if (v->utili < 0xFFFFFFFFu)
                v->utili++;
        } else if (v->inutili < 0xFFFFFFFFu) {
            v->inutili++;
        }
    }
}

/* [S3] il peso di un token nel namespace: 1.0 ESATTO senza dati, ed e'
 * questa esattezza che rende addestrata == esatta a freddo [S2] */
static double ricerca_peso(const ricerca_t *r, const char *ns,
                           const char *tok, const char *nome)
{
    for (size_t i = 0; i < r->n; i++) {
        if (strcmp(r->voce[i].ns, ns) != 0 ||
            strcmp(r->voce[i].token, tok) != 0 ||
            strcmp(r->voce[i].nome, nome) != 0)
            continue;
        double u = (double)r->voce[i].utili;
        double n = (double)r->voce[i].inutili;
        if (u + n <= 0.0)
            return 1.0;
        double p = 1.0 + 0.5 * (u - n) / (u + n + RICERCA_PRIOR);
        if (p < RICERCA_PESO_MIN)
            p = RICERCA_PESO_MIN;
        if (p > RICERCA_PESO_MAX)
            p = RICERCA_PESO_MAX;
        return p;
    }
    return 1.0;
}

/* [S3] il fattore della chiave: la MEDIA dei pesi dei token della query,
 * agganciata. Senza voci nel log torna 1.0 esatto. */
static double ricerca_fattore(const ricerca_t *r, const char *knorm,
                              size_t nl, const char *const tok[],
                              size_t nt)
{
    if (!r || r->n == 0 || nt == 0)
        return 1.0;
    char ns[RICERCA_NS_MAX];
    ricerca_ns_di(knorm, nl, ns, sizeof ns);
    char nome[RICERCA_TOKEN_MAX];
    ricerca_nome_di(knorm, nl, nome, sizeof nome);
    if (!nome[0])
        return 1.0;
    double somma = 0.0;
    for (size_t i = 0; i < nt; i++)
        somma += ricerca_peso(r, ns, tok[i], nome);
    double f = somma / (double)nt;
    if (f < RICERCA_FATTORE_MIN)
        f = RICERCA_FATTORE_MIN;
    if (f > RICERCA_FATTORE_MAX)
        f = RICERCA_FATTORE_MAX;
    return f;
}

/* [S4] l'indice: FNV-1a dei contatori, otto cifre esadecimali */
unsigned long ricerca_indice(const ricerca_t *r)
{
    uint64_t h = 1469598103934665603ull;
    if (!r)
        return 0;
    for (size_t i = 0; i < r->n; i++) {
        const unsigned char *p = (const unsigned char *)r->voce[i].ns;
        while (*p)
            h = (h ^ (unsigned char)*p++) * 1099511628211ull;
        p = (const unsigned char *)r->voce[i].token;
        while (*p)
            h = (h ^ (unsigned char)*p++) * 1099511628211ull;
        p = (const unsigned char *)r->voce[i].nome;
        while (*p)
            h = (h ^ (unsigned char)*p++) * 1099511628211ull;
        uint32_t u = r->voce[i].utili, n = r->voce[i].inutili;
        for (int k = 0; k < 4; k++) {
            h = (h ^ ((u >> (8 * k)) & 0xFFu)) * 1099511628211ull;
            h = (h ^ ((n >> (8 * k)) & 0xFFu)) * 1099511628211ull;
        }
    }
    return (unsigned long)(h & 0xFFFFFFFFull);
}

/* [S3] la tabella su testo: una voce per riga, campi separati da TAB */
size_t ricerca_serializza(const ricerca_t *r, char *out, size_t cap)
{
    size_t n = 0;
    if (!r || cap == 0)
        return 0;
    for (size_t i = 0; i < r->n && n + 1 < cap; i++) {
        int k = snprintf(out + n, cap - n, "%s\t%s\t%s\t%u\t%u\n",
                         r->voce[i].ns, r->voce[i].token,
                         r->voce[i].nome,
                         (unsigned)r->voce[i].utili,
                         (unsigned)r->voce[i].inutili);
        if (k <= 0)
            break;
        n += (size_t)k;
    }
    if (n >= cap)
        n = cap - 1;
    out[n] = '\0';
    return n;
}

/* [S3] il ritorno dal disco: parse severo per riga, la riga storta si
 * scarta (fail-open: un log rotto non ferma il server) */
void ricerca_parsa(ricerca_t *r, const char *buf, size_t len)
{
    size_t i = 0;
    while (i < len && r->n < RICERCA_LOG_MAX) {
        size_t a = i;
        while (i < len && buf[i] != '\n')
            i++;
        size_t riga = i - a;
        if (i < len)
            i++;
        char tmp[RICERCA_NS_MAX + RICERCA_TOKEN_MAX + 48];
        if (riga == 0 || riga >= sizeof tmp)
            continue;
        memcpy(tmp, buf + a, riga);
        tmp[riga] = '\0';
        char *p1 = strchr(tmp, '\t');
        char *p2 = p1 ? strchr(p1 + 1, '\t') : NULL;
        char *p3 = p2 ? strchr(p2 + 1, '\t') : NULL;
        char *p4 = p3 ? strchr(p3 + 1, '\t') : NULL;
        if (!p1 || !p2 || !p3 || !p4)
            continue;
        unsigned u = 0, n = 0;
        if (sscanf(p3 + 1, "%u", &u) != 1 || sscanf(p4 + 1, "%u", &n) != 1)
            continue;
        *p1 = '\0';
        *p2 = '\0';
        *p3 = '\0';
        if (!tmp[0] || !p1[1] || !p2[1])
            continue;
        ricerca_voce_t *v = &r->voce[r->n];
        memset(v, 0, sizeof *v);
        snprintf(v->ns, RICERCA_NS_MAX, "%.*s", RICERCA_NS_MAX - 1, tmp);
        snprintf(v->token, RICERCA_TOKEN_MAX, "%.*s",
                 RICERCA_TOKEN_MAX - 1, p1 + 1);
        snprintf(v->nome, RICERCA_TOKEN_MAX, "%.*s",
                 RICERCA_TOKEN_MAX - 1, p2 + 1);
        v->utili = u;
        v->inutili = n;
        r->n++;
    }
}

/* [S2] il click implicito: la chiave aperta era nella generazione
 * corrente (le chiavi dell'ULTIMA cerca)? Allora la query di quella
 * cerca ha portato a un colpo, e conta UNA volta: la generazione si
 * consuma, come la speculazione [P7]. */
void ricerca_click(mcp_t *s, const char *chiave, size_t kl)
{
    /* [S7] il click e' un giudizio travestito: dove l'apprendimento e'
     * spento (deterministico, small) non si scrive UNA sola voce — un db
     * che imparasse dai get sarebbe deterministico a parole */
    if (mcp_modo(s) != MCP_MODO_ADDESTRATA)
        return;
    if (!s->ric || s->ric->n_ultima == 0)
        return;
    for (size_t i = 0; i < s->ric->n_ultima; i++) {
        if (strlen(s->ric->ultima[i]) != kl ||
            memcmp(s->ric->ultima[i], chiave, kl) != 0)
            continue;
        char tok[CERCA_TOKENS_MAX][RICERCA_TOKEN_MAX];
        size_t tl[CERCA_TOKENS_MAX];
        size_t nt = ricerca_tokenizza(s->ric->ultima_query,
                                      strlen(s->ric->ultima_query),
                                      tok, tl, CERCA_TOKENS_MAX);
        if (nt)
            ricerca_conta(s->ric, chiave, kl, tok, tl, nt, 1);
        s->ric->n_ultima = 0;       /* una generazione, un click */
        return;
    }
}

/* [M16] l'ordine deterministico: confidenza decrescente, poi la chiave
 * piu' corta, poi i byte. Nessun hash, nessun orologio: due run dallo
 * stesso db danno la stessa classifica. */
static int voce_meglio(const cerca_voce_t *a, const cerca_voce_t *b)
{
    if (a->confidenza > b->confidenza)
        return 1;
    if (a->confidenza < b->confidenza)
        return 0;
    if (a->chiave_len != b->chiave_len)
        return a->chiave_len < b->chiave_len;
    return memcmp(a->chiave, b->chiave, a->chiave_len) < 0;
}

/* la classifica tiene le prime k: l'inserimento ordinato scarta la
 * peggiore, cosi' il costo e' O(chiave x k), non un sort di tutto */
static void voce_inserisci(cerca_voce_t v[], size_t *n, size_t k,
                           const cerca_voce_t *nuova)
{
    size_t pos = 0;
    while (pos < *n && !voce_meglio(nuova, &v[pos]))
        pos++;
    if (pos >= k)
        return;
    size_t fine = (*n < k) ? *n : k - 1;
    for (size_t i = fine; i > pos; i--)
        v[i] = v[i - 1];
    v[pos] = *nuova;
    if (*n < k)
        (*n)++;
}

/* [M16] cerca: la ricerca permissiva. Il verbo del NOME (i valori sono
 * l'affare di apri). Il silenzio resta risposta [M4]: array vuoto. */
/* [S8] LA CLASSIFICA, UNA VOLTA. Prende la query GIA' normalizzata,
 * la spezza in token con la stessa funzione delle chiavi, passeggia le
 * vive (due passate: prima il totale, poi il batch, come il prefetcher
 * [P10]) e riempie le prime k. Ritorna 0, o -1 su memoria finita.
 * La usano `cerca` (la sua lista) e `apri` (la risoluzione permissiva):
 * nessuno riscrive il punteggio da capo. */
int cerca_classifica(mcp_t *s, const char *qnorm, size_t qn,
                            size_t k, int addestrata,
                            cerca_voce_t voci[], size_t *nv)
{
    const char *tok[CERCA_TOKENS_MAX];
    size_t tl[CERCA_TOKENS_MAX];
    size_t nt = 0;
    for (size_t i = 0; i < qn && nt < CERCA_TOKENS_MAX; ) {
        while (i < qn && qnorm[i] == ' ')
            i++;
        size_t inizio = i;
        while (i < qn && qnorm[i] != ' ')
            i++;
        size_t l = i - inizio;
        if (l >= CERCA_TOKEN_MIN_LEN) {
            tok[nt] = qnorm + inizio;
            tl[nt] = l;
            nt++;
        }
    }
    *nv = 0;
    if (nt == 0)
        return 0;                    /* nessun token utile: silenzio */
    if (k > CERCA_K_MAX)
        k = CERCA_K_MAX;

    motore_risposta_t *chiavi = NULL;
    /* UNA passata sola (la riserva di sessione): prima erano due,
     * contare e poi copiare gli stessi byte */
    size_t n = prefetch_elenco_chiavi(s->mo, CERCA_CHIAVI_MAX, &chiavi);
    if (!chiavi)
        return -1;
    char knorm[CERCA_CHIAVE_MAX];
    for (size_t i = 0; i < n; i++) {
        size_t nl = normalizza((const char *)chiavi[i].chiave,
                               chiavi[i].chiave_len, knorm, sizeof knorm);
        if (nl == 0)
            continue;                /* chiave di soli separatori: muta */
        double c = confidenza_cerca(knorm, nl, tok, tl, nt);
        if (addestrata)              /* [S3] il fattore del lessico */
            c *= ricerca_fattore(s->ric, knorm, nl, tok, nt);
        if (c > CERCA_CONF_MAX)
            c = CERCA_CONF_MAX;      /* 1.0 resta dell'esatto [M16] */
        if (c < CERCA_SOGLIA)
            continue;                /* sotto soglia: non e' un "forse" */
        cerca_voce_t nuova;
        nuova.chiave = chiavi[i].chiave;
        nuova.chiave_len = chiavi[i].chiave_len;
        nuova.valore = chiavi[i].valore;
        nuova.valore_len = chiavi[i].valore_len;
        nuova.confidenza = c;
        voce_inserisci(voci, nv, k, &nuova);
    }
    /* niente free: la riserva e' della sessione, e le chiavi tornate
     * sono PUNTATORI all'arena — resta vivo tutto, si libera nulla */
    return 0;
}

