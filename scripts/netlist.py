#!/usr/bin/env python3
"""Parse a Yosys gate-level netlist into a structure a simulator can use.

Turns Verilog text into:

  * the module's input and output ports;
  * every cell instance as (type, name, {pin: net});
  * the four net groups the full-scan fault model needs -
    PI, PPI, PPO, PO.

Cell behaviour is not stored here. It comes from the Liberty file through
liberty.py; this module only describes what is connected to what.
"""

import os
import re
import sys

# Make the sibling module importable no matter which directory the script is
# started from.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import liberty


# Module inputs that carry no functional data and must be kept out of the
# primary-input list: supplies, the clock, the scan controls, and an
# asynchronous reset (held inactive throughout scan test).
CONTROL_PORTS = {"GND", "VDD", "CK", "CLK", "reset", "rst",
                 "scan_in", "scan_enable", "scan_out"}


def _strip(net):
    """Normalise a net name.

    Verilog escaped identifiers are written "\\DFF_0.Q " with a trailing
    space. Stripping consistently everywhere keeps the same wire from
    appearing under two different keys.
    """
    return net.strip()


def _resolve_aliases(aliases):
    """Flatten chains of assignments into a single lookup.

    A Yosys netlist is full of lines like

        assign \\DFF_0.CK = CK;
        assign CNTVG3VD   = \\DFF_0.D ;

    Both sides are the same physical wire. Left unresolved, the simulator
    would treat them as two separate nets and the circuit graph would come
    apart - a cell driving \\DFF_0.D would appear to drive nothing that the
    flip-flop reads.

    Chains can be several links long, so each name is followed to the end.
    Results are memoised, which also stops a malformed netlist containing a
    cycle from looping forever.
    """
    resolved = {}

    def follow(name, seen):
        if name in resolved:
            return resolved[name]
        if name not in aliases or name in seen:
            return name
        seen.add(name)
        target = follow(aliases[name], seen)
        resolved[name] = target
        return target

    return {name: follow(name, set()) for name in aliases}


def parse(path, lib_path):
    """Parse a netlist. Returns a dict describing the circuit."""
    cells_lib, sequential_lib = liberty.read_liberty(lib_path)
    text = open(path).read()

    # -- module name and ports ---------------------------------------------
    module_match = re.search(r"\bmodule\s+(\w+)\s*\(", text)
    if not module_match:
        sys.exit("no module declaration found in %s" % path)
    module = module_match.group(1)

    inputs = [_strip(n) for n in re.findall(r"^\s*input\s+([\w\\.]+)\s*;",
                                            text, re.M)]
    outputs = [_strip(n) for n in re.findall(r"^\s*output\s+([\w\\.]+)\s*;",
                                             text, re.M)]

    # -- cell instances ----------------------------------------------------
    instances = []
    for match in re.finditer(r"\b([A-Z][A-Z0-9_]*_X\d+)\s+(\S+)\s*\((.*?)\)\s*;",
                             text, re.S):
        cell_type, name, body = match.group(1), match.group(2), match.group(3)
        conns = {pin: _strip(net)
                 for pin, net in re.findall(r"\.(\w+)\s*\(\s*([^)]*?)\s*\)",
                                            body)}
        instances.append({"type": cell_type, "name": name, "conns": conns})

    # -- assignments, then rewrite every net through them ------------------
    aliases = {}
    for lhs, rhs in re.findall(r"^\s*assign\s+([\w\\.]+)\s*=\s*([\w\\.]+)\s*;",
                               text, re.M):
        aliases[_strip(lhs)] = _strip(rhs)
    alias_map = _resolve_aliases(aliases)

    def canonical(net):
        return alias_map.get(net, net)

    for inst in instances:
        inst["conns"] = {p: canonical(n) for p, n in inst["conns"].items()}

    # -- split combinational cells from state elements ---------------------
    comb, flops, unknown = [], [], []
    for inst in instances:
        if inst["type"] in cells_lib:
            spec = cells_lib[inst["type"]]
            inst["out_pin"] = spec["out"]
            inst["func"] = spec["func"]
            inst["out_net"] = inst["conns"].get(spec["out"])
            comb.append(inst)
        elif inst["type"] in sequential_lib:
            flops.append(inst)
        else:
            unknown.append(inst)

    # -- the four net groups of the full-scan model ------------------------
    # Cutting the circuit at the flip-flops: each Q becomes an extra input
    # (PPI) and each D an extra output (PPO).
    ppi = [canonical(f["conns"]["Q"]) for f in flops if "Q" in f["conns"]]
    ppo = [canonical(f["conns"]["D"]) for f in flops if "D" in f["conns"]]

    pi = [canonical(p) for p in inputs if p not in CONTROL_PORTS]
    po = [canonical(p) for p in outputs if p not in CONTROL_PORTS]

    return {
        "module": module,
        "inputs": inputs, "outputs": outputs,
        "comb": comb, "flops": flops, "unknown": unknown,
        "pi": pi, "ppi": ppi, "ppo": ppo, "po": po,
        "aliases": alias_map,
    }


if __name__ == "__main__":
    netlist_path = sys.argv[1]
    lib_path = sys.argv[2] if len(sys.argv) > 2 \
        else "tech/NangateOpenCellLibrary_typical.lib"

    c = parse(netlist_path, lib_path)

    print("module            : %s" % c["module"])
    print("combinational cells: %d" % len(c["comb"]))
    print("flip-flops         : %d" % len(c["flops"]))
    if c["unknown"]:
        print("UNKNOWN cell types : %s"
              % ", ".join(sorted({u["type"] for u in c["unknown"]})))
    print("assignments resolved: %d" % len(c["aliases"]))
    print()
    print("PI  (%2d): %s" % (len(c["pi"]),  ", ".join(c["pi"])))
    print("PO  (%2d): %s" % (len(c["po"]),  ", ".join(c["po"])))
    print("PPI (%2d): %s" % (len(c["ppi"]), ", ".join(c["ppi"][:6]) + " ..."))
    print("PPO (%2d): %s" % (len(c["ppo"]), ", ".join(c["ppo"][:6]) + " ..."))
