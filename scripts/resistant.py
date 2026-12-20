#!/usr/bin/env python3
"""Classify the faults a normal fault-simulation run leaves undetected.

A coverage run stops when its vector budget runs out, not when the remaining
faults have been understood. The faults it leaves behind fall into two very
different groups:

  untestable            no vector detects them, ever. Redundant logic, or a
                        path that ends somewhere no pattern can observe, such
                        as a flip-flop reset pin.
  random-pattern        a vector exists but is rare, because activation needs
  resistant             many inputs at specific values at once - typically a
                        wide AND or OR gate - and the difference must then
                        survive the path to an observation point.

Random sampling cannot tell these apart: silence means "not found", not "does
not exist". This script does not settle the question either, but it bounds it
from one side. Throwing a large number of fresh vectors at only the surviving
faults is cheap, because the list is tiny, and every fault it catches is
proven testable and its rarity measured. Whatever still survives is the real
candidate list for ATPG, which can return a proof of redundancy where this
script can only return silence.

Usage:
    python3 scripts/resistant.py netlist/s5378_scan.v
    python3 scripts/resistant.py netlist/s5378_scan.v --budget 20000 \
            --extra 50000 --seed 1 --extra-seed 99
"""

import argparse
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fault_sim
import netlist
import simulate


def detected_by(circuit, order, observe, fault, pi_bits, ppi_bits, good):
    """True if this vector makes the faulty circuit differ at any observe point."""
    bad = simulate.simulate(circuit, order, pi_bits, ppi_bits, stuck=fault)
    return any(good[o] != bad[o] for o in observe)


def hunt(circuit, order, observe, faults, count, seed):
    """Fire fresh random vectors at a short fault list.

    Returns {fault: vector index that caught it} and the list still standing.
    The vectors are generated here rather than taken from the coverage run, so
    a different seed explores a different part of the space.
    """
    n_pi, n_ppi = len(circuit["pi"]), len(circuit["ppi"])
    rng = random.Random(seed)
    found, left = {}, list(faults)

    for index in range(count):
        if not left:
            break
        pi_bits = [rng.randint(0, 1) for _ in range(n_pi)]
        ppi_bits = [rng.randint(0, 1) for _ in range(n_ppi)]
        good = simulate.simulate(circuit, order, pi_bits, ppi_bits)

        still = []
        for fault in left:
            if detected_by(circuit, order, observe, fault,
                           pi_bits, ppi_bits, good):
                found[fault] = index + 1
            else:
                still.append(fault)
        left = still

    return found, left


def activation_rate(circuit, order, faults, count, seed):
    """How often a random vector puts each faulty net at its good value.

    Detection needs activation and propagation. Measuring activation alone
    separates the two: a fault that activates on half of all vectors but is
    detected once in ten thousand is blocked downstream, not at its own site.
    The split decides what to do about it - a propagation-limited fault is
    helped by an observe point near it, an activation-limited one is not.
    """
    n_pi, n_ppi = len(circuit["pi"]), len(circuit["ppi"])
    rng = random.Random(seed)
    hits = {f: 0 for f in faults}

    for _ in range(count):
        pi_bits = [rng.randint(0, 1) for _ in range(n_pi)]
        ppi_bits = [rng.randint(0, 1) for _ in range(n_ppi)]
        values = simulate.simulate(circuit, order, pi_bits, ppi_bits)
        for net, stuck in faults:
            # the fault changes anything only when the net currently holds
            # the opposite of the value it is stuck at
            if values[net] == 1 - stuck:
                hits[(net, stuck)] += 1

    return {f: hits[f] / count for f in faults}


def describe(circuit, order, net):
    """Where a net sits in the circuit, to explain why a fault on it is rare."""
    parts = []
    if net in circuit["tied"]:
        parts.append("tied to %d" % circuit["tied"][net])
    if net in circuit["pi"]:
        parts.append("primary input")
    if net in circuit["ppi"]:
        parts.append("PPI (flip-flop Q)")
    if net in circuit["po"]:
        parts.append("primary output")
    if net in circuit["ppo"]:
        parts.append("PPO (flip-flop D)")
    for cell in order:
        if cell["out_net"] == net:
            parts.append("driven by %s" % cell["type"])
            break
    readers = sorted({c["type"] for c in order
                      for pin, n in c["conns"].items()
                      if n == net and pin != c["out_pin"]})
    if readers:
        parts.append("read by " + ", ".join(readers))
    return "; ".join(parts) if parts else "no role found"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("netlist")
    ap.add_argument("--liberty",
                    default="tech/NangateOpenCellLibrary_typical.lib")
    ap.add_argument("--budget", type=int, default=20000,
                    help="vectors for the first coverage pass")
    ap.add_argument("--extra", type=int, default=50000,
                    help="fresh vectors aimed at the survivors")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--profile", type=int, default=20000,
                    help="vectors used to measure activation probability")
    ap.add_argument("--extra-seed", type=int, default=99,
                    help="a different seed, so the second pass explores "
                         "a different part of the vector space")
    args = ap.parse_args()

    circuit = netlist.parse(args.netlist, args.liberty)
    order = simulate.prepare(circuit)
    observe = [n for n in circuit["po"] + circuit["ppo"] if n]

    # -- pass 1: an ordinary coverage run, to find out what it leaves behind
    kind, vecs = fault_sim.vectors(circuit, args.budget, args.seed)
    faults, undetected, _curve, _useful = fault_sim.run(
        circuit, order, observe, vecs)

    print("design            : %s" % circuit["module"])
    print("faults            : %d" % len(faults))
    print("pass 1            : %s, %d vectors, seed %d"
          % (kind, len(vecs), args.seed))
    print("  detected        : %d / %d  (%.2f %%)"
          % (len(faults) - len(undetected), len(faults),
             100.0 * (len(faults) - len(undetected)) / len(faults)))
    print("  left undetected : %d" % len(undetected))
    print()

    if not undetected:
        print("Nothing survived pass 1, so there is nothing to classify.")
        return

    # -- pass 2: many more vectors, but only against the short list
    print("pass 2            : %d fresh vectors, seed %d, aimed at those %d "
          "faults only" % (args.extra, args.extra_seed, len(undetected)))
    found, still = hunt(circuit, order, observe, undetected,
                        args.extra, args.extra_seed)
    print()

    if found:
        print("  TESTABLE after all - a vector exists, it is simply rare:")
        print()
        print("    %-22s %12s   %s" % ("fault", "found at", "rarity"))
        print("    " + "-" * 62)
        for fault, index in sorted(found.items(), key=lambda kv: kv[1]):
            print("    %-22s %12d   about 1 in %d"
                  % ("%s/SA%d" % fault, index, index))
        print()

    if still:
        print("  STILL UNDETECTED after %d more vectors:"
              % args.extra)
        print()
        for fault in still:
            print("    %s/SA%d" % fault)
            print("        %s" % describe(circuit, order, fault[0]))
        print()
        print("  Silence is not proof. These are candidates for redundancy,")
        print("  not confirmed redundant faults - only ATPG can return a")
        print("  proof that no vector exists.")
    else:
        print("  Every surviving fault turned out to be testable.")

    # -- activation profile, to say where each fault is actually blocked
    print()
    print("activation profile: %d vectors, seed %d" % (args.profile, args.seed))
    print()
    rates = activation_rate(circuit, order, undetected, args.profile, args.seed)
    print("    %-22s %12s %14s   %s"
          % ("fault", "activation", "detection", "bottleneck"))
    print("    " + "-" * 72)
    for fault in sorted(undetected, key=lambda f: -rates[f]):
        act = rates[fault]
        index = found.get(fault)
        det = "1 in %d" % index if index else "none in %d" % args.extra
        if act == 0.0:
            where = "never activated in this sample"
        elif index is None or (1.0 / index) < act / 3.0:
            where = "propagation"
        else:
            where = "activation"
        print("    %-22s %11.2f%% %14s   %s"
              % ("%s/SA%d" % fault, 100.0 * act, det, where))
    print()
    print("  A fault activated by a large share of vectors but detected by")
    print("  almost none is blocked on the way to an observation point, not")
    print("  at its own site. Full scan makes flip-flop outputs directly")
    print("  settable, so activation is usually cheap; what stays expensive")
    print("  is the sensitising value needed on every side input along the")
    print("  path, because those are computed by logic rather than loaded")
    print("  from the chain.")

    proven = len(faults) - len(still)
    print()
    print("  at least %d / %d faults are detectable  (%.2f %%)"
          % (proven, len(faults), 100.0 * proven / len(faults)))


if __name__ == "__main__":
    main()
