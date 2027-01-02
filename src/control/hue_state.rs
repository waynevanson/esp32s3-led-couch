//! Hue angle with push-cycle preset memory.

use super::{HUE_PRESETS, Hue};

/// Hue knob state: the current hue angle and the next preset to cycle to.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct HueState {
    pub angle: Hue,
    preset_index: usize,
}

impl HueState {
    pub const fn new(angle: Hue) -> Self {
        Self {
            angle,
            preset_index: 0,
        }
    }

    /// Hue push: cycle through the preset hues. Returns whether the hue angle
    /// changed.
    #[must_use]
    pub fn cycle(&mut self) -> bool {
        let previous = self.angle;
        self.angle = HUE_PRESETS[self.preset_index % HUE_PRESETS.len()];
        self.preset_index = (self.preset_index + 1) % HUE_PRESETS.len();
        self.angle != previous
    }
}
