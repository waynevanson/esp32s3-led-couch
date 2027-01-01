#![cfg_attr(not(test), no_std)]
//! Pure, host-testable logic for the ESP32-S3 LED couch controller.
//!
//! The firmware binary (`src/bin/main.rs`) wires the hardware peripherals to
//! these modules. Everything here is deterministic integer math with no
//! hardware dependencies so it can be unit tested on the host with:
//!
//! ```text
//! cargo test -p led-couch-core --target x86_64-unknown-linux-gnu
//! ```

pub mod board;
pub mod control;
pub mod sk6812;
