# riscv-core-pipelined

A 5-stage pipelined RV32I CPU in SystemVerilog, with forwarding, load-use stalls, branch flushes and a DE1-SoC build. The current work verifies it with UVM, using Spike as the reference, then uses that environment to add a branch predictor safely.

Read `docs/PLAN.md` before starting any task. It holds the spec, the phases and the tests. `README.md` describes the CPU as it is today.

## Current status

Update this section at the end of every session.

- **On hold since 2026-12-28, at the user's request.** The UVM work stays on the `uvm-verification` branch; do not continue it until the user says so
- Phase: 2 (trace port, memory map, C)
- Last passing gate: phase 1, accepted 2026-12-27 with one open item: a fully green CI run (GitHub had no macOS runner for the test job)
- Next task when it resumes: `valid_D` is in `riscv_top.sv`; the user adds `valid_E`, `valid_M` and `valid_W`, then designs the trace struct. Until something reads `valid_D`, `make lint` fails with one `UNUSEDSIGNAL` warning
- UVM simulator: Verilator 5.054 + z3, UVM from `third_party/uvm-verilator` (see PLAN.md section 10, phase 1)
- Bug hunt: not started
- Known issues: see PLAN.md, section 3

## Who you are working with

An ECE undergraduate preparing for design verification and RTL internships.

- Knows: Verilog, timing, FSMs, how this CPU works.
- New to: UVM, constrained randomization, functional coverage, assertions, Spike, linker scripts.
- Works on macOS. The README's tools are Icarus Verilog, GNU Make and Surfer.

Explain a new tool or concept briefly the first time it comes up. Skip the basics listed above.

## Who writes what

The user must be able to defend this work in an interview, so they write the core.

| User writes; you explain, review and help debug | You may write |
| --- | --- |
| All RTL changes, including the trace port and predictor | Makefile, CI, setup scripts |
| Random instruction constraints and sequences | Linker script, startup code, `spike_run.sh`, Spike log parser |
| Scoreboard and coverage plan | UVM boilerplate: class shells, config, factory code |
| Assertions | Benchmarks, plots, docs |

- Write the right column in full without waiting to be asked, once its phase starts. Test it, then summarize how to use it in a few lines.
- For the left column, give the interface, a small worked example and hints. Do not write the full implementation unless the user explicitly asks.
- When a test fails, find the first instruction that differs, then the first wrong cycle, before proposing a fix.
- After each finished block, ask two or three interview-style questions about it.

## Blind bug hunt

In phase 6, a separate session plants 6 hidden bugs so the user can find them. PLAN.md section 9 has the process.

**If you were asked to plant the bugs,** follow the prompt in section 9 exactly. Reveal nothing about them.

**In every other session, until the user says the hunt has been scored:**

- Never open `~/bug-hunt-answers.md`.
- Never diff, log or blame the `bug-hunt` branch, and never compare its RTL with `main` or with the original code in memory or Git history.
- If you notice a likely bug by reading the RTL, do not say so. Guide the user from the failing trace and waveform instead.
- Give hints in small steps: which signal to look at, then which cycle, then which stage. Name the cause only if the user asks for the answer.
- Improvements to tests go on `main`. Bug fixes stay in the bug-hunt folder. Never merge or push that branch.

## Rules

1. `docs/PLAN.md` is the contract. Propose changes to it before changing code.
2. Expected results come from Spike or the RISC-V specification, never from the RTL.
3. Never weaken, skip or delete a failing test, assertion or coverage bin to get a pass. Report it.
4. `make test` must pass after every RTL change. So must `make fpga-sim` once an RTL or I/O change touches the board wrapper or its demo program.
5. Show the output before saying something works.
6. Report only measured numbers, with the command and seed.
7. Log every real bug found in `docs/BUGS.md`: symptom, cause, fix, and the test that caught it. Planted bugs go in `docs/BUG_HUNT.md`. Never mix the two.
8. Do not start stretch work unless the user asks.
9. Ask before adding dependencies, committing or pushing.

## Commands

These exist today:

- `make test`: 7 directed programs in Icarus Verilog
- `make waves T=test_alu`: waveform for one program
- `make fpga-sim`: board wrapper simulation
- `make lint`: Verilator lint; waivers with reasons in `lint/verilator.vlt`
- `make uvm-smoke SEED=<n>`: phase 1 UVM tool check
- `make elf C=matmul`: build `sw/c/<name>.c` into an ELF and two hex files in `build/sw`
- `make spike-run C=matmul`: run that program on Spike alone

These are to be created by the plan:

- `make riscv-tests`: official instruction tests
- `make run-elf ELF=<path>`: run a compiled program; print its result, cycles and CPI
- `make spike-check ELF=<path>`: compare the CPU's trace with Spike
- `make uvm TEST=<name> SEED=<n>`: one UVM run; add `RTL_DIR=<path>` to test another copy of the RTL
- `make uvm-regress`: many seeds, merged coverage

## RTL conventions

- Match the existing style: one module per file, types in `riscv_pkg.sv`, stage suffixes `_F _D _E _M _W`.
- New source files go in the Makefile's `RTL_SRC` list and the Quartus `.qsf`.
- IF/ID and ID/EX use a synchronous reset on purpose, because of Quartus error 10200. Do not change that.
- New parameters keep today's behaviour as their default.
- The design must still compile in Icarus Verilog.
