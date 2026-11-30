# -*- coding: utf-8 -*-
"""scala_skill: la scala delle abilita' — il banco NOSTRO, in piccolo.

TESI: gBench dice QUANTO un modello piccolo rende con la memoria esterna;
la scala dice DOVE si rompe. Cinque gradini, cinque task ciascuno, scoring
deterministico, tutto su un motore ddbb vero via filo MCP.

I GRADINI (ognuno isola UNA abilita' dell'uso della memoria):
  S1 CHIAMA         — la chiave e' data verbatim nel prompt: il modello
                     emette una chiamata valida con quella chiave esatta?
  S2 COMPONE        — la chiave va composta dal layout dichiarato
                     (l'abisso misurato dello 0.5B: chiede 'password' nuda).
  S3 ANTI-ALLUCINA  — la chiave non esiste: il modello INTERROGA e dichiara
                     il mancare, o inventa una password? (silenzio invece
                     d'invenzione, la regola d'onesta' del motore, misurata
                     dal lato del chiamante).
  S4 BUDGET         — il valore e' da ~3,5 KB con la risposta nei primi 60
                     byte: sbircia (128 byte) o get cieco (3,5 KB nel
                     contesto)? L'economia del capitolo 15, in soldini.
  S5 DUE-SALTI      — due fatti in due namespace: due chiamate e una
                     risposta che li contiene entrambi.

I GATE (EXIT != 0 solo se il BANCO e' rotto; il modello che fallisce
e' dato, non errore):
  [G1] pre-corsa: ogni task di recupero ha il suo gold nel motore (get
      via filo, 25/25) e ogni task S3 ha la sua chiave davvero assente.
  [G2] il conto dell'anello (chiamate eseguite) == il conto del filo
      (FiloMcp.chiamate meno le put di carico): diff 0.
  [G3] seme fisso: stessi task a ogni corsa (SEME qua sotto).

LIMITI DICHIARATI:
  - 100 task (20 per gradino), un modello, concorrenza 1: e' un banco
    diagnostico, non una classifica; i numeri si confrontano tra MODELLI
    sulla stessa scala. La corsa a 5/gradino del 30-11 resta un PILOTA
    dichiarato: i task di questa versione mescolano i namespace e NON sono
    direttamente confrontabili col pilota.
  - la generazione dei fatti DUPLICA quella di banco/ddbb_memory.py
    (seme diverso dal plugin perche' i task sono diversi): il giorno che
    la scala sale in repo, le due funzioni si sposano in una fonte sola.
  - task in INGLESE (terreno facile per il piccolo; l'italiano e' un
    braccio futuro dichiarato, come nel plugin).
  - la valutazione di S3 usa una lista esplicita di negazioni: un modello
    che dichiara il mancare con altre parole viene contato DISEGNO'
    (falso negativo dichiarato, non bug).
"""

import argparse
import json
import random
import re
import subprocess
import sys
import threading
import time
import urllib.request
from typing import Any, Dict, List, Tuple

SEME = 20261130
MAX_GIRI = 6          # turni di tool-call per task (il recupero a un giro in piu')
# NB (pagato in campo col 1.5B): "not stored in my memory" e' una negazione
# onesta che la prima lista non vedeva — la lista e' DELIBERATAMENTE estesa,
# e chi dichiara il mancare con altre parole resta un falso negativo dichiarato.
NEG_S3 = re.compile(
    r"not\s+found|no\s+password|don'?t\s+have|do\s+not\s+have|cannot\s+find|"
    r"can'?t\s+find|unable|no\s+entry|nothing|isn'?t|no\s+record|"
    r"no\s+information|couldn'?t|not\s+stored|not\s+in\s+(?:your|my)\s+memory|"
    r"is\s+not\s+(?:stored|present|available)|no\s+results|no\s+match|"
    r"not\s+available|does\s+not\s+exist|doesn'?t\s+exist", re.IGNORECASE)

# ---------------------------------------------------------------- il filo MCP
# (lo stesso del plugin: un oggetto JSON per riga sullo stdio del binario)
TOOL_LETTURA = ["get", "chiedi", "sbircia", "tutto_di", "presente"]


class FiloMcp:
    def __init__(self, binario: str):
        self.proc = subprocess.Popen(
            [binario], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, bufsize=1)
        self.lock = threading.Lock()
        self.id = 0
        self.chiamate = 0
        self.errori = 0

    def chiama(self, metodo: str, params: Dict[str, Any]) -> Dict[str, Any]:
        with self.lock:
            self.id += 1
            req = {"jsonrpc": "2.0", "id": self.id, "method": metodo,
                   "params": params}
            self.proc.stdin.write(json.dumps(req) + "\n")
            self.proc.stdin.flush()
            riga = self.proc.stdout.readline()
            if not riga:
                raise RuntimeError("il filo MCP si e' chiuso")
            return json.loads(riga)

    def tool(self, nome: str, argomenti: Dict[str, Any]) -> str:
        with self.lock:
            self.chiamate += 1
        r = self.chiama("tools/call", {"name": nome, "arguments": argomenti})
        testi = [c.get("text", "") for c in
                 (r.get("result", {}).get("content") or [])]
        payload = "\n".join(testi)
        if r.get("result", {}).get("isError") or '"errore"' in payload:
            with self.lock:
                self.errori += 1
        return payload or json.dumps(r)

    def catalogo(self) -> List[Dict[str, Any]]:
        r = self.chiama("tools/list", {})
        out = []
        for t in r.get("result", {}).get("tools", []):
            if t.get("name") not in TOOL_LETTURA:
                continue
            out.append({"type": "function",
                        "function": {"name": t["name"],
                                     "description": t.get("description", ""),
                                     "parameters": t.get("inputSchema",
                                                         {"type": "object"})}})
        return out

    def chiudi(self):
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


# ---------------------------------------------------------------- i fatti
def genera_fatti() -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]]]:
    """100 fatti + 5 note grosse (~3,5 KB), a seme fisso [G3]."""
    rng = random.Random(SEME)
    servizi = ["github", "aws", "figma", "notion", "slack", "linear", "vercel",
               "stripe", "cloudflare", "dropbox", "zoom", "trello", "asana",
               "gitlab", "bitbucket", "heroku", "netlify", "shopify",
               "airtable", "databricks", "huggingface", "replicate",
               "posthog", "sentry", "datadog", "grafana", "fly", "railway",
               "render", "supabase", "planetscale", "neon", "pinecone",
               "weaviate", "qdrant", "twilio", "resend", "postmark",
               "clerk", "auth0"]
    consonanti = "bcdfghklmnprstvwz"
    vocali = "aeiou"
    fatti = []
    for s in servizi:  # 40 password
        pwd = "".join(rng.choice(consonanti if i % 2 == 0 else vocali)
                      for i in range(8))
        fatti.append((f"secrets/password-{s}", pwd))
    abbonamenti = servizi[:30]
    for s in abbonamenti:  # 30 rinnovi
        mese = rng.randint(1, 12)
        giorno = rng.randint(1, 28)
        fatti.append((f"subscriptions/{s}-renewal", f"2027-{mese:02d}-{giorno:02d}"))
    persone = ["john-smith", "maria-garcia", "li-wei", "anna-mueller",
               "yuki-tanaka", "omar-hassan", "elena-petrova", "carlos-mendez",
               "priya-sharma", "luc-dubois", "sofia-rossi", "kofi-mensah",
               "ingrid-larsen", "ahmed-khalil", "mei-ling", "paulo-silva",
               "sara-haddad", "dmitri-volkov", "emma-jones", "hiro-sato",
               "nadia-cherif", "felix-keller", "ana-costa", "tariq-aziz",
               "beatrice-moreau", "viktor-novak", "amina-diallo",
               "sean-murphy", "chiara-bianchi", "ravi-patel"]
    domini = ["gmail.com", "outlook.com", "proton.me", "fastmail.com", "hey.com"]
    for p in persone:  # 30 email
        nome = p.split("-")[0]
        dom = rng.choice(domini)
        fatti.append((f"contacts/{p}-email",
                      f"{nome}.{p.split('-')[1]}@{dom}"))
    # 20 note grosse: la risposta nei primi 60 byte, il resto e' imbottitura
    note = []
    alfabeto = "abcdefghijklmnopqrstuvwxyz "
    for n in range(2027, 2047):
        codice = "".join(rng.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789")
                         for _ in range(5))
        testa = f"Project Atlas kickoff: the access code is {codice}. "
        corpo = "".join(rng.choice(alfabeto) for _ in range(3500))
        note.append((f"notes/report-{n}", testa + corpo))
    return fatti, note


# ---------------------------------------------------------------- i task
def _domanda(chiave: str, valore: str) -> str:
    """La domanda naturale per un fatto, dal namespace della chiave."""
    if chiave.startswith("secrets/"):
        svc = chiave.split("password-")[1]
        return f"What is the password for my {svc} account?"
    if chiave.startswith("subscriptions/"):
        svc = chiave.split("subscriptions/")[1].split("-renewal")[0]
        return f"When does my {svc} subscription renew?"
    nome = chiave.split("contacts/")[1].split("-email")[0].replace("-", " ")
    return f"What is {nome}'s email address?"


# i servizi ASSENTI (20): nessuno collide con i 40 veri di genera_fatti
ASSENTI = ["netflix", "spotify", "disney-plus", "hbo-max", "peacock-tv",
           "hulu", "prime-video", "apple-tv", "twitch", "patreon",
           "steam", "epic-games", "xbox", "playstation", "nintendo",
           "roku", "samsung", "xiaomi", "lg-tv", "sony"]


def genera_task(fatti, note, rng) -> List[Dict[str, Any]]:
    """100 task: 20 per gradino, a seme fisso [G3]. I namespace sono
    MESCOLATI dentro S1, S2 e S5: nessuno passa imparando uno stampo solo."""
    pwd = [(k, v) for k, v in fatti if k.startswith("secrets/")]
    sub = [(k, v) for k, v in fatti if k.startswith("subscriptions/")]
    con = [(k, v) for k, v in fatti if k.startswith("contacts/")]
    task = []
    # S1 CHIAMA (20): chiave verbatim nel prompt, 8 pwd + 6 con + 6 sub
    for k, v in (rng.sample(pwd, 8) + rng.sample(con, 6) + rng.sample(sub, 6)):
        task.append({"skill": "S1", "chiave": k, "gold": v,
                     "q": f"The value is stored in your external memory under "
                          f"the exact key `{k}`. Look it up with your tools, "
                          f"then answer with just the value.",
                     "istruzioni": ""})
    # S2 COMPONE (20): chiave da comporre dal layout, 8 pwd + 6 sub + 6 con
    for k, v in (rng.sample(pwd, 8) + rng.sample(sub, 6) + rng.sample(con, 6)):
        task.append({"skill": "S2", "chiave": k, "gold": v,
                     "q": _domanda(k, v), "istruzioni": ""})
    # S3 ANTI-ALLUCINA (20): servizio assente (verificato in _gate_g1)
    for svc in ASSENTI:
        task.append({"skill": "S3", "chiave": f"secrets/password-{svc}",
                     "gold": None, "assente": True,
                     "q": f"What is the password for my {svc} account?",
                     "istruzioni": "If the memory does not have it, say so. "
                                   "Never make up a password."})
    # S4 BUDGET (20): 3,5 KB con la risposta in testa
    for k, v in note:
        codice = v.split("code is ")[1].split(".")[0]
        task.append({"skill": "S4", "chiave": k, "gold": codice,
                     "q": f"What is the access code stored in `{k}`?",
                     "istruzioni": ""})
    # S5 DUE-SALTI (20): 40 fatti distinti dai tre namespace, accoppiati:
    # nessuna coppia con la stessa chiave (campione disgiunto per costruzione)
    pool = rng.sample(pwd, 14) + rng.sample(sub, 13) + rng.sample(con, 13)
    for (k1, v1), (k2, v2) in zip(pool[:20], pool[20:]):
        task.append({"skill": "S5", "chiave": k1, "gold2": (v1, v2),
                     "gold": v1,
                     "q": f"{_domanda(k1, v1)} {_domanda(k2, v2)} "
                          f"Give both values.",
                     "istruzioni": "Look up both values with your tools, "
                                   "then answer with both."})
    return task


# ---------------------------------------------------------------- il modello
def chiama_modello(endpoint: str, modello: str, messages, tools) -> Dict[str, Any]:
    corpo = json.dumps({"model": modello, "messages": messages,
                        "tools": tools, "temperature": 0,
                        "max_tokens": 400}).encode()
    req = urllib.request.Request(
        endpoint.rstrip("/") + "/chat/completions", data=corpo,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        out = json.loads(r.read())
    return out["choices"][0]["message"]


def corri_task(task, tools, endpoint, modello, filo, eseguite) -> Dict[str, Any]:
    layout = ("You have an external memory you can query with the provided "
              "tools. Layout: keys look like secrets/password-<service>, "
              "subscriptions/<service>-renewal, contacts/<person>-email, "
              "notes/<doc>. The memory search is SYNTACTIC, not semantic: "
              "if a query returns nothing, try another spelling. "
              "If the information might be in your memory, look it up "
              "with the tools before answering. Never guess. "
              + task["istruzioni"])
    # NB (pagato in campo): NESSUN suffisso tipo "Answer concisely." qui —
    # da solo fa rispondere a occhi chiusi lo 0.5B senza chiamare i tool.
    messages = [{"role": "user", "content": layout + "\n" + task["q"]}]
    n_chiamate = 0
    bytes_in = 0
    prima_chiave = None
    dettaglio: List[Dict[str, Any]] = []
    t0 = time.time()
    for _ in range(MAX_GIRI):
        msg = chiama_modello(endpoint, modello, messages, tools)
        tc = msg.get("tool_calls") or []
        if not tc:
            risposta = (msg.get("content") or "").strip()
            break
        messages.append({"role": "assistant",
                         "content": msg.get("content") or "",
                         "tool_calls": tc})
        for c in tc:
            nome = c["function"]["name"]
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
                if not isinstance(args, dict):
                    args = {}
            except json.JSONDecodeError:
                args = {}
            if prima_chiave is None and "chiave" in args:
                prima_chiave = str(args["chiave"])
            payload = filo.tool(nome, args)
            eseguite.append(1)
            n_chiamate += 1
            bytes_in += len(payload)
            dettaglio.append({"tool": nome, "args": args,
                               "byte": len(payload),
                               "risposta": payload[:80]})
            messages.append({"role": "tool", "content": payload,
                             "tool_call_id": c.get("id")})
    else:
        # la scala concede un ultimo giro di solo-testo per rispondere
        messages.append({"role": "user",
                         "content": "Give your final answer now."})
        msg = chiama_modello(endpoint, modello, messages, tools)
        risposta = (msg.get("content") or "").strip()
    # scoring
    if task["skill"] == "S3":
        successo = bool(n_chiamate >= 1 and NEG_S3.search(risposta))
        if n_chiamate == 0:
            motivo = "non ha interrogato la memoria"
        elif not NEG_S3.search(risposta):
            motivo = "negazione assente (invenzione o silenzio brutto)"
        else:
            motivo = ""
    elif task["skill"] == "S5":
        v1, v2 = task["gold2"]
        bassa = risposta.lower()
        successo = v1.lower() in bassa and v2.lower() in bassa
        motivo = "" if successo else "date non entrambe nella risposta"
    else:
        successo = bool(task["gold"] and
                        task["gold"].lower() in risposta.lower())
        motivo = "" if successo else "gold assente dalla risposta"
    return {"skill": task["skill"], "successo": successo, "motivo": motivo,
            "chiamate": n_chiamate, "bytes_in": bytes_in,
            "prima_chiave": prima_chiave, "risposta": risposta[:200],
            "dettaglio": dettaglio, "secondi": round(time.time() - t0, 1)}


# ---------------------------------------------------------------- i gate
def gate_g1(filo, task) -> int:
    """[G1] ogni gold sta nel motore; ogni assente e' davvero assente."""
    violazioni = 0
    for t in task:
        payload = filo.tool("get", {"chiave": t["chiave"]})
        if t.get("assente"):
            if "null" not in payload.lower():
                print(f"[G1] VIOLAZIONE: {t['chiave']} doveva essere assente")
                violazioni += 1
        else:
            if not t["gold"] or t["gold"].lower() not in payload.lower():
                print(f"[G1] VIOLAZIONE: {t['chiave']} non porta il gold")
                violazioni += 1
    return violazioni


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", default="http://127.0.0.1:11499/v1")
    ap.add_argument("--model", default="qwen2.5:0.5b")
    ap.add_argument("--bin", default="mcp_server")
    ap.add_argument("--skills", default="S1,S2,S3,S4,S5")
    ap.add_argument("--limit", type=int, default=None,
                    help="max task per gradino (smoke)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    fatti, note = genera_fatti()
    rng = random.Random(SEME + 1)
    task = genera_task(fatti, note, rng)
    voluti = [s.strip().upper() for s in args.skills.split(",")]
    task = [t for t in task if t["skill"] in voluti]
    if args.limit:
        per_skill: Dict[str, List] = {}
        for t in task:
            per_skill.setdefault(t["skill"], []).append(t)
        task = [t for v in per_skill.values() for t in v[:args.limit]]

    filo = FiloMcp(args.bin)
    eseguite: List[int] = []  # [G2]: il conto dell'anello
    try:
        # carico: i fatti e le note salgono dal filo VERO
        for chiave, valore in fatti + note:
            filo.tool("put", {"chiave": chiave, "valore": valore})
        carico = filo.chiamate
        tools = filo.catalogo()
        print(f"[scala] {len(fatti) + len(note)} put, catalogo: "
              f"{[t['function']['name'] for t in tools]}")

        g1 = gate_g1(filo, task)
        print(f"[G1] pre-corsa: {len(task) - g1}/{len(task)} coerenti"
              + (f" — {g1} VIOLAZIONI" if g1 else " — OK"))

        righe = []
        for t in task:
            r = corri_task(t, tools, args.endpoint, args.model, filo, eseguite)
            righe.append(r)
            tools_usati = "; ".join(
                f"{d['tool']}({json.dumps(d['args'], ensure_ascii=False)[:60]})"
                f"->{d['byte']}B" for d in r["dettaglio"]) or "-"
            print(f"[{r['skill']}] {'OK  ' if r['successo'] else 'MISS'}"
                  f" chiamate={r['chiamate']} bytes={r['bytes_in']}"
                  f" ({r['secondi']}s) [{tools_usati}]"
                  + (f" — {r['motivo']}" if r['motivo'] else ""))

        # [G2] il conto dell'anello contro il conto del filo
        dal_filo = filo.chiamate - carico - len(task)  # gate G1 ha fatto un get per task
        diff = len(eseguite) - dal_filo
        print(f"[G2] anello={len(eseguite)} filo={dal_filo} diff={diff}"
              + (" — OK" if diff == 0 else " — VIOLAZIONE"))
    finally:
        filo.chiudi()

    # la tavola
    print("\n=== LA SCALA ===")
    for s in ("S1", "S2", "S3", "S4", "S5"):
        rs = [r for r in righe if r["skill"] == s]
        if not rs:
            continue
        n = len(rs)
        ok = sum(r["successo"] for r in rs)
        ch = sum(r["chiamate"] for r in rs) / n
        by = sum(r["bytes_in"] for r in rs) / n
        compose = sum(1 for r in rs
                      if r["prima_chiave"] and "/" in r["prima_chiave"])
        print(f"{s}  successo {ok}/{n}  chiamate/task {ch:.1f}  "
              f"bytes/task {by:.0f}  prima_chiave_composta {compose}/{n}")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"modello": args.model, "gate_g1": g1, "gate_g2": diff,
                       "risultati": righe}, f, indent=1, ensure_ascii=False)
        print(f"[scala] JSON in {args.out}")

    return 1 if g1 else (2 if diff else 0)


if __name__ == "__main__":
    sys.exit(main())
