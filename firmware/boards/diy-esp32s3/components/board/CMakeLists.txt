idf_component_register(
    SRCS "board.c"
    REQUIRES board_api ui_status inmp441_input diy_pins
    PRIV_REQUIRES esp_lcd esp_driver_gpio esp_hw_support esp_rom
)
