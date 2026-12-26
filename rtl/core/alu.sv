// alu: RV32I arithmetic, logic, compare and shift operations.
// The zero flag is used by branch resolution in EX.

module alu
    import riscv_pkg::*;
(
    input  logic [XLEN-1:0] a,              // rs1 or PC
    input  logic [XLEN-1:0] b,              // rs2 or immediate
    input  alu_control_t    alu_control,    // operation select
    output logic [XLEN-1:0] result,
    output logic            zero            // result == 0
);

    logic [XLEN-1:0] sum;

    // Shared add/subtract datapath
    always_comb begin
        if (alu_control == ALU_SUB)
            sum = a + ~b + 32'd1;
        else
            sum = a + b;
    end

    always_comb begin
        unique case (alu_control)
            ALU_ADD:    result = sum;
            ALU_SUB:    result = sum;
            ALU_AND:    result = a & b;
            ALU_OR:     result = a | b;
            ALU_XOR:    result = a ^ b;
            ALU_SLT:    result = {{(XLEN-1){1'b0}}, ($signed(a) < $signed(b))};
            ALU_SLTU:   result = {{(XLEN-1){1'b0}}, (a < b)};
            ALU_SLL:    result = a << b[4:0];
            ALU_SRL:    result = a >> b[4:0];
            ALU_SRA:    result = $signed(a) >>> b[4:0];
            ALU_PASS_B: result = b;
            default:    result = '0;
        endcase
    end

    assign zero = (result == '0);

endmodule
