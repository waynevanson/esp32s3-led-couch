//! OKLCH lightness level for the value knob.

use super::{Detents, step_u8};

/// OKLCH lightness knob level: `0` is black, `255` is full colour output.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
pub struct Value(u8);

impl Value {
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

    pub fn adjust(&mut self, detents: Detents) {
        self.0 = step_u8(self.0, detents, Self::STEP);
    }

    pub fn toggle(&mut self) {
        self.0 = if self.0 == 0 { u8::MAX } else { 0 };
    }
}
