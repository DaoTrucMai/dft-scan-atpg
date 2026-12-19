//===========================================================================
// Scan chain integrity test (flush test)
//
// Verifies that the scan chain is a working shift register, independently of
// the functional logic. scan_enable is held high for the whole run, so every
// flip-flop takes its SI input and ignores D. The combinational logic is
// therefore never exercised and its inputs can be left unconnected.
//
// A 0011 pattern is pushed in and the output is compared against the same
// pattern delayed by CHAIN_LENGTH cycles.
//
// Why 0011 rather than 0101: as the stream passes through a cell, 0011 makes
// it see all four transitions - 0->0, 0->1, 1->1, 1->0. With 0101 a cell
// never holds a value across two cycles, so hold faults would be missed.
//
// What this test catches:   broken chain, mis-stitched chain, stuck nets on
//                           the chain, and a wrong chain length (the output
//                           delay would not match CHAIN_LENGTH).
// What it does NOT catch:   anything on the capture path or in the
//                           combinational logic. Run it first all the same -
//                           if the chain is broken, every ATPG pattern fails
//                           and none of the failures mean anything.
//
// Build:
//   iverilog -DS27  -o sim/chain_s27.vvp  netlist/s27_scan.v  tech/stdcells.v sim/tb_chain.v
//   iverilog -DS344 -o sim/chain_s344.vvp netlist/s344_scan.v tech/stdcells.v sim/tb_chain.v
//===========================================================================

`timescale 1ns/1ps

`ifdef S27
  `define CHAIN_LEN  3
  `define DESIGN     "s27"
  `define VCD_FILE   "sim/chain_s27.vcd"
`else
  `define CHAIN_LEN  15
  `define DESIGN     "s344"
  `define VCD_FILE   "sim/chain_s344.vcd"
`endif

module tb_chain;

  parameter CHAIN_LENGTH = `CHAIN_LEN;
  parameter EXTRA_BITS   = 16;            // bits checked after the chain fills
  parameter TOTAL_BITS   = CHAIN_LENGTH + EXTRA_BITS;

  reg  CK, scan_enable, scan_in;
  wire scan_out;

  //-------------------------------------------------------------------------
  // Device under test.
  //
  // Only the clock, the three scan ports and the supply pins are connected.
  // The functional inputs are deliberately left unconnected: with
  // scan_enable high no flip-flop reads its D pin, so the X values they
  // produce cannot reach the chain.
  //
  // An asynchronous reset, where the design has one, must be tied to its
  // inactive level. If a reset can fire during shift it wipes the chain -
  // this is one of the standard scan DRC rules.
  //-------------------------------------------------------------------------
`ifdef S27
  s27 dut (
      .GND(1'b0), .VDD(1'b1),
      .CK(CK),
      .reset(1'b0),                       // held inactive during shift
      .scan_in(scan_in), .scan_enable(scan_enable), .scan_out(scan_out)
  );
`else
  s344 dut (
      .GND(1'b0), .VDD(1'b1),
      .CK(CK),
      .scan_in(scan_in), .scan_enable(scan_enable), .scan_out(scan_out)
  );
`endif

  // 10 ns clock
  initial CK = 1'b0;
  always #5 CK = ~CK;

  // Bit i of the flush pattern: 0,0,1,1,0,0,1,1,...
  function pattern_bit;
    input integer i;
    begin
      pattern_bit = (i / 2) % 2;
    end
  endfunction

  integer i;
  integer errors;
  integer checked;
  reg     expected;

  initial begin
    $dumpfile(`VCD_FILE);
    $dumpvars(0, tb_chain);

    errors  = 0;
    checked = 0;

    // Shift mode for the entire test - never leave it.
    scan_enable = 1'b1;
    scan_in     = 1'b0;

    $display("");
    $display("Scan chain integrity test - design %s, chain length %0d",
             `DESIGN, CHAIN_LENGTH);
    $display("Flush pattern 0011, %0d bits pushed, %0d bits checked",
             TOTAL_BITS, EXTRA_BITS + 1);
    $display("");
    $display("  cycle | in | out | expected |");
    $display("  ------+----+-----+----------+--------");

    for (i = 0; i < TOTAL_BITS; i = i + 1) begin
      scan_in = pattern_bit(i);
      @(posedge CK);
      #1;

      // After the edge of cycle i the chain holds pattern bits i down to
      // i-CHAIN_LENGTH+1, so scan_out carries bit (i - CHAIN_LENGTH + 1).
      // Before the chain is full the output is still whatever the cells
      // powered up with, so checking only starts once it is.
      if (i >= CHAIN_LENGTH - 1) begin
        expected = pattern_bit(i - CHAIN_LENGTH + 1);
        checked  = checked + 1;
        if (scan_out !== expected) begin
          errors = errors + 1;
          $display("  %5d |  %b |  %b  |    %b     |  MISMATCH",
                   i, scan_in, scan_out, expected);
        end
        else begin
          $display("  %5d |  %b |  %b  |    %b     |  ok",
                   i, scan_in, scan_out, expected);
        end
      end
      else begin
        $display("  %5d |  %b |  %b  |    -     |  filling",
                 i, scan_in, scan_out);
      end
    end

    $display("");
    $display("Bits checked : %0d", checked);
    $display("Mismatches   : %0d", errors);
    if (errors == 0)
      $display("RESULT: PASS - chain shifts correctly, length %0d confirmed",
               CHAIN_LENGTH);
    else
      $display("RESULT: FAIL - %0d mismatches. A wrong output delay usually means a flip-flop is outside the chain.", errors);
    $display("");
    $finish;
  end

endmodule
