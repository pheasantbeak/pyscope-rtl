module leaf (input logic [7:0] a, output logic [7:0] y);
  assign y = a ^ 8'hA5;
endmodule
module mid (input logic clk, input logic [7:0] a, output logic [7:0] y);
  logic [7:0] r, s;
  leaf u_leaf (.a(r), .y(s));
  always_ff @(posedge clk) r <= a;
  assign y = s;
endmodule
module hier_top (input logic clk, input logic [7:0] a, output logic [7:0] y);
  mid u_mid (.clk(clk), .a(a), .y(y));
endmodule
