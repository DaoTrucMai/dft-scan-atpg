`timescale 1ns/1ps

module tb_s27_scan;

  reg  CK, reset;
  reg  G0, G1, G2, G3;
  reg  scan_in, scan_enable;
  wire G17, scan_out;

  s27 dut (
    .GND(1'b0), .VDD(1'b1),
    .CK(CK), .reset(reset),
    .G0(G0), .G1(G1), .G2(G2), .G3(G3), .G17(G17),
    .scan_in(scan_in), .scan_enable(scan_enable), .scan_out(scan_out)
  );

  initial CK = 1'b0;
  always #5 CK = ~CK;

  integer   k;
  reg [2:0] shifted_out;
  reg [2:0] captured;

  task shift_in_bit(input b);
    begin
      scan_enable = 1'b1;
      scan_in = b;
      @(posedge CK);
      #1;
      $display("   shift in %b  ->  (G5,G6,G7) = %b%b%b",
               b, dut.G5, dut.G6, dut.G7);
    end
  endtask

  initial begin
    $dumpfile("sim/s27_scan.vcd");
    $dumpvars(0, tb_s27_scan);

    reset = 1'b1; scan_enable = 1'b0; scan_in = 1'b0;
    {G0,G1,G2,G3} = 4'b0000;
    @(negedge CK); @(negedge CK);
    reset = 1'b0;
    @(negedge CK);

    $display("");
    $display("=== SHIFT: nap trang thai 110 ===");
    shift_in_bit(1'b0);   // bit nay se thanh G7
    shift_in_bit(1'b1);   // bit nay se thanh G6
    shift_in_bit(1'b1);   // bit nay se thanh G5
    $display("");
    $display("Trang thai da nap: (G5,G6,G7) = %b%b%b",
             dut.G5, dut.G6, dut.G7);

    $display("");
    $display("=== CAPTURE: SE=0, G0..G3 = 1010, mot xung clock ===");
    @(negedge CK);
    scan_enable = 1'b0;
    {G0,G1,G2,G3} = 4'b1010;
    @(posedge CK);
    #1;
    captured = {dut.G5, dut.G6, dut.G7};
    $display("   sau edge: (G5,G6,G7) = %b   G17 = %b", captured, G17);

    $display("");
    $display("=== SHIFT OUT: dich ket qua capture ra ngoai ===");
    @(negedge CK);
    scan_enable = 1'b1;
    scan_in = 1'b0;
    for (k = 0; k < 3; k = k + 1) begin
      #1;
      shifted_out[k] = scan_out;
      $display("   bit %0d: scan_out = %b", k, scan_out);
      @(posedge CK);
    end

    $display("");
    $display("Capture duoc  (G5,G6,G7) = %b", captured);
    $display("Dich ra duoc  (G5,G6,G7) = %b", shifted_out);
    if (shifted_out === captured)
      $display("KET QUA: PASS - scan chain dich dung du lieu capture");
    else
      $display("KET QUA: FAIL");
    $display("");
    $finish;
  end

endmodule
