/*
 * filo.h — IL VOCABOLARIO DEL FILO, UNA FONTE SOLA.
 *
 * Perche' esiste. Il vocabolario del filo (nomi dei verbi, nomi degli
 * argomenti, chiavi del payload) viveva come letterale in quattro file di
 * prodotto: mcp_server.c lo scrive, ui.c e prefetch_cliente.c e
 * prefetch_hook.c lo leggono. Il 10-12-2026 il rinomina dall'italiano
 * all'inglese ne ha toccati tre su quattro: prefetch_cliente.c continuava a
 * leggere `trovate`/`chiave` contro un server che rispondeva
 * `matches`/`key`, e il cliente della lavagna e' restato CIECO — nessun
 * errore sul filo, zero voci lette, il cursore fermo. E' il caso peggiore
 * possibile: un fail-open che nessuno vede finche' non lo dice un gate.
 *
 * La regola, da qui in avanti:
 *   - chi SCRIVE o LEGGE il filo nel prodotto usa una costante di questo
 *     file, mai un letterale: se il nome cambia, cambia qui, e chi non si
 *     aggiorna lo dice il COMPILATORE (il simbolo sparisce) oppure il gate
 *     del filo (strumenti/prova-filo.py), che confronta queste costanti con
 *     le risposte del server vero.
 *   - i BANCHI (prove, tutti i .c) restano a letterali, di proposito: sono il
 *     cliente ESTERNO, e il loro mestiere e' rompersi se il contratto
 *     cambia. Un banco che legge da qui non proverebbe niente.
 *   - il catalogo (il testo di CATALOGO[] in mcp_server.c) resta scritto per
 *     esteso: e' il documento che il modello legge, e la sua leggibilita'
 *     vale piu' della costante. I nomi dei suoi campi sono controllati dal
 *     gate.
 *
 * I tre prefissi dicono il RUOLO, non il file:
 *   FILO_V_*  un verbo (quello che tools/list annuncia)
 *   FILO_A_*  un argomento (quello che una chiamata manda)
 *   FILO_K_*  una chiave di payload (quella che una risposta porta)
 * Dove lo stesso nome serve due ruoli (`key` e' un argomento e un campo) ci
 * sono due costanti: sono due contratti, e un giorno possono divergere.
 */
#ifndef FILO_H
#define FILO_H

/* ------------------------------------------------------ i verbi [M21] */
#define FILO_V_PUT          "put"
#define FILO_V_GET          "get"
#define FILO_V_PEEK         "peek"
#define FILO_V_DESCRIBE     "describe"
#define FILO_V_ASK          "ask"
#define FILO_V_RANGE        "range"
#define FILO_V_EXISTS       "exists"
#define FILO_V_DELETE       "delete"
#define FILO_V_ADVANCE      "advance"
#define FILO_V_AUDIT        "audit"
#define FILO_V_SAVE         "save"
#define FILO_V_PREFETCH_STAT "prefetch_stat"
#define FILO_V_METRICS      "metrics"
#define FILO_V_ENCODING     "encoding"
#define FILO_V_PREFILL      "prefill"
#define FILO_V_SEARCH       "search"
#define FILO_V_JUDGE        "judge"
#define FILO_V_FORGET       "forget"
#define FILO_V_OPEN         "open"
#define FILO_V_REMEMBER     "remember"
/* [PA] l'archivio portabile (0.4): nati in inglese, nessun alias 0.1 */
#define FILO_V_PACK         "pack"
#define FILO_V_UNPACK       "unpack"
/* [I17] la ricerca nel testo (0.4.2) */
#define FILO_V_SEARCH_TEXT  "search_text"

/* -------------------------------------------------- gli argomenti [M14] */
#define FILO_A_KEY          "key"
#define FILO_A_VALUE        "value"
#define FILO_A_TTL          "ttl"
#define FILO_A_K            "k"
#define FILO_A_BYTE_MAX     "byte_max"
#define FILO_A_NEIGHBOURS   "neighbours"
#define FILO_A_QUERY        "query"
#define FILO_A_FROM         "from"
#define FILO_A_TO           "to"
#define FILO_A_KEYS         "keys"
#define FILO_A_NOW          "now"
#define FILO_A_NAME         "name"
#define FILO_A_TRACE        "trace"
#define FILO_A_FORMAT       "format"
#define FILO_A_WITH_VALUES  "with_values"
#define FILO_A_VALUE_MAX    "value_max"
#define FILO_A_MODE         "mode"
#define FILO_A_RESOLVE      "resolve"
#define FILO_A_USEFUL       "useful"
/* [PA] l'archivio portabile: il file .ddbp da spacchettare */
#define FILO_A_ARCHIVE      "archive"

/* -------------------------------------------- le chiavi di payload [M2] */
#define FILO_K_WRITTEN      "written"
#define FILO_K_KEY          "key"
#define FILO_K_VALUE        "value"
#define FILO_K_CONFIDENCE   "confidence"
#define FILO_K_TOTAL_BYTES  "total_bytes"
#define FILO_K_TRUNCATED    "truncated"
#define FILO_K_VALUE_BYTES  "value_bytes"
/* [I17] il pezzo di testo attorno alla parola trovata, e da che byte parte */
#define FILO_K_EXCERPT      "excerpt"
#define FILO_K_OFFSET       "offset"
#define FILO_K_RESOLVED_FROM "resolved_from"
#define FILO_K_NEIGHBOURS   "neighbours"
#define FILO_K_EXPIRES      "expires"
#define FILO_K_TTL          "ttl"
#define FILO_K_OMITTED      "omitted"
#define FILO_K_TOTAL        "total"
#define FILO_K_MATCHES      "matches"
#define FILO_K_PREFIX       "prefix"
#define FILO_K_DELETED      "deleted"
#define FILO_K_EXPIRED_BATCH "expired_batch"
#define FILO_K_TICK         "tick"
#define FILO_K_SAVED        "saved"
#define FILO_K_ENTRIES      "entries"
/* [P16] la voce portata dall'associazione imparata, non dal nome */
#define FILO_K_LEARNED      "learned"
#define FILO_K_INDEX        "index"
#define FILO_K_TOKENS       "tokens"
#define FILO_K_JUDGED       "judged"
#define FILO_K_LOG_FORGOTTEN "entries_forgotten"

/* lo stato e la carta di una chiave [I13] */
#define FILO_K_STATE        "state"
#define FILO_K_REGION       "region"
#define FILO_K_BORN         "born"
#define FILO_K_SIGNATURE    "signature"
#define FILO_K_BYTE         "byte"
#define FILO_K_RECORD       "record"
#define FILO_K_HEADER       "header"
#define FILO_K_ARENA_PER_MILLE "arena_per_mille"
#define FILO_K_NOTE         "note"
#define FILO_K_BLOOM        "bloom"
/* [I14] il calore: quante volte una chiave e' stata toccata e a che tick
 * l'ultima volta. Vive nella tabella derivata, non su disco. */
#define FILO_K_TOUCHES      "touches"
#define FILO_K_LAST         "last"
#define FILO_K_EVICTED      "evicted"
/* [I15] quante effimere sono salite al registro durevole: una
 * politica si conta, e `advance` e` il momento in cui decide. */
#define FILO_K_PROMOTED     "promoted"
/* [P13] il grafo appreso dall'uso: nodi imparati e chiavi del turno
 * aperto, in . */
#define FILO_K_ASSOC        "assoc"
#define FILO_K_TURN         "turn"

/* l'arena, per chi guarda da fuori [M19] */
#define FILO_K_ARENA        "arena"
#define FILO_K_USED         "used"
#define FILO_K_CAPACITY     "capacity"
#define FILO_K_CAPACITY_MAX "capacity_max"
#define FILO_K_GARBAGE      "garbage"
#define FILO_K_LIVE         "live"
#define FILO_K_COUNTED      "counted"
#define FILO_K_DECLARED     "declared"
#define FILO_K_COHERENT     "coherent"
#define FILO_K_SLOTS        "slots"
#define FILO_K_ENTRY        "entry"
#define FILO_K_TOMBSTONES   "tombstones"
#define FILO_K_LOAD_X10     "load_factor_x10"
#define FILO_K_BITS         "bits"
#define FILO_K_PROBES_SAVED "probes_saved"
#define FILO_K_TIME         "time"
#define FILO_K_ORDER        "order"
#define FILO_K_SORTED_UNTIL "sorted_until"
#define FILO_K_FENCE        "fence"
#define FILO_K_FAULT        "fault"
/* l'indice semantico: quanti bucket per banco OGGI e quanti byte in tutto.
 * La tabella LSH e' il derivato piu' grosso del motore e, fino al 18-12,
 * l'unico che `metrics` non nominava: 16 MiB fissi per un db vuoto. Il nome
 * `index` c'era gia' (riga 101, il campo di `search`): si RIUSA, non si
 * ridichiara — il gate dei nomi doppi l'ha detto subito. */
#define FILO_K_BANKS_BN     "banks_bn"
#define FILO_K_BANKS_BYTES  "banks_bytes"

/* il bilancio del prefetcher speculativo [P7] */
#define FILO_K_STAGED       "staged"
#define FILO_K_DEATHS       "deaths"
#define FILO_K_HIT          "hit"
#define FILO_K_HIT_FREE     "hit_free"
#define FILO_K_HIT_INDUCED  "hit_induced"
#define FILO_K_HANDLE_COST  "handle_cost"
#define FILO_K_SAVED_BYTES  "saved_bytes"
#define FILO_K_SAVED_BYTES_FREE "saved_bytes_free"
#define FILO_K_BALANCE      "balance"
#define FILO_K_HIT_RATE     "hit_rate"
#define FILO_K_THRESHOLD    "threshold"

/* l'errore che insegna [M14] e il modo del db [S7] */
#define FILO_K_ERROR        "error"
#define FILO_K_CODE         "code"
#define FILO_K_HINT         "hint"
#define FILO_K_MODE         "mode"
#define FILO_K_DB_MODE      "db_mode"

/* [PA] le risposte di pack e unpack (l'archivio portabile) */
#define FILO_K_PACKED       "packed"
#define FILO_K_UNPACKED     "unpacked"
#define FILO_K_FILE         "file"
#define FILO_K_PAYLOAD_BYTES "payload_bytes"
#define FILO_K_SHA256       "sha256"
#define FILO_K_DISCARDED    "discarded"

#endif /* FILO_H */
