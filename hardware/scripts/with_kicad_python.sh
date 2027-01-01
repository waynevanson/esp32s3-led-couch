#!/usr/bin/env sh
# Run a Python script with KiCad's bundled pcbnew module available.
#
# Usage (inside `nix shell nixpkgs#kicad nixpkgs#python3`):
#   sh hardware/scripts/with_kicad_python.sh hardware/scripts/gen_pcb.py
set -eu

# Nix installs kicad-base next to kicad in /nix/store. Point Python at its
# site-packages so `import pcbnew` resolves to the matching build.
if [ -d /nix/store ]; then
    for site in /nix/store/*-kicad-base-*/lib/python3.*/site-packages; do
        if [ -d "$site" ]; then
            PYTHONPATH="$site${PYTHONPATH:+:$PYTHONPATH}"
            export PYTHONPATH
            break
        fi
    done
fi

exec python3 "$@"
