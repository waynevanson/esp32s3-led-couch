//! OKLCH hue angle for the hue knob.

use super::Detents;

/// An OKLCH hue angle in whole degrees, normalized to `0..360`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
pub struct Hue(u16);

impl Hue {
    /// Number of discrete hue positions (degrees).
    pub const RANGE: u16 = 360;
    /// Degrees per encoder detent: the SR1230 has 30 detents per revolution.
    pub const STEP_DEGREES: i32 = 12;
    /// Degrees per encoder detent in sniper mode.
    pub const FINE_STEP_DEGREES: i32 = 1;

    /// Create a hue from degrees, wrapping into `0..360`.
    pub const fn new(degrees: u16) -> Self {
        Self(degrees % Self::RANGE)
    }

    /// Degrees in `0..360`.
    pub const fn degrees(self) -> u16 {
        self.0
    }

    /// Rotate by `detents` encoder steps, wrapping around the hue wheel.
    /// Returns whether the angle changed.
    #[must_use]
    pub fn adjust(&mut self, detents: Detents) -> bool {
        self.adjust_with_step(detents, Self::STEP_DEGREES)
    }

    /// Rotate by `detents` encoder steps using the smallest (sniper) step.
    /// Returns whether the angle changed.
    #[must_use]
    pub fn adjust_fine(&mut self, detents: Detents) -> bool {
        self.adjust_with_step(detents, Self::FINE_STEP_DEGREES)
    }

    fn adjust_with_step(&mut self, detents: Detents, step_degrees: i32) -> bool {
        let previous = self.0;
        let delta = detents.count().saturating_mul(step_degrees);
        let degrees = (self.0 as i32).saturating_add(delta);
        self.0 = degrees.rem_euclid(Self::RANGE as i32) as u16;
        self.0 != previous
    }
}
