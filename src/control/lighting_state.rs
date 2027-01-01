//! Knob-driven lighting state and OKLCH rendering.

use super::{
    Brightness, DEFAULT_BRIGHTNESS, DEFAULT_HUE, DEFAULT_SATURATION, DEFAULT_VALUE, Detents,
    HUE_PRESETS, Hue, LIMITS, Limits, Rgbw, Saturation, Value, limit_current, oklch_to_rgb,
    perceptual_brightness,
};

/// Everything the knobs control.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LightingState {
    /// 0..=359 degrees around the OKLCH hue wheel. Wraps infinitely.
    pub hue: Hue,
    /// OKLCH chroma. 0 = desaturated (warm white via the W emitter),
    /// 255 = most chromatic in-gamut colour for the hue.
    pub saturation: Saturation,
    /// OKLCH lightness scale. 0 is black, 255 is full colour output.
    pub value: Value,
    /// Master brightness for both RGB and white. 0 is "off".
    pub brightness: Brightness,
    last_brightness: Brightness,
    preset_index: usize,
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
    pub fn adjust_hue(&mut self, detents: Detents) {
        self.hue.adjust(detents);
    }

    /// Saturation knob.
    pub fn adjust_saturation(&mut self, detents: Detents) {
        self.saturation.adjust(detents);
    }

    /// OKLCH lightness knob: scales the colour before the master brightness.
    pub fn adjust_value(&mut self, detents: Detents) {
        self.value.adjust(detents);
    }

    /// Master brightness knob. Turning it up from zero also turns the lights on.
    pub fn adjust_brightness(&mut self, detents: Detents) {
        self.brightness.adjust(detents);
        if self.brightness.is_on() {
            self.last_brightness = self.brightness;
        }
    }

    /// Hue push: cycle through a few useful colors.
    pub fn press_hue(&mut self) {
        self.hue = HUE_PRESETS[self.preset_index % HUE_PRESETS.len()];
        self.preset_index = (self.preset_index + 1) % HUE_PRESETS.len();
    }

    /// Saturation push: toggle between vivid color and desaturated white.
    pub fn press_saturation(&mut self) {
        self.saturation.toggle();
    }

    /// Value push: toggle between full and zero colour value.
    pub fn press_value(&mut self) {
        self.value.toggle();
    }

    /// Brightness push: toggle the whole fixture on/off.
    pub fn press_brightness(&mut self) {
        if self.brightness.is_on() {
            self.last_brightness = self.brightness;
            self.brightness = Brightness::default();
        } else {
            self.brightness = self.last_brightness.max(Brightness::new(1));
        }
    }

    /// Render the final RGBW channel values for the current state using the
    /// board's power budget.
    pub fn render(&self) -> Rgbw {
        self.render_with_limits(LIMITS)
    }

    /// Render with explicit power/current constraints.
    pub(crate) fn render_with_limits(&self, limits: Limits) -> Rgbw {
        if !self.brightness.is_on() || self.value.is_zero() {
            return Rgbw::default();
        }

        let rgb = oklch_to_rgb(self.hue, self.saturation, self.value);
        let level = perceptual_brightness(self.brightness) as u32;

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
