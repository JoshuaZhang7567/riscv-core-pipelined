# riscv-core-pipelined

A 5-stage pipelined **RV32I** RISC-V CPU core written in SystemVerilog, with
full data forwarding, load-use stall detection, and branch/jump flushing.
It is verified by a self-checking testbench and a Make-based regression
harness that runs every test program and reports a pass/fail summary with a
CI-friendly exit code.

![5-stage pipelined RV32I datapath](docs/CPU-Pipelined.png)

## Highlights

- **Classic 5-stage pipeline:** IF → ID → EX → MEM → WB, with pipeline
  registers between every stage.
- **Hazard unit:** forwarding from MEM and WB to EX, a 1-cycle stall for
  load-use hazards, and a flush on taken branches and jumps.
- **RV32I base integer ISA:** all computational, load/store, branch, and jump
  instructions (37 in total), including byte and halfword memory accesses
  with sign or zero extension.
- **Self-checking verification:** one universal testbench runs any program and
  checks registers and memory against an expected-results file.
- **One-command regression:** `make test` compiles once, runs every test, and
  exits non-zero if anything fails.

## Microarchitecture

### Pipeline stages

| Stage | What happens | Key modules |
|---|---|---|
| **IF** (Fetch) | Read the instruction at `PC`; compute `PC + 4`; choose the next PC | `pc`, `imem`, `adder`, `mux3` |
| **ID** (Decode) | Decode control signals, read the register file, generate the immediate | `control`, `regfile`, `immgen` |
| **EX** (Execute) | ALU operation with forwarded operands; resolve branches; compute branch/jump targets | `alu`, forwarding muxes, target `adder` |
| **MEM** (Memory) | Load from or store to data memory (byte / halfword / word) | `dmem` |
| **WB** (Writeback) | Select the ALU result, loaded data, or `PC + 4` and write it to the register file | result `mux3` |

The next PC is chosen from `PC + 4`, the branch/JAL target (`PC + imm`), or
the JALR target (`(rs1 + imm) & ~1`).

### Hazard handling

All hazard logic is in [`rtl/core/hazard.sv`](rtl/core/hazard.sv).

| Hazard | Detection | Resolution | Cost |
|---|---|---|---|
| **RAW data hazard** | An instruction in EX reads a register that an instruction in MEM or WB is writing | Forward the value to the ALU inputs (`forwardAE` / `forwardBE`). MEM has priority over WB because it holds the newer value. | 0 cycles |
| **Same-cycle write/read** | An instruction in ID reads the register being written back in WB | The register file forwards the write data straight to the read port (write-first) | 0 cycles |
| **Load-use** | A load in EX writes a register that the instruction in ID needs | Stall PC and IF/ID (`StallF`, `StallD`) and insert a bubble into ID/EX (`FlushE`) | 1 cycle |
| **Control** | A branch is taken, or a jump executes (resolved in EX) | Flush the two wrong-path instructions in IF/ID and ID/EX (`FlushD`, `FlushE`) | 2 cycles |

Branches are effectively predicted **not taken**: the pipeline keeps fetching
`PC + 4` and flushes only when a branch turns out taken. Forwarding and stall
checks ignore `x0`, which is hardwired to zero.

### Supported instructions

| Class | Instructions |
|---|---|
| Register–register | `ADD` `SUB` `SLL` `SLT` `SLTU` `XOR` `SRL` `SRA` `OR` `AND` |
| Register–immediate | `ADDI` `SLTI` `SLTIU` `XORI` `ORI` `ANDI` `SLLI` `SRLI` `SRAI` |
| Loads | `LB` `LH` `LW` `LBU` `LHU` |
| Stores | `SB` `SH` `SW` |
| Branches | `BEQ` `BNE` `BLT` `BGE` `BLTU` `BGEU` |
| Jumps | `JAL` `JALR` |
| Upper immediate | `LUI` `AUIPC` |

`FENCE`, `ECALL`, and `EBREAK` decode as no-ops.

### Memories

- **Instruction memory:** word-addressed ROM, 1024 words by default, loaded
  with `$readmemh`.
- **Data memory:** 4 KiB by default. Supports byte, halfword, and word
  accesses; loads are sign- or zero-extended.

Both sizes are parameters of `riscv_top`.

### Memory-mapped I/O

Addresses with bit 31 set go to I/O instead of data memory. Use full-word
`SW`/`LW`:

| Address | Access | Meaning |
|---|---|---|
| `0x8000_0000` | write (read back) | `io_out` register, a top-level output port |
| `0x8000_0004` | read | `io_in`, a top-level input port |

On the DE1-SoC, `io_out` drives the LEDs and 7-segment displays, and `io_in`
reads the switches.

### Current limitations

- No CSRs, exceptions, or interrupts, so `ECALL`/`EBREAK` do nothing.
- Misaligned loads and stores are not trapped.
- No branch predictor beyond the static not-taken fetch.

## Verification

### Self-checking testbench

[`tb/system/tb_riscv_universal.sv`](tb/system/tb_riscv_universal.sv) runs any
test program, selected with plusargs:

```bash
vvp build/tb_riscv_universal.vvp +HEX_FILE=sw/asm/test_alu.hex \
                                 +EXPECTED=sw/asm/test_alu.expected
```

It holds the CPU in reset while loading the program, runs for the number of
cycles given in the `.expected` file, then checks every expected value and
prints a single result line:

```
RESULT: PASS  sw/asm/test_alu.hex
```

The simulation ends with `$finish` (exit code 0) only if there were **no
failures and at least one check ran**. Anything else, including a missing or
unreadable input file, ends in `$fatal`, so `vvp` exits non-zero and the
failure is visible to scripts and CI.

### Expected-results format

The first line of each `.expected` file is the number of cycles to simulate.
Every line after that is one check:

```
<type> <address> <hex value>
```

| Type | Check |
|---|---|
| `0` | register `x<address>` **equals** the value |
| `1` | register `x<address>` does **not** equal the value (for example, an instruction that a branch should have skipped) |
| `2` | data-memory word `<address>` **equals** the value |

### Test programs

| Test | Focus | Checks |
|---|---|---|
| `test_basic` | Smoke test: `ADDI`, `ADD`, `SUB`, `SW`, `LW`, `BEQ`, `JAL` | 11 |
| `test_alu` | Every ALU operation, register and immediate forms | 18 |
| `test_branches` | All 6 branch types, taken and not-taken paths | 16 |
| `test_memory` | `LB`/`LBU`/`LH`/`LHU`/`SB`/`SH`: sign extension and byte lanes | 12 |
| `test_upper` | `LUI`, `AUIPC`, `JALR` | 7 |
| `test_edge` | Corner cases: writes to `x0`, min/max immediates, signed vs. unsigned compares, back-to-back dependencies, `BGE` on equal values | 12 |
| `test_fibonacci` | A loop computing the Fibonacci sequence | 2 |

The programs are generated by [`tools/generate_tests.py`](tools/generate_tests.py),
which uses the small assembler in [`tools/rv32i_asm.py`](tools/rv32i_asm.py)
to encode the instructions into `.hex` and write the matching `.expected`
file. Running `python3 tools/generate_tests.py` reproduces the committed files
exactly.

## Getting Started

### Prerequisites

Tested with Icarus Verilog 13.0 and GNU Make 3.81 on macOS.

```bash
brew install icarus-verilog   # compiler and simulator
brew install surfer           # waveform viewer (native on Apple Silicon)
```

Any waveform viewer that reads VCD files works. See `WAVE_VIEWER` below.

For lint and the UVM work in progress (see [`docs/PLAN.md`](docs/PLAN.md)):

```bash
brew install verilator z3                      # lint, UVM simulation; z3 solves randomize() constraints
brew install riscv64-elf-gcc                   # RISC-V cross compiler (rv32i/ilp32 multilib included)
brew tap riscv-software-src/riscv
brew install riscv-software-src/riscv/riscv-isa-sim   # Spike, the reference ISA simulator
git submodule update --init                    # UVM library in third_party/
```

### Running the regression

```bash
make test
```

```
  PASS  test_alu
  PASS  test_basic
  PASS  test_branches
  PASS  test_edge
  PASS  test_fibonacci
  PASS  test_memory
  PASS  test_upper
  7 passed, 0 failed
```

A failing test is reported as `FAIL <test> (see build/<test>.log)`, and
`make` exits non-zero.

Icarus prints a number of `sorry: constant selects in always_* processes`
messages while compiling. These are simulator limitations, not errors, and
they don't affect results.

### All targets

| Command | What it does |
|---|---|
| `make` / `make compile` | Compile the design and testbench to `build/tb_riscv_universal.vvp` |
| `make test` | Run every test in `sw/asm/`, print the summary, set the exit code |
| `make build/<test>.pass` | Run a single test; its log goes to `build/<test>.log` |
| `make waves T=<test>` | Record a waveform for one test and open it in the viewer |
| `make clean` | Delete everything in `build/` |
| `make fpga-sim` | Simulate the DE1-SoC wrapper running the LED counter demo |
| `make lint` | Verilator lint of the core and the board wrapper (`-Wall`; intentional waivers in `lint/verilator.vlt`) |
| `make elf C=<name>` | Compile `sw/c/<name>.c` for RV32I; writes the ELF and one hex file per memory to `build/sw/` |
| `make spike-run C=<name>` | Run that program on Spike; passes if `main` returns 0 |
| `make uvm-smoke SEED=<n>` | UVM tool check: constrained `randomize()`, a covergroup report, `$system` |

Variables can be overridden on the command line, for example:

```bash
make waves T=test_branches WAVE_VIEWER=gtkwave
make clean && make test IVFLAGS="-g2012 -Wall"
```

Make tracks file timestamps, not flags, so run `make clean` after changing
`IVFLAGS`. Otherwise the old compiled simulation is reused.

### Adding a test

Put `test_foo.hex` and `test_foo.expected` in `sw/asm/`. The Makefile finds
test programs automatically, so `make test` picks up the new test with no
other changes.

## How the Regression Harness Works

```mermaid
flowchart LR
    SRC[".sv sources"] --> SIM["build/tb_riscv_universal.vvp"]
    SIM --> P1["build/test_alu.pass"]
    SIM --> P2["build/test_basic.pass"]
    SIM --> PN["... one per test"]
    HEX["sw/asm/*.hex + *.expected"] --> P1 & P2 & PN
    P1 & P2 & PN --> SUM["make test: summary + exit code"]
```

- **Compile once, only when needed.** Every test depends on the compiled
  simulation, which depends on the sources. Editing RTL recompiles and reruns
  every test; editing one `.expected` file reruns only that test.
- **Tests are discovered, not listed.** `$(wildcard sw/asm/*.hex)` finds the
  programs, and `patsubst` turns each into a `build/<test>.pass` target built
  by a single pattern rule.
- **The status marker is separate from the log.** Each test always writes
  `build/<test>.log`. The empty `build/<test>.pass` marker is created only if
  `vvp` exited 0, so a failed test never looks up to date, and its log is kept
  for debugging.
- **A compile error fails the whole run.** `make test` compiles first and
  stops if that fails, so results left in `build/` from an earlier run are
  never counted.
- **Every test runs, even after a failure.** `make test` runs the tests
  through `$(MAKE) -k run`, so one failure doesn't stop the rest. Then it
  prints the summary.
- **Two independent pass checks.** A test counts as passed only if its
  `.pass` marker exists (from the exit code) **and** its log contains
  `RESULT: PASS` (from the output).
- **Waveforms on demand.** Regression runs don't dump waveforms. `make waves`
  reruns one test with `+VCD=<file>` and opens the result.

## Running on an FPGA (Terasic DE1-SoC)

The [`fpga/de1soc/`](fpga/de1soc/) Quartus project targets the Cyclone V SoC
(`5CSEMA5F31C6`) on the DE1-SoC board. It runs a demo program that counts up
on the LEDs and on the 7-segment displays in hex.

| Board | Function |
|---|---|
| `KEY[0]` | Reset |
| `SW[9:0]` | Count speed: the delay is `(SW + 1) × 2^14` loop iterations (~760 counts/s with all switches down) |
| `LEDR[9:0]` | Low 10 bits of the count |
| `HEX5`–`HEX0` | Low 24 bits of the count, in hex |

The board wrapper, [`rtl/fpga/de1soc_top.sv`](rtl/fpga/de1soc_top.sv), has a
reset synchronizer for `KEY[0]` and a two-flop synchronizer for the switches.
It maps the core's `io_out`/`io_in` ports to the board. The demo program comes
from [`tools/gen_led_counter.py`](tools/gen_led_counter.py).

### Build and program with Quartus Prime Lite

Quartus Prime Lite (free) supports Cyclone V. It runs only on x86
Windows or Linux, not macOS. Install it with Cyclone V device support.

1. **Open the project:** **File → Open Project**, then choose
   `fpga/de1soc/riscv_de1soc.qpf`. The device, source files, pin assignments,
   and timing constraints are already set up, and the demo program
   (`led_counter.hex`) is already in that folder.
2. **Compile:** **Processing → Start Compilation**.
3. **Check the reports** in the Compilation Report:
   - **Timing Analyzer:** setup slack for `CLOCK_50` (50 MHz) should be
     positive.
   - **Fitter → Resource Section:** logic and memory use.
4. **Program the board:**
   1. Plug the USB cable into the board's USB-Blaster II port and power the
      board on.
   2. Open **Tools → Programmer**, click **Hardware Setup**, and select
      **DE-SoC**.
   3. Click **Auto Detect**. The JTAG chain shows `SOCVHPS` and `5CSEMA5`.
   4. Select the `5CSEMA5` device, click **Change File**, and choose
      `output_files/riscv_de1soc.sof`.
   5. Check **Program/Configure** for that device, then click **Start**.
5. **Run it:** the count appears on `LEDR` and `HEX5`–`HEX0`. Press `KEY[0]`
   to reset. Raise switches to slow the count down.

To check the board design without hardware, run `make fpga-sim`, which
simulates the wrapper running the demo program in Icarus Verilog.

### FPGA notes

- **Memories are small on the FPGA (256 words each).** Both memories read
  asynchronously (combinationally), and the Cyclone V block RAMs (M10K) need
  a clocked read. So Quartus builds them from logic or small MLAB blocks.
  To use M10K, change both memories to synchronous reads and rework the
  pipeline timing to match.
- **`$readmemh` paths are relative to the Quartus project directory**, so the
  demo hex lives in `fpga/de1soc/`. It is plain hex, padded with `NOP`s to the
  full ROM depth.
- **IF/ID and ID/EX use a synchronous reset.** Their flush is a clocked
  signal, and Quartus rejects mixing it into an asynchronous reset condition
  (error 10200).

## Project Structure

```
riscv-core-pipelined/
├── Makefile                 # Regression harness: make test / waves / clean / fpga-sim
├── CLAUDE.md                # Working notes for AI-assisted sessions
├── docs/
│   ├── CPU-Pipelined.png    # Pipeline datapath diagram
│   ├── PLAN.md              # Verification plan and spec (UVM + Spike, in progress)
│   ├── LOG.md               # Progress, issues and learning objectives, per session
│   └── BUGS.md              # Real bugs found (design and test infrastructure)
├── fpga/
│   └── de1soc/              # Quartus project (.qpf/.qsf/.sdc) and demo program hex
├── rtl/
│   ├── riscv_pkg.sv         # Shared types, opcodes, ALU/control enums (compiled first)
│   ├── core/                # control, alu, regfile, immgen, pc, hazard
│   ├── lib/                 # Generic primitives: adder, mux2, mux3
│   ├── mem/                 # imem (ROM), dmem (byte-addressable RAM)
│   ├── top/                 # riscv_top: pipeline registers, stage wiring, I/O decode
│   └── fpga/                # DE1-SoC board wrapper and 7-segment decoder
├── tb/
│   ├── system/              # Universal self-checking testbench
│   └── fpga/                # Board-level smoke test for the DE1-SoC wrapper
├── sw/
│   ├── asm/                 # Test programs (.hex) and expected results (.expected)
│   └── c/                   # C programs, startup code and linker script
├── tools/                   # rv32i_asm.py encoder, test and demo-program generators, elf2hex.py
├── lint/                    # Verilator lint waivers, each with its reason
├── verif/                   # UVM environment (in progress); smoke/ holds the tool check
├── third_party/
│   └── uvm-verilator/       # UVM library (Git submodule, pinned)
├── .github/workflows/       # CI: make test, make fpga-sim, make lint
└── build/                   # Created by make (compiled sim, logs, waveforms); not in git
```
