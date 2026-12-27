/*
 * catalogo.c — IL CATALOGO DEI TOOL [M8], con gli schemi JSON inline.
 *
 * Spostato dal monolite mcp_server.c senza riscritture: descrizioni e schemi
 * qui sotto sono quelli di prima, byte per byte. Non sono un commento — sono
 * il contratto che il modello legge su `tools/list` [M1][M8], e l'unica cosa
 * che gli dice cosa puo' chiedere e cosa NON deve aspettarsi [M8: i limiti
 * sono la descrizione].
 *
 * La regola che tiene insieme questa tabella: ogni voce dichiara il PROPRIO
 * limite (la similarita' e' sintattica, il filtro e' un filtro, il tetto e'
 * un tetto). Una description che promette di piu' di quello che il verbo fa
 * e' un bug del prodotto, non un testo da migliorare.
 *
 * Il ritaglio per il profilo small NON e' qui: la faccia a 128 byte e le
 * manopole che non si annunciano vivono in mcp_server.c ([S9], [M17]).
 */
#include <stddef.h>

#include "catalogo.h"
#include "filo.h"

/* --------------------------------------------- il catalogo dei tool [M8] */

const tool_t CATALOGO[] = {
{ FILO_V_PUT,
  "Writes a key/value pair, with an optional TTL in ticks (INTEGER; "
  "fractions and non-numbers are refused). The TTL is "
  "inclusive: the entry born at t with TTL T is dead when now >= t + T; "
  "0 = forever. Overwrites an existing key. Above 4096 ticks the TTL "
  "is refused (that is the window of the expiry ring).",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"value\":{\"type\":\"string\"},"
  "\"ttl\":{\"type\":\"integer\",\"description\":"
  "\"lifetime in ticks; 0 = forever (default 0)\"}"
  "},\"required\":[\"key\",\"value\"]}",
  tool_put },

{ FILO_V_GET,
  "Returns the value of the EXACT key with confidence 1.0, or null: "
  "silence is honest, never a lie. If you do not remember the exact key, "
  "use ask. If the value is large and a glance is enough, use peek "
  "(you pay only the preview, not the whole value).",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"}"
  "},\"required\":[\"key\"]}",
  tool_get },

{ FILO_V_PEEK,
  "PREVIEW, NOT THE WHOLE VALUE: the first byte_max bytes of a key's "
  "value (byte_max: integer 1..4096, default 128). The context window is "
  "the expensive resource and the LAYER decides it, not the model. Returns "
  "key, the preview, the exact TOTAL size (total_bytes) and truncated "
  "true/false: the cut is ALWAYS declared, so whoever reads knows how much "
  "was cut and how much is left. Missing key -> null (silence is "
  "honest). If you need the whole value, use get.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"bytes of the value to show (1..4096; default 128)\"}"
  "},\"required\":[\"key\"]}",
  tool_sbircia },

{ FILO_V_DESCRIBE,
  "The full discovery of a key in ONE call: for a small model every extra "
  "round trip is one more chance to fail. Returns value, total size "
  "(total_bytes), truncated, absolute expiry in ticks (0 = forever) and "
  "the neighbours: the keys of ITS namespace (prefix up to the last '/'; "
  "without '/' it is the whole arena), itself included, in order, NAMES "
  "ONLY -- values are the business of peek/get. byte_max caps the value "
  "(0 = no limit); neighbours is how many names at most (1..64, default "
  "8), with the true total even beyond the cap. Missing key -> null.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"bytes of the value to show (0..1048576; 0 = no limit)\"},"
  "\"neighbours\":{\"type\":\"integer\",\"description\":"
  "\"max neighbour names (1..64; default 8)\"}"
  "},\"required\":[\"key\"]}",
  tool_tutto_di },

{ FILO_V_ASK,
  "The probable question: up to k (integer 1..8, default 8) answers close "
  "to the query, EACH with key, value and declared confidence (1.0 = "
  "exact, otherwise Jaccard similarity 0..1). WARNING: the similarity is "
  "SYNTACTIC (positional bigrams + MinHash), NOT semantic: it understands "
  "typos and nearly identical keys, NOT synonyms. Low confidence = try "
  "another wording: it is one-round self-correction. byte_max (integer "
  "0..1048576, default 0 = no limit) is the budget of the answer: when "
  "present, entries that do not fit are truncated or omitted -- and it "
  "declares how much was cut (omitted, truncated per entry).",
  "{\"type\":\"object\",\"properties\":{"
  "\"query\":{\"type\":\"string\"},"
  "\"k\":{\"type\":\"integer\",\"description\":"
  "\"max answers (1..8; default 8)\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"budget of the answer in bytes (0..1048576; 0 = no limit)\"}"
  "},\"required\":[\"query\"]}",
  tool_chiedi },

{ FILO_V_RANGE,
  "Every live key in [from, to] in key order, with its value: the work a "
  "hash index cannot do. Returns up to k pairs (integer 1..64, default "
  "32) PLUS the total number of matches even beyond the cap. byte_max "
  "(integer 0..1048576, default 0 = no limit) is the budget of the "
  "answer: when present, entries that do not fit are truncated or "
  "omitted -- and it declares how much was cut (omitted, truncated per "
  "entry).",
  "{\"type\":\"object\",\"properties\":{"
  "\"from\":{\"type\":\"string\"},"
  "\"to\":{\"type\":\"string\"},"
  "\"k\":{\"type\":\"integer\",\"description\":"
  "\"max pairs (1..64; default 32)\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"budget of the answer in bytes (0..1048576; 0 = no limit)\"}"
  "},\"required\":[\"from\",\"to\"]}",
  tool_intervallo },

{ FILO_V_EXISTS,
  "Cheap prefilter and BATCH: one call, N keys (max 256), N verdicts. "
  "0 = certainly not there (never false negatives on live keys), "
  "1 = probably there (Bloom: deleted keys stay \"1\" until the next "
  "compaction -- it is a filter, not an index). Use it to decide "
  "WHETHER it is worth calling get or ask.",
  "{\"type\":\"object\",\"properties\":{"
  "\"keys\":{\"type\":\"array\",\"items\":{\"type\":\"string\"}}"
  "},\"required\":[\"keys\"]}",
  tool_presente },

{ FILO_V_DELETE,
  "Deletes a key. A missing key is an ERROR said out loud (code and "
  "reason), not a silent success: deleting what is not there is not a "
  "confirmation.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"}"
  "},\"required\":[\"key\"]}",
  tool_del },

{ FILO_V_ADVANCE,
  "Moves the engine clock to the ABSOLUTE tick (not a delta) and expires "
  "in batch. The clock belongs to the caller: the server has no wall "
  "clock, time moves only if you move it.",
  "{\"type\":\"object\",\"properties\":{"
  "\"now\":{\"type\":\"integer\",\"description\":\"absolute tick\"}"
  "},\"required\":[\"now\"]}",
  tool_avanza },

{ FILO_V_AUDIT,
  "Self-check of the contract: counts the live entries walking the arena "
  "and compares them with the internal counter. coherent=false = broken "
  "contract: do not trust the data.",
  "{\"type\":\"object\",\"properties\":{}}",
  tool_audit },

{ FILO_V_SAVE,
  "Writes the compacted snapshot to disk (PDB2 format: the clock "
  "travels with the data, CRC-32 per "
  "entry, safe prefix on read) and truncates the WAL when the snapshot"
  " is the db file [W5]. WITHOUT `name` it saves to the file this server"
  " OWNS: that is the normal case, and it does not ask you to guess the"
  " working directory of the process. A RELATIVE name resolves in the"
  " folder of the db (not the cwd), an absolute name is used as it is --"
  " saving elsewhere stays possible, but then the WAL is not truncated:"
  " it is the log of another db.",
  "{\"type\":\"object\",\"properties\":{"
  "\"name\":{\"type\":\"string\",\"description\":"
  "\"where to save; absent = the db file\"}"
  "}}",
  tool_salva },

{ FILO_V_PREFETCH_STAT,
  "The MEASURE of the speculative prefetcher (chapter 12): how many "
  "predictions parked, how many live, how many hits (a get of a parked "
  "key), how many died without a hit (pollution), hit_rate, and the "
  "balance in bytes (the savings of avoided discoveries minus the cost "
  "of the injected handles). LIMITS: predictions come from the "
  "SYNTACTIC similarity of the reasoning trace, not semantic; a low "
  "hit_rate = speculation costs more than it saves: the number is "
  "honest even when it contradicts the idea.",
  "{\"type\":\"object\",\"properties\":{}}",
  tool_prefetch_stat },

{ FILO_V_METRICS,
  "THE ARENA METRICS, for whoever looks from outside: arena (used, "
  "capacity, capacity_max, garbage), live entries COUNTED and DECLARED "
  "with the coherence verdict [I7], entries, slots (entry, tombstones, "
  "load factor DECLARED x10), bloom (bits, probes saved), time (expired "
  "in batch), order (fence, passes of the enclosure), tick and the "
  "declared fault. READ-ONLY: it writes nothing, does not move the clock "
  "[I8], does not compact. LIMITS: these are NUMBERS, not keys -- names "
  "are asked to `range`, values to `open`/`get`; the [I7] count costs one "
  "walk of the arena, so call it to LOOK, not in a tight loop. SERVICE "
  "verb: it answers in every mode and does not appear in tools/list (it "
  "is not a model verb).",
  "{\"type\":\"object\",\"properties\":{}}",
  tool_metriche },

{ FILO_V_ENCODING,
  "THE IDENTITY CARD OF A KEY: how it lives inside the arena. Where its"
  " record is (sorted or young region), how much it really weighs (header"
  " + key + value), how much its semantic derivative weighs, whether the"
  " bloom declares it present and what share of the live arena it takes."
  " A MISSING key has its card anyway (\"absent\"), and an EXPIRED but not"
  " yet buried key shows up as \"expired_unburied\": the diagnosis is the"
  " answer, and a read that consumed it would erase the evidence."
  " READ-ONLY: it writes nothing, does not move the clock, does not count"
  " probes. SERVICE verb: it answers in every mode and does not appear in"
  " tools/list (it is not a model verb, it is the verb of whoever looks).",
  "{\"type\":\"object\",\"properties\":{\"key\":{\"type\":\"string\"}},"
  "\"required\":[\"key\"]}",
  tool_come_vive },

{ FILO_V_PREFILL,
  "The PACKAGE of the prefill arm: the keys you will need in this "
  "turn, with their VALUES, ready to use without a second round trip. It "
  "is a PREDICTION, NOT A CERTAINTY: the prefetcher picks the keys from "
  "the SYNTACTIC similarity of the trace (not semantic: synonyms stay "
  "out), and the confidence per entry is the SHARE of the turn (0..1, "
  "three decimals): it is not the confidence of the exact match (1.000 is"
  " the signature of get/open), and it is 1.000 only in the degenerate "
  "case of ONE live key, where the share is 1 by construction. "
  "trace (required) is the text of the turn; byte_max (integer 0..4096, "
  "default 1024) is the budget of the WHOLE payload: whole entries enter "
  "while they fit, the first that does not fit enters with a TRUNCATED "
  "value and says so (truncated, total_bytes), the others are omitted -- "
  "and truncated is ALWAYS written. \"byte\" is what the package weighs "
  "(the entries). "
  "0 = no declared limit. NO RESULT = honest silence: "
  "empty entries and 0 bytes, never an invention. READ-ONLY: it writes "
  "nothing, does not move time, does not count hits; the value is the one "
  "of the engine AT THE MOMENT OF THE CALL. At most 4 entries per "
  "package (they are paid in context), and a key already written in the "
  "trace does not enter (dedup). "
  "SERVICE VERB: it answers in every mode and does NOT appear in "
  "tools/list -- the catalog the model reads stays the one of its profile "
  "(three verbs in small), and this door belongs to the BENCH.",
  "{\"type\":\"object\",\"properties\":{"
  "\"trace\":{\"type\":\"string\",\"description\":"
  "\"the text of the agent's turn (what it is about to think or ask)\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"budget of the payload in bytes (0..4096; default 1024; 0 = no "
  "limit)\"},"
  "\"format\":{\"type\":\"string\",\"enum\":[\"plain\",\"hook\"],"
  "\"description\":\"hook = the same package inside the JSON that a Claude "
  "Code UserPromptSubmit hook delivers to the model ({} when there is "
  "nothing), with byte_max shared equally among the entries; default plain\"}"
  "},\"required\":[\"trace\"]}",
  tool_prefill },

{ FILO_V_SEARCH,
  "The PERMISSIVE search: given a few tokens, it finds the keys that "
  "contain them EVEN when the namespace is omitted, mangled or "
  "missing. You do not need the exact key: 'aws' finds "
  "secrets/password-aws, 'grafana' finds secrets/password-grafana, a "
  "one-character typo still passes. Returns up to k names (integer 1..32, "
  "default 5) EACH with the DECLARED confidence 0..1 (never 1.0: "
  "that belongs to the exact key) and the size of the value "
  "(value_bytes) -- values are the business of open. Order "
  "deterministic: decreasing confidence, then shorter key, then "
  "bytes. No result = empty array (honest silence, never a fake "
  "tie). byte_max (integer 0..1048576, default 0 = no "
  "limit) is the budget of the answer: when present, entries that do not "
  "fit are OMITTED and counted (omitted). LIMITS: it searches by SHAPE "
  "(casefold, unified separators, substring, one-character "
  "typo), NOT by meaning: synonyms stay out. "
  "IN SMALL MODE THE ANSWER ALSO CARRIES THE VALUE of the first entries "
  "(value, total_bytes, truncated) with the FIXED cap of 128 bytes decided "
  "by the layer: in that profile value_max, byte_max and with_values do "
  "not exist, and whoever sends them receives the error that teaches. A "
  "small model does "
  "not make the second hop, so the first one must be enough. In the full "
  "modes values do not arrive unless with_values:true (and there the two "
  "knobs exist).",
  "{\"type\":\"object\",\"properties\":{"
  "\"query\":{\"type\":\"string\"},"
  "\"k\":{\"type\":\"integer\",\"description\":"
  "\"max names (1..32; default 5)\"},"
  "\"byte_max\":{\"type\":\"integer\",\"description\":"
  "\"budget of the answer in bytes (0..1048576; 0 = no limit)\"},"
  "\"with_values\":{\"type\":\"boolean\",\"description\":"
  "\"carries the value of the entries (default: true in small mode, false "
  "in the full modes)\"},"
  "\"value_max\":{\"type\":\"integer\",\"description\":"
  "\"byte budget of the value of each entry (0..4096; default 128; "
  "0 = no value)\"},"
  "\"mode\":{\"type\":\"string\",\"description\":"
  "\"exact or trained: the latter weighs the tokens with the lexicon "
  "learned from the judgements, and declares the VERSION of the table "
  "(index). Without judgements the two modes are identical. The DEFAULT "
  "is the one of the db (deterministic -> exact, trained -> trained): "
  "asking for trained on a deterministic db is an error that teaches\"}"
  "},\"required\":[\"query\"]}",
  tool_cerca },
{ FILO_V_SEARCH_TEXT,
  "Searches INSIDE the notes: the words of the query against the key and "
  "the text of every live entry, best first (BM25). Use it when you do not "
  "know how the note was named; search is for the names. Returns total (how "
  "many notes share a word) and up to k matches (integer 1..32, default 5), "
  "each with key, confidence and an excerpt around the rarest word found, "
  "with its offset, total_bytes and truncated: get gives the whole note. "
  "confidence is between 0 and 1, never 1.0, and is low for a long question: "
  "compare the matches with each other. LIMITS: WHOLE WORDS only, no typos, "
  "no word stems, NO SYNONYMS; case does not matter, accents do. No word in "
  "common = no matches.",
  "{\"type\":\"object\",\"properties\":{"
  "\"query\":{\"type\":\"string\",\"description\":"
  "\"the words to look for (up to 64 different ones)\"},"
  "\"k\":{\"type\":\"integer\",\"description\":"
  "\"max matches (1..32; default 5)\"},"
  "\"value_max\":{\"type\":\"integer\",\"description\":"
  "\"bytes of each excerpt (0..4096; default 128; 0 = no excerpt)\"}"
  "},\"required\":[\"query\"]}",
  tool_cerca_testo },
{ FILO_V_JUDGE,
  "The judgement that TEACHES the search: it says whether a key was "
  "useful for a query. key (required) and useful (required, true/false); "
  "query optional -- without it the judgement goes to the segments of the "
  "key, which is a weaker signal. The signal stays in the NAMESPACE of "
  "the key: you learn where you judged, and secrets/ does not learn from "
  "products/. The implicit click (open after search) counts on its own. "
  "Returns judged, tokens (how many tokens learned) and index, the "
  "version of the table: two runs on the same index give the same "
  "ranking. SERVED ONLY IN TRAINED MODE: in deterministic mode the "
  "memory does not learn and the verb does not appear in tools/list.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"useful\":{\"type\":\"boolean\"},"
  "\"query\":{\"type\":\"string\"}},"
  "\"required\":[\"key\",\"useful\"]}",
  tool_giudica },
{ FILO_V_FORGET,
  "WIPES what the search learned, and deletes the copy on disk: "
  "after that the index is the one of the db without judgements and the "
  "ranking is identical to the one before learning. It is the verb of "
  "privacy: the judgement log is as sensitive as the keys, and it is "
  "erased in one gesture.",
  "{\"type\":\"object\",\"properties\":{}}",
  tool_dimentica },

/* [M17] the two verbs that exist ONLY in the small profile: the bench
 * tries both profiles, and tools/list never lies about what is served.
 * [S9] That is why their description IS the face of the profile: no
 * budget knob (the layer decides it, 128 fixed bytes), and whoever sends
 * it anyway receives the error that teaches. */
{ FILO_V_OPEN,
  "The EXACT value of a key: the single verb "
  "of the small profile (get and peek together). The value is BOUNDED by "
  "the layer: the first 128 bytes, with the DECLARED pact -- "
  "total_bytes (the real size) and truncated true/false, always. Here "
  "the budget is not asked for: a small model does not turn knobs, and the "
  "cap is set by the layer. "
  "If the exact key is not there, it RESOLVES it with the same search as "
  "search (omitted namespace, case, a typo) and DECLARES it: "
  "resolved_from (what you asked for) and confidence (0..1). Below "
  "threshold, or with resolve:false, the missing key stays null (silence "
  "is honest, never a lie). If you do not remember the exact name, open "
  "resolves by itself; search is to see the alternatives.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"resolve\":{\"type\":\"boolean\",\"description\":"
  "\"resolves the key permissively when it does not exist (default "
  "true)\"}"
  "},\"required\":[\"key\"]}",
  tool_apri },

{ FILO_V_REMEMBER,
  "Writes a key/value pair, with an optional TTL in ticks "
  "(INTEGER; fractions and non-numbers are refused). The TTL is "
  "inclusive: the entry born at t with TTL T is dead when now >= "
  "t + T; 0 = forever. Overwrites the existing key. Above 4096 "
  "ticks the TTL is refused (that is the window of the "
  "expiry ring). Namespaced keys (in-corso/..., nota/...): search lists"
  " them by prefix.",
  "{\"type\":\"object\",\"properties\":{"
  "\"key\":{\"type\":\"string\"},"
  "\"value\":{\"type\":\"string\"},"
  "\"ttl\":{\"type\":\"integer\",\"description\":"
  "\"lifetime in ticks; 0 = forever (default 0)\"}"
  "},\"required\":[\"key\",\"value\"]}",
  tool_ricorda },

/* [PA] l'archivio portabile: due verbi nati in inglese (nessun alias
 * 0.1), serviti nei modi pieni come `save` (il profilo di default),
 * non in small. */
{ FILO_V_PACK,
  "Packs the OPEN db into a portable, verifiable archive file "
  "(.ddbp): the engine compacts its own memory (live entries only, "
  "canonical key order) and writes a deterministic file -- same "
  "content, same bytes, same sha256. The manifest carries the format "
  "version, the engine version, the tick, the live key count and the "
  "sha256 of the payload, sealed by a second sha256 over the manifest "
  "itself: any flipped byte anywhere is refused on load. name "
  "(optional) is where the archive goes: absent = the db file plus "
  ".ddbp, a relative name resolves in the db's folder. The db itself "
  "is not modified and the WAL is not truncated: the archive is a "
  "DERIVATIVE, never a second source of truth. DECLARED LIMITS: heat "
  "does not travel (RAM only, a reopen starts cold); the tick travels "
  "with the file as in PDB2; the archive contains VALUES, credentials "
  "included -- treat it like the db. Refuses to overwrite the open db "
  "file itself.",
  "{\"type\":\"object\",\"properties\":{"
  "\"name\":{\"type\":\"string\",\"description\":"
  "\"where to write the archive; absent = <db>.ddbp\"}"
  "}}",
  tool_pack },

{ FILO_V_UNPACK,
  "Unpacks a .ddbp archive into a NEW db file (native PDB2 snapshot): "
  "the archive is transport, the unpacked db is a first-class file "
  "any PDB2 reader can open. The whole integrity chain is verified "
  "first (magic, format version, manifest seal, payload sha256): a "
  "tampered archive is refused whole, out loud. REFUSES if the "
  "destination already exists or is owned by another process (one "
  "db, one owner): it never overwrites. archive (required) is the "
  ".ddbp file, name (required) is the new db file; relative names "
  "resolve in the db's folder. The tick travels with the file as in "
  "PDB2: the new db starts at the maximum of the server's current "
  "tick and the archive's tick, and entries expired in between are "
  "dropped and counted (discarded). DECLARED LIMITS: heat does not "
  "travel (the reopen starts cold); the unpacked file contains "
  "VALUES, credentials included.",
  "{\"type\":\"object\",\"properties\":{"
  "\"archive\":{\"type\":\"string\",\"description\":"
  "\"the .ddbp archive to unpack\"},"
  "\"name\":{\"type\":\"string\",\"description\":"
  "\"the new db file to create (must not exist)\"}"
  "},\"required\":[\"archive\",\"name\"]}",
  tool_unpack },
};

/* il conto: sizeof su un array dichiarato `extern` non e' un
 * numero compilabile, quindi il conto vive qui, accanto alla
 * tabella che conta */
const size_t N_TOOL = sizeof CATALOGO / sizeof CATALOGO[0];
