#pragma once

/*
 * voice_ws — the muse-remote transport component.
 *
 * This replaces the role of upstream voicestick's `voice_ble` component
 * (BLE link to one host app) with a Wi-Fi WebSocket link to the
 * muse-remote bridge, speaking protocol/PROTOCOL.md. The rest of the
 * firmware — board layer, buttons, screen — is unchanged in shape:
 * the app talks to a transport through callbacks and send calls,
 * exactly as it did with voice_ble.
 */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/* A complete JSON text message arrived from the bridge. */
typedef void (*voice_ws_message_cb_t)(const char *json, size_t len);
/* The bridge connection went up or down. */
typedef void (*voice_ws_connection_cb_t)(bool connected);

void voice_ws_set_message_callback(voice_ws_message_cb_t callback);
void voice_ws_set_connection_callback(voice_ws_connection_cb_t callback);

/* Connect to the bridge, e.g. "ws://192.168.1.10:8765/ws".
 * Reconnects automatically. Call once, after Wi-Fi has an address. */
esp_err_t voice_ws_start(const char *url);

bool voice_ws_is_connected(void);

/* Send one JSON text message (a protocol message, NUL-terminated). */
esp_err_t voice_ws_send_text(const char *text);
/* Send one binary frame (an audio chunk for the open capture). */
esp_err_t voice_ws_send_binary(const uint8_t *data, size_t len);

#ifdef __cplusplus
}
#endif
