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

            # rust-analyzer for editors; it invokes the flake rustc/cargo/sysroot.
            pkgs.rust-analyzer

            # Flashing + monitoring over the ESP32-S3 native USB Serial/JTAG.
            pkgs.espflash
            pkgs.probe-rs-tools

            # Hardware design: KiCad, Python and freerouting.
            pkgs.kicad
            pkgs.python3
            pkgs.freerouting
          ];
          shellHook = ''
            echo "ESP32-S3 LED couch dev shell"
            echo "  host logic tests: cargo test"
            echo "  firmware build:   cargo firmware"
            echo "  flash + monitor:  cargo flash"
            echo "  hardware pins:    python3 hardware/scripts/check_pins.py"
            echo "  schematic:        python3 hardware/scripts/gen_sch.py"
            echo "  netlist:          python3 hardware/scripts/check_netlist.py"
            echo "  pcb:              sh hardware/scripts/with_kicad_python.sh hardware/scripts/gen_pcb.py --route"
            echo "  drc:              kicad-cli pcb drc --format report -o drc.rpt hardware/kicad/couch-controller.kicad_pcb"
            echo "  open kicad:       kicad hardware/kicad/couch-controller.kicad_pro"
          '';
        };
      }
    );
}
