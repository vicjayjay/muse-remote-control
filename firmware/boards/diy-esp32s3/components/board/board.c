#include "board.h"

#include "driver/gpio.h"
#include "driver/rtc_io.h"
#include "esp_check.h"
#include "esp_lcd_panel_st7789.h"
#include "esp_log.h"
#include "esp_sleep.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "board_lcd.h"
#include "diy_board.h"

/*
 * Board support for the muse-remote DIY board: an ESP32-S3-DevKitC-1
 * class dev board, a loose ST7789 LCD module, an INMP441 microphone
 * breakout and three tactile buttons. Same board_api contract as the
 * StickS3 board, a fraction of the machinery — there is no PMIC, no
 * IMU and no codec chip to manage, so most of this file is the LCD
 * wiring and honest stubs for the power questions a dev board cannot
 * answer. The microphone lives in the sibling inmp441_input component.
 */

static const char *TAG = "board";

static const board_button_t s_buttons[] = {
    {DIY_PIN_BTN_TALK, "primary"},     /* the big push-to-talk button */
    {DIY_PIN_BTN_ACTION, "secondary"}, /* side button A */
    {DIY_PIN_BTN_AUX, "aux"},          /* side button B — same action
                                          role as A (see DIY-BUILD.md) */
};

const char *board_hardware_name(void)
{
    return "diy_esp32s3";
}

size_t board_buttons(const board_button_t **buttons)
{
    *buttons = s_buttons;
    return sizeof(s_buttons) / sizeof(s_buttons[0]);
}

esp_err_t board_init(void)
{
    /* Nothing to bring up: the LCD is initialised by ui_status through
     * board_lcd_config(), the microphone by inmp441_input on each
     * recording session, and the buttons by the app's iot_button
     * instances. A dev board has no power chip waiting on us. */
    ESP_LOGI(TAG, "DIY board up (DevKitC-1 class, pins in diy_board.h)");
    return ESP_OK;
}

/* ------------------------------------------------------------------ */
/* LCD — the same panel class as the StickS3 (ST7789, 240x135 glass   */
/* in a 240x320 controller), stood upright: 135x240 portrait with    */
/* the same RAM offsets the StickS3 board uses, so the shared        */
/* ui_status screens lay out identically on both targets.            */
/* ------------------------------------------------------------------ */

static esp_err_t new_st7789(esp_lcd_panel_io_handle_t io, esp_lcd_panel_handle_t *panel)
{
    const esp_lcd_panel_dev_config_t config = {
        .reset_gpio_num = DIY_PIN_LCD_RST,
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = 16,
    };
    return esp_lcd_new_panel_st7789(io, &config, panel);
}

board_lcd_t board_lcd_config(void)
{
    return (board_lcd_t){
        .host = SPI2_HOST,
        .sck = DIY_PIN_LCD_SCK,
        .mosi = DIY_PIN_LCD_MOSI,
        .cs = DIY_PIN_LCD_CS,
        .dc = DIY_PIN_LCD_DC,
        .backlight = DIY_PIN_LCD_BL,
        .width = 135,
        .height = 240,
        .gap_x = 52,
        .gap_y = 40,
        .invert_colors = true,
        .new_panel = new_st7789,
    };
}

/* ------------------------------------------------------------------ */
/* Power — the v1 build is USB-powered and has no battery to gauge.  */
/* The answers below are the truth for that build, not placeholders: */
/* if you add the optional LiPo + charger (DIY-BUILD.md), this is    */
/* the section that grows a fuel gauge.                              */
/* ------------------------------------------------------------------ */

esp_err_t board_power_events_init(board_power_event_cb_t callback)
{
    (void)callback;  /* no charger or PMIC IRQ exists to wire up */
    return ESP_OK;
}

void board_power_events_rearm(void)
{
}

esp_err_t board_battery_level(int *level_percent)
{
    (void)level_percent;
    return ESP_ERR_NOT_SUPPORTED;  /* no battery in the v1 build */
}

esp_err_t board_battery_charging(bool *charging)
{
    *charging = false;
    return ESP_OK;
}

esp_err_t board_usb_powered(bool *usb_powered)
{
    *usb_powered = true;  /* USB is the only supply in the v1 build */
    return ESP_OK;
}

bool board_battery_critical(void)
{
    return false;  /* nothing to run flat */
}

esp_err_t board_prepare_deep_sleep(bool usb_wake_only)
{
    /* Wake on the talk button, like the StickS3 board; there is no
     * USB-insertion wake on a dev board, so usb_wake_only cannot be
     * honoured and sleep is refused in that case rather than faked. */
    if (usb_wake_only) {
        return ESP_ERR_NOT_SUPPORTED;
    }
    const gpio_num_t wake_gpio = DIY_PIN_BTN_TALK;
    if (!esp_sleep_is_valid_wakeup_gpio(wake_gpio)) {
        ESP_LOGE(TAG, "GPIO%d cannot wake from deep sleep", wake_gpio);
        return ESP_ERR_NOT_SUPPORTED;
    }

    (void)esp_sleep_disable_wakeup_source(ESP_SLEEP_WAKEUP_ALL);
    (void)esp_sleep_pd_config(ESP_PD_DOMAIN_RTC_PERIPH, ESP_PD_OPTION_ON);
    (void)rtc_gpio_pulldown_dis(wake_gpio);
    (void)rtc_gpio_pullup_en(wake_gpio);

    esp_err_t err = esp_sleep_enable_ext1_wakeup_io(1ULL << wake_gpio,
                                                    ESP_EXT1_WAKEUP_ANY_LOW);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "enable deep sleep wake failed: %s", esp_err_to_name(err));
        return err;
    }

    /* Same settle check as the StickS3 board: if the button is still
     * held we would wake again instantly, so abort and let the app
     * retry once it has been released. */
    int wait_ms = 0;
    while (gpio_get_level(wake_gpio) == 0 && wait_ms < 200) {
        vTaskDelay(pdMS_TO_TICKS(10));
        wait_ms += 10;
    }
    if (gpio_get_level(wake_gpio) == 0) {
        ESP_LOGW(TAG, "talk button still low after %d ms, abort deep sleep", wait_ms);
        return ESP_ERR_INVALID_STATE;
    }

    ESP_LOGI(TAG, "deep sleep armed, wake on talk button GPIO%d low", wake_gpio);
    return ESP_OK;
}
