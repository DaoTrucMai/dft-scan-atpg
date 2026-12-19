#!/usr/bin/env python3
"""Scan chain insertion for a Yosys gate-level netlist (Nangate library).

Performs the three operations a commercial DFT tool performs:

  1. Replace every plain flip-flop with its scan equivalent.
  2. Add scan_in / scan_enable / scan_out ports to the top module.
  3. Stitch the scan cells into a shift register:
         scan_in -> SI[0] ;  Q[0] -> SI[1] ;  ... ;  Q[n-1] -> scan_out

Usage:
    python3 scripts/scan_insert.py <input_netlist> <output_netlist>
"""

import re
import sys
import argparse


# ---------------------------------------------------------------------------
# Plain flip-flop cell  ->  its scan equivalent.
#
# In the Nangate library every scan cell is the plain cell name with an "S"
# prefix, and exposes the same pins plus SE (scan enable) and SI (scan input).
# Both facts were verified against the Liberty file rather than assumed:
#
#   grep -oE '^  cell \(S?DFF[A-Z]*_X[0-9]+\)' <liberty>     # the 8 pairs
#   awk '/^  cell \(SDFF_X1\)/,/^  }$/' <liberty> | grep pin  # the extra pins
#
# Other libraries do not necessarily follow this naming convention, so this
# table must be re-derived when the technology changes.
# ---------------------------------------------------------------------------
SCAN_EQUIVALENT = {
    "DFF_X1":   "SDFF_X1",
    "DFF_X2":   "SDFF_X2",
    "DFFR_X1":  "SDFFR_X1",
    "DFFR_X2":  "SDFFR_X2",
    "DFFS_X1":  "SDFFS_X1",
    "DFFS_X2":  "SDFFS_X2",
    "DFFRS_X1": "SDFFRS_X1",
    "DFFRS_X2": "SDFFRS_X2",
}


def find_flipflops(text):
    """Locate every plain flip-flop instance, in netlist order.

    One regex pass is used rather than one pass per cell type, for two
    reasons:

      * The character offsets returned stay in file order, which the
        backwards replacement loop below depends on. Separate passes would
        produce interleaved offsets that would have to be merged first.
      * The resulting scan chain order follows netlist order, which is
        consistent and easy to explain.

    Cell names are sorted longest-first in the alternation. These eight names
    happen to have no prefix relationship, but a regex alternation matches
    left to right, so with a different library a shorter name could otherwise
    shadow a longer one.

    The leading \\b stops DFF_X1 from matching the tail of SDFF_X1: inside
    that string there is no word boundary between "S" and "D".

    Returns a list of (cell_type, instance_name, connection_body, span).
    """
    alternation = "|".join(sorted(SCAN_EQUIVALENT, key=len, reverse=True))
    pattern = re.compile(
        r"\b(" + alternation + r")\s+(\S+)\s*\((.*?)\)\s*;",
        re.DOTALL,
    )
    return [(m.group(1), m.group(2), m.group(3), m.span())
            for m in pattern.finditer(text)]


def get_connection(body, pin):
    """Return the net attached to one pin of a cell instance.

    Example: given ".Q(\\DFF_0.Q )" and pin "Q", returns "\\DFF_0.Q ".
    The trailing space is part of a Verilog escaped identifier and must be
    preserved, so the captured text is returned verbatim.
    """
    match = re.search(r"\." + pin + r"\s*\(([^)]*)\)", body)
    return match.group(1) if match else None


def main():
    parser = argparse.ArgumentParser(
        description="Insert a scan chain into a gate-level netlist.")
    parser.add_argument("src", help="input netlist")
    parser.add_argument("dst", help="output netlist with scan chain")
    parser.add_argument("--si", default="scan_in",     help="scan input port")
    parser.add_argument("--se", default="scan_enable", help="scan enable port")
    parser.add_argument("--so", default="scan_out",    help="scan output port")
    args = parser.parse_args()

    text = open(args.src).read()

    flipflops = find_flipflops(text)
    if not flipflops:
        sys.exit("No plain flip-flop found. Known cell types: %s"
                 % ", ".join(sorted(SCAN_EQUIVALENT)))

    # Report what was found, grouped by cell type, and record the chain order.
    by_type = {}
    chain = []                       # [(instance, Q net, cell type), ...]
    for cell_type, instance, body, _ in flipflops:
        q_net = get_connection(body, "Q")
        if q_net is None:
            sys.exit("Instance %s (%s) has no Q connection." % (instance, cell_type))
        chain.append((instance, q_net, cell_type))
        by_type[cell_type] = by_type.get(cell_type, 0) + 1

    print("Found %d flip-flop(s):" % len(flipflops))
    for cell_type in sorted(by_type):
        print("   %-10s x %-3d  ->  %s"
              % (cell_type, by_type[cell_type], SCAN_EQUIVALENT[cell_type]))

    # -- 1 & 3: swap each cell for its scan version and wire up SE / SI -----
    #
    # The loop runs backwards. Every span was measured against the original
    # text, and a scan cell is longer than a plain one, so replacing from the
    # front would shift every later span out of position. Working from the
    # end means only text *after* the untouched spans ever moves.
    for index in range(len(flipflops) - 1, -1, -1):
        cell_type, instance, body, (start, end) = flipflops[index]
        scan_type = SCAN_EQUIVALENT[cell_type]

        # First cell in the chain is fed from the scan_in port; every other
        # cell is fed from the Q output of the cell before it. This single
        # line is what makes the cells a chain rather than 15 loose cells.
        si_source = args.si if index == 0 else chain[index - 1][1]

        new_body = body.rstrip()
        if not new_body.endswith(","):
            new_body += ","
        new_body += "\n    .SE(%s),\n    .SI(%s)\n  " % (args.se, si_source)

        text = (text[:start]
                + "%s %s (%s);" % (scan_type, instance, new_body)
                + text[end:])

    # -- 2a: append the scan ports to the module port list ------------------
    text = re.sub(
        r"(module\s+\w+\s*\()([^)]*)(\))",
        lambda m: (m.group(1) + m.group(2).rstrip()
                   + ", %s, %s, %s" % (args.si, args.se, args.so)
                   + m.group(3)),
        text, count=1)

    # -- 2b: declare them. Verilog requires a name to appear both in the
    #        port list and in an input/output declaration.
    declarations = (
        "\n  input %s;\n  wire %s;\n"
        "  input %s;\n  wire %s;\n"
        "  output %s;\n  wire %s;\n"
    ) % (args.si, args.si, args.se, args.se, args.so, args.so)
    text = re.sub(r"(module\s+\w+\s*\([^)]*\)\s*;)",
                  r"\1" + declarations, text, count=1)

    # -- 3b: the Q output of the last cell leaves through the scan_out port.
    text = text.replace(
        "endmodule",
        "  assign %s = %s;\nendmodule" % (args.so, chain[-1][1]),
        1)

    open(args.dst, "w").write(text)

    print("")
    print("Chain length : %d bit" % len(chain))
    print("Chain order  : %s -> %s -> %s"
          % (args.si, " -> ".join(c[1].strip() for c in chain), args.so))
    print("Written      : %s" % args.dst)


if __name__ == "__main__":
    main()
