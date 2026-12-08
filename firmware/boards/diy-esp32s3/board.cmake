# muse-remote DIY board — hand-built from commodity parts on an
# ESP32-S3-DevKitC-1-class dev board. See ../../DIY-BUILD.md for the
# parts list, wiring and build record.
set(BOARD_TARGET esp32s3)

# The DIY board reuses upstream's shared ui_status screen component
# (the LVGL status machine + the board_lcd.h contract it draws through).
# It does NOT use the shared es8311_input component: there is no codec
# chip on this board — the microphone is a bare INMP441, implemented by
# this board's own inmp441_input component (in ./components, which the
# project adds to EXTRA_COMPONENT_DIRS itself via BOARD_DIR).
list(APPEND BOARD_EXTRA_COMPONENT_DIRS
    "${CMAKE_CURRENT_LIST_DIR}/../../vendor/voicestick/firmware/boards/shared/ui_status")
