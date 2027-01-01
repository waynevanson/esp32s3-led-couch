//! Knob-driven lighting state and OKLCH rendering.

use super::{
    BRIGHTNESS_STEP, DEFAULT_BRIGHTNESS, DEFAULT_HUE, DEFAULT_SATURATION, DEFAULT_VALUE,
    HUE_PRESETS, HUE_RANGE, HUE_STEP_DEGREES, LIMITS, Limits, Rgbw, SATURATION_STEP, VALUE_STEP,
    limit_current, oklch_to_rgb, perceptual_brightness, step_u8,
};

/// Everything the knobs control.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LightingState {
    /// 0..=359 degrees around the OKLCH hue wheel. Wraps infinitely.
    pub hue: u16,
    /// OKLCH chroma. 0 = desaturated (warm white via the W emitter),
    /// 255 = most chromatic in-gamut colour for the hue.
    pub saturation: u8,
    /// OKLCH lightness scale. 0 is black, 255 is full colour output.
    pub value: u8,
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
            value: DEFAULT_VALUE,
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

    /// OKLCH lightness knob: scales the colour before the master brightness.
    pub fn adjust_value(&mut self, detents: i32) {
        self.value = step_u8(self.value, detents, VALUE_STEP);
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

    /// Saturation push: toggle between vivid color and desaturated white.
    pub fn press_saturation(&mut self) {
        self.saturation = if self.saturation == 0 { 255 } else { 0 };
    }

    /// Value push: toggle between full and zero colour value.
    pub fn press_value(&mut self) {
        self.value = if self.value == 0 { 255 } else { 0 };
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

    /// Render the final RGBW channel values for the current state using the
    /// board's power budget.
    pub fn render(&self) -> Rgbw {
        self.render_with_limits(LIMITS)
    }

    /// Render with explicit power/current constraints.
    pub(crate) fn render_with_limits(&self, limits: Limits) -> Rgbw {
        if self.brightness == 0 || self.value == 0 {
            return Rgbw::default();
        }

        let rgb = oklch_to_rgb(self.hue, self.saturation, self.value);
        let level = perceptual_brightness(self.brightness);

        // Move the achromatic part of the OKLCH colour to the dedicated
        // warm-white emitter and leave only chroma in the RGB channels. At
        // full saturation the white part is zero; at zero saturation the RGB
        // channels are zero and only W is driven.
        let white = rgb.red.min(rgb.green).min(rgb.blue) as u32;
        let scale = |channel: u32| -> u8 { ((channel * level + 127) / 255) as u8 };

        limit_current(
            Rgbw {
                r: scale(rgb.red as u32 - white),
                g: scale(rgb.green as u32 - white),
                b: scale(rgb.blue as u32 - white),
                w: scale(white),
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
