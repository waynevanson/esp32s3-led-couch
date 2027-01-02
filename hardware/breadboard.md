# Breadboard build — ESP32-S3-Zero LED couch controller

This is the solderless-breadboard implementation of the controller using
through-hole parts available from Jaycar and a `7405` open-collector hex
inverter, with no SMD parts. The KiCad carrier board in [`kicad/`](kicad/) and
its BOM in [`README.md`](README.md) use the same through-hole parts and 7405
level shifter, with PCB-mount terminal blocks and fuse holder.

## What you need

Already owned:

- Waveshare ESP32-S3-Zero
- 2 × SK6812 RGBW strips (5 m / 300 LEDs each)
- 5 V LED power supply (the firmware current budget assumes up to 10 A)

Buy from Jaycar:

|     Qty | Part                                                 | Jaycar link                                                                                                                                                                       | Notes                                                                                                                            |
| ------: | ---------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
|       4 | SR1230 rotary encoder with pushbutton                | [SR1230](https://www.jaycar.com.au/rotary-encoder-switch-with-pushbutton/p/SR1230)                                                                                                | 30 detents / 15 pulses per revolution. PCB-mount; solder hook-up wires to the A/C/B and S1/S2 pins for the breadboard.           |
|       1 | 7405 hex inverter, open-collector, DIP-14            | [ZL3405](https://www.jaycar.com.au/7405-hex-inverter-with-oc-inputs-ic/p/ZL3405)                                                                                                  | U2 level shifter. 16 mA sink; 470 Ω pull-ups draw ~10.6 mA. Jaycar title says "oc inputs" — the 7405 has open-collector outputs. |
| 2 packs | 470 Ω 1 W resistors, pack of 2                       | [RR2766](https://www.jaycar.com.au/470-ohm-1-watt-carbon-film-resistors-pack-of-2/p/RR2766)                                                                                       | 4 needed: R17–R20 7405 pull-ups.                                                                                                 |
| 2 packs | 10 kΩ 0.5 W metal-film resistors, pack of 8          | [RR0596](https://www.jaycar.com.au/10k-ohm-0-5-watt-metal-film-resistors-pack-of-8/p/RR0596)                                                                                      | 13 needed: 12 encoder pull-ups (R5–R16) + data pulldown R4.                                                                      |
|  1 pack | 330 Ω 0.5 W metal-film resistors, pack of 8          | [RR0560](https://www.jaycar.com.au/330-ohm-0-5-watt-metal-film-resistors-pack-of-8/p/RR0560)                                                                                      | 2 needed: strip data series resistors R2/R3.                                                                                     |
|  1 pack | 1 kΩ 0.5 W metal-film resistors, pack of 8           | [RR0572](https://www.jaycar.com.au/1k-ohm-0-5-watt-metal-film-resistors-pack-of-8/p/RR0572)                                                                                       | 1 needed: power LED resistor R1.                                                                                                 |
| 4 packs | 10 nF 50 V ceramic capacitors, pack of 2             | [RC5348](https://www.jaycar.com.au/10nf-50vdc-ceramic-capacitors-pack-of-2/p/RC5348)                                                                                              | 8 needed: C7–C18 A/B filters (10 nF on A/B, 100 nF on SW).                                                                       |
|       8 | 100 nF 50 V monolithic capacitors (or 1 pack of 100) | [RC5490](https://www.jaycar.com.au/100nf-50vdc-monolithic-capacitor/p/RC5490) / [RC5496](https://www.jaycar.com.au/0-1uf-50v-blue-chip-monolithic-capacitor-pack-of-100/p/RC5496) | 4 encoder switch debounce + 4 decoupling.                                                                                        |
|       1 | 1000 µF 16 V low-ESR electrolytic                    | [RE6316](https://www.jaycar.com.au/1000uf-16vdc-low-esr-electrolytic-capacitor/p/RE6316)                                                                                          | C1 bulk capacitor across the fused LED supply.                                                                                   |
|       1 | 10 µF 25 V electrolytic                              | [RE6070](https://www.jaycar.com.au/10uf-25vdc-electrolytic-rb-capacitor/p/RE6070)                                                                                                 | C3 decoupling near the ESP32-S3-Zero.                                                                                            |
|       1 | 5 mm red LED                                         | [ZD0150](https://www.jaycar.com.au/red-5mm-led-8mcd-round-diffused/p/ZD0150)                                                                                                      | D1 power indicator.                                                                                                              |
|       1 | 830 tie-point breadboard                             | [PB8815](https://www.jaycar.com.au/arduino-compatible-breadboard-with-830-tie-points/p/PB8815)                                                                                    | Main prototype board.                                                                                                            |
|       1 | Breadboard jumper kit                                | [PB8850](https://www.jaycar.com.au/breadboard-jumper-kit/p/PB8850)                                                                                                                | Logic and data jumpers.                                                                                                          |
|       1 | 40-pin header strip                                  | [HM3212](https://www.jaycar.com.au/40-pin-header-terminal-strip/p/HM3212)                                                                                                         | Cut 2 × 9 pins for the ESP32-S3-Zero if it has no headers.                                                                       |
|  1 pack | Hook-up wire pack, 2 m each                          | [WH3025](https://www.jaycar.com.au/hook-up-wire-pack-2-metres-each/p/WH3025)                                                                                                      | Encoder leads and data wires.                                                                                                    |
|       1 | 10 A standard blade fuse                             | [SF5026](https://www.jaycar.com.au/10a-red-standard-blade-fuse-with-led-indicator/p/SF5026)                                                                                       | F1, protects the fused 5 V distribution feeding strips and controller.                                                           |
|       1 | Standard blade fuse holder, screw terminals          | [SZ2044](https://www.jaycar.com.au/30a-32vdc-standard-blade-fuse-holder-with-screw-terminals/p/SZ2044)                                                                            | Inline between PSU and strip distribution.                                                                                       |
|       1 | 30 A 12-way screw terminal strip                     | [HM3198](https://www.jaycar.com.au/30-amp-12-way-screw-terminal-strip/p/HM3198)                                                                                                   | Cut sections for +5V, GND and power injection.                                                                                   |
|       1 | 15 A twin-core power cable                           | [WH3079](https://www.jaycar.com.au/15a-twin-core-power-cable-red-white/p/WH3079)                                                                                                  | PSU, fuse, distribution, strip and breadboard power wiring.                                                                      |

Recommended for the controller branch:

- 1 × 1 A inline fuse and holder for the breadboard +5V feed. The 10 A fuse
  protects the distribution, not the thin breadboard jumpers.

Optional knobs:

- 4 × 16 mm knob for the SR1230 6 mm D-shaft — [HK7009](https://www.jaycar.com.au/16mm-black-anodised-knob/p/HK7009)
  or [HK7020](https://www.jaycar.com.au/16mm-brushed-aluminium-knob/p/HK7020).

## Breadboard layout

Use the top power rails for `+3V3` and `GND`, and the bottom rails for `+5V`
and `GND`. Bridge the two `GND` rails together. The fused PSU `+5V` branch
feeds the bottom `+5V` rail so the PSU powers the whole controller; keep the
8 A strip load **off the breadboard**.

```text
  +3V3 rail  ───────────────────────────────────────────────────────────
  GND rail   ───────────────────────────────────────────────────────────

  [HUE bank]      [CHROMA bank]     [LIGHTNESS bank]    [BRIGHT bank]
   A/B/SW nodes     A/B/SW nodes      A/B/SW nodes        A/B/SW nodes
   10k pull-ups     10k pull-ups      10k pull-ups        10k pull-ups
   10n/10n/100n     10n/10n/100n      10n/10n/100n        10n/10n/100n

  [ESP32-S3-Zero, 2 × 9 header]        [7405 DIP-14]
  [R4 10k pulldown]                    [R17–R20 470 Ω pull-ups]
  [C2 100n, C3 10 µF, C4 100n]         [R2/R3 330 Ω, C5 100n]

  +5V rail   <── fused PSU +5V (ESP32 pad 1, 7405 VCC, R17–R20 pull-ups)
  GND rail   ── common with distribution GND ───────────────────────────
```

- Each encoder signal (A, B, SW) gets its own vertical 5-hole strip as its
  node. Connect the 10 kΩ pull-up from that node to `+3V3`, and the capacitor
  from that node to `GND`.
- Use one bank of three signal nodes per encoder.
- The ESP32-S3-Zero has 15.24 mm between its two pad rows. Solder the 2 × 9
  headers and plug it across the centre channel, or connect it off-board with
  female-to-male jumpers if the rows do not line up with the holes you want.
- The 7405 is a DIP-14 part and straddles the centre channel like a normal DIP
  IC. Its unused inputs (pins 11 and 13) go to `GND`; outputs 10 and 12 are
  left unconnected.

### Encoder wiring

Each SR1230 has quadrature contacts A and B with common C, plus pushbutton
contacts S1 and S2. Tie **C** and **S2** to `GND` at the encoder.

| Encoder         | Prefix    | A (GPIO)        | B (GPIO)        | SW (GPIO)       | Pull-ups            | Capacitors                 |
| --------------- | --------- | --------------- | --------------- | --------------- | ------------------- | -------------------------- |
| SW1 `HUE`       | HUE       | GPIO44 (pad 11) | GPIO11 (pad 14) | GPIO10 (pad 15) | R5, R6, R7 10 kΩ    | C7, C8 10 nF; C9 100 nF    |
| SW2 `CHROMA`    | CHROMA    | GPIO9 (pad 16)  | GPIO8 (pad 17)  | GPIO7 (pad 18)  | R8, R9, R10 10 kΩ   | C10, C11 10 nF; C12 100 nF |
| SW3 `LIGHTNESS` | LIGHTNESS | GPIO6 (pad 9)   | GPIO5 (pad 8)   | GPIO4 (pad 7)   | R11, R12, R13 10 kΩ | C13, C14 10 nF; C15 100 nF |
| SW4 `BRIGHT`    | BRIGHT    | GPIO3 (pad 6)   | GPIO2 (pad 5)   | GPIO1 (pad 4)   | R14, R15, R16 10 kΩ | C16, C17 10 nF; C18 100 nF |

Each pull-up goes from its signal node to `+3V3`. Each capacitor goes from its
signal node to `GND`.

### ESP32-S3-Zero pin map

| Pad | Module pin | GPIO | Net          | Breadboard connection                            |
| --: | ---------- | ---: | ------------ | ------------------------------------------------ |
|   1 | 5V         |    — | +5V          | Breadboard +5V rail (fused PSU; see power notes) |
|   2 | GND        |    — | GND          | Breadboard GND                                   |
|   3 | 3V3        |    — | +3V3         | Breadboard +3V3 rail                             |
|   4 | IO1        |    1 | BRIGHT_SW    | SW4 SW node                                      |
|   5 | IO2        |    2 | BRIGHT_B     | SW4 B node                                       |
|   6 | IO3        |    3 | BRIGHT_A     | SW4 A node                                       |
|   7 | IO4        |    4 | LIGHTNESS_SW | SW3 SW node                                      |
|   8 | IO5        |    5 | LIGHTNESS_B  | SW3 B node                                       |
|   9 | IO6        |    6 | LIGHTNESS_A  | SW3 A node                                       |
|  10 | IO43       |   43 | —            | Unconnected (UART0 TX; keep UART0 disabled)      |
|  11 | IO44       |   44 | HUE_A        | SW1 A node (UART0 RX; keep UART0 disabled)       |
|  12 | IO13       |   13 | LED_DATA_3V3 | R4 and 7405 pins 1 and 5                         |
|  13 | IO12       |   12 | —            | Unconnected                                      |
|  14 | IO11       |   11 | HUE_B        | SW1 B node                                       |
|  15 | IO10       |   10 | HUE_SW       | SW1 SW node                                      |
|  16 | IO9        |    9 | CHROMA_A     | SW2 A node                                       |
|  17 | IO8        |    8 | CHROMA_B     | SW2 B node                                       |
|  18 | IO7        |    7 | CHROMA_SW    | SW2 SW node                                      |

`LED_DATA_3V3` also has R4 (10 kΩ) to `GND` so the data line is low while the
ESP32-S3 boots.

## 7405 level shifter wiring

Use two inverting gates in series per strip so the overall data path is
non-inverting. Each open-collector gate output needs a 470 Ω pull-up to `+5V`.

| 7405 pin | Name | Connect to              | Notes                                       |
| -------: | ---- | ----------------------- | ------------------------------------------- |
|        1 | 1A   | `LED_DATA_3V3` (GPIO13) | Input from ESP32                            |
|        2 | 1Y   | `LED1_PRE`              | R17 470 Ω to `+5V`                          |
|        3 | 2A   | `LED1_PRE`              | Jumper to pin 2                             |
|        4 | 2Y   | `LED_DATA_OUT1`         | R18 470 Ω to `+5V`; R2 330 Ω to strip 1 DIN |
|        5 | 3A   | `LED_DATA_3V3` (GPIO13) | Second strip channel input                  |
|        6 | 3Y   | `LED2_PRE`              | R19 470 Ω to `+5V`                          |
|        7 | GND  | `GND`                   |                                             |
|        8 | 4Y   | `LED_DATA_OUT2`         | R20 470 Ω to `+5V`; R3 330 Ω to strip 2 DIN |
|        9 | 4A   | `LED2_PRE`              | Jumper to pin 6                             |
|       10 | 5Y   | —                       | Unused, leave open                          |
|       11 | 5A   | `GND`                   | Unused input tied low                       |
|       12 | 6Y   | —                       | Unused, leave open                          |
|       13 | 6A   | `GND`                   | Unused input tied low                       |
|       14 | VCC  | `+5V`                   | C5 100 nF to `GND` at the IC                |

Signal flow:

```text
ESP32 GPIO13 ──┬─> gate 1 (pins 1–2) ──> gate 2 (pins 3–4) ──> R2 330Ω ──> strip 1 DIN
               │       R17 470Ω↥+5V          R18 470Ω↥+5V
               │
               └─> gate 3 (pins 5–6) ──> gate 4 (pins 9–8) ──> R3 330Ω ──> strip 2 DIN
                       R19 470Ω↥+5V          R20 470Ω↥+5V
```

Keep the wires from the 7405 outputs through R2/R3 to the strip DIN pins
short. The 7405 is powered from the breadboard +5V rail.

## Power wiring

```text
PSU +5V ──> F1 10 A fuse holder ──> distribution +5V ──> strip 1 +5V
                                                       ├──> strip 2 +5V
                                                       ├──> 5V AUX / injection
                                                       └──> [1 A fuse] ──> breadboard +5V
                                                                             ├──> ESP32-S3-Zero 5V pad
                                                                             ├──> 7405 VCC (pin 14)
                                                                             └──> R17–R20 pull-ups

PSU GND ─────────────────────────> distribution GND ──> strip 1 GND
                                                       ├──> strip 2 GND
                                                       ├──> breadboard GND
                                                       └──> 5V AUX / injection
```

The PSU powers the whole system: the fused `+5V` distribution feeds the strips,
the breadboard `+5V` rail (ESP32-S3-Zero, 7405 and its pull-ups), and the power
LED. The ESP32-S3-Zero's onboard regulator then generates `+3V3` for the
encoder pull-ups.

- Use the 15 A twin-core cable and the 30 A screw terminal strip for the PSU,
  fuse and strip power path. Do not route the 8 A LED supply through the
  breadboard; only the low-current controller branch goes through the board.
- Run the breadboard `+5V` feed from the fused distribution through a 1 A
  inline fuse (recommended) to protect the breadboard jumpers and controller.
- Put C1 (1000 µF 16 V) across distribution `+5V` and `GND` near the strips.
- Put R1 (1 kΩ) + D1 (red LED) across distribution `+5V` and `GND` as the
  power indicator.
- Put C6 (100 nF) across distribution `+5V` and `GND` near the fuse/input.
- On the breadboard, C2 (100 nF) and C3 (10 µF) decouple the ESP32 +5V rail;
  C4 (100 nF) decouples the +3V3 rail; C5 (100 nF) sits at the 7405 VCC pin.
- The strip data inputs are the two DIN pins on the strip input connectors:
  strip 1 DIN comes from R2, strip 2 DIN from R3. Both strips share the same
  controller output pattern.
- **Do not connect USB power and the PSU 5 V rail at the same time.** The
  ESP32-S3-Zero ties USB VBUS directly to its 5V pad, so plugging USB into a
  PSU-powered board shorts the two 5 V sources together. For normal use leave
  USB unplugged. For flashing or serial monitor, either power the board from
  USB with the PSU disconnected, or use a data-only USB cable that blocks VBUS
  while the PSU is running.

## Bring-up checklist

1. Leave the fuse out and the PSU disconnected. Check continuity between
   `5V`, `3V3` and `GND` and verify no short between `+5V` and `GND`.
2. Solder the 2 × 9 header to the ESP32-S3-Zero if needed. With the PSU
   disconnected and strips disconnected, flash the firmware over USB and
   confirm the serial console comes up over USB Serial/JTAG. Unplug USB.
3. Insert the 10 A fuse, verify the PSU is set/fixed at **5 V** (never 12 V or
   24 V), and connect the fused `+5V` branch (via the 1 A fuse) to the
   breadboard `+5V` rail and PSU `GND` to the distribution/breadboard `GND`.
   Confirm the breadboard rail reads about 5 V, D1 lights, the `+3V3` rail
   reads about 3.3 V, and each encoder signal idles at 3.3 V and drops to 0 V
   when its A/B/SW contact closes.
4. Check the 7405 output levels: with `LED_DATA_3V3` idle low, `LED1_PRE` and
   `LED2_PRE` should sit near 5 V, and `LED_DATA_OUT1` / `LED_DATA_OUT2` near
   0 V.
5. Connect the strips to the distribution +5V/GND and the R2/R3 data outputs.
   Test each knob. Use the extra distribution positions for 5 V injection on
   long 5 m runs.
6. If a knob rotates in the wrong direction, swap its A/B leads or adjust the
   firmware decoding in `src/rotary_encoder.rs`.
7. The firmware limits estimated LED current to 8 A. Measure the real strip
   current and adjust `CHANNEL_CURRENT_MA` / `FIRMWARE_CURRENT_BUDGET_MA` if
   your strips differ.
