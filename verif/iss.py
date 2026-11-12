import os

MASK32 = 0xFFFFFFFF

def sext(value, bits):
    value = value & ((1 << bits) - 1)
    if value & (1<<(bits-1)): #check if the signed bit is 1 (for negatives)
        value = value - (1<<bits)

    return value

def opcode(instr):
    return instr & 0x7F                # bits 6:0, already at bit 0, so no shift

def rd(instr):
    return (instr >> 7) & 0x1F         # bits 11:7 (worked example)

def funct3(instr):
    return (instr >> 12) & 0x7           # bits 14:12

def rs1(instr):
    return (instr >> 15) & 0x1F            # bits 19:15

def rs2(instr):
    return (instr >> 20) & 0x1F            # bits 24:20

def funct7(instr):
    return (instr >> 25) & 0x7F            # bits 31:25

# Extracting the imm values from I, U and S type instructions
def imm_i(instr):
    return sext(instr >> 20, 12)

def imm_s(instr):
    return sext((((instr >> 25) & 0x7F) << 5) | ((instr >> 7) & 0x1F), 12)

def imm_u(instr):
    return instr & 0xFFFFF000

def imm_b(instr):
    return sext((((instr >> 31) & 0x1) << 12) | (((instr >> 7) & 0x1) << 11) | (((instr >> 25) & 0x3F) << 5 | (((instr >> 8) & 0xF) << 1)), 13)

def imm_j(instr):
    return sext((((instr >> 31) & 0x1) << 20) | (((instr >> 12) & 0xFF) << 12) | (((instr >> 20) & 0x1) << 11) | (((instr >> 21) & 0x3FF) << 1), 21)

def alu(f3, alt, a, b):
    shamt = b & 0x1F
    if f3 == 0:   r = a - b if alt else a + b                         # ADD / SUB
    elif f3 == 1: r = a << shamt                                      # SLL
    elif f3 == 2: r = 1 if sext(a, 32) < sext(b, 32) else 0           # SLT  (signed)
    elif f3 == 3: r = 1 if a < b else 0                               # SLTU (unsigned)
    elif f3 == 4: r = a ^ b                                           # XOR
    elif f3 == 5: r = sext(a, 32) >> shamt if alt else a >> shamt    # SRA / SRL
    elif f3 == 6: r = a | b                                           # OR
    else:         r = a & b                                           # AND
    return r & MASK32

def load_hex(path):
    words = []
    with open(path) as f:
        for line in f:
            line = line.split("//")[0]          # drop the comment
            for tok in line.split():            # whitespace-separated hex words
                if tok.startswith("@"):
                    raise ValueError(f"{path}: '@address' lines are not supported")
                words.append(int(tok, 16))
    return words


class RV32ISS():

    pc: int
    registers: list
    dmem: bytearray
    imem: list

    def __init__(self):
        self.pc = 0
        self.registers = [0]*32
        self.dmem = bytearray(4096)
        self.imem = []
        self.halted = False

    def read_reg(self, i):
        return self.registers[i]
    def write_reg(self, i, value):
        if i == 0:
            return
        self.registers[i] = value & MASK32
    
    def step(self):
        if self.pc & 0x3:
            raise RuntimeError(f"misaligned pc {self.pc:#010x}")
        if (self.pc >> 2) >= len(self.imem):     # ran off the end of the program
            self.halted = True
            return
        instr = self.imem[self.pc >> 2]          # fetch (imem holds words, pc counts bytes)
        op = opcode(instr)
        d  = rd(instr)
        a  = self.read_reg(rs1(instr))
        b  = self.read_reg(rs2(instr))
        next_pc = self.pc + 4

        if op == 0x33:                           # OP: register-register
            self.write_reg(d, alu(funct3(instr), funct7(instr) == 0x20, a, b))
        elif op == 0x13:                         # OP-IMM: register-immediate
            f3  = funct3(instr)
            alt = (f3 == 5) and (funct7(instr) == 0x20)   # only SRAI uses funct7
            self.write_reg(d, alu(f3, alt, a, imm_i(instr) & MASK32))
        elif op == 0x37:                         # LUI
            self.write_reg(d, imm_u(instr))
        elif op == 0x17:                         # AUIPC
            self.write_reg(d, self.pc + imm_u(instr))
        elif op == 0x63:                         # BRANCH
            f3 = funct3(instr)
            if   f3 == 0: taken = a == b                       # BEQ
            elif f3 == 1: taken = a != b                       # BNE
            elif f3 == 4: taken = sext(a, 32) <  sext(b, 32)   # BLT
            elif f3 == 5: taken = sext(a, 32) >= sext(b, 32)   # BGE
            elif f3 == 6: taken = a <  b                       # BLTU
            elif f3 == 7: taken = a >= b                       # BGEU
            else: raise NotImplementedError(f"branch funct3 {f3} at pc {self.pc:#010x}")
            if taken:
                next_pc = self.pc + imm_b(instr)
        elif op == 0x6F:                         # JAL
            next_pc = self.pc + imm_j(instr)
            self.write_reg(d, self.pc + 4)
        elif op == 0x67:                         # JALR
            next_pc = (a + imm_i(instr)) & ~1    # uses a = OLD rs1, read above
            self.write_reg(d, self.pc + 4)
        elif op in (0x0F, 0x73):                 # FENCE / ECALL / EBREAK: NOPs in this core
            pass
        else:
            raise NotImplementedError(f"opcode {op:#04x} at pc {self.pc:#010x}")

        next_pc &= MASK32
        if next_pc == self.pc:                   # jumps to itself: halt
            self.halted = True
        self.pc = next_pc

    def run(self, max_steps=100_000):
        steps = 0
        while not self.halted:
            if steps >= max_steps:
                raise RuntimeError(f"no halt after {max_steps} steps (pc {self.pc:#010x})")
            self.step()
            steps += 1
        return steps


if __name__ == "__main__":

    # Check that the extention function works properly
    assert sext(0xFF, 8) == -1, "Failed: sext(0xFF, 8) == -1"
    assert sext(0x7F, 8) == 127, "Failed: sext(0x7F, 8) == 127"
    assert sext(0x800, 12) == -2048, "Failed: sext(0x800, 12) == -2048"
    assert sext(0x1FF, 8) == -1, "Failed: sext(0x1FF, 8) == -1"

    a = RV32ISS()
    a.write_reg(0, 5)
    assert a.read_reg(0) == 0, "Failed: a.read_reg(0) == 0"
    a.write_reg(1, -1)
    assert a.read_reg(1) == 0xFFFFFFFF, "Failed: a.read_reg(1) == 0xFFFFFFFF"

    # Check that the instruction parsing functions work properly
    add = 0x002081B3   # add x3, x1, x2
    assert opcode(add) == 0x33
    assert rd(add) == 3
    assert funct3(add) == 0
    assert rs1(add) == 1
    assert rs2(add) == 2
    assert funct7(add) == 0x00

    sub = 0x40208233   # sub x4, x1, x2
    assert rd(sub) == 4
    assert funct7(sub) == 0x20     # the only field that differs from ADD

    andi = 0x00F0F213  # andi x4, x1, 15  (funct3 = 0b111)
    assert funct3(andi) == 7

    # Immediates
    assert imm_i(0x00500093) == 5            # addi x1, x0, 5
    assert imm_i(0xFFF00093) == -1           # addi x1, x0, -1
    assert imm_i(0x80000113) == -2048        # addi x2, x0, -2048
    assert imm_i(0x7FF00093) == 2047         # addi x1, x0, 2047
    assert imm_s(0x00202223) == 4            # sw x2, 4(x0)
    assert imm_s(0xFE20AE23) == -4           # sw x2, -4(x1)
    assert imm_s(0x7E530FA3) == 2047         # sb x5, 2047(x6)
    assert imm_u(0x123450B7) == 0x12345000   # lui x1, 0x12345
    assert imm_u(0xABCDE137) == 0xABCDE000   # lui x2, 0xABCDE

    # B-type immediates (all: beq x3, x5, <offset> unless noted)
    assert imm_b(0x00518463) == 8        # real: test_basic
    assert imm_b(0x00038C63) == 24       # real: test_fibonacci, beq x7, x0, +24
    assert imm_b(0xFE5184E3) == -24      # negative
    assert imm_b(0x00518163) == 2        # only imm[1]       → imm[4:1] piece, shift 1
    assert imm_b(0x7E518063) == 2016     # only imm[10:5]
    assert imm_b(0x005180E3) == 2048     # only imm[11]      → the bit-7 piece
    assert imm_b(0x80518063) == -4096    # only imm[12]      → sign, 13-bit sext
    assert imm_b(0x7E518FE3) == 4094     # maximum
    assert imm_b(0xFE518FE3) == -2       # all ones

    # J-type immediates (all: jal x1, <offset> unless noted)
    assert imm_j(0x0080046F) == 8        # real: test_basic, jal x8, +8
    assert imm_j(0xFE9FF06F) == -24      # real: test_fibonacci, jal x0, -24 (the loop)
    assert imm_j(0x002000EF) == 2        # only imm[1]       → imm[10:1] piece, shift 1
    assert imm_j(0x7FE000EF) == 2046     # only imm[10:1]
    assert imm_j(0x001000EF) == 2048     # only imm[11]      → the bit-20 piece
    assert imm_j(0x000FF0EF) == 0xFF000  # only imm[19:12]
    assert imm_j(0x800000EF) == -1048576 # only imm[20]      → sign, 21-bit sext
    assert imm_j(0x7FFFF0EF) == 1048574  # maximum
    assert imm_j(0xFFFFF0EF) == -2       # all ones


        # ALU traps
    assert alu(0, False, 0xFFFFFFFF, 1) == 0             # ADD wraps
    assert alu(0, True, 0, 1) == 0xFFFFFFFF              # SUB wraps to -1
    assert alu(1, False, 1, 33) == 2                     # SLL uses low 5 bits only
    assert alu(2, False, 0xFFFFFFFF, 1) == 1             # SLT:  -1 < 1
    assert alu(3, False, 0xFFFFFFFF, 1) == 0             # SLTU: 0xFFFFFFFF > 1
    assert alu(5, False, 0x80000000, 4) == 0x08000000    # SRL fills with 0
    assert alu(5, True,  0x80000000, 4) == 0xF8000000    # SRA fills with sign

    # A small program through step()
    iss = RV32ISS()
    iss.imem = [
        0x00500093,  # addi  x1, x0, 5
        0x00300113,  # addi  x2, x0, 3
        0x002081B3,  # add   x3, x1, x2
        0x40208233,  # sub   x4, x1, x2
        0xFFF00293,  # addi  x5, x0, -1
        0xABCDE337,  # lui   x6, 0xABCDE
        0x00001397,  # auipc x7, 0x1        (at pc 0x18)
        0x40435413,  # srai  x8, x6, 4
        0x00435493,  # srli  x9, x6, 4
        0xFFF0B513,  # sltiu x10, x1, -1
        0x0012A5B3,  # slt   x11, x5, x1
        0x0012B633,  # sltu  x12, x5, x1
        0x40000693,  # addi  x13, x0, 1024  (the funct7 trap)
    ]
    for _ in range(len(iss.imem)):
        iss.step()

    assert iss.read_reg(3)  == 8
    assert iss.read_reg(4)  == 2
    assert iss.read_reg(5)  == 0xFFFFFFFF
    assert iss.read_reg(6)  == 0xABCDE000
    assert iss.read_reg(7)  == 0x1018        # 0x18 + 0x1000
    assert iss.read_reg(8)  == 0xFABCDE00    # SRAI: sign bits shifted in
    assert iss.read_reg(9)  == 0x0ABCDE00    # SRLI: zeros shifted in
    assert iss.read_reg(10) == 1             # SLTIU 5 < 0xFFFFFFFF
    assert iss.read_reg(11) == 1             # SLT  -1 < 5
    assert iss.read_reg(12) == 0             # SLTU 0xFFFFFFFF < 5? no
    assert iss.read_reg(13) == 1024          # not SUB!
    assert iss.pc == 13 * 4

    # ---- Lesson 2A: control flow, halt, hex loader ----
    ASM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sw", "asm")

    # JALR: odd target bit cleared, rd == rs1 uses the OLD value, then halt
    iss = RV32ISS()
    iss.imem = [
        0x00D00093,  # addi x1, x0, 13
        0x000080E7,  # jalr x1, 0(x1)   target = 13 & ~1 = 12, x1 = 8
        0x06300113,  # addi x2, x0, 99  skipped
        0x0000006F,  # jal  x0, 0       halt
    ]
    iss.run()
    assert iss.read_reg(1) == 8
    assert iss.read_reg(2) == 0
    assert iss.pc == 12 and iss.halted

    # Real program: test_upper.hex (LUI, AUIPC, JALR)
    iss = RV32ISS()
    iss.imem = load_hex(os.path.join(ASM, "test_upper.hex"))
    iss.run()
    assert iss.read_reg(3) == 0x1008
    assert iss.read_reg(5) == 0x14
    assert iss.read_reg(6) != 99 and iss.read_reg(7) != 99
    assert iss.read_reg(8) == 42

    # Real program: test_branches.hex (all 6 branches, taken + not taken)
    iss = RV32ISS()
    iss.imem = load_hex(os.path.join(ASM, "test_branches.hex"))
    iss.run()
    for r in (5, 8, 11, 14, 17, 19):                      # skipped instructions
        assert iss.read_reg(r) != 99, f"x{r} should have been skipped"
    for r in (6, 7, 9, 10, 12, 13, 15, 16, 18, 20):       # executed instructions
        assert iss.read_reg(r) == 1, f"x{r} should be 1"

    # Watchdog: a loop that never halts must fail, not hang
    iss = RV32ISS()
    iss.imem = [0x0040006F, 0xFFDFF06F]   # jal x0, +4 ; jal x0, -4  (ping-pong)
    try:
        iss.run(max_steps=100)
        assert False, "run() should have raised"
    except RuntimeError:
        pass

    print("all passed")

