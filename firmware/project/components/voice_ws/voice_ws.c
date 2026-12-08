/*
 * voice_ws.c — WebSocket transport to the muse-remote bridge, built on
 * ESP-IDF's esp_websocket_client. See voice_ws.h for the design note.
 */

#include "voice_ws.h"

#include <string.h>

#include "esp_log.h"
#include "esp_websocket_client.h"

static const char *TAG = "voice_ws";

/* Bridge messages are small JSON; cap reassembly well above any of them. */
#define MAX_MESSAGE_BYTES (16 * 1024)

static esp_websocket_client_handle_t s_client;
static voice_ws_message_cb_t s_message_cb;
static voice_ws_connection_cb_t s_connection_cb;
static bool s_connected;

static char s_rx_buffer[MAX_MESSAGE_BYTES];
static size_t s_rx_len;

void voice_ws_set_message_callback(voice_ws_message_cb_t callback)
{
    s_message_cb = callback;
}

void voice_ws_set_connection_callback(voice_ws_connection_cb_t callback)
{
    s_connection_cb = callback;
}

bool voice_ws_is_connected(void)
{
    return s_connected && s_client &&
           esp_websocket_client_is_connected(s_client);
}

static void ws_event_handler(void *arg, esp_event_base_t base, int32_t id,
                             void *data)
{
    esp_websocket_event_data_t *event = data;
    switch (id) {
    case WEBSOCKET_EVENT_CONNECTED:
        s_connected = true;
        s_rx_len = 0;
        if (s_connection_cb) {
            s_connection_cb(true);
        }
        break;
    case WEBSOCKET_EVENT_DISCONNECTED:
        s_connected = false;
        if (s_connection_cb) {
            s_connection_cb(false);
        }
        break;
    case WEBSOCKET_EVENT_DATA:
        if (event->op_code == 0x01) {  /* text frame */
            if (event->payload_len > MAX_MESSAGE_BYTES) {
                ESP_LOGW(TAG, "oversize message dropped (%d bytes)",
                         event->payload_len);
                s_rx_len = 0;
                return;
            }
            if (event->payload_offset == 0) {
                s_rx_len = 0;
            }
            if (s_rx_len + event->data_len <= MAX_MESSAGE_BYTES) {
                memcpy(s_rx_buffer + s_rx_len, event->data_ptr,
                       event->data_len);
                s_rx_len += event->data_len;
            }
            if (s_rx_len >= (size_t)event->payload_len && s_message_cb) {
                s_message_cb(s_rx_buffer, s_rx_len);
                s_rx_len = 0;
            }
        }
        break;
    default:
        break;
    }
}

esp_err_t voice_ws_start(const char *url)
{
    if (s_client) {
        return ESP_ERR_INVALID_STATE;
    }
    esp_websocket_client_config_t config = {
        .uri = url,
        .reconnect_timeout_ms = 3000,
        .network_timeout_ms = 10000,
        .ping_interval_sec = 20,
    };
    s_client = esp_websocket_client_init(&config);
    if (!s_client) {
        return ESP_FAIL;
    }
    esp_websocket_register_events(s_client, WEBSOCKET_EVENT_ANY,
                                  ws_event_handler, NULL);
    ESP_LOGI(TAG, "connecting to %s", url);
    return esp_websocket_client_start(s_client);
}

esp_err_t voice_ws_send_text(const char *text)
{
    if (!voice_ws_is_connected()) {
        return ESP_ERR_INVALID_STATE;
    }
    int sent = esp_websocket_client_send_text(s_client, text,
                                              strlen(text),
                                              pdMS_TO_TICKS(2000));
    return sent >= 0 ? ESP_OK : ESP_FAIL;
}

esp_err_t voice_ws_send_binary(const uint8_t *data, size_t len)
{
    if (!voice_ws_is_connected()) {
        return ESP_ERR_INVALID_STATE;
    }
    int sent = esp_websocket_client_send_bin(s_client, (const char *)data,
                                             len, pdMS_TO_TICKS(2000));
    return sent >= 0 ? ESP_OK : ESP_FAIL;
}
