//! Knob-driven lighting state and the color / white-mix / brightness pipeline.
//!
//! All maths is integer-only so the exact same code runs on the ESP32-S3 and
//! under host unit tests.

/// Number of discrete hue positions (degrees).
pub const HUE_RANGE: u16 = 360;
/// Hue change per encoder detent. An EC11 has 20 detents per revolution, so
/// one full turn is one full trip around the RGB color wheel.
pub const HUE_STEP_DEGREES: i32 = 18;
/// Saturation / white-mix / brightness changes per encoder detent.
pub const SATURATION_STEP: i32 = 8;
pub const WHITE_MIX_STEP: i32 = 8;
pub const BRIGHTNESS_STEP: i32 = 8;

/// Defaults after reset.
pub const DEFAULT_HUE: u16 = 30;
pub const DEFAULT_SATURATION: u8 = 255;
pub const DEFAULT_WHITE_MIX: u8 = 0;
pub const DEFAULT_BRIGHTNESS: u8 = 64;

/// Hue values cycled by pressing the hue knob.
pub const HUE_PRESETS: [u16; 7] = [0, 30, 60, 120, 180, 240, 280];

/// Estimated current per LED channel at full output, in milliamps.
/// These are conservative ballpark numbers for SK6812 RGBW pixels so the
/// firmware stays inside the power supply's rating. Measure your strip and
/// adjust if you want to use more of the supply.
pub const CHANNEL_CURRENT_MA: [u32; 4] = [12, 12, 18, 18]; // R, G, B, W

/// A single SK6812 RGBW pixel. `w` is the dedicated warm-white emitter.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct Rgbw {
    pub r: u8,
    pub g: u8,
    pub b: u8,
    pub w: u8,
}

impl Rgbw {
    pub const OFF: Self = Self {
        r: 0,
        g: 0,
        b: 0,
        w: 0,
    };

    pub const fn new(r: u8, g: u8, b: u8, w: u8) -> Self {
        Self {r, g, b, w}
    }

    /// Channels in RGBW order.
    pub const fn channels(self) -> [u8; 4] {
        [self.r, self.g, self.b, self.w]
    }
}

/// Power/current constraints handed to the renderer.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Limits {
    /// Total number of LEDs powered (both strips).
    pub led_count: u32,
    /// Maximum current the supply should deliver.
    pub max_current_ma: u32,
}

/// Everything the knobs control.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LightingState {
    /// 0..=359 degrees around the RGB wheel. Wraps infinitely.
    pub hue: u16,
    /// 0 = desaturated (RGB white), 255 = vivid color.
    pub saturation: u8,
    /// 0 = all color emitters, 255 = all dedicated warm-white emitter.
    pub white_mix: u8,
    /// Master brightness for both RGB and white. 0 is "off".
    pub brightness: u8,
    last_brightness: u8,
    preset_index: u8,
}

impl LightingState {
    pub const fn new() -> Self {
        Self {
            hue: DEFAULT_HUE,
            saturation: DEFAULT_SATURATION,
            white_mix: DEFAULT_WHITE_MIX,
            brightness: DEFAULT_BRIGHTNESS,
            last_brightness: DEFAULT_BRIGHTNESS,
            preset_index: 0,
        }
    }

    /// Hue knob: endless rotation, wraps around the spectrum.
    pub fn adjust_hue(&mut self, detents: i32) {
        let delta = detents.saturating_mul(HUE_STEP_DEGREES);
        let hue = (self.hue as i32).saturating_add(delta);
        self.hue = hue.rem_euclid(HUE_RANGE as i32) as u16;
    }

    /// Saturation knob.
    pub fn adjust_saturation(&mut self, detents: i32) {
        self.saturation = step_u8(self.saturation, detents, SATURATION_STEP);
    }

    /// Color <-> dedicated white mix knob.
    pub fn adjust_white_mix(&mut self, detents: i32) {
        self.white_mix = step_u8(self.white_mix, detents, WHITE_MIX_STEP);
    }

    /// Master brightness knob. Turning it up from zero also turns the lights on.
    pub fn adjust_brightness(&mut self, detents: i32) {
        self.brightness = step_u8(self.brightness, detents, BRIGHTNESS_STEP);
        if self.brightness > 0 {
            self.last_brightness = self.brightness;
        }
    }

    /// Hue push: cycle through a few useful colors.
    pub fn press_hue(&mut self) {
        self.hue = HUE_PRESETS[self.preset_index as usize % HUE_PRESETS.len()];
        self.preset_index = (self.preset_index + 1) % HUE_PRESETS.len() as u8;
    }

    /// Saturation push: toggle between vivid color and RGB white.
    pub fn press_saturation(&mut self) {
        self.saturation = if self.saturation == 0 { 255 } else { 0 };
    }

    /// White-mix push: toggle between all color and all warm white.
    pub fn press_white_mix(&mut self) {
        self.white_mix = if self.white_mix == 0 { 255 } else { 0 };
    }

    /// Brightness push: toggle the whole fixture on/off.
    pub fn press_brightness(&mut self) {
        if self.brightness > 0 {
            self.last_brightness = self.brightness;
            self.brightness = 0;
        } else {
            self.brightness = self.last_brightness.max(1);
        }
    }

    /// Render the final RGBW channel values for the current state.
    pub fn render(&self, limits: Limits) -> Rgbw {
        if self.brightness == 0 {
            return Rgbw::OFF;
        }

        let (hr, hg, hb) = hsv_to_rgb(self.hue, self.saturation);
        let level = perceptual_brightness(self.brightness);

        let color_weight = 255 - self.white_mix as u32;
        let white_weight = self.white_mix as u32;

        let r = (hr as u32 * color_weight * level + 127) / (255 * 255);
        let g = (hg as u32 * color_weight * level + 127) / (255 * 255);
        let b = (hb as u32 * color_weight * level + 127) / (255 * 255);
        let w = (white_weight * level + 127) / 255;

        limit_current(
            Rgbw {
                r: r as u8,
                g: g as u8,
                b: b as u8,
                w: w as u8,
            },
            limits,
        )
    }
}

impl Default for LightingState {
    fn default() -> Self {
        Self::new()
    }
}

fn step_u8(value: u8, detents: i32, step: i32) -> u8 {
    let next = (value as i32).saturating_add(detents.saturating_mul(step));
    next.clamp(0, 255) as u8
}

/// Convert HSV (full value) to RGB using integer arithmetic.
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

        s.white_mix = 0;
        s.adjust_white_mix(-1);
        assert_eq!(s.white_mix, 0);
        s.white_mix = 255;
        s.adjust_white_mix(1);
        assert_eq!(s.white_mix, 255);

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
    fn render_uses_only_color_when_mix_is_zero() {
        let mut s = state();
        s.hue = 120;
        s.saturation = 255;
        s.white_mix = 0;
        s.brightness = 255;
        let out = s.render(NO_LIMIT);
        assert_eq!(out, Rgbw::new(0, 255, 0, 0));
    }

    #[test]
    fn render_uses_only_white_when_mix_is_full() {
        let mut s = state();
        s.white_mix = 255;
        s.brightness = 255;
        let out = s.render(NO_LIMIT);
        assert_eq!(out, Rgbw::new(0, 0, 0, 255));
    }

    #[test]
    fn render_mixes_color_and_white() {
        let mut s = state();
        s.hue = 240; // blue
        s.saturation = 255;
        s.white_mix = 128;
        s.brightness = 255;
        let out = s.render(NO_LIMIT);
        assert!(out.b > 0);
        assert!(out.b < 255);
        assert!(out.w > 0);
        assert!(out.w < 255);
        assert_eq!(out.r, 0);
        assert_eq!(out.g, 0);
    }

    #[test]
    fn brightness_zero_is_off() {
        let mut s = state();
        s.brightness = 0;
        assert_eq!(s.render(NO_LIMIT), Rgbw::OFF);
    }

    #[test]
    fn brightness_applies_to_color_and_white() {
        let mut s = state();
        s.saturation = 0;
        s.white_mix = 0;
        s.brightness = 255;
        let full_color = s.render(NO_LIMIT);
        s.brightness = 64;
        let dim_color = s.render(NO_LIMIT);
        assert!(dim_color.r < full_color.r);
        assert!(dim_color.r > 0);

        s.white_mix = 255;
        s.brightness = 255;
        let full_white = s.render(NO_LIMIT);
        s.brightness = 64;
        let dim_white = s.render(NO_LIMIT);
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

        s.white_mix = 0;
        s.press_white_mix();
        assert_eq!(s.white_mix, 255);
        s.press_white_mix();
        assert_eq!(s.white_mix, 0);

        s.press_hue();
        assert_eq!(s.hue, HUE_PRESETS[0]);
        s.press_hue();
        assert_eq!(s.hue, HUE_PRESETS[1]);
    }

    #[test]
    fn current_limit_keeps_full_white_inside_the_psu_budget() {
        let mut s = state();
        s.saturation = 0; // RGB white
        s.white_mix = 0;
        s.brightness = 255;
        let limits = Limits {
            led_count: 600,
            max_current_ma: 8_000,
        };
        let unlimited = s.render(NO_LIMIT);
        assert!(estimated_current_ma(unlimited, 600) > 8_000);

        let limited = s.render(limits);
        assert!(estimated_current_ma(limited, 600) <= 8_000);
        assert!(limited.r > 0);
        assert!(limited.g > 0);
        assert!(limited.b > 0);
        assert_eq!(limited.w, 0);
    }

    #[test]
    fn current_limit_preserves_channel_ratios() {
        let mut s = state();
        s.hue = 0; // red
        s.saturation = 255;
        s.white_mix = 0;
        s.brightness = 255;
        let limits = Limits {
            led_count: 600,
            max_current_ma: 1_000,
        };
        let out = s.render(limits);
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
        assert_eq!(s.render(limits), Rgbw::OFF);
    }
}
