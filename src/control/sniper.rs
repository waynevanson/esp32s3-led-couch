//! Per-knob sniper (fine-adjustment) mode and button press timing.

use super::Detents;

/// Per-knob sniper mode state and button double-press detection.
///
/// A single press arms sniper mode: subsequent detents adjust by the fine
/// step while they continue in the first direction turned. Sniper mode exits
/// when the knob reverses direction or after 3 seconds without encoder input.
/// A second press within 1 second is a double press and requests a reset.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct Sniper {
    active: bool,
    /// First movement direction while in sniper mode: -1, 0 (not moved), or 1.
    direction: i8,
    last_activity_ms: u32,
    last_press_ms: Option<u32>,
}

impl Sniper {
    /// Time without encoder input before sniper mode exits.
    pub const IDLE_TIMEOUT_MS: u32 = 3_000;
    /// Maximum gap between two presses to count as a double press.
    pub const DOUBLE_PRESS_MS: u32 = 1_000;

    pub const fn new() -> Self {
        Self {
            active: false,
            direction: 0,
            last_activity_ms: 0,
            last_press_ms: None,
        }
    }

    pub const fn is_active(&self) -> bool {
        self.active
    }

    fn expire(&mut self, now_ms: u32) -> bool {
        if self.active && now_ms.wrapping_sub(self.last_activity_ms) >= Self::IDLE_TIMEOUT_MS {
            self.active = false;
            self.direction = 0;
            true
        } else {
            false
        }
    }

    /// Expire sniper mode after [`Self::IDLE_TIMEOUT_MS`] without input.
    pub fn tick(&mut self, now_ms: u32) {
        self.expire(now_ms);
    }

    /// Handle a button press. Returns `true` when this completes a double
    /// press within [`Self::DOUBLE_PRESS_MS`]; the caller should reset the
    /// lighting state to its initial values. A single press arms sniper mode.
    #[must_use]
    pub fn press(&mut self, now_ms: u32) -> bool {
        let double = self
            .last_press_ms
            .is_some_and(|last| now_ms.wrapping_sub(last) <= Self::DOUBLE_PRESS_MS);
        if double {
            self.last_press_ms = None;
            self.active = false;
            self.direction = 0;
            true
        } else {
            self.last_press_ms = Some(now_ms);
            self.active = true;
            self.direction = 0;
            self.last_activity_ms = now_ms;
            false
        }
    }

    /// Process encoder detents. Returns `true` when the movement should be
    /// applied with the fine (sniper) step. Reversing direction exits sniper
    /// mode and returns `false` so that movement uses the normal step.
    #[must_use]
    pub fn step(&mut self, detents: Detents, now_ms: u32) -> bool {
        self.expire(now_ms);
        let count = detents.count();
        if count == 0 || !self.active {
            return false;
        }

        let direction = if count > 0 { 1 } else { -1 };
        if self.direction == 0 {
            self.direction = direction;
        } else if self.direction != direction {
            self.active = false;
            self.direction = 0;
            return false;
        }

        self.last_activity_ms = now_ms;
        true
    }
}
