# La storia riscritta — 16 dicembre 2026

Questo file esiste per una ragione sola: la storia del repo e' stata riscritta, e
chi legge un documento che cita uno sha di prima di quella data deve poter
sapere **cosa e' successo** e **dove e' finito quel commit**.

## Il fatto

Trentasei commit avevano come autore e committer un indirizzo personale.
Un indirizzo in un commit e' pubblico per sempre su un
repo pubblico, e toglierlo dal file non serve a niente finche' resta nella
storia: quindi e' stata riscritta la storia, sostituendo quell'indirizzo con il
noreply di GitHub (`345765723+SeraFRA@users.noreply.github.com`, gia' usato da
tutti gli altri commit). Il local-part dell'indirizzo vecchio non si scrive
nemmeno qui, per la stessa ragione per cui e' stato riscritto: una stringa
elisa ma riconoscibile e' una stringa.

Conseguenza da conoscere prima di leggere qualsiasi altra cosa in questo repo:
**ogni sha e' cambiato, tutti insieme, il 16-12-2026.** Un riferimento a un
commit scritto nei post mortem, nella preregistrazione, nei pin dei kernel
Kaggle o nei messaggi di commit di quel giorno e precedenti punta al commit
ORIGINALE, che nel repo non esiste piu'. La tabella qui sotto e' la
corrispondenza per i commit effettivamente citati nella documentazione.

## La mappa (sha citati nei documenti)

| prima | dopo |
| --- | --- |
| `02639ab` | `6e6815b` |
| `24be98f` | `5d1a533` |
| `24f18af` | `6938c34` |
| `2ec121a` | `3c9574d` |
| `3608563` | `47eaa4b` |
| `379eafb` | `0d0b446` |
| `3a316bd` | `54d92eb` |
| `53efa3a` | `d962420` |
| `65e094c` | `90d52ab` |
| `67acc9b` | `f51259f` |
| `6ecb46d` | `ce3712a` |
| `73fbf7b` | `24f7c5a` |
| `74dfeab` | `003b3ee` |
| `81f087b` | `aa3aa2c` |
| `86a6ed6` | `29da0aa` |
| `8726da8` | `2a07577` |
| `87ee520` | `3d6f2c7` |
| `89d67e9` | `272bd18` |
| `8bdcbf0` | `885b9f8` |
| `90f2a69` | `94b7a5d` |
| `9a41074` | `25b2088` |
| `a3b12ba` | `e2a04bf` |
| `a69ebbd` | `f69785a` |
| `a6bd3ef` | `0be9c78` |
| `a75257b` | `8a5163f` |
| `b024c67` | `71d70a6` |
| `bae621f` | `7f3f22c` |
| `c4f4178` | `201e438` |
| `cd9f522` | `9e70f9d` |
| `ce75666` | `a391752` |
| `cf3d7a7` | `c63d08d` |
| `d00149f` | `d5f9b78` |
| `d025eac` | `88332a6` |
| `def0a2c` | `11bf30e` |
| `e07e338` | `ac58e43` |
| `e5bd0c2` | `4dc67e7` |
| `f324125` | `352c1d9` |

I documenti versionati (post mortem, preregistrazione, CHANGELOG, pin dei
kernel) sono stati aggiornati agli sha nuovi in un commit successivo; gli
artefatti scaricati dalle corse Kaggle (`gbench-study/colab-risultati/`,
`gbench-study/kaggle-output-*`) **non** sono stati toccati: sono la fotografia
di quello che e' girato quel giorno, e riscriverli sarebbe falsificare un
artefatto.

## Cosa resta possibile

GitHub conserva gli oggetti non piu' raggiungibili da un ref ancora per un po':
un vecchio sha puo' restare leggibile via API per chi lo conosce, finche' il
garbage collection dei server non lo rimuove. Per la rimozione completa serve
una richiesta a GitHub Support (il loro team fa il purge su richiesta per i
dati personali). Il repo, da parte sua, ha fatto quello che poteva: ref
riscritti, `refs/original` cancellati, reflog espirato, `gc --prune=now`.

## La regola che ne segue

Ogni commit di questo repo usa un indirizzo che non identifica una persona
(noreply di GitHub per l'autore, il trailer dell'agente per la
co-autorialita'), e `strumenti/cerca-segreti.py` lo controlla a ogni push: il
conto degli autori personali ammessi e' **zero**, non un numero che cresce di
uno ogni tanto.
