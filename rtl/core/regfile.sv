// regfile: 32 x 32-bit register file. Two asynchronous reads, one synchronous
// write, x0 hardwired to zero. Registers have no reset value.

module regfile
    import riscv_pkg::*;
(
    input  logic                  clk,
    input  logic                  reg_write,
    input  logic [REG_ADDR_W-1:0] rd,
    input  logic [XLEN-1:0]       write_data,
    input  logic [REG_ADDR_W-1:0] rs1,
    output logic [XLEN-1:0]       read_data1,
    input  logic [REG_ADDR_W-1:0] rs2,
    output logic [XLEN-1:0]       read_data2
);

    logic [XLEN-1:0] rf [NUM_REGS-1:0];

    // Synchronous write (x0 stays zero)
    always_ff @(posedge clk) begin
        if (reg_write && rd != '0)
            rf[rd] <= write_data;
    end

    // Asynchronous reads with write-first bypass: if a register is read in
    // the same cycle that WB writes it, return the new value, not the old one.
    assign read_data1 = (rs1 == '0)             ? '0 :
                        (rs1 == rd && reg_write) ? write_data :
                                                   rf[rs1];
    assign read_data2 = (rs2 == '0)             ? '0 :
                        (rs2 == rd && reg_write) ? write_data :
                                                   rf[rs2];

endmodule
