`timescale 1ns/1ps
module cpu_tb;
  logic clk = 0, rst_n = 0;
  logic [7:0] imem_data = 8'h00;
  logic [7:0] pc;
  cpu dut (.clk(clk), .rst_n(rst_n), .imem_data(imem_data), .pc(pc));
  always #5 clk = ~clk;
  initial begin
    $dumpfile("cpu_tb.vcd");
    $dumpvars(0, cpu_tb);
    #12 rst_n = 1;
    repeat (12) @(posedge clk);
    imem_data = 8'hFF;
    repeat (8) @(posedge clk);
    $finish;
  end
endmodule
