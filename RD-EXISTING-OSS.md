# RD-EXISTING-OSS — Is there already an open-source "Muse remote control"?

R&D check ordered by Jack, 2026-12-07. Method: GitHub repos read directly (stars / licence / last push as of 2026-12-07), READMEs as the claims source. Our spec, for comparison: **StickS3 hardware (PTT + status screen + quick actions) + a bridge that is the single source of truth + laptop web client + iOS client, all synced, talking to Muse (the personal agent — not Claude Code).**

**Headline: the space is crowded — but every project in it is built for Claude *Code* (the coding CLI) or for generic voice assistants. Nothing found targets a personal-agent system like Muse, and nothing combines PTT hardware + multi-client synced bridge in one open project. The pieces exist separately; the whole does not.**

---

## 1. Claude-specific hardware (status displays / desk controllers)

### danielbowne/claude-pager — "Lloyd Pager 3000"
- https://github.com/danielbowne/claude-pager · **MIT** · 4★ · created 2026-02-13, **last push 2026-02-13** (one burst, dormant since)
- ESP32-S3 touchscreen (Waveshare 3.5"): shows Claude Code state + task list, **tap to approve/deny tool calls over Wi-Fi via MQTT**. Closest single project to our "status + approve on hardware" idea.
- vs our spec: no PTT/voice, no laptop/iOS clients, no sync model (MQTT topics, single device), Claude Code only.
- Fence: MIT is clean, but the project is a one-weekend build, unmaintained for ~10 months. **LEARN-FROM** (hooks→broker→device approve flow), not a fork base.

### icefoxj/claude-monitor
- https://github.com/icefoxj/claude-monitor · **CC-BY-4.0** · 5★ · last push 2026-12-01 (active)
- M5Stack AtomS3R cube / Tab5 tablet status light driven by Claude Code hooks over **USB serial**; polished state iconography, per-session tiles on Tab5.
- vs our spec: display-only (no input, no approve), USB-tethered (no Wi-Fi), no other clients.
- Fence: **CC-BY-4.0 on code** — a content licence applied to software; attribution required and licence intent for code reuse is murky. **LEARN-FROM** (state taxonomy + icon design), don't fork.

### ClaudePanel (sep.github.io/cc-status-plugin)
- Plugin + bridge + firmware in separate repos under `sep` (site: https://sep.github.io/cc-status-plugin/) · licence **not verified** on the repos in this pass · bridge at v0.5.0 with signed installers (actively shipped)
- Claude Code hooks → local TCP broker → tray-app bridge → ESP32-S3 driving HUB75 LED matrix panels; six states (idle/working/thinking/blocked/compacting/error), multi-session panel slots.
- vs our spec: status-only, wired USB serial, LED matrix ≠ StickS3, no PTT, no phone/laptop sync.
- Fence: unverified licence = treat as closed until checked. **LEARN-FROM**: its state machine and the plugin→broker→bridge separation mirror our bridge design almost exactly — good validation, and its six-state taxonomy is worth comparing against ours.

### ziguiway/clawd_mochi
- https://github.com/ziguiway/clawd_mochi · **MIT** · 1★ · 100 commits, created 2026-07
- ESP32-C3 desk companion: animated faces + Claude Code status via UDP hooks, on-device web controller, usage windows.
- vs our spec: status-only, no PTT/approve, toy scale. **WATCH** only.

### Also in this class (noted, not deep-read)
- **argeuthiesen/claudinho** (22★, MIT) — ESP32 touchscreen Claude Code companion + plan-usage display, local network, no cloud.
- **niclasvestlund-YT/vibepulse** — ESP32-S3 AMOLED shelf screen for Claude Code/Codex with answerable "NEEDS YOU" alerts; licence not verified in this pass.
- **aiviaghost/stream-deck** — Atech modular desk deck, Claude Code session panel + window-jump button; very personal hardware stack.

**Class verdict:** status-display-for-Claude-Code is a solved, saturated niche (at least 6 projects). None does voice PTT, none syncs multiple client types, all are Claude Code, none is Muse.

## 2. ESP32 / M5Stack voice remotes & satellites

### 78/voicestick — the StickS3 PTT reference ★ closest to our firmware half
- https://github.com/78/voicestick · **MIT** · **105★, 36 forks** · last push **2026-12-05** (actively maintained)
- Turns a **M5Stack StickS3** (our exact board) into a Bluetooth PTT device: hold front button → ES8311 mic → 16 kHz PCM → **Opus over BLE** → macOS menu-bar app → ASR → text pasted into the focused app. Firmware screen shows pairing/ready/listening/thinking/pending-confirmation/error/battery, driven by `ui_state` messages from the host app. Button events reported as raw facts (`button_down`/`button_up`). A community port to another ESP32-S3 board exists (philipmax/voicestick-atk), proving the board layer is separable — the same HAL idea as our firmware plan.
- vs our spec: it is a *dictation* device — no agent on the other end, host app is **macOS-only (Swift)**, transport is BLE-to-one-Mac (no bridge, no broadcast, no iOS/laptop-web clients, no sync).
- **FORK candidate for the firmware half only** — see verdict.

### mahsumaktas/sticks3-voice
- https://github.com/mahsumaktas/sticks3-voice · **MIT** · created 2026-10, v0.1.0
- StickS3 as a **USB** microphone/PTT controller with explicit Claude Code / Codex CLI modes; the stick is a standard USB audio + keyboard-shortcut device, no companion app or backend at all.
- vs our spec: clever zero-bridge trick, but USB-tethered, no status return path beyond its own UI, no sync. **LEARN-FROM** (USB fallback mode is a nice degraded mode if Wi-Fi/BLE fails).

### HeyWillow/willow (+ the Wyoming/ESPHome satellite ecosystem)
- https://github.com/HeyWillow/willow · **Apache-2.0** · **3,151★**, 1,000 commits, releases through 0.4.2 (revived 2025)
- ESP32-S3-BOX voice satellite: wake word on device, audio streamed to a self-hosted inference server (STT/TTS/LLM), Home Assistant / MQTT integration.
- vs our spec: wake-word-first (ours is PTT-first by design — no always-listening), satellite target is the S3-BOX not StickS3, the "brain" is a voice pipeline, not an agent session; no approve/status-screen concept, no multi-client sync.
- The broader pattern (ESPHome voice satellites + Wyoming protocol into Home Assistant Assist) is the mature mainstream for *home* voice, but adopting it means adopting Home Assistant as orchestrator. **LEARN-FROM / WATCH**: reusable ideas are the audio-streaming protocol discipline and the satellite/server split — nothing here drops into our bridge.

### EmbeddedExplain/offline-voice-assistant
- https://github.com/EmbeddedExplain/offline-voice-assistant · **MIT** · created 2026-09
- M5Stack Core2 PTT (hold screen → WAV → local gateway: faster-whisper → Ollama → Piper). Proves the exact PTT→LAN-gateway→STT loop on M5 hardware, fully offline.
- vs our spec: Core2 not StickS3, Q&A assistant not agent control, single device. **LEARN-FROM** (gateway shape ≈ our bridge's voice path; we already run faster-whisper/Piper-class components in-house).

## 3. Generic agent remotes (phone / laptop, multi-client)

### K9i-0/sozoro (formerly CC Pocket) — the bridge/sync reference ★
- https://github.com/K9i-0/ccpocket (renamed Sozoro) · **MIT** · **1,129★, 125 forks, 3,441 commits, 1,500+ releases** (the most alive project in this whole scan)
- Phone (Flutter, iOS/Android, App Store/Play) ↔ WebSocket **bridge server on your own Mac/PC** ↔ Claude Code / Codex / Antigravity via the agent SDKs. Start sessions, approve actions, review diffs from the phone; **sessions continue across phone/tablet/Mac**, offline outbox + missed-update recovery, QR pairing, **Tailscale recommended for remote access** — i.e. our exact sync topology, shipped and battle-tested.
- vs our spec: it is a full *coding* ADE for CLI agents — no hardware client, no PTT device (voice is in-app dictation), no Muse/personal-agent concept, and its bridge manages agent *processes* rather than holding one agent's state for thin clients.
- **LEARN-FROM, do not fork wholesale**: forking imports a 3,400-commit coding environment we'd have to strip to a remote. Its bridge sync layer (snapshot/resume, broadcast, pairing) is the part to study line-by-line when hardening our PROTOCOL.md.

### Nexting-ai/nexting
- https://github.com/Nexting-ai/nexting · repo **MIT** · **2,451★** · created 2026-03
- Product: phone app remote-controls Claude Code/Codex/Cursor/Grok, plus a DIY PTT "PIN" (nRF52840, BLE, Zephyr) whose firmware/enclosure/schematic **are** open in-repo, and an open device SDK + wire protocol (`devices/`).
- Fence: **the actual remote-control system is not open** — the apps and relay are a commercial product (account sign-in, their cloud relay, $29/mo Pro tier); the MIT repo holds the hardware design, an OpenClaw plugin, and assets. The PIN has no screen (LED + speaker only).
- **LEARN-FROM** the device SDK/protocol docs; **not adoptable** as our system (cloud + account dependency contradicts our no-third-party-cloud rule).

### cwx2/mobile-flow and Forkoff-app/forkoff-cli
- Both **MIT**, both tiny (4★ / 3★, ≤76 commits). MobileFlow: Flutter phone client + Python agent over ACP, E2E-encrypted, LAN/relay/tunnel — architecturally the closest *small* codebase to our bridge idea, but pre-1.0 hobby scale. ForkOff: CLI + closed-ish mobile app pairing, E2EE approvals from phone.
- **WATCH**: worth a skim of MobileFlow's `protocol/` folder; neither is a base to build on (no hardware, no traction, we'd inherit their maintenance alone).

---

## Verdict: KEEP BUILDING OURS — with one FORK and two LEARN-FROMs

**Why not adopt anything whole:** every candidate fails at least one load-bearing part of the spec —
1. **Target**: all of them drive Claude Code / Codex / a voice pipeline. None talks to Muse or a personal-agent session; the bridge semantics (one agent, one state, many thin screens) are ours alone.
2. **Hardware**: only voicestick and sticks3-voice touch the StickS3, and both are dictation peripherals with a single host — no synced multi-client return path.
3. **Sync**: only Sozoro ships our snapshot/broadcast/Tailscale sync model, welded inside a coding ADE we don't want.

**FORK — 78/voicestick, firmware half only (MIT, same board, active).**
Take: the StickS3 ESP-IDF board layer — ES8311 mic capture, Opus encoding, button-fact reporting, and the host-driven `ui_state` screen-state machine (it already enumerates pairing/listening/thinking/pending/error — nearly our display states).
Saves: the entire device audio pipeline and screen-state plumbing — realistically the riskiest, slowest part of our firmware work, already proven on the exact hardware (and once on a second board via the community port).
Costs: its transport is BLE→macOS-app; we re-plumb the host link to our bridge (Wi-Fi WebSocket per PROTOCOL.md) and discard the Swift desktop app entirely. Fork keeps MIT attribution; our bridge/protocol/clients stay original. Net: strongly positive — do this before writing firmware from scratch.

**LEARN-FROM — Sozoro's bridge** (session snapshot/resume, broadcast, QR pairing, Tailscale route, offline outbox) as the checklist for hardening our bridge sync; and **claude-pager's** hooks→MQTT→tap-to-approve flow (plus ClaudePanel's six-state taxonomy) for our status/approve semantics.

**Explicitly not doing:** Willow/Wyoming adoption (wake-word + Home Assistant gravity, wrong product), Nexting (cloud/account core behind an MIT shell), Sozoro fork (a whole ADE to strip down), claude-monitor fork (CC-BY-4.0 on code).

**Bottom line for the build:** our differentiation is real — Muse + StickS3 PTT + one synced state across hardware/laptop/iOS exists nowhere in open source. Build the bridge and clients as planned; fork voicestick's firmware instead of writing ours cold; read Sozoro before finalising the sync sections of PROTOCOL.md.
