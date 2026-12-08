"""check_pin_consistency — the DIY board accuracy gate.

A pretty diagram with a wrong pin on it is a defect, not a
deliverable, so four independent sources must agree before the DIY
guide ships — and this script is the agreement check:

  1. the firmware HAL header  boards/diy-esp32s3/components/diy_pins/
     include/diy_board.h        (DIY_PIN_* macros)
  2. the wiring schematic     diagrams/wiring-schematic.py  (WIRES)
  3. the pin-map diagram      diagrams/pin-map.py           (USED +
     HEADERS)
  4. the pin table            firmware/DIY-BUILD.md         (markdown)

It also checks the header positions (J1-18 and friends) against
Espressif's published DevKitC-1 header tables, and that every pin
macro is actually used by the HAL implementation (board.c /
audio_input.c) — a macro nothing reads is a wire the firmware
ignores. BUZZER is the one documented exception: wired, not driven.

Run:  python3 check_pin_consistency.py     (exit 0 = PASS)
"""

import importlib.util
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIRMWARE = HERE.parent
HEADER = (FIRMWARE / "boards" / "diy-esp32s3" / "components" /
          "diy_pins" / "include" / "diy_board.h")
BOARD_C = FIRMWARE / "boards" / "diy-esp32s3" / "components" / "board" / "board.c"
AUDIO_C = (FIRMWARE / "boards" / "diy-esp32s3" / "components" /
           "inmp441_input" / "audio_input.c")
GUIDE = FIRMWARE / "DIY-BUILD.md"

# Espressif ESP32-S3-DevKitC-1 user guide, Header Block tables:
# gpio -> (header, pin number) for every pin this build uses.
ESPRESSIF = {
    1: ("J3", 4), 2: ("J3", 5), 4: ("J1", 4), 5: ("J1", 5),
    6: ("J1", 6), 7: ("J1", 7), 9: ("J1", 15), 10: ("J1", 16),
    11: ("J1", 17), 12: ("J1", 18), 13: ("J1", 19), 14: ("J1", 20),
    15: ("J1", 8),
}
# Macros with no firmware reader, by design (documented in the guide).
UNDRIVEN = {"BUZZER"}

failures = []


def check(cond, msg):
    if not cond:
        failures.append(msg)
    return cond


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # rendering is __main__-guarded
    return mod


# --- source 1: the HAL header --------------------------------------
hal = {}
for m in re.finditer(r"#define\s+DIY_PIN_(\w+)\s+GPIO_NUM_(\d+)",
                     HEADER.read_text()):
    hal[m.group(1)] = int(m.group(2))

# --- source 2: the wiring schematic --------------------------------
schem = {}
for sig, gpio, _label, _dest, _pin, _grp in load("wiring-schematic").WIRES:
    if gpio is not None:
        schem[sig] = gpio

# --- source 3: the pin-map diagram ---------------------------------
pinmap_mod = load("pin-map")
pinmap = {sig: gpio for gpio, (sig, _grp) in pinmap_mod.USED.items()}
pinmap_pos = {}
for header, names in pinmap_mod.HEADERS.items():
    for i, name in enumerate(names):
        if name.isdigit():
            pinmap_pos[int(name)] = (header, i + 1)

# --- source 4: the guide's pin table -------------------------------
guide = {}
for m in re.finditer(
        r"^\|\s*([A-Z][A-Z0-9_]*)\s*\|\s*GPIO(\d+)\s*\|\s*(J[13])-(\d+)\s*\|",
        GUIDE.read_text(), re.M):
    guide[m.group(1)] = (int(m.group(2)), (m.group(3), int(m.group(4))))

# --- compare ---------------------------------------------------------
signals = sorted(hal)
for name, src in (("schematic", schem), ("pin-map", pinmap)):
    check(set(src) == set(hal),
          f"{name}: signal set differs from HAL header "
          f"(missing {sorted(set(hal) - set(src))}, "
          f"extra {sorted(set(src) - set(hal))})")
    for sig in signals:
        if sig in src:
            check(src[sig] == hal[sig],
                  f"{name}: {sig} is GPIO{src[sig]}, HAL says GPIO{hal[sig]}")
check(set(guide) == set(hal),
      f"guide table: signal set differs from HAL header "
      f"(missing {sorted(set(hal) - set(guide))}, "
      f"extra {sorted(set(guide) - set(hal))})")
for sig in signals:
    if sig in guide:
        gpio, pos = guide[sig]
        check(gpio == hal[sig],
              f"guide table: {sig} is GPIO{gpio}, HAL says GPIO{hal[sig]}")
        check(pos == ESPRESSIF[hal[sig]],
              f"guide table: {sig} header {pos[0]}-{pos[1]}, Espressif "
              f"says {ESPRESSIF[hal[sig]][0]}-{ESPRESSIF[hal[sig]][1]}")
    gpio = hal[sig]
    check(pinmap_pos.get(gpio) == ESPRESSIF[gpio],
          f"pin-map: GPIO{gpio} sits at {pinmap_pos.get(gpio)}, "
          f"Espressif says {ESPRESSIF[gpio]}")

# every macro must be read by the implementation (or be BUZZER)
impl = BOARD_C.read_text() + AUDIO_C.read_text()
for sig in signals:
    if sig in UNDRIVEN:
        continue
    check(f"DIY_PIN_{sig}" in impl,
          f"HAL implementation never uses DIY_PIN_{sig}")

# --- report ----------------------------------------------------------
print(f"{'signal':12} {'GPIO':>5}  {'header':7} sources")
for sig in signals:
    gpio = hal[sig]
    hdr, no = ESPRESSIF[gpio]
    print(f"{sig:12} {gpio:>5}  {hdr}-{no:<4} HAL=schematic=pin-map=guide")
if failures:
    print("\nFAIL:")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print(f"\nPASS — {len(signals)} signals agree across the HAL header, "
      "both diagrams and the guide's pin table; header positions "
      "match Espressif's DevKitC-1 tables.")
