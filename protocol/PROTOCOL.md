# Muse Remote Control — Wire Protocol v1

The device↔bridge protocol for **muse-remote-control**. It is deliberately
small: one WebSocket connection, JSON control messages, and binary frames for
audio. The same protocol is spoken by all three client types —

- **hardware** — the M5Stack StickS3 firmware (`firmware/`),
- **laptop** — the web client served by the bridge (`bridge/web/`),
- **simulator** — the software device used for tests (`bridge/simulator.py`).

The bridge does not distinguish client types beyond the `kind` a client
announces in `hello`. Anything that can open a WebSocket and follow this
document can be a Muse remote.

## One hub, every screen the same (multi-client sync)

The bridge is the **single source of truth** for the session. It holds,
server-side:

- the current Muse **state** (see `state` below),
- the latest **display** line,
- a bounded **event history** — the shared session feed: commands, voice
  captures (with transcripts), actions, and state changes, newest last,
  capped at the **last 50 events**, each with a monotonically increasing
  `seq`.

No client holds private session state. Every client — StickS3, laptop,
phone — is a *view* onto that one hub state:

- **Snapshot on join.** Right after `hello`, the bridge sends `welcome` and
  then a `state_snapshot` carrying the current state, display line, and the
  full event history. A client that connects late sees exactly what every
  other client sees.
- **Broadcast updates.** Every change — a state change from the Muse side,
  a command or action from *any* client — is broadcast to **all** connected
  clients (`state`, `display`, `event` messages). The originating client
  receives the same `event` broadcast as everyone else, so all feeds stay
  identical.
- **Reconnect = resync.** There is no delta protocol in v1: a client that
  drops and reconnects simply re-sends `hello` and takes a fresh snapshot.
  The snapshot *is* the resync.
- History lives in bridge memory; a bridge restart starts a fresh history
  (the current state survives via `state.json`).

## Transport

- One WebSocket (RFC 6455) connection per device, to `ws://<bridge-host>:8765/ws`.
- Control messages are **JSON text frames**, one message per frame.
- Audio is carried in **binary frames** between `ptt_start` and `ptt_end`.
  (A JSON `audio_chunk` variant with base64 data is also accepted — see below —
  for clients where binary frames are awkward.)
- All messages carry `"v": 1`. Unknown message types must be ignored, not
  treated as errors.
- WebSocket-level ping/pong is used for liveness; the bridge pings every 20 s
  and drops connections that do not answer within 10 s.

## Message catalog

### device → bridge

| type         | purpose |
|--------------|---------|
| `hello`      | First message on connect. Announces the device. |
| `ptt_start`  | Push-to-talk pressed: an audio capture is starting. |
| *(binary)*   | Audio chunks for the open capture (the `audio_chunk` channel). |
| `audio_chunk`| JSON alternative to binary frames: base64 audio data. |
| `ptt_end`    | Push-to-talk released: the capture is complete. |
| `command`    | A typed/queued text command (no audio). |
| `action`     | A quick-action button press. |

### bridge → device

| type             | purpose |
|------------------|---------|
| `welcome`        | Reply to `hello`; confirms the session and protocol version. |
| `state_snapshot` | The full shared session (state + display + event history). Sent once, right after `welcome`. |
| `state`          | Muse's current state. Broadcast to all clients on every change. |
| `display`        | A transient display line (e.g. "Stop requested"), independent of state. Broadcast to all clients. |
| `event`          | A new entry in the shared event history. Broadcast to all clients, including the one that caused it. |
| `ack`            | Confirms a `command`, a completed `ptt_end`, or an `action` — sent to the originating client only. |

## Messages in detail

### `hello` (device → bridge)

```json
{
  "v": 1,
  "type": "hello",
  "device_id": "sticks3-desk-01",
  "name": "Desk Stick",
  "kind": "hardware",
  "caps": ["audio", "display", "actions"],
  "fw": "0.1.0",
  "token": "optional-shared-secret"
}
```

- `kind` is one of `hardware`, `laptop`, `simulator` (informational only).
- `caps` lists what the device can do: `audio` (can send PTT audio),
  `display` (can show state/display messages), `actions` (has action buttons).
- `token` is required only when the bridge is started with
  `MUSE_REMOTE_TOKEN` set; on a trusted home LAN it can stay unset.

### `welcome` (bridge → device)

```json
{ "v": 1, "type": "welcome", "session": "9f2c…", "server": "muse-remote-bridge/0.1.0" }
```

Immediately followed by a `state_snapshot`, so a device always paints the
full shared session — state, display line, and history — right after
connecting.

### `state_snapshot` (bridge → device, on join only)

```json
{
  "v": 1,
  "type": "state_snapshot",
  "state": "working",
  "text": "Rendering the Swallow film clips…",
  "display": { "line1": "Stop requested", "line2": "Muse will confirm" },
  "history": [
    { "seq": 41, "ts": "2026-12-07T20:49:11Z", "kind": "command",
      "device": "laptop", "summary": "book the ferry for Friday" },
    { "seq": 42, "ts": "2026-12-07T20:50:02Z", "kind": "voice",
      "device": "sticks3-desk-01", "summary": "turn on the kitchen lights" }
  ],
  "ts": "2026-12-07T20:52:00Z"
}
```

- `state` / `text` — the current Muse state, exactly as in a `state` message.
- `display` — the latest display line, or `null`.
- `history` — the shared event history, oldest first, at most 50 entries.
  An event's `summary` is the human-readable line every client shows in its
  session feed: the command text, the voice transcript (or `"voice note"`
  when no transcriber ran), the action name, or the state text.

### `event` (bridge → all devices)

```json
{
  "v": 1, "type": "event",
  "event": { "seq": 43, "ts": "…", "kind": "action",
             "device": "iphone", "summary": "approve" }
}
```

Sent whenever a new entry lands in the shared history: a `command`, `voice`,
or `action` from any client, or a `state` change from the Muse side
(`kind: "state"`, `device: "bridge"`). Clients append it to the feed they
rendered from the snapshot; if an event's `seq` is not exactly one more than
the last seen, the client has missed something and should reconnect for a
fresh snapshot.

### `state` (bridge → device)

```json
{
  "v": 1,
  "type": "state",
  "state": "working",
  "text": "Rendering the Swallow film clips…",
  "ts": "2026-12-07T20:52:00Z"
}
```

`state` is exactly one of:

| value     | meaning                                   | suggested colour |
|-----------|-------------------------------------------|------------------|
| `idle`    | Muse is idle, nothing running.          | grey             |
| `working` | Muse is busy on something.              | blue             |
| `waiting` | Muse needs the human — a decision, a tap.| amber            |
| `done`    | The last job finished.                    | green            |
| `error`   | Something failed and Muse stopped.        | red              |

(The taxonomy is our four-state core plus `error`, informed by the six-state
machines of claude-pager / ClaudePanel — their `thinking` and `compacting`
fold into our `working`, with the detail carried by the text line; their
`blocked` is our `waiting`.)

`text` is one short line (≤ ~80 chars) for the device screen. Devices should
wrap or truncate gracefully — a StickS3 screen fits roughly 20 chars × 8 lines.

### `display` (bridge → device)

```json
{ "v": 1, "type": "display", "line1": "Stop requested", "line2": "Muse will confirm", "ts": "…" }
```

A transient note, independent of the state machine. Devices show it until the
next `state` or `display` message arrives.

### `ptt_start` (device → bridge)

```json
{ "v": 1, "type": "ptt_start", "id": "a1b2c3", "format": "pcm16", "sample_rate": 16000 }
```

- `id` is chosen by the device and unique per capture on that connection.
- `format` describes the audio that will follow in binary frames:
  `pcm16` (raw little-endian 16-bit PCM, `sample_rate` given),
  `wav`, `webm-opus` (what a browser's MediaRecorder usually produces),
  or `mp3`.

### binary frames (the `audio_chunk` channel)

Raw audio bytes for the currently open capture, in order. Chunk size is the
sender's choice (the firmware uses ~4 KB; the laptop client ~16 KB). The
bridge concatenates them; the total is confirmed by `ptt_end`.

### `audio_chunk` (device → bridge, JSON alternative)

```json
{ "v": 1, "type": "audio_chunk", "id": "a1b2c3", "seq": 0, "data_b64": "…" }
```

Same semantics as binary frames, for clients that cannot send binary easily.
Binary frames are preferred — base64 costs ~33% more bytes.

### `ptt_end` (device → bridge)

```json
{ "v": 1, "type": "ptt_end", "id": "a1b2c3", "bytes": 48210, "duration_ms": 3010 }
```

On `ptt_end` the bridge saves the assembled audio, runs the configured
transcriber (if any), appends a `voice` record to the command inbox, and
replies with an `ack` (below) that echoes the transcript when one exists.

### `command` (device → bridge)

```json
{ "v": 1, "type": "command", "id": "c-1042", "text": "book the ferry for Friday" }
```

A text command with no audio — the laptop client's type-and-send box, or a
device without a mic. Appended to the inbox as a `command` record and `ack`ed.

### `action` (device → bridge)

```json
{ "v": 1, "type": "action", "id": "c-1043", "action": "approve" }
```

`action` is one of:

| value     | meaning |
|-----------|---------|
| `status`  | "Tell me what's happening." The bridge immediately replies with a fresh `state` message. |
| `approve` | The human approves whatever Muse is waiting on. Recorded in the inbox for Muse to act on. |
| `stop`    | The human wants the current work stopped. Recorded in the inbox; the bridge also shows a `display` confirmation. |

Devices may send other action strings; the bridge records them verbatim.
Only the three above have defined bridge behaviour in v1.

### `ack` (bridge → device)

```json
{ "v": 1, "type": "ack", "id": "a1b2c3", "ok": true, "detail": "heard: turn on the kitchen lights" }
```

- `id` echoes the `id` of the message being acknowledged.
- For a voice capture, `detail` carries the transcript when a transcriber is
  configured (`"heard: …"`), or `"stored (no transcriber configured)"`
  otherwise. The audio file is kept either way.

## The Muse side of the bridge

The bridge is a mailbox, not a brain. It keeps three things in its home
directory (`~/.muse-remote/` by default):

- `state.json` — the current state. Muse (or any local script) sets Muse's
  state by writing this file or by `POST /state` on the bridge's HTTP port;
  the bridge broadcasts it to every connected device.
- `inbox.jsonl` — one JSON record per line for everything a device sent:
  `{"kind": "voice"|"command"|"action", "device": "…", "ts": "…", …}`.
  A Muse session polls this file to pick up commands. Voice records carry
  `file` (the saved audio) and `transcript` (when a transcriber ran).
- `audio/` — the saved PTT captures, named by capture id.

HTTP endpoints on the same port as the WebSocket:

| route         | purpose |
|---------------|---------|
| `GET /`       | The laptop client page. |
| `GET /healthz`| `{"ok": true}` — liveness. |
| `GET /state`  | The current state as JSON. |
| `POST /state` | Set the state: `{"state": "working", "text": "…"}`. Broadcast to all devices. An optional `"display": {"line1": "…", "line2": "…"}` is forwarded as a `display` message. |

## Local Skydive HTTP extension

This is a separate loopback-only UI on the same bridge; the WebSocket
protocol and existing clients remain in place. No external relay or
automatic execution is added.

| Route | Result |
|---|---|
| `GET /skydive` | Local browser form; contains no private inbox data. |
| `POST /skydive/command` | Requires local peer, exact local Host/Origin, JSON, and existing `MUSE_REMOTE_TOKEN` in `Authorization: Bearer …`. Body is exactly `{"id":"<32 lowercase hex characters>","text":"<1–2000 characters>"}`. |
| `POST /skydive/messages` | Same authentication; body is `{}`. Reads only direct Muse-to-Skydive files from the configured local SwarmBus folder, with verified/unsigned/invalid/unverified signature labels. |
| `POST /skydive/receipt` | Same authentication; body is exactly `{"id":"<request-id>"}`. Returns queued, received, or declined, never an execution/approval claim. |

The inbound view uses the pre-existing local synced folder (`MUSE_REMOTE_SWARMBUS_DIR`), not an external endpoint. It does not dispatch outbound requests or treat incoming text as instructions.

The command path appends to the existing `inbox.jsonl`, with the same
`command` kind, plus `source: skydive` and `requires_owner_approval: true`.
It broadcasts the normal command event to existing clients. A reply of
`{"ok":true,"id":"…","status":"queued","duplicate":false}` is a
queue receipt only. A repeated ID with the same text gives the existing
receipt (`duplicate:true`); a different text with the same ID fails.
A missing token, unknown origin, malformed request or unverifiable inbox
fails closed. No secrets are copied to the record or saved by the page.
No offline automatic replay: manually retry the same ID.

Local Muse may inspect pending requests using `ctl.py skydive-pending`
and write a receipt for a request it actually read via `ctl.py
skydive-receipt <id> received|declined`. Receipts are appended to
`skydive-receipts.jsonl`; only the local consumer creates them. Use one
bridge writer and one local receipt writer. This protocol does not claim
exactly-once execution or authenticate the identity of local filesystem
writers. The bridge is still a mailbox. Do not feed request text to a
shell or treat it as owner consent.

### Remembered browser session

The explicit authenticated `POST /skydive/pair` (empty JSON object and
existing Bearer token) issues a seven-day random session cookie with
`Secure; HttpOnly; SameSite=Strict; Path=/skydive` and no Domain.
`POST /skydive/session` checks current remembered status; `POST /skydive/forget`
revokes the current cookie and clears it. All require the existing exact
local origin. Only the server's keyed digest and expiration are persisted;
no pairing token or raw cookie is saved in the session file or JS storage.
An expired, revoked or unverified session fails closed. The cookie is not
approval or authority for the request text.

### Opt-in direct Skydive publication

With `MUSE_REMOTE_SKYDIVE_DIRECT=1` and a verified locally protected
Skydive identity, an explicit new paired request is assigned a stable
SwarmBus envelope ID, `swarmbus-<epoch-ms>-skydive-muse`, before appending
it to the existing local inbox. The signed request includes the original
request ID and `requires_owner_approval: true`. The bridge publishes the
detached SSHSIG in namespace `swarmbus` and then the JSON in the existing
local Syncthing folder. A successful reply is `status: published`, with
`bus_id`. This is local publication only. Same-ID retries do not overwrite
or duplicate the pair; old queue-only records are never retro-sent.

`/skydive/receipt` reports `published` after verifying the local pair, and
`received` or `declined` only when an authenticated Muse acknowledgment
explicitly cites the request ID (or a local-operator receipt for legacy
queue-only requests, separately labelled). `verified_legacy` means
the raw signature is verified on a legacy message lacking a body-level
envelope ID; a conflicting ID is still unverified.

The key provisioning function is local-owner-only and explicit:
`swarmbus_outbound.provision(home, hub)`. The private seed is protected at
rest by Windows DPAPI, not synced; only the public key is registered.
The feature depends on `cryptography` and `pywin32`. It does not provide
independence from other local processes running as the same Windows user.

When token authentication is configured, the WebSocket bridge now
requires a successful hello before processing non-hello messages.
`POST /state` also requires the existing token; local `ctl.py display`
sends it from the environment. The general laptop page supports manual
pairing and waits for a successful hello before flushing its outbox.
Existing LAN clients with no token remain unchanged; Skydive always
requires a token and loopback.

## Errors and edge cases

- A second `hello` on one connection replaces the first registration.
- `ptt_end` with no open capture is `ack`ed with `ok: false`.
- Binary frames with no open capture are dropped.
- Oversize captures (> 25 MB assembled) are truncated and noted in the inbox
  record.
- If the bridge restarts, devices reconnect and re-`hello`; the current state
  is re-sent in the snapshot from `state.json`, and the event history starts
  empty.

## Versioning

`v` is the protocol version. v1 is this document. Compatible additions
(new optional fields, new action strings) do not bump the version; breaking
changes do.
