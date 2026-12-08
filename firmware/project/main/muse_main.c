/*
 * muse_main.c — the muse-remote StickS3 app.
 *
 * Forked in shape from 78/voicestick's firmware/main/main.c (MIT, vendored
 * under ../vendor/voicestick): the same FreeRTOS event-queue app loop, the
 * same button-fact callbacks (iot_button down/up/click/long/double), the
 * same board_api hardware contract and ui_status screen machine.
 *
 * What changed is the other end of the wire:
 *   - transport: voice_ble (BLE to one host app) -> voice_ws (Wi-Fi
 *     WebSocket to the muse-remote bridge);
 *   - messages: upstream's JSON-RPC -> protocol/PROTOCOL.md messages
 *     (hello / state_snapshot / state / display / event / ack in,
 *      ptt_start / audio / ptt_end / action out);
 *   - audio: raw 16 kHz PCM16 from audio_input, sent as binary frames.
 *     Upstream encodes Opus because BLE needs the compression; Wi-Fi
 *     doesn't, and PCM16 is what the bridge transcribes most simply.
 *     (The vendored audio_pipeline remains the v2 upgrade path.)
 *
 * Button map (board_buttons(): [0] = talk, [1] = action, when present):
 *   talk    hold          -> push-to-talk
 *   action  single click  -> action "status"
 *   action  long press    -> action "approve"
 *   action  double click  -> action "stop"
 */

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

#include "button_gpio.h"
#include "cJSON.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "iot_button.h"
#include "nvs_flash.h"

#include "audio_input.h"
#include "board.h"
#include "ui_status.h"
#include "voice_ws.h"

static const char *TAG = "muse_remote";

#define MAX_BUTTONS 4
#define CAPTURE_CHUNK_SAMPLES 1024  /* 64 ms of 16 kHz mono PCM16 */

/* ------------------------------------------------------------------ */
/* App events (same queue pattern as upstream main.c)                  */
/* ------------------------------------------------------------------ */

typedef enum {
    APP_EVENT_BUTTON_DOWN,
    APP_EVENT_BUTTON_UP,
    APP_EVENT_BUTTON_CLICK,
    APP_EVENT_BUTTON_LONG,
    APP_EVENT_BUTTON_DOUBLE,
    APP_EVENT_WS_CONNECTED,
    APP_EVENT_WS_DISCONNECTED,
    APP_EVENT_WS_MESSAGE,
} app_event_type_t;

typedef struct {
    app_event_type_t type;
    uint32_t button;
    char *json;  /* owned copy for APP_EVENT_WS_MESSAGE */
} app_event_t;

static QueueHandle_t s_events;

static void queue_event(app_event_type_t type, uint32_t button, char *json)
{
    if (!s_events) {
        free(json);
        return;
    }
    app_event_t event = {.type = type, .button = button, .json = json};
    if (xQueueSend(s_events, &event, 0) != pdTRUE) {
        free(json);
    }
}

/* ------------------------------------------------------------------ */
/* Buttons — facts only; the app task decides what they mean           */
/* ------------------------------------------------------------------ */

static void button_down_cb(void *handle, void *usr)
{
    queue_event(APP_EVENT_BUTTON_DOWN, (uint32_t)(uintptr_t)usr, NULL);
}
static void button_up_cb(void *handle, void *usr)
{
    queue_event(APP_EVENT_BUTTON_UP, (uint32_t)(uintptr_t)usr, NULL);
}
static void button_click_cb(void *handle, void *usr)
{
    queue_event(APP_EVENT_BUTTON_CLICK, (uint32_t)(uintptr_t)usr, NULL);
}
static void button_long_cb(void *handle, void *usr)
{
    queue_event(APP_EVENT_BUTTON_LONG, (uint32_t)(uintptr_t)usr, NULL);
}
static void button_double_cb(void *handle, void *usr)
{
    queue_event(APP_EVENT_BUTTON_DOUBLE, (uint32_t)(uintptr_t)usr, NULL);
}

static void buttons_init(void)
{
    const board_button_t *buttons = NULL;
    size_t count = board_buttons(&buttons);
    if (count > MAX_BUTTONS) {
        count = MAX_BUTTONS;
    }
    for (size_t i = 0; i < count; i++) {
        button_config_t config = {
            .type = BUTTON_TYPE_GPIO,
            .long_press_time = 800,
            .short_press_time = 200,
            .gpio_button_config = {
                .gpio_num = buttons[i].gpio,
                .active_level = 0,
            },
        };
        button_handle_t handle = iot_button_create(&config);
        if (!handle) {
            ESP_LOGW(TAG, "button %u not created", (unsigned)i);
            continue;
        }
        void *arg = (void *)(uintptr_t)i;
        iot_button_register_cb(handle, BUTTON_PRESS_DOWN, button_down_cb, arg);
        iot_button_register_cb(handle, BUTTON_PRESS_UP, button_up_cb, arg);
        if (i > 0) {  /* the action button also reports gestures */
            iot_button_register_cb(handle, BUTTON_SINGLE_CLICK,
                                   button_click_cb, arg);
            iot_button_register_cb(handle, BUTTON_LONG_PRESS_START,
                                   button_long_cb, arg);
            iot_button_register_cb(handle, BUTTON_DOUBLE_CLICK,
                                   button_double_cb, arg);
        }
    }
}

/* ------------------------------------------------------------------ */
/* Sending protocol messages                                           */
/* ------------------------------------------------------------------ */

static char s_device_id[32];

static void send_json(cJSON *root)
{
    char *printed = cJSON_PrintUnformatted(root);
    if (printed) {
        voice_ws_send_text(printed);
        cJSON_free(printed);
    }
    cJSON_Delete(root);
}

static void send_hello(void)
{
    cJSON *root = cJSON_CreateObject();
    cJSON_AddNumberToObject(root, "v", 1);
    cJSON_AddStringToObject(root, "type", "hello");
    cJSON_AddStringToObject(root, "device_id", s_device_id);
    cJSON_AddStringToObject(root, "name", CONFIG_MUSE_DEVICE_NAME);
    cJSON_AddStringToObject(root, "kind", "hardware");
    cJSON *caps = cJSON_AddArrayToObject(root, "caps");
    cJSON_AddItemToArray(caps, cJSON_CreateString("audio"));
    cJSON_AddItemToArray(caps, cJSON_CreateString("display"));
    cJSON_AddItemToArray(caps, cJSON_CreateString("actions"));
    cJSON_AddStringToObject(root, "fw", "muse-remote-0.1.0");
    if (strlen(CONFIG_MUSE_BRIDGE_TOKEN) > 0) {
        cJSON_AddStringToObject(root, "token", CONFIG_MUSE_BRIDGE_TOKEN);
    }
    send_json(root);
}

static void send_action(const char *action)
{
    cJSON *root = cJSON_CreateObject();
    cJSON_AddNumberToObject(root, "v", 1);
    cJSON_AddStringToObject(root, "type", "action");
    char id[24];
    snprintf(id, sizeof(id), "stk-%u", (unsigned)esp_timer_get_time());
    cJSON_AddStringToObject(root, "id", id);
    cJSON_AddStringToObject(root, "action", action);
    send_json(root);
    ESP_LOGI(TAG, "action: %s", action);
}

/* ------------------------------------------------------------------ */
/* Push-to-talk capture (its own task; flag-driven, like the pipeline) */
/* ------------------------------------------------------------------ */

static volatile bool s_recording;
static volatile uint32_t s_capture_bytes;
static uint32_t s_capture_id;
static int64_t s_capture_started_us;

static void capture_task(void *arg)
{
    static int16_t chunk[CAPTURE_CHUNK_SAMPLES];
    while (true) {
        if (!s_recording) {
            vTaskDelay(pdMS_TO_TICKS(10));
            continue;
        }
        if (audio_input_open() != ESP_OK) {
            ESP_LOGE(TAG, "mic open failed");
            s_recording = false;
            continue;
        }
        while (s_recording) {
            if (audio_input_read(chunk, CAPTURE_CHUNK_SAMPLES) != ESP_OK) {
                break;
            }
            size_t bytes = CAPTURE_CHUNK_SAMPLES * sizeof(int16_t);
            if (voice_ws_send_binary((const uint8_t *)chunk, bytes) == ESP_OK) {
                s_capture_bytes += bytes;
            }
        }
        audio_input_close();
    }
}

static void ptt_start(void)
{
    if (s_recording || !voice_ws_is_connected()) {
        return;
    }
    s_capture_id++;
    s_capture_bytes = 0;
    s_capture_started_us = esp_timer_get_time();
    cJSON *root = cJSON_CreateObject();
    cJSON_AddNumberToObject(root, "v", 1);
    cJSON_AddStringToObject(root, "type", "ptt_start");
    char id[24];
    snprintf(id, sizeof(id), "stk-%u", (unsigned)s_capture_id);
    cJSON_AddStringToObject(root, "id", id);
    cJSON_AddStringToObject(root, "format", "pcm16");
    cJSON_AddNumberToObject(root, "sample_rate", AUDIO_INPUT_SAMPLE_RATE);
    send_json(root);
    s_recording = true;
    ui_status_set_recording(s_capture_id);
    ESP_LOGI(TAG, "ptt start %s", id);
}

static void ptt_end(void)
{
    if (!s_recording) {
        return;
    }
    s_recording = false;
    vTaskDelay(pdMS_TO_TICKS(80));  /* let the capture task drain + close */
    cJSON *root = cJSON_CreateObject();
    cJSON_AddNumberToObject(root, "v", 1);
    cJSON_AddStringToObject(root, "type", "ptt_end");
    char id[24];
    snprintf(id, sizeof(id), "stk-%u", (unsigned)s_capture_id);
    cJSON_AddStringToObject(root, "id", id);
    cJSON_AddNumberToObject(root, "bytes", s_capture_bytes);
    cJSON_AddNumberToObject(root, "duration_ms",
                            (esp_timer_get_time() - s_capture_started_us) / 1000);
    send_json(root);
    ui_status_set_idle();
    ESP_LOGI(TAG, "ptt end %s (%u bytes)", id, (unsigned)s_capture_bytes);
}

/* ------------------------------------------------------------------ */
/* Bridge -> screen: our states onto upstream's ui_status machine      */
/* ------------------------------------------------------------------ */

static void apply_state(const char *state, const char *text)
{
    if (!state) {
        return;
    }
    if (strcmp(state, "idle") == 0) {
        ui_status_set_idle();
    } else if (strcmp(state, "working") == 0) {
        ui_status_set_output(0x2f6bff, 0, false, "Muse",
                             text ? text : "Working…", NULL);
    } else if (strcmp(state, "waiting") == 0) {
        ui_status_set_output(0xffa726, 0, false, "Needs you",
                             text ? text : "", NULL);
    } else if (strcmp(state, "done") == 0) {
        ui_status_set_output(0x35c163, 0, false, "Done",
                             text ? text : "", NULL);
    } else if (strcmp(state, "error") == 0) {
        ui_status_set_error(text ? text : "error");
    }
}

static const char *json_str(const cJSON *obj, const char *key)
{
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(obj, key);
    return cJSON_IsString(item) ? item->valuestring : NULL;
}

static void handle_bridge_message(const char *json)
{
    cJSON *root = cJSON_Parse(json);
    if (!root) {
        return;
    }
    const char *type = json_str(root, "type");
    if (type && strcmp(type, "state_snapshot") == 0) {
        apply_state(json_str(root, "state"), json_str(root, "text"));
        const cJSON *display = cJSON_GetObjectItemCaseSensitive(root, "display");
        const char *line1 = json_str(display, "line1");
        if (line1) {
            ui_status_set_partial_text(line1);
        }
    } else if (type && strcmp(type, "state") == 0) {
        apply_state(json_str(root, "state"), json_str(root, "text"));
    } else if (type && strcmp(type, "display") == 0) {
        const char *line1 = json_str(root, "line1");
        if (line1) {
            ui_status_set_partial_text(line1);
        }
    } else if (type && strcmp(type, "event") == 0) {
        const cJSON *event = cJSON_GetObjectItemCaseSensitive(root, "event");
        const char *summary = json_str(event, "summary");
        if (summary && !s_recording) {
            ui_status_set_partial_text(summary);
        }
    } else if (type && strcmp(type, "ack") == 0) {
        const char *detail = json_str(root, "detail");
        if (detail) {
            ui_status_set_partial_text(detail);
        }
    }
    cJSON_Delete(root);
}

/* ------------------------------------------------------------------ */
/* Transport callbacks                                                 */
/* ------------------------------------------------------------------ */

static void ws_message_cb(const char *json, size_t len)
{
    char *copy = strndup(json, len);
    if (copy) {
        queue_event(APP_EVENT_WS_MESSAGE, 0, copy);
    }
}

static void ws_connection_cb(bool connected)
{
    queue_event(connected ? APP_EVENT_WS_CONNECTED
                          : APP_EVENT_WS_DISCONNECTED, 0, NULL);
}

/* ------------------------------------------------------------------ */
/* Wi-Fi (station; credentials from menuconfig)                        */
/* ------------------------------------------------------------------ */

static void wifi_event_handler(void *arg, esp_event_base_t base,
                               int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        voice_ws_start(CONFIG_MUSE_BRIDGE_URL);
    }
}

static void wifi_init(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_event_handler_register(
        WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(
        IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event_handler, NULL));
    wifi_config_t config = {0};
    strncpy((char *)config.sta.ssid, CONFIG_MUSE_WIFI_SSID,
            sizeof(config.sta.ssid));
    strncpy((char *)config.sta.password, CONFIG_MUSE_WIFI_PASSWORD,
            sizeof(config.sta.password));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &config));
    ESP_ERROR_CHECK(esp_wifi_start());
}

/* ------------------------------------------------------------------ */
/* App task + entry                                                    */
/* ------------------------------------------------------------------ */

static void app_task(void *arg)
{
    app_event_t event;
    while (true) {
        if (xQueueReceive(s_events, &event, portMAX_DELAY) != pdTRUE) {
            continue;
        }
        switch (event.type) {
        case APP_EVENT_BUTTON_DOWN:
            if (event.button == 0) {
                ptt_start();
            }
            break;
        case APP_EVENT_BUTTON_UP:
            if (event.button == 0) {
                ptt_end();
            }
            break;
        case APP_EVENT_BUTTON_CLICK:
            send_action("status");
            break;
        case APP_EVENT_BUTTON_LONG:
            send_action("approve");
            break;
        case APP_EVENT_BUTTON_DOUBLE:
            send_action("stop");
            break;
        case APP_EVENT_WS_CONNECTED:
            send_hello();
            break;
        case APP_EVENT_WS_DISCONNECTED:
            if (s_recording) {
                ptt_end();
            }
            ui_status_set_error("bridge offline");
            break;
        case APP_EVENT_WS_MESSAGE:
            if (event.json) {
                handle_bridge_message(event.json);
            }
            break;
        }
        free(event.json);
    }
}

void app_main(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES ||
        err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ESP_ERROR_CHECK(nvs_flash_init());
    }

    uint8_t mac[6];
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    snprintf(s_device_id, sizeof(s_device_id), "sticks3-%02x%02x%02x",
             mac[3], mac[4], mac[5]);

    ESP_ERROR_CHECK(board_init());
    ESP_ERROR_CHECK(ui_status_init());
    ui_status_set_device_name(CONFIG_MUSE_DEVICE_NAME);
    ui_status_set_idle_hint("Muse Remote");
    ui_status_set_idle();

    s_events = xQueueCreate(16, sizeof(app_event_t));
    buttons_init();
    voice_ws_set_message_callback(ws_message_cb);
    voice_ws_set_connection_callback(ws_connection_cb);
    wifi_init();

    xTaskCreate(capture_task, "capture", 4096, NULL, 5, NULL);
    xTaskCreate(app_task, "app", 6144, NULL, 5, NULL);
    ESP_LOGI(TAG, "muse-remote firmware up, device %s", s_device_id);
}
