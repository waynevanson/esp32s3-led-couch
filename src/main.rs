#![no_std]
#![no_main]
#![deny(
    clippy::mem_forget,
    reason = "mem::forget is generally not safe to do with esp_hal types, especially those \
    holding buffers for the duration of a data transfer."
)]

mod debounced_button;
mod input_binding;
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
    time::Instant,
};
use esp_println::println;
use esp32_s3_led_couch::{
    board,
    control::{LightingState, Rgbw},
    sk6812::TimingTicks,
};
use input_binding::{InputBinding, apply_all};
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
    // A/B/SW GPIOs mirror board::{HUE,CHROMA,LIGHTNESS,BRIGHTNESS}_ENCODER.
    let mut encoders = [
        InputBinding::new(
            setup_encoder(
                Unit::new(peripherals.PCNT0_UNIT0),
                peripherals.GPIO44, // HUE_A
                peripherals.GPIO11, // HUE_B
            ),
            |state, now_ms, detents| {
                if state.hue_sniper.step(detents, now_ms) {
                    state.hue.angle.adjust_fine(detents)
                } else {
                    state.hue.angle.adjust(detents)
                }
            },
        ),
        InputBinding::new(
            setup_encoder(
                Unit::new(peripherals.PCNT0_UNIT1),
                peripherals.GPIO9, // CHROMA_A
                peripherals.GPIO8, // CHROMA_B
            ),
            |state, now_ms, detents| {
                if state.chroma_sniper.step(detents, now_ms) {
                    state.chroma.adjust_fine(detents)
                } else {
                    state.chroma.adjust(detents)
                }
            },
        ),
        InputBinding::new(
            setup_encoder(
                Unit::new(peripherals.PCNT0_UNIT2),
                peripherals.GPIO6, // LIGHTNESS_A
                peripherals.GPIO5, // LIGHTNESS_B
            ),
            |state, now_ms, detents| {
                if state.lightness_sniper.step(detents, now_ms) {
                    state.lightness.adjust_fine(detents)
                } else {
                    state.lightness.adjust(detents)
                }
            },
        ),
        InputBinding::new(
            setup_encoder(
                Unit::new(peripherals.PCNT0_UNIT3),
                peripherals.GPIO3, // BRIGHT_A
                peripherals.GPIO2, // BRIGHT_B
            ),
            |state, now_ms, detents| {
                if state.brightness_sniper.step(detents, now_ms) {
                    state.brightness.level.adjust_fine(detents)
                } else {
                    state.brightness.level.adjust(detents)
                }
            },
        ),
    ];

    let mut buttons = [
        InputBinding::new(
            DebouncedButton::new(peripherals.GPIO10), // HUE_SW
            |state, now_ms, _| {
                if state.hue_sniper.press(now_ms) {
                    state.reset()
                } else {
                    false
                }
            },
        ),
        InputBinding::new(
            DebouncedButton::new(peripherals.GPIO7), // CHROMA_SW
            |state, now_ms, _| {
                if state.chroma_sniper.press(now_ms) {
                    state.reset()
                } else {
                    false
                }
            },
        ),
        InputBinding::new(
            DebouncedButton::new(peripherals.GPIO4), // LIGHTNESS_SW
            |state, now_ms, _| {
                if state.lightness_sniper.press(now_ms) {
                    state.reset()
                } else {
                    false
                }
            },
        ),
        InputBinding::new(
            DebouncedButton::new(peripherals.GPIO1), // BRIGHT_SW
            |state, now_ms, _| {
                if state.brightness_sniper.press(now_ms) {
                    state.reset()
                } else {
                    false
                }
            },
        ),
    ];

    let mut state = LightingState::new();

    let delay = Delay::new();
    let start = Instant::now();
    let mut changed = true;
    let mut last_pixel: Option<Rgbw> = None;
    loop {
        let now_ms = start.elapsed().as_millis() as u32;
        state.hue_sniper.tick(now_ms);
        state.chroma_sniper.tick(now_ms);
        state.lightness_sniper.tick(now_ms);
        state.brightness_sniper.tick(now_ms);

        changed |= apply_all(&mut encoders, &mut state, now_ms);
        changed |= apply_all(&mut buttons, &mut state, now_ms);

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
