# ddbb per Python

Il ponte verso il server MCP del motore. Zero dipendenze: solo la
standard library, perche' l'unica cosa che questo pacchetto sa fare e'
parlare il filo (JSON-RPC 2.0, un oggetto per riga) e non reimplementare
niente.

```bash
pip install ./python            # oppure: pipx install ./python
python -m ddbb where            # quale binario usero'
python -m ddbb download         # l'allegato del rilascio, con SHA256
python -m ddbb validate         # ping + verbi elencati
python -m ddbb                  # il REPL (da solo, con un terminale)
python -m ddbb key nota/prova   # come vive quella chiave: la sua carta
python -m ddbb doctor           # la diagnosi: cosa e' rotto, e perche'
python -m ddbb --mode small tools
python -m ddbb --db memoria.db call search query=aws k=3
```

## Il REPL, e la carta di una chiave

`ddbb` senza comandi entra nel prompt: modo, db e tick in vista, i verbi
chiesti al server (non a una lista scritta a mano) e l'errore che insegna
stampato **intero**. Dentro:

```
ddbb[deterministic memoria.db]> put key=nota/alfa value=0123456789
ddbb[deterministic memoria.db]> \encoding nota/alfa
ddbb[deterministic memoria.db]> \verbi
ddbb[deterministic memoria.db]> \stat
ddbb[deterministic memoria.db]> \q
```

Due dettagli che sono il punto, non decorazione:

- **i tipi degli argomenti vengono dal catalogo**: `value=42` resta la
  stringa `"42"` dove lo schema dice stringa, e diventa intero solo dove il
  server dichiara intero. Prima un'euristica del client trasformava
  `value=0123456789` nel numero `123456789`, e il server lo rifiutava per
  colpa del client;
- **si legge da stdin**, quindi il REPL funziona anche senza terminale:
  `printf '\verbi\n' | python -m ddbb` e' un test e anche un uso.

`ddbb key <chiave>` stampa la stessa cosa che il REPL da' con `\encoding`:
stato, regione, ttl e scadenza, byte veri (`header + chiave + valore`), byte
del derivato semantico, quota d'arena, cosa direbbe il bloom. E' l'equivalente
dell'`OBJECT ENCODING` di Redis, e il payload che legge e' il verbo
`encoding`.

In Python:

```python
from ddbb import Cliente

with Cliente(db="memoria.db", modo="small") as c:
    print(c.modo)                       # il modo dichiarato nel saluto
    print(c.catalogo())                 # ['search', 'open', 'remember']
    c.tool("remember", key="nota/prova", value="ciao")
    print(c.tool("search", query="prova"))
```

## Il dottore

`python -m ddbb --db memoria.db doctor` non misura: **diagnostica**. Tre
verdetti soli (`ok`, `warning`, `fault`), ogni soglia scritta accanto, e
`exit 1` se c'e' almeno un fault - cosi' la CI puo' usarlo come gate.

I due controlli che contano sono quelli che ci hanno morso davvero:

- **snapshot vuoto con WAL pieno**: le chiavi vivono solo nel log, e chi legge
  lo snapshot (il prefetcher) non le vede. Il rimedio sta nel referto: `save`;
- **hook muto**: nessuna predizione parcheggiata da piu' di 24 ore. Un
  fail-open non si annuncia da solo, e il dottore e' il "sono vivo?" che
  mancava.

Poi arena (spazzatura oltre il 50%), indice (carico oltre il 90%), coerenza
[I7], versione client/server, e i verbi di servizio **provati** invece che
cercati in `tools/list` - non ci sono per contratto [M18], e la prima versione
del dottore gridava "il server e' vecchio" contro un server nuovo.

Un db posseduto da un altro processo (il caso normale di un connettore) non e'
un fault: i controlli sul vivo si saltano, e il referto lo dice.

## Il binario: tre porte e nessun segreto

1. `DDBB_BIN=/percorso/mcp_server` — chi la mette sa quel che fa;
2. `mcp_server` nel `PATH`;
3. la cache del pacchetto, dove `python -m ddbb download` mette l'allegato
   del rilascio **verificandone l'impronta** contro `SHA256SUMS-<versione>.txt`.

Nessun binario viaggia dentro la ruota: un blob dentro un `.whl` e' un
blob che nessuno ricompila. Senza rete e senza `DDBB_BIN` la funzione
fallisce e lo dice, con la via d'uscita (`make mcp_server`, una riga di
gcc).

I rilasci coprono **windows-x86_64**, **linux-x86_64** e **macos-arm64**
(Apple Silicon). Il binario macOS lo compila la CI su un runner `macos-latest`
(`.github/workflows/rilascio.yml`): non abbiamo la macchina, quindi non lo
compiliamo noi a mano — lo compila chi ce l'ha, e lo verifica sul filo prima
di allegarlo. Un macOS Intel resta fuori, dichiarato: si compila dai
sorgenti.

## I limiti, dichiarati qui come nel resto del progetto

- la ricerca e' per **forma**, non per significato: i sinonimi non si
  trovano, e nessun addestramento li inventa;
- la ricerca guarda al massimo 65536 chiavi, e l'arena arriva a 256 MiB:
  e' una memoria di lavoro, non un magazzino;
- senza `--db` il database vive in RAM e finisce col comando; con `serve`
  le opzioni valgono prima e dopo, ma fino alla 0.4.1 `--db` va messo **prima**
  (`python -m ddbb --db memoria.db serve`);
- il modo del db (`deterministic`, `trained`, `small`) si sceglie per
  **processo**, non per chiave;
- un refuso di un carattere, non due.
