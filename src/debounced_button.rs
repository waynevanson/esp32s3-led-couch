//! Debounced push switch for an encoder button.

use esp_hal::gpio::{Input, InputConfig, InputPin, Pull};

use crate::input_binding::PhysicalInput;

/// How many 1 ms loop samples a button must stay in a new state before it is
/// accepted (~20 ms debounce).
const DEBOUNCE_SAMPLES: u8 = 20;

/// A push switch on an encoder, sampled once per loop iteration.
pub(crate) struct DebouncedButton<'d> {
    pin: Input<'d>,
    stable_pressed: bool,
    counter: u8,
}

impl<'d> DebouncedButton<'d> {
    pub(crate) fn new(pin: impl InputPin + 'd) -> Self {
        let pin = Input::new(pin, InputConfig::default().with_pull(Pull::Up));
        Self {
            pin,
            stable_pressed: false,
            counter: 0,
        }
    }

    /// Returns `true` once when a fresh press is debounced.
    pub(crate) fn pressed(&mut self) -> bool {
        let raw_pressed = self.pin.is_low();
        if raw_pressed == self.stable_pressed {
            self.counter = 0;
            return false;
        }

        self.counter = self.counter.saturating_add(1);
        if self.counter < DEBOUNCE_SAMPLES {
            return false;
        }

        self.stable_pressed = raw_pressed;
        self.counter = 0;
        raw_pressed
    }
}

impl<'d> PhysicalInput for DebouncedButton<'d> {
    type Change = ();

    fn take_change(&mut self) -> Option<()> {
        if self.pressed() { Some(()) } else { None }
    }
}
