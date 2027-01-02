#![no_std]
#![no_main]
#![deny(
    clippy::mem_forget,
    reason = "mem::forget is generally not safe to do with esp_hal types, especially those \
    holding buffers for the duration of a data transfer."
)]

mod debounced_button;
mod pulse_codes;
mod pulse_patterns;
mod rotary_encoder;

use debounced_button::DebouncedButton;
use esp_hal::{
    clock::CpuClock,
    delay::Delay,
    main,
    pcnt::Unit,
    rmt::{Rmt, RmtConfig, TxConfig},
};
use esp_println::println;
use esp32_s3_led_couch::{
    board,
    control::{LightingState, Rgbw},
    sk6812::TimingTicks,
};
use pulse_codes::PulseCodes;
use pulse_patterns::PulsePatterns;
use rotary_encoder::setup_encoder;
use static_cell::ConstStaticCell;

// Panic handler + backtrace output over the USB Serial/JTAG (or UART).
use esp_backtrace as _;

// This creates the app descriptor required by the ESP-IDF bootloader.
esp_bootloader_esp_idf::esp_app_desc!();

// Static RMT frame buffer (300 LEDs = 38.4 KiB) in `.bss`. No heap allocator.
static PULSES: ConstStaticCell<PulseCodes> = ConstStaticCell::new(PulseCodes::new());

#[main]
fn main() -> ! {
    let config = esp_hal::Config::default().with_cpu_clock(CpuClock::max());
    let peripherals = esp_hal::init(config);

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
    let patterns = PulsePatterns::new(timing);

    let pulses = PULSES.take();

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

    let mut state = LightingState::new();

    let delay = Delay::new();
    let mut changed = true;
    let mut last_pixel: Option<Rgbw> = None;
    loop {
        let hue_steps = hue_encoder.take_detents();
        if !hue_steps.is_zero() {
            changed |= state.hue.angle.adjust(hue_steps);
        }

        let saturation_steps = saturation_encoder.take_detents();
        if !saturation_steps.is_zero() {
            changed |= state.saturation.adjust(saturation_steps);
        }

        let value_steps = value_encoder.take_detents();
        if !value_steps.is_zero() {
            changed |= state.value.adjust(value_steps);
        }

        let brightness_steps = brightness_encoder.take_detents();
        if !brightness_steps.is_zero() {
            changed |= state.brightness.level.adjust(brightness_steps);
        }

        if hue_button.pressed() {
            changed |= state.hue.cycle();
        }
        if saturation_button.pressed() {
            changed |= state.saturation.toggle();
        }
        if value_button.pressed() {
            changed |= state.value.toggle();
        }
        if brightness_button.pressed() {
            changed |= state.brightness.toggle();
        }

        if changed {
            let pixel = state.render();
            if last_pixel != Some(pixel) {
                pulses.send_frame(&mut tx, pixel, &patterns);
                last_pixel = Some(pixel);
            }
            changed = false;
        }

        delay.delay_millis(board::LOOP_PERIOD_MS);
    }
}
