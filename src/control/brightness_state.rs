//! Master brightness level with on/off toggle memory.

use super::Brightness;

/// Master brightness for both RGB and white, remembering the last non-zero
/// level so the push switch can toggle between on and off.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct BrightnessState {
    pub level: Brightness,
    last_level: Brightness,
}

impl BrightnessState {
    pub const fn new(level: Brightness) -> Self {
        Self {
            level,
            last_level: level,
        }
    }

    /// Brightness push: toggle the whole fixture on/off, restoring the last
    /// non-zero level. Returns whether the level changed.
    #[must_use]
    pub fn toggle(&mut self) -> bool {
        let previous = self.level;
        if self.level.is_on() {
            self.last_level = self.level;
            self.level = Brightness::default();
        } else {
            self.level = self.last_level.max(Brightness::new(1));
        }
        self.level != previous
    }
}
