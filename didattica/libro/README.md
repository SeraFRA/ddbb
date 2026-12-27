# Il libro di ddbb

*La teoria, spiegata passo per passo, per chi non sa niente di database.*

Questo libro racconta il progetto dal basso: nella Parte I costruisce le
idee che servono (cos'è un database, quali strutture dati usa, cosa vuol
dire log, cosa c'entra un checksum), nella Parte II scende nel motore (arena,
indice a offset, morte atomica, tempo, ricerca per forma), nella Parte III
costruisce il prodotto (layer MCP, i tre modi, la lavagna, il prefetch) e
nella Parte IV spiega come si misura e cosa è stato **escluso**, col motivo.
Le Parti V e VI raccontano cosa è arrivato dopo --- il banco con agenti LLM
veri (fasi 13-15), i contratti [I14]-[I16] e [P13], l'archivio .ddbp con lo
spike Lean, il registry MCP e la PR #3 --- e la teoria del contorno: i
database semantici, i motori di inferenza, e gli stati interni di un modello
tradotti in vettori di ricerca.

Ogni numero nel libro è misurato dai banchi del repository o riportato dalle
corse preregistrate; ogni limite è dichiarato nel capitolo in cui compare.
Le fonti sono in `bibliografia.tex`, verificate una per una (titolo, autori,
anno, DOI o URL): le due che poggiano su record bibliografici invece che
sulle landing page degli editori sono segnalate nel commento sopra la voce.

## Compilare

Con [tectonic](https://tectonic-typesetting.github.io/) (un binario, scarica
da sé i pacchetti la prima volta):

```bash
cd didattica/libro
tectonic -X compile main.tex
```

Con una TeX Live installata:

```bash
cd didattica/libro
latexmk -pdf main.tex
```

Il PDF finito è `didattica/libro/ddbb-libro.pdf` (non è tracciato in git: è
un derivato, e il gate dei caratteri legge solo testo — la stessa ragione per
cui nel repository i binari arrivano dagli allegati della release).

## Struttura

```
main.tex                     preambolo, parti, inclusione dei capitoli
capitoli/00-preambolo.tex    a chi parla, le tre regole di onestà, le convenzioni
capitoli/01..04              Parte I  — le fondamenta (database, strutture dati, log, guasti)
capitoli/05..07              Parte II — il motore (arena, tempo, forma)
capitoli/08..11              Parte III— il prodotto (MCP, modi, lavagna, prefetch)
capitoli/12..13              Parte IV — la misura e l'obitorio
capitoli/14..16              Parte V  — cosa è arrivato dopo (banco con agenti
                             veri, contratti I14-I16/P13, .ddbp/Lean/registry/PR#3)
capitoli/17..19              Parte VI — la teoria intorno (database semantici,
                             motori di inferenza, stati interni come ricerca)
capitoli/20-conclusione.tex  cosa resta, cosa manca
bibliografia.tex             le fonti, verificate
```

## Regole di questo testo

1. **Nessun numero inventato.** Se un valore non è misurato, è dichiarato
   come teoria (per esempio la formula del filtro di Bloom) e accanto c'è il
   valore misurato, quando esiste.
2. **I limiti non si mettono in fondo.** Ogni capitolo che presenta una
   capacità dichiara, nello stesso capitolo, dove finisce.
3. **Il codice vince.** I listati vengono dai file del repository: se il
   libro e il codice litigano, ha ragione il codice e il libro ha un bug
   (da segnalare come tale).
