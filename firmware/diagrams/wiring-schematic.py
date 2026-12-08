"""wiring-schematic — muse-remote DIY board wiring diagram.

Drawn with the house paper-figures conventions (Okabe-Ito palette,
sans-serif at final size, thin quiet linework, direct labelling).
Exports wiring-schematic.pdf / .svg / .png via save_figure().

The WIRES table below is one of the four sources the accuracy gate
compares (firmware/diagrams/check_pin_consistency.py): this script,
the pin table in firmware/DIY-BUILD.md, the pin-map diagram, and the
firmware's diy_board.h must all agree on every GPIO number.
"""

import os
import sys

sys.path.insert(0, os.path.expanduser("~/workspace/custom-skills/paper-figures"))
from paper_figures import OKABE_ITO, GREY, apply_style, new_figure, save_figure

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

# ------------------------------------------------------------------
# Wire data — (signal, gpio or None, dev-board pin label, destination
# block, destination pin label, colour group). Signal names match the
# DIY_PIN_* macros in diy_board.h with the prefix removed.
# ------------------------------------------------------------------
LCD = "lcd"
MIC = "mic"
BTN = "btn"
PWR = "pwr"
GND = "gnd"
BUZ = "buz"

COLOURS = {
    LCD: OKABE_ITO[2],   # sky blue
    MIC: OKABE_ITO[3],   # bluish green
    BTN: OKABE_ITO[1],   # orange
    PWR: OKABE_ITO[6],   # vermillion
    GND: GREY,
    BUZ: OKABE_ITO[7],   # reddish purple
}

# Destination blocks are drawn with their pins in exactly this order,
# top to bottom, and the dev board's stubs mirror the same order, so
# every wire below is a straight horizontal line.
LCD_PINS = ["VCC", "GND", "SCL", "SDA", "RES", "DC", "CS", "BLK"]
MIC_PINS = ["VDD", "GND", "SCK", "WS", "SD", "L/R"]

WIRES = [
    # signal,     gpio, dev label, dest,  dest pin, group
    ("3V3",       None, "3V3",     "lcd", "VCC",  PWR),
    ("GND",       None, "GND",     "lcd", "GND",  GND),
    ("LCD_SCK",   12,   "GPIO12",  "lcd", "SCL",  LCD),
    ("LCD_MOSI",  11,   "GPIO11",  "lcd", "SDA",  LCD),
    ("LCD_RST",   14,   "GPIO14",  "lcd", "RES",  LCD),
    ("LCD_DC",    9,    "GPIO9",   "lcd", "DC",   LCD),
    ("LCD_CS",    10,   "GPIO10",  "lcd", "CS",   LCD),
    ("LCD_BL",    13,   "GPIO13",  "lcd", "BLK",  LCD),
    ("3V3",       None, "3V3",     "mic", "VDD",  PWR),
    ("GND",       None, "GND",     "mic", "GND",  GND),
    ("I2S_BCLK",  4,    "GPIO4",   "mic", "SCK",  MIC),
    ("I2S_WS",    5,    "GPIO5",   "mic", "WS",   MIC),
    ("I2S_DIN",   6,    "GPIO6",   "mic", "SD",   MIC),
    ("GND",       None, "GND",     "mic", "L/R",  GND),
    ("BTN_TALK",  1,    "GPIO1",   "btn", "PTT",  BTN),
    ("BTN_ACTION", 2,   "GPIO2",   "btn", "ACT",  BTN),
    ("BTN_AUX",   15,   "GPIO15",  "btn", "AUX",  BTN),
    ("BUZZER",    7,    "GPIO7",   "buz", "+",    BUZ),
]


def block(ax, x, y, w, h, title, subtitle=None, title_size=7.5):
    ax.add_patch(FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0,rounding_size=1.2",
        linewidth=0.7, edgecolor="black", facecolor="white", zorder=3))
    ax.text(x + w / 2, y + h - 4.2, title, ha="center", va="center",
            fontsize=title_size, fontweight="bold", zorder=4)
    if subtitle:
        ax.text(x + w / 2, y + h - 8.4, subtitle, ha="center", va="center",
                fontsize=6, color=GREY, zorder=4)


def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    apply_style()
    fig, ax = new_figure("double", 140)
    ax.set_xlim(0, 183)
    ax.set_ylim(0, 140)
    ax.axis("off")
    ax.set_aspect("equal")

    ax.text(91.5, 137, "Muse Remote — DIY board wiring schematic",
            ha="center", fontsize=9, fontweight="bold")
    ax.text(91.5, 132.8,
            "Every connection in the DIY-BUILD.md pin table is drawn. "
            "GPIO numbers are the firmware's (diy_board.h).",
            ha="center", fontsize=6.5, color=GREY)

    # --- blocks -----------------------------------------------------
    dev_x, dev_w, dev_y, dev_h = 62, 46, 26, 98     # top at 124
    lcd_x, lcd_w, lcd_top, lcd_h = 140, 40, 124, 42  # y 82..124
    mic_x, mic_w, mic_top, mic_h = 140, 40, 74, 32   # y 42..74

    block(ax, dev_x, dev_y, dev_w, dev_h,
          "ESP32-S3-DevKitC-1", "ESP32-S3-WROOM-1")
    # USB stub on top of the dev block
    ax.add_patch(Rectangle((dev_x + 17, dev_y + dev_h), 12, 4,
                           linewidth=0.7, edgecolor="black",
                           facecolor="white", zorder=3))
    ax.text(dev_x + 23, dev_y + dev_h + 2, "USB", ha="center",
            va="center", fontsize=5.5, zorder=4)
    block(ax, lcd_x, lcd_top - lcd_h, lcd_w, lcd_h,
          "ST7789 LCD module", '1.14" 240x135, SPI', title_size=7)
    block(ax, mic_x, mic_top - mic_h, mic_w, mic_h,
          "INMP441 mic breakout", "I2S MEMS microphone", title_size=6.5)

    def pin_ys(pins, y_first, dy):
        return {p: y_first + i * dy for i, p in enumerate(pins)}

    # Both ends of each LCD/mic wire share the module-side y, so every
    # wire is one straight horizontal line and nothing crosses.
    lcd_mod_y = pin_ys(LCD_PINS, lcd_top - 12, -3.3)
    mic_mod_y = pin_ys(MIC_PINS, mic_top - 12, -3.3)
    dest_y = {"lcd": (lcd_mod_y, lcd_x), "mic": (mic_mod_y, mic_x)}

    for sig, gpio, label, dest, pin, grp in WIRES:
        if dest not in dest_y:
            continue
        ymap, dx = dest_y[dest]
        y = ymap[pin]
        c = COLOURS[grp]
        ax.plot([dev_x + dev_w, dx], [y, y], color=c, lw=0.9, zorder=2)
        ax.plot([dev_x + dev_w], [y], marker="o", ms=2.2, color=c, zorder=4)
        ax.plot([dx], [y], marker="o", ms=2.2, color=c, zorder=4)
        ax.text(dev_x + dev_w - 1.5, y, label, ha="right", va="center",
                fontsize=6, color="black", zorder=4)
        ax.text(dx + 1.5, y, pin, ha="left", va="center",
                fontsize=6, color="black", zorder=4)

    # --- buttons + buzzer ------------------------------------------
    btn_y = 17
    rail_y = 6
    btn_x = {"PTT": 70, "ACT": 96, "AUX": 122}
    btn_names = {
        "PTT": "PTT — talk\n(big, 12 mm)",
        "ACT": "Action A\n(click / long / double)",
        "AUX": "Action B\n(same role as A)",
    }
    for sig, gpio, label, dest, pin, grp in WIRES:
        if dest != "btn":
            continue
        x = btn_x[pin]
        c = COLOURS[grp]
        # signal drops to the button's left terminal
        ax.plot([x - 3, x - 3], [dev_y, btn_y], color=c, lw=0.9, zorder=2)
        ax.text(x - 3, dev_y + 3.2, label, ha="center", fontsize=6)
        # button symbol: two terminals, moving contact above
        ax.plot([x - 3], [btn_y], marker="o", ms=2.4, color="black", zorder=4)
        ax.plot([x + 3], [btn_y], marker="o", ms=2.4, color="black", zorder=4)
        ax.plot([x - 3, x + 2.4], [btn_y + 2.8, btn_y + 1.1],
                color="black", lw=0.8)
        # right terminal returns to the ground rail
        ax.plot([x + 3, x + 3], [btn_y, rail_y], color=GREY, lw=0.8, zorder=1)
        ax.text(x, btn_y - 3.6, btn_names[pin], ha="center", va="top",
                fontsize=5.5, color=GREY)

    # buzzer: tap from the dev block's bottom edge, run right, drop in
    for sig, gpio, label, dest, pin, grp in WIRES:
        if dest != "buz":
            continue
        c = COLOURS[grp]
        tap_x, bx = 84, 158
        ax.plot([tap_x, tap_x, bx, bx], [dev_y, 22.5, 22.5, btn_y + 4],
                color=c, lw=0.9, zorder=2)
        ax.text(104, 24.7, label, ha="center", fontsize=6, color=c)
        ax.add_patch(Rectangle((bx - 5, btn_y), 10, 4, linewidth=0.7,
                               edgecolor="black", facecolor="white", zorder=3))
        ax.text(bx, btn_y + 2, "+", ha="center", va="center", fontsize=6)
        ax.plot([bx + 5, bx + 5], [btn_y + 2, rail_y], color=GREY, lw=0.8,
                zorder=1)
        ax.text(bx, 30.5, "passive buzzer (optional,\nnot driven in v1)",
                ha="center", va="top", fontsize=5.5, color=GREY)

    # ground rail
    ax.plot([62, 170], [rail_y, rail_y], color=GREY, lw=0.9)
    ax.text(62, rail_y - 3.4,
            "GND rail — dev-board GND (J1-22 / J3-1, 21, 22). Buttons and "
            "buzzer return here;\nLCD and mic grounds are wired "
            "point-to-point (above).",
            fontsize=5.5, color=GREY, va="top")

    # legend
    lx, ly = 4, 122
    ax.text(lx, ly + 4, "Wire groups", fontsize=6.5, fontweight="bold")
    for i, (grp, name) in enumerate([
            (LCD, "LCD — SPI"),
            (MIC, "Microphone — I2S"),
            (BTN, "Buttons — active low"),
            (PWR, "3.3 V power"),
            (GND, "Ground"),
            (BUZ, "Buzzer — optional")]):
        y = ly - i * 4.6
        ax.plot([lx, lx + 7], [y, y], color=COLOURS[grp], lw=1.4)
        ax.text(lx + 9, y, name, fontsize=6, va="center")

    ax.text(4, 84, "Notes", fontsize=6.5, fontweight="bold")
    notes = [
        "Module pin order follows the",
        "common 8-pin ST7789 breakout;",
        "silkscreens vary — follow the",
        "pin names, not the positions.",
        "",
        "INMP441 L/R is tied to GND: the",
        "mic speaks in the left I2S slot,",
        "as the firmware reads it.",
        "",
        "The board is USB-powered in v1;",
        "the 3V3 rail shown feeds the",
        "LCD and the microphone.",
        "",
        "Buttons use the ESP32-S3 internal",
        "pull-ups (enabled by the button",
        "driver) — no resistors needed.",
    ]
    for i, line in enumerate(notes):
        ax.text(4, 79.5 - i * 3.4, line, fontsize=5.8, color=GREY)

    save_figure(fig, "wiring-schematic")
    plt.close(fig)


if __name__ == "__main__":
    main()
