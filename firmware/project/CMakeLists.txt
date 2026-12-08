cmake_minimum_required(VERSION 3.16)

# muse-remote firmware — one app, two board targets, selected by
# MUSE_BOARD (default: the M5Stack StickS3):
#
#   idf.py build                            -> m5stack_stick_s3
#   idf.py -DMUSE_BOARD=diy_esp32s3 build   -> diy_esp32s3
#
# Use a separate build directory per target (idf.py -B build-diy ...).
#
# The StickS3 target is a fork of 78/voicestick's ESP-IDF project
# (vendored under ../vendor/voicestick, MIT): upstream's board
# machinery selects the chip and pulls in the shared ES8311/LCD
# components; board_api is the HAL contract; the stick_s3_board
# component implements it for the StickS3.
#
# The DIY target (../boards/diy-esp32s3) implements the same board_api
# contract for a hand-built board — DevKitC-1, ST7789 module, INMP441
# microphone — and reuses upstream's shared ui_status screen component
# plus everything of ours below. See ../DIY-BUILD.md.
#
# Ours in both cases: components/voice_ws (transport) and
# main/muse_main.c (the app, target-independent).

set(VENDOR_DIR "${CMAKE_CURRENT_LIST_DIR}/../vendor/voicestick/firmware")

if(NOT DEFINED MUSE_BOARD)
    set(MUSE_BOARD "m5stack_stick_s3")
endif()
if(MUSE_BOARD STREQUAL "m5stack_stick_s3")
    set(BOARD_DIR "${VENDOR_DIR}/boards/m5stack_stick_s3")
elseif(MUSE_BOARD STREQUAL "diy_esp32s3")
    set(BOARD_DIR "${CMAKE_CURRENT_LIST_DIR}/../boards/diy-esp32s3")
else()
    message(FATAL_ERROR
        "Unknown MUSE_BOARD '${MUSE_BOARD}' (m5stack_stick_s3 | diy_esp32s3)")
endif()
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
project(muse_remote)
