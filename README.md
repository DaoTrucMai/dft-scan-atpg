# Scan Insertion and Stuck-At Fault Coverage on ISCAS'89 Benchmarks

A design-for-test flow built from scratch with open-source tools only: no
commercial EDA licence, no hardware. RTL is synthesised to a gate-level
netlist, full scan is inserted, the scan chain is verified by simulation, and
stuck-at fault coverage is measured by a fault simulator written for this
project.

Two circuits are complete: **s27** (3 flip-flops) and **s344** (15
flip-flops). The second was not chosen for size alone. Moving from three
flip-flops to fifteen broke the tooling in six separate ways, each of which is
documented below, because those failures are the part of the project worth
reading.

---

## Results

| | s27 | s344 |
|---|---|---|
| Primary inputs / outputs | 4 / 1 | 9 / 11 |
| Flip-flops | 3 | 15 |
| Cells after synthesis | 15 | 75 |
| Distinct cell types | 7 | 18 |
| Combinational cells in the cut model | 12 | 69 |
| Fault sites (nets) | 20 | 93 |
| Stuck-at faults | 40 | 186 |
| Vector strategy | exhaustive, 128 | random |
| Vectors simulated | 128 | 140 |
| Vectors that detected something new | 10 | 20 |
| **Fault coverage** (detected / all) | **80.00 %** | **100.00 %** |
| **Test coverage** (detected / testable) | **100 %** | **100 %** |
| Undetected faults | 8 | 0 |

### Why s27 stops at 80 % and s344 reaches 100 %

The eight faults s27 never detects are not a weakness of the patterns. They
are all on one structure:

```
reset/SA0   reset/SA1
_00_/SA0    _00_/SA1
_01_/SA0    _01_/SA1
_02_/SA0    _02_/SA1
```

`_00_`, `_01_` and `_02_` are the outputs of the three inverters that drive
the active-low reset pins of the flip-flops. A fault there can only reach the
`RN` pin of a flip-flop, and a capture-mode pattern never observes that pin.
No vector exists that detects these faults, so they are **untestable**, not
missed.

s344 has no reset pin at all. Its RTL flip-flop model is `dff (CK, Q, D)`,
which synthesises to `DFF_X1` rather than `DFFR_X1`, so there is no reset tree
and no untestable structure. The whole coverage difference between the two
designs traces back to that single line of RTL.

This is exactly why industry reports both numbers. Fault coverage divides by
every fault in the list; test coverage divides only by the faults that can in
principle be detected. Quoting 80 % for s27 without saying that its test
coverage is 100 % would misrepresent the design.

### Coverage versus pattern count

| | s27 | s344 |
|---|---|---|
| Coverage after 1 pattern | 30.0 % | 38.7 % |
| Patterns to reach 90 % of the final figure | 65 | 14 |
| Patterns to reach the final figure | 77 | 140 |
| Patterns that were useful | 10 of 128 | 20 of 140 |

Both curves rise steeply and then flatten. On s344, 120 of the 140 vectors
applied detected nothing new: random patterns catch the easy faults almost
immediately and then waste effort. This is the economic argument for ATPG,
which targets each remaining fault deliberately instead of sampling.

---

## Background

### Stuck-at faults

The stuck-at model represents a manufacturing defect as a net permanently
held at 0 (SA0) or 1 (SA1). Every net gives two faults, so a circuit with
93 nets has 186 faults.

Detecting a fault requires two things at once:

1. **Activation** — drive the faulty net to the opposite value, so the good
   and faulty circuits differ at that point.
2. **Propagation** — set the surrounding logic so the difference travels to
   somewhere observable, without being masked along the way.

Masking is the usual reason a pattern fails. If a difference arrives at an
OR gate whose other input is 1, the output is 1 either way and the difference
dies there.

### Why scan is needed

Without scan, a flip-flop's state is reachable only by driving the circuit
through a sequence of cycles from reset, and its value is visible only if it
eventually propagates to an output. Both are hard, and test generation
becomes a sequential search problem.

Full scan replaces every flip-flop with a scan flip-flop containing a
multiplexer on its data input. A global `scan_enable` selects between the
functional input `D` and the scan input `SI`. With `scan_enable` high, all
flip-flops form one long shift register, so any state can be loaded in and any
captured state can be shifted out.

### The cut model

Once every flip-flop is controllable and observable, the sequential problem
collapses into a combinational one. Each flip-flop is cut in two:

- its `Q` output becomes a **pseudo-primary input** (PPI) that the simulator
  may set freely
- its `D` input becomes a **pseudo-primary output** (PPO) that the simulator
  may observe

Cutting also removes every feedback loop, which is what makes a simple
topological evaluation possible.

For s344 the model has 9 primary inputs plus 15 PPIs as controllable points,
and 11 primary outputs plus 15 PPOs as observable points.

---

## Flow

```
rtl/s344.v
    |
    |  yosys -- scripts/synth_s344.ys
    v
netlist/s344_synth.v          75 cells, 15 DFF_X1
    |
    |  python3 scripts/scan_insert.py
    v
netlist/s344_scan.v           15 SDFF_X1, 15-bit chain, +3 ports
    |
    +-- iverilog + sim/tb_chain.v        chain integrity test (must pass first)
    |
    |  python3 scripts/fault_sim.py
    v
186 / 186 faults detected, 100.00 % coverage
```

The chain integrity test comes before fault simulation on purpose. If the
chain is broken, every fault pattern fails and none of the failures mean
anything.

---

## Repository layout

```
rtl/        s27.v  s344.v  s5378.v          ISCAS'89 benchmark sources
tech/       NangateOpenCellLibrary_typical.lib   cell functions and timing
            stdcells.v                      Verilog models of the same cells
scripts/    synth.ys  synth_s344.ys         Yosys synthesis scripts
            scan_insert.py                  scan replacement and stitching
            liberty.py                      Liberty parser, function compiler
            netlist.py                      netlist parser, cut model, ordering
            simulate.py                     combinational simulator
            fault_sim.py                    fault list, patterns, coverage
sim/        tb_s27_scan.v                   functional and scan test for s27
            tb_chain.v                      chain integrity test, any design
netlist/    *_synth.v  *_scan.v             generated, committed deliberately
```

Generated netlists are committed rather than ignored, so the measured numbers
can be checked without running synthesis.

### What each file does

**`scripts/synth.ys`, `scripts/synth_s344.ys`** — Yosys scripts. They read the
RTL, run generic synthesis with `-flatten` so the separate `dff` module is
dissolved and its flip-flops become mappable, map flip-flops to library cells
with `dfflibmap`, map combinational logic with `abc`, remove dangling logic
with `opt_clean`, and write a gate-level netlist.

**`scripts/scan_insert.py`** — Replaces each flip-flop with its scan
equivalent, adds the `scan_in`, `scan_enable` and `scan_out` ports, and
stitches the chain by connecting each cell's `SI` to the previous cell's `Q`.
It holds a table of eight non-scan to scan cell pairs rather than a single
hardcoded name, and a single regular-expression pass with the alternatives
sorted longest-first prevents `DFF_X1` from matching inside `SDFF_X1`.

**`scripts/liberty.py`** — Reads the Liberty library and returns, for every
combinational cell, its output pin, input pins and Boolean function, plus a
list of the sequential cells. The function strings are parsed by a small
hand-written recursive-descent parser rather than `eval`. `compile_function`
turns a function string into a tree of closures once, because fault simulation
evaluates it millions of times. Two self-tests run from the command line: nine
reference cells are checked against independently written lambdas over all
input combinations, and every flip-flop cell must come out classified as
sequential.

**`scripts/netlist.py`** — Parses a gate-level netlist into ports, cell
instances and nets, flattens `assign` chains so aliased nets resolve to one
canonical name, builds the cut model (PI, PPI, PO, PPO), inserts a derived
inverter for every flip-flop whose `QN` output is read, and orders the
combinational cells topologically with Kahn's algorithm. If any net has no
driver the ordering raises an error naming it rather than producing a wrong
answer quietly.

**`scripts/simulate.py`** — The engine. `prepare` is called once and returns
the evaluation order with each cell's function compiled. `simulate` is called
once per good circuit and once per fault, and returns the value of every net
for one input vector. A stuck value is written where the net is *produced* and
never recomputed, which models a stuck wire; forcing it at every read would
model a stuck gate pin instead and would give a larger fault list.

**`scripts/fault_sim.py`** — Builds the fault list, generates vectors
(exhaustive when the space fits, random otherwise), and measures coverage. The
loop is pattern-major with a shrinking undetected set: for each pattern the
good circuit is simulated once, then only the faults still undetected are
re-simulated. The undetected set shrinks quickly, so later patterns are cheap,
and the coverage-versus-pattern curve falls out as a by-product.

**`sim/tb_chain.v`** — The chain integrity, or flush, test. It holds
`scan_enable` high for the whole run so every flip-flop ignores `D`, pushes a
repeating `0011` pattern into `scan_in`, and checks that `scan_out` reproduces
it delayed by exactly the chain length. `0011` is used rather than `0101`
because it exercises all four transitions, including the two hold cases; with
`0101` no cell ever holds a value across two cycles, so hold faults would be
missed. The test is independent of the functional logic, which is why the
functional inputs can be left unconnected.

---

## What broke when the flip-flop count went from 3 to 15

s27 is small enough that several mistakes stay invisible. Each of the
following was found by moving to s344, and each would have been found by a
larger design eventually.

**1. One flip-flop type is not enough.** `scan_insert.py` originally had
`DFFR_X1` written into it, because that is the only flip-flop s27 produces.
s344 produces `DFF_X1`, which has no reset pin, and the script silently
replaced nothing. The fix was a table of eight non-scan to scan pairs covering
the reset, set and reset-plus-set variants in both drive strengths.

**2. Alias chains must be flattened.** Yosys emits `assign` statements that
rename nets. s27 has 12 of them, s344 has 47. Resolving them to a canonical
name is not cosmetic: without it the connectivity graph breaks into
disconnected pieces, because two names for the same wire look like two wires.

**3. `QN` outputs are not free variables.** No flip-flop in s27 has its `QN`
output connected, so the first version of the parser ignored `QN` entirely.
Nine of the fifteen in s344 use it. Treating `QN` as a second pseudo-primary
input would be wrong, because the simulator could then set `Q = 1` and
`QN = 1` at the same time, which no real cell can do, and coverage would be
inflated. `QN` is modelled instead as a derived inverter driven by `Q`, which
keeps one free variable per flip-flop.

This condition was narrowed three times, once per design, which is itself the
lesson. The first version added the inverter when a combinational cell read
the net; then s344's `P0` to `P6` turned out to drive chip pins directly; then
s5378 turned out to have a flip-flop's `QN` feeding another flip-flop's `D`
with no gate in between. Rather than add a third clause, the rule was restated
from the other side: a net is read if it appears on any pin that is **not** a
driver, the drivers being a combinational cell's output pin and a flip-flop's
`Q` and `QN`. That framing covers all three designs with no special cases.

**4. Evaluation order starts to matter.** A netlist lists cells in no
particular order. In s27, zero cells read a net produced by a later cell, so
evaluating in file order happens to work. In s344, 16 do. Without a
topological sort the simulator reads stale values and produces wrong results
with no error at all. Kahn's algorithm fixes the order, and as a side effect
detects undriven nets and combinational loops.

**5. Exhaustive simulation stops being possible.** s27 has 4 primary inputs
and 3 flip-flops, so all 2^7 = 128 vectors can be applied and the coverage
figure is exact. s344 has 9 and 15, so the space is 2^24, about 16.7 million.
The tool switches to seeded random vectors above a threshold. This is the
point where a coverage number becomes a measurement with a method attached
rather than a complete enumeration.

**6. Manual inspection stops working.** A 3-bit scan chain can be checked by
reading the netlist. A 15-bit chain cannot, and a 160-bit chain certainly
cannot. This is why `tb_chain.v` exists and why it is written to be
independent of the design under test.

### A separate lesson about tests

While working on s344 the Liberty reader was found to be classifying all 16
flip-flop cells as combinational. A `DFF_X1` cell has a `function` attribute on
its `Q` pin whose value is `IQ`, the cell's internal state node rather than a
function of its input pins, and the reader was treating any pin with a
`function` attribute as combinational logic.

The nine-cell self-test passed throughout, because it only tested cells that
were already assumed to be combinational. A passing test proves only what it
checks. A second self-test was added asserting that every flip-flop in the
library is classified as sequential.

---

## Limitations

These are stated plainly because a portfolio project that overstates its
scope is worse than a smaller one that does not.

- **Faults are placed on nets, not gate pins.** Production ATPG places a stem
  fault plus one branch fault per destination on a fan-out net, so a
  pin-accurate fault list is larger than the one used here.
- **No ATPG.** Patterns are exhaustive or random. Nothing in this repository
  works backwards from a fault to a vector that detects it. Measuring coverage
  and generating patterns are different problems, and only the first is solved
  here.
- **Stuck-at only.** No transition-delay, path-delay or bridging faults, so
  nothing in this project addresses at-speed test.
- **One scan chain, one clock.** No chain balancing, no multiple clock
  domains, no test compression. A real design of this size would use many
  chains.
- **No scan DRC.** Checks such as proving that asynchronous resets are held
  inactive during shift are reasoned about but not automated.
- **No timing.** The Liberty file is read for cell functions only; its timing
  data is unused.

---

## Reproducing the results

Requires [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build)
(Yosys, Icarus Verilog, GTKWave) and Python 3.11 or later. No other packages.

```bash
# library reader self-test, expect "Total problems: 0"
python3 scripts/liberty.py tech/NangateOpenCellLibrary_typical.lib

# synthesis
yosys -q scripts/synth.ys                # s27  -> 15 cells
yosys -q scripts/synth_s344.ys           # s344 -> 75 cells

# scan insertion
python3 scripts/scan_insert.py netlist/s27_synth.v  netlist/s27_scan.v
python3 scripts/scan_insert.py netlist/s344_synth.v netlist/s344_scan.v

# chain integrity, must pass before anything else
iverilog -DTETRAMAX -DS344 -o sim/chain_s344.vvp \
         netlist/s344_scan.v tech/stdcells.v sim/tb_chain.v
vvp sim/chain_s344.vvp

# fault coverage
python3 scripts/fault_sim.py netlist/s27_scan.v            # 32/40,   80.00 %
python3 scripts/fault_sim.py netlist/s344_scan.v --patterns 2000   # 186/186, 100.00 %
```

Waveforms for the chain test can be inspected with
`gtkwave sim/chain_s344.vcd`. With the flip-flop `Q` nets added in chain
order, the shift appears as a diagonal staircase, each trace delayed one clock
from the one above it.

---

## Work in progress

**s5378** (179 flip-flops in the source, 160 after synthesis) is being brought
up next. It has already exposed two further parser gaps, both now fixed:
primary outputs that synthesis proved constant and emitted as
`assign net = 1'h1;`, and the ripple-counter structure described in point 3
above.

It is also the first design in this set where random patterns leave a residue
worth attacking: 93.81 % after 500 vectors, 99.33 % after 4 000, and 99.69 %
after 20 000, at which point five faults remain and 168 of the 20 000 vectors
had been useful. Random sampling cannot distinguish a fault that is merely
hard to reach from one that no vector can detect. A PODEM implementation is
planned to answer that question, since ATPG returns either a vector or a proof
that none exists, and the second result is the one random patterns can never
produce.
