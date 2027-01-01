#![no_std]
#![no_main]
#![deny(
    clippy::mem_forget,
    reason = "mem::forget is generally not safe to do with esp_hal types, especially those \
    holding buffers for the duration of a data transfer."
)]

extern crate alloc;

mod debounced_button;
mod rotary_encoder;

use alloc::vec::Vec;
use debounced_button::DebouncedButton;
use esp_hal::{
    Blocking,
    clock::CpuClock,
    delay::Delay,
    gpio::Level,
    main,
    pcnt::Unit,
    rmt::{PulseCode, Rmt, RmtConfig, TxChannel, TxConfig},
};
use esp_println::println;
use esp32_s3_led_couch::{
    board,
    control::{LightingState, Limits, Rgbw},
    sk6812::{self, TimingTicks},
};
use rotary_encoder::setup_encoder;

// Panic handler + backtrace output over the USB Serial/JTAG (or UART).
use esp_backtrace as _;

// This creates the app descriptor required by the ESP-IDF bootloader.
esp_bootloader_esp_idf::esp_app_desc!();

/// Fill the RMT pulse buffer with one frame for the SK6812 strip.
///
/// Both physical strip outputs are driven from the same data line, so this
/// sends `board::LEDS_PER_STRIP` pixels once.
fn encode_frame(
    pulses: &mut [PulseCode],
    pixel: Rgbw,
    zero: PulseCode,
    one: PulseCode,
    reset: PulseCode,
) {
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

fn send_frame(
    tx: &mut TxChannel<'_, Blocking>,
    pulses: &mut [PulseCode],
    pixel: Rgbw,
    zero: PulseCode,
    one: PulseCode,
    reset: PulseCode,
) {
    encode_frame(pulses, pixel, zero, one, reset);
    if let Err(error) = tx.transmit(pulses) {
        println!("RMT transmit error: {:?}", error);
    }
}

#[main]
fn main() -> ! {
    let config = esp_hal::Config::default().with_cpu_clock(CpuClock::max());
    let peripherals = esp_hal::init(config);

    // 64 KiB heap for the RMT pulse frame buffer (300 LEDs = 38.4 KiB).
    esp_alloc::heap_allocator!(size: 64 * 1024);

    println!("ESP32-S3 LED couch controller");
    println!(
        "LEDs: {} per strip x {} outputs, current budget {} mA",
        board::LEDS_PER_STRIP,
        board::STRIP_OUTPUTS,
        board::FIRMWARE_CURRENT_BUDGET_MA
    );

    // --- LED data output (RMT) -----------------------------------------
    // GPIO mapping is defined in board.rs and must match hardware/scripts/design.py.
    let rmt = Rmt::new(peripherals.RMT, RmtConfig::default()).expect("RMT init");
    let mut tx = rmt
        .tx_channel(peripherals.RMT_CH0, TxConfig::default())
        .expect("RMT TX channel")
        .with_pin(peripherals.GPIO13); // board::LED_DATA_GPIO

    let tick_hz = tx.tick_rate().as_hz();
    println!("RMT tick rate: {} Hz", tick_hz);
    let timing = TimingTicks::from_tick_rate(tick_hz).expect("RMT tick rate cannot encode SK6812");
    let zero = PulseCode::new(Level::High, timing.t0h, Level::Low, timing.t0l);
    let one = PulseCode::new(Level::High, timing.t1h, Level::Low, timing.t1l);
    // Long low reset interval. The second phase is one tick (not zero) so this
    // is not mistaken for an RMT end marker; the driver appends its own end
    // marker after the frame.
    let reset = PulseCode::new(Level::Low, timing.reset, Level::Low, 1);

    let frame_len = sk6812::pulse_buffer_len(board::LEDS_PER_STRIP);
    let mut pulses: Vec<PulseCode> = Vec::with_capacity(frame_len);
    pulses.resize(frame_len, PulseCode::end_marker());

    // --- Knobs ----------------------------------------------------------
    // A/B/SW GPIOs mirror board::{HUE,SATURATION,VALUE,BRIGHTNESS}_ENCODER.
    let mut hue_encoder = setup_encoder(
        Unit::new(peripherals.PCNT0_UNIT0),
        peripherals.GPIO44, // HUE_A
        peripherals.GPIO11, // HUE_B
    );
    let mut saturation_encoder = setup_encoder(
        Unit::new(peripherals.PCNT0_UNIT1),
        peripherals.GPIO9, // SAT_A
        peripherals.GPIO8, // SAT_B
    );
    let mut value_encoder = setup_encoder(
        Unit::new(peripherals.PCNT0_UNIT2),
        peripherals.GPIO6, // VALUE_A
        peripherals.GPIO5, // VALUE_B
    );
    let mut brightness_encoder = setup_encoder(
        Unit::new(peripherals.PCNT0_UNIT3),
        peripherals.GPIO3, // BRIGHT_A
        peripherals.GPIO2, // BRIGHT_B
    );

    let mut hue_button = DebouncedButton::new(peripherals.GPIO10); // HUE_SW
    let mut saturation_button = DebouncedButton::new(peripherals.GPIO7); // SAT_SW
    let mut value_button = DebouncedButton::new(peripherals.GPIO4); // VALUE_SW
    let mut brightness_button = DebouncedButton::new(peripherals.GPIO1); // BRIGHT_SW

    let limits = Limits {
        led_count: board::TOTAL_LEDS,
        max_current_ma: board::FIRMWARE_CURRENT_BUDGET_MA,
    };
    let mut state = LightingState::new();
    let mut dirty = true;

    let delay = Delay::new();
    loop {
        let mut changed = false;

        let hue_steps = hue_encoder.take_detents();
        if hue_steps != 0 {
            state.adjust_hue(hue_steps);
            changed = true;
        }

        let saturation_steps = saturation_encoder.take_detents();
        if saturation_steps != 0 {
            state.adjust_saturation(saturation_steps);
            changed = true;
        }

        let value_steps = value_encoder.take_detents();
        if value_steps != 0 {
            state.adjust_value(value_steps);
            changed = true;
        }

        let brightness_steps = brightness_encoder.take_detents();
        if brightness_steps != 0 {
            state.adjust_brightness(brightness_steps);
            changed = true;
        }

        if hue_button.pressed() {
            state.press_hue();
            changed = true;
        }
        if saturation_button.pressed() {
            state.press_saturation();
            changed = true;
        }
        if value_button.pressed() {
            state.press_value();
            changed = true;
        }
        if brightness_button.pressed() {
            state.press_brightness();
            changed = true;
        }

        if changed || dirty {
            let pixel = state.render(limits);
            send_frame(&mut tx, &mut pulses, pixel, zero, one, reset);
            dirty = false;
        }

        delay.delay_millis(board::LOOP_PERIOD_MS);
    }
}
