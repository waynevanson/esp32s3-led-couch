//! Owned RMT pulse buffer for one SK6812 frame.

use esp_hal::{
    Blocking,
    rmt::{PulseCode, TxChannel},
};
use esp_println::println;
use esp32_s3_led_couch::{board, control::Rgbw, sk6812};

/// Number of RMT pulses in one SK6812 frame: one pattern per LED plus the
/// reset pulse.
const FRAME_LEN: usize = sk6812::pulse_buffer_len(board::LEDS_PER_STRIP);

/// Owned RMT pulse buffer for one SK6812 frame.
pub(crate) struct PulseCodes([PulseCode; FRAME_LEN]);

impl PulseCodes {
    /// Create a frame buffer initialized to RMT end markers.
    pub(crate) const fn new() -> Self {
        Self([PulseCode::end_marker(); FRAME_LEN])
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
        let bytes = sk6812::ordered_bytes(pixel);
        let mut led = [zero; sk6812::PULSES_PER_LED];
        let mut index = 0;
        for byte in bytes {
            for bit in sk6812::bits_msb_first(byte) {
                led[index] = if bit { one } else { zero };
                index += 1;
            }
        }

        let pulses = self.as_mut_slice();
        let frame_end = pulses.len() - 1;
        debug_assert!(frame_end.is_multiple_of(sk6812::PULSES_PER_LED));
        let (chunks, _) = pulses[..frame_end].as_chunks_mut::<{ sk6812::PULSES_PER_LED }>();
        for chunk in chunks {
            *chunk = led;
        }
        pulses[frame_end] = reset;
    }

    pub(crate) fn send_frame(
        &mut self,
        tx: &mut TxChannel<'_, Blocking>,
        pixel: Rgbw,
        zero: PulseCode,
        one: PulseCode,
        reset: PulseCode,
    ) {
        self.encode_frame(pixel, zero, one, reset);
        if let Err(error) = tx.transmit(self.as_mut_slice()) {
            println!("RMT transmit error: {:?}", error);
        }
    }

    pub(crate) fn as_mut_slice(&mut self) -> &mut [PulseCode] {
        &mut self.0
    }
}
