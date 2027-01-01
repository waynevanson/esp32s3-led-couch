//! A single SK6812 RGBW pixel.

/// A single SK6812 RGBW pixel. `w` is the dedicated warm-white emitter.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct Rgbw {
    pub r: u8,
    pub g: u8,
    pub b: u8,
    pub w: u8,
}

impl Rgbw {
    pub const OFF: Self = Self {
        r: 0,
        g: 0,
        b: 0,
        w: 0,
    };
}
