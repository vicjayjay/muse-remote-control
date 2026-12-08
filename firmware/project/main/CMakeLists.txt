# Target-independent on purpose: the app speaks only to the board_api
# contract (board / audio_input / ui_status) and to voice_ws. The
# board-specific pieces — stick_s3_board + es8311_input on the StickS3
# target, inmp441_input on the DIY target — are pulled in by the
# selected `board` component's own REQUIRES, never named here, so
# muse_main.c builds unchanged for both boards.
idf_component_register(
    SRCS "muse_main.c"
    INCLUDE_DIRS "."
    REQUIRES board board_api ui_status voice_ws
             button cjson esp_wifi esp_event esp_netif nvs_flash esp_timer
)
