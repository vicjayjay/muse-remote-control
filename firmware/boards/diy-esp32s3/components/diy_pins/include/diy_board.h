#pragma once

#include "hal/gpio_types.h"

/*
 * Pin map for the muse-remote DIY board (ESP32-S3-DevKitC-1 class).
 *
 * This header is the single source of truth for the wiring: the pin
 * table in firmware/DIY-BUILD.md and both diagrams in
 * firmware/diagrams/ are generated and cross-checked against these
 * numbers (diagrams/check_pin_consistency.py). If you move a wire,
 * move it here first, then re-run the check.
 *
 * Choice notes:
 *  - No strapping pins (GPIO0/3/45/46), no USB pins (19/20), no
 *    console UART (43/44), nothing in the flash/PSRAM range (26–37).
 *  - The LCD group sits on one unbroken run of the J1 header
 *    (pins 15–20) and the microphone on the next (J1 pins 4–6), so
 *    both wire up as short ribbon runs with no crossings.
 *  - All three buttons are RTC GPIOs, so the talk button can double
 *    as the deep-sleep wake source.
 */

/* Buttons — active low, internal pull-up enabled by the button driver. */
#define DIY_PIN_BTN_TALK    GPIO_NUM_1   /* big PTT button (J3-4)  */
#define DIY_PIN_BTN_ACTION  GPIO_NUM_2   /* side button A (J3-5)   */
#define DIY_PIN_BTN_AUX     GPIO_NUM_15  /* side button B (J1-8)   */

/* INMP441 I2S microphone (I2S_NUM_0). */
#define DIY_PIN_I2S_BCLK    GPIO_NUM_4   /* -> SCK  (J1-4) */
#define DIY_PIN_I2S_WS      GPIO_NUM_5   /* -> WS   (J1-5) */
#define DIY_PIN_I2S_DIN     GPIO_NUM_6   /* <- SD   (J1-6) */

/* Optional passive buzzer (not driven by the v1 firmware — the
 * board_api HAL has no audio-out; the pad is wired for later use). */
#define DIY_PIN_BUZZER      GPIO_NUM_7   /* (J1-7) */

/* ST7789 1.14" 240x135 LCD module, SPI2_HOST. */
#define DIY_PIN_LCD_DC      GPIO_NUM_9   /* (J1-15) */
#define DIY_PIN_LCD_CS      GPIO_NUM_10  /* (J1-16) */
#define DIY_PIN_LCD_MOSI    GPIO_NUM_11  /* module SDA (J1-17) */
#define DIY_PIN_LCD_SCK     GPIO_NUM_12  /* module SCL (J1-18) */
#define DIY_PIN_LCD_BL      GPIO_NUM_13  /* backlight (J1-19) */
#define DIY_PIN_LCD_RST     GPIO_NUM_14  /* module RES (J1-20) */
