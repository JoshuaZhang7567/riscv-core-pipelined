# Progress log

What was done, what went wrong and why, and what to be able to explain.
Only measured results are recorded here. The plan itself is in `PLAN.md`;
real bugs also go in `BUGS.md`.

## Status

| Item | State |
| --- | --- |
| Phase | **On hold since 2026-12-28.** 2 (trace port, memory map, C). Phase 1 gate accepted with one open item: a fully green CI run |
| `make test` | 7 passed, 0 failed |
| `make fpga-sim` | PASS (65,543 cycles per count with SW = 0, 131,079 with SW = 1) |
| `make lint` | **fails** with 1 warning: `valid_D` is not read by anything yet (clean at `e767565`) |
| `make uvm-smoke` | PASS, 1,000 items, 100% covergroup coverage (23/23 bins) |
| Git | `main` has the cleanup (`c050285`). Phase 1 is `e767565` on `uvm-verification`; phase 2 work so far is the commit after it |
| Next | `valid_E`, `valid_M`, `valid_W`, then the trace port |

---

## 2026-12-25: repository cleanup

### Done

- Added `PLAN.md` and `CLAUDE.md`.
- Removed `verif/` (Python ISS and cocotb sprint), which Spike and UVM replace. It is kept at the Git tag `cocotb-sprint`.
- RTL and testbenches tidied with no logic change: headers, indentation, one port per line, ASCII comments, dead package code removed, the `rf` instance renamed `reg_file`. Checked by comparing the code with comments and whitespace removed, and by identical Icarus compile messages before and after.
- `tools/gen_test.py` renamed `tools/rv32i_asm.py`. Fixed the cycle counts in `generate_tests.py`, so it now rebuilds all 15 test files byte for byte.
- Committed (`c050285`) and moved `main` to it. Verification work continues on `uvm-verification`.

### Issues

| Issue | Cause | Resolution |
| --- | --- | --- |
| `generate_tests.py` no longer reproduced the committed `.expected` files | Its cycle counts were from the single-cycle CPU; the pipeline needs more cycles | Updated the counts to match the committed files |
| Lint name clash `rf` inside `regfile` | Instance and array had the same name | Instance renamed `reg_file` (testbench path is now `dut.reg_file.rf`) |
| Possible race when loading programs (**open**) | At time 0, `imem` fills itself with NOPs while the testbench loads the program into the same memory; the order is not guaranteed | Passes in Icarus today. Fix it in phase 2, when program loading changes |

---

## 2026-12-26: phase 1, tools

### Done

- Installed Verilator 5.054 (was 5.052), z3 5.5.0, RISC-V GCC 16.2.0 (with the `rv32i/ilp32` library) and Spike 1.1.1-dev.
- Added the UVM library as a Git submodule, pinned: `third_party/uvm-verilator` at `5d72b66`.
- `make uvm-smoke`: a UVM test with constrained `randomize()`, a covergroup with a cross, and `$system`. It does not use the CPU.
- `make lint`: Verilator `-Wall` on the core and on the board wrapper, with waivers only for intentional design choices, each with its reason (`lint/verilator.vlt`).
- CI workflow: `make test` + `make fpga-sim`, and `make lint`, as two jobs on macOS.
- Your RTL fixes: moved `import riscv_pkg::*` into each module header (8 files; done by Claude at your request) and removed `cout` from the ALU (done by you).

### Checks that the tools can fail, not only pass

| Check | Result |
| --- | --- |
| Added a coverage bin that can never be hit | Coverage dropped to 88.9%, the expected value |
| Ran a test name that doesn't exist (forces `UVM_FATAL`) | `make uvm-smoke` reported FAIL |
| Removed the UVM submodule | `make uvm-smoke` printed how to fix it |
| Added an unused signal to `dmem` and to the board wrapper | Lint caught both, so the waivers aren't too broad |
| Compile error with old results still in `build/` | `make test` now fails (see BUGS.md #1) |

### Issues

| Issue | Cause | Resolution |
| --- | --- | --- |
| Every `randomize()` failed | Verilator solves constraints with an external tool, z3, which wasn't installed | Installed z3 |
| A `UVM_FATAL` run exited with code 0 | UVM ends every run with `$finish`, on every simulator | `make uvm-smoke` also checks the error and fatal counts in the log |
| `inside {a, b, c}` came out about 39% / 39% / 22% on 6 seeds | Bias in how the solver picks a solution | Use `dist` with equal weights: about 1/3 each. Check distributions in coverage |
| `get_coverage()` on one coverpoint or cross: "Unsupported" | Not implemented in Verilator 5.054 | Use the whole-covergroup number in code; per-bin results come from `verilator_coverage --report hier` |
| Official UVM (`uvm-core`) DPI code wouldn't build | It has no Verilator backend, and macOS has no `malloc.h` | Chose the `uvm-verilator` fork (has the backend) and added a one-line `malloc.h` shim |
| DPI link error: undefined `vpi_*` functions | UVM's DPI code uses the VPI | Build with `--vpi` |
| A comment starting with "Verilator" broke the build | Verilator reads such comments as pragmas | Reworded the comment |
| Lint waiver for `rst_sync` didn't match | The warning names the signal `'de1soc_top.rst_sync'` | Fixed the waiver pattern |
| **`make test` reported 7 passed while the RTL didn't compile** | Old `.pass` files and logs in `build/` were counted | `make test` compiles first and stops on failure. Logged in BUGS.md #1 |
| First CI run: test job cancelled after 15 minutes, never started | GitHub had no free macOS runner (its own annotation on the job says so). The lint job got one after 10 minutes and passed | Not a code problem. Re-run the job; move it to Linux if this keeps happening |
| Removing `cout` left a 33-bit sum assigned to 32 bits (`WIDTHTRUNC`) | `{1'b0, a}` and `33'd1` were only there to hold the carry | You made the operands 32 bits. Lint is clean |

---

## 2026-12-27: phase 2 starts

### Done

- Phase 1 gate accepted with one open item (a fully green CI run).
- Linker script, startup code, `tools/elf2hex.py`, and an 8 x 8 matrix multiply in C (`sw/c/`). The Mac build of the same source generates the expected results.
- `make spike-run C=matmul` passes on Spike. It has **not** run on the CPU yet: that needs the trace port and the memory map change.
- Checked that it can fail: with 3 of the 64 expected values changed, Spike reports exit code 3.
- `valid_D` added to the IF/ID register (done by you).

---

## 2026-12-28: UVM work put on hold

- Everything so far is committed on `uvm-verification`. `make test` passes 7/7 with `valid_D` in place.
- To resume: add `valid_E` to ID/EX (cleared by `reset || flushE`, otherwise a copy of `valid_D`), then `valid_M` and `valid_W`.

---

## Learning objectives

Things to be able to explain in an interview. ✅ = covered in a session,
❓ = asked but not yet answered.

### Constrained-random stimulus

- ✅ What a constraint is, and why the test re-checks every randomized item itself instead of trusting the solver.
- ✅ `dist` weights (`:=` per value, `:/` shared across a range) versus `inside`, and why to check the actual distribution in coverage.
- ✅ Why every random run needs a printed seed (`SEED=<n>` replays it exactly).

### Functional coverage

- ✅ A covergroup is sampled explicitly; each bin is a counter, and a bin is covered once its count is at least 1.
- ✅ Bins are chosen where hardware tends to break (0, -1, the minimum and maximum values); ordinary values share one bin.
- ✅ A cross records combinations (3 × 5 = 15 bins) and finds gaps that each coverpoint alone hides.
- ✅ How the percentage is computed: the average of the coverpoints and crosses, which is why the failure test showed 88.9%.
- ✅ Impossible cross bins are marked `ignore_bins`, with a written reason.
- ❓ If `cp_op` got a 4th bin, how many cross bins would `x_op_imm` have?

### UVM and regressions

- ✅ The exit code isn't enough: the report counts decide pass or fail.
- ✅ A test harness must fail when it can't run: a compile error must never look like a pass (BUGS.md #1).
- ❓ A UVM run printed `UVM_FATAL` but exited with code 0. Why, and how does your flow still catch it?

### Lint and CI

- ✅ What lint catches that simulation doesn't (it checks every line, not only the paths a test runs).
- ✅ When to waive a warning (an intentional design choice, with a reason) and when to fix it (everything else).
- ✅ `WIDTHTRUNC` and why silent truncation is a classic bug source.
- ✅ CI runs on a fresh machine for every push, and sees only exit codes.
- ✅ Why tests and lint are separate CI jobs.
- ❓ Why fix the package imports before the testbench and RTL are compiled together?

### SystemVerilog and RTL

- ✅ A package imported at file scope leaks into every file compiled after it; inside a module header it stays local to that module.
- ❓ Why does `a + ~b + 1` compute `a - b`?

### Tools and reproducibility

- ✅ Spike is the reference model, and a program ends by writing `tohost`.
- ✅ A Git submodule pinned to a commit means every clone gets the same UVM library.
- ❓ Your `inside` constraint came out 39/39/22. Why does that matter, and how would you notice it on a real project?
