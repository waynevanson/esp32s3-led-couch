//! Power/current constraints handed to the renderer.

/// Power/current constraints handed to the renderer.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Limits {
    /// Total number of LEDs powered (both strips).
    pub led_count: u32,
    /// Maximum current the supply should deliver.
    pub max_current_ma: u32,
}
