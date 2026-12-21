module control import cpu_pkg::*; (
  input  logic       clk,
  input  logic       rst_n,
  input  logic [7:0] op,
  output logic       ir_load,
  output logic       pc_inc
);
  state_t state, next_state;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) state <= FETCH;
    else        state <= next_state;
  end
  always_comb begin
    next_state = state;
    ir_load = 1'b0;
    pc_inc  = 1'b0;
    case (state)
      FETCH:     begin next_state = DECODE;    ir_load = 1'b1; end
      DECODE:    next_state = EXECUTE;
      EXECUTE:   if (op == OP_HLT) next_state = HALT;
                 else              next_state = WRITEBACK;
      WRITEBACK: begin next_state = FETCH;     pc_inc = 1'b1; end
      HALT:      next_state = HALT;
      default:   next_state = FETCH;
    endcase
  end
endmodule
