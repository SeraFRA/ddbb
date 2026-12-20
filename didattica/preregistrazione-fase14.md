# Preregistrazione della FASE 14 — "la forma dell'interazione": 500 task, tre modelli, cinque bracci accoppiati sulla forma della query e del pacchetto

*20 dicembre 2026, 17:10 in Italia (16:10 UTC). Scritta PRIMA della corsa:
il commit che introduce questo file e' la sua data certa. Le decisioni qui
sotto sono quelle prese dall'umano e non si cambiano dopo aver visto i
numeri; se una previsione si rivelera' sbagliata, si aggiungera' una riga
datata in fondo invece di riscrivere la storia.*

## 1. Le decisioni prese (non si cambiano)

- **Stesso corpus della fase 13**: 500 task, seme dichiarato
  `SEME = 20261129`, stesso estratto committato
  (`strumenti/bench/verdetti/baseline-500.json`, 501 fatti e 500 domande).
  La diagnosi (`didattica/diagnosi-fase13.md`) e' stata fatta su quei task:
  cambiare corpus romperebbe l'accoppiamento coi numeri che questa fase
  deve spiegare. La preflight lo verifica riga per riga, fatti E domande.
- **Tre modelli**, come la fase 13, serviti con vllm (`vllm==0.34.0`,
  parser hermes, `--enable-auto-tool-choice`), in ordine crescente:
  `Qwen/Qwen2.5-0.5B-Instruct`, `Qwen/Qwen2.5-1.5B-Instruct`,
  `Qwen/Qwen2.5-3B-Instruct`.
- **Cinque bracci accoppiati, una generazione per task, NELL'ORDINE qui
  sotto** (l'ordine e' un contratto: chi ri-punteggia ricava il braccio da
  `source_sample_idx % 5`):
  1. `ddbb` — controllo, identico alla fase 13;
  2. `ddbb-open` — solo `open` con la chiave piena quando la domanda
     nomina l'entita';
  3. `ddbb-1tok` — `search` con query di UN token (la sola entita');
  4. `ddbb-prefill` — controllo, identico alla fase 13;
  5. `ddbb-prefill-k3` — prefill con K=3 note forzato.
- **Temperatura 0, una generazione per task**: 500 x 5 x 3 = **7500
  generazioni** (2500 campioni per modello).
- **Implementazione nel layer banco/plugin, senza toccare il prodotto**:
  i bracci nuovi vivono in `banco/ddbb_fase14.py` (cataloghi ristretti e
  lezioni di prompt lato client; i due controlli riusano le funzioni del
  plugin della fase 13, non le copiano). **Nessun knob di prodotto e'
  necessario**: il K=3 forzato si ottiene con query di `search`
  aggiuntive fatte dal client (politica dichiarata in §2), misurata sul
  motore vero prima di scrivere questa riga. Nessun file C del prodotto
  viene toccato.
- **Preregistrazione prima della corsa** (questo file), **estratto
  committato + gate**: il corpus e' quello gia' committato della fase 13;
  la meccanica dei bracci nuovi si verifica in locale sul motore vero con
  `strumenti/bench/prova-fase14.py` (gate [F1]-[F7], §2) prima della
  corsa GPU, e la stessa prova gira nella preflight del kernel.

## 2. I cinque bracci: meccaniche dicharate (misurate in locale prima della corsa)

I numeri qui sotto sono misure fatte il 20 dicembre 2026 sul motore vero
compilato in locale, modo `small`, lessico del banco (`MOTORE_LESSICO`
puntato a `banco/lessico-bench.tsv`), corpus della fase 13 caricato (501
fatti): 9 task sonda (3 per famiglia) per le meccaniche, e conteggi su
tutti i 500 task dove detto.

**1. `ddbb` (controllo).** Identico al braccio `ddbb` della fase 13:
stessa lezione di layout (`LEZIONE_LAYOUT` di `banco/ddbb_baseline.py`,
586 byte, riusata non copiata), stesso catalogo `[search, open]`, stessa
costruzione del campione. Gate di identita': i prompt ricostruiti dal
plugin della fase 14 sono byte-identici a quelli del plugin della fase 13
su ogni task (`prova-fase14.py` [F6]).

**2. `ddbb-open`.** Catalogo vincolato a **`open` solo** (misurato:
`catalogo(["open"])` torna esattamente 1 tool). La lezione documenta le
STESSE chiavi piene della fase 13 e dice che la lettura avviene con
`open` sulla chiave piena: «Open the full key of the entity the question
names — the namespace is part of the key» (testo completo in
`banco/ddbb_fase14.py`, `LEZIONE_OPEN`). Misurato: `open` con la chiave
piena torna il valore giusto in 9/9 task sonda; la chiave derivata dal
template della domanda coincide col fatto giusto in **500/500 task**
(167 password + 167 rinnovi + 166 contatti).

**3. `ddbb-1tok`.** Catalogo vincolato a **`search` solo** (misurato:
esattamente 1 tool). La lezione impone la query di un token: «The query
must be ONE token: the entity the question names and nothing else», con
l'avvertenza che aggiungere parole di famiglia («password»,
«subscription») matcha il namespace di tutta la famiglia e inonda i
risultati di distrattori (testo completo in `LEZIONE_1TOK`). Per i 166
task contatti l'entita' e' il nome e cognome della persona (due parole):
lo si dichiara qui, e la compliance si misura dai transcript col
classificatore dichiarato in §5. Misurato sul motore: query con la sola
entita' → nei task password la gold a 0,95 col rinnovo dello stesso
servizio a 0,93 (2 hit puliti, namespace diversi); nei rinnovi la
password dello stesso servizio a 0,95 con la gold a 0,93; nei contatti la
sola gold a 0,93.

**4. `ddbb-prefill` (controllo).** Identico alla fase 13: il lettore
`_leggi_ddbb` di `banco/ddbb_baseline.py` riusato com'e' (query = parole
di contenuto della domanda, `k = K = 3`, iniezione con `TESTA_LETTORE` +
`lettori.rendi`). Misurato: la query di contenuto torna 1 sola nota (la
gold, conf 0,547 password / 0,584 rinnovi / 0,635 contatti) nella
maggior parte dei task — e' il braccio che in fase 13 iniettava 1 nota
nel 445/500 dei task.

**5. `ddbb-prefill-k3`.** Stesso lettore del controllo, ma il pacchetto
e' **riempito a 3 note** con una politica di tre query in ordine, tutte
lato client e tutte sul verbo pubblico `search`:
   1. le parole di contenuto della domanda (la stessa query del
      controllo);
   2. la sola entita' (derivata dal template della domanda);
   3. la parola di famiglia della domanda (`password` / `subscription` /
      `email`).
   Merge nell'ordine delle query, dedup per chiave, tetto a 3 note.
   Misurato sul motore vero: la query (1) torna la gold; la (2) torna
   gold + sibling cross-namespace; la (3) torna hit same-namespace
   SOPRA la soglia del motore (0,35): `password` → conf 0,93,
   `subscription` → 0,82, `email` → 0,95. Composizione attesa del
   pacchetto: gold + sibling cross-namespace + distrattore
   same-namespace — la stessa composizione che la diagnosi ha misurato
   per bm25 (sua §2). Se per un task il motore non torna 3 note neppure
   con le tre query, il pacchetto resta corto e si CONTA: si pubblica
   quanti task hanno meno di 3 note, e la preflight si ferma se la
   meccanica diverge su un campione per famiglia.

**Attenzione al nome** (dichiarato per chi legge i result):
`ddbb-prefill` qui e' il braccio della fase 13 (lettura `search` sul filo
+ iniezione nel prompt), NON il tool `prefill` del prodotto [M18] che le
fasi 2-9 misuravano. Il prodotto non viene toccato in nessun punto.

## 3. Dimensionamento e potenza

500 task x 5 bracci x 3 modelli = 7500 generazioni. La regola di lettura
e' la **H5 della fase 13, invariata**: fra due bracci una differenza si
considera reale solo se e' **>= 5 punti percentuali (25 task su 500) E**
con p esatto di McNemar **< 0,05** sulle coppie accoppiate per task. Il
perche' dei 5 punti e' dichiarato in
`didattica/preregistrazione-fase13.md` §5 (con 500 coppie accoppiate e
un tasso di discordanza atteso del 25% servono ~22 task di differenza
per p < 0,05: 5 punti e' il piu' piccolo effetto che questo banco puo'
dichiarare reale senza inseguire il rumore). Il corpus e' lo stesso della
fase 13, quindi i confronti con i suoi numeri (79,8% / 71,4% / 88,7%)
sono accoppiati per task, non solo per taglia.

## 4. Cosa resta fermo dalla fase 13

- K = 3 (`DDBB_BASELINE_K=3`), modo `small` del server (catalogo `open`,
  `remember`, `search`), righello `banco/righello.py` (gold letterale
  piu' le date in ogni grafia).
- **Il lessico e' del chiamante**: il server va lanciato con
  `MOTORE_LESSICO` puntato a `banco/lessico-bench.tsv`; la preflight si
  ferma se il file manca.
- **Il bit di rifiuto** per domanda e per braccio col pattern dichiarato
  `verdetti.RIFIUTO`, piu' il **terzo bit «giusto ma rifiutato»**,
  con i **due righelli** pubblicati per ogni braccio: l'accuracy come la
  conta il banco e quella senza i campioni giusti-ma-rifiutati (la
  tabella «two rulers» della fase 13).
- La ripresa (`DDBB_RIPRENDI=1`): un modello col result gia' scritto non
  si rifa'; lo zip dei risultati si riscrive dopo OGNI modello; modelli
  in ordine crescente perche' i risultati parziali arrivino presto.
- **La preflight** (in `strumenti/bench/kaggle_fase14.py`, che parte da
  `kaggle_fase13.py`): filo, modo small, catalogo dei tre verbi, trappola
  `with_values`, lessico, **corpus e domande riga per riga contro
  l'estratto committato**, e — come gate di identita' del motore per il
  braccio controllo `ddbb-prefill` — il rigira di `caching.py --confronta`
  sulle misure (a)(b)(c) della fase 13 (non si ripubblicano: si verifica
  che il motore faccia le stesse scelte di `search` dell'estratto
  committato). In piu' la meccanica dei bracci nuovi: `prova-fase14.py`
  gira nella preflight col binario della corsa.
- **`--max-model-len 8192`** (non 16384): manca il braccio `context-full`.
  Misurato in locale: il prompt utente piu' lungo e' lezione + domanda =
  637 byte, e il catalogo `[search, open]` come lo vede il modello e'
  2253 byte — con la convenzione dichiarata di 4 byte/token stanno larghi
  in 8192 anche con gli 8 round di tool.
- L'estrazione dei verdetti della fase 14 (tre bit per domanda e braccio,
  gate sul modello di `strumenti/bench/fase13.py`) si scrivera' COI
  RISULTATI, non prima: qui si preregistrano le soglie, non i numeri.

## 5. Le ipotesi, con falsificazioni e soglie numerate

Le ancore sono i numeri della fase 13 su 1.5B, misurati sullo stesso
corpus: `ddbb` **79,8%** (righello del banco), `ddbb-prefill` 76,0% col
righello del banco e **71,4% col secondo righello**, tasso di rifiuto nei
task password su prompt da 1 nota **88,7%** (bm25 con 3 note, stesse
domande: 1,2%).

| # | ipotesi | soglie numerate | falsificata se |
|---|---|---|---|
| P1 | la forma della query e' il collo di bottiglia del braccio `ddbb` su 1.5B | su 1.5B, `ddbb-open` **oppure** `ddbb-1tok` raggiunge **>= 95%** di accuracy (475/500) col righello del banco — il controllo `ddbb` era 79,8% | entrambe sotto il 95% |
| P2 | il rifiuto di `ddbb-prefill` e' indotto dalla forma del prompt (1 nota), non dal contenuto | con `ddbb-prefill-k3` su 1.5B: (a) tasso di rifiuto (pattern `verdetti.RIFIUTO`) nei task **password <= 5%** (atteso ~1-2%, riferimento bm25 1,2%; il controllo era 88,7%); (b) accuracy **col secondo righello > 71,4%** (il valore del controllo; atteso ~95%, livello bm25 password 94,6%) | (a) > 5% oppure (b) <= 71,4% |
| P3 | **falsificazione dell'ipotesi della forma dell'interazione** | si applica la regola H5 (>= 5 punti E p esatto di McNemar < 0,05) ai due confronti accoppiati su 1.5B: `ddbb-open` vs `ddbb` e `ddbb-1tok` vs `ddbb` | se **nessuno** dei due confronti supera la soglia H5, l'ipotesi e' **falsificata** e il problema e' altrove (nella lettura dei risultati, non nella forma della query) |

**Quale righello giudica cosa** (dichiarato prima dei numeri): P1 si
giudica col **righello del banco** (l'ancora 79,8% e' quel righello);
P2(b) col **secondo righello** (l'ancora 71,4% e' quel righello); P3 sui
bit di correctness del banco, come la H5 della fase 13. Entrambi i
righelli si pubblicano per ogni braccio, col conto dei rifiuti e dei
giusti-ma-rifiutati.

**Metriche registrate oltre all'accuracy** (dichiarate prima): accuracy
per famiglia (password / rinnovi / contatti); n-hit medi della prima
`search`; **conversione gold→corretto** (quanti campioni con la gold nei
risultati del motore finiscono giusti); per `ddbb-1tok` la **quota di
query conformi** all'istruzione (classificatore dichiarato: la query non
contiene parole di famiglia — password, subscription, renew, renewal,
email, address, account — e contiene l'entita' della domanda); per
`ddbb-prefill-k3` il tasso di rifiuto per (famiglia x n_note iniettate) e
quanti task hanno meno di 3 note; per tutti i bracci il conto dei rifiuti
col pattern dichiarato.

## 6. Rischi dichiarati prima della corsa

- **Tempo.** 7500 generazioni: la stima onesta e' «ore, non minuti». 
  Contromisure gia' in atto: zip riscritto dopo ogni modello, ripresa per
  modello, modelli in ordine crescente.
- **VRAM.** `--max-model-len 8192` (misure in §4): il meccanismo della
  fase 13 salta il modello che non parte e lo dichiara nel log; la corsa
  non muore. Se salta, si legge «non misurato», non si stima.
- **Il pin del commit.** Il kernel clona `github.com/SeraFRA/ddbb` e fa
  checkout del commit pinnato in testa a `kaggle_fase14.py`:
  **COMMIT e' `DA_PINNARE`**, e il lancio GPU si rifiuta di partire
  finche' quel commit non esiste su GitHub. La modalita'
  `DDBB_SOLO_PREFLIGHT=1` (solo locale, nessuna GPU) si ferma dopo la
  preflight verde e lo dichiara. Non si aggira: finche' il commit non e'
  pushato, il lancio e' bloccato e va detto all'umano.
- **La compliance del modello e' una variabile misurata, non data.**
  `ddbb-1tok` dipende dall'obbedienza all'istruzione «un token»: se la
  quota di query conformi e' bassa, quel braccio misura l'istruzione, non
  la forma della query — si pubblica la quota dai transcript e si legge
  di conseguenza. `ddbb-open` dipende dalla capacita' di comporre la
  chiave piena (il 3B della fase 13 lo faceva con conversione 99,0%).
- **Il riempimento k3 e' una politica dichiarata, non una proprieta' del
  motore**: tre query client-side (§2). Se il motore non torna 3 note per
  qualche task, il pacchetto resta corto e si conta; la preflight
  verifica la meccanica su un campione per famiglia e si ferma se
  diverge.
- **Cosa non si puo' verificare in locale**: le accuracy (serve la GPU),
  la compliance effettiva del modello, il tasso di rifiuto risultante.
  Si verificano in locale: sintassi, pyflakes, generazione del corpus e
  preflight (`DDBB_SOLO_PREFLIGHT=1`), e la meccanica dei bracci nuovi
  sul motore vero con `prova-fase14.py` (quanti campioni: nel rapporto di
  lavoro).

## 7. Criteri di lettura dei risultati (prima dei numeri)

- P1 verificata: la forma della query era il collo di bottiglia del
  braccio a tool su 1.5B, e la cura sta nel catalogo e nella lezione, non
  nel motore.
- P2 verificata: il rifiuto era indotto dal prompt da 1 nota; con 3 note
  il guardrail non scatta (o scatta molto meno) e il secondo righello
  sale sopra il valore del controllo.
- P3 falsificata: ne' `open` ne' la query a un token muovono l'1.5B di
  >= 5 punti con p < 0,05 — l'ipotesi della diagnosi e' smentita e il
  problema va cercato nella lettura del JSON dei risultati, non nella
  forma della query. Lo si scrivera' in coda al registro, come si e'
  fatto per H4 e H6 della fase 13.
- Ogni differenza sotto la soglia H5 si pubblica col suo numero e la
  parola «non rilevante»: il dato onesto anche quando smentisce l'idea.
- I due righelli si pubblicano sempre insieme: un braccio che sale col
  primo righello solo perche' i suoi rifiuti citano la gold non e' un
  braccio migliore.

---

## Registro datato (la storia non si riscrive)

(Nessuna voce: questo file e' committato prima della corsa. Le voci si
aggiungono in coda, con la data, senza ritoccare quanto sopra.)

**20 dicembre 2026 — la corsa e' fallita prima di iniziare: 0/7500
generazioni, un typo in un import differito.** I tre JSON di eval della
corsa Kaggle hanno `status=error` («No module named 'gbench.runners.eval_suite'»)
e nessuna generazione e' partita (0/7500: 500 task x 5 bracci x 3 modelli).
Causa radice: `banco/ddbb_fase14.py` importava `gbench.runners.eval_suite.base`
(SINGOLARE) dentro `_run_eval_suite`, mentre il modulo esiste solo al
PLURALE (`gbench/runners/eval_suites/base.py`, la forma che i plugin della
fase 13 usano). La preflight non l'ha intercettato perche' l'import e'
differito dentro una funzione: importare il modulo del plugin non lo fa
scattare. Fix: typo corretto e gate nuovo in preflight
(`strumenti/bench/controlla-import.py`, chiamato con l'interprete della
corsa) che risolve OGNI import del sorgente del plugin, differiti inclusi,
e fallisce se un modulo non esiste — visto ROSSO sul mutant fuori albero e
VERDE dopo il fix. **P1-P3 NON sono giudicate**: non esiste nessun numero
di questa corsa da leggere. Le soglie di §5 restano intatte e quanto
sopra non e' stato ritoccato. Il rilancio attende l'autorita' dell'umano
(push, pin del commit del fix, regen del notebook).

**20 dicembre 2026, 22:43 in Italia (21:43 UTC) — la corsa rifatta (versione
3, col fix dell'import) e' COMPLETE: 7500/7500 generazioni, e P1-P3 si
giudicano.** I tre JSON di eval hanno `status=success`, `failed_requests=0`,
2500 campioni ciascuno (0.5B, 1.5B, 3B: nessuno manca). Contratti verificati
sui dati PRIMA di leggere i numeri, con `strumenti/bench/fase14.py estrai`
che fallisce ad alta voce se qualcosa non torna: mapping `braccio =
source_sample_idx % 5` / `task = source_sample_idx // 5` verificato su OGNI
campione (0 violazioni su 7500), 500 gruppi completi con la stessa gold,
corpus riga per riga contro `verdetti/baseline-500.json` (0 violazioni:
prompt e gold di ogni campione), famiglie 167 password + 167 rinnovi + 166
contatti. Numeri pubblicati in BENCHMARK.md (§7, «Fase 14») SOLO col gate
verde: `fase14.py controlla` VERDE (119 misure, 0 divergenze), agganciato a
`verdetti.py controlla` in CI; il gate morde: su una COPIA dell'estratto fuori
dall'albero con un bit flippato esce ROSSO (exit 1, 8 divergenze).

**P1 VERIFICATA.** Su 1.5B `ddbb-open` raggiunge 96,2% (481/500) e `ddbb-1tok`
96,6% (483/500) col righello del banco: ENTRAMBE sopra la soglia del 95%
(475/500); il controllo `ddbb` era 79,0% (395/500). La forma della query era
il collo di bottiglia del braccio a tool su 1.5B.

**P2 VERIFICATA.** Con `ddbb-prefill-k3` su 1.5B: (a) tasso di rifiuto nei
task password 3/167 = 1,8% (pattern `verdetti.RIFIUTO`), sotto la soglia del
5% — il controllo `ddbb-prefill` era 142/167 = 85,0%; (b) accuracy col secondo
righello 95,0% (475/500, zero giusti-ma-rifiutati), sopra il 71,4% del
controllo. Il rifiuto era indotto dalla forma del prompt (1 nota), non dal
contenuto.

**P3 NON FALSIFICATA.** Entrambi i confronti accoppiati su 1.5B superano la
regola H5 nella direzione «batte»: `ddbb-open` vs `ddbb` 94/8 discordanti,
+17,2 punti, p esatto di McNemar 9,4e-20; `ddbb-1tok` vs `ddbb` 102/14,
+17,6 punti, p 1,1e-17. Poiche' almeno uno (qui: tutti e due) batteva `ddbb`
di >= 5 punti con p < 0,05, la condizione di falsificazione («nessuno dei
due») non scatta: l'ipotesi della forma dell'interazione resta in piedi.

**Note oneste, pubblicate coi numeri.** Il braccio controllo `ddbb-prefill`
riproduce la fase 13 BIT PER BIT su tutti e tre i modelli (0 bit diversi su
500 in correctness, rifiuto e giusto-ma-rifiutato); il braccio a tool `ddbb`
differisce di 4/500 bit di correctness su 0.5B e su 1.5B (0 su 3B):
non-determinismo del tool loop a temperatura 0, pubblicato invece che
nascosto. Le braccia nuove NON sono una cura universale: su 0.5B `ddbb-open`
perde 22,0 punti contro `ddbb` (18/128, p < 1e-10) e su 3B `ddbb-1tok` ne
perde 18,2 (10/101, p < 1e-10); su 0.5B `ddbb-prefill-k3` sta SOTTO il
controllo col secondo righello (79,0% contro 83,6%). Su 1.5B, che e' quello
che P1-P3 preregistravano, entrambi i bracci nuovi superano la soglia.

Le soglie di §5 non sono state ritoccate: quanto sopra si aggiunge in coda,
come da contratto del registro.
