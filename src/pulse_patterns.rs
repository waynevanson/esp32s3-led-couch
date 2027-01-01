//! RMT pulse patterns for the SK6812 bit symbols and reset latch.

use esp_hal::{gpio::Level, rmt::PulseCode};
use esp32_s3_led_couch::sk6812::TimingTicks;

/// RMT pulse codes for an SK6812 zero bit, one bit and frame reset.
#[derive(Clone, Copy)]
pub(crate) struct PulsePatterns {
    pub zero: PulseCode,
    pub one: PulseCode,
    pub reset: PulseCode,
}

impl PulsePatterns {
    pub(crate) const fn new(timing: TimingTicks) -> Self {
        Self {
            zero: PulseCode::new(Level::High, timing.t0h, Level::Low, timing.t0l),
            one: PulseCode::new(Level::High, timing.t1h, Level::Low, timing.t1l),
            // Long low reset interval. The second phase is one tick (not zero) so
            // this is not mistaken for an RMT end marker; the driver appends its
            // own end marker after the frame.
            reset: PulseCode::new(Level::Low, timing.reset, Level::Low, 1),
        }
    }
}
