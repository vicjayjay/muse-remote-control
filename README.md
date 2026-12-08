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
