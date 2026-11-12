"""
Shared helpers for every cocotb test that drives the full CPU (riscv_top).

  await start_cpu(dut, words)   load a program into IMEM, start the clock, reset
  reg(dut, i)                   read register x<i> (None if it is still X)
  dmem_word(dut, i)             read data-memory word i (None if X)
"""

from pathlib import Path

from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

ROOT = Path(__file__).resolve().parents[2]

CLK_NS = 10           # 100 MHz in sim; the period does not matter for RTL behavior
NOP = 0x0000_0013     # addi x0, x0, 0
IMEM_DEPTH = 1024     # riscv_top default


def load_imem(dut, words):
    """Write the program into the instruction ROM through the simulator (VPI)."""
    if len(words) > IMEM_DEPTH:
        raise ValueError(f"program has {len(words)} words, IMEM holds {IMEM_DEPTH}")
    rom = dut.instr_mem.rom
    for i in range(IMEM_DEPTH):
        rom[i].value = words[i] if i < len(words) else NOP


async def start_cpu(dut, words, reset_cycles=3):
    """Load a program, start the clock, and hold reset for a few cycles."""
    dut.io_in.value = 0
    dut.reset.value = 1
    load_imem(dut, words)
    Clock(dut.clk, CLK_NS, unit="ns").start()
    await ClockCycles(dut.clk, reset_cycles)
    await FallingEdge(dut.clk)    # release reset away from the active edge
    dut.reset.value = 0


def _int_or_none(handle):
    v = handle.value
    return v.to_unsigned() if v.is_resolvable else None


def _regfile_array(dut):
    # The regfile instance and its array are both named "rf". Looking up
    # dut.rf.rf by name returns the instance again (Icarus/cocotb quirk),
    # so find the array by iterating the instance's children instead.
    global _rf_array
    if _rf_array is None:
        _rf_array = next(c for c in dut.rf if c._name == "rf")
    return _rf_array


_rf_array = None


def reg(dut, i):
    """Architectural register x<i>; x0 is hardwired, the rest come from the regfile array."""
    return 0 if i == 0 else _int_or_none(_regfile_array(dut)[i])


def dmem_word(dut, i):
    return _int_or_none(dut.data_mem.ram[i])
