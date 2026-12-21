// 3-stage pipeline; `valid` flag travels only 2 stages (intentional bug demo)
module pipeline3 (
  input  logic        clk,
  input  logic        rst_n,
  input  logic [15:0] sample_in,
  input  logic        sample_valid,
  output logic [15:0] stamped,
  output logic        stamped_valid
);
  logic [15:0] stage1, stage2;
  logic        valid1;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      stage1 <= '0; stage2 <= '0; stamped <= '0;
      valid1 <= 1'b0; stamped_valid <= 1'b0;
    end else begin
      stage1        <= sample_in + 16'd1;
      stage2        <= stage1 + 16'd1;
      stamped       <= stage2 + 16'd1;
      valid1        <= sample_valid;
      stamped_valid <= valid1;
    end
  end
endmodule
