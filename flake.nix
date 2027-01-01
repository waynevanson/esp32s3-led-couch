{
  description = "ESP32-S3 controller for an SK6812 RGBW LED couch";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    flake-utils.url = "github:numtide/flake-utils";
    esp-dev-rust.url = "github:waynevanson/nixpkgs-esp-dev";
  };

  outputs =
    {
      nixpkgs,
      flake-utils,
      esp-dev-rust,
      ...
    }:
    flake-utils.lib.eachSystem [ "x86_64-linux" ] (
      system:
      let
        pkgs = import nixpkgs { inherit system; };
        esp = esp-dev-rust.packages.${system};
      in
      {
        devShells.default = pkgs.mkShell {
          name = "esp32s3-led-couch";
          buildInputs = [
            # Xtensa Rust toolchain (rustc, cargo, rust-src, clippy, rustfmt).
            esp.rust

            # Flashing + monitoring over the ESP32-S3 native USB Serial/JTAG.
            pkgs.espflash
            pkgs.probe-rs-tools
          ];
          shellHook = ''
            echo "ESP32-S3 LED couch dev shell"
            echo "  host logic tests: cargo test -p led-couch-core --target x86_64-unknown-linux-gnu"
            echo "  firmware build:   cargo build --release"
            echo "  flash + monitor:  cargo run --release"
          '';
        };

        devShells.full = pkgs.mkShell {
          name = "esp32s3-led-couch-full";
          buildInputs = [
            esp.rust
            esp.llvm
            esp.libllvm
            pkgs.espflash
            pkgs.probe-rs-tools
          ];
          shellHook = ''
            export LIBCLANG_PATH="${esp.libllvm}/lib"
          '';
        };

        devShells.hardware = pkgs.mkShell {
          name = "esp32s3-led-couch-hardware";
          buildInputs = [
            pkgs.kicad
            pkgs.python3
            pkgs.freerouting
          ];
          shellHook = ''
            echo "ESP32-S3 LED couch hardware shell"
            echo "  pins:      python3 hardware/scripts/check_pins.py"
            echo "  schematic: python3 hardware/scripts/gen_sch.py"
            echo "  netlist:   python3 hardware/scripts/check_netlist.py"
            echo "  pcb:       sh hardware/scripts/with_kicad_python.sh hardware/scripts/gen_pcb.py --route"
            echo "  drc:       kicad-cli pcb drc --format report -o drc.rpt hardware/kicad/couch-controller.kicad_pcb"
            echo "  open kicad: kicad hardware/kicad/couch-controller.kicad_pro"
          '';
        };
      }
    );
}
