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
| C1, C2 | non corse: sono del modello, e la GPU si spende solo dopo i due cancelli qui sopra |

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
