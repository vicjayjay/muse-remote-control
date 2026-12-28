# Muse Remote Control

**A desk remote for Muse — one button to talk, one screen that always
shows what Muse is doing, on every device at once.**

**Repository:** https://github.com/vicjayjay/muse-remote-control — MIT licensed (see `LICENSE`).

Hold the big button on a StickS3, speak, release: your words land in Muse's
inbox. Glance at any screen — the stick on your desk, a page on your laptop,
your phone — and you see the same thing: Muse is *working*, *waiting for
you*, *done*, plus the last things either of you said. Tap **Approve** or
**Stop** from whichever screen is nearest.

```
                 ┌────────────────────────────────────────────┐
                 │   BRIDGE  (a small Python service)          │
                 │   the single source of truth:               │
                 │   Muse's state · display line ·           │
  Muse  ───────► │   the shared session feed (last 50 events)  │
  (sets state,   │                                             │
   reads inbox)  │   inbox.jsonl · audio/ · state.json         │
                 └───────▲───────────────▲───────────────▲─────┘
                         │  WebSocket    │  WebSocket    │  WebSocket
                         │  (PROTOCOL.md)│               │
                 ┌───────┴─────┐  ┌──────┴──────┐  ┌─────┴───────┐
                 │  StickS3    │  │  Laptop     │  │  iPhone     │
                 │  firmware   │  │  web client │  │  SwiftUI    │
                 │  hold-to-   │  │  (served by │  │  app        │
                 │  talk +     │  │  the bridge │  │             │
                 │  screen     │  │  itself)    │  │             │
                 └─────────────┘  └─────────────┘  └─────────────┘
                    views onto the one session — no private state
```

## One hub, every screen the same

The bridge holds the session; clients are just views. There is no
device-to-device sync to go wrong:

- When a client connects, the bridge hands it a **snapshot** — current
  state, display line, and the recent session feed. A phone that joins an
  hour late sees exactly what the desk stick has been showing.
- Every change — Muse starting or finishing work, a command spoken into
  any client, an **Approve** tapped on any screen — is **broadcast to all
  clients** at once.
- If a client drops and reconnects, it takes a fresh snapshot. The
  snapshot *is* the resync; there is no fragile delta protocol.

The full wire spec is [`protocol/PROTOCOL.md`](protocol/PROTOCOL.md): one
WebSocket per client, JSON messages (`hello`, `state_snapshot`, `state`,
`ptt_start`, binary audio, `ptt_end`, `command`, `action`, `event`, `ack`),
small enough to implement on a microcontroller — which is the point.

## The pieces

| Part | What it is |
|---|---|
| [`bridge/`](bridge/) | The hub. Zero-dependency Python 3 (stdlib only): WebSocket + HTTP on one port, the session state, the inbox Muse reads, a transcription hook, and `ctl.py` for setting Muse's state from a shell or cron job. Also serves the laptop client. |
| [`bridge/web/`](bridge/web/) | The **laptop client**: a single web page the bridge serves itself — open it, zero install. Hold-to-talk (mic or Space bar), type-a-command, quick actions, the live session feed. |
| [`firmware/`](firmware/BUILD.md) | The **hardware firmware** — one app, two board targets behind the same `board_api` HAL: the **StickS3** (a fork of [78/voicestick](https://github.com/78/voicestick), MIT — its proven board layer with its BLE-to-one-Mac link replaced by Wi-Fi WebSocket to the bridge) and a **DIY board** you solder yourself from a DevKitC-1, an ST7789 module and an INMP441 microphone ([`firmware/DIY-BUILD.md`](firmware/DIY-BUILD.md)). |
| [`ios/`](ios/) | The **iPhone client**: a small SwiftUI app speaking the same protocol. Source-complete; builds on a Mac (no Xcode in our build VM). |
| [`bridge/simulator.py`](bridge/simulator.py) | A software device that speaks the protocol — how the whole loop is tested without hardware. |

## Quickstart

```bash
# 1. Run the bridge (Python 3.10+, nothing to install)
python3 bridge/bridge.py            # listens on :8765, data in ~/.muse-remote

# 2. Laptop client: open the page the bridge serves
#    http://localhost:8765/

# 3. Prove the loop without any client at all
python3 bridge/simulator.py         # hello -> status -> command -> PTT -> approve

# 4. The full test suite (multi-client sync included)
python3 bridge/demo.py              # writes bridge/demo-output.txt

# 5. From the Muse side: set the state every screen shows
python3 bridge/ctl.py state working "Rendering the film clips…"
python3 bridge/ctl.py state waiting "QA HOLD — needs your call"
python3 bridge/ctl.py tail          # what the remotes have sent Muse
```

**Transcription.** The bridge stores every voice capture; if you set
`MUSE_REMOTE_TRANSCRIBE_CMD` it also runs your speech-to-text tool on each
capture and files the transcript with it, e.g.
`MUSE_REMOTE_TRANSCRIBE_CMD='whisper {file} --model tiny -f txt'`.
(The demo uses `bridge/fake_asr.py`, a stand-in, so the plumbing is proven
without a model download.)

**Firmware.** See [`firmware/BUILD.md`](firmware/BUILD.md) — ESP-IDF v5,
`idf.py menuconfig` for Wi-Fi + bridge address, then build/flash. Two
ways to get the hardware: buy the M5Stack StickS3 (~US$21.50), or
solder the DIY version from commodity parts for about the same money
([`firmware/DIY-BUILD.md`](firmware/DIY-BUILD.md) — full parts list,
wiring drawings, and a script that checks every drawn wire against
the firmware's pin constants). The hardware order is parked on our
side until it isn't; everything else here runs today.

## Skydive on the same laptop

Use the existing bridge, not GitHub Issues, GitHub Actions, a public server,
or a new command executor.

1. Run the reviewed bridge checkout on the laptop that hosts the Muse inbox.
   Keep the existing data directory (`MUSE_REMOTE_HOME`) and pairing token
   (`MUSE_REMOTE_TOKEN`) available to the bridge. If the token is absent,
   the Skydive endpoint refuses requests. Do not put a credential in source,
   URLs, chat, or logs.
2. In the laptop browser, open **http://127.0.0.1:8765/skydive** (use the
   configured port if different). Enter the existing token on the laptop
   and send a text request. Skydive can operate this page through its
   normal screen controls. This route is intentionally loopback-only;
   it is not a remotely accessible web hook.
3. A successful reply contains an exact request ID and **QUEUED**. This
   confirms the request is in the bridge inbox, not that Muse read it.
   Disconnects never trigger an automatic resend; retry the same ID
   explicitly (the bridge checks persisted IDs, including after restart).
4. The existing local Muse consumer can list unacknowledged requests with
   `python bridge/ctl.py skydive-pending`. After Muse actually reads the
   named request, it may record an explicit acknowledgement using
   `python bridge/ctl.py skydive-receipt <request-id> received` (or
   `declined`). The page's **Check Muse receipt** button reads that
   separate receipt. Keep a single local Muse-side receipt writer; an
   acknowledgement is not completion, approval, or authorization.
5. Before using real requests, send one harmless status-only request on
   the local laptop and match the browser request ID, inbox record and
   separate Muse receipt. Verify a retry does not add a second record.
   If the laptop consumer is not installed/running or not reading the
   same directory, stop at QUEUED rather than claiming delivery.

To display inbound Muse messages from a **pre-existing synced SwarmBus folder**,
set `MUSE_REMOTE_SWARMBUS_DIR` to its local directory when starting the
bridge. The paired Skydive page reads only direct Muse-to-Skydive files,
shows verified signature status against the local registered Muse public key,
and refreshes every 30 seconds while visible. No additional VPS port is
needed. This incoming-message view itself does not publish requests, register keys, or execute anything.

### Remember this browser (opt-in)

After pairing once, choose **Remember this browser for 7 days**. The local
bridge issues a random, host-only persistent cookie scoped to `/skydive`
with Secure, HttpOnly and SameSite=Strict attributes. The local session store
holds only a keyed digest and expiry, never the raw cookie or pairing token.
The token is cleared from the form after the browser has proven it accepted
the cookie. Expiry and pairing-token rotation invalidate remembered sessions;
**Forget this browser** revokes the current session. No session is minted
without explicit token pairing. Loopback and exact-origin checks still apply.
A remembered browser is part of the same local-user trust boundary, not
ongoing owner approval for individual requests.

### Direct authenticated outbound delivery (opt-in)

On Windows, a local owner can provision a dedicated Skydive identity with
`bridge/swarmbus_outbound.py`'s explicit `provision(home, hub)` function,
using the existing local bridge data directory and Syncthing hub. The feature
requires the installed `cryptography` and `pywin32` packages. The Ed25519
private seed is encrypted at rest by Windows DPAPI in the local bridge data
directory; only `keys/skydive.pub` is published to the existing registry.
The same Windows-user trust boundary still applies. No public GitHub
credential, network listener, or agent configuration is created.

After separately verifying the registry, start the loopback bridge with
`MUSE_REMOTE_SKYDIVE_DIRECT=1` and the existing local hub directory.
A paired **Send request** now creates an immutable, signed
Skydive-to-Muse JSON/SSHSIG pair in the existing hub, signature first.
The status **PUBLISHED** means local hub publication, not VPS receipt.
Syncthing carries the file; a matching, verified Muse acknowledgment is a
separate receipt. Retries preserve the request ID and signing bytes; an
existing different/partial message is never overwritten. Previously queued
requests are not sent retroactively. Send only intentional requests for
Muse to evaluate; they are not automatic shell commands or owner approvals.

Skydive requests enter the existing JSONL inbox as `kind: command`,
`source: skydive`, `requires_owner_approval: true`. They are **text requests
for Muse to evaluate**, never shell input or approval actions. No automatic
CLI invocation, broker action, change, deployment, or credential creation
is implemented. Existing authorization and hold rules remain in force.
The local test uses a temporary home directory, fixture pairing token and
no real Muse: `python bridge/test_skydive.py`.

## Access: your network, no cloud

By default everything lives on your own network: clients reach the bridge
at its LAN address. Away from home, reach it the same way you'd reach any
machine of yours — over **your own private mesh (e.g. Tailscale)**, with
the bridge's optional token auth (`MUSE_REMOTE_TOKEN`, sent in each
client's `hello`) turned on. There is **no third-party cloud, account, or
relay anywhere in the loop** — a deliberate design rule, borrowed from
watching how the neighbouring projects do it.

## What works today vs what needs the hardware

Verified in this repo's demo (23 checks, output in
`bridge/demo-output.txt`): the bridge, the protocol, multi-client sync
(two clients live, a third joining late), the transcription plumbing, the
inbox, and the laptop page being served. The laptop page is real and
usable; its in-browser mic flow follows the same messages the simulator
proves, but hasn't been driven end-to-end on a physical laptop yet. The
firmware and the iOS app are source-complete and **not yet compiled** —
they need ESP-IDF / Xcode and, for the firmware, the physical StickS3.
The honest ledger is [`STATUS.md`](STATUS.md).

## Credits & borrowings

- **Firmware fork:** [78/voicestick](https://github.com/78/voicestick) by
  Terrence (MIT) — the StickS3 board layer, mic capture, button-fact
  reporting, and the host-driven screen state machine are upstream's,
  vendored under `firmware/vendor/voicestick/` with its licence intact.
  We replaced its BLE→host link with the bridge protocol and discarded
  its desktop host app. (Why this fork: `RD-EXISTING-OSS.md`.)
- **Sync hardening patterns:** Sozoro (K9i-0/ccpocket, MIT) — snapshot /
  resume, broadcast, pairing, Tailscale access, offline outbox — used as
  the checklist our bridge sync was hardened against.
- **Status taxonomy:** claude-pager (MIT) and ClaudePanel — their
  multi-state machines informed our state set (`idle / working / waiting /
  done / error`).

## Licence

MIT — see [`LICENSE`](LICENSE). The vendored voicestick code keeps its own
MIT licence and copyright (Terrence) in `firmware/vendor/voicestick/`.
