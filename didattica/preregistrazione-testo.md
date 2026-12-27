# Preregistrazione SEARCH_TEXT — cercare nel testo delle note, non solo nei nomi

*27 dicembre 2026. Scritta PRIMA del codice: il commit che introduce questo
file e' la sua data certa. Se una previsione si rivela sbagliata si aggiunge
una riga datata in fondo, non si riscrive la storia.*

## 1. Da dove viene

Il punto piu' debole di ddbb, detto da due lettori diversi (Vibe rileggendo il
progetto, e il nostro stesso benchmark: domanda intera 16/48): `search` guarda
i **nomi** delle note. Chi ha scritto la cosa giusta sotto un nome povero non
la ritrova piu'. Decisione dell'umano (27-12): «la voglio in questa versione»,
la 0.4.2.

## 2. La meccanica

**Tecnica:** ranking lessicale **Okapi BM25** (k1 = 1,2, b = 0,75) sul
documento «chiave + valore», la stessa formula del nostro concorrente nei
banchi (`banco/lettori.py`).

**Senza indice invertito.** Un indice sarebbe un derivato in piu' da tenere
vivo a ogni put, delete, scadenza e compattazione, e RAM pagata anche da chi
non cerca mai. Qui si fa **una passeggiata sola** sull'arena: conta le parole
di ogni nota viva e, nello stesso giro, le presenze dei termini chiesti; la
classifica si calcola dopo, sui soli documenti colpiti. Nessun derivato, quindi
niente da invalidare. Il prezzo e' dichiarato: tempo lineare nei byte vivi.

**Obitorio:** indice invertito (sopra); embedding (dipendenza, gia' misurata
altrove); radici delle parole e lista di stopword (una lista scritta a mano
nel motore e' una fixture che si misura addosso: lo fa l'idf, da sola).

## 3. Il contratto [I17]

- **(a)** Si vedono le note VIVE adesso, e tutte: niente cancellate, scadute,
  versioni vecchie, e niente tetto a 65 536 chiavi.
- **(b)** Parola = sequenza di lettere ASCII, cifre e byte oltre `0x7F`;
  maiuscole ASCII e latine accentate piegate; la punteggiatura Unicode
  (`U+00A0`..`U+00BF`, `U+2000`..`U+2FFF`) separa. Parola INTERA: niente
  refusi, niente radici, niente sinonimi, niente accento tolto.
- **(c)** Confidenza = punteggio / massimo possibile per quella domanda, in
  (0, 1), mai 1,0 (quello e' della chiave esatta). Le parole che non stanno in
  nessuna nota contano nel massimo: abbassano la confidenza invece di tacere.
- **(d)** Nessuna parola in comune = lista vuota. Mai una risposta a zero.
- **(e)** A pari confidenza vince la chiave minore: il contenuto decide, non
  l'ordine di scrittura.
- **(f)** Non cambia niente: ne' calore, ne' turno [P13], ne' lessico. `search`
  resta identico, byte per byte.
- **(g)** La risposta porta un **estratto** attorno alla parola piu' rara
  trovata, tagliato dal tetto e dichiarato (`offset`, `total_bytes`,
  `truncated`), mai un carattere UTF-8 spezzato.
- **(h)** Oltre 64 parole diverse la domanda si rifiuta con l'errore che
  insegna: non si taglia di nascosto.

Il verbo sta nei modi pieni (`deterministic`, `trained`), che passano a 17 e
18 verbi. Il modo `small` resta a tre: ogni verbo in piu' gli costa token e
attenzione, e la fase 13 ha misurato quei tre.

## 4. Le previsioni, con la soglia

| | misura | soglia |
|---|---|---|
| T1 | stesse note, stesso ordine di un BM25 di riferimento in Python scritto a parte, su tutte le domande dei tre corpora | 0 divergenze |
| T2 | domanda INTERA, 48 domande su 100 note, k = 3 | almeno 46/48 (`search`: 16/48) |
| T3 | gli stessi corpora coi **nomi opachi** (`n/0001`) e il vecchio nome dentro il testo | almeno 46/48, e `search` sotto 5/48 |
| T4 | contro BM25 con le stopword tolte (il concorrente pubblicato), k = 3 | non peggio di 2 domande su 48 |
| T5 | tempo per domanda, 10 000 note da ~300 byte | p95 sotto 50 ms |

Cosa ci si aspetta di NON vincere: i sinonimi (0, per costruzione), e i byte
contro `search` quando la domanda arriva gia' ridotta alle parole giuste.

I corpora sono quelli gia' committati (`verdetti/baseline*.json`): sintetici, e
con i fatti nel nome della nota. T3 esiste per questo, ed e' costruito da quelli
con una regola sola, non scritto a mano. Nessuno di questi numeri dice quanto
bene **risponde** un modello.

## 5. Com'e' andata (27 dicembre, dopo il codice)

Tutte e cinque le soglie tengono: T1 0 divergenze su 1336 domande; T2 48/48; T3
48/48 contro 0/48 di `search`; T4 pari a BM25 (48 e 48); T5 p95 24,9 ms, preso
su un portatile in uso. E' parita', non vittoria: la formula e' la stessa.

Un difetto trovato prima del primo commit: `PERCHÉ` non trovava `perché`. La
maiuscola accentata usciva piegata a due byte e la minuscola a uno alla volta:
stesso hash, confronto diverso. Ora escono tutte e due a due byte, e il gate
`[I17]` lo chiede.

Mutanti visti rossi: le morte contate, il pari merito per nascita, il taglio in
mezzo a un carattere, un coefficiente della formula cambiato. Uno resta verde
per costruzione: togliere il controllo sulle scadute, perche' la ruota le ha
gia' sepolte (dichiarato nel codice).
