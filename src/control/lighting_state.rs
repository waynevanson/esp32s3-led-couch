//! Knob-driven lighting state and OKLCH rendering.

use super::{
    BrightnessState, DEFAULT_BRIGHTNESS, DEFAULT_HUE, DEFAULT_SATURATION, DEFAULT_VALUE, HueState,
    LIMITS, Limits, Rgbw, Saturation, Sniper, Value, limit_current, oklch_to_rgb,
    perceptual_brightness,
};

/// Everything the knobs control.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LightingState {
    /// 0..=359 degrees around the OKLCH hue wheel. Wraps infinitely.
    pub hue: HueState,
    /// OKLCH chroma. 0 = desaturated (warm white via the W emitter),
    /// 255 = most chromatic in-gamut colour for the hue.
    pub saturation: Saturation,
    /// OKLCH lightness scale. 0 is black, 255 is full colour output.
    pub value: Value,
    /// Master brightness for both RGB and white. 0 is "off".
    pub brightness: BrightnessState,
    /// Sniper-mode state for the hue knob.
    pub hue_sniper: Sniper,
    /// Sniper-mode state for the saturation knob.
    pub saturation_sniper: Sniper,
    /// Sniper-mode state for the value knob.
    pub value_sniper: Sniper,
    /// Sniper-mode state for the brightness knob.
    pub brightness_sniper: Sniper,
}

impl LightingState {
    pub const fn new() -> Self {
        Self {
            hue: HueState::new(DEFAULT_HUE),
            saturation: DEFAULT_SATURATION,
            value: DEFAULT_VALUE,
            brightness: BrightnessState::new(DEFAULT_BRIGHTNESS),
            hue_sniper: Sniper::new(),
            saturation_sniper: Sniper::new(),
            value_sniper: Sniper::new(),
            brightness_sniper: Sniper::new(),
        }
    }

    /// Restore all knob values and sniper modes to their initial defaults.
    /// Returns whether anything changed.
    #[must_use]
    pub fn reset(&mut self) -> bool {
        let previous = *self;
        *self = Self::new();
        *self != previous
    }

    /// Render the final RGBW channel values for the current state using the
    /// board's power budget.
    pub fn render(&self) -> Rgbw {
        self.render_with_limits(LIMITS)
    }

    /// Render with explicit power/current constraints.
    pub(crate) fn render_with_limits(&self, limits: Limits) -> Rgbw {
        if !self.brightness.level.is_on() || self.value.is_zero() {
            return Rgbw::default();
        }

        let rgb = oklch_to_rgb(self.hue.angle, self.saturation, self.value);
        let level = perceptual_brightness(self.brightness.level) as u32;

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
