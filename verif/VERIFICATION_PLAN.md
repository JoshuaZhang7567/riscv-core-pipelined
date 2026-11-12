# Verification plan: 5-stage pipelined RV32I core

**Design under test:** `riscv_top` (IF/ID/EX/MEM/WB, forwarding from MEM and WB into EX, write-first register file bypass, 1-cycle load-use stall, branches and jumps resolved in EX with a 2-cycle flush, memory-mapped I/O at `0x8000_0000`).

**Definition of done (for this sprint):** every row below marked *Planned* has a self-checking test that passes in the regression, and every deliberately injected bug is caught by at least one test.

**Status key:** **Pass** = self-checking test exists and passes · **Partial** = covered by an existing directed test, but not all cases · **Planned** = test to be written (step number) · **Gap** = known untested · **Out of scope** = documented limitation of the design.

**Existing tests** (`make test`, before this sprint): test_basic, test_alu, test_branches, test_memory, test_upper, test_edge, test_fibonacci. Hand-computed expected values, checked after a fixed number of cycles.

## 1. ALU (unit level, `alu.sv`)

| ID | Feature | What could go wrong | How it's tested | Status |
| --- | --- | --- | --- | --- |
| A1 | ADD / SUB | Carry or borrow wrong; SUB computed as ADD; overflow not wrapping to 32 bits | ALU testbench: random + directed (0, 1, −1, 0x7FFFFFFF, 0x80000000), vs reference model | Pass (step 2; 3 injected bugs caught in step 3) |
| A2 | AND / OR / XOR | Wrong operator; bits dropped | ALU testbench random + all-ones/zero patterns | Pass (step 2; 3 injected bugs caught in step 3) |
| A3 | SLT vs SLTU | Signed and unsigned compare swapped; wrong at the sign boundary (0x7FFFFFFF vs 0x80000000, −1 vs 1); equal operands | ALU testbench directed boundary pairs + random | Pass (step 2; 3 injected bugs caught in step 3) |
| A4 | SLL / SRL / SRA | Shift amount not limited to `b[4:0]`; SRA fills with 0 instead of the sign; shift by 0 or 31 wrong | ALU testbench: shift amounts 0, 1, 31, 32, and with junk in `b[31:5]` | Pass (step 2; 3 injected bugs caught in step 3) |
| A5 | PASS_B (used by LUI) | Passes `a` instead of `b` | ALU testbench | Pass (step 2; 3 injected bugs caught in step 3) |
| A6 | `zero` flag (used by every branch) | Not exactly `result == 0` | Checked on every ALU testbench vector | Pass (step 2; 3 injected bugs caught in step 3) |
| A7 | Unused `alu_control` codes 11–15 | Undefined output | ALU testbench expects 0 (RTL `default`) | Pass (step 2; 3 injected bugs caught in step 3) |

## 2. Instructions (CPU level, self-checking programs)

| ID | Feature | What could go wrong | How it's tested | Status |
| --- | --- | --- | --- | --- |
| I1 | R-type: ADD SUB AND OR XOR SLL SRL SRA SLT SLTU | funct7 decode (SUB vs ADD, SRA vs SRL) | Program per group, compare to precomputed values | Partial (test_alu, test_basic); Planned (4) |
| I2 | I-type: ADDI SLTI SLTIU XORI ORI ANDI | **SLTIU** sign-extends the immediate then compares unsigned; ADDI with imm[10] = 1 must not decode as SUB | Program | Partial (SLTIU untested); Planned (4) |
| I3 | SLLI SRLI SRAI | SRAI vs SRLI selected by imm[10]; shamt 0 and 31 | Program | Partial (shamt 2/4 only); Planned (4) |
| I4 | LUI / AUIPC | AUIPC must add the PC **of the AUIPC**, not of another stage; LUI low 12 bits must be 0 | Program | Partial (test_upper); Planned (4) |
| I5 | LB LH LW LBU LHU | Wrong byte lane at offsets 1–3; sign vs zero extension | Program: known word, load each byte/half | Partial (offset 0 only); Planned (4) |
| I6 | SB SH SW | Byte enables wrong; neighbouring bytes overwritten | Program: store each lane, read back the full word | Partial (offset 0 only); Planned (4) |
| I7 | BEQ BNE BLT BGE BLTU BGEU | Taken/not-taken swapped; signed vs unsigned; backward branches | Program: both outcomes for all 6, sign-boundary operands, a backward loop | Partial (forward only; BLTU/BGEU not-taken missing); Planned (4) |
| I8 | JAL | rd ≠ PC+4; wrong target for negative offsets; rd = x0 | Program | Partial (test_basic, fibonacci); Planned (4) |
| I9 | JALR | Target not `(rs1 + imm) & ~1`; rd == rs1 must use the **old** rs1 | Program incl. odd target | Partial (test_upper, rd ≠ rs1 only); Planned (4) |
| I10 | Writes to x0 ignored | x0 changed by ALU op, load or JAL | Program: write x0 from every writer, read it back | Partial (ADDI only); Planned (4) |
| I11 | Immediate sign extension (I/S/B/U/J) | Negative immediates mis-extended | Covered inside I2, I5, I6, I7, I8 with negative offsets | Planned (4) |
| I12 | Memory-mapped I/O | Store to 0x80000000 not reaching `io_out`; load from 0x80000004 not reading `io_in` | Smoke test (counter program) | Pass (step 0) |

## 3. Pipeline hazards (CPU level)

| ID | Feature | What could go wrong | How it's tested | Status |
| --- | --- | --- | --- | --- |
| H1 | Forward from MEM (distance 1) on rs1 and on rs2 | Stale register value used | Hazard program: dependent instruction immediately after producer | Partial (test_edge chain); Planned (4) |
| H2 | Forward from WB (distance 2) | Stale value | Hazard program: one independent instruction in between | Planned (4) |
| H3 | Register file bypass (distance 3) | Read in ID misses the write in WB of the same cycle | Hazard program: two instructions in between | Planned (4) |
| H4 | MEM wins over WB when both write the same register | Older value forwarded | `addi x1,..; addi x1,..; add x2,x1,x1` | Planned (4) |
| H5 | Load-use stall | Load result used one cycle too early | Load then dependent ALU op (rs1 and rs2), dependent branch | Partial (test_basic lw→beq); Planned (4) |
| H6 | Forwarding into store data and store address | Store writes stale data or to stale address | ALU op then dependent `sw` | Planned (4) |
| H7 | Forwarding into branch compare and JALR base | Branch decides on stale value | ALU op then dependent branch / jalr | Planned (4) |
| H8 | Flush after taken branch / jump | The 2 wrong-path instructions write a register or memory | Wrong-path instructions write marker values; check they never land | Partial ("skipped" checks); Planned (4) |
| H9 | No forwarding from x0 | Instruction writing x0, then a reader of x0 gets the non-zero result | `addi x0,x0,5; add x1,x0,x0` | Planned (4) |
| H10 | Load into x0 | Spurious stall or a non-zero x0 | `lw x0,..` then use x0 | Planned (4) |

## 4. Reset

| ID | Feature | What could go wrong | How it's tested | Status |
| --- | --- | --- | --- | --- |
| R1 | PC = 0 and pipeline empty after reset | Spurious register or memory write while in reset | Every CPU test starts from reset; the first instruction's result is checked | Partial (implicit) |
| R2 | `io_out` = 0 after reset | Garbage on the LEDs at power-up | Smoke test (first change must be to 1) | Pass (step 0) |
| R3 | Register file and data memory are **not** reset | A program that reads before writing gets X | By design; every test program initializes what it uses | Documented |

## 5. Invariants (rules that must hold every cycle; checked by assertions)

| ID | Rule | What could go wrong | How it's tested | Status |
| --- | --- | --- | --- | --- |
| V1 | When `mem_write` = 1, the store address and data are known (no X) | Garbage written to memory or I/O. (X on the data bus while `mem_write` = 0 is harmless; seen in the step 0 waveform) | Assertion, checked every cycle | Gap (stretch, step 7) |
| V2 | x0 always reads 0 | A write to x0 lands | Assertion | Gap (stretch, step 7) |
| V3 | PC is always 4-byte aligned | Bad branch/JALR target | Assertion | Gap (stretch, step 7) |

## 6. Out of scope (documented limitations, not bugs)

| Feature | Behaviour in this core | Note |
| --- | --- | --- |
| ECALL / EBREAK / FENCE | Executed as NOP | No trap or CSR support (no Zicsr) |
| Illegal instructions | Silently executed as NOP | Spec would raise an illegal-instruction exception |
| Misaligned loads/stores | Silently access the wrong bytes (e.g. `lh` at offset 3 returns the upper half) | Spec allows trap or hardware support; this core does neither |
| Self-modifying code | IMEM is read-only | Harvard memories |

## 7. Beyond this sprint (next steps)

- Run the official RISC-V compliance suite (riscv-arch-test) once a RISC-V toolchain is installed.
- Compare every retired instruction (PC, rd, value) against a golden model in lockstep (Spike, or the Python ISS in `verif/iss.py`).
- Random instruction streams that stress hazard combinations, with functional coverage on opcodes and forwarding paths.
- Code coverage with Verilator, and SVA assertions (x0 always 0, PC 4-byte aligned, no register write from a bubble).
