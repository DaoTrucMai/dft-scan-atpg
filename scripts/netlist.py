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

# Control ports are not free variables during scan test - they are held at a
# fixed level - but logic still reads them, so the simulator needs a value.
#
#   GND / VDD     the supplies.
#   reset         held INACTIVE throughout scan test, which is one of the
#                 standard scan DRC rules: a reset that can fire during shift
#                 wipes the chain. 0 is correct for the active-high reset used
#                 by these benchmarks. A design with an active-low rst_n would
#                 need 1 here - the polarity cannot be guessed from the
#                 netlist, so it is stated explicitly rather than inferred.
#   scan_enable   0, because fault detection is measured in the capture cycle.
#   scan_in       irrelevant during capture; 0 keeps the value defined.
TIED_VALUES = {"GND": 0, "VDD": 1,
               "reset": 0, "rst": 0,
               "scan_enable": 0, "scan_in": 0}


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

    # Synthesis can prove a net constant and write "assign net = 1'h1;".
    # The regex above matches only an identifier on the right-hand side, so
    # a literal leaves the net with no driver at all. s5378 has 30 such nets
    # and five of them are primary outputs, so the simulator had no value to
    # report at those pins. Record them as tied values, exactly like GND.
    constants = {}
    for lhs, bit in re.findall(
            r"^\s*assign\s+([\w\\.]+)\s*=\s*1'[bh]([01])\s*;", text, re.M):
        constants[_strip(lhs)] = int(bit)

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

    # A flip-flop's QN output is not an independent value: it is the
    # complement of Q. Treating it as a second free input would let the model
    # hold Q = 1 and QN = 1 at once, which no real cell can do, and the
    # coverage figure would be wrong.
    #
    # Modelling it as a derived inverter instead keeps one free variable per
    # flip-flop and lets the ordering and evaluation code stay uniform. Only
    # QN nets that something actually reads are added; a dangling QN would
    # otherwise become a fault site that cannot affect anything.
    #
    # Which QN nets need one? This condition was narrowed twice before it
    # was framed correctly, once per design:
    #   s27   all three QN nets dangle, so no inverter is needed and the
    #         omission stayed invisible.
    #   s344  P7 feeds a cell, so "read by a combinational cell" was added;
    #         P0 to P6 drive chip pins, so "is a primary output" followed.
    #   s5378 DFF_16.QN drives DFF_17.D with no gate in between, a ripple
    #         counter stage, and a D pin is neither of those two things.
    #
    # Patching one more clause onto the condition would be the third fix to
    # the same line, so the rule is stated from the other side instead: a net
    # is READ if it appears on any pin that is not a driver. The drivers are
    # a combinational cell's output pin and a flip-flop's Q and QN. Anything
    # else that carries a net is a reader, module outputs included. Framed
    # that way the rule covers all three designs with no special cases.
    read_nets = set()
    for inst in comb:
        for pin, net in inst["conns"].items():
            if pin != inst["out_pin"]:
                read_nets.add(net)
    for flop in flops:
        for pin, net in flop["conns"].items():
            if pin not in ("Q", "QN"):
                read_nets.add(canonical(net))
    read_nets |= {canonical(p) for p in outputs if p not in CONTROL_PORTS}

    for flop in flops:
        qn = canonical(flop["conns"].get("QN", ""))
        q = canonical(flop["conns"].get("Q", ""))
        if qn and q and qn in read_nets:
            comb.append({
                "type": "QN_INV", "name": flop["name"] + ".QN",
                "conns": {"A": q, "ZN": qn},
                "out_pin": "ZN", "func": "!A", "out_net": qn,
                "derived": True,
            })

    pi = [canonical(p) for p in inputs if p not in CONTROL_PORTS]
    po = [canonical(p) for p in outputs if p not in CONTROL_PORTS]

    tied = {canonical(p): v for p, v in TIED_VALUES.items() if p in inputs}
    tied.update({canonical(n): v for n, v in constants.items()})

    return {
        "module": module,
        "tied": tied,
        "inputs": inputs, "outputs": outputs,
        "comb": comb, "flops": flops, "unknown": unknown,
        "pi": pi, "ppi": ppi, "ppo": ppo, "po": po,
        "aliases": alias_map,
    }


def topological_order(circuit):
    """Order the combinational cells so every cell follows its drivers.

    Values are computed one cell at a time, so a cell can only be evaluated
    once every net feeding it already has a value. The order cells appear in
    the netlist file does not guarantee that - measured on these designs,
    3 of 12 cells in s27 and 13 of 60 in s344 are out of order.

    Kahn's algorithm: start from the nets whose values are given - the
    primary inputs, the flip-flop outputs and the tied control nets - and
    release a cell as soon as its last missing input arrives.

    Failing to drain the queue means some cell's inputs are never produced.
    In the cut model that should be impossible, because cutting at the
    flip-flops removes every feedback loop. So a failure here is a real
    signal: either a net has no driver, or a state element was not
    recognised as one and its loop is still in the graph.
    """
    known = set(circuit["pi"]) | set(circuit["ppi"]) | set(circuit["tied"])

    # For each cell, how many of its input nets are still missing, and for
    # each net, which cells are waiting on it.
    missing = {}
    waiting_on = {}
    ready = []
    for cell in circuit["comb"]:
        ins = [n for p, n in cell["conns"].items() if p != cell["out_pin"]]
        unmet = {n for n in ins if n not in known}
        missing[cell["name"]] = len(unmet)
        if not unmet:
            ready.append(cell)
        for net in unmet:
            waiting_on.setdefault(net, []).append(cell)

    by_name = {c["name"]: c for c in circuit["comb"]}
    order = []
    while ready:
        cell = ready.pop()
        order.append(cell)
        for blocked in waiting_on.get(cell["out_net"], []):
            missing[blocked["name"]] -= 1
            if missing[blocked["name"]] == 0:
                ready.append(blocked)

    if len(order) != len(circuit["comb"]):
        stuck = [n for n, m in missing.items() if m > 0]
        undriven = sorted({
            net
            for name in stuck
            for pin, net in by_name[name]["conns"].items()
            if pin != by_name[name]["out_pin"] and net not in known
            and net not in {c["out_net"] for c in circuit["comb"]}
        })
        raise RuntimeError(
            "could not order %d of %d cells. Nets with no driver and no "
            "value: %s" % (len(circuit["comb"]) - len(order),
                           len(circuit["comb"]),
                           ", ".join(undriven) or "(none - likely a loop)"))
    return order


if __name__ == "__main__":
    netlist_path = sys.argv[1]
    lib_path = sys.argv[2] if len(sys.argv) > 2 \
        else "tech/NangateOpenCellLibrary_typical.lib"

    c = parse(netlist_path, lib_path)

    print("module            : %s" % c["module"])
    derived = sum(1 for x in c["comb"] if x.get("derived"))
    print("combinational cells: %d  (%d real, %d derived QN inverters)"
          % (len(c["comb"]), len(c["comb"]) - derived, derived))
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
    print("tied     : %s" % ", ".join("%s=%d" % kv for kv in sorted(c["tied"].items())))
    order = topological_order(c)
    print()
    print("Topological order: %d cells, first 5 = %s"
          % (len(order), ", ".join(x["name"] for x in order[:5])))
