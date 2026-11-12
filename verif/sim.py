#!/usr/bin/env python3
"""
Build and run one cocotb test module against the RTL.

Usage (from the repo root, with the venv's python):
    verif/.venv/bin/python verif/sim.py test_smoke
    verif/.venv/bin/python verif/sim.py test_alu --seed 1234
    verif/.venv/bin/python verif/sim.py test_smoke --waves     # also dumps an FST waveform

Every test (and run_regression.py) goes through run() below, so there is
exactly one place that knows the source list, simulator and directories.
"""

import argparse
import os
import random
import sys
from pathlib import Path

from cocotb_tools.runner import get_results, get_runner

VERIF = Path(__file__).resolve().parent
ROOT = VERIF.parent
TB_DIR = VERIF / "tb"

# The runner hands this process's sys.path to the simulator as PYTHONPATH,
# so this is how the simulator finds the test modules and verif/iss.py.
sys.path[:0] = [str(VERIF), str(TB_DIR)]

SIM = os.environ.get("SIM", "icarus")

# Same compile order as the Makefile (package first: other files import it)
RTL = [ROOT / p for p in (
    "rtl/riscv_pkg.sv",
    "rtl/lib/adder.sv", "rtl/lib/mux2.sv", "rtl/lib/mux3.sv",
    "rtl/core/pc.sv", "rtl/core/alu.sv", "rtl/core/regfile.sv",
    "rtl/core/immgen.sv", "rtl/core/control.sv", "rtl/core/hazard.sv",
    "rtl/mem/imem.sv", "rtl/mem/dmem.sv",
    "rtl/top/riscv_top.sv",
)]

# Test module -> the HDL top level it drives
TOPLEVEL = {
    "test_smoke": "riscv_top",
    "test_alu":   "alu",
}


def run(test_module, testcase=None, seed=None, waves=False, extra_env=None, name=None, quiet=False):
    """Build (if needed) and run one test module. Returns (n_tests, n_failed, results_xml).

    quiet=True sends compiler and simulator output to build.log / sim.log in the
    run's results directory instead of the terminal (used by run_regression.py).
    """
    toplevel = TOPLEVEL[test_module]

    # Always run with an explicit seed and print it, so any failure can be
    # replayed exactly with --seed <N>
    if seed is None:
        seed = random.randrange(1 << 31)
    if not quiet:
        print(f"[sim] {test_module}: seed = {seed}")
    runner = get_runner(SIM)

    # Each run gets its own directory so results and logs from runs never mix
    test_dir = VERIF / "results" / (name or test_module)
    test_dir.mkdir(parents=True, exist_ok=True)

    # Waveform dumping is compiled in for Icarus, so keep a separate build for it
    build_dir = VERIF / "sim_build" / SIM / (toplevel + ("_waves" if waves else ""))
    runner.build(
        sources=RTL,
        hdl_toplevel=toplevel,
        build_dir=build_dir,
        timescale=("1ns", "1ps"),
        waves=waves,
        log_file=test_dir / "build.log" if quiet else None,
    )

    xml = runner.test(
        test_module=test_module,
        hdl_toplevel=toplevel,
        testcase=testcase,
        seed=seed,
        waves=waves,
        build_dir=build_dir,
        test_dir=test_dir,
        extra_env=extra_env or {},
        log_file=test_dir / "sim.log" if quiet else None,
    )
    n_tests, n_failed = get_results(xml)
    return n_tests, n_failed, xml


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("module", choices=sorted(TOPLEVEL))
    p.add_argument("--testcase", help="run only this test function")
    p.add_argument("--seed", type=int, help="random seed (default: picked at random and printed)")
    p.add_argument("--waves", action="store_true", help="dump an FST waveform")
    args = p.parse_args()

    n_tests, n_failed, xml = run(args.module, args.testcase, args.seed, args.waves)
    print(f"\n{args.module}: {n_tests - n_failed}/{n_tests} passed  (results: {xml})")
    sys.exit(1 if n_failed or not n_tests else 0)


if __name__ == "__main__":
    main()
