module datapath (
  input  logic       clk,
  input  logic       rst_n,
  input  logic       ir_load,
  input  logic       pc_inc,
  input  logic [7:0] imem_data,
  output logic [7:0] op,
  output logic [7:0] pc
);
  logic [7:0] ir;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      ir <= '0;
      pc <= '0;
    end else begin
      if (ir_load) ir <= imem_data;
      if (pc_inc)  pc <= pc + 8'd1;
    end
  end
  assign op = ir;
endmodule
