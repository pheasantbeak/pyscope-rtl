module cdc_demo (
  input  logic       src_clk,
  input  logic       dst_clk,
  input  logic       rst_n,
  input  logic       flag_in,
  input  logic [7:0] data_in,
  output logic       flag_out,
  output logic [7:0] data_out
);
  logic       flag_src;
  logic [7:0] count_src;
  always_ff @(posedge src_clk or negedge rst_n) begin
    if (!rst_n) begin flag_src <= 1'b0; count_src <= '0; end
    else begin flag_src <= flag_in; count_src <= data_in; end
  end
  logic flag_sync1, flag_sync2;
  always_ff @(posedge dst_clk or negedge rst_n) begin
    if (!rst_n) begin
      flag_sync1 <= 1'b0; flag_sync2 <= 1'b0; data_out <= '0;
    end else begin
      flag_sync1 <= flag_src;      // 2-flop synchronizer (recognised)
      flag_sync2 <= flag_sync1;
      data_out   <= count_src;     // multi-bit crossing (flagged)
    end
  end
  assign flag_out = flag_sync2;
endmodule
