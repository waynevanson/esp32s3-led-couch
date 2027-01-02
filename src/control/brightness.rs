//! Master brightness level for both RGB and white.

use super::{Detents, step_u8};

/// Master brightness knob level: `0` is off, `255` is full.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
pub struct Brightness(u8);

impl Brightness {
    /// Step per encoder detent.
    pub const STEP: i32 = 8;

    pub const fn new(level: u8) -> Self {
        Self(level)
    }

    pub const fn level(self) -> u8 {
        self.0
    }

    pub const fn is_on(self) -> bool {
        self.0 > 0
    }

    #[must_use]
    pub fn adjust(&mut self, detents: Detents) -> bool {
        let previous = self.0;
        self.0 = step_u8(self.0, detents, Self::STEP);
        self.0 != previous
    }
}
