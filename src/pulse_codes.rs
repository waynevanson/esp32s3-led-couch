//! Owned RMT pulse buffer for one SK6812 frame.

use alloc::vec::Vec;
use esp_hal::rmt::PulseCode;

/// Owned RMT pulse buffer for one SK6812 frame.
pub(crate) struct PulseCodes(Vec<PulseCode>);

impl PulseCodes {
    /// Allocate a buffer of `len` pulses initialized to RMT end markers.
    pub(crate) fn new(len: usize) -> Self {
        let mut codes = Vec::with_capacity(len);
        codes.resize(len, PulseCode::end_marker());
        Self(codes)
    }

    pub(crate) fn as_mut_slice(&mut self) -> &mut [PulseCode] {
        &mut self.0
    }
}
