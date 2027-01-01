//! Hardware constants shared by firmware, tests and the KiCad project docs.
//!
//! Pin assignments follow the Waveshare ESP32-S3-Zero edge pads. See
//! `hardware/README.md` for the carrier board schematic.

/// Number of rotary encoders on the control deck.
pub const ENCODER_COUNT: usize = 4;

/// Rotary encoder GPIO assignments: (A, B, push switch) on ESP32-S3-Zero pads.
///
/// These mirror `hardware/scripts/design.py` exactly. The module is placed at
/// 180 degrees on the carrier board so its IO7..IO13 / IO43 / IO44 row faces
/// the hue, saturation, I2C and LED-data area, while IO1..IO6 face the
/// white-mix and brightness encoders on the right-hand side.
///
/// GPIO43/GPIO44 are UART0 TX/RX on the ESP32-S3, so the firmware must keep
/// the console on the USB Serial/JTAG controller (`esp-println` `jtag-serial`
/// feature) and must not use UART0 while the I2C bus is active.
pub const HUE_ENCODER: EncoderPins = EncoderPins {a: 44, b: 11, sw: 10};
pub const SATURATION_ENCODER: EncoderPins = EncoderPins {a: 9, b: 8, sw: 7};
pub const WHITE_ENCODER: EncoderPins = EncoderPins {a: 6, b: 5, sw: 4};
pub const BRIGHTNESS_ENCODER: EncoderPins = EncoderPins {a: 3, b: 2, sw: 1};

/// RMT output pin driving the SK6812 data line (through the 74AHCT125 level shifter).
pub const LED_DATA_GPIO: u8 = 13;

/// Reserved I2C bus for the VL53L0X ToF sensors used by later steps.
pub const I2C_SDA_GPIO: u8 = 12;
pub const I2C_SCL_GPIO: u8 = 43;

/// Pins reserved by the ESP32-S3-Zero module itself.
pub const ONBOARD_WS2812_GPIO: u8 = 21;
pub const USB_DM_GPIO: u8 = 19;
pub const USB_DP_GPIO: u8 = 20;
pub const BOOT_BUTTON_GPIO: u8 = 0;
// GPIO33..=GPIO37 are reserved for the module's octal PSRAM.

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct EncoderPins {
    pub a: u8,
    pub b: u8,
    pub sw: u8,
}

/// LEDs per strip (the supplied strips are 5 m / 300 LED SK6812 RGBW).
pub const LEDS_PER_STRIP: usize = 300;

/// Both strip outputs are driven with the same data signal.
pub const STRIP_OUTPUTS: u32 = 2;

/// Total LEDs powered by the 5 V supply.
pub const TOTAL_LEDS: u32 = LEDS_PER_STRIP as u32 * STRIP_OUTPUTS;

/// The supplied LED transformer is rated up to 10 A on its 5 V setting.
pub const PSU_MAX_CURRENT_MA: u32 = 10_000;

/// Firmware current budget. Keeps ~2 A of headroom for the ESP32-S3-Zero,
/// the level shifter and wiring losses.
pub const FIRMWARE_CURRENT_BUDGET_MA: u32 = 8_000;

/// Encoder counts generated per detent (one full quadrature cycle).
pub const ENCODER_COUNTS_PER_DETENT: i32 = 4;

/// Polling period of the main loop (encoder buttons are debounced over this).
pub const LOOP_PERIOD_MS: u32 = 1;

/// All GPIOs that the carrier board connects to the ESP32-S3-Zero, in
/// addition to the module's own reserved pins. Every one of these must be
/// unique for the schematic and PCB to make sense.
pub const USED_GPIOS: [u8; 15] = [
    HUE_ENCODER.a,
    HUE_ENCODER.b,
    HUE_ENCODER.sw,
    SATURATION_ENCODER.a,
    SATURATION_ENCODER.b,
    SATURATION_ENCODER.sw,
    WHITE_ENCODER.a,
    WHITE_ENCODER.b,
    WHITE_ENCODER.sw,
    BRIGHTNESS_ENCODER.a,
    BRIGHTNESS_ENCODER.b,
    BRIGHTNESS_ENCODER.sw,
    LED_DATA_GPIO,
    I2C_SDA_GPIO,
    I2C_SCL_GPIO,
];

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn board_gpios_are_unique() {
        for (i, a) in USED_GPIOS.iter().enumerate() {
            for b in &USED_GPIOS[i + 1..] {
                assert_ne!(a, b, "GPIO {} is assigned twice", a);
            }
        }
    }

    #[test]
    fn reserved_gpios_are_not_used() {
        let reserved = [
            0, // BOOT button
            ONBOARD_WS2812_GPIO,
            USB_DM_GPIO,
            USB_DP_GPIO,
            33, 34, 35, 36, 37, // octal PSRAM
        ];
        for gpio in USED_GPIOS {
            assert!(
                !reserved.contains(&gpio),
                "GPIO {} is reserved by the module",
                gpio
            );
        }
    }

    #[test]
    fn encoder_gpio_mapping_matches_design() {
        // Kept in sync with hardware/scripts/design.py (U1 pin map).
        assert_eq!(HUE_ENCODER, EncoderPins { a: 44, b: 11, sw: 10 });
        assert_eq!(SATURATION_ENCODER, EncoderPins { a: 9, b: 8, sw: 7 });
        assert_eq!(WHITE_ENCODER, EncoderPins { a: 6, b: 5, sw: 4 });
        assert_eq!(BRIGHTNESS_ENCODER, EncoderPins { a: 3, b: 2, sw: 1 });
        assert_eq!(LED_DATA_GPIO, 13);
        assert_eq!((I2C_SDA_GPIO, I2C_SCL_GPIO), (12, 43));
    }
}
