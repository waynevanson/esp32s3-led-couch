//! OKLCH chroma level for the saturation knob.

use super::{Detents, step_u8};

/// OKLCH chroma knob level: `0` is white, `255` is the gamut cusp for the hue.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
pub struct Saturation(u8);

impl Saturation {
    /// Step per encoder detent.
    pub const STEP: i32 = 8;

    pub const fn new(level: u8) -> Self {
        Self(level)
    }

    pub const fn level(self) -> u8 {
        self.0
    }

    pub const fn is_zero(self) -> bool {
        self.0 == 0
    }

    #[must_use]
    pub fn adjust(&mut self, detents: Detents) -> bool {
        let previous = self.0;
        self.0 = step_u8(self.0, detents, Self::STEP);
        self.0 != previous
    }

    #[must_use]
    pub fn toggle(&mut self) -> bool {
        let previous = self.0;
        self.0 = if self.0 == 0 { u8::MAX } else { 0 };
        self.0 != previous
    }
}
