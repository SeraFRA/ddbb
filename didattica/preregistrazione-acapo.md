# Preregistrazione: gli a capo che si leggono come una "n"

29-12-2026. Soglie scritte prima del codice; si approvano prima di cominciare.

## Il difetto

Il server risponde con un testo JSON, e in JSON l'a capo si scrive `\n`. Una nota con
`latte` e sotto `uova` arriva al modello come `latte\nuova`, e qualche volta il
modello ci legge "nuova" e riscrive la nota così. Dal vivo è successo in 2 scritture
su 53 (`preregistrazione-ponte.md`, §11). La nota resta giusta finché nessuno la
riscrive; poi l'errore è nella memoria, senza che nessuno se ne accorga.

## Che cosa si è provato prima di scegliere

Un server finto, fuori dal repo, con note di 15 righe, 10 delle quali cominciano con
una parola che diventa un'altra con una "n" davanti (uova, astro, umero, ostro...). Il
modello legge la nota, aggiunge una riga e la riscrive. È giusta solo se tutte le
righe sono identiche. Claude Haiku 5.5, da riga di comando.

| Forma della risposta | Chat giuste |
|---|---|
| oggi | 15 su 22 |
| una frase d'avviso nella descrizione del verbo | 0 su 16: quasi sempre riscrive `\n` alla lettera |
| `\u000a` al posto di `\n` | 26 su 36 |
| un elenco `lines` in più dentro il JSON | 4 su 6 |
| **il JSON di oggi e, dopo, il testo in chiaro** | **34 su 36** |
| le due cose insieme (`\u000a` e testo in chiaro) | 14 su 14 |
| solo il testo in chiaro, senza JSON | 14 su 14 |

Claude Opus 5.6: 5 su 5 oggi e 5 su 5 col testo in chiaro. Dal vivo ha sbagliato, ma
troppo di rado per misurarci un miglioramento.

**Vibe (Mistral Flash, senza ragionamento) non dà una risposta.** Da riga di comando è
lento e a volte non parte: in tutto 13 chat hanno scritto. Oggi 2 giuste su 4; col testo
in chiaro 1 su 3. Delle due sbagliate, una ha letto ancora le "n"; l'altra ha ricopiato
nella nota tutti e due i blocchi, che Vibe incolla senza a capo in mezzo. Il primo
errore il rimedio non l'ha tolto, il secondo è un modo nuovo di sbagliare.

"Solo il testo in chiaro" romperebbe chi legge il JSON. "Le due cose insieme" cambia
anche il primo blocco, e 14 chat non bastano a dire che sia meglio di 34 su 36.

## Che cosa si fa

Quando un verbo restituisce **una nota sola, intera e con almeno un a capo**, la
risposta porta due blocchi di testo: il primo è il JSON di oggi, byte per byte; il
secondo è la nota in chiaro, su righe sue anche se il client incolla i blocchi. Vale per
`get`, `describe`, `open` e per il rifiuto di una scrittura (-32003), che dà il testo su
cui unire. Il client Python legge solo il primo.

Non cambiano: le note di una riga, gli elenchi (`search`, `range`, `prefill`), le note
tagliate, il formato su disco.

**Il prezzo:** una nota di più righe occupa circa il doppio nel contesto della chat.
**Il limite:** chi copia una nota da un elenco non è protetto. E un client Python
vecchio con un server nuovo incolla i due blocchi e non riconosce più il JSON: le due
versioni si pubblicano insieme.

## Le soglie

| | Prova | Verde se | Per caso |
|---|---|---|---|
| A1 | 100 chat di Haiku sul server vero riparato, note trappola | al massimo 10 sbagliate | con l'errore di oggi (32%) meno di 1 su 10.000 |
| A2 | le stesse 100 note col server di oggi | almeno 20 sbagliate, o la prova non dice niente | |
| A3 | 40.000 richieste a caso, vecchio e nuovo server | primo blocco identico sempre; secondo presente solo quando deve, e uguale alla nota | nessuno: confronto esatto |
| A4 | client Python, interfaccia, gateway, ponte | leggono le stesse risposte di prima | nessuno: confronto esatto |
| A5 | tutti i banchi su Windows e Linux | verdi, e il banco nuovo rosso se si toglie o si guasta il secondo blocco | |
| A6 | Vibe col ragionamento acceso, 15 note col server di oggi e le stesse 15 riparate | le sbagliate non aumentano | debole: a parità di errore passa più di una volta su due |

Se A1 è rossa si prova "le due cose insieme" con la stessa soglia, una volta sola.
A6 dice solo che Vibe non peggiora: per dire che migliora servirebbero molte più chat.
Una chat che non parte o non scrive non conta, e si ripete.

## Esiti (29-12-2026, notte)

**A6 è rossa: la riparazione così non si pubblica.** Il codice è scritto e provato, ma
resta fuori dal repo finché non si decide.

| | Verde se | Misurato | |
|---|---|---|---|
| A1 | al massimo 10 sbagliate su 100 | 6 | verde |
| A2 | almeno 20 sbagliate su 100 | 25 | verde |
| A3 | nessuna differenza | 40.000 risposte, primo blocco sempre identico; 2.841 secondi blocchi, tutti giusti | verde |
| A4 | leggono come prima | client Python, vocabolario del filo, gateway, ponte: verdi; l'interfaccia compila e legge il primo blocco, ma non è stata aperta | verde |
| A5 | tutto verde, e il banco morde | Windows e Linux verdi; 8 guasti su 8 visti rossi | verde |
| A6 | le sbagliate non aumentano | **da 5 a 11 su 15** | **rossa** |

Sulle stesse 100 note di Haiku: 20 sbagliate solo prima, 1 solo dopo. Su quelle di Vibe:
2 solo prima, 8 solo dopo. Ventuno chat di Vibe su 30 sono state chiuse a 200 secondi, e
conta la nota com'era in quel momento: qualcuna forse si sarebbe corretta da sola.

**Perché Vibe peggiora.** Vibe non legge la risposta: scrive un programma che chiama il
verbo. Se la risposta è un solo blocco JSON il programma riceve un oggetto e prende
`value`. Con due blocchi Vibe li incolla, il risultato non è più JSON, il programma
riceve un testo e lo ricopia tutto nella nota. Le "n" in effetti spariscono (da 4 chat a
0), ma al loro posto c'è un guasto peggiore. È lo stesso difetto previsto per il client
Python vecchio, e andava previsto anche qui.

**Guasti della prova, non del server.** Due banchi sono caduti una volta sul limite di
tempo mentre il PC era lento, e rifatti da soli sono verdi. Il primo giro di Vibe è
stato buttato: lo script restava appeso. I notebook vecchi di Kaggle uniscono i blocchi
come il client vecchio; sono un archivio e non si toccano.

**La proposta, da approvare con soglie sue:** il secondo blocco solo a chi si presenta
come `claude-code` all'apertura (il nome è verificato). Vibe, il client Python e tutti
gli altri ricevono la risposta di oggi, byte per byte.

## Secondo giro: solo a Claude Code (soglie approvate da fra il 29-12-2026, prima del codice)

Il secondo blocco parte solo se all'apertura (`initialize`) il cliente si presenta col
nome `claude-code`. Chi ha un altro nome, o nessuno, riceve la risposta di oggi. L'errore
che Vibe fa già adesso resta.

| | Cosa | Verde se |
|---|---|---|
| B1 | 100 chat di Haiku sulle note trappola di A1 | al massimo 10 sbagliate |
| B2 | 40.000 risposte a chi non è Claude Code, contro il server di oggi | identiche byte per byte |
| B3 | Claude e Vibe insieme sulla stessa lavagna, 1.000 letture a testa | ognuno riceve sempre la sua forma |
| B4 | banchi su Windows e Linux | tutti verdi, e rossi se si guasta la riparazione |

Gli altri agenti (Codex e simili) si provano uno per uno, con soglie loro: la lista dei
nomi si allunga solo dopo una misura.

### Esiti del secondo giro (29-12-2026)

| | Misurato | |
|---|---|---|
| B1 | 6 sbagliate su 100 (25 col server di prima, sulle stesse note) | verde |
| B2 | 40.512 risposte, 0 diverse: senza nome, `mistral-vibe`, `ddbb-python`, nei tre modi | verde |
| B3 | 1.000 e 1.000 giuste, col gateway ucciso 4 volte in mezzo (T14) | verde |
| B4 | ogni banco visto verde; 14 guasti su 14 visti rossi | verde |

**La nota su B4.** Al mattino i banchi con un limite di tempo cadevano, col codice nuovo
e con quello di prima. Non era il codice: Windows era in standby moderno dalle 02:14
alle 14:37. Con lo schermo spento i programmi continuano, ma fino a venti volte più
lenti. Rifatti a PC sveglio sono verdi: il ponte 7 prove su 7, `demo_mcp` coi controlli
di memoria su Linux 3 giri su 3.

**Il ponte.** Quando la lavagna riparte, la connessione nuova non sa chi è il cliente, e
Claude Code sarebbe tornato alla forma vecchia senza un segno. Ora il ponte ripete la sua
`initialize`. Senza, T14 dà 199 letture giuste su 1.000.

**Deciso scrivendo il codice, dopo le soglie:** la riga col secondo blocco non supera
64 KiB, perché Claude Code taglia le risposte lunghe; `peek` resta fuori, perché è
un'anteprima. I nomi veri sono stati letti dal filo: `claude-code` (dal terminale, e con
l'ambiente dell'app) e `mistral-vibe`.
