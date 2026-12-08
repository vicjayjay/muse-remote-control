# Header-only component: the DIY board's pin map (diy_board.h).
# Both the board component and the inmp441_input component read the
# pins from here, so the wiring has exactly one source of truth and
# the two components stay free of a dependency cycle.
idf_component_register(
    INCLUDE_DIRS "include"
    REQUIRES hal
)
