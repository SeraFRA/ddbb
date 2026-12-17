# Il banco esterno: come si producono i numeri del README

Qui dentro c'e' il banco che ha misurato la memoria di lavoro di ddbb con
modelli veri (gBench, Qwen2.5 0.5B/1.5B/3B), non i banchi C del motore: quelli
vivono in `prove/`. La differenza conta, perche' questo banco non e' un gate —
e' una **corsa**, e una corsa produce un numero, non un verde.

Il motivo per cui questi file stanno nel repo: fino al 2-12-2026 vivevano solo
dentro `gbench-study/` (un clone del progetto gBench, **gitignored**) su una
macchina sola. Cioe': ogni numero del README era riproducibile solo finche'
quella cartella restava viva. I numeri pubblicati devono avere il codice che li
ha prodotti accanto, altrimenti sono racconto.

## Cosa c'e' dentro

| file | cos'e' | che numero ha prodotto |
|---|---|---|
| `kaggle_fase1.py` | fase 1: i modelli **nudi** su gBench standard (golden, `seal_tools`, `t_eval`), un server vLLM per modello | le baseline del README (context-full) |
| `kaggle_fase2.py` | fase 2: il braccio **memoria esterna** contro il contesto pieno, 48 task accoppiati, plug-in `banco/ddbb_memory.py` | il primo confronto: 0% / 0% / 52,1% |
| `kaggle_fase3.py` | fase 3: lo stesso confronto col profilo `small` (3 verbi) dichiarato dal log | 0% / 0% / 50,0% e la diagnosi che ha prodotto `[S8]` |
| `kaggle_fase4.py` | fase 4: la stessa griglia della fase 3 col contratto `[S8]` (la ricerca che porta il valore, l'apertura che risolve), pin al commit sotto misura | 35,42 / 64,58 / 85,42% col righello letterale; 45,83 / 89,58 / 91,67% con le date |
| `kaggle_fase5.py` | fase 5: identica alla 4, unica manopola il profilo `small` di `[S9]` | 62,50 / 66,67 / 66,67% letterale (errori `modo` da 49 a 0); 70,83 / 93,75 / 93,75% con le date |
| `ripunteggia.py` | rilegge i result **gia' salvati** e rifa' il conto con le date in qualunque grafia (il righello sta in `banco/righello.py`, una fonte sola); un test del segno per **ogni** braccio contro il contesto pieno | accanto ai punteggi ufficiali: e' il secondo righello pubblicato |
| `consumo.py` | B1/K3: i byte di contesto letti dai bracci (prompt + ogni giro, rispedito come lo fattura un'API), per task e **a parita' di task risolto**, una riga per braccio | +62 / +54 / +48% di risparmio in fase 5; il 3B di fase 4 costava il 64% in piu' |
| `baseline.py` | il confronto che mancava: la stessa memoria e le stesse 48 domande date a quattro lettori — `dump` (contesto pieno), `bm25` scritto a mano, `fts5` di SQLite, `ddbb` sul filo vero con `search` — e si contano solo i byte che ognuno deve iniettare per portare la verita' davanti al modello. `--estrai` scrive l'estratto (corpus, domande, un bit e i byte per task), `--da-estratto --confronta` rifa' il giro senza il grezzo e confronta byte per byte | a parita' di recall: 45 byte per task contro 111 di BM25/FTS5 (k=3), e 48/48 con una entry sola dove l'indice lessicale ne chiede 2,7 |
| `bracci.py` | **l'accoppiamento** campione -> braccio: quanti bracci (G) si deriva dalle categorie presenti nei result, il task k occupa i campioni `k*G .. (k+1)*G-1`, e un gruppo con categorie ripetute e' un errore dichiarato (EXIT != 0). Due bracci in fase 4 e 5, quattro in fase 6, stesso comando | nessun numero suo: e' il metro con cui gli altri due accoppiano |
| `costruisci-kernel.py` | impacchetta un copione in un kernel Kaggle (`... fase3` per la vecchia, default fase4) | le metadata che Kaggle vuole accanto |
| `kernel-fase4/` | il notebook e la metadata generati, pronti per `kaggle kernels push -p` | idem |
| `NOTA-AMBIENTE.md` | il racconto d'ambiente in italiano: cosa era rotto, cosa ho cambiato, cosa non ho potuto verificare | la memoria delle due corse perse |

## Come si rilancia una fase

Il kernel Kaggle non ha un venv da amministrare: c'e' `pip`, poi `gbench`. Lo
schema e' quello di `kaggle_fase3.py`, in tre celle con un preflight in mezzo:

1. **cella 1** — `pip install vllm gbench`, clone del repo, compilazione del
   binario (`mcp_server`), `DDBB_MCP_BIN` e `DDBB_MCP_MODO` nell'ambiente;
2. **cella 1b** — **preflight** del braccio ddbb: apre il filo MCP vero,
   `tools/list`, e **si ferma** se il catalogo non e' quello che il plugin
   conosce (musica gia' sentita: un binario vecchio fa fallire la corsa senza
   dirlo);
3. **cella 2** — le corse, un `vllm serve` per modello, e **lo zip cumulativo
   riscritto dopo ogni corsa**: e' la lezione delle due corse perse, quella che
   rende un disconnettersi un fastidio e non una perdita;
4. **cella 3** — il riepilogo: i file da scaricare e i numeri da estrarre.

Per spingerlo su Kaggle, `costruisci-kernel.py` spezza il copione in celle e
scrive la metadata che Kaggle vuole accanto (`kaggle kernels push -p
strumenti/bench/kernel-fase4`); le corse sono private e il limite GPU gratuito
impone **una sola** alla volta — non due in parallelo, che e' il secondo errore
che abbiamo pagato.

La fase 4 si puo' provare **prima di spendere GPU**, perche' la sua preflight
gira anche fuori da Kaggle:

```bash
DDBB_SOLO_PREFLIGHT=1 DDBB_MCP_BIN=./mcp_server.exe   DDBB_PLUGIN=banco/ddbb_memory.py python strumenti/bench/kaggle_fase4.py
```

Misurato il 2-12-2026: contro il binario **vecchio** (senza `[S8]`) la
preflight si ferma con `[S8] spento — la prima voce di cerca non porta il
valore (valore=None, campi=['chiave','confidenza','valore_byte'])`, che e' la
prova che il quinto anello non e' decorazione; contro il binario con `[S8]`
passa e stampa `cerca -> "ok", byte_totali=2` e `apri('fase4') ->
'preflight/fase4', risolto_da='fase4', confidenza=0.95`.

I risultati **non** entrano nel repo (sono centinaia di MB e sono dati, non
codice): finiscono in `gbench-study/kaggle-output*/`, e nel repo resta il
numero con la sua citazione.

## I difetti dichiarati di questo banco

Scritti qui perche' chi legge un numero deve sapere quanto vale.

- **`context-full` non e' confrontabile fra fasi diverse** quando cambia anche
  una sola manopola (il suffisso di risposta, il numero di fatti): nella fase 3
  e' cambiato, e il README lo dice invece di far finta che sia la stessa cosa.
- **Il sandbox di gBench non gira su Kaggle** (bubblewrap assente): `golden`
  misura il modello, ma il codice del test gira sull'host come root. Va scritto
  accanto al numero, non arrotondato.
- **Una GPU sola sul piano gratuito**: le fasi non vanno in parallelo, e una
  disconnessione per inattivita' ha gia' bruciato una coda di risultati.
- **Il filo MCP del banco scrive lo stderr del server su file** (`banco/ddbb_memory.py`):
  misurato, 2000 `put` producono 68 byte di stderr su due righe, quindi il tubo
  da 64 KiB non si sarebbe riempito — la cura e' un'assicurazione, non la
  riparazione di un blocco che e' successo.
