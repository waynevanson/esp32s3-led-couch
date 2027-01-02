//! Knob-driven lighting state and the OKLCH / brightness pipeline.
//!
//! Hue selects the OKLCH hue, chroma blends from white to the sRGB gamut
//! cusp, and lightness scales the result from black to full colour. The
//! achromatic component is automatically moved to the dedicated warm-white
//! emitter, and the separate brightness knob scales both RGB and white with a
//! perceptual curve.
//!
//! OKLCH to sRGB conversion uses the `palette` crate; the brightness and
//! current-limit maths is integer-only so the exact same code runs on the
//! ESP32-S3 and under host unit tests.

mod brightness;
mod brightness_state;
mod chroma;
mod detents;
mod hue;
mod hue_state;
mod lighting_state;
mod lightness;
mod limits;
mod rgbw;
mod sniper;

pub use brightness::Brightness;
pub use brightness_state::BrightnessState;
pub use chroma::Chroma;
pub use detents::Detents;
pub use hue::Hue;
pub use hue_state::HueState;
pub use lighting_state::LightingState;
pub use lightness::Lightness;
pub use limits::Limits;
pub use rgbw::Rgbw;
pub use sniper::Sniper;

use palette::{
    FromColor, GetHue, LinSrgb, Oklab, OklabHue, Oklch, Srgb, angle::UnsignedAngle,
    convert::FromColorUnclamped,
};

/// Defaults after reset.
pub const DEFAULT_HUE: Hue = Hue::new(30);
pub const DEFAULT_CHROMA: Chroma = Chroma::new(255);
pub const DEFAULT_LIGHTNESS: Lightness = Lightness::new(255);
pub const DEFAULT_BRIGHTNESS: Brightness = Brightness::new(64);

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

fn step_u8(level: u8, detents: Detents, step: i32) -> u8 {
    let next = (level as i32).saturating_add(detents.count().saturating_mul(step));
    next.clamp(0, 255) as u8
}

/// Linear-RGB corners of the six sRGB gamut edges that hold the most
/// chromatic colour for each OKLCH hue, in increasing hue order.
const GAMUT_EDGE_CORNERS: [(f32, f32, f32); 6] = [
    (1.0, 0.0, 0.0), // red
    (1.0, 1.0, 0.0), // yellow
    (0.0, 1.0, 0.0), // green
    (0.0, 1.0, 1.0), // cyan
    (0.0, 0.0, 1.0), // blue
    (1.0, 0.0, 1.0), // magenta
];

fn linear_to_oklab(red: f32, green: f32, blue: f32) -> Oklab<f32> {
    Oklab::from_color_unclamped(LinSrgb::new(red, green, blue))
}

fn corner_hue(corner: (f32, f32, f32)) -> f32 {
    linear_to_oklab(corner.0, corner.1, corner.2)
        .get_hue()
        .into_positive_degrees()
}

/// Most chromatic in-gamut OKLCH point `(lightness, chroma)` for `hue`.
///
/// The sRGB gamut slice at a fixed OKLCH hue has its cusp on the linear-RGB
/// cube edge between the two neighbouring primary/secondary colours. Binary
/// search that edge for the requested hue.
fn gamut_cusp(hue: f32) -> (f32, f32) {
    let hues = GAMUT_EDGE_CORNERS.map(corner_hue);
    let hue = hue.normalize_unsigned_angle();

    let edge = (0..GAMUT_EDGE_CORNERS.len())
        .find(|&i| {
            let start = hues[i];
            let span = (hues[(i + 1) % hues.len()] - start).normalize_unsigned_angle();
            (hue - start).normalize_unsigned_angle() <= span
        })
        .unwrap_or(GAMUT_EDGE_CORNERS.len() - 1);

    let (target_a, target_b) = OklabHue::from_degrees(hue).into_cartesian();
    let from = GAMUT_EDGE_CORNERS[edge];
    let to = GAMUT_EDGE_CORNERS[(edge + 1) % GAMUT_EDGE_CORNERS.len()];

    let mut lo = 0.0f32;
    let mut hi = 1.0f32;
    for _ in 0..12 {
        let mid = 0.5 * (lo + hi);
        let lab = linear_to_oklab(
            from.0 + (to.0 - from.0) * mid,
            from.1 + (to.1 - from.1) * mid,
            from.2 + (to.2 - from.2) * mid,
        );
        // Hue increases along each edge; a negative cross product means the
        // candidate is behind the requested hue.
        if target_a * lab.b - target_b * lab.a < 0.0 {
            lo = mid;
        } else {
            hi = mid;
        }
    }

    let t = 0.5 * (lo + hi);
    let lab = linear_to_oklab(
        from.0 + (to.0 - from.0) * t,
        from.1 + (to.1 - from.1) * t,
        from.2 + (to.2 - from.2) * t,
    );
    let cusp = Oklch::from_color_unclamped(lab);
    (cusp.l, cusp.chroma)
}

/// Largest chroma up to `upper` that stays inside the sRGB gamut at
/// `(lightness, hue)`.
fn max_gamut_chroma(lightness: f32, hue: f32, upper: f32) -> f32 {
    const EPSILON: f32 = 1e-5;
    let (a, b) = OklabHue::from_degrees(hue).into_cartesian();
    let in_gamut = |chroma: f32| {
        let lin: LinSrgb<f32> =
            LinSrgb::from_color_unclamped(Oklab::new(lightness, a * chroma, b * chroma));
        let in_range = |channel: f32| (-EPSILON..=1.0 + EPSILON).contains(&channel);
        in_range(lin.red) && in_range(lin.green) && in_range(lin.blue)
    };

    if in_gamut(upper) {
        return upper;
    }

    let mut lo = 0.0f32;
    let mut hi = upper;
    for _ in 0..12 {
        let mid = 0.5 * (lo + hi);
        if in_gamut(mid) {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    lo
}

/// Convert the hue, chroma and lightness knobs to an OKLCH colour.
///
/// Chroma blends from white (`0`) to the most chromatic in-gamut colour
/// for the hue (`255`), following the sRGB gamut boundary where the straight
/// white-cusp line would leave it. Lightness scales the result toward black
/// (`0`).
pub fn oklch_color(hue: Hue, chroma: Chroma, lightness: Lightness) -> Oklch<f32> {
    let hue = hue.degrees() as f32;
    let (cusp_l, cusp_c) = gamut_cusp(hue);
    let chroma_fraction = chroma.level() as f32 / 255.0;
    let lightness_fraction = lightness.level() as f32 / 255.0;
    let base_lightness = 1.0 + chroma_fraction * (cusp_l - 1.0);
    let base_chroma = cusp_c * chroma_fraction;
    let base_chroma = if base_chroma > 0.0 {
        max_gamut_chroma(base_lightness, hue, base_chroma)
    } else {
        0.0
    };
    Oklch::new(
        base_lightness * lightness_fraction,
        base_chroma * lightness_fraction,
        hue,
    )
}

/// Convert the hue, chroma and lightness knobs to sRGB through OKLCH.
pub fn oklch_to_rgb(hue: Hue, chroma: Chroma, lightness: Lightness) -> Srgb<u8> {
    let rgb: Srgb<f32> = Srgb::from_color(oklch_color(hue, chroma, lightness));
    rgb.into_format()
}

/// Perceptual brightness curve (gamma ~2.0) so dimming looks smooth.
pub fn perceptual_brightness(brightness: Brightness) -> u8 {
    if !brightness.is_on() {
        return 0;
    }
    let b = brightness.level() as u32;
    ((b * b + 127) / 255).max(1) as u8
}

/// Per-pixel current contribution scaled by 255, in milliamp/255 units.
const fn per_led_scaled(pixel: Rgbw) -> u64 {
    pixel.r as u64 * CHANNEL_CURRENT_MA[0] as u64
        + pixel.g as u64 * CHANNEL_CURRENT_MA[1] as u64
        + pixel.b as u64 * CHANNEL_CURRENT_MA[2] as u64
        + pixel.w as u64 * CHANNEL_CURRENT_MA[3] as u64
}

/// Estimated current draw for a rendered pixel across `led_count` LEDs.
pub fn estimated_current_ma(pixel: Rgbw, led_count: u32) -> u32 {
    ((per_led_scaled(pixel) * led_count as u64 + 127) / 255) as u32
}

/// Scale all channels down proportionally if the pixel would exceed the budget.
fn limit_current(pixel: Rgbw, limits: Limits) -> Rgbw {
    if limits.max_current_ma == 0 || limits.led_count == 0 {
        return Rgbw::default();
    }

    let total_scaled = per_led_scaled(pixel) * limits.led_count as u64;
    let budget_scaled = limits.max_current_ma as u64 * 255;

    if total_scaled == 0 || total_scaled <= budget_scaled {
        return pixel;
    }

    let scale = |channel: u8| -> u8 { ((channel as u64 * budget_scaled) / total_scaled) as u8 };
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

    fn hue(degrees: u16) -> Hue {
        Hue::new(degrees)
    }

    fn chroma(level: u8) -> Chroma {
        Chroma::new(level)
    }

    fn lightness(level: u8) -> Lightness {
        Lightness::new(level)
    }

    fn bright(level: u8) -> Brightness {
        Brightness::new(level)
    }

    fn brightness(level: u8) -> BrightnessState {
        BrightnessState::new(bright(level))
    }

    fn detents(count: i32) -> Detents {
        Detents::new(count)
    }

    fn state() -> LightingState {
        LightingState::new()
    }

    #[test]
    fn hue_knob_is_endless_and_wraps() {
        let mut s = state();
        s.hue.angle = hue(350);
        assert!(s.hue.angle.adjust(detents(1))); // +12 deg -> 362 -> 2
        assert_eq!(s.hue.angle.degrees(), 2);

        s.hue.angle = hue(0);
        assert!(s.hue.angle.adjust(detents(-1))); // -12 -> 348
        assert_eq!(s.hue.angle.degrees(), 348);

        s.hue.angle = hue(10);
        assert!(s.hue.angle.adjust(detents(-1)));
        assert!(s.hue.angle.adjust(detents(1)));
        assert_eq!(s.hue.angle.degrees(), 10);
        assert!(!s.hue.angle.adjust(detents(0)));
        assert!(!s.hue.angle.adjust(detents(30)));
    }

    #[test]
    fn hue_one_revolution_is_one_spectrum() {
        // SR1230: 30 detents per revolution.
        let mut s = state();
        s.hue.angle = hue(0);
        for _ in 0..30 {
            assert!(s.hue.angle.adjust(detents(1)));
        }
        assert_eq!(s.hue.angle.degrees(), 0);
    }

    #[test]
    fn other_knobs_clamp() {
        let mut s = state();
        s.chroma = chroma(250);
        assert!(s.chroma.adjust(detents(10)));
        assert_eq!(s.chroma.level(), 255);
        assert!(!s.chroma.adjust(detents(10)));
        s.chroma = chroma(5);
        assert!(s.chroma.adjust(detents(-10)));
        assert_eq!(s.chroma.level(), 0);
        assert!(!s.chroma.adjust(detents(-10)));

        s.lightness = lightness(0);
        assert!(!s.lightness.adjust(detents(-1)));
        assert_eq!(s.lightness.level(), 0);
        assert!(s.lightness.adjust(detents(1)));
        s.lightness = lightness(255);
        assert!(!s.lightness.adjust(detents(1)));
        assert_eq!(s.lightness.level(), 255);

        s.brightness = brightness(0);
        assert!(!s.brightness.level.adjust(detents(-1)));
        assert_eq!(s.brightness.level, bright(0));
        assert!(s.brightness.level.adjust(detents(1)));
        s.brightness = brightness(255);
        assert!(!s.brightness.level.adjust(detents(1)));
        assert_eq!(s.brightness.level, bright(255));
    }

    #[test]
    fn detents_report_zero() {
        assert!(Detents::new(0).is_zero());
        assert!(!Detents::new(1).is_zero());
        assert!(!Detents::new(-1).is_zero());
    }

    #[test]
    fn hue_wraps_in_constructor() {
        assert_eq!(hue(360).degrees(), 0);
        assert_eq!(hue(725).degrees(), 5);
    }

    #[test]
    fn oklch_full_colour_keeps_the_requested_hue() {
        for degrees in 0..Hue::RANGE {
            let cusp = oklch_color(hue(degrees), chroma(255), lightness(255));
            let raw: Srgb<f32> = Srgb::from_color_unclamped(cusp);
            let lab: Oklab<f32> = Oklab::from_color_unclamped(raw);
            let lch = Oklch::from_color_unclamped(lab);
            let error = (lch.hue.into_positive_degrees() - degrees as f32).abs();
            let error = error.min(360.0 - error);
            assert!(
                error < 0.1,
                "hue {degrees} became {:.2}",
                lch.hue.into_positive_degrees()
            );
        }
    }

    #[test]
    fn oklch_knobs_stay_in_srgb_gamut() {
        for degrees in 0..Hue::RANGE {
            for chroma_level in [0u8, 32, 64, 128, 192, 255] {
                for lightness_level in [32u8, 128, 255] {
                    let raw: Srgb<f32> = Srgb::from_color_unclamped(oklch_color(
                        hue(degrees),
                        chroma(chroma_level),
                        lightness(lightness_level),
                    ));
                    let min = raw.red.min(raw.green).min(raw.blue);
                    let max = raw.red.max(raw.green).max(raw.blue);
                    assert!(
                        min >= -1e-3 && max <= 1.0 + 1e-3,
                        "hue {degrees}, chroma {chroma_level}, lightness {lightness_level} left the sRGB gamut"
                    );
                }
            }
        }
    }

    #[test]
    fn full_chroma_hits_the_srgb_gamut_cusp() {
        for degrees in 0..Hue::RANGE {
            let rgb = oklch_to_rgb(hue(degrees), chroma(255), lightness(255));
            let max = rgb.red.max(rgb.green).max(rgb.blue);
            let min = rgb.red.min(rgb.green).min(rgb.blue);
            assert_eq!(max, 255, "hue {degrees} should reach the gamut boundary");
            assert!(min <= 8, "hue {degrees} should stay chromatic: {rgb:?}");
        }
    }

    #[test]
    fn zero_chroma_is_white() {
        for degrees in [0, 29, 123, 264, 359] {
            assert_eq!(
                oklch_to_rgb(hue(degrees), chroma(0), lightness(255)),
                Srgb::new(255, 255, 255)
            );
        }
    }

    #[test]
    fn zero_lightness_is_black() {
        assert_eq!(
            oklch_to_rgb(hue(123), chroma(255), lightness(0)),
            Srgb::new(0, 0, 0)
        );
    }

    #[test]
    fn half_chroma_is_pastel() {
        let full = oklch_to_rgb(hue(264), chroma(255), lightness(255)); // blue
        let pastel = oklch_to_rgb(hue(264), chroma(128), lightness(255));
        assert!(pastel.red >= full.red);
        assert!(pastel.green >= full.green);
        assert!(pastel.blue >= full.blue);
        let min = pastel.red.min(pastel.green).min(pastel.blue);
        assert!(min > 0, "pastel should have a white component");
        assert!(min < 255, "pastel should still have chroma");
    }

    #[test]
    fn render_uses_only_color_at_full_chroma() {
        let mut s = state();
        s.hue.angle = hue(142); // OKLCH green
        s.chroma = chroma(255);
        s.lightness = lightness(255);
        s.brightness = brightness(255);
        let out = s.render_with_limits(NO_LIMIT);
        assert_eq!(out.w, 0);
        assert_eq!(out.b, 0);
        assert_eq!(out.g, 255);
        assert!(out.r < 64);
    }

    #[test]
    fn render_uses_white_emitter_at_zero_chroma() {
        let mut s = state();
        s.chroma = chroma(0);
        s.lightness = lightness(255);
        s.brightness = brightness(255);
        let out = s.render_with_limits(NO_LIMIT);
        assert_eq!(
            out,
            Rgbw {
                r: 0,
                g: 0,
                b: 0,
                w: 255
            }
        );
    }

    #[test]
    fn render_extracts_white_for_pastel_colors() {
        let mut s = state();
        s.hue.angle = hue(264); // OKLCH blue
        s.chroma = chroma(128);
        s.lightness = lightness(255);
        s.brightness = brightness(255);
        let out = s.render_with_limits(NO_LIMIT);
        assert!(out.w > 0);
        assert!(out.b > out.r);
        assert!(out.b > out.g);
        assert_eq!(out.r.min(out.g).min(out.b), 0);
    }

    #[test]
    fn lightness_scales_color_and_white() {
        let mut s = state();
        s.hue.angle = hue(142); // OKLCH green
        s.chroma = chroma(255);
        s.lightness = lightness(255);
        s.brightness = brightness(255);
        let full = s.render_with_limits(NO_LIMIT);
        s.lightness = lightness(128);
        let dim = s.render_with_limits(NO_LIMIT);
        assert_eq!(full.g, 255);
        assert!(dim.g > 0);
        assert!(dim.g < full.g);

        s.chroma = chroma(0);
        s.lightness = lightness(255);
        let full = s.render_with_limits(NO_LIMIT);
        s.lightness = lightness(128);
        let dim = s.render_with_limits(NO_LIMIT);
        assert_eq!(
            full,
            Rgbw {
                r: 0,
                g: 0,
                b: 0,
                w: 255
            }
        );
        assert!(dim.w > 0);
        assert!(dim.w < full.w);
    }

    #[test]
    fn brightness_zero_is_off() {
        let mut s = state();
        s.brightness = brightness(0);
        assert_eq!(s.render_with_limits(NO_LIMIT), Rgbw::default());

        s.brightness = brightness(255);
        s.lightness = lightness(0);
        assert_eq!(s.render_with_limits(NO_LIMIT), Rgbw::default());
    }

    #[test]
    fn brightness_applies_to_color_and_white() {
        let mut s = state();
        s.hue.angle = hue(142);
        s.chroma = chroma(255);
        s.lightness = lightness(255);
        s.brightness = brightness(255);
        let full_color = s.render_with_limits(NO_LIMIT);
        s.brightness = brightness(64);
        let dim_color = s.render_with_limits(NO_LIMIT);
        assert!(dim_color.g < full_color.g);
        assert!(dim_color.g > 0);

        s.chroma = chroma(0);
        s.brightness = brightness(255);
        let full_white = s.render_with_limits(NO_LIMIT);
        s.brightness = brightness(64);
        let dim_white = s.render_with_limits(NO_LIMIT);
        assert!(dim_white.w < full_white.w);
        assert!(dim_white.w > 0);
    }

    #[test]
    fn sniper_fine_steps_are_the_smallest_increment() {
        let mut h = hue(10);
        assert!(h.adjust_fine(detents(1)));
        assert_eq!(h.degrees(), 11);
        assert!(h.adjust_fine(detents(-1)));
        assert_eq!(h.degrees(), 10);

        let mut s = chroma(0);
        assert!(s.adjust_fine(detents(1)));
        assert_eq!(s.level(), 1);
        let mut v = lightness(0);
        assert!(v.adjust_fine(detents(1)));
        assert_eq!(v.level(), 1);
        let mut b = bright(0);
        assert!(b.adjust_fine(detents(1)));
        assert_eq!(b.level(), 1);

        let mut max = chroma(255);
        assert!(!max.adjust_fine(detents(1)));
        assert_eq!(max.level(), 255);
    }

    #[test]
    fn sniper_mode_is_fine_in_one_direction_and_exits_on_reverse() {
        let mut sniper = Sniper::new();
        assert!(!sniper.press(0));
        assert!(sniper.is_active());

        assert!(sniper.step(detents(1), 100));
        assert!(sniper.step(detents(2), 200));
        assert!(sniper.is_active());

        assert!(!sniper.step(detents(-1), 300));
        assert!(!sniper.is_active());
        assert!(!sniper.step(detents(1), 400));
    }

    #[test]
    fn sniper_mode_exits_after_three_seconds_without_input() {
        let mut sniper = Sniper::new();
        assert!(!sniper.press(0));
        assert!(sniper.step(detents(1), 1_000));

        sniper.tick(3_999);
        assert!(sniper.is_active());
        assert!(sniper.step(detents(1), 3_999));

        sniper.tick(6_998);
        assert!(sniper.is_active());
        sniper.tick(6_999);
        assert!(!sniper.is_active());
        assert!(!sniper.step(detents(1), 6_999));
    }

    #[test]
    fn double_press_within_a_second_requests_reset() {
        let mut sniper = Sniper::new();
        assert!(!sniper.press(100));
        assert!(sniper.is_active());
        assert!(sniper.press(1_100));
        assert!(!sniper.is_active());
        assert!(!sniper.press(1_500));

        let mut sniper = Sniper::new();
        assert!(!sniper.press(0));
        assert!(!sniper.press(1_001));
        assert!(sniper.is_active());
    }

    #[test]
    fn reset_restores_initial_lightnesss_and_clears_sniper_modes() {
        let mut s = state();
        s.hue.angle = hue(200);
        s.chroma = chroma(12);
        s.lightness = lightness(34);
        s.brightness = brightness(0);
        assert!(!s.hue_sniper.press(0));
        assert!(s.hue_sniper.is_active());

        assert!(s.reset());
        assert_eq!(s, state());
        assert!(!s.reset());
    }

    #[test]
    fn current_limit_keeps_full_white_inside_the_psu_budget() {
        let mut s = state();
        s.chroma = chroma(0); // warm white via the W emitter
        s.lightness = lightness(255);
        s.brightness = brightness(255);
        let limits = LIMITS;
        let unlimited = s.render_with_limits(NO_LIMIT);
        assert!(estimated_current_ma(unlimited, limits.led_count) > limits.max_current_ma);

        let limited = s.render_with_limits(limits);
        assert!(estimated_current_ma(limited, limits.led_count) <= limits.max_current_ma);
        assert!(limited.w > 0);
        assert_eq!(limited.r, 0);
        assert_eq!(limited.g, 0);
        assert_eq!(limited.b, 0);
    }

    #[test]
    fn current_limit_preserves_channel_ratios() {
        let mut s = state();
        s.hue.angle = hue(60); // OKLCH orange
        s.chroma = chroma(255);
        s.lightness = lightness(255);
        s.brightness = brightness(255);
        let limits = Limits {
            led_count: LIMITS.led_count,
            max_current_ma: 1_000,
        };
        let unlimited = s.render_with_limits(NO_LIMIT);
        let out = s.render_with_limits(limits);
        assert!(unlimited.r > 0);
        assert!(unlimited.g > 0);
        assert!(out.r > 0);
        assert!(out.g > 0);
        assert_eq!(out.b, 0);
        assert_eq!(out.w, 0);
        let red_ratio = out.r as f32 / unlimited.r as f32;
        let green_ratio = out.g as f32 / unlimited.g as f32;
        assert!((red_ratio - green_ratio).abs() < 0.02);
        assert!(estimated_current_ma(out, limits.led_count) <= limits.max_current_ma);
    }

    #[test]
    fn zero_budget_is_off() {
        let s = state();
        let limits = Limits {
            led_count: LIMITS.led_count,
            max_current_ma: 0,
        };
        assert_eq!(s.render_with_limits(limits), Rgbw::default());
    }

    #[test]
    fn render_uses_board_limits() {
        let mut s = state();
        s.chroma = chroma(0);
        s.lightness = lightness(255);
        s.brightness = brightness(255);
        let out = s.render();
        assert!(estimated_current_ma(out, LIMITS.led_count) <= LIMITS.max_current_ma);
        assert!(out.w > 0);
    }
}
