module latch_demo (
  input  logic       en,
  input  logic [3:0] d,
  input  logic [1:0] sel,
  output logic [3:0] q_if,
  output logic [3:0] q_case
);
  always_comb begin
    if (en) q_if = d;              // no else: latch
  end
  always_comb begin
    case (sel)
      2'b00: q_case = d;
      2'b01: q_case = ~d;
      2'b10: q_case = d + 4'd1;
      // no default: latch
    endcase
  end
endmodule
