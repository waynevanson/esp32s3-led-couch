#!/usr/bin/env python3
"""Verify the exported KiCad schematic netlist matches design.py.

Run inside the hardware shell (needs `kicad-cli`):

    python3 hardware/scripts/check_netlist.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import design  # noqa: E402
import gen_sch  # noqa: E402

SCH = ROOT / "hardware" / "kicad" / "couch-controller.kicad_sch"
NET_PATH = ROOT / ".tmp" / "net.net"


def main() -> int:
    NET_PATH.parent.mkdir(exist_ok=True)
    subprocess.run(
        [
            "kicad-cli",
            "sch",
            "export",
            "netlist",
            "--format",
            "kicadsexpr",
            "-o",
            str(NET_PATH),
            str(SCH),
        ],
        check=True,
    )

    tree = gen_sch.parse_sexpr(NET_PATH.read_text(encoding="utf-8"))
    nets_node = gen_sch.find_child(tree, "nets")
    if nets_node is None:
        print("FAILED: netlist has no nets section")
        return 1

    actual: dict[str, set[tuple[str, str]]] = {}
    for net in gen_sch.find_children(nets_node, "net"):
        name = gen_sch.find_child(net, "name")[1]
        if name.startswith("/"):
            name = name[1:]
        if name.startswith("unconnected-"):
            continue
        nodes = set()
        for node in gen_sch.find_children(net, "node"):
            ref = gen_sch.find_child(node, "ref")[1]
            pin = gen_sch.find_child(node, "pin")[1]
            nodes.add((ref, pin))
        actual[name] = nodes

    expected = {k: set(v) for k, v in design.pins_by_net().items()}

    ok = True
    for name in sorted(set(expected) | set(actual)):
        exp = expected.get(name, set())
        act = actual.get(name, set())
        if exp != act:
            ok = False
            print(f"MISMATCH {name}:")
            if exp - act:
                print("  missing from netlist:", sorted(exp - act))
            if act - exp:
                print("  extra in netlist:", sorted(act - exp))

    print(
        "MATCH" if ok else "FAILED",
        len(expected),
        "design nets,",
        len(actual),
        "netlist nets",
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
