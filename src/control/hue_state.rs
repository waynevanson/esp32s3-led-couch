//! Hue angle state for the hue knob.

use super::Hue;

/// Hue knob state: the current hue angle.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct HueState {
    pub angle: Hue,
}

impl HueState {
    pub const fn new(angle: Hue) -> Self {
        Self { angle }
    }
}
