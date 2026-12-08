idf_component_register(
    SRCS "muse_main.c"
    INCLUDE_DIRS "."
    REQUIRES board board_api stick_s3_board ui_status es8311_input voice_ws
             button cjson esp_wifi esp_event esp_netif nvs_flash esp_timer
)
