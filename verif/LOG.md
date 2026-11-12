# Verification log

Branch `verification`. Simulator: Icarus Verilog 13 via cocotb 2.1.0 (Python 3.14 venv in `verif/.venv`).
Run anything with: `verif/.venv/bin/python verif/sim.py <test_module> [--seed N] [--waves]`

## Starting point (2026-10-19, 18:49)

- 5-stage pipelined RV32I core: forwarding MEM→EX and WB→EX, write-first regfile bypass, 1-cycle load-use stall, branches/jumps resolved in EX (2-cycle flush).
- Existing tests: 7 directed programs (`make test`, all pass) with hand-computed expected register/memory values, checked after a fixed number of cycles. Plus a board-level counter simulation (`make fpga-sim`, passes).
- Weaknesses of the existing tests: fixed cycle count (a hang looks the same as a slow program), only end state is checked, expected values are worked out by hand, and gaps (no SLTIU, shift by 0/31, SB/SH only at byte offset 0, little hazard coverage).

## Step 0: tool check (18:49 → 18:55, ~6 min)

- Created branch `verification`, venv with cocotb 2.1.0 + pytest.
- `verif/sim.py`: single entry point that builds and runs any cocotb test module (one source list, one place to change simulator).
- `verif/tb/cpu_env.py`: loads a program into IMEM through VPI (no recompile per program), starts clock, resets, reads registers and data memory.
- `verif/tb/test_smoke.py`: runs the FPGA counter program; checks io_out steps 1, 2, 3 with a timeout per step, then checks x5 and x6. **PASS**, 65,543 cycles per count (matches the SV board testbench). `--waves` writes an FST.

### Issue: register file not readable by name (testbench infrastructure)
- **Symptom:** `dut.rf.rf[5]` raised `TypeError: get_handle_by_name() argument 1 must be str, not int`.
- **How found:** first smoke-test run, after the program had already counted correctly.
- **Root cause:** the regfile instance and its array are both named `rf`. Looking up `rf` inside `rf` returned the instance again (Icarus/cocotb name-lookup quirk). Not a CPU bug.
- **Fix:** find the array by iterating the instance's children (`cpu_env._regfile_array`).

### Waveform walkthrough (18:55 → 20:35)
Traced the counter program in Surfer and confirmed each hazard mechanism in a real run:
- Forwarding from WB (`forwardAE=01`) and MEM (`forwardBE=10`) into `sw x5, 0(x6)` at 60 ns; MEM wins over WB when both write x7 (110 ns).
- 1-cycle load-use stall (`lw x7` → `addi x7`): `stallF`, `flushE`, `pc_F` held.
- 2-cycle flush on every taken `bne` and on `jal`: the delay loop costs 4 cycles per iteration (2 useful + 2 wrong-path fetches).
- Store/reload around the first `io_out` change (655,490–655,530 ns).
- Observed but harmless: X on the store-data bus while `mem_write` = 0 (an `addi` whose immediate bits decode as rs2 = x31, never written); `forwardBE` false match during `jal` (its immediate bits look like rs2). Same root cause as the conservative load-use stall: the hazard unit doesn't know which instructions really read rs2.

## Step 1: verification plan (20:35 → 23:18, including a deep dive on hazards)

- `verif/VERIFICATION_PLAN.md`: ALU (A1–A7), instructions (I1–I12), hazards by forwarding distance (H1–H10), reset (R1–R3), invariants for assertions (V1–V3), out-of-scope limitations, next steps. Each row: feature, what could go wrong, how it's tested, status.
- Finding from the plan: the original 7 directed tests only partially cover most instruction and hazard rows (SLTIU, shift by 0/31, byte offsets 1–3, backward branches, forwarding distances 2 and 3 untested).
- Added V1 from the step 0 waveform: X on the store-data bus is a bug only when `mem_write` = 1.
- Hard stop moved from 12:30 AM to 3 AM (user's call).

## Step 2: self-checking ALU testbench (23:18 → 09:20 next morning, with a night's break)

- `verif/tb/test_alu.py`, toplevel `alu`. Reference model = `alu()` from `verif/iss.py` (written from the RISC-V spec, not from the RTL); only the `alu_control` encoding is shared. Checks `result` and `zero` on every vector; codes 11–15 expected to output 0 (plan A7).
- `alu_directed`: all 16 codes × every pair of 8 edge-case operands (0, 1, −1, 0x7FFFFFFF, 0x80000000, 0xAAAAAAAA, 0x55555555, 0x11111111), plus 3 shift ops × 8 operands × 6 shift amounts (0, 1, 31, 32, 35, 0xFFFFFFE1) = 1,168 vectors.
- `alu_random`: 10,000 vectors per run, 1 in 4 operands drawn from the edge-case list (biased random). Seed always printed with the replay command; same seed confirmed to replay identical vectors.
- Result: **1,168/1,168 directed and 10,000/10,000 random pass** (seed 564446284). ~0.14 s per run.
- Lesson from picking edge cases: the first draft used 0x10000001 for "signed vs unsigned" (bit 31 is 0, so it's positive both ways) and 0x11111111 for "overflow" (nowhere near the top of the range). Edge cases come from where each operation's behaviour changes: 0/±1, the signed boundary 0x7FFFFFFF/0x80000000, alternating bit patterns, shift width limits.

## Step 3: bug injection / mutation testing (09:30 →)

One bug at a time in `rtl/core/alu.sv`, testbench run, then `git restore`. RTL confirmed clean after each.

| # | Bug injected | Caught by | Vectors failed | Why those vectors |
| --- | --- | --- | --- | --- |
| 1 | SLT compares unsigned: `($signed(a) < $signed(b))` → `(a < b)` | `alu_directed` and `alu_random` | 30/1168 directed, 310/10000 random (seed 1491593714) | Only pairs where exactly one operand has bit 31 set: 3 negative × 5 non-negative edge values × 2 orders = 30. Same-sign pairs compare the same either way. |
| 2 | SLL shift amount `b[4:0]` → `b[3:0]` | `alu_directed` and `alu_random` | 30/1168 directed, 307/10000 random (seed 1941634032) | Only shift amounts with bit 4 set (31, 0x55555555→21, 0x11111111→17). 32, 35 and 0xFFFFFFE1 have bit 4 = 0 and pass. Only SLL failed (SRL/SRA untouched), so per-op reporting pointed straight at the bug. |
| 3 | `zero` flag ignores bit 31: `(result == '0)` → `(result[30:0] == '0)` | `alu_directed` and `alu_random` | 55/1168 directed, 78/10000 random | Only results exactly 0x80000000 (e.g. `ADD 0 + 0x80000000`, `0x7FFFFFFF + 1`, `PASS_B 0x80000000`). `result` was correct every time; only `zero` was wrong, so a testbench checking just `result` would have missed it. Uniform random almost never produces 0x80000000 (~1 in 4 billion); all random catches come from the biased edge-case operands. |

**Outcome (09:44):** 3/3 injected bugs caught by both directed and random tests; no coverage hole found at ALU level. Each bug failed only its own op, with the failing inputs in the message.

## Step 5: regression script (09:44 → 09:53)

- `verif/run_regression.py`: 12 jobs in ~4 s. Smoke test; ALU testbench with a fixed seed (12345, catches "it used to pass") plus 3 fresh random seeds (explore new vectors; seed in the job name for replay); the 7 original directed programs through the SV testbench (`legacy_*`).
- Per-job pass/fail from cocotb `results.xml` or `RESULT: PASS`; a compile error or zero tests run counts as FAIL. Full logs per job in `verif/results/<job>/`. Exit code non-zero on any failure.
- Triage: failures grouped by signature (hex values and numbers masked), largest group first.
- Clean run: **12/12 pass**. Failure path checked on a bugged copy of the ALU (SLT unsigned): 4 failing ALU jobs → **1 signature**, exit code 1. User re-injected the SLT bug in the real RTL: all ALU jobs failed with the same message; restored, clean rerun passed.

## Not done in this sprint
- Step 4 (CPU-level self-checking programs per instruction group and forwarding distance): plan rows written (I1–I11, H1–H10), programs not written.
- Steps 6–7 (Verilator code coverage, SVA assertions V1–V3): not started.
- No functional bug found in the CPU. ALU passes everything; CPU-level coverage still relies on the 7 original directed programs.
