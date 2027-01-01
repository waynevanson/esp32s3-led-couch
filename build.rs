fn main() {
    // These linker flags only apply to the bare-metal ESP32-S3 firmware; host
    // unit tests for the library must link with the normal system linker.
    let target = std::env::var("TARGET").unwrap_or_default();
    if !target.starts_with("xtensa-") {
        return;
    }

    // Make sure linkall.x is the last linker script.
    println!("cargo:rustc-link-arg=-Tlinkall.x");

    // Give lld's error-handling hook a nicer diagnostic for common mistakes.
    linker_be_nice();
}

fn linker_be_nice() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() > 2 {
        let kind = &args[1];
        let what = &args[2];

        if kind == "undefined-symbol" {
            match what.as_str() {
                "embedded_test_linker_file_not_added_to_rustflags" => {
                    eprintln!();
                    eprintln!(
                        "💡 `embedded-test` not found - make sure `embedded-test.x` is added as a linker script for tests"
                    );
                    eprintln!();
                }
                "_stack_start" => {
                    eprintln!();
                    eprintln!("💡 Is the linker script `linkall.x` missing?");
                    eprintln!();
                }
                _ => (),
            }
            std::process::exit(0);
        }

        std::process::exit(1);
    }

    println!(
        "cargo:rustc-link-arg=--error-handling-script={}",
        std::env::current_exe().unwrap().display()
    );
}
