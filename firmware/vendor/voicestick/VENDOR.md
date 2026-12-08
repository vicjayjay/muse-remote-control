# Vendored upstream: 78/voicestick (firmware half)

This directory is a vendored snapshot of the **firmware half** of
[78/voicestick](https://github.com/78/voicestick), taken under its MIT
licence (`LICENSE` in this directory, © Terrence).

- **Source:** https://github.com/78/voicestick
- **Commit:** `fd9a18365d50af102654a1eaa9a37a207560af49` (2026-12-05)
- **Vendored:** 2026-12-07, for the muse-remote-control fork (see
  `../../BUILD.md`).

## What is included

The ESP-IDF firmware line for the M5Stack StickS3:

- `firmware/main/` — the app: FreeRTOS event queue, button-fact reporting
  (`button_down` / `button_up`), the host-driven screen state machine.
- `firmware/components/board_api/` — the board HAL contract every board
  implements: `board.h`, `audio_input.h` (16 kHz PCM16 mic), `ui_status.h`
  (the screen state machine: idle / recording / error / output / partial
  text / battery …).
- `firmware/components/audio_pipeline/` — mic → Opus encoding pipeline.
- `firmware/components/voice_ble/` — the original BLE transport. **Kept for
  reference only** — muse-remote replaces it with `voice_ws` (Wi-Fi
  WebSocket to the bridge); see `../../project/`.
- `firmware/boards/m5stack_stick_s3/` — the StickS3 board implementation
  (`stick_s3_board`: ES8311 codec, display, buttons, power).
- `firmware/common/`, `CMakeLists.txt`, `sdkconfig.defaults`,
  `partitions_ota.csv`, `version.txt`.

## What was deliberately excluded

- `desktop/` — the macOS/Windows Swift host app. **Discarded by design**:
  muse-remote has no per-computer host app; the bridge is the host.
- `firmware/sf32/` — firmware for the author's custom SiFli SF32 board.
- `firmware/boards/voicestick_c3/` and `hardware/` — the author's custom
  ESP32-C3 board design (not our hardware).
- `website/`, `scripts/`, `docs/` — project site and release tooling.

## Licence

MIT, © Terrence — see `LICENSE`. muse-remote-control is also MIT; the fork
keeps upstream attribution here and in the top-level README.
