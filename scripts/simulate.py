#!/usr/bin/env python3
"""Compute the value of every net in a cut (full-scan) circuit.

One function, used twice per fault: once for the good circuit and once with
a net forced to a stuck value. Comparing the observed outputs of the two runs
is the whole of fault detection.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import liberty
import netlist


def prepare(circuit):
    """Compile every cell function once and fix the evaluation order.

    Done ahead of the simulation loop so the inner loop does no parsing.
    """
    order = netlist.topological_order(circuit)
    for cell in order:
        cell["eval"] = liberty.compile_function(cell["func"])
        cell["in_pins"] = [(p, n) for p, n in cell["conns"].items()
                           if p != cell["out_pin"]]
    return order


def simulate(circuit, order, pi_values, ppi_values, stuck=None):
    """Return {net: 0/1} for one input vector.

    pi_values  - one bit per primary input, in circuit["pi"] order
    ppi_values - one bit per flip-flop output, in circuit["ppi"] order
    stuck      - (net, value) to force, or None for the good circuit

    The stuck value is written when the net is produced and never
    recomputed, so every later read sees it. That models a stuck *wire*.
    Forcing it at read time instead would model a single stuck gate pin,
    which is a different - and larger - fault list.
    """
    values = dict(circuit["tied"])
    for net, bit in zip(circuit["pi"], pi_values):
        values[net] = bit
    for net, bit in zip(circuit["ppi"], ppi_values):
        values[net] = bit

    # A fault can sit on an input or a tied net, not only on a cell output.
    if stuck is not None and stuck[0] in values:
        values[stuck[0]] = stuck[1]

    for cell in order:
        out = cell["out_net"]
        if stuck is not None and stuck[0] == out:
            values[out] = stuck[1]
            continue
        values[out] = cell["eval"]({p: values[n] for p, n in cell["in_pins"]})

    return values


def all_nets(circuit, order):
    """Every net that can carry a stuck-at fault.

    A net qualifies only if it appears on a pin of some combinational cell
    in the cut model. Nets outside the model are excluded, because a fault
    on something the model never reads could not change any value and would
    only inflate the fault count with permanently undetectable entries.

    That excludes GND, VDD, scan_in and scan_enable here: the supplies are
    unused tie pins in these benchmarks, and the two scan controls reach
    only the SE and SI pins of the flip-flops, which the cut removes. Note
    that scan_enable stuck-at is a real and serious defect in silicon - it
    is simply not something a capture-mode stuck-at pattern can see, which
    is why chain integrity tests exist alongside ATPG.

    The reset network is different and stays: its inverters are ordinary
    combinational cells inside the model, even though their outputs end at
    flip-flop reset pins and therefore cannot be observed.
    """
    nets = set()
    for cell in order:
        nets.add(cell["out_net"])
        for _, net in cell["in_pins"]:
            nets.add(net)
    return sorted(n for n in nets if n)
