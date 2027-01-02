//! Whole detents counted from a rotary encoder.

/// A signed number of whole encoder detents.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
pub struct Detents(i32);

impl Detents {
    pub const fn new(count: i32) -> Self {
        Self(count)
    }

    pub const fn count(self) -> i32 {
        self.0
    }

    pub const fn is_zero(self) -> bool {
        self.0 == 0
    }
}
