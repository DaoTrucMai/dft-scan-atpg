# Scan Insertion and Fault Coverage Analysis on ISCAS'89 `s27`

A complete, reproducible DFT flow built entirely with open-source tools:
RTL → synthesis → scan chain insertion → scan verification → stuck-at fault
coverage measurement.

No commercial EDA licence and no hardware were used.

---

## Results

| Metric | Value |
|---|---|
| Nets / stuck-at faults | 17 / 34 |
| States reachable from reset | 6 of 8 |
| Coverage — single-cycle, primary output only | **28/34 = 82.35 %** |
| Coverage — full scan | **34/34 = 100.00 %** |
| Scan patterns required for 100 % | **6** |
| Faults missed without scan | `G2`, `G10`, `G13` (SA0 and SA1 each) |

Coverage as patterns accumulate:

| Patterns | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Coverage | 44.1 % | 79.4 % | 88.2 % | 94.1 % | 97.1 % | **100 %** |

The first pattern alone detects 15 of 34 faults. The last three patterns add
one or two faults each — the classic ATPG diminishing-returns curve.

---

## Why this project exists

A scan chain that merely shifts data proves nothing. The question a DFT
engineer actually has to answer is *how much testability did the scan
hardware buy, and at what cost*. This project answers that with measured
numbers on a design small enough to verify every claim by hand.

---

## Background: the concepts used here

### Controllability and observability

A manufactured chip can only be driven through its input pins and watched
through its output pins. `s27` has four input pins (`G0`–`G3`) and exactly
**one** output pin (`G17`). Every other net is buried in silicon.

Internal flip-flops are therefore hard to reach:

* You cannot load a chosen value into them — you can only apply input
  sequences and hope the state machine walks where you want.
* You cannot read them — their contents only become visible if they happen
  to propagate to `G17`.

These two limitations are called poor **controllability** and poor
**observability**, and they are what scan exists to fix.

### Stuck-at fault model

Real manufacturing defects are endlessly varied: shorts to ground or supply,
broken wires, transistors that will not switch. Modelling all of them is
impossible, so the industry uses a deliberate abstraction: assume a single
net is permanently tied to 0 (**SA0**) or to 1 (**SA1**).

Each net yields two faults, so `s27`'s 17 nets give **34 faults**. The model
is a simplification, justified by decades of practice showing that patterns
catching stuck-at faults also catch most real defects.

### What "detecting a fault" requires

A test vector detects a fault only if two conditions hold simultaneously:

1. **Activation** — the vector must drive the faulty net to the *opposite*
   of its stuck value. Testing SA1 requires the good circuit to produce 0 on
   that net; otherwise good and faulty behave identically and the vector
   teaches nothing.
2. **Propagation** — the resulting difference must reach an observable
   output without being masked by any gate along the way.

Worked example — fault `G12/SA0`, vector `G0..G3 = 0001`, state `000`:

| Net | Good | Faulty | |
|---|---|---|---|
| G12 | 1 | 0 | activated |
| G15 | 1 | 0 | difference propagates |
| G9 | 0 | 1 | |
| G11 | 1 | 0 | |
| **G17** | **0** | **1** | observable — fault detected |

### Full scan turns a sequential circuit into a combinational one

When every flip-flop sits in a scan chain:

* Each flip-flop **output** becomes a **pseudo-primary input (PPI)** — you
  load it by shifting, so it behaves like an extra input pin.
* Each flip-flop **input** becomes a **pseudo-primary output (PPO)** — you
  read it by shifting out after capture, so it behaves like an extra output
  pin.

The feedback loop disappears and ATPG becomes a single-cycle combinational
problem instead of a multi-cycle state-space search. For `s27`:

```
            PI  G0..G3  (4)  ─┐
                              ├─►  combinational logic  ─►  PO   G17          (1)
  PPI  G5, G6, G7 (3)  ─┘        (10 gates, no loops)   ─►  PPO  G10,G11,G13  (3)
```

Seven inputs, four observable outputs, `2^7 = 128` input combinations — small
enough to enumerate exhaustively, which is what makes `s27` an ideal design
for verifying a fault simulator against exact answers.

### The scan cell

A scan flip-flop is an ordinary flip-flop with a multiplexer on its data
input. From the Nangate library:

```
DFFR_X1   next_state : "D"
SDFFR_X1  next_state : "((SE * SI) + (D * !SE))"
```

```
   D  ──►┐
         │ mux ──► flip-flop ──► Q ──► combinational logic
   SI ──►┘                        └──► SI of next flip-flop
          ▲
         SE
```

* `SE = 1` → the cell takes **SI**. This is the **control** path: you shift
  in whatever state you want.
* `SE = 0` → the cell takes **D**. This is the **observe** path: the cell
  captures whatever the combinational logic produced.

The same flip-flop therefore acts as a control point (on its `Q` net) and an
observe point (on its `D` net), at different moments of the same pattern.

### One scan pattern

```
  cycle   1     2     3     4      5     6     7
  SE    ─────── 1 ───────┐  0  ┌─────── 1 ───────
                         └─────┘
  phase │◄── shift in ──►│cap │◄── shift out ──►│
```

1. `SE = 1`, three clocks — shift three bits in; the state is now exactly
   what you chose.
2. `SE = 0`, apply values to `G0`–`G3`, one clock — the logic result is
   captured into the flip-flops. `G17` is sampled at the pin.
3. `SE = 1`, three clocks — shift the captured values out and read them.
   In practice the next pattern shifts in during these same cycles.

---

## The design

`s27` is the smallest circuit in the ISCAS'89 benchmark suite: 4 inputs,
1 output, 3 D flip-flops, 10 gates.

Net roles (note that `G4` does not exist — ISCAS node numbers are arbitrary
identifiers inherited from the original 1989 netlist, not a naming scheme):

| Role | Nets | Count |
|---|---|---|
| Primary inputs (PI) | `G0`, `G1`, `G2`, `G3` | 4 |
| Flip-flop outputs (PPI) | `G5`, `G6`, `G7` | 3 |
| Flip-flop inputs (PPO) | `G10`, `G11`, `G13` | 3 |
| Internal combinational | `G8`, `G9`, `G12`, `G14`, `G15`, `G16` | 6 |
| Primary output (PO) | `G17` | 1 |

Logic equations:

```
G14 = NOT  G0
G8  = AND  (G14, G6)
G12 = NOR  (G1, G7)
G13 = NOR  (G2, G12)
G15 = OR   (G12, G8)
G16 = OR   (G3, G8)
G9  = NAND (G16, G15)
G11 = NOR  (G5, G9)
G10 = NOR  (G14, G11)
G17 = NOT  G11
```

Flip-flops: `DFF_0 (D=G10, Q=G5)`, `DFF_1 (D=G11, Q=G6)`,
`DFF_2 (D=G13, Q=G7)`.

---

## Flow

```
  rtl/s27.v
      │  Yosys  +  Nangate Open Cell Library
      ▼
  netlist/s27_synth.v          15 cells, 3 × DFFR_X1
      │  scripts/scan_insert.py
      ▼
  netlist/s27_scan.v           3 × SDFFR_X1, 3-bit chain
      │  Icarus Verilog
      ▼
  scan shift/capture verified  (PASS)
      │  scripts/fault_sim.py
      ▼
  fault coverage               82.35 % → 100 %
```

### 1. Functional simulation and state reachability

Before any scan hardware was added, the RTL was simulated to characterise the
state space. Exhaustive breadth-first search from the reset state gives:

| State `(G5,G6,G7)` | Reachable | Shortest input sequence |
|---|---|---|
| `000` | yes | reset |
| `001` | yes | `0100` |
| `010` | yes | `0001` |
| `011` | yes | `0001 → 0100` |
| `100` | yes | `1000` |
| `101` | yes | `1100` |
| `110` | **no** | — |
| `111` | **no** | — |

Two of eight states can never be entered, and this follows directly from the
structure:

```
G5(next) = NOR(G14, G11)
G6(next) = G11
```

If `G11 = 1` then `G5(next) = 0`; if `G11 = 0` then `G6(next) = 0`. `G5` and
`G6` can therefore never both be 1, which rules out every `11x` state.

### 2. Synthesis

```
yosys -s scripts/synth.ys
```

Produces 15 standard cells:

| Cell | Count |
|---|---|
| `INV_X1` | 5 |
| `NOR2_X1` | 3 |
| `DFFR_X1` | 3 |
| `OR2_X1` | 1 |
| `AOI22_X1` | 1 |
| `AOI21_X1` | 1 |
| `AND2_X1` | 1 |

The three flip-flops map to `DFFR_X1` — ordinary cells with no scan path.

### 3. Scan chain insertion

`scripts/scan_insert.py` is a miniature scan-insertion tool. It parses the
gate-level netlist and performs the three operations a commercial tool
performs:

1. Replace each `DFFR_X1` with its scan equivalent `SDFFR_X1`.
2. Add `scan_in`, `scan_enable` and `scan_out` ports to the module.
3. Stitch the cells into a shift register — `scan_in` drives the `SI` pin of
   the first cell, and each cell's `Q` drives the `SI` pin of the next.

Resulting chain:

```
scan_in → DFF_0 (G5) → DFF_1 (G6) → DFF_2 (G7) → scan_out
```

### 4. Scan chain verification

`sim/tb_s27_scan.v` proves the chain works by loading state `110` — the state
the reachability analysis showed is **unreachable** in functional mode — in
three shift cycles:

```
=== SHIFT: load state 110 ===
   shift in 0  ->  (G5,G6,G7) = 000
   shift in 1  ->  (G5,G6,G7) = 100
   shift in 1  ->  (G5,G6,G7) = 110

=== CAPTURE: SE=0, G0..G3 = 1010, one clock ===
   after edge: (G5,G6,G7) = 100   G17 = 1

=== SHIFT OUT ===
   bits read: 1, 0, 0

RESULT: PASS - scan chain shifted the captured data correctly
```

This single test demonstrates the whole value proposition of scan: a state
that no functional input sequence can ever produce is loaded directly in
three cycles.

### 5. Fault simulation and coverage

`scripts/fault_sim.py` implements a stuck-at fault simulator:

* The circuit is described as data (a gate list), not hard-coded equations.
* Fault injection overrides the faulty net wherever it is read, modelling a
  stuck *net* rather than a stuck gate pin.
* A fault counts as detected if any of the 128 vectors makes at least one
  observed output differ between the good and faulty circuits.
* Two configurations share one engine, differing only in which outputs are
  observed and which states are allowed.

| Configuration | Observed outputs | Allowed states | Coverage |
|---|---|---|---|
| Full scan | `G17`, `G10`, `G11`, `G13` | all 8 | 34/34 = 100.00 % |
| Single-cycle, PO only | `G17` | 6 reachable | 28/34 = 82.35 % |

Patterns after greedy compaction:

| # | PI `G0G1G2G3` | PPI `G5G6G7` | New faults detected |
|---|---|---|---|
| 1 | 0000 | 010 | 15 |
| 2 | 1001 | 001 | 12 |
| 3 | 0000 | 000 | 3 |
| 4 | 0010 | 111 | 2 |
| 5 | 0001 | 000 | 1 |
| 6 | 0100 | 000 | 1 |

---

## Analysis: why exactly those six faults

The six faults missed without scan are `G2`, `G10` and `G13`, both polarities
of each. The reason is purely structural — it follows from the fanout of each
net:

| Net | Drives | Reaches `G17` in one cycle? |
|---|---|---|
| `G10` | `DFF_0.D` only | **no** |
| `G13` | `DFF_2.D` only | **no** |
| `G2` | `NOR2_3` only, which drives `G13` only | **no** |
| `G11` | `DFF_1.D`, **`NOT_1` (→ `G17`)**, `NOR2_0` | yes |

`G10` and `G13` feed nothing but a flip-flop data pin. A difference arriving
there is invisible at `G17` during that cycle, because `G17` is computed from
`G11` and the current state — not from `G10` or `G13`. `G10` and `G17` are in
fact *siblings*: both are computed from `G11`, so breaking one cannot affect
the other.

`G11` escapes this because it has a branch straight to `NOT_1` and therefore
to the output pin.

With scan, `G10`, `G11` and `G13` become PPOs and are read directly after
capture. No propagation is needed at all — the observation distance drops to
zero.

An independent check confirms the structural explanation: restricting the
allowed states from 8 to 6 costs **zero** additional faults. The entire loss
is observability, not controllability.

| Configuration | Coverage |
|---|---|
| Observe 4 points, all 8 states | 100.00 % |
| Observe 1 point, all 8 states | 82.35 % |
| Observe 1 point, 6 reachable states | 82.35 % |

---

## Limitations

These are stated explicitly because they bound what the numbers above mean.

* **Single-cycle detection, not sequential ATPG.** The 82.35 % figure
  measures what a one-capture-cycle test observing only `G17` can detect. It
  is *not* the coverage achievable by real sequential ATPG. A product-machine
  search confirms that all six "missed" faults are detectable without scan
  using **two-cycle** input sequences — for example `G10/SA1` is detected by
  `0000 → 0001`. What scan removes at this scale is the *cost of sequential
  test generation*, not testability in principle. The coverage gap becomes
  real at scale, where state-space search is computationally infeasible.
* **Net-level fault model.** Faults are placed on nets, giving 34. Production
  ATPG places faults on gate pins, so fanout stems and branches are counted
  separately. `G8`, `G11`, `G12` and `G14` all fan out in this design, so a
  pin-accurate fault list would be larger than 34.
* **No fault collapsing.** Equivalent faults (for example SA0 on an AND input
  and SA0 on its output) are not merged, as production tools do.
* **Greedy compaction.** The 6-pattern set is produced by greedy set cover
  and is not proven minimal.
* **Scale.** `s27` has three flip-flops. Problems that dominate real DFT work
  — multiple scan chains, chain balancing, clock-domain crossings and
  lock-up latches, scan DRC violations, test compression — cannot appear at
  this size.
* **Tooling.** Open-source tools were used throughout. Industrial flows use
  Synopsys TestMAX or Siemens Tessent, which differ in interface and
  capability even though the underlying concepts are the same.

---

## Repository layout

```
rtl/        s27.v                      ISCAS'89 benchmark source
netlist/    s27_synth.v                gate-level netlist after synthesis
            s27_scan.v                 netlist with scan chain inserted
tech/       NangateOpenCellLibrary_typical.lib
            stdcells.v                 Verilog simulation models
sim/        tb_s27.v                   functional testbench
            tb_s27_scan.v              scan shift/capture testbench
scripts/    synth.ys                   Yosys synthesis script
            scan_insert.py             scan chain insertion tool
            fault_sim.py               stuck-at fault simulator
docs/       README.md
```

## Reproducing

Requires [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build)
(provides Yosys, Icarus Verilog, GTKWave) and Python 3.

```bash
# synthesis
yosys -s scripts/synth.ys

# scan chain insertion
python3 scripts/scan_insert.py netlist/s27_synth.v netlist/s27_scan.v

# scan chain verification
iverilog -DTETRAMAX -o sim/s27_scan.vvp \
         netlist/s27_scan.v tech/stdcells.v sim/tb_s27_scan.v
vvp sim/s27_scan.vvp

# fault coverage
python3 scripts/fault_sim.py
```

`-DTETRAMAX` suppresses a harmless warning: the Nangate simulation models
contain SDF back-annotation logic that writes to the `RN` input port, which
Icarus Verilog reports as an input being coerced to inout.

## Next steps

* Move the fault model from nets to gate pins and add fault collapsing.
* Replace exhaustive enumeration with random pattern simulation — mandatory
  from the next benchmark upward, since `s344` already has `2^24` input
  combinations and `s5378` has `2^214`.
* Scale to larger ISCAS'89 designs to reach multiple chains, chain balancing
  and clock-domain handling.

## References

* ISCAS'89 benchmark suite
* [Nangate Open Cell Library](https://github.com/AUCOHL/Fault/tree/main/Tech/nangate)
* [Yosys](https://github.com/YosysHQ/yosys)
* [Icarus Verilog](https://github.com/steveicarus/iverilog)
