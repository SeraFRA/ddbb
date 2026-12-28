# Preregistrazione RECENTI — la nota del lavoro in corso, quando la finestra e' vuota

*28 dicembre 2026. Scritta PRIMA del codice e dei casi nuovi. **Approvata
dall'umano lo stesso giorno**, soglie e prefetch muto compresi. Il prefetch non
si tocca finche' la fase 1 non e' verde. Se una previsione si rivela
sbagliata si aggiunge una riga datata in fondo, non si riscrive la storia.*

## 1. In breve

L'idea arriva da wwrr (M8): proporre anche le note scritte per ultime e le piu'
lette, non solo quelle col nome simile. L'indizio e' forte, 89% contro 49%, ma
**prima di costruire abbiamo guardato che cosa farebbe risparmiare**, e l'idea
cambia forma:

- **non** quattro note recenti a ogni messaggio;
- **una** nota sola, l'ultima scritta, **intera**, e solo quando l'agente
  riparte da zero: all'inizio di una conversazione o dopo una compattazione.

Prima si osserva su casi nuovi, senza cambiare ddbb. Il codice si scrive solo se
le soglie sono verdi.

## 2. L'indizio, riletto

Stessi casi di M8 (`docs/M8.md` di wwrr, commit `09b37e0`): messaggi veri a Vibe,
memoria ricostruita com'era. Tutto cio' che segue e' **esplorazione su casi gia'
visti**: serve a scegliere, non dimostra niente.

| 4 note proposte | tutti (65) | con 20 note o piu' (38) |
|---|---|---|
| le scritte piu' di recente | 89,2% | 84,2% |
| le piu' lette | 83,1% | 76,3% |
| prefetch di oggi | 49,2% | 47,4% |
| a sorte | 41,1% | 19,9% |

Quattro cose che la tabella non dice:

1. **I messaggi in cui serve una nota sono pochi.** Su 411 messaggi con una
   memoria non vuota, solo 65 (16%) sono seguiti da un'apertura. La tabella conta
   solo quelli.
2. **Meta' delle aperture riguarda note gia' in vista**: 53 su 108 erano gia'
   state lette o scritte nella stessa conversazione, dopo l'ultima
   compattazione. Riproporle aggiunge testo e basta.
3. **Le note sono lunghe**: 1,8 KB in mediana. L'hook di oggi ha 700 byte. Con
   quattro note divise in 700 byte le aperture evitate sarebbero **zero su 108**:
   l'agente vedrebbe l'inizio e aprirebbe la nota lo stesso.
4. **Il bisogno si concentra dove la finestra e' vuota.** Dopo un inizio o una
   compattazione segue un'apertura 17 volte su 43 (40%), contro il 16% generale.

Il conto di una nota sola, l'ultima scritta che non e' gia' in vista, intera
fino a 3000 byte:

| quando | proposte | aperture evitate | testo aggiunto |
|---|---|---|---|
| a ogni messaggio | 383 | 15 | 660 KB |
| solo a finestra vuota | 43 | 10 | 90 KB |

Due terzi del risparmio con un settimo del testo.

Nelle 43 finestre vuote la **prima** nota proposta e' fra quelle aperte:

| la prima nota | finestre | |
|---|---|---|
| l'ultima scritta | 15 | 34,9% |
| la piu' letta | 12 | 27,9% |
| la piu' simile per nome | 11 | 25,6% |
| a sorte | | 7,7% |

Fra l'ultima scritta e il nome la differenza **non e' dimostrata** (p = 0,22), e
con numeri cosi' piccoli non lo sarebbe nemmeno coi casi nuovi. Ma non sono
rivali: in 8 finestre su 43 l'ultima scritta e' stata aperta e **non** era fra le
4 trovate per nome. Quindi si **aggiunge**, non si sostituisce, e la domanda
giusta e': quanto aggiunge, e a che prezzo?

## 3. Fase 1: osservare, senza toccare ddbb

**I casi.** Finestre vuote nuove, nate dopo l'approvazione, nella cartella di
ddbb con Claude Code. Per ognuna: la memoria com'era, le note aperte prima del
messaggio successivo, l'ultima nota scritta. Si ricava tutto dalle trascrizioni.
Le finestre di Vibe, se ce ne sono, si pubblicano a parte.

**L'hook resta acceso ma muto.** Se mostrasse le sue note, l'agente non le
aprirebbe piu' e il confronto sarebbe truccato. Basta togliere `format: "hook"`
dalla configurazione locale: Claude Code scarta la risposta, e ddbb continua a
imparare le associazioni [P13].

**Quando si guarda.** Una volta sola, a **40 finestre con almeno 20 note vive**.
Se al 31 gennaio 2027 sono meno, si pubblicano i conteggi senza verdetto.

**Prima i controlli.** Se uno e' rosso, i risultati non si leggono.

| | Soglia |
|---|---|
| **C1** | Almeno 40 finestre |
| **C2** | La memoria ricostruita alla fine coincide con quella vera per almeno il 95% delle chiavi |
| **C3** | Una nota presa a sorte, 200 volte, indovina quanto dice il calcolo esatto, scarto massimo 2 punti |

Il **caso** si calcola finestra per finestra (note aperte diviso note vive),
prima di aprire i risultati. E' l'errore di M8 da non ripetere: la' in 11 casi su
65 le note vive erano al massimo 4, e proporne 4 indovinava sempre.

**Poi i risultati.**

| | Soglia | Che cosa vuol dire | Indizio |
|---|---|---|---|
| **V1** | in almeno il **25%** delle finestre l'agente apre una nota che esisteva gia' | il bisogno c'e' | 40% |
| **V2** | l'ultima scritta e' fra le aperte in almeno il **20%** delle finestre, e almeno **3 volte** il caso, p < 0,01 contro il caso | la scelta e' giusta | 35%, caso 8% |
| **V3** | in almeno il **10%** delle finestre e' stata aperta e **non** e' fra le 4 per nome | aggiunge al prefetch di oggi | 19% |
| **V4** | al massimo **12 KB** mostrati per ogni apertura evitata, tetto 3000 byte a nota | il prezzo e' accettabile | 8 KB |

L'agente apre comunque da solo: un verde fa risparmiare **una chiamata e un
giro**, non porta un'informazione che mancava. Lo diremo cosi'.

**La previsione:** V1 rossa. Claude Code, dopo una compattazione, riceve gia' un
riassunto del lavoro, e in questa cartella finora ha aperto pochissime note.
V2 e V3 verdi se V1 regge; V4 in bilico.

| Esito | Passo |
|---|---|
| tutte verdi | fase 2 |
| V1 rossa | si chiude: a Claude Code non serve, e si scrive nell'obitorio |
| V2 o V3 rossa | si chiude: l'ultima scritta non e' la nota giusta |
| V4 rossa | si riprova a tavolino con un tetto piu' basso, su casi nuovi |

## 4. Fase 2: la meccanica, solo se la fase 1 e' verde

**Il nome della tecnica:** *recency*, la localita' temporale delle cache (LRU),
applicata alle scritture. Una passeggiata sola, la stessa del prefetch di oggi.

**L'ostacolo.** Oggi ddbb **non sa quale nota e' la piu' recente**. Ogni voce
porta il tick di nascita (`nato`), ma il server MCP parte sempre da tick 1 e
nessuno lo fa avanzare, quindi quasi tutte le note hanno lo stesso. L'ordine
nell'arena non basta: la compattazione riordina per chiave [I7]. Si propone di
far avanzare l'orologio di **un tick a ogni finestra vuota**. Il formato su disco
non cambia, `nato` c'e' gia'. **Prezzo:** le scadenze (`ttl`) comincerebbero a
contare le finestre, dove oggi non scadono mai; per le note senza scadenza non
cambia niente. Le note gia' scritte restano a pari merito finche' non si
riscrivono.

**Il contratto [P17]:**

- **(a)** Quando la finestra e' vuota lo dice **chi chiama**, con un argomento. Il
  server lo deduce da solo in un caso: il primo `prefill` dopo l'avvio.
- **(b)** Una nota sola, viva adesso, col `nato` piu' alto. A pari merito vince la
  chiave minore, come in [I16].
- **(c)** Intera fino al tetto; oltre, l'inizio con `truncated` dichiarato.
- **(d)** Porta `"recent": true` e **nessuna confidenza**: non e' una somiglianza,
  e un numero inventato sarebbe una bugia.
- **(e)** Se e' gia' fra quelle per nome, non si ripete.
- **(f)** Fuori dalla finestra vuota la risposta resta identica byte per byte.

Ogni riga ha il suo gate, visto rosso su un mutante. Poi si misura dal vivo su
altre 40 finestre: la nota arriva intera almeno nel 50% dei casi, e l'agente la
riapre **meno della meta'** delle volte rispetto alla fase 1. Se la riapre
comunque, non e' servita, e si toglie.

## 5. L'obitorio

- **Quattro note a ogni messaggio**: piu' di otto volte su dieci sarebbe testo inutile
  (punti 1 e 2 qui sopra).
- **Le piu' lette**: i contatori vivono in RAM e si azzerano al riavvio [I14], e
  nelle finestre vuote l'indizio le da' sotto l'ultima scritta. Si pubblicano
  accanto, senza soglia.
- **Scegliere fra recente e nome con una regola imparata**: 43 casi non insegnano
  niente.

## 6. I limiti, prima dei numeri

- L'indizio e' quasi tutto **una sola conversazione, con un solo agente** che non
  e' Claude.
- La forma nuova (una nota, finestra vuota, 3000 byte) e' stata scelta guardando
  quei casi. Per questo i casi nuovi non si guardano finche' non sono 40.
- «Aperta» non vuol dire utile.
- La memoria ricostruita puo' sbagliare: M8 ha trovato conti che non tornano in un
  controllo su sei. C2 serve a questo.

**Riservatezza.** Trascrizioni e note restano sul PC. Nel repo, che e' pubblico,
entrano solo conteggi: mai messaggi, mai testi, mai nomi delle note.

## 7. Precisazioni del 28-12, dopo l'approvazione e prima dei dati

Le soglie non cambiano. Il programma e' `strumenti/osserva-ripartenze.py`: prima
di 40 ripartenze stampa solo quante sono, e rifiuta di mostrare i risultati.

**Il «prefetch di oggi» sono due cammini, e l'indizio usava il piu' largo.** wwrr
chiama la predizione senza la decisione relativa [P12], come l'hook di Vibe. Il
verbo `prefill`, che serve Claude Code, passa anche da [P12] e quasi sempre tace.
Rifatto il conto sugli stessi casi:

| | cammino largo | `prefill` |
|---|---|---|
| trova una nota aperta, tutti (65) | 49,2% | 15,4% |
| con 20 note o piu' (38) | 47,4% | 15,8% |
| finestre vuote (43): trova | 12 | 5 |
| finestre vuote: l'ultima scritta, aperta e non proposta | 8 | 11 |

**V3 si giudica sul cammino largo**, quello dell'indizio approvato: e' il piu'
severo con l'idea nuova. L'altro si pubblica accanto.

**Che cosa e' una ripartenza.** Comincia con una conversazione o con una
compattazione, e finisce al messaggio successivo o alla compattazione successiva.
Se dopo la compattazione l'agente aspetta, il messaggio che arriva e' il suo primo
e la ripartenza continua. Contano le prime 40 con almeno 20 note vive e col
connettore ddbb acceso: dove era spento non si poteva aprire niente. Quelle
escluse si contano.

**Un limite in piu'.** L'agente osservato sa dell'esperimento, perche' lavora in
questo repo. Non deve cambiare abitudini, ma non si puo' escludere.
