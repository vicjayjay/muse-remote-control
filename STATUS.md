# STATUS — what's verified, what's pending

As of 2026-12-07. This file is the honest ledger; the demo output
(`bridge/demo-output.txt`) is the evidence for everything marked verified.

## Verified (ran in this VM)

- **Bridge** (`bridge/bridge.py`) — zero-dependency Python/asyncio:
  WebSocket + HTTP on one port, session state, snapshot-on-join,
  broadcast-to-all, bounded 50-event history with `seq` gap detection,
  inbox + audio store, state.json watcher, optional token auth,
  transcription hook.
- **Protocol loop, single client** — `bridge/simulator.py` scripted run
  against a live bridge: hello → snapshot → status → typed command →
  PTT (generated WAV) → transcript in the ack → approve. All landed in
  the inbox.
- **Multi-client sync** — `bridge/demo.py`, **23/23 checks PASS**:
  clients A and B connected simultaneously both receive a state change;
  A's command appears in B's feed as an event; B's voice capture is
  transcribed and its event reaches A; late joiner C's snapshot already
  contains A's command and B's transcript; a `state.json` file write
  (ctl.py's path) broadcasts to everyone.
- **Transcription plumbing** — via `fake_asr.py` (a stand-in). Real ASR
  (e.g. whisper / faster-whisper, which the house already runs) plugs in
  through `MUSE_REMOTE_TRANSCRIBE_CMD` unchanged, but hasn't been run
  through the bridge yet.
- **Laptop client page** — served by the bridge (`GET /` verified in the
  demo) and written against the exact messages the simulator proves.

## Source-complete, not compiled

- **Firmware, StickS3 target** (`firmware/project/`) — fork of
  78/voicestick's ESP-IDF firmware (vendored, MIT, commit `fd9a183`):
  upstream board layer kept, BLE transport replaced by `voice_ws`
  (Wi-Fi WebSocket), app rewritten against our protocol. **Not
  compiled**: no ESP-IDF toolchain in this VM. Installing one is a
  single planned download window (ESP-IDF v5 + registry components
  button/cjson/esp_websocket_client) that hasn't been run. First-build
  fix-ups are pre-listed in `firmware/BUILD.md`.
- **Firmware, DIY target** (`firmware/boards/diy-esp32s3/`, added
  2026-12-07) — a second `board_api` implementation for a hand-built
  board: ESP32-S3-DevKitC-1 + ST7789 module + INMP441 microphone,
  selected with `-DMUSE_BOARD=diy_esp32s3`; the app, transport and
  screen component are shared with the StickS3 target unchanged
  (`main/CMakeLists.txt` no longer names board-specific components).
  Guide: `firmware/DIY-BUILD.md`. **Wiring accuracy gate PASSED**:
  `firmware/diagrams/check_pin_consistency.py` verifies the HAL pin
  header, the guide's pin table and both drawn diagrams
  (paper-figures style, exported PDF/SVG/PNG) agree on all 13
  signals, with header positions checked against Espressif's
  DevKitC-1 tables. **Not compiled, not run on parts** — same
  toolchain window as the StickS3 target; its own expected fix-ups
  (INMP441 slot alignment, `diy_pins` component resolution) are
  listed in the guide's build record.
- **iOS client** (`ios/`) — SwiftUI source speaking the protocol.
  **Not compiled**: no Xcode here; build-on-Mac steps in `ios/README.md`.

## Not yet verified anywhere

- Laptop page's in-browser mic flow (MediaRecorder → binary chunks) —
  the messages are proven, the browser capture path isn't, and it needs
  localhost/HTTPS for mic permission (documented in the page itself).
- iOS PTT recording path and LAN/ATS behaviour on a real phone.
- Firmware on hardware: Wi-Fi join, ES8311 capture levels, LCD mapping,
  button feel, reconnect behaviour.

## Sync hardening checklist (from Sozoro, per RD-EXISTING-OSS.md)

| Pattern | Status |
|---|---|
| Snapshot on join | ✅ implemented + demo-verified |
| Broadcast every change to all clients | ✅ implemented + demo-verified |
| Resume after drop = fresh snapshot | ✅ protocol rule; web + iOS clients implement it |
| Missed-update detection | ✅ `seq` gap → client resyncs (web + iOS) |
| Offline outbox | ✅ web client queues commands/actions (never audio); flush on reconnect. Firmware/iOS: reconnect + snapshot only, for now |
| Pairing | ✅ shared token in `hello` (`MUSE_REMOTE_TOKEN`); QR pairing is a possible v2 nicety, not implemented |
| Remote access via Tailscale | ✅ documented model (README); bridge binds any interface, token recommended off-LAN |

## Next steps when the StickS3 arrives (order is Jack's: order → plug → press)

1. Run the one planned toolchain window: install ESP-IDF v5, fetch the
   three registry components, first `idf.py build` of `firmware/project/`
   (fix-ups pre-listed in `firmware/BUILD.md`).
2. First-flash workaround for the stock UiFlow2 firmware (USB serial off,
   no BOOT button — see `~/workspace/muse-gadget/SPEC.md`), then
   `idf.py menuconfig` (Wi-Fi + bridge URL) and flash.
3. Pair: start the bridge, watch for the stick's `hello` in the bridge
   log; confirm the screen paints the snapshot state.
4. First press: hold the talk button, say a command, release — confirm
   the capture + transcript land in `~/.muse-remote/inbox.jsonl` and the
   transcript echoes on the stick's screen and in the laptop feed.
5. Run the same press from the laptop page and the iOS app (build the iOS
   client on a Mac per `ios/README.md`) and confirm all three screens
   agree — that's the sync promise, on real hardware.
6. ~~Only then: publish to GitHub (Jack's tap, as with SongLock).~~
   **Done ahead of the hardware steps** — published 2026-12-07 at
   https://github.com/vicjayjay/muse-remote-control (public, MIT),
   on Jack's approval, following the SongLock precedent.

## Skydive extension (review branch, 2026-12-28)

- Loopback browser request form, existing-token pairing, durable queue
  receipt, explicit same-ID retry across restart, and separate local Muse
  receipt; no command executor or external relay.
- `python bridge/test_skydive.py`: 13 isolated tests passed; fixture token,
  temporary directory, no real Muse or laptop; existing demo also passed.
- Actual laptop checkout, pairing, service process, Muse consumer and
  correlated real-laptop status-only receipt: **not verified**. Do not
  claim the laptop is connected from the scratch tests. No deployment,
  scheduled job, broker operation, or external service was performed.

- Read-only incoming-message view tested using unsigned and signed fixture files, strict direct-recipient filtering and tampered-message rejection. Actual laptop integration and real receiver acknowledgement need separate evidence.

## Direct Skydive outbound (review branch, 2026-12-28)

- Explicit paired requests can publish a signed, idempotent SwarmBus
  envelope to the pre-existing local hub. No command execution,
  public relay, new network listener or automatic approval.
- Cloud fixture tests: 15 passed, 1 Windows DPAPI fixture skipped as
  expected; 23 existing demo checks passed. Windows direct fixture and
  real recipient acknowledgement are separate acceptance steps.

## Remember-browser pairing (review branch, 2026-12-28)

- Opt-in seven-day Secure/HttpOnly/SameSite=Strict loopback cookie and
  hash-only local session history. Existing token pairing and exact origin
  remain required for session issuance. Explicit forget revokes the session.
- Fixture tests cover cookie flags, store/expiry, restart, cross-origin
  rejection, token rotation and revocation. Linux: 18 passed, one Windows
  DPAPI fixture skipped; 23 existing demo checks passed. Real browser
  acceptance remains a separate test.
