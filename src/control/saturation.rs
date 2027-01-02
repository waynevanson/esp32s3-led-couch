//! OKLCH chroma level for the saturation knob.

use super::{Detents, step_u8};

/// OKLCH chroma knob level: `0` is white, `255` is the gamut cusp for the hue.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
pub struct Saturation(u8);

impl Saturation {
    /// Step per encoder detent.
    pub const STEP: i32 = 8;
    /// Step per encoder detent in sniper mode.
    pub const FINE_STEP: i32 = 1;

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
        self.adjust_with_step(detents, Self::STEP)
    }

    /// Adjust using the smallest (sniper) step.
    #[must_use]
    pub fn adjust_fine(&mut self, detents: Detents) -> bool {
        self.adjust_with_step(detents, Self::FINE_STEP)
    }

    fn adjust_with_step(&mut self, detents: Detents, step: i32) -> bool {
        let previous = self.0;
        self.0 = step_u8(self.0, detents, step);
        self.0 != previous
    }
}
