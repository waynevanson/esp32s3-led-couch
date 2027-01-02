//! Hardware-counted SR1230 rotary encoder using one ESP32-S3 PCNT unit.

use esp_hal::{
    gpio::{Input, InputConfig, InputPin, Pull},
    pcnt::{
        Unit,
        channel::{CtrlMode, EdgeMode},
    },
};
use esp32_s3_led_couch::{board, control::Detents};

use crate::input_binding::PhysicalInput;

/// A hardware-counted SR1230 rotary encoder using one ESP32-S3 PCNT unit.
pub(crate) struct RotaryEncoder<'d> {
    unit: Unit<'d>,
    last_count: i16,
    remainder: i32,
}

impl<'d> RotaryEncoder<'d> {
    fn new(unit: Unit<'d>) -> Self {
        let last_count = unit.counter.get();
        Self {
            unit,
            last_count,
            remainder: 0,
        }
    }

    /// Consume the accumulated quadrature edges and return whole detents
    /// since the previous call.
    pub(crate) fn take_detents(&mut self) -> Detents {
        let now = self.unit.counter.get();
        let delta = now.wrapping_sub(self.last_count) as i32;
        self.last_count = now;

        let total = self.remainder + delta;
        let detents = total / board::ENCODER_COUNTS_PER_DETENT;
        self.remainder = total - detents * board::ENCODER_COUNTS_PER_DETENT;
        Detents::new(detents)
    }
}

impl<'d> PhysicalInput for RotaryEncoder<'d> {
    type Change = Detents;

    fn take_change(&mut self) -> Option<Detents> {
        let detents = self.take_detents();
        if detents.is_zero() {
            None
        } else {
            Some(detents)
        }
    }
}

/// Configure a PCNT unit to decode one quadrature encoder.
pub(crate) fn setup_encoder<'d>(
    unit: Unit<'d>,
    pin_a: impl InputPin + 'd,
    pin_b: impl InputPin + 'd,
) -> RotaryEncoder<'d> {
    let input_config = InputConfig::default().with_pull(Pull::Up);
    let input_a = Input::new(pin_a, input_config);
    let input_b = Input::new(pin_b, input_config);
    let signal_a = input_a.peripheral_input();
    let signal_b = input_b.peripheral_input();

    // Glitch filter: 800 ticks at 80 MHz = 10 us.
    let _ = unit.set_filter(Some(800));
    unit.clear();

    let ch0 = &unit.channel0;
    ch0.set_ctrl_signal(signal_a.clone());
    ch0.set_edge_signal(signal_b.clone());
    ch0.set_ctrl_mode(CtrlMode::Reverse, CtrlMode::Keep);
    ch0.set_input_mode(EdgeMode::Increment, EdgeMode::Decrement);

    let ch1 = &unit.channel1;
    ch1.set_ctrl_signal(signal_b);
    ch1.set_edge_signal(signal_a);
    ch1.set_ctrl_mode(CtrlMode::Reverse, CtrlMode::Keep);
    ch1.set_input_mode(EdgeMode::Decrement, EdgeMode::Increment);

    unit.resume();
    RotaryEncoder::new(unit)
}
