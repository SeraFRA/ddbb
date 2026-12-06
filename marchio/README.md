# Il marchio — la carota che è un cilindro

`ddbb` sono le iniziali di *database* raddoppiate, e le lettere `d` e `b`
sono una lo specchio dell'altra: la parola è un palindromo a specchio. Il
marchio non illustra il nome, lo **dice**: `dd` + `bb`, e in mezzo la cosa
stessa che il progetto è.

## Perché una carota

Perché una carota è **un cilindro di database travestito**: tre dischi
impilati con i puntini, come l'icona di sempre, ma con le foglie in cima.
E perché una carota mette **radici**, che è esattamente ciò che fa una
memoria durevole — e *root* è parola di database e di Unix insieme.

Non è decorazione: è la stessa regola del motore, applicata al disegno.
Quello che sembra un ortaggio è la struttura che contiene i dati.

**La carota da sola è il marchio alle taglie piccole** (avatar, favicon,
16–64 px), dove le orecchie delle lettere diventerebbero rumore e `dd`/`bb`
non si distinguerebbero più. Le lettere compaiono solo dove c'è spazio per
leggerle.

## Provenienza, dichiarata

La tavola è un'immagine **generata con Gemini il 6 dicembre 2026**, poi
ritagliata, ripulita dalle guide di costruzione e adattata agli asset qui
sotto. La licenza MIT di questo repository copre il **codice**, non il
marchio: chi vuole usare il logo per un fork lo chieda, e nel dubbio citi
il progetto. È la stessa regola di casa — i limiti si dichiarano — applicata
a un'immagine invece che a un'API.

## I file (il marchio attuale)

| file | dove vive | perché |
|---|---|---|
| `ddbb-avatar-512.png` | avatar della repo su GitHub, profilo | la carota da sola, fondo del marchio: leggibile a 32 px |
| `favicon-64.png`, `favicon-32.png` | favicon (sito, documenti) | le due taglie che servono davvero |
| `carota.png` | sorgente | la carota isolata, fondo trasparente, per comporre altro |
| `ddbb-logo-largo.png` | testata del README, presentazioni | `dd` + carota + `bb`: si legge da ~200 px in su |
| `ddbb-social-1280x640.png` | *social preview* di GitHub (Settings → Social preview) | la card 2:1 con la promessa scritta dentro |
| `tavola-2026-12-06.jpg` | **non tracciato** (`.gitignore`) | la tavola originale del generatore: la fonte, 2,3 MB, tenuta fuori dal repo |

Le misure: avatar 512×512, social 1280×640 (il formato che GitHub si aspetta),
logo largo 735×428. Tutto PNG tranne la tavola.

## Come si rifà

Dalla tavola (`marchio/tavola-2026-12-06.jpg`, che non sta nel repo:
2,3 MB di fonte per 700 KB di asset non si tracciano), con tre passi
che sono anche i tre controlli:

1. le guide di costruzione della tavola sono grigio-blu desaturate di
   luminosità media: si cancellano **solo quelle** (saturazione bassa e
   luminosità fra 40 e 150), mai il bianco delle lettere (~240);
2. la carota è il più grande oggetto connesso non-fondo nella sua finestra:
   così non entrano le lettere vicine né i trattini delle guide;
3. il logotipo è il bounding box della banda del wordmark, e la card social
   si adatta all'aspect **vero** della tavola (che è più largo di 2:1:
   stirarla per arrivare a 1280×640 deformerebbe le lettere), riempiendo le
   bande con il bordo del contenuto.

L'osservazione che è costata un giro: il filtro delle guide cancellava anche
il bianco delle lettere, e il logotipo è uscito «vuoto» al primo tentativo.
Un filtro scritto sul colore va provato su **tutte** le cose che devono
sopravvivere, non solo su quella che si vuole togliere.

## Il marchio precedente (archiviato)

`ddbb.svg`, `ddbb-mono.svg`, `ddbb-quattro.svg`, `ddbb-512.png`,
`ddbb-quattro-1200.png`, `ddbb-quattro-1400.png` sono i **quattro
coniglietti candidi** proposti prima: le lettere con le orecchie, quattro
colori diversi, uno per lettera. L'idea era che la differenza non è
decorazione — ogni coniglietto dichiara il proprio colore invece di fingere
di essere identico agli altri — ma alle taglie piccole non reggeva, e la
carota dice una cosa più precisa: *questo è un database che mette radici*.

Restano qui perché una scelta scartata col motivo scritto vale quanto una
tenuta: se un giorno servisse un marchio a un colore solo, il coniglietto
mono è già pronto.
