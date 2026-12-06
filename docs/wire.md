# The wire

ddbb speaks **MCP** (Model Context Protocol) over **JSON-RPC 2.0**, one JSON
object per line. Nothing else: no SSE, no chunked framing, no length prefix.
A line over **4 MiB** is refused — the wire is not a novel.

```text
client --> {"jsonrpc":"2.0","id":1,"method":"tools/call","params":{...}}  \n
server <-- {"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text",   \n
            "text":"{\"chiave\":\"nota/prova\"}"}]}}                      \n
```

Two shells speak the same wire: `mcp_server` on stdin/stdout (one client, the
pipe) and `mcp_gateway` on `127.0.0.1` (up to 16 clients, one owner). See
[gateway.md](gateway.md).

## The four methods

| Method | Answer |
| --- | --- |
| `initialize` | protocol version, capabilities, and `serverInfo` — including the **`modo`** of this db |
| `ping` | `{}` |
| `tools/list` | the catalogue of the *current mode/profile*, with JSON Schemas |
| `tools/call` | `{"name": …, "arguments": {…}}` → the verb's payload |

Anything else is `-32601 method sconosciuto`. A request without an `id` is a
**notification**: it is accepted and answered with *silence*, which is the
correct answer, not a dropped message.

`tools/call` accepts an English alias for every verb (`search` for `cerca`,
`open` for `apri`, `write` for `put`); the table is in
[verbs.md](verbs.md#english-aliases). The alias is resolved before anything
else, so it *is* the verb: same payload, same limits, same teaching error.

### The greeting carries the promise

```json
{"jsonrpc":"2.0","id":1,"result":{
  "protocolVersion":"…",
  "capabilities":{"tools":{}},
  "serverInfo":{"name":"…","version":"0.1.1","modo":"deterministico"}}}
```

`modo` is `deterministico`, `addestrata`, or `small` — chosen **at startup**
(`MOTORE_MCP_MODO`), never per call. A client therefore knows which contract it
bought without spending a round trip on the question. Every `cerca` answer
declares it again, so a log is self-describing.

## The tool result envelope

A verb's payload is a **JSON string** nested inside the MCP envelope:

```json
{"result":{"content":[{"type":"text",
  "text":"{\"chiave\":\"nota/prova\",\"valore\":\"hello\"}"}]}}
```

`isError: true` is added when the *call* failed in a way the model must see as
a failure (dirty argument, verb not in this profile, write refused). Inside the
payload, the verb's own `errore` object carries the teaching message. The two
levels are deliberate: transport-level failures and contract-level refusals
should not look alike.

## Error codes

| Code | Meaning here |
| --- | --- |
| `-32700` | the line is not JSON (and the wire is not renounced: the next line is read) |
| `-32600` | invalid request — no `method` |
| `-32601` | unknown method |
| `-32602` | invalid params — unknown tool, dirty argument value, out-of-range batch |
| `-32603` | internal — an allocation fell over while composing the answer |

`-32602` is where the pedagogy lives. A dirty argument does not produce
`"invalid"`: it says what was expected, what arrived, and what to do next.

```json
{"errore":{"argomento":"k","atteso":"un intero fra 1 e 8",
           "ricevuto":"2.5","suggerimento":"usa 2 oppure 3"}}
```

The same style covers the verbs a profile does not serve (the full table is in
[modes.md](modes.md)):

```text
"get" is not in this profile: use "apri"
"chiedi" is not in this profile: use "cerca"
"salva" is not served here and has no twin: this profile is complete
```

Two rules keep this honest. **Lenient parsing, strict syntax**: `k=2.5`,
`k="otto"`, a missing key all produce an error that teaches, and an argument
that is simply absent takes its default — but a malformed JSON line is a
`-32700`, never a guess. And **a silent absence is not an error**: a `get` on
a key that is not there returns `null`, because the model must be able to tell
"nothing" from "something broke".

## The `byte_max` budget

Context is the expensive resource, and the layer — not the model — decides how
much of it a call consumes. Any verb that can return several values accepts a
byte budget:

- `sbircia`, `tutto_di`, `chiedi`, `intervallo`, `cerca`, `prefill` take
  `byte_max` (bytes of the whole answer) and/or `valore_max` (bytes per value);
- values that fit go in whole; the first one that does not goes in **truncated,
  and says so** (`troncato: true`, `byte_totali: N`);
- the rest are omitted, and the count is returned (`omessi: N`).

A budgeted answer is never silently smaller than it looks. Measured on 2 261
requests from a live agent, this is what turns a 3 640-byte `get` into a
128-byte preview plus one declared flag — and the model can ask for more.

In the `small` profile there are no budget knobs at all: the cap is a fixed
128 bytes decided by the layer. Sending `byte_max` there returns the teaching
error instead of a knob, because a small model that is offered a knob will turn
it — badly.

## Determinism you can check

Two identical runs on the same db produce byte-identical answers, including
`cerca`'s ranking (confidence descending, then shorter key, then bytes) and the
whole payload. The bench asserts it: "due run identiche: la stessa classifica,
byte per byte". Nothing in the answer depends on wall time, hash order, or
which process asked first.
