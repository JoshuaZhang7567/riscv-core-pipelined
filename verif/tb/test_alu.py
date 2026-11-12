"""
Step 2: self-checking ALU testbench (unit level, toplevel = alu).

Every vector: drive a, b, alu_control -> wait for the combinational logic
to settle -> compare result and zero against a reference model.

Reference model: alu() from verif/iss.py, written from the RISC-V spec,
independently of the RTL. Only the alu_control encoding (riscv_pkg) is
shared with the RTL, because it is the interface being tested.

Run:
    verif/.venv/bin/python verif/sim.py test_alu               # random seed, printed
    verif/.venv/bin/python verif/sim.py test_alu --seed 1234   # replay a run exactly
    ALU_N=100000 verif/.venv/bin/python verif/sim.py test_alu  # more random vectors
"""

import os
import random
from collections import Counter

import cocotb
from cocotb.triggers import Timer

from iss import alu as iss_alu

MASK32 = 0xFFFF_FFFF
N_RANDOM = int(os.environ.get("ALU_N", "10000"))
MAX_REPORTED = 10          # print the first few mismatches in full, count the rest

# alu_control code (riscv_pkg::alu_control_t) -> (name, ISS funct3, ISS alt bit)
OPS = {
    0: ("ADD",  0, False),
    1: ("SUB",  0, True),
    2: ("AND",  7, False),
    3: ("OR",   6, False),
    4: ("XOR",  4, False),
    5: ("SLT",  2, False),
    6: ("SLTU", 3, False),
    7: ("SLL",  1, False),
    8: ("SRL",  5, False),
    9: ("SRA",  5, True),
    10: ("PASS_B", None, None),
}
UNUSED_CODES = range(11, 16)     # 4-bit control, only 0-10 defined
SHIFT_CODES = (7, 8, 9)

# ---------------------------------------------------------------------------
# Directed edge cases: YOU choose these.
# Every op is run on every (a, b) pair from DIRECTED_OPERANDS, and every
# shift op on every a with every b from SHIFT_AMOUNTS.
# ---------------------------------------------------------------------------
DIRECTED_OPERANDS = [
    0x0000_0000,   # zero: zero flag, identity for ADD/OR/XOR, annihilator for AND
    0x0000_0001,   # one: off-by-one, smallest positive
    0xFFFF_FFFF,   # -1 / all ones: unsigned max, -1 + 1 wraps to 0 (carry out)
    0x7FFF_FFFF,   # max positive signed: +1 overflows to 0x80000000
    0x8000_0000,   # min negative signed / huge unsigned: SLT and SLTU disagree; SRA fills with 1s
    0xAAAA_AAAA,   # alternating 1010...: swapped or stuck bits in AND/OR/XOR show up
    0x5555_5555,   # alternating 0101...: complement of the above (AND -> 0, OR/XOR -> all ones)
    0x1111_1111,   # ordinary mid-range value, no special property
]

SHIFT_AMOUNTS = [
    0,             # no shift: result must equal a
    1,             # smallest real shift
    31,            # max shift amount
    32,            # only b[4:0] counts, so 32 must act like 0
    35,            # 35 = 0b100011: must shift by 3
    0xFFFF_FFE1,   # junk in b[31:5], low 5 bits = 1: upper bits must be ignored
]


def op_name(code):
    return OPS[code][0] if code in OPS else f"UNUSED{code}"


def reference(code, a, b):
    """Expected result for one ALU operation."""
    if code in UNUSED_CODES:
        return 0                     # not in the spec; design choice in alu.sv, plan row A7
    name, f3, alt = OPS[code]
    if name == "PASS_B":
        return b
    return iss_alu(f3, alt, a, b)


class Scoreboard:
    """Drives one vector at a time, compares against the reference, keeps counts."""

    def __init__(self, dut):
        self.dut = dut
        self.checked = 0
        self.failed = 0
        self.first_failure = None
        self.hits = Counter()        # vectors per op: a tiny bit of functional coverage

    async def check(self, code, a, b):
        dut = self.dut
        dut.a.value = a
        dut.b.value = b
        dut.alu_control.value = code
        await Timer(1, "ns")         # combinational: just let it settle

        got = dut.result.value
        got_zero = str(dut.zero.value)
        exp = reference(code, a, b)
        exp_zero = "1" if exp == 0 else "0"

        self.checked += 1
        self.hits[op_name(code)] += 1
        got_int = got.to_unsigned() if got.is_resolvable else None
        if got_int == exp and got_zero == exp_zero:
            return

        self.failed += 1
        msg = (f"{op_name(code)} a=0x{a:08x} b=0x{b:08x}: "
               f"result={'X' if got_int is None else f'0x{got_int:08x}'} expected=0x{exp:08x}, "
               f"zero={got_zero} expected={exp_zero}")
        if self.first_failure is None:
            self.first_failure = msg
        if self.failed <= MAX_REPORTED:
            dut._log.error(f"MISMATCH {msg}")

    def finish(self, label):
        self.dut._log.info(f"{label}: {self.checked - self.failed}/{self.checked} vectors passed")
        self.dut._log.info("vectors per op: " + ", ".join(f"{k}={v}" for k, v in sorted(self.hits.items())))
        assert self.failed == 0, f"{self.failed}/{self.checked} ALU vectors mismatched; first: {self.first_failure}"


@cocotb.test()
async def alu_directed(dut):
    """Every op on every pair of hand-picked edge-case operands."""
    sb = Scoreboard(dut)
    for code in range(16):
        for a in DIRECTED_OPERANDS:
            for b in DIRECTED_OPERANDS:
                await sb.check(code, a, b)
    for code in SHIFT_CODES:
        for a in DIRECTED_OPERANDS:
            for shamt in SHIFT_AMOUNTS:
                await sb.check(code, a, shamt & MASK32)
    sb.finish("directed")


@cocotb.test()
async def alu_random(dut):
    """N_RANDOM random vectors; operands biased toward the edge-case values."""
    seed = int(os.environ.get("COCOTB_RANDOM_SEED", cocotb.RANDOM_SEED))
    dut._log.info(f"seed = {seed}  (replay: verif/.venv/bin/python verif/sim.py test_alu --seed {seed})")
    rng = random.Random(seed)

    def operand():
        # Uniform 32-bit values almost never hit 0, -1 or the sign boundary,
        # so 1 in 4 operands is drawn from the edge-case list instead.
        if rng.random() < 0.25:
            return rng.choice(DIRECTED_OPERANDS)
        return rng.getrandbits(32)

    sb = Scoreboard(dut)
    for _ in range(N_RANDOM):
        await sb.check(rng.randrange(16), operand(), operand())
    sb.finish("random")
