#!/usr/bin/env python3
"""Stuck-at fault coverage for a full-scan netlist.

Reads the circuit from the netlist and the cell behaviour from the Liberty
file, so it runs on any design built with any library those two modules can
read. Nothing about a particular circuit is written into this file.

Usage:
    python3 scripts/fault_sim.py netlist/s27_scan.v
    python3 scripts/fault_sim.py netlist/s344_scan.v --patterns 2000
"""

import argparse
import itertools
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import netlist
import simulate

EXHAUSTIVE_LIMIT = 18          # 2**18 vectors is still a few seconds


def fault_list(nets):
    """Every net gets a stuck-at-0 and a stuck-at-1 fault.

    Faults are placed on nets. Production ATPG places them on gate pins, so
    a net that fans out to several cells yields a stem fault plus one branch
    fault per destination. The list here is therefore smaller than a
    pin-accurate one.
    """
    return [(net, value) for net in nets for value in (0, 1)]


def vectors(circuit, count, seed):
    """Input vectors: exhaustive when the space is small, random otherwise.

    s27 has 4 primary inputs and 3 flip-flops, so all 2**7 = 128 vectors can
    be tried and the answer is exact. s344 has 9 and 15, so 2**24 = 16.7
    million - already out of reach, and every larger benchmark is far worse
    (s5378 is 2**214). From there on, coverage is a measurement rather than
    a proof.
    """
    width = len(circuit["pi"]) + len(circuit["ppi"])
    if width <= EXHAUSTIVE_LIMIT and 2 ** width <= count:
        return ("exhaustive", [tuple(bits)
                               for bits in itertools.product([0, 1],
                                                             repeat=width)])
    rng = random.Random(seed)
    return ("random", [tuple(rng.randint(0, 1) for _ in range(width))
                       for _ in range(count)])


def run(circuit, order, observe, vecs):
    """Fault-simulate every vector, dropping faults as they are detected.

    The loop runs pattern-major rather than fault-major: for each pattern,
    simulate the good circuit once, then only re-simulate the faults still
    undetected. The undetected set shrinks quickly - the first pattern alone
    usually takes a large share - so later patterns are cheap. It also
    produces the coverage-versus-pattern curve as a side effect.
    """
    n_pi = len(circuit["pi"])
    faults = fault_list(simulate.all_nets(circuit, order))
    undetected = list(faults)
    curve = []
    useful = []

    for index, vec in enumerate(vecs):
        if not undetected:
            break
        pi_bits, ppi_bits = vec[:n_pi], vec[n_pi:]
        good = simulate.simulate(circuit, order, pi_bits, ppi_bits)

        still = []
        caught = 0
        for fault in undetected:
            bad = simulate.simulate(circuit, order, pi_bits, ppi_bits,
                                    stuck=fault)
            if any(good[o] != bad[o] for o in observe):
                caught += 1
            else:
                still.append(fault)
        if caught:
            useful.append((index, vec, caught))
        undetected = still
        curve.append(len(faults) - len(undetected))

    return faults, undetected, curve, useful


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("netlist")
    ap.add_argument("--liberty",
                    default="tech/NangateOpenCellLibrary_typical.lib")
    ap.add_argument("--patterns", type=int, default=100000,
                    help="vector budget; exhaustive is used when it fits")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    circuit = netlist.parse(args.netlist, args.liberty)
    order = simulate.prepare(circuit)
    nets = simulate.all_nets(circuit, order)

    print("design            : %s" % circuit["module"])
    print("cells / flip-flops: %d / %d" % (len(order), len(circuit["flops"])))
    print("PI / PPI          : %d / %d" % (len(circuit["pi"]),
                                           len(circuit["ppi"])))
    print("PO / PPO          : %d / %d" % (len(circuit["po"]),
                                           len(circuit["ppo"])))
    print("nets / faults     : %d / %d" % (len(nets), 2 * len(nets)))

    kind, vecs = vectors(circuit, args.patterns, args.seed)
    print("vectors           : %s, %d" % (kind, len(vecs)))
    print()

    observe = [n for n in circuit["po"] + circuit["ppo"] if n]
    faults, undetected, curve, useful = run(circuit, order, observe, vecs)

    detected = len(faults) - len(undetected)
    print("=== FULL SCAN  (observe %d points: PO + PPO) ===" % len(observe))
    print("  detected        : %d / %d" % (detected, len(faults)))
    print("  fault coverage  : %.2f %%" % (100.0 * detected / len(faults)))
    print("  patterns used   : %d of %d simulated"
          % (len(useful), len(curve)))
    if undetected:
        print("  undetected (%d) : %s" % (
            len(undetected),
            ", ".join("%s/SA%d" % f for f in undetected[:12])
            + (" ..." if len(undetected) > 12 else "")))
        print()
        print("  Untestable faults are not necessarily design problems. A net")
        print("  whose only path ends at a flip-flop control pin - a reset")
        print("  tree, for example - cannot be observed by a capture-mode")
        print("  pattern at all, whatever vector is applied. Industry reports")
        print("  test coverage (detected / testable) alongside fault coverage")
        print("  (detected / all) for exactly this reason.")
    print()
    print("  coverage curve  : %s"
          % " ".join("%d" % c for c in curve[:12])
          + (" ..." if len(curve) > 12 else ""))


if __name__ == "__main__":
    main()
