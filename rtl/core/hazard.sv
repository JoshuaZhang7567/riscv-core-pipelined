// hazard: hazard unit for the 5-stage pipeline.
//   1. Forwarding: route newer results from MEM or WB back to EX.
//   2. Load-use stall: hold IF and ID for one cycle when EX holds a load
//      whose result the instruction in ID needs.
//   3. Control flush: clear IF/ID and ID/EX when a branch is taken or a jump
//      executes in EX.

module hazard (
    // ---- Fetch ----
    output logic       stallF,      // hold the PC

    // ---- Decode ----
    input  logic [4:0] rs1D,        // source register 1 in ID
    input  logic [4:0] rs2D,        // source register 2 in ID
    output logic       stallD,      // hold the IF/ID register
    output logic       flushD,      // clear the IF/ID register

    // ---- Execute ----
    input  logic [4:0] rs1E,        // source register 1 in EX
    input  logic [4:0] rs2E,        // source register 2 in EX
    input  logic [4:0] rdE,         // destination register in EX
    input  logic [1:0] pcSrcE,      // 00 = PC + 4, 01 = branch/JAL, 10 = JALR
    input  logic       memReadE,    // EX holds a load
    output logic [1:0] forwardAE,   // ALU input A forwarding select
    output logic [1:0] forwardBE,   // ALU input B forwarding select
    output logic       flushE,      // clear the ID/EX register

    // ---- Memory ----
    input  logic [4:0] rdM,         // destination register in MEM
    input  logic       regWriteM,   // MEM instruction writes a register

    // ---- Writeback ----
    input  logic [4:0] rdW,         // destination register in WB
    input  logic       regWriteW    // WB instruction writes a register
);

    // ========================================================================
    // 1. Forwarding
    // ========================================================================
    // If EX reads a register that MEM or WB is about to write, take the value
    // from that stage instead of the register file. MEM is checked first
    // because it holds the newer instruction. x0 is never forwarded.
    // Select: 10 = from MEM, 01 = from WB, 00 = register file value.

    always_comb begin
        // ALU input A (rs1)
        if (((rs1E == rdM) && regWriteM) && (rs1E != 0))
            forwardAE = 2'b10;
        else if (((rs1E == rdW) && regWriteW) && (rs1E != 0))
            forwardAE = 2'b01;
        else
            forwardAE = 2'b00;

        // ALU input B (rs2)
        if (((rs2E == rdM) && regWriteM) && (rs2E != 0))
            forwardBE = 2'b10;
        else if (((rs2E == rdW) && regWriteW) && (rs2E != 0))
            forwardBE = 2'b01;
        else
            forwardBE = 2'b00;
    end

    // ========================================================================
    // 2. Load-use stall
    // ========================================================================
    // A load's data is ready only at the end of MEM, too late to forward to
    // the very next instruction. If EX holds a load whose rd matches rs1D or
    // rs2D, stall for one cycle. A load to x0 never stalls, because x0 is
    // always zero and instructions often have x0 in their source fields.

    logic lwStall;

    always_comb begin
        lwStall = memReadE && (rdE != 0) && ((rs1D == rdE) || (rs2D == rdE));
    end

    // ========================================================================
    // 3. Stall and flush outputs
    // ========================================================================

    // Hold IF and ID during a load-use stall
    assign stallF = lwStall;
    assign stallD = lwStall;

    // Clear ID/EX to insert a bubble on a load-use stall, or to remove the
    // wrong-path instruction when a branch is taken or a jump executes
    assign flushE = lwStall || (pcSrcE != 2'b00);

    // Clear IF/ID when a branch is taken or a jump executes
    assign flushD = (pcSrcE != 2'b00);

endmodule
