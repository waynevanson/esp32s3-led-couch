//! Knob-driven lighting state and the HSV / brightness pipeline.
//!
//! Hue, saturation and value form the HSV colour; the achromatic component is
//! automatically moved to the dedicated warm-white emitter, and the separate
//! brightness knob scales both RGB and white with a perceptual curve.
//!
//! All maths is integer-only so the exact same code runs on the ESP32-S3 and
//! under host unit tests.

mod lighting_state;
mod limits;
mod rgbw;

pub use lighting_state::LightingState;
pub use limits::Limits;
pub use rgbw::Rgbw;

/// Number of discrete hue positions (degrees).
pub const HUE_RANGE: u16 = 360;
/// Hue change per encoder detent. An EC11 has 20 detents per revolution, so
/// one full turn is one full trip around the RGB color wheel.
pub const HUE_STEP_DEGREES: i32 = 18;
/// Saturation / value / brightness changes per encoder detent.
pub const SATURATION_STEP: i32 = 8;
pub const VALUE_STEP: i32 = 8;
pub const BRIGHTNESS_STEP: i32 = 8;

/// Defaults after reset.
pub const DEFAULT_HUE: u16 = 30;
pub const DEFAULT_SATURATION: u8 = 255;
pub const DEFAULT_VALUE: u8 = 255;
pub const DEFAULT_BRIGHTNESS: u8 = 64;

/// Hue values cycled by pressing the hue knob.
pub const HUE_PRESETS: [u16; 7] = [0, 30, 60, 120, 180, 240, 280];

/// Power/current constraints for the carrier board and both SK6812 strips.
pub const LIMITS: Limits = Limits {
    led_count: crate::board::TOTAL_LEDS,
    max_current_ma: crate::board::FIRMWARE_CURRENT_BUDGET_MA,
};

/// Estimated current per LED channel at full output, in milliamps.
/// These are conservative ballpark numbers for SK6812 RGBW pixels so the
/// firmware stays inside the power supply's rating. Measure your strip and
/// adjust if you want to use more of the supply.
pub const CHANNEL_CURRENT_MA: [u32; 4] = [12, 12, 18, 18]; // R, G, B, W

fn step_u8(value: u8, detents: i32, step: i32) -> u8 {
    let next = (value as i32).saturating_add(detents.saturating_mul(step));
    next.clamp(0, 255) as u8
}

/// Convert HSV (full value, V = 255) to RGB using integer arithmetic.
pub fn hsv_to_rgb(hue: u16, saturation: u8) -> (u8, u8, u8) {
    let hue = hue % HUE_RANGE;
    let c = saturation as u32; // chroma = V * S, with V = 255
    let sector = hue / 60;
    let f = (hue % 60) as u32;
    let x = c * if sector % 2 == 0 { f } else { 60 - f } / 60;

    let (r, g, b) = match sector {
        0 => (c, x, 0),
        1 => (x, c, 0),
        2 => (0, c, x),
        3 => (0, x, c),
        4 => (x, 0, c),
        _ => (c, 0, x),
    };

    // Add back the achromatic component (V - chroma = 255 - c).
    let m = 255 - c;
    ((r + m) as u8, (g + m) as u8, (b + m) as u8)
}

/// Perceptual brightness curve (gamma ~2.0) so dimming looks smooth.
pub fn perceptual_brightness(brightness: u8) -> u32 {
    if brightness == 0 {
        return 0;
    }
    let b = brightness as u32;
    ((b * b + 127) / 255).max(1)
}

/// Estimated current draw for a rendered pixel across `led_count` LEDs.
pub fn estimated_current_ma(pixel: Rgbw, led_count: u32) -> u32 {
    let per_led_scaled = pixel.r as u32 * CHANNEL_CURRENT_MA[0]
        + pixel.g as u32 * CHANNEL_CURRENT_MA[1]
        + pixel.b as u32 * CHANNEL_CURRENT_MA[2]
        + pixel.w as u32 * CHANNEL_CURRENT_MA[3];
    ((per_led_scaled as u64 * led_count as u64 + 127) / 255) as u32
}

/// Scale all channels down proportionally if the pixel would exceed the budget.
fn limit_current(pixel: Rgbw, limits: Limits) -> Rgbw {
    if limits.max_current_ma == 0 || limits.led_count == 0 {
        return Rgbw::OFF;
    }

    let per_led_scaled = pixel.r as u64 * CHANNEL_CURRENT_MA[0] as u64
        + pixel.g as u64 * CHANNEL_CURRENT_MA[1] as u64
        + pixel.b as u64 * CHANNEL_CURRENT_MA[2] as u64
        + pixel.w as u64 * CHANNEL_CURRENT_MA[3] as u64;
    let total_scaled = per_led_scaled * limits.led_count as u64;
    let budget_scaled = limits.max_current_ma as u64 * 255;

    if total_scaled == 0 || total_scaled <= budget_scaled {
        return pixel;
    }

    let scale = |value: u8| -> u8 { ((value as u64 * budget_scaled) / total_scaled) as u8 };
    Rgbw {
        r: scale(pixel.r),
        g: scale(pixel.g),
        b: scale(pixel.b),
        w: scale(pixel.w),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const NO_LIMIT: Limits = Limits {
        led_count: 1,
        max_current_ma: 1_000_000,
    };

    fn state() -> LightingState {
        LightingState::new()
    }

    #[test]
    fn hue_knob_is_endless_and_wraps() {
        let mut s = state();
        s.hue = 350;
        s.adjust_hue(1); // +18 deg -> 368 -> 8
        assert_eq!(s.hue, 8);

        s.hue = 0;
        s.adjust_hue(-1); // -18 -> 342
        assert_eq!(s.hue, 342);

        s.hue = 10;
        s.adjust_hue(-1);
        s.adjust_hue(1);
        assert_eq!(s.hue, 10);
    }

    #[test]
    fn hue_one_revolution_is_one_spectrum() {
        // EC11: 20 detents per revolution.
        let mut s = state();
        s.hue = 0;
        for _ in 0..20 {
            s.adjust_hue(1);
        }
        assert_eq!(s.hue, 0);
    }

    #[test]
    fn other_knobs_clamp() {
        let mut s = state();
        s.saturation = 250;
        s.adjust_saturation(10);
        assert_eq!(s.saturation, 255);
        s.saturation = 5;
        s.adjust_saturation(-10);
        assert_eq!(s.saturation, 0);

        s.value = 0;
        s.adjust_value(-1);
        assert_eq!(s.value, 0);
        s.value = 255;
        s.adjust_value(1);
        assert_eq!(s.value, 255);

        s.brightness = 0;
        s.adjust_brightness(-1);
        assert_eq!(s.brightness, 0);
        s.brightness = 255;
        s.adjust_brightness(1);
        assert_eq!(s.brightness, 255);
    }

    #[test]
    fn hsv_primaries() {
        assert_eq!(hsv_to_rgb(0, 255), (255, 0, 0));
        assert_eq!(hsv_to_rgb(60, 255), (255, 255, 0));
        assert_eq!(hsv_to_rgb(120, 255), (0, 255, 0));
        assert_eq!(hsv_to_rgb(180, 255), (0, 255, 255));
        assert_eq!(hsv_to_rgb(240, 255), (0, 0, 255));
        assert_eq!(hsv_to_rgb(300, 255), (255, 0, 255));
        assert_eq!(hsv_to_rgb(359, 255), (255, 0, 4));
    }

    #[test]
    fn zero_saturation_is_rgb_white() {
        assert_eq!(hsv_to_rgb(123, 0), (255, 255, 255));
    }

    #[test]
    fn half_saturation_is_pastel() {
        assert_eq!(hsv_to_rgb(0, 128), (255, 127, 127));
    }

    #[test]
    fn render_uses_only_color_when_saturated() {
        let mut s = state();
        s.hue = 120;
        s.saturation = 255;
        s.value = 255;
        s.brightness = 255;
        let out = s.render_with_limits(NO_LIMIT);
        assert_eq!(out, Rgbw::new(0, 255, 0, 0));
    }

    #[test]
    fn render_uses_white_emitter_when_desaturated() {
        let mut s = state();
        s.saturation = 0;
        s.value = 255;
        s.brightness = 255;
        let out = s.render_with_limits(NO_LIMIT);
        assert_eq!(out, Rgbw::new(0, 0, 0, 255));
    }

    #[test]
    fn render_extracts_white_for_pastel_colors() {
        let mut s = state();
        s.hue = 240; // blue
        s.saturation = 128;
        s.value = 255;
        s.brightness = 255;
        let out = s.render_with_limits(NO_LIMIT);
        assert_eq!(out, Rgbw::new(0, 0, 128, 127));
    }

    #[test]
    fn value_scales_color_and_white() {
        let mut s = state();
        s.hue = 120;
        s.saturation = 255;
        s.value = 255;
        s.brightness = 255;
        let full = s.render_with_limits(NO_LIMIT);
        s.value = 128;
        let dim = s.render_with_limits(NO_LIMIT);
        assert_eq!(full, Rgbw::new(0, 255, 0, 0));
        assert_eq!(dim, Rgbw::new(0, 128, 0, 0));

        s.saturation = 0;
        s.value = 255;
        let full = s.render_with_limits(NO_LIMIT);
        s.value = 128;
        let dim = s.render_with_limits(NO_LIMIT);
        assert_eq!(full, Rgbw::new(0, 0, 0, 255));
        assert_eq!(dim, Rgbw::new(0, 0, 0, 128));
    }

    #[test]
    fn brightness_zero_is_off() {
        let mut s = state();
        s.brightness = 0;
        assert_eq!(s.render_with_limits(NO_LIMIT), Rgbw::OFF);

        s.brightness = 255;
        s.value = 0;
        assert_eq!(s.render_with_limits(NO_LIMIT), Rgbw::OFF);
    }

    #[test]
    fn brightness_applies_to_color_and_white() {
        let mut s = state();
        s.hue = 120;
        s.saturation = 255;
        s.value = 255;
        s.brightness = 255;
        let full_color = s.render_with_limits(NO_LIMIT);
        s.brightness = 64;
        let dim_color = s.render_with_limits(NO_LIMIT);
        assert!(dim_color.g < full_color.g);
        assert!(dim_color.g > 0);

        s.saturation = 0;
        s.brightness = 255;
        let full_white = s.render_with_limits(NO_LIMIT);
        s.brightness = 64;
        let dim_white = s.render_with_limits(NO_LIMIT);
        assert!(dim_white.w < full_white.w);
        assert!(dim_white.w > 0);
    }

    #[test]
    fn brightness_push_toggles_and_restores() {
        let mut s = state();
        s.brightness = 0;
        s.press_brightness();
        assert!(s.brightness > 0);
        let restored = s.brightness;
        s.press_brightness();
        assert_eq!(s.brightness, 0);
        s.press_brightness();
        assert_eq!(s.brightness, restored);
    }

    #[test]
    fn buttons_toggle_and_cycle() {
        let mut s = state();
        s.saturation = 255;
        s.press_saturation();
        assert_eq!(s.saturation, 0);
        s.press_saturation();
        assert_eq!(s.saturation, 255);

        s.value = 0;
        s.press_value();
        assert_eq!(s.value, 255);
        s.press_value();
        assert_eq!(s.value, 0);

        s.press_hue();
        assert_eq!(s.hue, HUE_PRESETS[0]);
        s.press_hue();
        assert_eq!(s.hue, HUE_PRESETS[1]);
    }

    #[test]
    fn current_limit_keeps_full_white_inside_the_psu_budget() {
        let mut s = state();
        s.saturation = 0; // warm white via the W emitter
        s.value = 255;
        s.brightness = 255;
        let limits = Limits {
            led_count: 600,
            max_current_ma: 8_000,
        };
        let unlimited = s.render_with_limits(NO_LIMIT);
        assert!(estimated_current_ma(unlimited, 600) > 8_000);

        let limited = s.render_with_limits(limits);
        assert!(estimated_current_ma(limited, 600) <= 8_000);
        assert!(limited.w > 0);
        assert_eq!(limited.r, 0);
        assert_eq!(limited.g, 0);
        assert_eq!(limited.b, 0);
    }

    #[test]
    fn current_limit_preserves_channel_ratios() {
        let mut s = state();
        s.hue = 0; // red
        s.saturation = 255;
        s.value = 255;
        s.brightness = 255;
        let limits = Limits {
            led_count: 600,
            max_current_ma: 1_000,
        };
        let out = s.render_with_limits(limits);
        assert!(out.r > 0);
        assert_eq!(out.g, 0);
        assert_eq!(out.b, 0);
        assert_eq!(out.w, 0);
        assert!(estimated_current_ma(out, 600) <= 1_000);
    }

    #[test]
    fn zero_budget_is_off() {
        let s = state();
        let limits = Limits {
            led_count: 600,
            max_current_ma: 0,
        };
        assert_eq!(s.render_with_limits(limits), Rgbw::OFF);
    }

    #[test]
    fn render_uses_board_limits() {
        let mut s = state();
        s.saturation = 0;
        s.value = 255;
        s.brightness = 255;
        let out = s.render();
        assert!(estimated_current_ma(out, crate::board::TOTAL_LEDS) <= LIMITS.max_current_ma);
        assert!(out.w > 0);
    }
}
