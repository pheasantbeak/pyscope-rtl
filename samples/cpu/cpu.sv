module cpu (
  input  logic       clk,
  input  logic       rst_n,
  input  logic [7:0] imem_data,
  output logic [7:0] pc
);
  logic       ir_load, pc_inc;
  logic [7:0] op;
  control  u_ctrl (.clk(clk), .rst_n(rst_n), .op(op),
                   .ir_load(ir_load), .pc_inc(pc_inc));
  datapath u_dp   (.clk(clk), .rst_n(rst_n), .ir_load(ir_load),
                   .pc_inc(pc_inc), .imem_data(imem_data), .op(op), .pc(pc));
endmodule
