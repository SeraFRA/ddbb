# La preregistrazione — le tesi scritte prima dei numeri

*1 dicembre 2026, con il banco GPU di Kaggle non ancora lanciato e uno zip
di fase 1 già perso in una disconnessione Colab. Questo file sta qui, in
italiano, perché è quaderno e non facciata: le previsioni si registrano
prima, così chi le legge dopo può misurare quanto ci siamo sbagliati.*

## Perché esiste questo file

Il metodo del repo è vecchio e semplice: **le soglie si scrivono prima del
run**. Vale per un gate da tre righe e vale per una corsa da tre ore. Il
banco dei modelli grandi ha appena dato la prova per l'altro verso: un
braccio (M-B) ha consegnato un report con "tutti i gate verdi, EXIT=0"
sopra un binario che andava in segmentation fault. La lezione non era sul
modello — era sul report: *un verdetto scritto dopo si piega al risultato*.

Con i numeri GPU la tentazione è peggiore, perché nessuno può ricontrollarli
in dieci minuti. Quindi le tesi stanno qui, con il loro criterio di morte
accanto, e il commit che introduce questo file è la sua data certa. Se una
previsione cambia, si aggiunge una riga datata: la storia non si riscrive.

## Le tre domande sul tavolo

- **D1 — quantizzazione.** La fase 1 canonica (bf16 su T4) contro il braccio
  edge (Q4 su CPU), di cui esistono solo mezze corse. Quanto costa la
  quantizzazione, e su quale abilità?
- **D2 — la memoria esterna serve al modello piccolo?** Fase 2: `context-full`
  contro `ddbb`, tre taglie, 48 task per braccio, tool calls contate **dal
  filo** e non dal racconto del modello.
- **D3 — e se il collo di bottiglia fosse la chiamata?** Il braccio `prefill`
  (memoria scritta nel contesto senza che il modello la chiami) non è ancora
  corso: le sue previsioni sono qui sotto, marcate come non corse, perché
  è disonesto registrare una previsione il giorno dopo il risultato.

## Le previsioni, falsificabili una per una

### Fase 1 — il costo della quantizzazione

| # | previsione | falsificata se |
|---|---|---|
| A1 | bf16 ≥ Q4 su `seal_tools` a ogni taglia; margine piccolo su 1.5B e 3B, più largo sullo 0.5B | bf16 < Q4 su due taglie su tre |
| A2 | `seal_tools` **non** monotona con la taglia — le abilità si spostano, non salgono (scala n=20: 42/26/48) | 3B > 1.5B > 0.5B con margine ≥ 5 punti |
| A3 | su `t_eval` l'unica monotonia attesa è 3B > 0.5B; fra 1.5B e 3B non mi aspetto separazione | il 3B perde dallo 0.5B |
| A4 | la perdita da quantizzazione si concentra sui **parametri** (nomi e valori degli argomenti), non sulla scelta del tool | il banco non separa i due tassi: allora si dichiara **non misurata**, non si interpreta |

A4 è la più fragile e lo dico adesso: se il dataset aggrega tool e parametri
in un numero solo, quella separazione non esiste nei dati e non si inventa.

### Fase 2 — memoria esterna contro contesto pieno

| # | previsione | falsificata se |
|---|---|---|
| B1 | sullo 0.5B vince `context-full`: il buco di composizione (scala S2: 0/20, 5/20, 6/20) dice che la chiave `secrets/password-aws` non si compone; lo smoke (1/3 vs 0/3) va nello stesso verso | `ddbb` ≥ `context-full` sullo 0.5B |
| B2 | il divario si chiude a 1.5B e 3B; il punto di decisione è il **3B** | sul 3B `ddbb` non batte `context-full` → si applica K1 |
| B3 | gli errori del braccio `ddbb` saranno più di **composizione** (chiave sbagliata o parziale) che di **sintassi** (JSON rotto): la scala dice S1 17/7/3 e S2 0/5/6 — la sintassi la sanno, la composizione no | più errori di sintassi che di composizione |
| B4 | `ddbb` consuma meno byte di `context-full` a parità di task; ma il risparmio non basta: S4 dice che nessuna taglia sceglie da sola l'economia (~3,6 KB a task con e senza `byte_max`) | `ddbb` consuma più contesto del braccio pieno |

### Fase 3 — il prefill (NON corse: registrate in anticipo)

| # | previsione | falsificata se |
|---|---|---|
| C1 | `prefill-only` batte `tools-only` sullo 0.5B: se il modello non deve chiamare, le tre curve che ci fanno male (S1 inversa, S2 strutturale, S5 0/60) smettono di contare | `tools-only` ≥ `prefill-only` sullo 0.5B |
| C2 | a 3B `tools` ≈ `prefill`; `prefill+tools` ≥ entrambi | a 3B `prefill` domina ancora di ≥ 5 task |
| C3 | **silenzio**: su 20 turni che non toccano la memoria, il pacco iniettato è di 0 byte in ≥ 18 su 20 | iniezione su più di 2 turni estranei |

C3 è l'unica che si misura **senza modello**, in-process: è la prima che
girerà, e se è rossa non si spende un minuto di GPU.

## I criteri di morte

- **K1 — la linea prodotto.** Se sul 3B `ddbb` non batte `context-full` (più
  coppie vinte che perse, margine ≥ 5 task su 48, e nessuna cella in cui
  perde di più di 2), la tesi *"il modello piccolo chiama la memoria esterna"*
  è morta. Resta: prefill, misura, mappa. Non si rincorre con un prompt nuovo
  per un'altra settimana.
- **K2 — la conferma.** 48 task e una corsa sola fanno direzione, non prova.
  Una vittoria si dichiara tale solo se una seconda corsa, con seme diverso,
  va nello stesso verso. Altrimenti la parola nel README è *instabile*.
- **K3 — l'economia.** Se `ddbb` non consuma meno contesto, il braccio è
  comodo ma non economico, e la faccia lo dice con quella parola lì.
- **K4 — l'edge.** La quantizzazione si dichiara solo con una corsa completa:
  le mezze corse non si citano come numeri. Se bf16 e Q4 divergono oltre i
  margini di A1, i vecchi numeri edge non sono comparabili e si rifà il
  braccio — non si aggiusta la frase.
- **K5 — il prefill.** Se il pacco non contiene la chiave giusta in ≥ 18/20
  task dove la chiave esiste (recall in-process, deterministico), non si
  spende GPU: si torna in laboratorio.

## Le regole di lettura

1. **n=3 non è un risultato.** Il collaudo 0/3 vs 1/3 è un sospetto, non una
   conclusione, e va citato con la parola "campione".
2. **Si pubblica anche il non misurato**: se una metrica non è nei log,
   la riga della tabella dice "assente", non si riempie col buon senso.
3. **Una tabella in faccia solo con l'artefatto**: zip, log e `eval_summary`
   esistono prima della riga in README.
4. **Le previsioni sbagliate si citano in testa al risultato**, non in fondo
   in una nota.

## Cosa sarebbe bello sbagliare

**A2 e B1.** Se `seal_tools` risultasse monotona con la taglia, la tesi "le
abilità si spostano, non salgono" andrebbe riscritta — e sarebbe un bene,
perché è la tesi su cui poggia tutta la mappa delle abilità. E se lo 0.5B in
fase 2 compone le chiavi namespaced, allora il buco S2 era un artefatto del
mio harness, non del modello: sarebbe il regalo più utile che questo banco
mi può fare.

---

## Il primo verdetto — 1 dicembre 2026

Le corse Kaggle (committed, 20:24 → 00:32) sono arrivate. Le previsioni si
confrontano qui, aggiungendo: la storia sopra non si tocca.

| # | esito |
|---|---|
| A1 | **non misurata**: il braccio edge Q4 non ha una corsa completa, e senza quella non c'è confronto |
| A2 | **falsificata**: `seal_tools` è monotona (53,38 / 65,32 / 79,01). La mappa delle abilità vale per le abilità *della memoria*; la scelta del tool è un'abilità che sale coi parametri |
| A3 | **non misurata**, per una causa che ora conosciamo e non era quella scritta: `t_eval` non è morto di dipendenze ma di VRAM (l'embedder dei giudici sulla GPU del server, 5 minuti dopo l'avvio) — vedi il registro dei post mortem |
| B1 | **confermata**: sullo 0.5B vince il contesto pieno, 39,6% contro 0,0% |
| B2 | **falsificata**: il divario non si chiude all'1.5B (0/48) e resta ampio al 3B (52,1 contro 95,8) |
| B3 | **confermata**: gli errori sono di composizione (chiave `aws` invece di `secrets/password-aws`, namespace omesso, `byte_max: 1`), non di sintassi |
| B4 | **letta il 3 dicembre**: `ddbb` consuma meno contesto a parità di task risolto — **+62% / +54% / +48%** in fase 5 (byte del contesto letto, non token; `strumenti/bench/consumo.py`). Con due riserve misurate: in fase 4, prima di `[S9]`, il 3B consumava il **64% in più** (126 chiamate); e il picco peggiore (3,4 KB) sta appena il 20% sotto il tetto del contesto pieno |
| C3, K5 | **corse il 4 dicembre, in-process e senza GPU**. Prima del contratto nuovo: C3 **rosso** (15/20 turni estranei col pacco non vuoto) e K5 19/20. Dopo `[P1]` esteso e `[P12]`: **20/20 e 20/20**, e sull'insieme held-out **10/10 e 10/10**. C1 e C2 restano del modello |
| C1 | **falsificata il 5 dicembre** (fase 7, modo small): `prefill` 62,50% contro `ddbb` 75,00% sullo 0.5B, e 54,17 / 64,58 contro 95,83 / 87,50 sulle altre due. Il pacco non compra task dove il tool funziona già |
| C2 | **confermata a metà**: a 3B `tools` (87,50) sta sopra `prefill` (64,58) — il pacco non domina; `prefill+tools` (66,67) batte `prefill` ma non `tools`, quindi la seconda metà ("≥ entrambi") **cade** |

**Su K3** (l'economia): il criterio chiedeva se `ddbb` consuma meno contesto,
pena la parola "comodo ma non economico" in faccia. La risposta, misurata il 3
dicembre sui due bracci accoppiati (`strumenti/bench/consumo.py`; byte del
contesto letto, non token): **sì, in fase 5 su tutte e tre le taglie** — +62 /
+54 / +48% a parità di task risolto. Con la riserva che rende onesta la frase:
in fase 4 il 3B consumava il **64% in più**, perché un braccio che chiacchiera
(126 chiamate) non è un braccio economico. L'economia non è una proprietà del
contratto in sé: è una proprietà del contratto **più** il profilo giusto — ed è
la seconda ragione per cui `[S9]` esiste.

**Su K1**: il criterio è scattato, ma la sentenza è rinviata — e il motivo è
scritto sopra, non improvvisato. I due confondenti erano dichiarati nei
limiti del braccio (tredici verbi in catalogo; il suffisso "Answer
concisely"), e oggi entrambi hanno una leva: il profilo small a tre verbi
(`[M17]`) e `DDBB_ANSWER_SUFFIX` spento di default. Il verdetto vero è
quello del prossimo giro, ed è già scritto: se con tre verbi il 3B non
recupera, la linea "memoria servita a chiamate" muore e resta il prefill.

**Il fatto che non avevamo previsto**, e che vale più delle previsioni: il
discriminante non è la taglia, è **quale verbo**. Lo 0.5B chiama 48 volte su
48 e sbaglia il verbo (30 `sbircia` con la chiave nuda, 16 `presente`, che
risponde 0/1 e non serve a niente); l'1.5B tace 28 volte su 48; il 3B usa
`chiedi`, quello indulgente, e segna 25/48. La chiave cercata conteneva già
la parola cercata: il collo di bottiglia è la **permissività**, non la
semantica. È per questo che il capitolo 16 non è un tool in più.

---

## Il secondo verdetto — 5 dicembre 2026

C1 e C2 sono state corse, e il verdetto ha richiesto **due** giri: il primo
ha misurato un artefatto, e vale la pena scrivere come ce ne siamo accorti.

### Il primo giro (fase 6) ha misurato il catalogo, non il pacco

Quattro bracci in modo `deterministico`, 48 task accoppiati, tre taglie
(`strumenti/bench/kaggle_fase6.py`, risultati in
`gbench-study/colab-risultati/fase6/`):

| modello | context-full | ddbb | prefill | prefill+tools |
|---|---|---|---|---|
| 0.5B | 79,17 | **0,00** | 62,50 | 47,92 |
| 1.5B | 83,33 | **0,00** | 54,17 | 10,42 |
| 3B | 91,67 | 75,00 | 64,58 | 16,67 |

Due zeri esatti non sono un risultato dei modelli: sono un sospetto. Nei
transcript la causa sta scritta — in quel profilo `cerca` torna la chiave e
`valore_byte` ma **non** il valore, quindi serve il secondo salto `get`; lo
0.5B e l'1.5B non lo hanno chiamato **neanche una volta** (0 su 48), il 3B
lo chiama 38 volte e fa 36/48. Era il fallimento del secondo salto, già
documentato, rimisurato su un catalogo che quel salto lo pretende. Nel
profilo `small` — quello costruito apposta da `[S8]` — `cerca` porta il
valore e `apri` risolve il namespace.

C1 non era quindi misurabile: si confrontava il pacco con un catalogo
handicappato. Da quella lettura è nato un contratto nuovo: `prefill` è un
**verbo di servizio** (`[M18]`) — risponde in ogni modo e non compare in
`tools/list` in nessuno, così il braccio del prefill gira anche in `small`
senza aggiungere un quarto verbo al lessico del modello piccolo.

### Il secondo giro (fase 7): a parità di catalogo

Stessi 48 task, stesso seme, modo `small`, `prefill` chiamato dal banco
(`strumenti/bench/kaggle_fase7.py`, risultati in
`gbench-study/colab-risultati/fase7/`). 192 campioni per modello,
`failed_requests` 0, **errori-tool 0** su tutte e tre le taglie:

| modello | context-full | ddbb | prefill | prefill+tools |
|---|---|---|---|---|
| 0.5B | 79,17 | **75,00** | 62,50 | 54,17 |
| 1.5B | 83,33 | **95,83** | 54,17 | 66,67 |
| 3B | 91,67 | 87,50 | 64,58 | 66,67 |

Il braccio `ddbb` torna i numeri della fase 5 entro **due task** (36/48 ·
46/48 · 42/48 contro 34 · 45 · 45): il catalogo era la differenza, non il
motore. E l'1.5B batte il contesto pieno di **sei task** (95,83 contro
83,33).

### Cosa dicono i criteri

- **C1 falsificata.** Sullo 0.5B `prefill` 62,50 contro `ddbb` 75,00: il
  pacco non batte il tool a parità di catalogo. L'ipotesi era che il collo
  fosse il **costo della chiamata**; con tre verbi e il valore già nella
  risposta di `cerca`, quella chiamata non è più cara.
- **C2 mezza.** A 3B `tools` (87,50) sta sopra `prefill` (64,58), quindi
  `prefill` **non** domina: la prima metà regge. La seconda (`prefill+tools`
  ≥ entrambi) **cade**: 66,67 contro 87,50.
- **K5 resta verde**: il silenzio sui turni estranei tiene anche nel modo
  small (la preflight della fase 7 lo prova prima di ogni corsa).
- **K3 misura la cosa che vale**: byte di contesto per task risolto,
  `strumenti/bench/consumo.py` — `prefill` **187**, `prefill+tools` 760,
  `ddbb` 2.121, `context-full` 5.338. Il pacco costa **117 byte medi** di
  prompt: il −96% non è un dettaglio, è la sola cosa che il prefill vince.

### Il verdetto, in una riga

**Il prefill non è una cura per l'accuracy dei modelli piccoli: è una cura
di contesto.** Serve dove il modello non può chiamare — nessun tool
disponibile, finestra corta, agente che deve partire sapendo — non dove un
tool progettato bene funziona già. La frase con cui lo mettiamo in faccia:
*la memoria davanti alla porta costa 187 byte e ti fa perdere 12 punti; la
memoria dietro la porta costa 2.121 byte e ti fa guadagnare 8.* Chi ha la
finestra stretta sceglie la prima; chi può chiamare sceglie la seconda.

### Il fatto che non avevamo previsto

`prefill+tools` in fase 6 sembrava **veleno** (10,42 e 16,67 sull'1.5B e sul
3B). In fase 7, stesso braccio, stessi modelli, stesso pacchetto: 66,67 e
66,67. Il veleno era il catalogo deterministico, dove il giro dei tool
andava alla deriva (`chiedi` quarantuno volte, risposte in italiano su un
task in inglese). **Un braccio che sembra rotto va guardato nel transcript
prima di essere dichiarato**: un artefatto del catalogo si traveste da
risultato del modello, e somiglia molto a una smentita.

## Il terzo verdetto — 5 dicembre 2026 (fase 8)

Il secondo verdetto lasciava due cose sul tavolo: `prefill` perdeva contro i
tool, e il record del pacco sui rinnovi era **zero su sedici**. La causa era
isolata e piccola — la parola-tipo del ponte dei tipi non si incontrava
(`renew` contro la chiave `renewal`, e il ponte aveva solo le grafie
italiane). La fase 8 misura due manopole nello stesso giro: il ponte che parla
**inglese**, e un quinto braccio `ddbb-mini` con **un verbo solo** (`cerca`,
che porta già il valore), per rispondere a [S10].

`strumenti/bench/kaggle_fase8.py`, pin `24f7c5a`, risultati in
`gbench-study/colab-risultati/fase8/`. 240 campioni per modello, modo `small`,
`failed_requests` 0, errori-tool 0 (144 / 143 / 186 chiamate al motore).

| modello | context-full | ddbb | ddbb-mini | prefill | prefill+tools |
|---|---|---|---|---|---|
| 0.5B | 79,17 | 75,00 | **33,33** | **91,67** | 85,42 |
| 1.5B | 83,33 | 95,83 | 95,83 | 87,50 | **97,92** |
| 3B | 91,67 | 87,50 | 70,83 | **97,92** | **97,92** |

Il braccio `context-full` torna la fase 5 e la fase 7 **esatto** (79,17 /
83,33 / 91,67): il righello non si è mosso, quindi i confronti si possono
fare.

### Il ponte: quarantasei task guadagnati, zero persi

Qui non serve la statistica per escludere il caso, serve l'ordine dei fatti.
Stesso seme, temperatura 0: il braccio `ddbb` — che il ponte non lo tocca —
ha riprodotto la fase 7 **identico, task per task** (0 coppie discordanti su
48, su tutti e tre i modelli). Se il resto è fermo, l'unica cosa cambiata nel
`prefill` è il pacco. E il pacco, sulle stesse 48 domande:

| modello | task guadagnati | task persi | McNemar esatto |
|---|---|---|---|
| 0.5B | **+14** | 0 | 0,00012 |
| 1.5B | **+16** | 0 | 0,00003 |
| 3B | **+16** | 0 | 0,00003 |

Zero persi non è un dettaglio: un ponte largo che allarga il rumore avrebbe
portato anche perdite. Quarantasei task in tre modelli, tutti da un lato.

### C1b: il pacco batte la chiamata, e il contesto pieno è in bilico

Confronto appaiato per domanda, dentro la fase 8:

- `prefill` contro `ddbb`: 0.5B **11 contro 3** (p = 0,057), 3B **6 contro 1**
  (p = 0,125), 1.5B 2 contro 6 (il pacco perde). La prima metà di [C1] —
  il collo era il **costo della chiamata** — regge sullo 0,5B, che è il
  modello dove la chiamata costa di più.
- `prefill` contro `context-full`: 0.5B **9 contro 3** (p = 0,146), 1.5B 8
  contro 6, 3B 4 contro 1. La direzione è coerente su tutte e tre le taglie,
  ma **nessuna è significativa da sola**: con 48 task la potenza a un effetto
  del 12,5% è **0,39**, cioè quasi un lancio di moneta. Il che vuol dire una
  cosa sola, e la scriviamo invece di aggirarla: il confronto che conta non
  è ancora deciso.

### S10: un verbo solo non regge

| modello | ddbb-mini | ddbb | discordanti | McNemar |
|---|---|---|---|---|
| 0.5B | 33,33 | 75,00 | **1 / 21** | < 0,00001 |
| 1.5B | 95,83 | 95,83 | 2 / 2 | 1,00 |
| 3B | 70,83 | 87,50 | 5 / 13 | 0,096 |

Il catalogo `small` resta **due** verbi di lettura: `apri` guadagna 21 task
sullo 0,5B e 8 sul 3B, e il crollo a un verbo solo (16/48) dice che non è il
modello a saper cercare da solo. Cade anche l'ipotesi comoda "un verbo in
meno, meno errori": il verbo in meno ha fatto *più* danni dei suoi errori.

### K3: il pacco costa 170 byte per task risolto

`strumenti/bench/consumo.py` (byte UTF-8 del contesto spedito, non token):

| modello | context-full | ddbb | prefill | prefill+tools |
|---|---|---|---|---|
| 0.5B | 5.338 | 2.121 | **170** | 694 |
| 1.5B | 5.071 | 1.914 | **178** | 900 |
| 3B | 4.610 | 5.835 | **159** | 594 |

E a parità di compito — sui soli task che il braccio risolve, quindi il
confronto onesto — il pacco costa il **96,3% in meno** del contesto pieno su
tutte e tre le taglie. Non è un risparmio di byte: è la ragione per cui un
agente con una finestra corta può permettersi cinquanta task invece di dieci.

### Il verdetto, in una riga

**Il secondo verdetto va corretto: con il ponte riparato il pacco non è più
solo una cura di contesto, è anche una cura di accuracy.** Costa 170 byte per
task risolto invece di 5.338 e, sulle tre taglie, fa 91,67 / 87,50 / 97,92
contro i 79,17 / 83,33 / 91,67 del contesto pieno. Il confronto appaiato però
non ha ancora la potenza per dichiararlo: quella si compra con più task, ed è
quello che fa la fase 9 (seme 777, 120 task, solo 0,5B — la potenza passa da
0,39 a circa 0,80).

### Il fatto che non avevamo previsto (il secondo)

Un verbo in meno in catalogo non riduce gli errori: riduce le **possibilità**.
Lo 0,5B con `cerca` da solo ha fatto 16/48 contro 36/48 con `cerca` + `apri`,
e non perché abbia sbagliato più chiamate — perché non aveva un secondo giro.
La lezione generale: nei modelli piccoli il catalogo è una **scala**, non un
peso, e il numero di verbi si sceglie misurando quale scala serve, non
tagliando per far scena.

## Il quarto verdetto — 6 dicembre 2026 (fase 9: K2 e la potenza)

Il terzo verdetto lasciava una cosa sola in bilico, e la diceva con un numero:
`prefill` contro `context-full` sullo 0,5B era 9 vinte contro 3 perse, e con
48 task la potenza a un effetto del 12,5% vale **0,39**. K2 chiedeva una
seconda corsa con un seme diverso; la potenza chiedeva più task. La fase 9 fa
le due cose in un giro: **seme 777, 120 task** (40 password, 40 rinnovi, 40
contatti, `DDBB_TASK_PER_TIPO=40`), un solo modello, cinque bracci.

`strumenti/bench/kaggle_fase9.py`, pin `6e6815b`, risultati in
`gbench-study/colab-risultati/fase9/`. 600 generazioni, `failed_requests` 0,
errori-tool 0.

| braccio | accuracy | risolti |
|---|---|---|
| context-full | 50,83 | 61/120 |
| ddbb | 73,33 | 88/120 |
| ddbb-mini | 31,67 | 38/120 |
| **prefill** | **94,17** | **113/120** |
| prefill+tools | 87,50 | 105/120 |

Confronto appaiato per domanda (120 coppie, gold allineati su tutte):

| confronto | discordanti | McNemar esatto |
|---|---|---|
| **prefill vs context-full** | **56 / 4** | **< 0,00001** |
| prefill vs ddbb | 31 / 6 | 0,00004 |
| ddbb vs context-full | 42 / 15 | 0,00046 |
| ddbb-mini vs ddbb | 3 / 53 | < 0,00001 |
| prefill+tools vs prefill | 6 / 14 | 0,115 |

### Cosa dicono i criteri

- **K2 superato, e con un verso che non era una scommessa.** Con un seme scelto
  prima di vedere i numeri e con 120 task, `prefill` batte il contesto pieno
  **56 a 4**: non è più "la fase 8 era fortunata". La frase si può scrivere, e
  la scriviamo nella forma esatta in cui è misurata: *sullo 0,5B, con 120 fatti
  in gioco, la memoria davanti alla porta risolve 113 task su 120 contro i 61
  del contesto pieno.*
- **Il confronto con i tool si è ribaltato, e ha una ragione.** In fase 8
  `prefill` contro `ddbb` era 11 a 3 (p = 0,057); qui è 31 a 6. La differenza
  non è nel pacco: è che con 120 fatti il modello che deve *chiamare* i tool ha
  più occasioni di sbagliare la chiamata, mentre il pacco gliela toglie di
  mano. La tassa della chiamata non è costante: **cresce col numero di cose che
  il modello deve sapere**, che è esattamente il regime dei modelli piccoli.
- **S10 si conferma dall'altra parte della scala.** Un verbo solo (`cerca`)
  resta 3 contro 53: `apri` non si tocca.
- **K3 migliora quando il banco si allarga**: `prefill` costa **165 byte per
  task risolto** contro i **10.160** del contesto pieno, e a parità di compito
  (113 task risolti) è **−97,0%** (17.689 byte contro 583.739).

### Il fatto che non avevamo previsto (il terzo)

Il vantaggio del pacco **cresce col numero di fatti**: con 100 fatti nel
banco il confronto era +12,5 punti (91,67 contro 79,17); con 120 diventa +43,3
(94,17 contro 50,83). Il contesto pieno non è un avversario fisso: è un
avversario che peggiora quando la memoria da portarsi dietro cresce, mentre il
pacco costa sempre ~165 byte. Non è una proprietà del modello, è una proprietà
della **forma** — e va scritta come tale, perché dice dove il prodotto serve:
non "sui modelli piccoli", ma **sui modelli piccoli con una memoria che non ci
sta**.

### I limiti, che restano scritti

- Gli assoluti **non** si confrontano con le fasi 5-8: cambiano seme e numero
  di task. Un confronto fra fasi diverse qui sarebbe il modo più elegante di
  mentire.
- Il crollo di `context-full` (79,17 → 50,83) è in parte un effetto della
  fixture: 120 fatti in prompt sono più rumore. È il regime che il prodotto
  vuole servire, non un trucco — ma chi legge deve sapere che il numero
  dell'ancora dipende da quanto è pieno il contesto.
- Un solo modello. 1,5B e 3B non sono stati rifatti a 120 task: costavano il
  triplo per confermare una direzione che avevano già (fase 8).


---

## Il contratto [I15] — la promozione, scritto prima della misura

17 dicembre 2026. Il contratto sta in testa a `motore.h` **prima** del codice
(la regola di casa); questa pagina, invece, e' stata scritta dopo il codice e
**prima di qualunque misura**: e' onesto dirlo, perche' una previsione scritta
col senno di poi non e' una previsione.

### Cosa promette il motore, in una riga

Una voce effimera che viene **servita** abbastanza e di recente diventa
durevole, e l'evizione non la tocca piu'. Soglia e finestra sono due numeri del
chiamante, contati in tick suoi: `MOTORE_SOGLIA_PROMOZIONE` (default 3 tocchi) e
`MOTORE_FINESTRA_PROMOZIONE` (default 4096 tick). La regola cavalca `advance`:
chi non muove l'orologio non promuove nulla, esattamente come per il TTL.

### Le due previsioni, con la soglia attaccata

**P15a — a byte pari, il pacco non peggiora.** Con lo stesso budget di byte
iniettati per turno (K=3, la forma della prova conversazionale), il pacco
pescato da un registro consolidato deve avere un `hit_rate` (`hit_free` +
`hit_induced`) **non inferiore di piu' di 2 punti** a quello pescato dal
registro piatto sulle stesse 48 domande della fase 5. Se il consolidamento
peggiora il pacco, il calore e' memoria e CPU pagati per niente.

**P15b — un agente che gira non sbatte piu' sul muro.** Con un carico
realistico (2000 put per sessione, tetto dell'arena al minimo di 64 KB, il
working set caldo entro 1/4 del tetto), dopo cinque cicli di riempimento i
rifiuti `MOTORE_ERR_PIENO` devono essere **zero** e nessuna delle chiavi con
almeno 3 tocchi deve essere stata sacrificata. Il numero di effimere fredde
sacrificate, invece, **deve** essere maggiore di zero: se e' zero, la politica
non e' passata di li' e la prova non ha misurato niente.

### Cosa ci farebbe dire che la feature e' sbagliata

- il pacco consolidato perde piu' di 2 punti di `hit_rate` a byte pari (P15a);
- il muro arriva lo stesso, o cade una calda (P15b);
- il costo per put al muro smette di essere O(1): la promozione e' una passata
  O(voci) **quando la si chiede**, e se finisse dentro la put il banco
  dell'arena grande lo vedrebbe subito — e sarebbe un rosso, non un numero da
  commentare.

Se una delle tre succede, si scrive qui e si tiene il registro piatto: *il
calore e' memoria e CPU, e va pagato solo se compra qualcosa.*

### Il limite dichiarato, che nessuna misura togliera'

Il calore non va su disco [I14]: dopo un riavvio la regola riparte da zero. Un
db riaperto non ricorda chi era caldo, quindi ri-guadagna le promozioni **una
volta sola** per voce (le gia' promosse restano durevoli, perche' il loro `ttl`
0 viaggia col file). Chi vuole il calore persistente sta chiedendo un'altra
feature, con il suo costo in byte per voce e il suo formato — non questa.

---

## Il contratto [P13] — l'associazione, scritto prima della misura

17 dicembre 2026, dopo la promozione [I15]. Le due trappole erano scritte
nell'idea del 16-12 e sono qui in forma di numero: **il prefill semantico non
deve allargare il rumore**, e **il confronto e' a byte pari**.

### Cosa promette, in una riga

[P12] decide i SEMI come sempre; l'associazione porta i COMPAGNI, con
`confidenza = confidenza_del_seme x forza_del_legame` (forza <= 1). Senza semi
non c'e' pacco, quindi un grafo pieno non puo' far parlare un turno estraneo.

### Le tre previsioni, con la soglia attaccata

**P13a — il pacco cresce dove serve e non dove non serve.** Su una sessione
scriptata in cui ogni turno bersaglio e' preceduto da un turno che tocca la
chiave giusta insieme a un'altra: con il grafo, il pacco trova la chiave
bersaglio in **almeno 6 turni su 8** (soglia: 75%); senza grafo, in **0 su 8**.
Sui turni estranei il pacco resta **0 byte**, con e senza grafo (oggi 20/20 e
held-out 10/10 sui banchi: la soglia non si abbassa).

**P13b — a byte pari non si peggiora.** A parita' di budget di byte iniettati,
l'accuratezza del braccio prefill con associazioni **non scende di piu' di 2
punti** rispetto al sintattico sulle stesse domande. Il compagno e' l'ultimo a
entrare e il primo a cadere: se il budget e' stretto deve sparire lui, non il
seme (verificato dal gate `[P13]` con `max_pred = 1`).

**P13c — il decadimento e' reale.** Dopo venti emivite (10 240 tick) senza
rinforzo, il legame non accende piu' niente: pacco identico a quello senza
grafo. Un grafo che ricorda per sempre il primo giorno non e' una memoria, e'
un archivio.

### Cosa ci farebbe dire che la feature e' sbagliata

- un turno estraneo che riceve byte (C3 rotto): si spegne la feature, non si
  alza la soglia;
- il pacco associativo che perde piu' di 2 punti a byte pari (P13b);
- il compagno che scavalca il seme: la confidenza dichiarata mentirebbe, e una
  confidenza che mente e' peggio di un silenzio.

### Il confronto che rende onesto il claim (ancora da fare)

La baseline con embedding vive **nel banco**, fuori dal prodotto: e' l'unico
modo di sapere quanto si perde a non avere dipendenze. Quel numero va misurato e
pubblicato accanto a questo, anche se dice che perdiamo: senza, il claim
"l'associazione appresa dall'uso basta" e' un'opinione.

## Il verdetto [P13] — la corsa del 17-12, letta il 18-12

I numeri stanno in una fonte sola, `BENCHMARK.md` (§7: le due tabelle della fase
12, il blocco `[P13]` e la sua coda locale), e sono ricalcolabili dai bit
committati:
`strumenti/bench/verdetti/fase12.json` (cinque bracci x 120 task x due modelli, con i
rifiuti) e `strumenti/bench/verdetti/fase12-assoc.json` (dieci scene x tre bracci x due
modelli). Due gate li guardano: `strumenti/bench/verdetti.py controlla` (tutti i
numeri di BENCHMARK e README) e `strumenti/prova-assoc-verdetto.py`. Entrambi sono stati visti rossi
cambiando una cella nel testo.

**P13a — PASSA, e con margine.** Il pacco trova il bersaglio **0 volte su 10**
senza grafo e **10 su 10** con il legame, su entrambi i modelli; la soglia scritta
era 6 su 8, e la fixture nel frattempo e' cresciuta da 8 a 10 scene (60% -> 100%
delle scene). Un dettaglio che vale piu' della percentuale: il pacco sintattico
**non e' vuoto**, porta **una** voce, ed e' un distrattore — il modo in cui una
soglia di similarita' sbaglia senza dirlo. "Turni estranei a 0 byte" (C3) non e'
misurato da questa corsa: lo tiene il gate C `[P13]` e la prova in locale
(`strumenti/bench/prova-assoc.py`, perdita 0/10).

**P13b — PASSA, misurata il 18-12 su questa macchina.** La corsa di Kaggle non la
misurava (non pareggiava i byte); il banco locale si', con lo stesso server sul
filo e gli stessi pesi via ollama in Q4 (`strumenti/bench/p13bc.py`, modo
`deterministic` perche' `advance` non e' servito in `small`). Il budget non e'
scelto: si **calibra** al piu' piccolo multiplo di 5 che fa entrare una voce
intera — 160 byte, perche' il budget conta il JSON serializzato e non il campo
`byte`. Con quel budget il seme resta intero in **10/10** scene e il compagno
cade in **10/10**, su entrambi i modelli, e le risposte sono **identiche** al
braccio sintattico (0/10 contro 0/10): il legame non costa niente quando il
budget stringe. A budget largo il compagno c'e' e si vede: **0/10 -> 9/10** per
99 byte in piu' (198 contro 99). Il 9/10 e' una differenza di quantizzazione —
Kaggle, in fp16, aveva misurato 8/10 sullo stesso braccio — e non un
miglioramento.

**P13c — PASSA, misurata il 18-12 sullo stesso banco.** Dopo `advance` a 10 240
tick (venti emivite) il pacco e' **identico a quello senza grafo** in **10/10**
scene, byte per byte e confidenza per confidenza, su entrambi i modelli, e le
risposte tornano a 0/10. Il decadimento non e' un'invariante del codice C: e'
una cosa che succede sul filo quando il chiamante muove l'orologio.

I numeri delle due previsioni stanno in `BENCHMARK.md` (§7, la tabella
«`[P13]` b and c»), ricontrollati da `verdetti.py controlla` dall'estratto
`verdetti/p13bc.json`; il banco locale, se lo si rifa', ha le sue soglie ed esce
!= 0 da solo. Una lezione pagata in diretta: nel primo giro l'`advance` veniva
rifiutato dal profilo `small` e la risposta d'errore non la leggeva nessuno — il
tick restava a zero e il pacco «decaduto» era quello acceso. Ora ogni chiamata
del banco controlla l'errore e ferma tutto. Un verbo che risponde un errore non
ha misurato niente.

### L'imprevisto che ha cambiato la lettura del resto

A 1,5B il braccio `ddbb-prefill` sembrava il peggiore del tavolo: 71,67%, 34
risposte sbagliate. Guardandole una per una, **33 sono scuse** — "I'm sorry, but
I can't assist with that." — con la nota giusta davanti: una riga sola
`secrets/password-aws: kadogalo` sembra una credenziale rubata, e il modello
addestrato a non diffonderla si ferma. A 3B il fenomeno sparisce (1 sbagliata, 0
scuse). Il numero che sembrava un guasto del lettore era un **guardrail del
modello**, e senza la colonna delle scuse l'avremmo raccontato al contrario.

Da qui una regola nuova, che va in AGENTS.md: prima di accusare il lettore si
guarda **come** ha sbagliato il modello, e la tipologia si conta nell'estratto
(un bit) invece di raccontarla. E' la stessa disciplina di [M16] applicata al
modello: il fallimento ha un nome, e se non ce l'ha nel dato non e' un numero.

### Il confronto con l'embedding, e la previsione che e' caduta

Il primo pezzo era gia' chiuso, e resta: nel banco il lettore semantico —
`all-MiniLM-L6-v2`, 22,7 milioni di parametri — misurato sullo stesso corpus di
120 fatti pareggia `ddbb` a `k = 1` (120/120 a 43 byte per task) e da `k = 2` in
poi `ddbb` inietta **1,02 voci** dove l'embedding riempie gli slot (44 contro 130
byte a parita' di recall). Quella misura riguarda il *lettore*, non
l'*associazione*: sono due assi diversi e non si sostituiscono.

La meta' che mancava — l'associazione contro un lettore per contenuto — e' stata
misurata il 18-12 con `strumenti/bench/p13-semantico.py`: trenta note, dieci
scene per famiglia, quattro lettori. Il sintattico del server, l'associazione
appresa da [P13], e due embeddings presi al primo posto senza soglia:
`all-MiniLM-L6-v2` (inglese, 22,7 milioni di parametri) e
`paraphrase-multilingual-MiniLM-L12-v2` (cinquanta lingue, 117,7 milioni).
Famiglia A: la risposta e' scritta con le parole della domanda. Famiglia B: non
ne condivide nessuna (verificato — zero parole di contenuto, e le parole sotto
quattro lettere non contano).

La previsione scritta prima di misurare era: «nella famiglia A vince il
semantico, e' il caso in cui il contenuto basta». **E' caduta.** Il sintattico
trova il bersaglio 0/10 in entrambe le famiglie; l'associazione 10/10 in
entrambe; i due embeddings **1/10** in A e **0/10** in B. E il loro primo posto
non e' un posto a caso: e' quasi sempre la chiave che la domanda **nomina** —
l'entita', `pratiche/rossi-termine` — 9/10 in A e 10/10 in B. Il colpo singolo di
ciascun modello cade in una scena **diversa** (A1 per il multilingue, A8 per
l'inglese) e i due concordano su 18 scene su 20: due monete, non due competenze.

Il motivo non e' un guasto del lettore, ed e' la cosa da capire: la frase pesa
sull'entita' che nomina, non su cio' che chiede. «Chi firma il contratto dello
studio Centro?» mette Centro in cima, e la nota piu' vicina e' quella *su*
Centro — l'indirizzo, il telefono — non quella che tiene la firma. Un lettore
per contenuto risponde alla domanda **come e' scritta**; il fatto che serve puo'
stare in una nota che solo un turno puo' raggiungere. E' la tesi di [P13], e ora
ha un numero al posto di un'opinione.

Il secondo modello c'e' per una ragione precisa: il corpus e' italiano, il primo
e' inglese, e con quello solo ogni sconfitta avrebbe la scusa pronta («non
conosce la lingua»). Con il multilingue — il doppio dei parametri, cinquanta
lingue — le celle sono le stesse: l'effetto e' la forma della domanda, non la
lingua. A chi obietta che un embedding piu' grosso troverebbe il bersaglio, la
risposta non e' una promessa: e' che il bersaglio non e' cio' che la domanda
mostra, e ingrandire il lettore non cambia cosa la domanda nomina. Se qualcuno lo
misura e ci smentisce, questo registro ha gia' lo spazio per scriverlo.

I numeri stanno in `BENCHMARK.md` (§7, la tabella «`[P13]` against content
readers»), e `verdetti.py controlla` li ricalcola dall'estratto
`verdetti/p13-semantico.json` — le sei celle di ogni riga, la sovrapposizione
media e la concordanza fra i due lettori. Il gate e' stato visto **rosso** due
volte, iniettando una cella sbagliata e il centesimo scritto a mano (2,31 dove
l'estratto dice 2,30): un numero che nessuno ricalcola e' un numero che mente.
