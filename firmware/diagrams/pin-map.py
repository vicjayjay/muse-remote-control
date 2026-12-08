"""pin-map — ESP32-S3-DevKitC-1 header map for the muse-remote DIY board.

Drawn with the house paper-figures conventions (Okabe-Ito palette,
sans-serif at final size, direct labelling). Exports pin-map.pdf /
.svg / .png via save_figure().

The header tables below are Espressif's (ESP32-S3-DevKitC-1 user
guide, Header Block: J1 and J3, pin 1 at the top, front view with
the USB ports at the top). USED is one of the four sources the
accuracy gate compares (check_pin_consistency.py): this script, the
wiring schematic, the pin table in firmware/DIY-BUILD.md, and the
firmware's diy_board.h must all agree on every GPIO number.
"""

import sys

import os

sys.path.insert(0, os.path.expanduser("~/workspace/custom-skills/paper-figures"))
from paper_figures import OKABE_ITO, GREY, LIGHT_GREY, apply_style, new_figure, save_figure

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

# Header pin names in order, pin 1 (top) to pin 22 (bottom).
J1 = ["3V3", "3V3", "RST", "4", "5", "6", "7", "15", "16", "17", "18",
      "8", "3", "46", "9", "10", "11", "12", "13", "14", "5V", "G"]
J3 = ["G", "TX", "RX", "1", "2", "42", "41", "40", "39", "38", "37",
      "36", "35", "0", "45", "48", "47", "21", "20", "19", "G", "G"]
HEADERS = {"J1": J1, "J3": J3}

LCD, MIC, BTN, BUZ, PWR, GND = "lcd", "mic", "btn", "buz", "pwr", "gnd"
COLOURS = {
    LCD: OKABE_ITO[2], MIC: OKABE_ITO[3], BTN: OKABE_ITO[1],
    BUZ: OKABE_ITO[7], PWR: OKABE_ITO[6], GND: GREY,
}

# gpio -> (signal, group). Signal names match diy_board.h.
USED = {
    4: ("I2S_BCLK", MIC),
    5: ("I2S_WS", MIC),
    6: ("I2S_DIN", MIC),
    7: ("BUZZER", BUZ),
    15: ("BTN_AUX", BTN),
    9: ("LCD_DC", LCD),
    10: ("LCD_CS", LCD),
    11: ("LCD_MOSI", LCD),
    12: ("LCD_SCK", LCD),
    13: ("LCD_BL", LCD),
    14: ("LCD_RST", LCD),
    1: ("BTN_TALK", BTN),
    2: ("BTN_ACTION", BTN),
}
# Power pins used, by (header, pin number): one 3V3 tap, grounds.
USED_POWER = {("J1", 1): "3V3", ("J1", 22): "GND",
              ("J3", 1): "GND", ("J3", 21): "GND", ("J3", 22): "GND"}


def pin_label(name):
    if name in ("3V3", "5V", "G", "RST", "TX", "RX"):
        return name
    return f"GPIO{name}"


def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    apply_style()
    fig, ax = new_figure("double", 158)
    ax.set_xlim(0, 183)
    ax.set_ylim(0, 158)
    ax.axis("off")
    ax.set_aspect("equal")

    ax.text(91.5, 155, "ESP32-S3-DevKitC-1 — pin map for the DIY build",
            ha="center", fontsize=9, fontweight="bold")
    ax.text(91.5, 150.8,
            "Front view, USB ports at top. Coloured pins are the ones this "
            "build wires up; everything else stays empty.",
            ha="center", fontsize=6.5, color=GREY)

    bx, bw = 64, 55          # board body
    by, bh = 12, 128
    row_dy = 5.55
    top_y = by + bh - 9      # y of pin 1

    ax.add_patch(Rectangle((bx, by), bw, bh, linewidth=0.8,
                           edgecolor="black", facecolor="white", zorder=2))
    # USB ports
    for ux, lab in ((bx + 8, "USB-UART"), (bx + 33, "ESP32-S3 USB")):
        ax.add_patch(Rectangle((ux, by + bh), 14, 4.5, linewidth=0.7,
                               edgecolor="black", facecolor="white", zorder=2))
        ax.text(ux + 7, by + bh + 7.5, lab, ha="center", fontsize=5.5,
                color=GREY)
    # module can + antenna keep-clear
    ax.add_patch(Rectangle((bx + 6, top_y - 26), bw - 12, 30, linewidth=0.6,
                           edgecolor=GREY, facecolor="#F4F4F4", zorder=2))
    ax.text(bx + bw / 2, top_y - 8, "ESP32-S3-WROOM-1", ha="center",
            fontsize=6.5, zorder=3)
    ax.text(bx + bw / 2, top_y - 12.5, "antenna at top edge — keep clear",
            ha="center", fontsize=5.5, color=GREY, zorder=3)
    ax.text(bx + bw / 2, by + 12, "BOOT and RESET buttons\nare at this end "
            "of the real board", ha="center", fontsize=5.5, color=GREY)

    ax.text(bx - 8, top_y + 6, "J1", fontsize=7.5, fontweight="bold",
            ha="center")
    ax.text(bx + bw + 8, top_y + 6, "J3", fontsize=7.5, fontweight="bold",
            ha="center")

    for side, names in (("J1", J1), ("J3", J3)):
        for i, name in enumerate(names):
            no = i + 1
            y = top_y - i * row_dy
            left = side == "J1"
            sx = bx - 5 if left else bx + bw
            gpio = int(name) if name.isdigit() else None
            used = gpio in USED
            power = (side, no) in USED_POWER
            if used:
                colour = COLOURS[USED[gpio][1]]
                face = colour
            elif power:
                colour = COLOURS[PWR] if USED_POWER[(side, no)] == "3V3" \
                    else COLOURS[GND]
                face = colour
            else:
                colour = LIGHT_GREY
                face = "white"
            ax.add_patch(Rectangle((sx, y - 1.6), 5, 3.2, linewidth=0.6,
                                   edgecolor=colour, facecolor=face, zorder=3))
            ax.text(sx + 2.5, y, str(no), ha="center",
                    va="center", fontsize=5.0,
                    color="white" if (used or power) else GREY, zorder=4)
            label = pin_label(name)
            if used:
                sig = USED[gpio][0]
                text = f"{label} — {sig}"
                ax.text(sx - 2 if left else sx + 7, y, text,
                        ha="right" if left else "left", va="center",
                        fontsize=6.2, fontweight="bold",
                        color=COLOURS[USED[gpio][1]])
            elif power:
                ax.text(sx - 2 if left else sx + 7, y, label,
                        ha="right" if left else "left", va="center",
                        fontsize=6, color=COLOURS[PWR] if label == "3V3"
                        else GREY)
            else:
                ax.text(sx - 2 if left else sx + 7, y, label,
                        ha="right" if left else "left", va="center",
                        fontsize=6, color=GREY)

    # legend
    ly = 5.5
    ax.text(8, ly, "Used for:", fontsize=6.5, fontweight="bold", va="center")
    items = [(LCD, "LCD (SPI)"), (MIC, "mic (I2S)"),
             (BTN, "buttons"), (BUZ, "buzzer"),
             (PWR, "3V3"), (GND, "GND")]
    x = 26
    for grp, name in items:
        ax.add_patch(Rectangle((x, ly - 1.8), 4.5, 3.6, linewidth=0.5,
                               edgecolor=COLOURS[grp],
                               facecolor=COLOURS[grp]))
        ax.text(x + 6, ly, name, fontsize=6, va="center")
        x += 6 + len(name) * 1.55 + 6.5

    save_figure(fig, "pin-map")
    plt.close(fig)


if __name__ == "__main__":
    main()
