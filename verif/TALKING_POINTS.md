# Interview talking points: AMD Central DFX, ASIC Engineering Intern

Everything below was actually done on 2026-10-19/20 and is recorded in `verif/LOG.md`. Nothing here is claimed beyond that.

## Numbers to have ready

| What | Number |
| --- | --- |
| Design | 5-stage pipelined RV32I, 37 user-level instructions; forwarding from MEM and WB, write-first register file bypass, 1-cycle load-use stall, 2-cycle flush on taken branches/jumps |
| ALU testbench | 8 edge-case values + 6 shift amounts, every op on every combination = 1,168 directed checks; plus 10,000 random checks per run; ~0.15 s |
| Bug injection | 3 of 3 caught: SLT made unsigned (30 directed failures), shift amount `b[3:0]` (30), `zero` flag ignoring bit 31 (55) |
| Regression | 12 jobs in ~4 s: smoke test, ALU with a fixed seed + 3 fresh seeds, 7 original directed programs |
| Tools | cocotb 2.1 (Python testbenches) on Icarus Verilog 13; Surfer for waveforms |

## "How did you test your CPU?"

> "At first I only ran a counter program on the FPGA, plus a few directed programs that checked register values after a fixed number of cycles. That's really smoke testing: the expected values were hand-computed, and a hang looked the same as a slow program. So I built a proper verification flow.
>
> First I got the CPU running under a Python cocotb testbench on Icarus, with timeouts so a hang counts as a failure. I traced the counter program in the waveform and confirmed forwarding from both stages, the load-use stall and the branch flush on real code.
>
> Then I wrote a verification plan: every instruction group and hazard, what could go wrong, how it's tested and its status. At the unit level I built a self-checking ALU testbench: I picked 8 edge-case operand values and 6 shift amounts, and the testbench runs every operation on every combination of them (about 1,200 directed checks), plus 10,000 biased-random checks per run, compared against a reference model I wrote from the RISC-V spec, with the seed logged so any failure replays exactly. I proved the testbench works by injecting three bugs; all were caught. A Python regression script runs everything and groups failures by signature. Everything passes. The next step is CPU-level self-checking programs for each instruction group and forwarding distance; that part of the plan is written."

## "How do you know your tests are any good?"

> "I injected bugs on purpose, one at a time. Making SLT compare unsigned failed 30 directed vectors: exactly the pairs where one operand is negative and the other isn't, because same-sign pairs compare the same either way. Truncating the shift amount to 4 bits was caught only by shift amounts with bit 4 set, so 32 and 35 alone would have missed it. The subtle one was breaking the `zero` flag for results of exactly 0x80000000: the result was correct, only the flag was wrong. A testbench that checked only `result` would have passed it. That's why I check every output."

Also: the testbench logs vectors per operation, so "it passed" comes with proof that every op was exercised (a basic form of functional coverage).

## "How do you know your reference model is correct?"

> "I don't assume it's correct. It's an independent implementation written from the spec, so a bug would have to be identical in both to slip through. The model has its own asserts on hand-worked spec cases like wraparound, shift masking and signed vs unsigned. When the model and the RTL disagree, the spec decides, and I debug both. The remaining risk is that I wrote both, so a misreading of the spec could be shared. That's why the next step is comparing against Spike or the official compliance suite."

Follow-up, "how do you know they won't share a bug?": coding slips are unlikely to be shared because the two compute differently (RTL subtracts with `a + ~b + 1` through a shared adder; Python subtracts and masks). The real risk is a shared *misreading of the spec*, since I wrote both. Bug injection can't detect that. A reference someone else wrote (Spike, riscv-arch-test) can. That's why industry keeps designers and verifiers separate.

Never say "the model is right": the spec is the referee. Bug injection also backs the model up: it knew the right answer at every injected bug's tricky inputs.

## "Directed vs random?"

> "Both. Directed vectors hit the boundaries I know about: 0, ±1, 0x7FFFFFFF and 0x80000000, alternating bit patterns, shift amounts 0, 31, 32 and values with junk in the upper bits. Random finds combinations I didn't think of. Pure uniform random almost never hits a boundary, though: a random result equals 0x80000000 about once in 4 billion. So 1 in 4 random operands is drawn from the edge-case list. That bias is what let random catch the `zero` flag bug. The seed is always printed with the replay command."

Honest learning moment, if asked: my first edge-case picks were wrong. I used 0x10000001 for "signed vs unsigned", but bit 31 is 0, so it's positive either way. The lesson: pick values where each operation's behaviour changes, not values that look special.

## "Tell me about a bug you found."

Be straight: **no functional bug turned up in the CPU.** The ALU passes everything, and the CPU-level programs aren't written yet. Things you did find and can talk about:

1. **Testbench bug.** Symptom: reading the register file from Python raised a type error. Root cause: the register file instance and its array are both named `rf`, and looking up `rf` inside `rf` returned the instance again (Icarus/cocotb name lookup). Fix: find the array by walking the instance's children. Lesson: verification infrastructure has bugs too, so check it before trusting it.
2. **Waveform observation that became a rule.** The store-data bus showed X during a delay loop. I traced it: an `addi` whose immediate bits decode as rs2 = x31, a register never written. It's harmless because the memory's write enable is 0. It *would* be a bug if the bus were X while write enable is 1, so I added that to the plan as an invariant for an assertion.
3. **Conservative hazard detection.** The same cause produces a false forwarding match during `jal` and occasional unnecessary load-use stalls: the hazard unit compares rs2 even for instructions that don't read it. That costs performance, never correctness. An extra stall is safe; a missing one is a bug.

## "Explain your hazard handling." (your strongest topic)

- **Distance decides the path.** 1 apart: forward from MEM. 2 apart: forward from WB. 3 apart: the register file's write-first bypass, because the write and the read happen in the same cycle. Each path is separate hardware, so each needs its own test.
- **Forwarding conditions.** Register numbers match, the older instruction really writes a register (stores and branches have bits where rd would be), and the register isn't x0. MEM wins over WB because it holds the newer instruction.
- **Loads can't be forwarded to the next instruction.** The data only exists at the end of MEM, and the MEM forward path carries the address. So: stall 1 cycle, bubble into EX, then forward from WB.
- **Branches resolve in EX, predict not-taken, 2-cycle flush.** Safe because the wrong-path instructions are in IF and ID, before any stage that changes state.
- **Subtle point.** A jump's return address is never forwarded from MEM. That's safe only because the 2-cycle flush delays the target instruction until the jump is in WB. Adding branch prediction would break that assumption.

## "A regression goes from 0 to 40 failures. What do you do?"

> "Group the failures by error message first. 40 failures are usually 2 or 3 root causes. I built that into my regression script: when I injected one SLT bug, every ALU job failed, and the script collapsed them into a single signature. Then check what changed since the last clean run: RTL, tools, scripts or machines. Reproduce one failure from the biggest group with its seed, decide whether it's a design bug or a flow problem, fix it or route it to the right owner, and confirm the whole group passes. Running a fixed seed alongside fresh seeds helps here: if the fixed seed starts failing, something changed in the design, not just the random stimulus."

## "What would you do next?"

1. CPU-level self-checking programs (plan rows I1–I11, H1–H10): one program per instruction group, one per forwarding distance and operand, flush tests with marker writes, loads and stores at every byte offset.
2. Lockstep comparison against a golden model: my Python ISS already models ALU, branches and jumps (it needs loads and stores), or Spike. Compare every retired instruction's PC and register write.
3. The official riscv-arch-test compliance suite.
4. Code coverage with Verilator (installed, and the RTL already compiles with it), and assertions for the invariants: x0 always 0, PC 4-byte aligned, no X on the store bus while writing.
5. Functional coverage of which forwarding paths and stalls actually fired.

## Connecting it to CDFX

- "Building the regression showed me why your team monitors regressions daily. Once tests are automated, the real work is triaging failures by signature and figuring out what changed."
- "Coverage analysis is the same question I faced: a passing test means nothing until you know what it exercised."
- **Visibility (the DFX link):** "On the FPGA I could only see the LEDs. In simulation I could see every pipeline signal, and that's how I understood the stalls and flushes. On real silicon you lose that visibility again, which is what design-for-debug and design-for-test features exist to win back."

## Do not claim

- CPU-level instruction or hazard programs (step 4): planned, not written.
- Code coverage numbers, assertions, the compliance suite, UVM, formal verification: none done.
- A functional bug found in the CPU: none found.

## Quick quiz (one-line answers)

| Concept | Why it exists |
| --- | --- |
| Verification plan | You can't know you're done without defining "done" |
| Self-checking testbench | Nobody reads waveforms for 10,000 vectors; the testbench decides pass/fail |
| Reference model | An independent answer; without it you only check what you worked out by hand |
| Directed vs random | Directed hits known edges; random finds what you didn't think of; biasing makes random hit edges |
| Seed | Makes a random failure reproducible |
| Bug injection | Proves the tests can actually fail |
| Assertion | Catches a rule violation in the cycle it happens, not thousands of cycles later |
| Code vs functional coverage | Code: which RTL lines ran. Functional: which behaviours (ops, hazards, edge values) were exercised |
| Regression | Reruns everything automatically, so what used to work and broke is caught right away |
| Triage by signature | Many failures, few root causes: group, then debug one per group |
| Simulation before FPGA | Full visibility in simulation; on the FPGA you only see the pins |
