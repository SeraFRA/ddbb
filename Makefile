# Il progetto cresce a file interi compilati singolarmente; il motore
# unico e' il primo a stare in piu' unita'. I dieci file storici si
# compilano come sempre, uno per uno.
CC      = gcc
# _POSIX_C_SOURCE: con -std=c11 stretto glibc non dichiara clock_gettime
# (e la struct timespec resta pratica ideale); il define lo riporta alla
# luce su Linux senza cambiare niente su MinGW, dove l'orologio passa
# da windows.h.
#
# 200809 e non 199309: il codice usa anche snprintf (C99), fsync e
# ftruncate (POSIX.1-2001), che a livello 1993 NON sono dichiarati. Su
# glibc passavano lo stesso e il difetto e' rimasto invisibile fino al
# primo giro su Darwin (rilascio macOS: sei "implicit function
# declaration" con clang -Werror). Il livello dichiarato deve essere
# quello che il codice usa davvero: 1993 era una bugia comoda.
#   Storia completa: didattica/post-mortem.md, "Il livello POSIX
#   dichiarato piu' vecchio del codice".
CFLAGS  = -Wall -Wextra -Wpedantic -std=c11 -O2 -D_POSIX_C_SOURCE=200809L -I.
# -I.: i banchi sono in prove/ e includono le teste del prodotto in radice
# LDLIBS: su Linux pow/exp vivono in libm, che MinGW piega dentro il
# runtime (per questo in locale linkava anche senza: la scoperta della
# CI al primo giro). -lm su MinGW e' un no-op innocuo.
LDLIBS  = -lm

# il motore
motore_demo: motore.c prove/demo_motore.c motore.h prove/banchi.h
	$(CC) $(CFLAGS) -o $@ motore.c prove/demo_motore.c $(LDLIBS)

# il visualizzatore (capitolo 19): il rapporto statico. Nessun socket e
# nessuna libreria in piu' del binario che l'utente scarica gia': HTML e
# JSON li scrive il C, il browser e' del desktop di chi guarda.
# dal passo 2 il visualizzatore sa parlare al custode [U5]: gateway_cliente.c
# e' il lato cliente della lavagna (non porta con se' il custode), e la
# porta si paga solo su Windows come per l'hook.
ddbb_ui: ddbb_ui.c ui.c ui.h mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c gateway_cliente.c motore.h mcp_server.h custode.h mcp_interno.h ricerca.h catalogo.h json.h prefetch.h wal.h gateway.h filo.h
	$(CC) $(CFLAGS) -o $@ ddbb_ui.c ui.c mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c gateway_cliente.c $(LDLIBS) $(LIBS_PORTA)

# il gate del visualizzatore: la fixture, le cifre e le promesse [U1]..[U4]
demo_ui: prove/demo_ui.c ui.c ui.h json.c json.h motore.c motore.h prove/banchi.h
	$(CC) $(CFLAGS) -o $@ prove/demo_ui.c ui.c json.c motore.c $(LDLIBS)

# il layer MCP (capitolo 11): nucleo + guscio stdio + banco di prova;
# dal capitolo 13 il layer porta il WAL (la durabilita' fra due salva).
# riga_stdin.h e' la fonte unica di RIGA_MAX e leggi_riga, condivisa
# col ponte (mcp_bridge.c)
mcp_server: mcp_stdio.c riga_stdin.h mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c mcp_server.h custode.h mcp_interno.h ricerca.h catalogo.h json.h motore.h prefetch.h wal.h filo.h
	$(CC) $(CFLAGS) -o $@ mcp_stdio.c mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c $(LDLIBS)

demo_mcp: prove/demo_mcp.c mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c mcp_server.h custode.h mcp_interno.h ricerca.h catalogo.h json.h motore.h prefetch.h wal.h prove/banchi.h filo.h
	$(CC) $(CFLAGS) -o $@ prove/demo_mcp.c mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c $(LDLIBS)

# il prefetcher speculativo (capitolo 12): l'hook pre_agent + il banco.
# gateway.c entra per il modo CLIENTE della lavagna [P10]: il lato
# cliente del gateway e il file-porta derivato — la porta si paga solo
# su Windows.
prefetch_hook: prefetch_hook.c prefetch_cliente.c gateway_cliente.c json.c motore.c prefetch.h gateway.h json.h motore.h filo.h
	$(CC) $(CFLAGS) -o $@ prefetch_hook.c prefetch_cliente.c gateway_cliente.c json.c motore.c prefetch.c $(LDLIBS) $(LIBS_PORTA)

demo_prefetch: prove/demo_prefetch.c prefetch.c json.c motore.c mcp_server.c custode.c ricerca.c catalogo.c wal.c gateway.c gateway_cliente.c prefetch_cliente.c prefetch.h json.h motore.h mcp_server.h custode.h mcp_interno.h ricerca.h catalogo.h wal.h prove/banchi.h filo.h
	$(CC) $(CFLAGS) -o $@ prove/demo_prefetch.c prefetch.c json.c motore.c mcp_server.c custode.c ricerca.c catalogo.c wal.c gateway.c gateway_cliente.c prefetch_cliente.c $(LDLIBS) $(LIBS_PORTA)

# il banco multi-sessione (la gobba del cold start): N sessioni corte e
# lunghe, prefetch on/off, il gate che decide se il gateway vale un mese
demo_multiagente: prove/demo_multiagente.c prefetch.c json.c motore.c mcp_server.c custode.c ricerca.c catalogo.c wal.c prefetch.h json.h motore.h mcp_server.h custode.h mcp_interno.h ricerca.h catalogo.h wal.h prove/banchi.h filo.h
	$(CC) $(CFLAGS) -o $@ prove/demo_multiagente.c prefetch.c json.c motore.c mcp_server.c custode.c ricerca.c catalogo.c wal.c $(LDLIBS)

# la porta si paga solo su Windows (ws2_32): su Linux il kernel la regala
ifeq ($(OS),Windows_NT)
  LIBS_PORTA = -lws2_32
else
  LIBS_PORTA =
endif

# il gateway (capitolo 14): la lavagna a un solo custode — guscio-2 TCP
mcp_gateway: mcp_gateway.c gateway.c gateway_cliente.c mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c gateway.h mcp_server.h custode.h mcp_interno.h ricerca.h catalogo.h json.h motore.h prefetch.h wal.h filo.h
	$(CC) $(CFLAGS) -o $@ mcp_gateway.c gateway.c gateway_cliente.c mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c $(LDLIBS) $(LIBS_PORTA)

# il ponte (capitolo 14, [L11]..[L14]): stdio -> lavagna. Linka il solo
# lato CLIENTE del gateway (non il custode: [P10], la stessa economia
# dell'hook) e il parser del filo; la riga da stdin viene da riga_stdin.h
mcp_bridge: mcp_bridge.c gateway_cliente.c json.c riga_stdin.h gateway.h json.h
	$(CC) $(CFLAGS) -o $@ mcp_bridge.c gateway_cliente.c json.c $(LDLIBS) $(LIBS_PORTA)

demo_gateway: prove/demo_gateway.c gateway.c gateway_cliente.c mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c gateway.h mcp_server.h custode.h mcp_interno.h ricerca.h catalogo.h json.h motore.h prefetch.h wal.h prove/banchi.h filo.h
	$(CC) $(CFLAGS) -o $@ prove/demo_gateway.c gateway.c gateway_cliente.c mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c $(LDLIBS) $(LIBS_PORTA)

# il write-ahead log (capitolo 13): il log + il banco; misura_fsync e'
# la misura che ha chiuso la decisione sulla durabilita' (prima il
# numero, poi il codice)
demo_wal: prove/demo_wal.c wal.c motore.c wal.h motore.h prove/banchi.h
	$(CC) $(CFLAGS) -o $@ prove/demo_wal.c wal.c motore.c $(LDLIBS)

misura_fsync: prove/misura_fsync.c
	$(CC) $(CFLAGS) -o $@ prove/misura_fsync.c $(LDLIBS)

# i capitoli storici sono passati in didattica/: continuano a
# compilarsi UNO PER VOLTA, dal loro scaffale — il target non cambia
# nome (make database_ring come sempre), la regola pattern va a
# prenderli dove stanno (esempi: make database_ring)
%: didattica/%.c
	$(CC) $(CFLAGS) -o $@ $< $(LDLIBS)

# il rilascio (capitolo 18): i binari precompilati per Windows e Linux,
# con la verifica sul filo e gli SHA256. NON pubblica niente: tag e
# release restano gesti dell'umano
rilascio:
	bash strumenti/compila-rilascio.sh

# la prova del pacchetto Python contro il server vero (EXIT != 0 se un
# gate salta: il pacchetto e' codice del prodotto, non un extra)
prova-python: mcp_server
	cd python && python prova_fumo.py

clean:
	rm -f *.exe *.db *.wal *.lock *.db.tmp *.prefetch motore_demo mcp_server demo_mcp \
	      demo_prefetch demo_wal misura_fsync prefetch_hook \
	      demo_multiagente mcp_gateway mcp_bridge demo_gateway \
	      database_debug database_indexed \
	      database_compact database_persist database_learned \
	      database_semantic database_ring database_quotient \
	      database_persist_semantic

.PHONY: clean rilascio prova-python
