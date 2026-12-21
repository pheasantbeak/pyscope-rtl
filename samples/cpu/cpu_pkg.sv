package cpu_pkg;
  typedef enum logic [2:0] {FETCH, DECODE, EXECUTE, WRITEBACK, HALT} state_t;
  localparam logic [7:0] OP_HLT = 8'hFF;
endpackage
