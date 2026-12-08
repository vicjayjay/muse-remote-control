#include "audio_input.h"

#include "driver/i2s_std.h"
#include "esp_check.h"
#include "esp_log.h"

#include "diy_board.h"

/*
 * Microphone input for the DIY board: a bare INMP441 I2S MEMS
 * microphone, implementing the same audio_input.h contract the
 * StickS3 board meets with its ES8311 codec.
 *
 * The differences are the honest cost of a $3 microphone:
 *  - No codec, no gain stage. The INMP441's level is fixed by its
 *    own design; recordings run quieter than the codec build's and
 *    the bridge's transcriber takes them as they come.
 *  - The INMP441 speaks 24-bit audio in 32-bit I2S slots. We clock
 *    the bus exactly as its datasheet expects (64 BCK per stereo
 *    frame, left slot — the module's L/R pin is wired to ground)
 *    and keep the top 16 bits of each slot as PCM16.
 *
 * Opened for each recording session, like the codec implementation.
 */

static const char *TAG = "inmp441_input";

static i2s_chan_handle_t s_rx_handle;

/* Conversion scratch: one read call converts at most this many frames
 * at a time (the app asks for 1024 samples per call). */
#define CONVERT_CHUNK_FRAMES 256
static int32_t s_frames[CONVERT_CHUNK_FRAMES];

esp_err_t audio_input_open(void)
{
    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    chan_cfg.auto_clear = true;
    ESP_RETURN_ON_ERROR(i2s_new_channel(&chan_cfg, NULL, &s_rx_handle),
                        TAG, "create i2s channel");

    i2s_std_config_t std_cfg = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_INPUT_SAMPLE_RATE),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT,
                                                        I2S_SLOT_MODE_MONO),
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = DIY_PIN_I2S_BCLK,
            .ws = DIY_PIN_I2S_WS,
            .dout = I2S_GPIO_UNUSED,
            .din = DIY_PIN_I2S_DIN,
            .invert_flags = {0},
        },
    };
    /* The L/R pin is grounded, so the microphone speaks in the left
     * slot; the right slot is clocked (the part needs the full stereo
     * frame) but never read. */
    std_cfg.slot_cfg.slot_mask = I2S_STD_SLOT_LEFT;

    esp_err_t err = i2s_channel_init_std_mode(s_rx_handle, &std_cfg);
    if (err == ESP_OK) {
        err = i2s_channel_enable(s_rx_handle);
    }
    if (err != ESP_OK) {
        i2s_del_channel(s_rx_handle);
        s_rx_handle = NULL;
        ESP_LOGE(TAG, "open microphone: %s", esp_err_to_name(err));
    }
    return err;
}

esp_err_t audio_input_read(int16_t *samples, size_t count)
{
    size_t done = 0;
    while (done < count) {
        size_t want = count - done;
        if (want > CONVERT_CHUNK_FRAMES) {
            want = CONVERT_CHUNK_FRAMES;
        }
        size_t bytes_read = 0;
        esp_err_t err = i2s_channel_read(s_rx_handle, s_frames,
                                         want * sizeof(int32_t),
                                         &bytes_read, portMAX_DELAY);
        if (err != ESP_OK) {
            return err;
        }
        size_t frames = bytes_read / sizeof(int32_t);
        for (size_t i = 0; i < frames; i++) {
            /* 24-bit sample left-justified in the 32-bit slot: the
             * top 16 bits are the PCM16 value. */
            samples[done + i] = (int16_t)(s_frames[i] >> 16);
        }
        done += frames;
    }
    return ESP_OK;
}

void audio_input_close(void)
{
    if (s_rx_handle) {
        i2s_channel_disable(s_rx_handle);
        i2s_del_channel(s_rx_handle);
        s_rx_handle = NULL;
    }
}
