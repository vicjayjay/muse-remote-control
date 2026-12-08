cmake_minimum_required(VERSION 3.16)

# muse-remote StickS3 firmware — a fork of 78/voicestick's ESP-IDF project
# (vendored under ../vendor/voicestick, MIT). The board machinery is
# upstream's: BOARD_DIR/board.cmake selects the chip and pulls in the
# shared ES8311/LCD components; board_api is the HAL contract; the
# stick_s3_board component implements it for the M5Stack StickS3.
# Ours: components/voice_ws (transport) and main/muse_main.c (the app).

set(VENDOR_DIR "${CMAKE_CURRENT_LIST_DIR}/../vendor/voicestick/firmware")
set(BOARD_DIR "${VENDOR_DIR}/boards/m5stack_stick_s3")
include("${BOARD_DIR}/board.cmake")

set(IDF_TARGET "${BOARD_TARGET}")
set(SDKCONFIG "${CMAKE_BINARY_DIR}/sdkconfig")
set(SDKCONFIG_DEFAULTS
    "${VENDOR_DIR}/sdkconfig.defaults;${BOARD_DIR}/sdkconfig.defaults;${CMAKE_CURRENT_LIST_DIR}/sdkconfig.defaults")
set(EXTRA_COMPONENT_DIRS
    "${BOARD_DIR}/components"
    "${VENDOR_DIR}/components"
    ${BOARD_EXTRA_COMPONENT_DIRS}
    "${CMAKE_CURRENT_LIST_DIR}/components")
# Upstream's BLE transport and Opus pipeline are vendored for reference;
# muse-remote replaces them (voice_ws + raw PCM16), so skip building them.
set(EXCLUDE_COMPONENTS voice_ble audio_pipeline)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(muse_remote_sticks3)
