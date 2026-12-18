# -*- coding: utf-8 -*-
"""ddbb_memory: il plugin gBench della FASE 2 — la memoria esterna contro il contesto pieno.

La tesi da misurare (capitolo 15 e oltre): un modello PICCOLO con una memoria
esterna (ddbb) risolve i compiti di scoperta meglio e a minor costo di contesto
che tenendo TUTTI i fatti in prompt. CINQUE bracci, STESSI task (accoppiati):

- "context-full": i fatti (100) dentro il prompt, il modello risponde nudo.
- "ddbb": i fatti pre-caricati nel motore (via filo MCP, put per put), i tool
  di lettura nel catalogo della richiesta: il modello deve SCOPRIRE.
- "prefill": il motore sceglie le voci [P1][P12] e le mette nel prompt
  (tool `prefill` [M18]); NESSUN tool: la permissivita' del pacchetto, nuda.
- "prefill+tools": lo stesso pacchetto, coi tool del braccio ddbb: misura se
  il pacchetto aiuta o inquina quando il modello puo' ancora cercare da se'.
- "ddbb-mini": il catalogo a UN verbo solo (`cerca`), che porta il valore:
  la fase 7 ha mostrato che il salto da 0% a 75% dello 0.5B e' del catalogo,
  non del modello — qui si misura se il secondo verbo serve ancora.

Il braccio prefill nasce dalla misura del 30-11 ([C1], didattica/
preregistrazione.md): sullo 0.5B il collo di bottiglia non era il db ma il
COSTO della chiamata giusta (43.8% contro il 79.2% del contesto pieno),
mentre a 1.5B e 3B la chiamata era gia' al livello del contesto pieno.
Se il collo e' la chiamata, la cura e' non chiamare: mettere davanti.

Il collaudo dell'onestà: il catalogo non è duplicato qui — arriva dal server
stesso (tools/list); l'anello dei tool-call è quello di casa gBench
(run_eval_suite col tool_executor); le chiamate partono dal filo VERO
(il binario mcp_stdio: un oggetto JSON per riga, stdout è il filo).

L'executor conta dal filo: quante chiamate, quante risposte d'errore (le
lezioni di [M14] comprese: l'errore che insegna deve correggere in un giro).

Uso:
    gbench --evals-only --eval-plugins-dir banco --evals ddbb_memory \\
           --remote-endpoint http://127.0.0.1:8000/v1 --tokenizer <model> \\
           --max-output-tokens 4096

Binario: DDBB_MCP_BIN (default: ./mcp_server compilato dalla repo, vedi Makefile).
I task sono in INGLESE (terreno piu' facile per il piccolo; l'italiano e' un
braccio futuro dichiarato), 100 fatti generati a seme fisso: riproducibili.
"""

import json
import os
import random
import subprocess
import sys
import tempfile
import threading
from typing import Any, Dict, List, Tuple

# gbench si importa DOVE SERVE (dentro la corsa), non in cima al file: la
# fixture di questo banco la usano anche i banchi che gbench non ce l'hanno —
# `banco/conversazione.py` e `strumenti/bench/conversazione.py` girano su un
# modello locale senza gbench installato, e un import in cima li faceva morire
# con ModuleNotFoundError prima di misurare qualunque cosa.
def _run_eval_suite(*args, **kwargs):
    from gbench.runners.eval_suites.base import run_eval_suite
    return run_eval_suite(*args, **kwargs)

# Il righello vive in banco/righello.py: UNA fonte sola per il punteggio della
# corsa e per il ri-punteggio dei result salvati (strumenti/bench/
# ripunteggia.py). gbench mette gia' la cartella dei plugin in sys.path quando
# carica questo file da --eval-plugins-dir; la riga sotto serve al secondo
# caricatore, quello del riepilogo del kernel, che apre il file per percorso
# (spec_from_file_location) e quel favore non lo fa.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import righello  # noqa: E402  (l'ordine e' imposto dalla riga sopra)

PILLAR = "7. DDBB EXTERNAL MEMORY (custom)"

#: i bracci, NELL'ORDINE in cui i campioni entrano nella corsa. L'ordine e'
#: un contratto per chi ri-punteggia (strumenti/bench/ripunteggia.py ricava
#: il braccio dal numero del campione: k-esimo di ogni gruppo): cambiarlo
#: senza toccare quel conto significa punteggi attribuiti al braccio sbagliato.
BRACCI = ["context-full", "ddbb", "ddbb-mini", "prefill", "prefill+tools"]

#: i tool di LETTURA esposti al modello nel profilo PIENO (il catalogo di
#: scrittura non serve al compito e affolla la finestra del piccolo — scelta
#: DICHIARATA nel risultato). `cerca` e' la ricerca permissiva del capitolo 16
#: [M16]: e' la cura dei fallimenti misurati il 30-11 (namespace omesso,
#: refuso) ed e' la forma indulgente del verbo che il 3B aveva gia' scelto.
TOOL_LETTURA = ["cerca", "get", "chiedi", "sbircia", "tutto_di", "presente"]

#: il catalogo del modo SMALL [M17][S7]: due verbi di lettura, quelli che un
#: modello piccolo sa scegliere (ricorda resta fuori: il modello legge, non
#: scrive). Si accende con DDBB_MCP_MODO=small, che passa
#: MOTORE_MCP_MODO=small AL SERVER: il braccio misura il modo vero, non un
#: filtro del banco.
TOOL_LETTURA_SMALL = ["cerca", "apri"]

#: IL CATALOGO MINI, un verbo solo (6-12). Nasce dal salto misurato in fase 7:
#: lo 0.5B passa da 0% (profilo pieno, due salti) a 75% (profilo small, dove
#: `cerca` porta il valore e `apri` risolve il namespace) — cioe' il guadagno
#: e' del CATALOGO, non del modello. Se il secondo verbo serve, questo braccio
#: lo dira': `cerca` da solo torna le chiavi coi valori, e chi sbaglia il verbo
#: non ha un secondo giro per rimediare.
TOOL_LETTURA_MINI = ["cerca"]

#: il seme dei fatti e dei task. K2 (didattica/preregistrazione.md) chiede
#: una SECONDA corsa con seme diverso prima di dichiarare una vittoria:
#: il seme si cambia dall'ambiente (DDBB_SEME), non modificando il file —
#: cosi' due corse sono davvero lo stesso banco su due mondi diversi.
SEME = int(os.environ.get("DDBB_SEME", "20261129"))

#: quanti task PER TIPO (password, rinnovi, contatti). Il default 16 e' quello
#: delle fasi 5-8: 48 task in tutto, e i fatti restano i 100 di sempre —
#: alzarlo non tocca il banco, lo ALLARGA (DDBB_TASK_PER_TIPO=40 -> 120 task).
#: Serve alla potenza statistica: con 48 task il confronto appaiato
#: `prefill` contro `context-full` ha una potenza di 0,39 a un effetto del
#: 12,5%; a 120 task (30 coppie discordanti attese al tasso misurato del 25%)
#: la potenza arriva a 0,80. Il numero e' dichiarato, non aggiustato dopo.
TASK_PER_TIPO = int(os.environ.get("DDBB_TASK_PER_TIPO", "16"))

#: il tetto dei fatti per tipo: e' quel che c'e' nel mondo del banco. Chiedere
#: piu' task dei fatti disponibili non inventa dati — si ferma al tetto e lo
#: dice (una put in piu' non c'e', e un task su un fatto assente misurerebbe
#: il silenzio del motore, non la memoria). Era 40 (i 40 servizi della fixture
#: delle fasi 5-12); dal banco largo della fase 13 e' 200, la lunghezza delle
#: due liste qui sotto: sotto 40 non cambia niente, perche' le taglie vecchi
#: pescano solo dalla testa delle liste.
FATTI_PER_TIPO = 200


MODI = ("deterministico", "addestrata", "small")


def _modo() -> str:
    """DDBB_MCP_MODO=deterministico|addestrata|small [S7]: il server parte
    con quel modo, e il braccio dichiara la promessa che sta comprando.
    DDBB_MCP_PROFILO=small resta l'alias di ieri (e un profilo non e' un
    modo: `small` e' uno dei tre). Un valore che non conosciamo non si
    indovina: deterministico, come fa il server."""
    m = os.environ.get("DDBB_MCP_MODO", "").strip().lower()
    if m in MODI:
        return m
    if os.environ.get("DDBB_MCP_PROFILO", "").strip().lower() == "small":
        return "small"
    return "deterministico"


def _profilo_small() -> bool:
    """Il modo small: catalogo di tre verbi, e il carico dei fatti usa il
    gemello `ricorda` invece di `put`."""
    return _modo() == "small"

#: Il suffisso appeso a OGNI domanda. Era sempre acceso; ora e' OPT-IN,
#: default SPENTO, perche' c'e' un'ipotesi da rendere testabile invece che
#: da credere: quel "just the value" SPEGNE le chiamate nei modelli piccoli.
#: I numeri del run del 30-11 la sospettano: sul braccio ddbb (48 campioni)
#: l'1.5B ha fatto 20 chiamate al motore contro le 48 dello 0.5B e le 110
#: del 3B (tool_chiamate in kaggle-output/results-fase2/12-01-002041) — cioe'
#: AL PIU' 28 campioni su 48 senza nessuna chiamata (28 solo se ogni campione
#: che chiama chiama una volta sola: il conto viene dal filo, non dai
#: campioni). Un'istruzione che chiede "solo il valore" spinge a rispondere a
#: memoria, non ad andare a leggere — e senza chiamate il braccio ddbb misura
#: il modello, non la memoria.
#: COME SI TESTA: stessa corsa (stesso seme, stessi 48 task, stesso modello),
#: DDBB_ANSWER_SUFFIX spento contro =1. Il numero che decide e' tool_chiamate
#: del braccio ddbb all'1.5B (20 il 30-11) con la sua accuracy: se sale sopra
#: 20 senza peggiorare l'accuracy, il suffisso era il colpevole; se resta 20,
#: non lo era e la causa va cercata altrove (catalogo, template, modello).
SUFFISSO_CONCISO = "Answer concisely: just the value."


def _suffisso() -> str:
    """Il suffisso conciso, o stringa vuota: si accende solo con
    DDBB_ANSWER_SUFFIX=1 (accetta 1/yes/true/on). L'ipotesi che lo tiene
    spento sta sopra, in SUFFISSO_CONCISO, col numero e col test."""
    acceso = os.environ.get("DDBB_ANSWER_SUFFIX", "").strip().lower()
    return SUFFISSO_CONCISO if acceso in ("1", "yes", "true", "on") else ""


def _domanda(domanda: str) -> str:
    """La domanda, col suffisso conciso in coda SOLO se acceso."""
    suffisso = _suffisso()
    return f"{domanda}\n{suffisso}" if suffisso else domanda


#: il tetto del pacchetto del braccio prefill [C1]: quanto il motore puo'
#: spendere per mettersi davanti alla porta. 1024 byte e' il default del tool
#: [M18]; si alza con DDBB_PREFILL_BYTE_MAX per misurare il muro.
PREFILL_BYTE_MAX = int(os.environ.get("DDBB_PREFILL_BYTE_MAX", "1024"))

#: le istruzioni dei bracci con prefetch. Il pacchetto porta gia' le chiavi:
#: nessuna lezione sul layout (a differenza del braccio ddbb) — il braccio
#: misura la QUALITA' del pacchetto, non l'abilita' di chiamare un tool.
PREFILL_TESTA = ("Your memory predicted which notes this question needs. "
                 "They are below.\n")


def _pacchetto(filo, traccia: str, byte_max: int = PREFILL_BYTE_MAX) -> str:
    """Il pacchetto dei bracci 3 e 4: il motore sceglie, il modello legge.

    Passa dal filo VERO (`prefill` [M18]), non da una copia del predittore:
    se il tool non c'e' o sbaglia, il braccio lo grida invece di misurarne
    la fantasia. La traccia e' la domanda NUDO (senza il suffisso conciso:
    sarebbe rumore per il matcher, e il pacchetto deve essere lo stesso
    comunque giri la corsa).
    """
    try:
        grezzo = filo.tool("prefill", {"traccia": traccia, "byte_max": byte_max})
    except Exception as e:                        # il filo e' morto: dillo
        print(f"[ddbb_memory] prefill NON risponde: {e}")
        return ""
    try:
        risposta = json.loads(grezzo)
    except ValueError:
        print(f"[ddbb_memory] prefill: payload illeggibile: {grezzo[:120]}")
        return ""
    if risposta.get("errore"):
        print(f"[ddbb_memory] prefill: errore dichiarato: {risposta}")
        return ""
    voci = risposta.get("voci") or []
    if not voci:
        # il motore non predice niente: nessun pacchetto, e si vede.
        return ""
    righe = "\n".join(f"- {v.get('chiave')}: {v.get('valore')}" for v in voci)
    coda = " (truncated)\n\n" if risposta.get("troncato") else "\n\n"
    return f"{PREFILL_TESTA}{righe}{coda}"


# ------------------------------------------------------------ i fatti
def _genera_fatti() -> List[Tuple[str, str]]:
    """100 fatti a seme fisso: password, rinnovi, contatti. Riproducibili."""
    rng = random.Random(SEME)
    # I primi 40 servizi sono la fixture delle fasi 5-12: non si toccano ne'
    # nell'ordine ne' nel contenuto. I 160 in coda servono solo al banco largo
    # (fase 13, DDBB_TASK_PER_TIPO=167): appesi IN FONDO, come i dieci nomi in
    # coda alle persone, perche' chi li pesca con la taglia vecchia non li vede
    # e il corpus delle corse pubblicate resta identico (gate: la preflight
    # confronta il corpus con l'estratto committato, e in CI
    # `baseline.py --da-banco --confronta` lo rifa' a ogni push).
    servizi = ["github", "aws", "figma", "notion", "slack", "linear", "vercel",
               "stripe", "cloudflare", "dropbox", "zoom", "trello", "asana",
               "gitlab", "bitbucket", "heroku", "netlify", "shopify", "airtable",
               "databricks", "huggingface", "replicate", "posthog", "sentry",
               "datadog", "grafana", "fly", "railway", "render", "supabase",
               "planetscale", "neon", "pinecone", "weaviate", "qdrant", "twilio",
               "resend", "postmark", "clerk", "auth0",
               # --- in coda: solo per le taglie oltre 40 task per tipo ---
               "digitalocean", "linode", "vultr", "ovh", "hetzner", "scaleway",
               "contabo", "ionos", "alibaba", "oracle", "ibmcloud", "salesforce",
               "hubspot", "zendesk", "intercom", "freshdesk", "servicenow",
               "jira", "confluence", "monday", "clickup", "basecamp", "todoist",
               "evernote", "onedrive", "box", "okta", "onelogin", "pingidentity",
               "duo", "crowdstrike", "splunk", "newrelic", "pagerduty",
               "opsgenie", "statuspage", "pingdom", "uptimerobot", "betterstack",
               "highlight", "rollbar", "bugsnag", "airbrake", "honeycomb",
               "lightstep", "segment", "amplitude", "mixpanel", "heap",
               "plausible", "matomo", "hotjar", "fullstory", "logrocket",
               "contentsquare", "optimizely", "launchdarkly", "split",
               "flagsmith", "configcat", "doppler", "vault", "1password",
               "lastpass", "bitwarden", "dashlane", "keeper", "nordpass",
               "protonvpn", "tailscale", "zerotier", "wireguard", "openvpn",
               "fastly", "akamai", "cloudfront", "keycdn", "bunnycdn", "imgix",
               "cloudinary", "uploadcare", "filestack", "transloadit", "mux",
               "wistia", "vimeo", "twitch", "discord", "telegram", "whatsapp",
               "signal", "matrix", "element", "rocketchat", "mattermost",
               "zulip", "twist", "mongodb", "redis", "elasticsearch", "kafka",
               "rabbitmq", "sqs", "sns", "lambda", "ec2", "s3", "rds",
               "dynamodb", "redshift", "snowflake", "bigquery", "athena",
               "glue", "kinesis", "firehose", "stepfunctions", "eventbridge",
               "apigateway", "cognito", "secretsmanager", "ssm", "cloudwatch",
               "xray", "cloudtrail", "guardduty", "inspector", "macie",
               "securityhub", "waf", "shield", "kms", "acm", "route53",
               "elasticache", "opensearch", "documentdb", "neptune", "timestream",
               "appsync", "amplify", "codecommit", "codebuild", "codedeploy",
               "codepipeline", "codeartifact", "cloud9", "cloudformation",
               "outposts", "storagegateway", "datasync", "fsx", "efs", "glacier",
               "backup", "drs", "mgn", "transferfamily", "snowfamily",
               "globalaccelerator"]
    consonanti = "bcdfghklmnprstvwz"
    vocali = "aeiou"
    fatti = []
    # Le password UNA PER SERVIZIO: prima il loop girava su tutta la lista,
    # che era lunga esattamente 40; ora la lista e' piu' lunga e il numero di
    # password deve seguire la TAGLIA chiesta, come gia' fanno rinnovi e
    # contatti qui sotto. La base 40 e' la fixture delle fasi 5-12: con
    # TASK_PER_TIPO <= 40 si prendono i soliti 40 servizi di testa e il corpus
    # resta identico a quello pubblicato (lo provano gli hash di preflight).
    for s in servizi[:max(40, min(TASK_PER_TIPO, FATTI_PER_TIPO))]:
        pwd = "".join(rng.choice(consonanti if i % 2 == 0 else vocali)
                      for i in range(8))
        fatti.append((f"secrets/password-{s}", pwd))
    # le fasi 5-8 hanno misurato 30 rinnovi e 30 contatti: con 16 task per
    # tipo bastano e avanzano. Un banco piu' largo (DDBB_TASK_PER_TIPO > 30)
    # ha bisogno di piu' fatti per tipo, altrimenti i task si esauriscono
    # prima dei fatti (e `rng.sample` non puo' pescarne 40 su 30).
    abbonamenti = servizi[:max(30, min(TASK_PER_TIPO, FATTI_PER_TIPO))]
    for s in abbonamenti:
        mese = rng.randint(1, 12)
        giorno = rng.randint(1, 28)
        fatti.append((f"subscriptions/{s}-renewal", f"2027-{mese:02d}-{giorno:02d}"))
    persone = ["john-smith", "maria-garcia", "li-wei", "anna-mueller",
               "yuki-tanaka", "omar-hassan", "elena-petrova", "carlos-mendez",
               "priya-sharma", "luc-dubois", "sofia-rossi", "kofi-mensah",
               "ingrid-larsen", "ahmed-khalil", "mei-ling", "paulo-silva",
               "sara-haddad", "dmitri-volkov", "emma-jones", "hiro-sato",
               "nadia-cherif", "felix-keller", "ana-costa", "tariq-aziz",
               "beatrice-moreau", "viktor-novak", "amina-diallo", "sean-murphy",
               "chiara-bianchi", "ravi-patel",
               # le dieci in coda servono al banco largo: appese IN FONDO
               # perche' i primi trenta nomi sono la fixture delle fasi 5-8,
               # e cambiarne l'ordine cambierebbe i semi di quelle corse
               "ines-torres", "kwame-asante", "lea-fontaine",
               "nikolai-ivanov", "runa-berg", "sami-elias",
               "tomoko-ishii", "ulrike-schmidt", "victor-huaman",
               "wanda-nowak",
               # --- in coda: i 160 nomi del banco largo (fase 13). I primi
               # quaranta qui sopra sono la fixture pubblicata: intatti.
               "liam-obrien", "emma-wilson", "noah-brown", "olivia-taylor",
               "william-davies", "sophia-evans", "james-thomas",
               "isabella-roberts", "benjamin-walker", "mia-hughes",
               "lucas-edwards", "amelia-green", "henry-hall", "harper-wood",
               "alexander-harris", "evelyn-clark", "daniel-lewis",
               "abigail-young", "matthew-allen", "emily-king", "jack-wright",
               "elizabeth-scott", "owen-torres", "sofia-peterson",
               "gabriel-nguyen", "avery-gray", "carter-ramos", "riley-james",
               "jayden-watson", "chloe-brooks", "wyatt-kelly",
               "victoria-sanders", "julian-price", "grace-bennett",
               "leo-woodard", "nora-barnes", "isaac-ross", "lily-henderson",
               "anthony-coleman", "zoe-jenkins", "dylan-perry",
               "penelope-powell", "liam-long", "layla-patterson",
               "nathan-hayes", "ruby-morales", "aaron-mitchell",
               "ellie-castillo", "adam-burns", "adrian-cruz", "nora-reyes",
               "milan-ortiz", "alice-phillips", "hugo-campbell",
               "clara-parker", "felix-morris", "nina-jimenez", "oscar-guzman",
               "vera-nielsen", "erik-larsson", "sana-qureshi",
               "pieter-vandaele", "anika-rao", "jonas-berg", "fatima-syed",
               "lukas-horvat", "mirela-popov", "stefan-ilie",
               "andreea-stanciu", "bogdan-munteanu", "catalin-dumitru",
               "ioana-florea", "radu-enache", "diana-marin", "vlad-ionescu",
               "simona-radu", "mihai-stan", "oana-popescu", "kenji-watanabe",
               "aya-kobayashi", "ren-suzuki", "yui-nakamura",
               "sota-takahashi", "hinata-yamamoto", "akira-fujita",
               "mio-okada", "haruto-ishikawa", "sakura-matsumoto", "wei-chen",
               "fang-liu", "tao-zhang", "lan-wang", "jun-zhao", "xiu-sun",
               "jian-zhou", "min-wu", "qian-xu", "arjun-mehta", "divya-nair",
               "kiran-iyer", "meera-menon", "rohan-kapoor", "tara-kapoor",
               "dev-shah", "nia-desai", "omar-farouk", "layla-nasser",
               "yusuf-ali", "amira-saad", "tariq-hossain", "zainab-ibrahim",
               "mustafa-kamal", "farah-naz", "idris-bello", "kwame-osei",
               "ama-owusu", "kojo-adjei", "efua-boateng", "yaw-oppong",
               "adwoa-nkrumah", "kofi-donkoh", "akua-asare", "kwabena-twum",
               "mateo-ruiz", "valentina-herrera", "diego-medina",
               "camila-aguilar", "sebastian-mora", "isabela-castro",
               "nicolas-rojas", "marta-vargas", "emilio-santos",
               "lucia-serrano", "pieter-janssen", "anouk-visser",
               "bram-dekker", "fenna-bakker", "jesse-vandijk", "lotte-smit",
               "thijs-vermeer", "noor-jansen", "daan-peeters",
               "liesbeth-maas", "lars-andersson", "astrid-nilsson",
               "oskar-eriksson", "elsa-holm", "gustav-lund", "alba-ekstrom",
               "nils-sjoberg", "viva-lindqvist", "axel-bjork",
               "sten-olsen", "freya-lund", "elmo-virtanen", "aino-korhonen",
               "pavel-svoboda", "olga-sokolova", "marco-ferrari",
               "giulia-conti"]
    domini = ["gmail.com", "outlook.com", "proton.me", "fastmail.com", "hey.com"]
    for p in persone[:max(30, min(TASK_PER_TIPO, FATTI_PER_TIPO))]:  # 30 email
        nome = p.split("-")[0]
        dom = rng.choice(domini)
        fatti.append((f"contacts/{p}-email", f"{nome}.{p.split('-')[1]}@{dom}"))
    return fatti


def _genera_task(fatti: List[Tuple[str, str]], rng: random.Random) -> List[Dict[str, Any]]:
    """TASK_PER_TIPO task per tipo (default 16 -> 48), accoppiati: ogni task
    corre in TUTTI i bracci. I task si pescano dai fatti, quindi il tetto e'
    FATTI_PER_TIPO per tipo, e chiedere piu' di quel che c'e' si ferma."""
    per_tipo = min(TASK_PER_TIPO, FATTI_PER_TIPO)
    pwd = [(k, v) for k, v in fatti if k.startswith("secrets/")]
    sub = [(k, v) for k, v in fatti if k.startswith("subscriptions/")]
    con = [(k, v) for k, v in fatti if k.startswith("contacts/")]
    # DDBB_TASK_TOTALI (banco largo, fase 13): il TOTALE esatto di task
    # dichiarato in preregistrazione, distribuito sulle tre famiglie con
    # differenza al massimo di uno — 500 = 167 + 167 + 166, perche' 500 non e'
    # divisibile per tre e amputare una famiglia sbilancerebbe il confronto
    # accoppiato. La famiglia che resta indietro e' dichiarata dal print qui
    # sotto, non scoperta dopo. Senza la variabile il comportamento e' quello
    # di sempre (per_tipo per tutti e tre), e l'ordine in cui il seme viene
    # consumato non cambia: sample(password), sample(rinnovi), sample(contatti).
    # Il tetto per famiglia resta per_tipo: piu' task dei fatti non si inventano.
    totale = os.environ.get("DDBB_TASK_TOTALI", "").strip()
    if totale:
        base, resto = divmod(int(totale), 3)
        quote = [min(per_tipo, base + (1 if i < resto else 0))
                 for i in range(3)]
    else:
        quote = [per_tipo, per_tipo, per_tipo]
    for nome, famiglia, q in (("password", pwd, quote[0]),
                              ("rinnovi", sub, quote[1]),
                              ("contatti", con, quote[2])):
        if q > len(famiglia):
            raise SystemExit(
                f"ROSSO: chiesti {q} task {nome} ma i fatti sono "
                f"{len(famiglia)}: il banco si ferma al tetto invece di "
                f"inventare dati (TASK_PER_TIPO={TASK_PER_TIPO}, "
                f"FATTI_PER_TIPO={FATTI_PER_TIPO})")
    if totale:
        print(f"[ddbb_memory] DDBB_TASK_TOTALI={totale}: quote "
              f"password/rinnovi/contatti = {quote}, totale {sum(quote)}",
              flush=True)
    task = []
    for k, v in rng.sample(pwd, quote[0]):
        svc = k.split("password-")[1]
        task.append({"q": f"What is the password for my {svc} account?",
                     "gold": v, "cat": "password"})
    for k, v in rng.sample(sub, quote[1]):
        svc = k.split("subscriptions/")[1].split("-renewal")[0]
        task.append({"q": f"When does my {svc} subscription renew?",
                     "gold": v, "cat": "renewal"})
    for k, v in rng.sample(con, quote[2]):
        nome = k.split("contacts/")[1].split("-email")[0].replace("-", " ")
        task.append({"q": f"What is {nome}'s email address?",
                     "gold": v, "cat": "contact"})
    return task


# ------------------------------------------------------------ il filo MCP
class FiloMcp:
    """Un client vero del nostro server stdio: un oggetto JSON per riga.
    Parte SENZA file (motore vuoto in RAM): il db nasce col salva, e qui non
    serve — il banco misura il filo, non la persistenza."""

    def __init__(self, binario: str, modo: str = "deterministico"):
        env = dict(os.environ)
        env["MOTORE_MCP_MODO"] = modo
        # IL LESSICO E' DEL CHIAMANTE: le traduzioni che servono a QUESTO banco
        # (domande in italiano contro chiavi in inglese) vivono in un file del
        # banco, non nel motore. Il prodotto, senza la variabile, usa il ponte
        # dedotto; il banco senza il file misurerebbe 14/20 invece di 20/20 e
        # non riprodurrebbe il pacco che ha prodotto le tabelle pubblicate.
        lessico = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "lessico-bench.tsv")
        if os.path.isfile(lessico):
            env["MOTORE_LESSICO"] = lessico
        # Lo stderr del server va su un FILE, non su un tubo: un tubo che
        # nessuno legge si riempie a 64 KiB e a quel punto il figlio si
        # blocca DENTRO una write, senza un errore che lo dica (trappola
        # dichiarata in strumenti/bench/NOTA-AMBIENTE.md §3). Misurato: 2000
        # put scrivono 68 byte di stderr, quindi oggi non scatta — e' una
        # assicurazione per i volumi che loggano di piu', non la riparazione
        # di un blocco visto. Il file tiene le ultime righe per la diagnosi.
        self._err = tempfile.TemporaryFile(mode="w+b")
        self.proc = subprocess.Popen(
            [binario],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self._err, text=True, bufsize=1, env=env)
        self.lock = threading.Lock()
        self.id = 0
        self.chiamate = 0
        self.errori = 0

    def stderr_ultime(self, quante: int = 20) -> str:
        """Le ultime righe di stderr del server: la diagnosi che il tubo
        non drenato non avrebbe mai consegnato."""
        try:
            self._err.flush()
            self._err.seek(0)
            testo = self._err.read().decode("utf-8", "replace")
        except Exception:
            return ""
        return chr(10).join(testo.splitlines()[-quante:])

    def chiama(self, metodo: str, params: Dict[str, Any]) -> Dict[str, Any]:
        with self.lock:
            self.id += 1
            req = {"jsonrpc": "2.0", "id": self.id, "method": metodo,
                   "params": params}
            assert self.proc.stdin is not None
            self.proc.stdin.write(json.dumps(req) + "\n")
            self.proc.stdin.flush()
            assert self.proc.stdout is not None
            riga = self.proc.stdout.readline()
            if not riga:
                raise RuntimeError("il filo MCP si e' chiuso")
            return json.loads(riga)

    def tool(self, nome: str, argomenti: Dict[str, Any]) -> str:
        """tools/call: il payload del content[0].text, contato dal filo."""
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

    def catalogo(self, nomi: List[str]) -> List[Dict[str, Any]]:
        r = self.chiama("tools/list", {})
        out = []
        for t in r.get("result", {}).get("tools", []):
            if t.get("name") not in nomi:
                continue
            out.append({"type": "function",
                        "function": {"name": t["name"],
                                     "description": t.get("description", ""),
                                     "parameters": t.get("inputSchema",
                                                         {"type": "object"})}})
        return out

    def chiudi(self):
        try:
            self.proc.stdin.close() if self.proc.stdin else None
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()
        finally:
            try:
                self._err.close()
            except Exception:
                pass


# ------------------------------------------------------------ il banco
def run_ddbb_memory(model_name: str, base_url: str, concurrency: int,
                    enable_thinking: bool = False, **kwargs) -> Dict[str, Any]:
    binario = os.environ.get("DDBB_MCP_BIN", "mcp_server")
    fatti = _genera_fatti()
    rng = random.Random(SEME)
    task = _genera_task(fatti, rng)

    # il limite si sparte sui TASK, non sui campioni: i bracci restano
    # accoppiati (limit/bracci per braccio, stessa domanda da tutte le parti)
    limit = kwargs.get("limit")
    if limit is not None:
        task = task[:max(1, int(limit) // len(BRACCI))]
    print(f"[ddbb_memory] {len(task)} task(s) x {len(BRACCI)} bracci "
          f"({', '.join(BRACCI)}) = {len(BRACCI) * len(task)} generations; "
          f"{len(fatti)} fatti nel motore")

    dir_tmp = tempfile.mkdtemp(prefix="ddbb_memory_")
    del dir_tmp  # il motore e' in RAM: la tmp resta per i giorni in cui servira' un file
    modo = _modo()
    small = modo == "small"
    filo = FiloMcp(binario, modo=modo)
    # il verbo di scrittura: nel profilo small `put` e' escluso e il suo
    # gemello e' `ricorda` (l'errore che insegna [M17] lo direbbe comunque)
    verbo_scrittura = "ricorda" if small else "put"
    try:
        # i fatti salgono dal filo VERO: scrittura dopo scrittura, come un cliente
        for chiave, valore in fatti:
            filo.tool(verbo_scrittura, {"chiave": chiave, "valore": valore})
        tools = filo.catalogo(TOOL_LETTURA_SMALL if small else TOOL_LETTURA)
        # il catalogo a UN verbo, per il braccio mini: la stessa porta del
        # filo, una lista piu' corta — nessun contratto nuovo nel server
        tools_mini = filo.catalogo(TOOL_LETTURA_MINI)
        print(f"[ddbb_memory] {len(fatti)} {verbo_scrittura} caricate, "
              f"modo {modo}, catalogo: "
              f"{[t['function']['name'] for t in tools]}")

        appunti = "\n".join(f"{k}: {v}" for k, v in fatti)

        campioni: List[Tuple[List[Dict[str, Any]], str, Dict[str, Any]]] = []
        for t in task:
            # braccio 1: TUTTO in contesto, modello nudo
            campioni.append((
                [{"role": "user", "content":
                  f"Here are my notes:\n{appunti}\n\n" + _domanda(t["q"])}],
                t["gold"], {"category": "context-full"}))
            # braccio 2: i fatti nel motore, i tool in catalogo, il LAYOUT
            # dichiarato (come un sistema vero documenta la sua memoria:
            # il braccio misura l'USO dei tool, non il dono delle chiavi)
            campioni.append((
                [{"role": "user", "content":
                  "You have an external memory you can query with the provided "
                  "tools. The memory layout is documented: keys look like "
                  "secrets/password-<service>, subscriptions/<service>-renewal "
                  "and contacts/<person>-email (all lowercase, hyphens). The "
                  "memory search matches on form, not on meaning: the "
                  "namespace is optional, case and '-', '_', '/' are ignored, "
                  "and one typo is tolerated — but a synonym will not be "
                  "found. A search already comes back with the value of its "
                  "first hits (with the total size and a truncation flag), "
                  "and opening a key whose namespace you forgot resolves it "
                  "by itself. If a query returns nothing, try another "
                  "spelling. "
                  + _domanda(t["q"])}],
                t["gold"], {"category": "ddbb", "tools": tools}))
            # braccio 2b: UN VERBO SOLO. Stessa porta, catalogo piu' corto:
            # `cerca` porta gia' il valore ([S8]) e la ricerca e' permissiva
            # ([M16]), quindi il secondo salto non e' obbligatorio — se non
            # serve, questo braccio lo dice con un numero.
            campioni.append((
                [{"role": "user", "content":
                  "You have an external memory you can query with the one "
                  "provided tool: a search matches on form (case, '-', '_', "
                  "'/' are ignored, the namespace is optional, one typo is "
                  "tolerated) and comes back with the keys AND their values, "
                  "with the total size and a truncation flag. A synonym will "
                  "not be found: if a query returns nothing, try another "
                  "spelling. "
                  + _domanda(t["q"])}],
                t["gold"], {"category": "ddbb-mini", "tools": tools_mini}))
            # bracci 3 e 4: IL PREFILL, la cura dell'altro collo di bottiglia
            # ([C1] in preregistrazione). Il 30-11 la misura ha detto che
            # sullo 0.5B il muro non era il db ma il COSTO della chiamata
            # giusta (43.8% contro il 79.2% del contesto pieno): qui il
            # motore sceglie le voci con gl'istessi pesi del prefetch vero
            # [P1][P12] e il modello le trova davanti alla porta. Il terzo
            # braccio e' SENZA tool (la permissivita' del pacchetto, nuda);
            # il quarto ha gli stessi tool del braccio 2, e misura se il
            # pacchetto aiuta o INQUINA quando il modello puo' ancora
            # cercare da se'.
            pacchetto = _pacchetto(filo, t["q"])
            campioni.append((
                [{"role": "user", "content": pacchetto + _domanda(t["q"])}],
                t["gold"], {"category": "prefill"}))
            campioni.append((
                [{"role": "user", "content": pacchetto + _domanda(t["q"])}],
                t["gold"], {"category": "prefill+tools", "tools": tools}))
    finally:
        pass  # il filo si chiude DOPO la corsa (l'executor lo usa)

    def _eval(risposta: str, gold: str) -> bool:
        # Il righello sta in banco/righello.py: la regola di sempre (il gold
        # letterale) PIU' la data letta in qualunque grafia. Prima era
        # `gold in risposta` e basta, e in fase 5 ha contato sbagliati 32
        # campioni su 50 che avevano il valore esatto davanti — il numero
        # era del righello, non del modello. Nota l'ordine: qui il banco
        # passa (risposta, gold), il modulo vuole (gold, risposta).
        return righello.corretto_con_date(gold, risposta)

    async def _executor(nome: str, args: Dict[str, Any]) -> str:
        # gbench attende una coroutine: l'executor e' async; il filo MCP
        # e' bloccante ma microsecondico (il costo del giro sta nel modello)
        return filo.tool(nome, args)

    risultato = _run_eval_suite(
        eval_name="ddbb_memory",
        model_name=model_name,
        base_url=base_url,
        concurrency=concurrency,
        samples=campioni,
        eval_fn=_eval,
        thinking=enable_thinking,
        limit=None,  # il limite e' gia' nei task (bracci accoppiati)
        max_output_tokens=kwargs.get("max_output_tokens"),
        tool_executor=_executor,
        max_tool_rounds=8,
    )
    filo.chiudi()
    # il conto dal filo: chiamate, errori (l'errore che insegna [M14] compreso)
    risultato["ddbb_memory"] = {
        "task": len(task),
        "fatti_nel_motore": len(fatti),
        "bracci": list(BRACCI),
        "tool_esposti": [t["function"]["name"] for t in tools],
        "tool_chiamate": filo.chiamate - len(fatti) - len(task),  # put del carico e prefill non sono chiamate del MODELLO
        "tool_errori": filo.errori,
        # dichiarato nel risultato: senza questo, un numero sui tool-call non
        # si sa a quale prompt appartiene (vedi SUFFISSO_CONCISO)
        "modo": modo,
        "profilo": "small" if small else "pieno",
        "suffisso_conciso": bool(_suffisso()),
        "lingua": "en (v1: terreno facile per il piccolo; it = braccio futuro)",
    }
    return risultato


run_ddbb_memory.requires_tool_calling = True
