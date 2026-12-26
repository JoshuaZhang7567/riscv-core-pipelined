// dmem: data RAM. Byte-addressable, synchronous write, asynchronous read.
// Handles byte, halfword and word accesses (LB/LH/LW/LBU/LHU, SB/SH/SW);
// loads are sign- or zero-extended.

module dmem
    import riscv_pkg::*;
#(
    parameter int unsigned DEPTH = 1024     // words (4 KiB)
) (
    input  logic            clk,
    input  logic            mem_write,
    input  logic            mem_read,
    input  mem_size_t       mem_size,       // MEM_BYTE, MEM_HALF, MEM_WORD
    input  logic            mem_unsigned,   // loads: 0 = sign-extend, 1 = zero-extend
    input  logic [XLEN-1:0] addr,
    input  logic [XLEN-1:0] write_data,
    output logic [XLEN-1:0] read_data
);

    // RAM as 4 byte lanes per word: the byte-enable form Quartus infers as RAM.
    // ram[i] still reads as a full 32-bit word.
    logic [3:0][7:0] ram [0:DEPTH-1];

    // Word index: drop the byte-offset bits [1:0]
    localparam int WORD_ADDR_W = $clog2(DEPTH);
    logic [WORD_ADDR_W-1:0] word_addr;
    assign word_addr = addr[WORD_ADDR_W+1:2];

    // Byte enables, and store data copied onto every lane it may land in
    logic [3:0]  byte_en;
    logic [31:0] lane_data;

    always_comb begin
        case (mem_size)
            MEM_BYTE: begin
                byte_en   = 4'b0001 << addr[1:0];
                lane_data = {4{write_data[7:0]}};
            end
            MEM_HALF: begin
                byte_en   = addr[1] ? 4'b1100 : 4'b0011;
                lane_data = {2{write_data[15:0]}};
            end
            MEM_WORD: begin
                byte_en   = 4'b1111;
                lane_data = write_data;
            end
            default: begin
                byte_en   = 4'b0000;
                lane_data = write_data;
            end
        endcase
    end

    // Write
    always_ff @(posedge clk) begin
        if (mem_write) begin
            for (int i = 0; i < 4; i++)
                if (byte_en[i]) ram[word_addr][i] <= lane_data[8*i +: 8];
        end
    end

    // Read: pick the addressed byte or halfword, then extend it
    logic [31:0] word;
    logic [7:0]  rd_byte;
    logic [15:0] rd_half;
    assign word    = ram[word_addr];
    assign rd_byte = word[8*addr[1:0] +: 8];
    assign rd_half = addr[1] ? word[31:16] : word[15:0];

    always_comb begin
        if (mem_read) begin
            case (mem_size)
                MEM_BYTE: read_data = mem_unsigned ? {24'b0, rd_byte} : {{24{rd_byte[7]}},  rd_byte};
                MEM_HALF: read_data = mem_unsigned ? {16'b0, rd_half} : {{16{rd_half[15]}}, rd_half};
                MEM_WORD: read_data = word;
                default:  read_data = '0;
            endcase
        end
        else read_data = '0;    // drive 0 when not reading
    end

endmodule
