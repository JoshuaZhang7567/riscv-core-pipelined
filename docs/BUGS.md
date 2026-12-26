# Real bugs

Bugs found in the existing design or its test infrastructure. Planted bugs from
the blind hunt go in `BUG_HUNT.md`, never here.

## 1. `make test` passed when the design did not compile (test harness, not the CPU)

- **Found:** 2026-12-26, during phase 1.
- **Symptom:** with `alu.sv` failing to elaborate, `make test` printed
  `7 passed, 0 failed` and exited with 0.
- **Cause:** `make test` runs the tests with `$(MAKE) -k run` and ignores that
  step's result, then counts a test as passed if `build/<test>.pass` exists and
  `build/<test>.log` contains `RESULT: PASS`. When compiling failed, no test
  ran, so the `.pass` markers and logs from the previous successful run were
  still there and were counted.
- **Fix:** `make test` compiles first and stops with
  `FAIL  compile error, no tests ran` and a non-zero exit code if compiling
  fails. When compiling succeeds, every `.pass` marker older than the new
  simulation is rebuilt, so stale results cannot be counted.
- **Caught by:** noticed by hand: `make fpga-sim` failed on the same source
  tree while `make test` passed. Checked afterwards: with the stale markers
  present and a compile error in `alu.sv`, `make test` now fails; on a tree
  that compiles it still passes 7/7.
- **Impact:** CI could have shown green with RTL that does not compile.
