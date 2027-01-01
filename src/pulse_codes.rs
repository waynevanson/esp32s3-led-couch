//! Owned RMT pulse buffer for one SK6812 frame.

use alloc::vec::Vec;
use esp_hal::rmt::PulseCode;
use esp32_s3_led_couch::{board, control::Rgbw, sk6812};

/// Owned RMT pulse buffer for one SK6812 frame.
pub(crate) struct PulseCodes(Vec<PulseCode>);

impl PulseCodes {
    /// Allocate a buffer of `len` pulses initialized to RMT end markers.
    pub(crate) fn new(len: usize) -> Self {
        let mut codes = Vec::with_capacity(len);
        codes.resize(len, PulseCode::end_marker());
        Self(codes)
    }

    /// Fill the RMT pulse buffer with one frame for the SK6812 strip.
    ///
    /// Both physical strip outputs are driven from the same data line, so this
    /// sends `board::LEDS_PER_STRIP` pixels once.
    pub(crate) fn encode_frame(
        &mut self,
        pixel: Rgbw,
        zero: PulseCode,
        one: PulseCode,
        reset: PulseCode,
    ) {
        let pulses = self.as_mut_slice();
        let bytes = sk6812::ordered_bytes(pixel);
        let mut index = 0;

        for _ in 0..board::LEDS_PER_STRIP {
            for byte in bytes {
                for bit in sk6812::bits_msb_first(byte) {
                    pulses[index] = if bit { one } else { zero };
                    index += 1;
                }
            }
        }

        pulses[index] = reset;
    }

    pub(crate) fn as_mut_slice(&mut self) -> &mut [PulseCode] {
        &mut self.0
    }
}
