//! Pin assignment for one rotary encoder.

/// A/B quadrature and push-switch GPIO numbers for one encoder.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct EncoderPins {
    pub a: u8,
    pub b: u8,
    pub sw: u8,
}
