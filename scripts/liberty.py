#!/usr/bin/env python3
"""Read a Liberty file and evaluate the logic function of any cell.

The fault simulator needs two things per cell type:

  * which pin is the output, so the netlist connection can be identified;
  * the logic function, so the output value can be computed from the inputs.

Both are read from the Liberty file rather than hard-coded, so the tool works
with any library. Hard-coding the functions of 18 cells would be quicker, but
a single typo would produce wrong coverage numbers silently, and the table
would have to be rewritten for every new technology.

Grammar of the function strings. A survey of all 145 functions in the Nangate
library shows only four operators - & | ! ^ - and every binary operation is
fully parenthesised, for example "!(((C1 & C2) | B) | A)". That means
operator precedence never has to be resolved, and the grammar reduces to:

    expr := IDENT
          | '!' expr
          | '(' expr ')'
          | '(' expr OP expr ')'

Small enough for a recursive-descent parser, which keeps eval() out of the
code path - the function strings come from a file, and evaluating file
contents as source is a habit worth avoiding even when the file is trusted.
"""

import re
import sys


# --------------------------------------------------------------------------
# Reading the file
# --------------------------------------------------------------------------

def read_liberty(path):
    """Return {cell_name: {"out": pin, "ins": [pins], "func": expression}}.

    Cells with no combinational function on an output pin - flip-flops and
    latches - are reported separately: they are state elements, and the fault
    simulator treats them as chain boundaries rather than evaluating them.
    """
    text = open(path).read()
    combinational = {}
    sequential = []

    # Each cell block runs from "  cell (NAME) {" to the matching "  }" at the
    # same indentation. The Liberty files written by real tools are regular
    # enough for this; a production parser would track brace depth instead.
    for cell_match in re.finditer(r"^  cell \((\w+)\)\s*\{(.*?)^  \}",
                                  text, re.S | re.M):
        name, body = cell_match.group(1), cell_match.group(2)

        # A state element is marked by an ff() or latch() group. This test
        # has to come first: the Q pin of a flip-flop also carries a
        # "function" attribute, but it names the cell's internal state node
        # (IQ) rather than a function of the input pins. Classifying by pin
        # function alone silently turns every flip-flop into a combinational
        # cell whose function references a pin that does not exist.
        if re.search(r"^\s*(ff|latch)\s*\(", body, re.M):
            sequential.append(name)
            continue

        inputs, output, function = [], None, None
        for pin_match in re.finditer(r"^\tpin \((\w+)\)\s*\{(.*?)^\t\}",
                                     body, re.S | re.M):
            pin, pin_body = pin_match.group(1), pin_match.group(2)

            direction = re.search(r"direction\s*:\s*(\w+)", pin_body)
            if direction is None:
                continue

            if direction.group(1) == "input":
                inputs.append(pin)
            elif direction.group(1) == "output":
                func = re.search(r'function\s*:\s*"([^"]*)"', pin_body, re.S)
                # A cell can have several outputs - QN as well as Q on a
                # flip-flop. Keep the first one carrying a function.
                if func and output is None:
                    output = pin
                    function = " ".join(func.group(1).split())

        if output is not None:
            combinational[name] = {"out": output, "ins": inputs,
                                   "func": function}
        else:
            sequential.append(name)

    return combinational, sequential


# --------------------------------------------------------------------------
# Tokeniser
# --------------------------------------------------------------------------

def tokenise(expression):
    """Split a function string into identifiers, operators and brackets."""
    return re.findall(r"[A-Za-z_]\w*|[()!&|^]", expression)


# --------------------------------------------------------------------------
# Recursive-descent evaluator
# --------------------------------------------------------------------------

class _Parser(object):
    """Evaluates one function string against a dict of pin values.

    Values are plain 0/1 integers so that &, | and ^ map straight onto the
    Python operators of the same name. Only ! needs handling, as 1 - value.
    """

    def __init__(self, tokens, values):
        self.tokens = tokens
        self.pos = 0
        self.values = values

    def _peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _take(self, expected=None):
        token = self._peek()
        if token is None:
            raise ValueError("unexpected end of expression")
        if expected is not None and token != expected:
            raise ValueError("expected %r, found %r" % (expected, token))
        self.pos += 1
        return token

    def expr(self):
        token = self._peek()

        if token == "!":
            self._take("!")
            return 1 - self.expr()

        if token == "(":
            self._take("(")
            left = self.expr()
            nxt = self._peek()
            if nxt == ")":                 # plain grouping, e.g. !(!(X))
                self._take(")")
                return left
            op = self._take()              # one of & | ^
            right = self.expr()
            self._take(")")
            if op == "&":
                return left & right
            if op == "|":
                return left | right
            if op == "^":
                return left ^ right
            raise ValueError("unknown operator %r" % op)

        # otherwise an identifier - a pin name
        pin = self._take()
        if pin not in self.values:
            raise ValueError("no value supplied for pin %r" % pin)
        return self.values[pin]


def compile_function(function):
    """Turn a function string into a callable, once.

    evaluate() re-tokenises and re-parses on every call. A fault simulation
    makes millions of calls - s344 alone is 186 faults times hundreds of
    patterns times 62 cells - so the parsing cost dominates everything else.

    Parsing once into a tree of closures moves that work out of the inner
    loop. The returned callable takes a {pin: 0/1} dict and returns 0 or 1.
    """
    tokens = tokenise(function)
    cursor = [0]

    def build():
        token = tokens[cursor[0]]

        if token == "!":
            cursor[0] += 1
            inner = build()
            return lambda v: 1 - inner(v)

        if token == "(":
            cursor[0] += 1
            left = build()
            if tokens[cursor[0]] == ")":        # plain grouping
                cursor[0] += 1
                return left
            op = tokens[cursor[0]]
            cursor[0] += 1
            right = build()
            cursor[0] += 1                      # closing bracket
            if op == "&":
                return lambda v: left(v) & right(v)
            if op == "|":
                return lambda v: left(v) | right(v)
            if op == "^":
                return lambda v: left(v) ^ right(v)
            raise ValueError("unknown operator %r" % op)

        cursor[0] += 1
        return lambda v, pin=token: v[pin]

    tree = build()
    if cursor[0] != len(tokens):
        raise ValueError("trailing tokens in %r" % function)
    return tree


def evaluate(function, values):
    """Evaluate a Liberty function string. values maps pin name -> 0/1."""
    parser = _Parser(tokenise(function), values)
    result = parser.expr()
    if parser.pos != len(parser.tokens):
        raise ValueError("trailing tokens in %r" % function)
    return result


# --------------------------------------------------------------------------
# Self-test
# --------------------------------------------------------------------------

# Independent reference implementations for a few cells. If the parser and
# these disagree on any input combination, one of them is wrong - and they
# were written from different sources, so the disagreement is informative.
REFERENCE = {
    "INV_X1":    (["A"],                 lambda v: 1 - v["A"]),
    "AND2_X1":   (["A1", "A2"],          lambda v: v["A1"] & v["A2"]),
    "NAND2_X1":  (["A1", "A2"],          lambda v: 1 - (v["A1"] & v["A2"])),
    "NOR2_X1":   (["A1", "A2"],          lambda v: 1 - (v["A1"] | v["A2"])),
    "XOR2_X1":   (["A", "B"],            lambda v: v["A"] ^ v["B"]),
    "AOI21_X1":  (["A", "B1", "B2"],     lambda v: 1 - (v["A"] | (v["B1"] & v["B2"]))),
    "OAI21_X1":  (["A", "B1", "B2"],     lambda v: 1 - (v["A"] & (v["B1"] | v["B2"]))),
    "MUX2_X1":   (["A", "B", "S"],       lambda v: (v["S"] & v["B"]) | (v["A"] & (1 - v["S"]))),
    "AOI211_X1": (["A", "B", "C1", "C2"],lambda v: 1 - (((v["C1"] & v["C2"]) | v["B"]) | v["A"])),
}


def self_test(cells):
    from itertools import product
    failures = 0
    print("%-12s %-30s %s" % ("cell", "function from Liberty", "check"))
    print("-" * 70)
    for name, (pins, reference) in REFERENCE.items():
        spec = cells[name]
        bad = 0
        for combo in product([0, 1], repeat=len(pins)):
            values = dict(zip(pins, combo))
            if evaluate(spec["func"], values) != reference(values):
                bad += 1
        failures += bad
        print("%-12s %-30s %s"
              % (name, spec["func"],
                 "ok (%d rows)" % (2 ** len(pins)) if bad == 0
                 else "FAIL %d rows" % bad))
    return failures


def check_sequential(cells, sequential):
    """Every flip-flop must be classified as sequential, not combinational.

    The original self-test missed this: it only exercised cells already
    assumed to be combinational, so a flip-flop wrongly placed in that group
    would never have been looked at. A passing test only proves what it
    tests.
    """
    expected = [c for c in list(cells) + sequential
                if c.startswith("DFF") or c.startswith("SDFF")]
    wrong = [c for c in expected if c in cells]
    print("Flip-flop cells found       : %d" % len(expected))
    print("Wrongly marked combinational: %d%s"
          % (len(wrong), ("  -> " + ", ".join(wrong)) if wrong else ""))
    return len(wrong)


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 \
        else "tech/NangateOpenCellLibrary_typical.lib"
    cells, sequential = read_liberty(path)

    print("Combinational cells read : %d" % len(cells))
    print("Sequential cells (skipped): %d  -> %s"
          % (len(sequential), ", ".join(sorted(sequential)[:6]) + " ..."))
    print()
    bad = self_test(cells)
    print()
    bad += check_sequential(cells, sequential)
    print()
    print("Total problems: %d" % bad)
    sys.exit(1 if bad else 0)
