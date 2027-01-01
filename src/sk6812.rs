//! SK6812 RGBW protocol helpers.
//!
//! The SK6812 is a 4-channel addressable LED (RGB + warm white). Data is sent
//! as 32 PWM-coded bits per LED (one byte per channel, MSB first). The strips
//! used here are wired in GRBW order: Green, Red, Blue, White.

use crate::control::Rgbw;

/// Bytes sent per LED.
pub const BYTES_PER_LED: usize = 4;
/// Bits per channel byte.
pub const BITS_PER_BYTE: usize = 8;
/// RMT symbols needed per LED.
pub const PULSES_PER_LED: usize = BYTES_PER_LED * BITS_PER_BYTE;

/// SK6812 bit timings in nanoseconds (period 1.2 us).
pub const T0H_NS: u32 = 320;
pub const T0L_NS: u32 = 880;
pub const T1H_NS: u32 = 640;
pub const T1L_NS: u32 = 560;
/// Low time required to latch a frame (spec minimum is 80 us; 300 us is safe).
pub const RESET_US: u32 = 300;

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

        let fits = |v: u32| v >= 1 && v <= 0x7FFF;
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

/// Number of RMT symbols needed for `led_count` LEDs plus the reset pulse.
pub const fn pulse_buffer_len(led_count: usize) -> usize {
    led_count * PULSES_PER_LED + 1
}

/// Bytes to transmit for one pixel, in the strip's channel order (GRBW).
pub const fn ordered_bytes(pixel: Rgbw) -> [u8; BYTES_PER_LED] {
    [pixel.g, pixel.r, pixel.b, pixel.w]
}

/// Iterate bits of a byte from MSB to LSB.
pub fn bits_msb_first(byte: u8) -> [bool; BITS_PER_BYTE] {
    let mut bits = [false; BITS_PER_BYTE];
    let mut i = 0;
    while i < BITS_PER_BYTE {
        bits[i] = (byte & (1 << (BITS_PER_BYTE - 1 - i))) != 0;
        i += 1;
    }
    bits
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn buffer_len_includes_reset_symbol() {
        assert_eq!(pulse_buffer_len(1), 33);
        assert_eq!(pulse_buffer_len(300), 9601);
    }

    #[test]
    fn grbw_byte_order() {
        let pixel = Rgbw::new(0x11, 0x22, 0x33, 0x44);
        assert_eq!(ordered_bytes(pixel), [0x22, 0x11, 0x33, 0x44]);
    }

    #[test]
    fn bits_are_sent_msb_first() {
        assert_eq!(
            bits_msb_first(0b1000_0001),
            [true, false, false, false, false, false, false, true]
        );
        assert_eq!(bits_msb_first(0x00), [false; 8]);
        assert_eq!(bits_msb_first(0xFF), [true; 8]);
    }

    #[test]
    fn timing_at_80mhz() {
        let t = TimingTicks::from_tick_rate(80_000_000).unwrap();
        assert_eq!(t.t0h, 26); // 320 ns
        assert_eq!(t.t0l, 70); // 880 ns
        assert_eq!(t.t1h, 51); // 640 ns
        assert_eq!(t.t1l, 45); // 560 ns
        assert_eq!(t.reset, 24_000); // 300 us
        assert_eq!(t.t0h + t.t0l, 96);
        assert_eq!(t.t1h + t.t1l, 96);
    }

    #[test]
    fn timing_rejects_unusable_rates() {
        assert!(TimingTicks::from_tick_rate(0).is_none());
        assert!(TimingTicks::from_tick_rate(1_000_000).is_none());
        // 1 GHz would make the 300 us reset exceed the 15-bit pulse length.
        assert!(TimingTicks::from_tick_rate(1_000_000_000).is_none());
    }
}
