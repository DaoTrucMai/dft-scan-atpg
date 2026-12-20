# Scan Insertion and Stuck-At Fault Coverage on ISCAS'89 Benchmarks

A design-for-test flow built from scratch with open-source tools only: no
commercial EDA licence, no hardware. RTL is synthesised to a gate-level
netlist, full scan is inserted, the scan chain is verified by simulation, and
stuck-at fault coverage is measured by a fault simulator written for this
project.

Three circuits are complete: **s27** (3 flip-flops), **s344** (15) and
**s5378** (160 after synthesis). They were done in that order on purpose.
Each step up broke the tooling in ways the smaller design had hidden, and
those failures are the part of this project worth reading.

---

## Results

| | s27 | s344 | s5378 |
|---|---|---|---|
| Primary inputs / outputs | 4 / 1 | 9 / 11 | 35 / 49 |
| Flip-flops in RTL | 3 | 15 | 179 |
| Flip-flops after synthesis | 3 | 15 | **160** |
| Cells after synthesis | 15 | 75 | 731 |
| Distinct cell types | 7 | 18 | 28 |
| `assign` statements to resolve | 12 | 47 | 1153 |
| Combinational cells in the cut model | 12 | 69 | 621 |
| Observation points (PO + PPO) | 4 | 26 | 209 |
| Fault sites (nets) | 20 | 93 | 816 |
| Stuck-at faults | 40 | 186 | 1632 |
| Vector strategy | exhaustive, 128 | random | random |
| Vectors simulated | 128 | 140 | 20 000 |
| Vectors that detected something new | 10 | 20 | 168 |
| **Fault coverage** | **80.00 %** | **100.00 %** | **99.69 %** |

The fault count follows directly from the model:

```
nets = combinational cells + primary inputs + PPIs (+ constant nets a cell reads)
s27   :  12 +  4 +   3 + 1 =  20   ->   40 faults
s344  :  69 +  9 +  15 + 0 =  93   ->  186 faults
s5378 : 621 + 35 + 160 + 0 = 816   -> 1632 faults
```

Every combinational cell produces exactly one net; primary inputs and PPIs are
the nets no cell produces. Primary outputs and PPOs add nothing, because each
is already some cell's output.

---

## The three designs miss coverage for three different reasons

This is the most useful thing in the project, and it is why three designs were
needed rather than one.

### s27 — the gap is structural

The eight undetected faults are all on one structure:

```
reset/SA0   reset/SA1
_00_/SA0    _00_/SA1
_01_/SA0    _01_/SA1
_02_/SA0    _02_/SA1
```

`_00_`, `_01_` and `_02_` are the outputs of the three inverters driving the
active-low reset pins of the flip-flops. A fault there can only reach an `RN`
pin, and a capture-mode pattern never observes that pin. **No vector exists**
that detects these faults. They are untestable, not missed, so s27's test
coverage is 32/32 = **100 %** even though its fault coverage is 80 %.

This is why industry reports both numbers. Quoting 80 % without saying that
test coverage is 100 % would misrepresent the design.

### s344 — nothing in the way

s344's RTL flip-flop is `dff (CK, Q, D)` with no reset pin, so it synthesises
to `DFF_X1` rather than `DFFR_X1`. There is no reset tree and no untestable
structure, and the design is small enough that random vectors reach every
fault quickly. 186 of 186, with 20 useful vectors.

The whole coverage difference between s27 and s344 traces back to one line of
RTL.

### s5378 — the gap is statistical, not structural

After 20 000 random vectors, five faults remained:

```
\DFF_122.Q/SA1   _0029_/SA0   _0077_/SA1   _0353_/SA1   n3138gat/SA0
```

None of them is tied to a constant, so none is untestable for the obvious
reason. A targeted experiment settled it: 50 000 further vectors from a
different seed, simulating only these five faults.

| Fault | First detected at vector |
|---|---|
| `_0029_` / SA0 | 1 723 |
| `\DFF_122.Q` / SA1 | 9 430 |
| `_0353_` / SA1 | 9 430 |
| `n3138gat` / SA0 | 26 692 |
| `_0077_` / SA1 | still undetected after 50 000 |

Four of the five are **testable but rare**. A random vector detects
`n3138gat/SA0` roughly once in 27 000 tries. So 99.69 % is not a ceiling —
it is where random sampling ran out of patience. Counting these four, at
least 1631 of 1632 faults are detectable, or **99.94 %**.

### What the five faults actually are, and why they are rare

Detecting a fault needs activation *and* propagation. The obvious guess is
that a rare fault is one that is hard to activate. Measuring says otherwise.
Activation probability below is the fraction of 20 000 random vectors that put
the faulty net at the value the fault would change.

| Fault | Site | Activation | Detection | Bottleneck |
|---|---|---|---|---|
| `_0029_/SA0` | `INV_X1` output | 50.3 % | 1 in 1 723 | propagation |
| `\DFF_122.Q/SA1` | flip-flop `Q`, a PPI | 49.7 % | 1 in 9 430 | propagation |
| `_0353_/SA1` | `OR4_X1` output | 6.5 % | 1 in 9 430 | propagation |
| `n3138gat/SA0` | `NOR3_X1` output, a PO | below sample resolution | 1 in 26 692 | **activation** |
| `_0077_/SA1` | `NAND3_X1` output | 12.4 % | none in 70 000 | propagation |

Four of the five are activated by a large share of all vectors — two of them
by half. They are rare because the difference, once created, almost never
reaches an observation point.

`n3138gat/SA0` is the one exception, and its structure settles it without any
measurement. The net is a primary output, so a difference on it is visible
immediately and propagation costs nothing. Detection rate therefore *equals*
activation rate: the `NOR3` output is 1 once in 26 692 vectors, which needs
all three of its inputs at 0 at once.

A 20 000-vector sample cannot measure that directly — it returns 0.00 % about
as often as not, which is why the script reports "never activated in this
sample" rather than inventing a rate from two or three hits. Reading an
estimate off a sample smaller than the event it is measuring is how a
plausible wrong number gets into a report.

### The bottleneck is side inputs, not the gate itself

Taking `_0353_/SA1` apart shows where propagation actually fails. The path is
one gate long: `_0353_` drives `AOI211_X1 _0908_`, whose output is
`\DFF_127.D`, an observation point. The cell computes
`!(((C1 & C2) | B) | A)` with `_0353_` on `C1`, so the difference survives only
if `C2` is 1 and both `A` and `B` are 0.

| Condition | Measured |
|---|---|
| activation: all four `OR4` inputs at 0 | 6.47 % |
| `C2 = 1` — `\DFF_126.Q`, a scan cell | 49.88 % |
| `A = 0` — `_0352_`, a `NOR3` of deeper logic | 3.28 % |
| `B = 0` — `_0355_`, an `OAI211` of deeper logic | 2.98 % |
| all three propagation conditions together | 0.04 % |
| **activation and propagation together** | **0.005 %** |

The wide `OR4` is not the problem. All four of its inputs are flip-flop `Q`
nets, freely loaded through the scan chain, so driving them all to 0 happens
once in sixteen vectors as theory predicts. What blocks detection is `A` and
`B`, the *side inputs* of the gate on the path. Neither is a scan cell; each
is the output of deeper logic that happens to sit at 0 only about 3 % of the
time, and both must do so at once.

That is the general shape of random-pattern resistance in a scan design. Full
scan makes every flip-flop output directly settable, so activation is usually
cheap. What stays expensive is the sensitising value on every side input along
the path to an observation point, because those are computed by logic rather
than loaded from the chain. This is also why the industrial remedy is test
point insertion rather than more patterns: an observe point placed near the
fault shortens the path, and the side inputs that were blocking it stop
mattering.

Two of the five are the same problem seen twice. `\DFF_122.Q` is an input of
`OR4_X1 _0905_` and `_0353_` is that gate's output, so both faults depend on
the same `AOI211` side inputs. Both were caught by the same vector, number
9 430.

`_0077_/SA1` is the hardest and the only one still unclassified. It activates
on 12 % of vectors, so the obstruction is entirely downstream, and 70 000
vectors have not found the combination.

### Coverage versus pattern count

| | s27 | s344 | s5378 |
|---|---|---|---|
| Coverage after 1 vector | 30.0 % | 38.7 % | 31.7 % |
| | | | 93.81 % after 500 |
| | | | 99.33 % after 4 000 |
| Final figure | 80.00 % | 100.00 % | 99.69 % after 20 000 |
| Useful vectors | 10 of 128 | 20 of 140 | **168 of 20 000** |

On s5378, 19 832 of 20 000 vectors detected nothing new: once a fault is
detected it is dropped from the list, so a vector counts as useful only if it
catches something not already caught. Keeping the 168 useful vectors and
discarding the rest gives identical coverage at **1/119 of the tester time**.
That is static compaction, and measuring the gap is the practical case for
ATPG.

---

## Synthesis removed 19 flip-flops, and that matters

s5378's RTL instantiates 179 flip-flops. The gate-level netlist has 160.
Running each optimisation pass alone locates the cause:

| Pass run alone | Flip-flops left | Removed |
|---|---|---|
| `opt_merge` | 163 | **16** |
| `opt_dff` | 178 | 1 |
| `opt_clean` | 179 | 0 |

`opt_merge` merges cells with identical inputs. Sixteen flip-flop pairs in
s5378 share the same `D` net and the same clock, so their `Q` outputs are
always equal and one copy is redundant. Iterating the full `opt` sequence
finds two more once the first merges expose them, reaching 160.

Here the merge is correct and saves area. In production it can be a serious
bug, because duplicated registers often exist deliberately:

- **Clock-domain-crossing synchronisers.** A two-flop synchroniser is two
  flip-flops in series, but duplicated synchronisers across parallel paths
  must stay separate. Merging reintroduces the metastability the structure
  exists to prevent.
- **Register duplication for timing.** Physical design duplicates a
  high-fanout register to split its load. A later merge undoes the fix.
- **Redundancy in safety-critical logic.** Lockstep and triple-modular-
  redundancy structures in automotive parts are duplicated on purpose. Merging
  them removes the redundancy an ISO 26262 argument depends on, silently.

The defence is `dont_touch` or `preserve` attributes on the registers that
must survive, and checking the flip-flop count after synthesis against the
expected count. For DFT specifically the effect is direct: a merged flip-flop
is one fewer scan cell, so the chain is shorter and the netlist no longer
matches the DFT plan.

---

## Background

### Stuck-at faults

The stuck-at model represents a manufacturing defect as a net permanently held
at 0 (SA0) or 1 (SA1). Every net gives two faults.

Detecting a fault requires two things at once:

1. **Activation** — drive the faulty net to the opposite value, so the good
   and faulty circuits differ at that point.
2. **Propagation** — set the surrounding logic so the difference reaches
   somewhere observable without being masked.

Masking is the usual reason a pattern fails. A difference arriving at an OR
gate whose other input is 1 dies there, because the output is 1 either way.

### Why scan is needed

Without scan, a flip-flop's state is reachable only by driving the circuit
through a sequence of cycles from reset, and visible only if it eventually
propagates to an output. Test generation becomes a sequential search problem.

Full scan replaces every flip-flop with a scan flip-flop containing a
multiplexer on its data input. A global `scan_enable` selects between the
functional input `D` and the scan input `SI`. With `scan_enable` high, all
flip-flops form one shift register, so any state can be loaded and any
captured state shifted out.

### The cut model

Once every flip-flop is controllable and observable, the sequential problem
collapses into a combinational one. Each flip-flop is cut in two:

- its `Q` output becomes a **pseudo-primary input** (PPI) the simulator may
  set freely
- its `D` input becomes a **pseudo-primary output** (PPO) the simulator may
  observe

Cutting also removes every feedback loop, which is what makes a simple
topological evaluation possible. For s5378 the model has 35 + 160 = 195
controllable points and 49 + 160 = 209 observable points.

---

## Flow

```
rtl/s5378.v
    |
    |  yosys -- scripts/synth_s5378.ys
    v
netlist/s5378_synth.v         731 cells, 160 DFF_X1
    |
    |  python3 scripts/scan_insert.py
    v
netlist/s5378_scan.v          160 SDFF_X1, 160-bit chain, +3 ports
    |
    +-- iverilog + sim/tb_chain.v        chain integrity test, run this first
    |
    |  python3 scripts/fault_sim.py
    v
1627 / 1632 faults detected, 99.69 % coverage
```

The chain integrity test comes first on purpose. If the chain is broken, every
fault pattern fails and none of the failures mean anything.

---

## Repository layout

```
rtl/        s27.v  s344.v  s5378.v              ISCAS'89 benchmark sources
tech/       NangateOpenCellLibrary_typical.lib  cell functions and timing
            stdcells.v                          Verilog models of those cells
scripts/    synth.ys  synth_s344.ys  synth_s5378.ys   Yosys synthesis scripts
            scan_insert.py              scan replacement and stitching
            liberty.py                  Liberty parser, function compiler
            netlist.py                  netlist parser, cut model, ordering
            simulate.py                 combinational simulator
            fault_sim.py                fault list, patterns, coverage
            resistant.py                classifies the faults left over
sim/        tb_s27_scan.v               functional and scan test for s27
            tb_chain.v                  chain integrity test, any design
netlist/    *_synth.v  *_scan.v         generated, committed deliberately
```

Generated netlists are committed rather than ignored, so the measured numbers
can be checked without rerunning synthesis.

### What each file does

**`scripts/synth*.ys`** — Yosys scripts. They read the RTL, run generic
synthesis with `-flatten` so the separate `dff` module is dissolved and its
flip-flops become mappable, map flip-flops to library cells with `dfflibmap`,
map combinational logic with `abc`, remove dangling logic with `opt_clean`,
and write a gate-level netlist.

**`scripts/scan_insert.py`** — Replaces each flip-flop with its scan
equivalent, adds the `scan_in`, `scan_enable` and `scan_out` ports, and
stitches the chain by connecting each cell's `SI` to the previous cell's `Q`.
It holds a table of eight non-scan to scan cell pairs rather than one
hardcoded name, and a single regular-expression pass with the alternatives
sorted longest-first prevents `DFF_X1` from matching inside `SDFF_X1`.

**`scripts/liberty.py`** — Reads the Liberty library and returns, for every
combinational cell, its output pin, input pins and Boolean function, plus the
list of sequential cells. Function strings are parsed by a small hand-written
recursive-descent parser rather than `eval`. `compile_function` turns a
function string into a tree of closures once, because fault simulation
evaluates it millions of times. Two self-tests run from the command line: nine
reference cells are checked against independently written lambdas over all
input combinations, and every flip-flop in the library must come out
classified as sequential.

**`scripts/netlist.py`** — Parses a gate-level netlist into ports, cell
instances and nets; flattens `assign` chains so aliased nets resolve to one
canonical name; records nets that synthesis proved constant; builds the cut
model; inserts a derived inverter for every flip-flop whose `QN` output is
read; and orders the combinational cells topologically with Kahn's algorithm.
If a net has no driver the ordering raises an error naming it rather than
producing a wrong answer quietly.

**`scripts/simulate.py`** — The engine. `prepare` is called once and returns
the evaluation order with each cell's function compiled. `simulate` is called
once for the good circuit and once per fault, returning the value of every net
for one input vector. A stuck value is written where the net is *produced* and
never recomputed, which models a stuck wire; forcing it at every read would
model a stuck gate pin instead, and would give a larger fault list.

**`scripts/fault_sim.py`** — Builds the fault list, generates vectors
(exhaustive when the space fits, random otherwise), and measures coverage. The
loop is pattern-major with a shrinking undetected set: for each pattern the
good circuit is simulated once, then only the still-undetected faults are
re-simulated. The set shrinks quickly, so later patterns are cheap, and the
coverage-versus-pattern curve falls out as a by-product.

**`scripts/resistant.py`** — Classifies what a coverage run leaves behind. It
runs an ordinary pass, then fires a much larger number of fresh vectors from a
different seed at only the surviving faults, which is cheap because the list
is short. Every fault it catches is proven testable and its rarity reported as
a detection rate. Whatever still survives is the candidate list for ATPG. The
script is careful about what it claims: silence is not proof of redundancy,
only an absence of evidence, and the output says so.

**`sim/tb_chain.v`** — The chain integrity, or flush, test. It holds
`scan_enable` high throughout so every flip-flop ignores `D`, pushes a
repeating `0011` pattern into `scan_in`, and checks that `scan_out` reproduces
it delayed by exactly the chain length. `0011` is used rather than `0101`
because it exercises all four transitions including the two hold cases; with
`0101` no cell ever holds a value across two cycles, so hold faults would be
missed. The test is independent of the functional logic, which is why the
functional inputs can be left unconnected.

---

## What broke at each step up in size

Each of the following was found by moving to a larger design, and each would
have stayed hidden otherwise.

**1. One flip-flop type is not enough.** `scan_insert.py` originally had
`DFFR_X1` written into it, the only flip-flop s27 produces. s344 produces
`DFF_X1`, which has no reset pin, and the script silently replaced nothing.
Fixed with a table of eight non-scan to scan pairs covering the reset, set and
reset-plus-set variants in both drive strengths.

**2. Alias chains must be flattened.** Yosys emits `assign` statements that
rename nets: 12 in s27, 47 in s344, 1153 in s5378. Resolving them to a
canonical name is not cosmetic — without it the connectivity graph breaks into
disconnected pieces, because two names for one wire look like two wires.

**3. Nets that synthesis proved constant.** s5378 contains 44 statements of
the form `assign net = 1'h1;`. The alias regex matched only an identifier on
the right-hand side, so a literal left the net with no driver at all. Five of
these nets are primary outputs, so the simulator had no value to report at
those pins and the run stopped with a `KeyError`. They are now recorded as
tied values, exactly like GND.

**4. `QN` outputs are not free variables.** Treating `QN` as a second PPI
would let the simulator set `Q = 1` and `QN = 1` at once, which no real cell
can do, and coverage would be inflated. `QN` is modelled instead as a derived
inverter driven by `Q`, keeping one free variable per flip-flop. s27 uses no
`QN` at all, s344 uses 9, s5378 uses 50.

The condition deciding *which* `QN` nets need an inverter was narrowed three
times, once per design, and that is the real lesson:

- s27 — all three `QN` nets dangle, so the omission stayed invisible.
- s344 — `P7` feeds a cell, so "read by a combinational cell" was added; then
  `P0` to `P6` turned out to drive chip pins directly, so "is a primary
  output" followed.
- s5378 — `DFF_16.QN` drives `DFF_17.D` with no gate between them, a ripple
  counter stage, and a `D` pin is neither of those two things.

Rather than add a third clause, the rule was restated from the other side: a
net is read if it appears on any pin that is **not** a driver, the drivers
being a combinational cell's output pin and a flip-flop's `Q` and `QN`. That
framing covers all three designs with no special cases. Three fixes to one
condition means the condition was framed wrongly, not that it needed one more
exception.

**5. Evaluation order starts to matter.** A netlist lists cells in no
particular order. In s27, zero cells read a net produced by a later cell, so
file order happens to work. In s344, 16 do. Without a topological sort the
simulator reads stale values and produces wrong results with no error at all.
Kahn's algorithm fixes the order and, as a side effect, detects undriven nets
and combinational loops.

**6. Exhaustive simulation stops being possible.** s27 has 4 primary inputs
and 3 flip-flops, so all 2^7 = 128 vectors fit and the coverage figure is
exact. s344 has 9 and 15, a space of 2^24. s5378 has 35 and 160, a space of
2^195. Above a threshold the tool switches to seeded random vectors, and the
coverage number becomes a measurement with a method attached rather than a
complete enumeration.

**7. Manual inspection stops working.** A 3-bit scan chain can be checked by
reading the netlist. A 160-bit chain cannot. This is why `tb_chain.v` exists
and why it is written to be independent of the design under test.

### A separate lesson about tests

While working on s344 the Liberty reader was found to be classifying all 16
flip-flop cells as combinational. A `DFF_X1` cell has a `function` attribute on
its `Q` pin whose value is `IQ`, the cell's internal state node rather than a
function of its input pins, and the reader treated any pin with a `function`
attribute as combinational logic.

The nine-cell self-test passed throughout, because it only tested cells
already assumed to be combinational. **A passing test proves only what it
checks.** A second self-test was added asserting that every flip-flop in the
library is classified as sequential.

---

## Limitations

Stated plainly, because a portfolio project that overstates its scope is worse
than a smaller one that does not.

- **Faults are placed on nets, not gate pins.** Production ATPG places a stem
  fault plus one branch fault per destination on a fan-out net, so a
  pin-accurate list is larger. Commercial tools then apply fault collapsing,
  which shrinks it again. The two effects move in opposite directions, so this
  fault count is not directly comparable with a tool's.
- **No ATPG.** Patterns are exhaustive or random. Nothing here works backwards
  from a fault to a vector that detects it.
- **Stuck-at only.** No transition-delay, path-delay or bridging faults, so
  nothing here addresses at-speed test.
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
yosys -q scripts/synth.ys           # s27    ->  15 cells,   3 DFFR_X1
yosys -q scripts/synth_s344.ys      # s344   ->  75 cells,  15 DFF_X1
yosys -q scripts/synth_s5378.ys     # s5378  -> 731 cells, 160 DFF_X1

# scan insertion
python3 scripts/scan_insert.py netlist/s27_synth.v   netlist/s27_scan.v
python3 scripts/scan_insert.py netlist/s344_synth.v  netlist/s344_scan.v
python3 scripts/scan_insert.py netlist/s5378_synth.v netlist/s5378_scan.v

# chain integrity, must pass before anything else
iverilog -DTETRAMAX -DS344 -o sim/chain_s344.vvp \
         netlist/s344_scan.v tech/stdcells.v sim/tb_chain.v
vvp sim/chain_s344.vvp

# fault coverage
python3 scripts/fault_sim.py netlist/s27_scan.v                      #  32/40,    80.00 %
python3 scripts/fault_sim.py netlist/s344_scan.v  --patterns 2000    # 186/186,  100.00 %
python3 scripts/fault_sim.py netlist/s5378_scan.v --patterns 20000   # 1627/1632, 99.69 %
```

```bash
# classify the faults the coverage run could not detect
python3 scripts/resistant.py netlist/s5378_scan.v
```

The s5378 coverage run takes roughly two minutes, the classification run about
three. Together they reproduce every figure quoted above.

Waveforms for the chain test can be inspected with
`gtkwave sim/chain_s344.vcd`. With the flip-flop `Q` nets added in chain
order, the shift appears as a diagonal staircase, each trace delayed one clock
from the one above it.

---

## Next

A PODEM implementation, to replace random sampling for the faults it cannot
reach. The measurements above define what it has to beat: on s5378, random
vectors needed 20 000 patterns to reach 99.69 % and left one fault whose
testability is still unknown after 70 000. ATPG should reach the same coverage
in a fraction of the patterns and return a definite answer — a vector, or a
proof of redundancy — for the fault that random sampling cannot classify.

Also open: generalising `tb_chain.v` so the chain length comes from the
command line rather than a per-design `ifdef`, which currently stops the
160-bit chain from being verified; and deliberate fault injection on the scan
chain to confirm the integrity test detects each defect signature.
