// pc: program counter register. Resets to 0 and loads pc_next when en is high.

module pc
    import riscv_pkg::*;
(
    input  logic            clk,
    input  logic            reset,
    input  logic            en,         // low during a load-use stall
    input  logic [XLEN-1:0] pc_next,
    output logic [XLEN-1:0] pc_out
);

    always_ff @(posedge clk, posedge reset)
        if (reset)   pc_out <= '0;
        else if (en) pc_out <= pc_next;

endmodule
