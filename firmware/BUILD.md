# Firmware — two board targets, one app

The firmware runs on two boards, selected at build time with
`MUSE_BOARD` (see `project/CMakeLists.txt`):

- **`m5stack_stick_s3`** (default) — the M5Stack StickS3. This page is
  its build guide.
- **`diy_esp32s3`** — a hand-built board from commodity parts
  (ESP32-S3-DevKitC-1, ST7789 module, INMP441 microphone). Its guide
  is [`DIY-BUILD.md`](DIY-BUILD.md), with the wiring drawn and
  machine-checked against the code.

Both targets share the app (`project/main/muse_main.c`), the
transport (`project/components/voice_ws`), and upstream's
`ui_status` screen component; only the `board_api` implementation
differs.

The StickS3 firmware is a **fork of [78/voicestick](https://github.com/78/voicestick)**
(MIT, actively maintained, built for this exact board), vendored under
[`vendor/voicestick/`](vendor/voicestick/VENDOR.md) with its licence and
attribution intact. Upstream turns the StickS3 into a Bluetooth dictation
stick for one Mac. We keep its device half and replace the other end.

## Layout

```
firmware/
  vendor/voicestick/     upstream snapshot (MIT © Terrence) — see VENDOR.md
    firmware/
      main/              upstream app (reference for ours)
      components/
        board_api/       the HAL contract: board.h, audio_input.h, ui_status.h
        audio_pipeline/  mic -> Opus (vendored; not built in v1, see below)
        voice_ble/       upstream BLE transport (vendored; NOT used)
      boards/
        m5stack_stick_s3/  the StickS3 board (ES8311 codec, LCD, buttons)
        shared/            ES8311 input + LVGL ui_status implementations
  project/               OUR firmware project (this is what you build)
    CMakeLists.txt       board selection (MUSE_BOARD) + our components
    main/
      muse_main.c        the app: queue + buttons + PTT + screen mapping
      Kconfig.projbuild  Wi-Fi SSID/password, bridge URL, token, name
    components/
      voice_ws/          OUR transport: Wi-Fi WebSocket to the bridge
  boards/
    diy-esp32s3/         the DIY board target (see DIY-BUILD.md):
                         diy_pins (the pin map as constants), board,
                         inmp441_input components
  diagrams/              the DIY wiring drawings + the pin-consistency
                         gate that checks them against the code
```

## What the fork keeps, what it replaces

| Piece | Upstream | muse-remote |
|---|---|---|
| Board layer (ES8311 mic, LCD, buttons, power) | `stick_s3_board` + `board_api` | **kept as-is** |
| Button handling | iot_button facts → FreeRTOS queue | **kept** (same pattern) |
| Screen | host-driven `ui_status` state machine | **kept**; driven by bridge states (table below) |
| App event loop | queue + app task | **kept in shape**, new message set |
| Transport | BLE to one macOS/Windows app | **`voice_ws`: Wi-Fi WebSocket to the bridge** |
| Host | Swift desktop app | **discarded** — the bridge is the host |
| Audio coding | Opus (BLE bandwidth) | **raw PCM16** in v1 (Wi-Fi has the bandwidth; simplest for the bridge's transcriber). Upstream's `audio_pipeline` is the v2 upgrade if a metered link ever matters. |
| Pairing | BLE bonding | bridge token in `hello` (set via menuconfig) |

## Screen mapping (bridge → ui_status)

| Bridge state / message | Screen |
|---|---|
| `idle` | `ui_status_set_idle()` |
| `working` | output screen, blue, title "Muse", state text |
| `waiting` | output screen, amber, title "Needs you" |
| `done` | output screen, green, title "Done" |
| `error` | `ui_status_set_error(text)` |
| `display` / `event` / `ack` | partial-text line (latest line wins) |
| recording | `ui_status_set_recording(session)` |
| bridge disconnected | error screen "bridge offline" |

Buttons: **talk** (front) hold = push-to-talk. **Action** (side):
click = `status`, long press = `approve`, double click = `stop`.

## Build & flash

Needs ESP-IDF **v5.x** (upstream's requirement) and a USB-C cable.

```bash
cd firmware/project
idf.py menuconfig        # Muse Remote -> Wi-Fi SSID/password,
                         # bridge URL (ws://<bridge-ip>:8765/ws), token
idf.py build
idf.py -p /dev/ttyACM0 flash monitor
```

First flash on a fresh StickS3: the stock UiFlow2 firmware keeps USB
serial off and there is no BOOT button — follow the workaround in the
muse-gadget notes (`~/workspace/muse-gadget/SPEC.md`) / the upstream SDK
docs once, after which flashing is normal.

**Not yet compile-verified.** This VM has no ESP-IDF toolchain; installing
one is a single planned download window (ESP-IDF + the three registry
components in `main/idf_component.yml`: button, cjson,
esp_websocket_client) that hasn't been run yet. Expected first-build
fix-ups, in order of likelihood: component names in
`project/main/CMakeLists.txt` REQUIRES (they use the vendored tree's
directory-derived names), Kconfig symbol drift in the layered
sdkconfig.defaults, and `esp_websocket_client` API differences across
registry versions. The C itself follows upstream's compiled patterns
(queue, iot_button callbacks, cJSON) as closely as possible.
