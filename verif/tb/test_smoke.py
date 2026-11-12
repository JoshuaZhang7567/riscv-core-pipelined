"""
Step 0 smoke test: run the FPGA LED-counter program in simulation.

The program stores a counter to io_out (memory-mapped LEDs) and busy-waits
(io_in + 1) << 14 loop iterations between counts. With io_in = 0 we expect
io_out to step 1, 2, 3, about 65k cycles apart.
"""

import cocotb
from cocotb.triggers import RisingEdge, with_timeout

from cpu_env import CLK_NS, ROOT, reg, start_cpu
from iss import load_hex

COUNTER_HEX = ROOT / "fpga" / "de1soc" / "led_counter.hex"


@cocotb.test()
async def counter_program(dut):
    """io_out counts up by one; final registers match what the program set up."""
    await start_cpu(dut, load_hex(COUNTER_HEX))

    last_change = 0
    for expected in (1, 2, 3):
        # A hang must fail the test, not stall the simulation forever
        await with_timeout(dut.io_out.value_change, 200_000 * CLK_NS, "ns")
        await RisingEdge(dut.clk)
        now = cocotb.simtime.get_sim_time("ns") // CLK_NS
        got = dut.io_out.value.to_unsigned()
        dut._log.info(f"io_out = {got}  ({now - last_change} cycles since last change)")
        assert got == expected, f"io_out = {got}, expected {expected}"
        last_change = now

    # Reading internal state at the end of a run: the I/O base pointer and the counter
    assert reg(dut, 6) == 0x8000_0000, f"x6 = {reg(dut, 6)}, expected I/O base 0x80000000"
    assert reg(dut, 5) == 3, f"x5 (count) = {reg(dut, 5)}, expected 3"
