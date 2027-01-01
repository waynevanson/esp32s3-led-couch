//! RMT pulse lengths for the SK6812 protocol.

use super::{RESET_US, T0H_NS, T0L_NS, T1H_NS, T1L_NS};

/// RMT pulse lengths expressed in channel ticks.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TimingTicks {
    pub t0h: u16,
    pub t0l: u16,
    pub t1h: u16,
    pub t1l: u16,
    pub reset: u16,
}

impl TimingTicks {
    /// Compute pulse lengths for a given RMT tick rate (Hz).
    ///
    /// Returns `None` if the tick rate is too coarse to represent the protocol
    /// or so fine that a pulse no longer fits in a `PulseCode` (15 bits).
    pub fn from_tick_rate(tick_hz: u32) -> Option<Self> {
        if tick_hz == 0 {
            return None;
        }

        let to_ticks = |ns: u32| -> u32 {
            ((ns as u64 * tick_hz as u64 + 500_000_000) / 1_000_000_000) as u32
        };

        let t0h = to_ticks(T0H_NS);
        let t0l = to_ticks(T0L_NS);
        let t1h = to_ticks(T1H_NS);
        let t1l = to_ticks(T1L_NS);
        let reset = to_ticks(RESET_US * 1000);

        let fits = |v: u32| (1..=0x7FFF).contains(&v);
        if !(fits(t0h) && fits(t0l) && fits(t1h) && fits(t1l) && fits(reset)) {
            return None;
        }

        Some(Self {
            t0h: t0h as u16,
            t0l: t0l as u16,
            t1h: t1h as u16,
            t1l: t1l as u16,
            reset: reset as u16,
        })
    }
}
