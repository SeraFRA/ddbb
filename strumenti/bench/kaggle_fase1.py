# =====================================================================
# ddbb — FASE 1 su KAGGLE (piano B dopo il post mortem Colab 30-11)
# Il braccio CANONICO: Qwen2.5 0.5/1.5/3B ufficiali (bf16) via vLLM,
# gBench native mode. NOVE corse (3 taglie x golden/seal_tools/t_eval).
#
# IMPOSTAZI DEL NOTEBOOK (FARLO PRIMA DI GIRARE, o niente parte):
#   - Accelerator: GPU T4 x2 (o P100) — quota gratis: 30 ore/settimana
#   - Internet: ON (serve per pip e per scaricare i modelli da HF)
#
# PERCHE' QUI NON SERVE IL DRIVE (la lezione di Colab e' paginata):
#   /kaggle/working e' l'OUTPUT del notebook: sopravvive alla sessione,
#   si scarica dal file browser in qualunque momento e si congela con
#   "Save Version". I risultati finiscono DENTRO working, e ogni corsa
#   finita viene anche zippata: il salvataggio e' a fine CORSA, non di
#   sessione. Al termine: Save Version per congelare tutto per sempre.
#
# NOTA D'ONESTA' (da tenere col risultato): qui girano i pesi bf16
# ufficiali, NON i Q4 GGUF del braccio edge locale. Il delta tra i due
# e' il costo della quantizzazione, misurato gratis.
# Tempo stimato su T4: ~4-5 h per tutte e nove le corse.
# Il GOLDEN SET qui porta --tool-call-parser hermes gia' in lista
# (il fix del 30-11: senza parser il CLI esce 2 in 2s per contratto).
#
# CORREZIONI DEL 01-12 (vedi gbench-study/NOTA-AMBIENTE.md, in italiano,
# per il racconto completo e per cosa NON e' stato verificato):
#   1. t_eval non e' morto per dipendenze mancanti: e' morto perche' il
#      server vLLM e' stato UCCISO da una CUDA OOM a 5 minuti dall'inizio
#      ("torch.OutOfMemoryError: ... GPU 0 has a total capacity of 14.56
#      GiB of which 194.81 MiB is free", 7057 richieste su 8716 finite in
#      "Connect call failed", results/11-30-213501/logs/server_*.log).
#      Colpevole: l'embedder dei giudici t_eval (sentence-transformers)
#      caricato SULLA STESSA GPU del server — il risultato lo registra,
#      t_eval_embedder.en.device = "cuda" — mentre vLLM aveva prenotato
#      il 90% della VRAM. Qui: vLLM tenuto a 0.80 (--gpu-memory-utilization,
#      docs/cli-reference.md:94) per lasciare ~2.9 GiB all'embedder.
#   2. Le dipendenze di t_eval c'erano gia' (installate senza pin); ora
#      sono pinnate, e una preflight le verifica PRIMA delle corse: se
#      mancassero, t_eval non fallirebbe a meta' — si fermerebbe subito
#      con un errore dichiarato (infra_required).
#   3. code_canonical nel golden set vuole bubblewrap: qui c'e' una
#      preflight che prova a installarlo e CHIEDE a gbench se bwrap
#      funziona davvero su questo runtime; la scelta (isolato o
#      GBENCH_SANDBOX=none con rischio dichiarato) finisce nel log, in
#      sandbox-decisione.txt dentro lo zip e nel riepilogo finale.
#
# Lo script e' anche Python valido (niente magie `!`/`%`), cosi' si compila
# e si controlla con `python -m py_compile` prima di incollarlo nei cell.
# =====================================================================

import json
import glob
import os
import shutil
import subprocess
import sys
import time
import zipfile

MODELLI = [
    "Qwen/Qwen2.5-0.5B-Instruct",
    "Qwen/Qwen2.5-1.5B-Instruct",
    "Qwen/Qwen2.5-3B-Instruct",
]

LAVORO = "/kaggle/working"

#: VRAM che lasciamo a vLLM. Il resto deve bastare a vLLM per il proprio
#: allocatore ED all'embedder dei giudici t_eval (all-mpnet-base-v2, ~440 MB
#: + contesto CUDA di torch ~1 GiB) quando gli riesce di stare sulla GPU:
#: a 0.90 (il default) i 14.56 GiB della T4 finivano tutti al server, e la
#: corsa del 30-11 e' morta esattamente li'.
GPU_UTIL = 0.80

#: Dipendenze dei giudici t_eval, coi pin presi dal lock di QUESTO checkout
#: di gbench (uv.lock: sentence-transformers 6.1.0, networkx 3.3) — le
#: versioni contro cui il repo si collauda, non le ultime capitate su PyPI.
#: I nomi di import sono quelli che t_eval controlla davvero
#: (gbench/third_party/eval_suites/t_eval.py:128-131, REQUIRED_PACKAGES:
#: modulo "sentence_transformers"/pip "sentence-transformers", modulo
#: "networkx"/pip "networkx"). Il PERCHE' sta in docs/evals/t_eval.md:98:
#: i giudici Plan/Reason/Retrieve/Understand usano l'embedder
#: sentence-transformers per la BERTScore e networkx per il matching
#: ungherese dei piani; senza, t_eval si FERMA (infra_required) invece di
#: dare un punteggio finto.
DIP_T_EVAL = [
    "sentence-transformers==6.1.0",
    "networkx==3.3",
]

#: vLLM: il pin e' la versione MISURATA nel run committed del 30-11
#: (results/11-30-213501/metadata.json, conditions[].scaffold.pinned.
#: serving_environment.engine.vllm_version = "0.34.0"): senza pin, la
#: prossima corsa non e' confrontabile con i numeri di ieri. transformers e
#: torch restano NON pinnati di proposito: gbench non li installa proprio
#: perche' sono hardware/CUDA-specifici e `pip install vllm` tira la coppia
#: giusta (pyproject.toml:68-74); un pin li inchioderebbe a una build CUDA
#: che qui non e' quella della T4.
PIN_VLLM = "vllm==0.34.0"

#: gbench pinnato alla versione di QUESTO checkout (pyproject.toml:21),
#: che e' quella che ha prodotto i risultati di ieri: i messaggi nel log di
#: Kaggle combaciano alla lettera con questo codice (per esempio l'errore
#: del golden su bubblewrap e' identico a runners/eval_suites/sandbox.py:
#: 139-143). Se pip non la trovasse, si ripiega su `gbench` nudo e la
#: preflight ne STAMPA la versione, cosi' il log la dichiara.
PIN_GBENCH = "gbench==0.5.0.post1"


def pip(*argomenti):
    """pip dal processo Python vero: niente magia `!`, lo script resta
    eseguibile anche con `python kaggle_fase1.py`."""
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *argomenti],
                   check=True)


def _versione(pacchetto):
    """La versione installata, o None: la si STAMPA, cosi' il log di Kaggle
    risponde da solo a "cosa c'era" senza doverlo indovinare dopo."""
    try:
        from importlib.metadata import version
        return version(pacchetto)
    except Exception:
        return None


# --- cella 1: installazione (~3-5 min) --------------------------------
# transformers: NON pinnato e non un doppione inutile — e' la versione che
# vLLM 0.34.0 pretende, e veniva gia' installata a mano nel run di ieri che
# ha funzionato. Un pin nostro qui vorrebbe dire inchiodare la coppia
# transformers/torch a una build CUDA che sulla T4 non e' quella.
pip(PIN_GBENCH, PIN_VLLM, "transformers", *DIP_T_EVAL)

# --- cella 1b: preflight dell'ambiente (dipendenze + sandbox) ---------
# Non fa parte della scienza: e' il cancello che impedisce di pagare una
# corsa intera per un buco d'ambiente. Ogni scelta si DICHIARA: nel log, in
# sandbox-decisione.txt (che finisce nello zip) e nel riepilogo finale.


def _preflight_dipendenze():
    """Import SECCHI, gli stessi due nomi che t_eval controlla prima della
    prima richiesta (find_spec di "sentence_transformers" e "networkx",
    third_party/eval_suites/t_eval.py:128-131 + missing_packages a :149).

    Perche' serve: se mancassero, t_eval non lo direbbe a meta' corsa —
    solleverebbe infra_required PRIMA di ogni richiesta. Meglio saperlo ora.
    """
    mancanti = []
    for modulo, pacchetto in (("sentence_transformers", "sentence-transformers"),
                              ("networkx", "networkx")):
        try:
            __import__(modulo)
            print(f"    OK {pacchetto} {_versione(pacchetto)}", flush=True)
        except Exception as errore:
            mancanti.append(f"{pacchetto} ({errore})")
    if mancanti:
        raise SystemExit(
            "PREFLIGHT FALLITO: t_eval non puo' girare senza "
            + ", ".join(mancanti)
            + " — installa i pin di DIP_T_EVAL prima di correre "
              "(senza, gbench si fermerebbe con infra_required comunque).")


def _preflight_sandbox():
    """bubblewrap + user namespace non privilegiati: la strada DICHIARATA.

    Ordine: (1) se `bwrap` non c'e', si prova ad installarlo — su Kaggle il
    notebook gira come root (i log di ieri scrivono in /root/.cache), quindi
    `apt-get` diretto e' il primo tentativo, `sudo -n` il secondo se il primo
    non ha i permessi; (2) si CHIEDE a gbench se bwrap FUNZIONA davvero qui,
    con la sua stessa prova (`sandbox.sandbox_available`, che esegue
    `bwrap ... python -c print(1)`) e non con un'euristica nostra: bwrap
    installato ma bloccato (niente user namespace, container restrittivo)
    conta come NON disponibile, per contratto di gbench; (3) se non isola,
    si passa a GBENCH_SANDBOX=none DICHIARANDO il rischio.

    Cosa NON posso verificare da qui: se il runtime Kaggle conceda davvero
    gli user namespace. Lo dice solo la prova al primo run — ed e' per
    questo che la prova gira PRIMA delle corse e scrive il suo verdetto.
    """
    os.environ.pop("GBENCH_SANDBOX", None)  # si parte dal default 'required'
    if not shutil.which("bwrap"):
        # su Kaggle il notebook gira come root (i log di ieri scrivono in
        # /root/.cache): apt-get diretto; `sudo -n` solo se il primo manca
        # e solo se esistono sia sudo sia apt-get.
        for comando, serve in (
                (["apt-get", "install", "-y", "bubblewrap"], ("apt-get",)),
                (["sudo", "-n", "apt-get", "install", "-y", "bubblewrap"],
                 ("sudo", "apt-get"))):
            if not all(shutil.which(programma) for programma in serve):
                continue
            print(">>> preflight sandbox:", " ".join(comando), flush=True)
            esito = subprocess.run(comando, capture_output=True, text=True)
            print(f"    exit {esito.returncode}", flush=True)
            if shutil.which("bwrap"):
                break

    try:
        from gbench.runners.eval_suites import sandbox
        isolato = sandbox.sandbox_available()   # prova vera, una volta sola
        motivo = sandbox.sandbox_skip_reason()  # None quando si puo' andare
    except Exception as errore:
        # Se nemmeno la prova si puo' fare, NON si spegne il sandbox a
        # naso: si resta su 'required', che per contratto fa SALTARE le
        # suite di codice con un motivo scritto nel risultato. Un golden
        # saltato si legge; un golden unsandboxed per errore no.
        isolato = False
        motivo = f"prova di gbench non eseguibile ({errore})"
        non_provabile = True
        print(f"!! preflight sandbox non eseguibile: {errore}", flush=True)
    else:
        non_provabile = False

    if non_provabile:
        decisione = (str(motivo) + ". GBENCH_SANDBOX resta 'required' "
                     "(default), quindi code_canonical SALTA con il motivo "
                     "nel risultato invece di girare.")
    elif isolato:
        decisione = ("bubblewrap ATTIVO: code_canonical gira isolato "
                     "(radice in sola lettura, /tmp e /run privati, niente "
                     "rete, niente credenziali). GBENCH_SANDBOX resta "
                     "'required' (default).")
    else:
        os.environ["GBENCH_SANDBOX"] = "none"
        decisione = (
            "bubblewrap NON disponibile su questo runtime"
            + (f" ({motivo})" if motivo else "")
            + ". Scelta DICHIARATA: GBENCH_SANDBOX=none, quindi "
              "code_canonical esegue il codice scritto dal modello "
              "DIRETTAMENTE su questo host, senza isolamento (e il notebook "
              "Kaggle gira come root): il punteggio del golden resta valido "
              "come misura del modello, ma il codice del modello ha avuto "
              "accesso pieno a filesystem e rete. Non e' una svista: e' "
              "l'unica strada senza user namespace, e va tenuta col numero.")

    print("\n================ PREFLIGHT AMBIENTE ================", flush=True)
    print(f"  vllm={_versione('vllm')} gbench={_versione('gbench')} "
          f"transformers={_versione('transformers')} "
          f"torch={_versione('torch')} "
          f"sentence-transformers={_versione('sentence-transformers')} "
          f"networkx={_versione('networkx')}", flush=True)
    print(f"  gpu-memory-utilization={GPU_UTIL} "
          f"(0.90 di default lasciava 194.81 MiB liberi: e' la morte del "
          f"30-11)", flush=True)
    print(f"  sandbox: {decisione}", flush=True)
    print("====================================================\n", flush=True)

    os.makedirs(LAVORO, exist_ok=True)
    with open(LAVORO + "/sandbox-decisione.txt", "w", encoding="utf-8") as f:
        f.write(decisione + "\n\n")
        f.write("prova: gbench.runners.eval_suites.sandbox."
                "sandbox_available() = %s\n" % isolato)
        f.write("bwrap sul PATH: %s\n" % shutil.which("bwrap"))
        f.write("GBENCH_SANDBOX effettivo: %s\n"
                % os.environ.get("GBENCH_SANDBOX", "required (default)"))
    return decisione


def _verdetto(cartella, prima):
    """Legge il result JSON appena scritto e ne urla il verdetto.

    Serve perche' il 30-11 una corsa e' morta a meta' e il log se ne e'
    accorto solo a casa: exit 0 di gbench non vuol dire corsa sana. Qui si
    stampano i tre numeri che lo dicono — status, richieste senza risposta,
    accuracy (o il motivo per cui manca) — senza mai fermare il ciclo.
    """
    try:
        nuovi = [p for p in glob.glob(cartella + "/**/[es]*.json",
                                      recursive=True)
                 if os.path.getmtime(p) >= prima]
        for percorso in sorted(nuovi):
            with open(percorso, encoding="utf-8") as f:
                dato = json.load(f)
            if "eval_name" in dato:           # eval: il result della suite
                motivi = [v for k, v in dato.items()
                          if k.endswith("withheld_reason") and v]
                print(f"    verdetto {os.path.basename(percorso)}: "
                      f"status={dato.get('status')} "
                      f"senza_risposta={dato.get('failed_requests')} "
                      f"accuracy={dato.get('accuracy')}", flush=True)
                for motivo in motivi:
                    print(f"      -> {str(motivo)[:300]}", flush=True)
            elif "models" in dato:            # summary del golden set
                for modello in dato.get("models", []):
                    print(f"    verdetto golden {modello.get('model')}: "
                          f"status={modello.get('status')} "
                          f"passati={modello.get('passed_cases')} "
                          f"falliti={modello.get('failed_cases')} "
                          f"errori={modello.get('error_cases')}", flush=True)
                for guasto in dato.get("failures", []):
                    print(f"      -> {str(guasto)[:300]}", flush=True)
    except Exception as errore:  # diagnostica, non un gate: non ferma nulla
        print(f"    (verdetto non leggibile: {errore})", flush=True)


_decisione_sandbox = _preflight_sandbox()
_preflight_dipendenze()

# --- cella 2: le nove corse ------------------------------------------
# expandable_segments: consiglio che vLLM stesso stampa nell'errore OOM del
# 30-11 ("If reserved but unallocated memory is large try setting
# PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True"), applicato qui perche'
# e' proprio la frammentazione a farsi sentire quando embedder e server
# condividono la stessa GPU.
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

CORSE = [
    # Golden Set: alcuni controlli mandano tool native; il vLLM di gbench
    # le rifiuta senza parser (exit 2 in 2s, verificato nel sorgente).
    # hermes = ricetta di Qwen2.5-Instruct.
    # code_canonical vuole il sandbox: se il preflight l'ha spento, il
    # verdetto qui sopra lo dichiara e il numero va letto con quel rischio.
    ["--golden-only", "--tool-call-parser", "hermes"],
    ["--evals-only", "--evals", "seal_tools", "--eval-concurrency", "16",
     "--max-output-tokens", "8192"],
    # t_eval: il device dell'embedder NON si forza. Con la VRAM lasciata
    # libera da GPU_UTIL dovrebbe stare sulla GPU (e restare confrontabile
    # con la leaderboard: docs/evals/t_eval.md:116 e :121); se la GPU non
    # lo regge, gbench ripiega da solo sulla CPU e lo scrive in
    # t_eval_embedder.fallback, che toglie la confrontabilita' — guarda
    # quel campo prima di leggere l'accuracy. Ultima spiaggia, se muore
    # ancora: os.environ["GBENCH_T_EVAL_DEVICE"] = "cpu" (dichiarato: su CPU
    # il Plan puo' cambiare punteggio, i pareggi di BERTScore si risolvono
    # diversamente — t_eval.md:118-119, 0.4444 vs 0.6667 su un campione).
    ["--evals-only", "--evals", "t_eval", "--eval-concurrency", "16",
     "--max-output-tokens", "8192"],
]

os.makedirs(LAVORO + "/results", exist_ok=True)

for m in MODELLI:
    nome = m.split("/")[-1]
    for extra in CORSE:
        tag = "fase1-kaggle-" + nome
        cmd = ["gbench", "--models", m, "--num-gpus", "1",
               "--gpu-memory-utilization", str(GPU_UTIL),
               "--results-dir", LAVORO + "/results", "--tags", tag] + extra
        print(">>>", " ".join(cmd), flush=True)
        t0 = time.time()
        r = subprocess.run(cmd)
        print(f"    exit {r.returncode} in {time.time()-t0:.0f}s", flush=True)
        _verdetto(LAVORO + "/results", t0)
        # il salvataggio e' A FINE CORSA (la lezione di Colab): lo zip
        # si riscrive ogni volta col cumulativo, scaricabile dal browser
        # dei file del notebook in QUALSIASI momento della corsa.
        with zipfile.ZipFile(LAVORO + "/risultati-fase1.zip", "w",
                             zipfile.ZIP_DEFLATED) as z:
            for radice, _, files in os.walk(LAVORO + "/results"):
                for f in files:
                    p = os.path.join(radice, f)
                    z.write(p, os.path.relpath(p, LAVORO))
            z.write(LAVORO + "/sandbox-decisione.txt", "sandbox-decisione.txt")
        print("    -> risultati-fase1.zip aggiornato (scaricabile ORA)",
              flush=True)

print("RIEPILOGO AMBIENTE (da tenere col risultato):", flush=True)
print("  " + _decisione_sandbox, flush=True)
print("FINE: premi Save Version per congelare l'output per sempre.")
# =====================================================================
# A casa: scarica risultati-fase1.zip dal file browser del notebook
# (o dall'output della versione salvata), mettilo in
# gbench-study/colab-risultati/ della repo e dillo al principale.
# =====================================================================
