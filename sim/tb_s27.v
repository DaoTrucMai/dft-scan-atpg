`timescale 1ns/1ps

module tb_s27;

  reg  CK, reset;
  reg  G0, G1, G2, G3;
  wire G17;

  // GND/VDD la tie pin, noi cung 0/1
  s27 dut (
    .GND   (1'b0),
    .VDD   (1'b1),
    .CK    (CK),
    .reset (reset),
    .G0    (G0),
    .G1    (G1),
    .G2    (G2),
    .G3    (G3),
    .G17   (G17)
  );

  // clock chu ky 10ns
  initial CK = 1'b0;
  always #5 CK = ~CK;

  integer   i;
  reg [3:0] vec;

  initial begin
    $dumpfile("sim/s27_func.vcd");
    $dumpvars(0, tb_s27);

    // reset bat dong bo, tich cuc muc cao
    reset = 1'b1;
    {G0, G1, G2, G3} = 4'b0000;
    @(negedge CK);
    @(negedge CK);
    reset = 1'b0;

    $display("");
    $display(" time | G0 G1 G2 G3 | G5 G6 G7 | G17");
    $display("------+-------------+----------+----");

    // quet het 16 to hop dau vao
    for (i = 0; i < 16; i = i + 1) begin
      @(negedge CK);
      vec = i[3:0];
      {G0, G1, G2, G3} = vec;
      @(posedge CK);
      #1;
      $display("%5t |  %b  %b  %b  %b |  %b  %b  %b |  %b",
               $time, G0, G1, G2, G3, dut.G5, dut.G6, dut.G7, G17);
    end

    @(negedge CK);
    $display("");
    $display("Functional simulation done.");
    $finish;
  end

endmodule
