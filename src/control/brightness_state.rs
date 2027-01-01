//! Master brightness level with on/off toggle memory.

use super::{Brightness, Detents};

/// Master brightness for both RGB and white, remembering the last non-zero
/// level so the push switch can toggle between on and off.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct BrightnessState {
    level: Brightness,
    last_level: Brightness,
}

impl BrightnessState {
    pub const fn new(level: Brightness) -> Self {
        Self {
            level,
            last_level: level,
        }
    }

    pub const fn level(&self) -> Brightness {
        self.level
    }

    pub const fn is_on(&self) -> bool {
        self.level.is_on()
    }

    /// Brightness knob: change the current level.
    pub fn adjust(&mut self, detents: Detents) {
        self.level.adjust(detents);
    }

    /// Brightness push: toggle the whole fixture on/off, restoring the last
    /// non-zero level.
    pub fn toggle(&mut self) {
        if self.level.is_on() {
            self.last_level = self.level;
            self.level = Brightness::default();
        } else {
            self.level = self.last_level.max(Brightness::new(1));
        }
    }
}
