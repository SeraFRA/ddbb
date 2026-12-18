#!/usr/bin/env bash
# =====================================================================
# compila-rilascio.sh — i binari precompilati di un rilascio.
#
# COSA FA: legge VERSION, compila i tre eseguibili del prodotto
# (mcp_server, mcp_gateway, prefetch_hook) per Windows x86_64 (MinGW
# nativo) e per Linux x86_64 (via WSL, se c'e'), li battezza col nome
# del rilascio, li verifica, e lascia in dist/ gli archivi e i SHA256.
#
# LA VERIFICA E' ASIMMETRICA, e lo dichiara invece di fingere uniformita':
#   mcp_server     controllo FORTE: due richieste sul filo vero (ping +
#                  tools/list) e almeno 14 verbi elencati. Un binario che
#                  non risponde non si allega;
#   mcp_gateway    controllo DEBOLE: parte e resta vivo (il 124 del
#                  timeout) o esce pulito. Non e' un server da stdin: il
#                  suo mestiere e' una porta TCP, e provarla a fondo e'
#                  il mestiere di demo_gateway, non di questo script;
#   prefetch_hook  controllo DEBOLE come sopra: si avvia e non sbatte.
#                  La sua prova vera e' in CI, col turno iniettato.
#
# COSA NON FA: non pubblica niente (niente git, niente release: quelli
# restano gesti dell'umano, con la loro autorizzazione), non compila
# macOS (non abbiamo la macchina: si dichiara, non si finge).
#
# Uso:  bash strumenti/compila-rilascio.sh [versione]
#   la versione si prende da VERSION se non e' data a mano.
# =====================================================================
set -euo pipefail

cd "$(dirname "$0")/.."
RADICE="$PWD"
VERSIONE="${1:-$(tr -d ' \t\r\n' < VERSION)}"
DIST="$RADICE/dist"
LAVORO="$DIST/lavoro-$VERSIONE"

CFLAGS_RILASCIO="-Wall -Wextra -Wpedantic -Werror -std=c11 -O2 -D_POSIX_C_SOURCE=200809L -I."
SORGENTI_MCP="mcp_stdio.c mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c"
SORGENTI_GW="mcp_gateway.c gateway.c gateway_cliente.c mcp_server.c custode.c ricerca.c catalogo.c json.c motore.c prefetch.c wal.c"
SORGENTI_HOOK="prefetch_hook.c prefetch_cliente.c gateway_cliente.c json.c motore.c prefetch.c"

verbo() { printf '\n== %s\n' "$*"; }

# verifica_filo <binario> [1 = via wsl]
# Il controllo forte: un ping e un tools/list sul filo VERO. Un binario
# che non risponde, o che elenca meno di 14 verbi, non entra nel rilascio.
verifica_filo() {
    local bin="$1" via_wsl="${2:-0}" richiesta out n
    richiesta='{"jsonrpc":"2.0","id":1,"method":"ping"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
    if [ "$via_wsl" = "1" ]; then
        # MSYS2_ARG_CONV_EXCL: Git Bash converte "/mnt/c/..." in un percorso
        # Windows e wsl.exe non lo trova (l'ha preso il primo giro);
        # chmod: su drvfs il bit di esecuzione non arriva dal file di Windows
        out=$(printf '%s\n' "$richiesta" | MSYS2_ARG_CONV_EXCL='*' timeout 20 \
            wsl -e bash -lc "chmod +x '$bin' && '$bin'" 2>/dev/null) || {
            echo "ROTTO: non risponde (via wsl)"; return 1; }
    else
        out=$(printf '%s\n' "$richiesta" | timeout 20 "$bin" 2>/dev/null) || {
            echo "ROTTO: non risponde"; return 1; }
    fi
    case "$out" in
        *'"result":{}'*) : ;;
        *) echo "ROTTO: nessun pong"; return 1 ;;
    esac
    n=$(printf '%s' "$out" | grep -o '"name"' | wc -l | tr -d ' ')
    if [ "$n" -lt 14 ]; then
        echo "ROTTO: elenca $n verbi (attesi almeno 14)"; return 1
    fi
    echo "ok: pong + $n verbi"
}

# verifica_vivo <binario> [1 = via wsl]
# Il controllo debole, dichiarato: parte e non sbatte. 124 = il timeout
# l'ha trovato ancora vivo, che per un server e' il caso NORMALE.
verifica_vivo() {
    local bin="$1" via_wsl="${2:-0}" codice=0
    if [ "$via_wsl" = "1" ]; then
        MSYS2_ARG_CONV_EXCL='*' timeout 5 \
            wsl -e bash -lc "chmod +x '$bin' && '$bin'" </dev/null \
            >/dev/null 2>&1 || codice=$?
    else
        timeout 5 "$bin" </dev/null >/dev/null 2>&1 || codice=$?
    fi
    case "$codice" in
        0|124) echo "ok: parte (controllo debole dichiarato)" ;;
        *) echo "ROTTO: esce con $codice appena avviato"; return 1 ;;
    esac
}

rm -rf "$LAVORO"
mkdir -p "$LAVORO"

# --------------------------------------------------------- Windows x86_64
verbo "Windows x86_64 (MinGW)"
if command -v mingw32-make >/dev/null 2>&1; then
    mingw32-make mcp_server mcp_gateway prefetch_hook >/dev/null
    W="$LAVORO/windows-x86_64"
    mkdir -p "$W"
    for b in mcp_server mcp_gateway prefetch_hook; do
        cp "$b.exe" "$W/${b}-${VERSIONE}-windows-x86_64.exe"
    done
    printf '   mcp_server:    '
    verifica_filo "$W/mcp_server-${VERSIONE}-windows-x86_64.exe" || exit 1
    printf '   mcp_gateway:   '
    verifica_vivo "$W/mcp_gateway-${VERSIONE}-windows-x86_64.exe" || exit 1
    printf '   prefetch_hook: '
    verifica_vivo "$W/prefetch_hook-${VERSIONE}-windows-x86_64.exe" || exit 1
    # lo zip si fa con python (stdlib): in questo Git Bash `zip` non c'e',
    # e una dipendenza esterna per impacchettare non si aggiunge
    cp "$RADICE/LICENSE" "$RADICE/CHANGELOG.md" "$W/"
    ( cd "$W" && python -m zipfile -c \
        "$DIST/ddbb-${VERSIONE}-windows-x86_64.zip" ./* )
    echo "   archivio: dist/ddbb-${VERSIONE}-windows-x86_64.zip"
    # i binari SCIOLTI restano anche in dist/: il pacchetto Python scarica
    # un eseguibile, non un archivio, e vuole la sua impronta in SHA256SUMS
    cp "$W"/*.exe "$DIST/"
else
    echo "   SALTATO: mingw32-make non c'e' (dichiarato, non nascosto)"
fi

# ----------------------------------------------------------- Linux x86_64
verbo "Linux x86_64 (gcc via WSL)"
if command -v wsl >/dev/null 2>&1; then
    L="$LAVORO/linux-x86_64"
    mkdir -p "$L"
    # i percorsi si convertono: dentro WSL "/c/Users/..." non esiste
    RADICE_WSL=$(wsl -e wslpath -a "$RADICE")
    L_WSL=$(wsl -e wslpath -a "$L")
    # si compila FUORI dalla cartella del target: un ELF che porta il
    # nome del target confonderebbe make e Device Guard (capitolo 15)
    if wsl -e bash -lc "cd '$RADICE_WSL' && gcc $CFLAGS_RILASCIO -o '$L_WSL/mcp_server-${VERSIONE}-linux-x86_64' $SORGENTI_MCP -lm && gcc $CFLAGS_RILASCIO -o '$L_WSL/mcp_gateway-${VERSIONE}-linux-x86_64' $SORGENTI_GW -lm && gcc $CFLAGS_RILASCIO -o '$L_WSL/prefetch_hook-${VERSIONE}-linux-x86_64' $SORGENTI_HOOK -lm"; then
        printf '   mcp_server:    '
        verifica_filo "$L_WSL/mcp_server-${VERSIONE}-linux-x86_64" 1 || exit 1
        printf '   mcp_gateway:   '
        verifica_vivo "$L_WSL/mcp_gateway-${VERSIONE}-linux-x86_64" 1 || exit 1
        printf '   prefetch_hook: '
        verifica_vivo "$L_WSL/prefetch_hook-${VERSIONE}-linux-x86_64" 1 || exit 1
        cp "$RADICE/LICENSE" "$RADICE/CHANGELOG.md" "$L/"
        ( cd "$L" && tar czf "$DIST/ddbb-${VERSIONE}-linux-x86_64.tar.gz" ./* )
        echo "   archivio: dist/ddbb-${VERSIONE}-linux-x86_64.tar.gz"
        cp "$L"/*-linux-x86_64 "$DIST/"
    else
        echo "   ROTTO: la compilazione Linux non e' passata"; exit 1
    fi
else
    echo "   SALTATO: wsl non c'e' (dichiarato, non nascosto)"
fi

verbo "macOS arm64"
echo "   SALTATO qui: nessuna macchina Apple. Il binario lo compila il job"
echo "   `rilascio` di .github/workflows/rilascio.yml sul runner macos-latest,"
echo "   a ogni tag — stessa verifica sul filo, stesso SHA256."

# ------------------------------------------------------------ le impronte
verbo "SHA256"
# le impronte coprono TUTTO cio' che si scarica: i due archivi e i sei
# eseguibili sciolti (il pacchetto Python prende questi ultimi, col nome
# che si aspetta). Toglierli e' il modo in cui la prima release e' nata
# rotta: SHA256SUMS elencava solo gli archivi e `ddbb scarica` si fermava
( cd "$DIST" && sha256sum ddbb-"${VERSIONE}"-* mcp_*-"${VERSIONE}"-* \
    prefetch_hook-"${VERSIONE}"-* > "SHA256SUMS-${VERSIONE}.txt" \
    && cat "SHA256SUMS-${VERSIONE}.txt" )

printf '\nrilascio %s pronto in dist/ — NON pubblicato: tag e release restano gesti dell'"'"'umano\n' "$VERSIONE"
