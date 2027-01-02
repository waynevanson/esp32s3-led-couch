//! Master brightness state for the brightness knob.

use super::Brightness;

/// Master brightness for both RGB and white.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct BrightnessState {
    pub level: Brightness,
}

impl BrightnessState {
    pub const fn new(level: Brightness) -> Self {
        Self { level }
    }
}
