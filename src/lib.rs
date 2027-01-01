#![cfg_attr(not(test), no_std)]
//! Pure, host-testable logic for the ESP32-S3 LED couch controller.
//!
//! The firmware binary (`src/main.rs`) wires the hardware peripherals to
//! these modules. Everything here is deterministic colour and integer math
//! with no hardware dependencies so it can be unit tested on the host with:
//!
//! ```text
//! cargo test
//! ```

pub mod board;
pub mod control;
pub mod encoder_pins;
pub mod sk6812;
