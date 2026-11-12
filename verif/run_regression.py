#!/usr/bin/env python3
"""
Step 5: run every test, print a pass/fail summary, group failures by signature.

Usage (from the repo root):
    verif/.venv/bin/python verif/run_regression.py
    verif/.venv/bin/python verif/run_regression.py --alu-seeds 10    # more random ALU runs

Jobs:
  - cocotb smoke test (counter program on the full CPU)
  - cocotb ALU testbench, once with a fixed seed and N times with fresh random seeds
  - the 7 original directed programs (SystemVerilog testbench, tb_riscv_universal)

Exit code is 0 only if every job passed, so CI or a script can trust it.
Each job's full log is kept under verif/results/<job>/ for debugging.
"""

import argparse
import contextlib
import io
import logging
import random
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

import sim

ROOT = sim.ROOT
FIXED_ALU_SEED = 12345            # same vectors every regression: catches "it used to pass"
LEGACY_TB = ROOT / "build" / "tb_riscv_universal.vvp"
LEGACY_DIR = ROOT / "sw" / "asm"


def first_failure_message(xml_path):
    """First <failure message=...> in a cocotb results.xml, first line only."""
    for case in ET.parse(xml_path).getroot().iter("testcase"):
        for fail in case.iter("failure"):
            msg = fail.get("message", "") or "failed (no message)"
            return f"{case.get('name')}: {msg.splitlines()[0]}"
    return "failed (no failure message in results.xml)"


def run_cocotb(name, module, seed=None):
    try:
        with contextlib.redirect_stdout(io.StringIO()):     # keep runner chatter out of the summary
            n_tests, n_failed, xml = sim.run(module, seed=seed, name=name, quiet=True)
    except BaseException as e:      # compile error etc.: the runner raises, report it as a failure
        return False, f"build/run error: {e!r}"
    if n_tests == 0:
        return False, "no tests ran"
    if n_failed:
        return False, first_failure_message(xml)
    return True, f"{n_tests} tests"


def build_legacy():
    subprocess.run(["make", "-s", "compile"], cwd=ROOT, check=True, capture_output=True)


def run_legacy(test):
    """Run one original directed program on the SV testbench; it prints RESULT: PASS/FAIL."""
    out = subprocess.run(
        ["vvp", "-n", str(LEGACY_TB),
         f"+HEX_FILE={LEGACY_DIR / (test + '.hex')}",
         f"+EXPECTED={LEGACY_DIR / (test + '.expected')}"],
        cwd=ROOT, capture_output=True, text=True,
    ).stdout
    log_dir = sim.VERIF / "results" / f"legacy_{test}"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "sim.log").write_text(out)

    if "RESULT: PASS" in out:
        return True, f"{out.count('[PASS]')} checks"
    fails = [l.strip() for l in out.splitlines() if "[FAIL]" in l]
    return False, fails[0] if fails else "no RESULT line (crash or timeout?)"


def signature(message):
    """Failure message with the run-specific details removed, so the same bug groups together."""
    s = re.sub(r"0x[0-9a-fA-F]+", "<hex>", message)
    s = re.sub(r"\d+", "<n>", s)
    return s


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--alu-seeds", type=int, default=3, help="random-seed ALU runs (in addition to the fixed seed)")
    args = p.parse_args()
    logging.disable(logging.WARNING)    # runner's "Skipping compilation" etc.; full logs are in each job's dir

    jobs = [("smoke", lambda: run_cocotb("smoke", "test_smoke"))]
    jobs.append((f"alu_seed{FIXED_ALU_SEED}", lambda: run_cocotb(f"alu_seed{FIXED_ALU_SEED}", "test_alu", FIXED_ALU_SEED)))
    for seed in (random.randrange(1 << 31) for _ in range(args.alu_seeds)):
        jobs.append((f"alu_seed{seed}", lambda s=seed: run_cocotb(f"alu_seed{s}", "test_alu", s)))

    build_legacy()
    for hex_file in sorted(LEGACY_DIR.glob("*.hex")):
        jobs.append((f"legacy_{hex_file.stem}", lambda t=hex_file.stem: run_legacy(t)))

    results = []
    start = time.time()
    for name, job in jobs:
        t0 = time.time()
        ok, detail = job()
        results.append((name, ok, time.time() - t0, detail))
        print(f"  {'PASS' if ok else 'FAIL'}  {name:<22} {time.time() - t0:5.1f}s  {'' if ok else detail}", flush=True)

    # ---- Summary ----
    failed = [r for r in results if not r[1]]
    print("\n" + "=" * 78)
    print(f"  REGRESSION: {len(results) - len(failed)}/{len(results)} passed   ({time.time() - start:.1f}s)")
    print("=" * 78)

    # ---- Triage: group failures by signature ----
    if failed:
        groups = defaultdict(list)
        for name, _, _, detail in failed:
            groups[signature(detail)].append((name, detail))
        print(f"\n  {len(failed)} failures, {len(groups)} distinct signature(s):\n")
        for sig, members in sorted(groups.items(), key=lambda g: -len(g[1])):
            print(f"  [{len(members)}x] {sig}")
            print(f"        e.g. {members[0][0]}: {members[0][1]}")
            print(f"        jobs: {', '.join(m[0] for m in members)}")
            print(f"        logs: verif/results/<job>/sim.log\n")

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
