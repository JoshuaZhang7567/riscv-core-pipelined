# Verification plan and spec

## 1. Goal

A UVM environment runs constrained-random RV32I programs on the CPU, checks every completed instruction against Spike, and reports functional coverage. That environment then proves a new branch predictor is correct, with CPI measured before and after.

**In scope:** trace port, `riscv-tests`, UVM with Spike as the reference, assertions, coverage, a blind bug hunt, load-use stall fix, branch predictor, compiled C programs.

**Out of scope:** interrupts, exceptions, CSRs, caches, multiply, synchronous memories, full formal proof.

**Time budget:** about 62 hours of work in 14 calendar days at about 4.8 project hours a day. That leaves one spare day.

Do not describe the CPU as "completely verified." Say what was tested and what the coverage was.

## 2. Starting point

Checked on 2026-12-24 at commit `3041222`:

- All 7 directed programs pass.
- 37 of the 40 RV32I instructions are implemented. `FENCE`, `ECALL` and `EBREAK` are no-ops.
- Verilator lint shows no functional problems in the RTL. It does show unused signals and one name clash (`rf` inside `regfile`).
- On a scratch copy with the section 5 memory-map change, C compiled by GCC and Clang ran correctly. A quick set of 300 random programs matched Spike on every register write.

So expect few functional bugs in the existing CPU. The environment proves its worth through the blind bug hunt (section 9) and the new predictor. That quick set was a feasibility check, not project work: do not count it in the results.

## 3. Known issues

| Issue | Where | Effect | Plan |
| --- | --- | --- | --- |
| Unneeded load-use stalls | `hazard.sv` compares `rs1D` and `rs2D` even when the instruction has no such register. After `lw x5`, `addi x6, x1, 5` stalls because its immediate looks like `x5`. | Lost cycles only | Phase 7 |
| Link value is not forwarded from MEM | `forwardAE` and `forwardBE` select `alu_result_M`, but `JAL` and `JALR` write PC + 4. This is safe today only because every jump flushes the two instructions behind it. | None today; **wrong results once a predictor removes the flush** | Fix before the predictor |
| Out-of-range addresses wrap | `dmem` and `imem` ignore upper address bits | Hides software bugs | Assertion in phase 5 |
| Misaligned accesses are not trapped | Whole design | Differs from Spike | Never generate them |
| Registers have no reset value | `regfile.sv` | X values until first write | Test programs set all registers first |

## 4. Trace port

Add one output that reports each instruction as it completes in WB. Every checker uses it.

| Field | Meaning |
| --- | --- |
| `valid` | A real instruction completed this cycle, not a bubble |
| `pc`, `instr` | Which instruction |
| `next_pc` | Address of the instruction that should follow |
| `rd_we`, `rd`, `rd_wdata` | Register write; `rd_we` is 0 when `rd` is `x0` |
| `mem_we`, `mem_re` | Store or load |
| `mem_addr`, `mem_mask`, `mem_wdata` | Memory access; `mem_mask` has one bit per byte of the word |

- Define it as a packed struct in `riscv_pkg.sv`.
- This needs a new `valid` bit in every pipeline register. It is cleared by reset, by a flush, and by the bubble inserted on a stall.
- Bubbles currently look like real `NOP`s, so `valid` cannot be worked out from the instruction.
- `next_pc` is resolved in EX and carried down the pipeline.
- The port must not change the CPU's behaviour. On the FPGA, leave it unconnected.

## 5. Memory map

Spike and compiled programs expect memory at `0x8000_0000`, which is where the CPU's I/O is now. Two small changes fix this:

1. Add a `RESET_PC` parameter to `riscv_top` and `pc`. The default stays 0, so existing tests do not change.
2. Move I/O to `0x1000_0000`, decoded as `addr[31:28] == 4'h1`. Update `gen_led_counter.py`, the generated hex and the README.

| Region | Address in UVM, C and Spike runs | Size |
| --- | --- | --- |
| Instructions, `RESET_PC` | `0x8000_0000` | 64 KB |
| Data | `0x8001_0000` | 64 KB |
| I/O | `0x1000_0000` | 8 bytes |

Set `IMEM_DEPTH` and `DMEM_DEPTH` to 16384 for these runs. The two memories stay separate. They just look like one address space, which works because each uses only the low address bits.

Consequences:

- Loads cannot read instruction memory, so link `.rodata` into the data region.
- A program becomes two hex files, one for each memory. The testbench loads both.
- A program ends by storing to `tohost`, the first word of data memory.

Linker script that worked:

```
OUTPUT_ARCH(riscv)
ENTRY(_start)
MEMORY {
  IMEM (rx) : ORIGIN = 0x80000000, LENGTH = 64K
  DMEM (rw) : ORIGIN = 0x80010000, LENGTH = 64K
}
SECTIONS {
  .text : { *(.text.init) *(.text*) } > IMEM
  .data : { *(.tohost) *(.rodata*) *(.srodata*) *(.data*) *(.sdata*)
            *(.sbss*) *(.bss*) *(COMMON) . = ALIGN(4); } > DMEM
  _stack_top = ORIGIN(DMEM) + LENGTH(DMEM);
}
```

Spike command that worked:

```
spike --isa=rv32i -m0x80000000:0x20000 -l --log-commits --log=spike.log prog.elf
```

- The program must define both `tohost` and `fromhost`, and end by writing 1 to `tohost`.
- Skip Spike's first few log lines. They come from its boot code at `0x1000`.
- A register that was never written is 0 in Spike and X in the CPU. Compiled C saves such registers to the stack, so the startup code must set every register to 0.

## 6. UVM environment

The CPU has no bus, so the stimulus is a whole program loaded into memory, not a stream of bus transactions. Spike runs each program first, and the scoreboard compares the CPU with Spike's results.

```
sequence ──> sequencer ──> driver ──> writes program ──> spike_run.sh ──> expected trace
                             |                                                  |
                             v                                                  |
                   loads memories, resets                                       |
                             |                                                  |
                            CPU                                                 |
                             | trace port                                       v
                             └──────> monitor ──────────────────────────> scoreboard
                                         └──> coverage
```

### 6.1 Random programs

- `rv_instr`: one random instruction. Constraints cover the instruction type, registers and immediate.
- `rv_program`: a setup section that gives `x1`-`x31` random or extreme values, then 200 to 1,000 random instructions, then the `tohost` store.

Rules that keep programs legal and finite:

- Two registers are reserved: one holds the data base address, the other counts loops. Random instructions may read them but never write them.
- Loads and stores use the base register with an aligned offset inside a 2 KB window.
- Branches and `JAL` go forward to an instruction in the same program. Loops are generated only as a block with a fixed count.
- `JALR` always follows instructions that set up its target. Sometimes make the sum odd, so that clearing its lowest bit gives the real target.
- No `ECALL`, `EBREAK`, misaligned access or I/O access.

Constraints that make programs useful:

- Source registers come from the last three destinations about 60% of the time, to create hazards.
- Some instructions write `x0`.
- Immediates and register values favour extremes such as 0, -1 and the largest and smallest values.

### 6.2 Checking against Spike

Steps for each random program:

1. The driver writes the program and its initial data to an assembly file.
2. It calls `tools/spike_run.sh` with `$system`. The script assembles and links the program, makes the two hex files, runs Spike, and converts its log to a simple expected trace.
3. The scoreboard reads the expected trace. The driver loads the same hex files into the CPU and releases reset.
4. The scoreboard compares each completed instruction as the monitor reports it.

The expected trace has one line per instruction: `pc`, `instr`, register write, and memory access. Derive `next_pc` from the following line and `mem_mask` from the instruction and address.

- Compare from the first instruction at `RESET_PC` up to and including the `tohost` store.
- Compare every trace field that applies to the instruction, not only register writes.
- Initial data must be in the program file, so that Spike and the CPU start with the same memory.
- Each program ends by loading back every word of its 2 KB data window. This catches stores that went to the wrong place.
- **Failures:** stop at the first difference, and print the last ten instructions and the seed.
- A run also fails if Spike or the assembler returns an error, if the expected trace is empty, if the CPU times out, or if the instruction counts differ.

If the simulator does not support `$system`, split it in two: one run writes the programs, a script runs Spike on them, and a second run replays them.

The parser script needs its own small test: a log with a load, a store, a branch and a write to `x0`.

### 6.3 Simulator

| Order | Simulator | Notes |
| --- | --- | --- |
| 1 | Verilator 5.054 or later | Free and runs on macOS. UVM and `covergroup` support are recent and partial, so prove them on day 1 |
| 2 | U of T's full Questa licence | Needs remote access to a Linux machine |
| 3 | EDA Playground | Last resort: it may not be able to run Spike, so expected traces would have to be made on the Mac and uploaded |

Questa Intel FPGA Starter does not license `randomize()` or `covergroup`. Icarus Verilog cannot run UVM, but keep it for `make test`.

If Verilator works, UVM can also run in GitHub Actions.

## 7. Coverage plan

| Item | Bins |
| --- | --- |
| Instruction | Each of the 37 |
| Hazard distance | Consumer 1, 2 or 3 instructions after the producer, crossed with `rs1` / `rs2` |
| Producer type | ALU, load, `LUI` / `AUIPC`, `JAL` / `JALR`, crossed with hazard distance |
| Newest value wins | Two producers of the same register, both still in the pipeline |
| Branches | Each type, crossed with taken / not taken |
| Hazard into a branch | Branch operand from an ALU result or a load, at distance 1 and 2 |
| Memory | Each load and store type, crossed with byte offset |
| Load after store | Same address, 1 and 2 instructions apart |
| Shift amount | 0, 1-30, 31 |
| Operand values | 0, 1, -1, largest and smallest signed values |
| Writes to `x0` | ALU, load and jump, followed by a read of `x0` |

Some crosses cannot happen. A consumer cannot follow a taken jump at distance 1 or 2 except at its target. Mark each impossible bin as ignored and write the reason beside it. Explain any other empty bin in the README.

## 8. Assertions

Keep them in a separate module that is bound to the CPU.

- PC and IF/ID hold their values while stalled.
- A load-use stall lasts exactly one cycle and is followed by a bubble in EX.
- A taken branch or jump puts no wrong-path instruction in the trace.
- Each trace entry's `pc` equals the previous entry's `next_pc`.
- PC is always a multiple of 4.
- `x0` is never written.
- When MEM and WB both hold the needed register, MEM is forwarded.
- Data accesses stay inside data memory or I/O, and are aligned.
- No X values on the trace while `valid` is high.

## 9. Blind bug hunt

A separate Claude Code session plants 6 bugs without telling the user. The user then finds them using only the verification environment.

### Setup

- Do this only after phase 5 passes on the real CPU.
- The bugs live on a local branch called `bug-hunt`, in a second folder made with `git worktree add ../riscv-bug-hunt -b bug-hunt`.
- Tests always run from `main`, pointed at the other folder: `make uvm RTL_DIR=../riscv-bug-hunt/rtl`. The Makefile needs an `RTL_DIR` variable, default `rtl`.
- Never merge or push `bug-hunt`.

### Prompt for the planting session

> You are planting bugs for a blind bug hunt. Read section 9 of docs/PLAN.md. Create the bug-hunt worktree and plant 6 realistic RTL bugs there, from easy to very subtle, spread across hazards, forwarding, branches, loads and stores, and the ALU. Each bug must be reachable by legal programs under section 6.1. The code must compile and `make test` must still pass in that folder. Check that each bug, applied alone, makes at least one legal program give a wrong result. Do not leave hints in comments, names or commit messages. Write the answers to ~/bug-hunt-answers.md, with the file, the change, and a program that exposes each bug. Do not commit that file. Do not tell me what or where the bugs are, and do not show me any diffs or code. Reply only with "done" and the number of bugs.

Close that session when it finishes, and do not reopen it.

### Hunting

1. Run the regression against the bug-hunt folder.
2. For the first failure, find the root cause from the failing instruction and the waveform.
3. Write the entry in `docs/BUG_HUNT.md`: seed, symptom, root cause, fix, and time spent.
4. Fix it in the bug-hunt folder and repeat until 100 seeds pass.
5. Then, and only then, open the answers and score the hunt.
6. For any bug that was missed, improve the constraints, checks or coverage on `main` until the environment catches it.

Record how many bugs were found before opening the answers. That is the number to report, even if later improvements catch the rest.

Do not compare with `main`, view the branch's diff, or open the answers before step 5.

## 10. Phases and gates

A gate must pass before the next phase starts, unless a checkpoint says otherwise.

### Phase 1: tools (day 1, 5 hours)

- [x] Install Verilator 5.054 or later, a RISC-V GCC and Spike
- [x] Small UVM test with a constrained `randomize()`, a `covergroup` and a coverage report
- [x] Record the chosen simulator and its command here: Verilator 5.054 with z3 5.5.0 as its constraint solver, and the UVM library from `chipsalliance/uvm-verilator` (based on IEEE 1800.2-2020) pinned at `5d72b66` as the submodule `third_party/uvm-verilator`. Command: `make uvm-smoke SEED=<n>`
- [x] GitHub Actions runs `make test` and `make lint` on every push. First run (`e767565`): lint job green; the test job was cancelled because GitHub had no free macOS runner

Day 1 findings that later phases depend on:

- UVM ends every run with `$finish`, so the exit code is 0 even after a `UVM_FATAL`. Every UVM make target must also check the report counts in the log.
- A bare `inside {a, b, c}` constraint came out about 39% / 39% / 22% over six seeds. The same choice written as a `dist` with equal weights came out about 1/3 each, and `dist` weights were accurate in general. Check distributions in coverage instead of assuming they are uniform.
- `get_coverage()` works only on a whole covergroup, not on one coverpoint or cross. Per-bin results come from `verilator_coverage --report hier --filter-type covergroup coverage.dat`.
- Spike runs an rv32i ELF with the command in section 5 and exits when the program writes `tohost`.

**Gate:** the small UVM test prints coverage, and CI is green. If Verilator fails, try the next simulator the same day.

**Gate result, 2026-12-27:** accepted by the user with one open item. The smoke test passes and the lint job is green on GitHub. The test job never got a runner (GitHub capacity, not the code), and `make test` and `make fpga-sim` pass locally on the same commit. Still to do: get one fully green run. If macOS runners stay unavailable, move the test job to Linux after checking the design with its older Icarus.

### Phase 2: trace, memory map and C (days 2-3, 8 hours)

- [ ] `valid` bits and trace port
- [ ] `RESET_PC` and the I/O move
- [ ] Linker script, startup code and `make run-elf` (AI writes these). Linker script, startup code, `make elf` and `make spike-run` done 2026-12-27; `make run-elf` needs the trace port and memory map first
- [ ] A C matrix multiply that matches the same program run on the Mac

**Gate:** `make test` and `make fpga-sim` still pass, and the C result is correct.

### Phase 3: standard tests and Spike (day 4, 4 hours)

- [ ] `rv32ui` tests from `riscv-tests`, with a small header that ends by writing `tohost`
- [ ] Skip `fence_i` (needs writable instruction memory) and `ma_data` (misaligned); say so in the README
- [ ] `tools/spike_run.sh` and its log parser, with a parser test (AI writes these)
- [ ] `make spike-check` compares the CPU's trace with Spike, outside UVM

**Gate:** all other `rv32ui` tests pass, and the C program's trace matches Spike.

### Phase 4: UVM basics (day 5, 5 hours)

- [ ] Driver, monitor and one fixed program
- [ ] Scoreboard that compares the CPU with Spike's expected trace

**Gate:** three fixed programs pass through UVM. After the user removes MEM forwarding by hand, the scoreboard reports the right first failing instruction. Undo that change afterwards.

### Phase 5: random programs (days 6-7, 10 hours)

- [ ] `rv_instr` and `rv_program` with all constraints
- [ ] Assertions

**Checkpoint, end of day 7:** random programs run with the scoreboard active. If not, drop loops and `JALR` from the generator for now.

**Gate:** 100 seeds pass on the real CPU. Log any real bug found in `docs/BUGS.md`.

### Phase 6: bug hunt and coverage (days 8-10, 16 hours)

- [ ] Run the planting session (section 9)
- [ ] Hunt, fix and score
- [ ] Coverage plan implemented, and constraints tuned until reachable bins are hit
- [ ] Any missed bugs now caught
- [ ] `make uvm-regress` with merged coverage

Day 11 is spare. Use it for whatever has slipped.

**Gate:** the regression is clean on the real CPU, all 6 planted bugs are caught by the final environment, and coverage is explained.

**This is the point where the project is worth putting on a resume, about 48 hours in.**

### Phase 7: performance (days 12-13, 9 hours)

- [ ] Benchmarks: matrix multiply, sort, CRC and Fibonacci in C; record cycles, instructions and CPI
- [ ] Fix the unneeded stalls: compare only registers the instruction really reads
- [ ] Forward PC + 4 from MEM for `JAL` and `JALR`
- [ ] Branch predictor (section 11)
- [ ] Full regression after each change, plus new coverage for the predictor

**Gate:** the regression is clean, and CPI is recorded after each change.

### Phase 8: results (day 14, 5 hours)

- [ ] README: verification section, coverage table, bug hunt score, real bugs if any, CPI table
- [ ] Coverage report saved under `docs/`

**Gate:** a fresh clone reproduces the results.

## 11. Branch predictor

- A branch target buffer with 16 to 64 entries, read in IF. Each entry holds a valid bit, a tag, the target and a 2-bit counter.
- A hit with a counter of 2 or 3 predicts taken. Everything else predicts PC + 4.
- The prediction travels to EX. There, compare the predicted next PC with the real one, and flush only if they differ.
- A mispredict redirects to the real next PC, which may be PC + 4.
- Update the entry in EX, for real instructions only.
- Parameter `BP_ENABLE`, default 0, keeps today's behaviour.
- `JAL`, taken branches and `JALR` can all use the buffer. A wrong `JALR` target counts as a mispredict.

The flush conditions in `hazard.sv` change from "taken" to "mispredicted." The link-forwarding fix in section 3 must go in first.

New coverage: predicted taken / not taken crossed with actually taken / not taken, wrong target, two branches sharing an entry, and a consumer directly after a correctly predicted `JAL`.

## 12. If time runs short

Cut in this order:

1. Branch predictor
2. Unneeded-stall fix
3. Loops and `JALR` in random programs
4. Operand-value and shift coverage

Never cut the random programs, the Spike comparison or the bug hunt.

If no simulator can run UVM, write the same environment in cocotb and do not call it UVM.

If time is very short, plant 3 bugs instead of 6.

## 13. Stretch goals

Only when asked: synchronous memories so the FPGA can use block RAM, the standard multiply instructions, a `dot4` instruction, or AXI-Lite ports.

## 14. Working with the tensor compiler

The tensor-compiler repo uses this CPU as a target. Keep these stable, and note any change in both repos: the memory map, the `tohost` convention, and the output of `make run-elf`.

`make run-elf` prints one line a script can read:

```
RESULT status=PASS cycles=<n> instructions=<n>
```

It takes an optional `DUMP=<address>:<words>` and prints those data words in hex, so another tool can check array results.

## 15. Resume line

Use it only when each part works, with measured numbers:

> Built a UVM environment for a 5-stage RV32I CPU with constrained-random program generation, a scoreboard checked against the Spike ISA simulator, SystemVerilog assertions and [Y]% functional coverage. Detected [X] of 6 injected bugs that directed tests missed, then verified a new branch predictor that cut CPI from [A] to [B].

Always call the planted bugs "injected." Report real bugs separately, and only if there were any.

## 16. Decision log

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-12-24 | Program-level stimulus | The CPU has no bus to drive |
| 2026-12-25 | Spike is the reference model | Saves about 5 hours, and is independent of the user's own reading of the specification |
| 2026-12-25 | Blind bug hunt replaces a known list of planted bugs | Closer to real verification work |
| 2026-12-24 | I/O moves to `0x1000_0000` | Frees `0x8000_0000` to match Spike and standard linker maps |
| 2026-12-24 | Verilator first for UVM | Runs on macOS and in CI |
| 2026-12-25 | AI writes setup scripts | They are not the skills this project is meant to show |
| 2026-12-26 | Verilator 5.054 + `uvm-verilator` as a pinned submodule | Smoke test passed with full DPI and 0 UVM warnings. The official `uvm-core` 2020.3.1 also ran, but only with `UVM_NO_DPI`, because it has no Verilator DPI backend |
| 2026-12-26 | CI on macOS runners with Homebrew | Same Icarus and Verilator releases as local development |
| 2026-12-27 | Start phase 2 before the first fully green CI run | The only failure was GitHub runner capacity; everything passes locally |
