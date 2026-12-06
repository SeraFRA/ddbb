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

Le immagini sono **generate con Gemini il 6 dicembre 2026** e poi adattate
qui sotto: la tavola con il logotipo e il suo avatar, e una card social
disegnata a parte (la seconda è più recente e migliore: la prima la
ricavavo da un pannello della tavola, stirandola). La licenza MIT di questo repository copre il **codice**, non il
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
| `ddbb-social-1280x640.png` | *social preview* di GitHub (Settings → Social preview) | la card 2:1, 693 KB, con la promessa scritta dentro |
| `tavola-2026-12-06.jpg` | **non tracciato** (`.gitignore`) | la tavola originale del generatore: la fonte di logo e avatar, 2,3 MB |
| `tavola-social-2026-12-06.jpg` | **non tracciato** (`.gitignore`) | la card social come è uscita dal generatore (2912×1440) |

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
3. il logotipo è il bounding box della banda del wordmark;
4. la card social è la sua generazione, 2912×1440: si tagliano 16 px per lato
   per arrivare a 2880×1440 (2:1 **esatto**) e poi si riduce a 1280×640. Mai
   stirarla: una card deformata si vede subito nelle lettere, e GitHub il
   2:1 se lo aspetta davvero.

L'osservazione che è costata un giro: il filtro delle guide cancellava anche
il bianco delle lettere, e il logotipo è uscito «vuoto» al primo tentativo.
Un filtro scritto sul colore va provato su **tutte** le cose che devono
sopravvivere, non solo su quella che si vuole togliere.

## Il marchio precedente (scartato, non archiviato)

Prima della carota c'era un'altra proposta: le lettere `d` e `b` con le
orecchie, quattro coniglietti di colori diversi, uno per lettera. L'idea era
che la differenza non è decorazione — ognuno dichiara il proprio colore
invece di fingere di essere identico agli altri.

È stata **scartata e rimossa**: alle taglie piccole le orecchie diventano
rumore e `dd`/`bb` non si distinguono più, che è il difetto peggiore per un
marchio che deve vivere in 32 pixel. Non resta il file, resta il motivo —
che è la parte che serve la prossima volta.

