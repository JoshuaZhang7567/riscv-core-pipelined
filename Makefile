# --- Tools (override on the command line, e.g. make WAVE_VIEWER=gtkwave) ---
IVERILOG          ?= iverilog
IVFLAGS           := -g2012
VERILATOR         ?= verilator
VERILATOR_COV     ?= verilator_coverage
WAVE_VIEWER       ?= surfer

# --- Paths ---
BUILD    := build
SIM      := $(BUILD)/tb_riscv_universal.vvp
TESTDIR  := sw/asm
TEST_HEX := $(wildcard $(TESTDIR)/*.hex)
TESTS    := $(patsubst $(TESTDIR)/%.hex,%,$(TEST_HEX))
PASSES   := $(patsubst $(TESTDIR)/%.hex,$(BUILD)/%.pass,$(TEST_HEX))
T        ?= test_basic

# All core sources, in compile order (package first: other files import it).
# Keep in sync with fpga/de1soc/riscv_de1soc.qsf.
RTL_SRC := rtl/riscv_pkg.sv \
           rtl/lib/adder.sv rtl/lib/mux2.sv rtl/lib/mux3.sv \
           rtl/core/pc.sv rtl/core/alu.sv rtl/core/regfile.sv \
           rtl/core/immgen.sv rtl/core/control.sv rtl/core/hazard.sv \
           rtl/mem/imem.sv rtl/mem/dmem.sv \
           rtl/top/riscv_top.sv
SRC     := $(RTL_SRC) tb/system/tb_riscv_universal.sv

# --- FPGA (Terasic DE1-SoC) ---
FPGA_DIR     := fpga/de1soc
FPGA_HEX     := $(FPGA_DIR)/led_counter.hex
FPGA_SIM     := $(BUILD)/tb_de1soc_top.vvp
FPGA_RTL     := $(RTL_SRC) rtl/fpga/hex7seg.sv rtl/fpga/de1soc_top.sv
FPGA_SIM_SRC := $(FPGA_RTL) tb/fpga/tb_de1soc_top.sv

# --- Lint (Verilator) ---
# Waivers for intentional design choices, each with its reason, are in the .vlt
LINT_FLAGS   := --lint-only -Wall
LINT_WAIVERS := lint/verilator.vlt

# --- UVM (Verilator + the UVM library in third_party/, a Git submodule) ---
# Constrained randomize() needs the z3 solver on PATH.
UVM_SRC    := third_party/uvm-verilator/src
UVM_BUILD  := $(BUILD)/uvm
SEED       ?= 1
UVM_ARGS   ?=
UVM_VFLAGS := --binary --timing --vpi -j 0 --coverage-user verif/uvm_lib.vlt \
              +incdir+$(UVM_SRC) $(UVM_SRC)/uvm_pkg.sv $(UVM_SRC)/dpi/uvm_dpi.cc \
              -CFLAGS "-I$(abspath $(UVM_SRC)/dpi) -I$(abspath verif/compat)"
SMOKE_DIR  := $(UVM_BUILD)/smoke
SMOKE_BIN  := $(SMOKE_DIR)/obj/uvm_smoke

# --- Compiled C programs (sw/c) ---
# C is a program name in sw/c, without .c. Outputs go to build/sw.
CROSS     ?= riscv64-elf-
HOSTCC    ?= cc
SPIKE     ?= spike
C         ?= matmul
SW_BUILD  := $(BUILD)/sw
ELF       ?= $(SW_BUILD)/$(C).elf
RV_CFLAGS := -march=rv32i -mabi=ilp32 -O2 -Wall -Wextra -ffreestanding \
             -fno-tree-loop-distribute-patterns -nostdlib -nostartfiles
SPIKE_ARGS := --isa=rv32i -m0x80000000:0x20000

# If a recipe fails, delete the target it was writing
.DELETE_ON_ERROR:

# Default goal: first target in the file
all: compile

compile: $(SIM)

# Run every test (even after a failure), then print the summary and set the exit code.
# Compile first: if that fails, stop here. Otherwise .pass markers and logs
# left from an earlier run would be counted as passes.
test:
	@$(MAKE) --no-print-directory compile || { echo "  FAIL  compile error, no tests ran"; exit 1; }
	-$(MAKE) -k run
	@pass=0; fail=0; \
	for t in $(TESTS); do \
	  if [ -f $(BUILD)/$$t.pass ] && grep -q "RESULT: PASS" $(BUILD)/$$t.log 2>/dev/null; then \
	    echo "  PASS  $$t"; pass=$$((pass+1)); \
	  else \
	    echo "  FAIL  $$t   (see $(BUILD)/$$t.log)"; fail=$$((fail+1)); \
	  fi; \
	done; \
	echo "  $$pass passed, $$fail failed"; \
	[ $$fail -eq 0 ]

run: $(PASSES)

waves: $(BUILD)/$(T).vcd
	$(WAVE_VIEWER) $< &

# Compile once; rebuilds only when a source is newer than the binary
$(SIM): $(SRC)
	mkdir -p $(BUILD)
	$(IVERILOG) $(IVFLAGS) -o $@ $^

# Run one test. The .log is always kept for debugging;
# the .pass marker exists only if this run passed.
$(BUILD)/%.pass: $(SIM) $(TESTDIR)/%.hex $(TESTDIR)/%.expected
	rm -f $@
	vvp -n $(SIM) +HEX_FILE=$(TESTDIR)/$*.hex +EXPECTED=$(TESTDIR)/$*.expected > $(BUILD)/$*.log
	touch $@

$(BUILD)/%.vcd: $(SIM) $(TESTDIR)/%.hex $(TESTDIR)/%.expected
	-vvp -n $(SIM) +HEX_FILE=$(TESTDIR)/$*.hex +EXPECTED=$(TESTDIR)/$*.expected +VCD=$@ > $(BUILD)/$*.wave.log

# --- FPGA targets ---
# Demo program ROM image for the board
$(FPGA_HEX): tools/gen_led_counter.py tools/rv32i_asm.py
	python3 tools/gen_led_counter.py

# Simulate the board wrapper running the demo program
fpga-sim: $(FPGA_SIM) $(FPGA_HEX)
	vvp -n $(FPGA_SIM) | tee $(BUILD)/fpga_sim.log
	grep -q "RESULT: PASS" $(BUILD)/fpga_sim.log

$(FPGA_SIM): $(FPGA_SIM_SRC)
	mkdir -p $(BUILD)
	$(IVERILOG) $(IVFLAGS) -o $@ $^

# --- Compiled C programs ---
# elf: build one program and its two memory images
elf: $(ELF)

# The host build of the same source produces the expected results
$(SW_BUILD)/%_expected.h: sw/c/%.c
	mkdir -p $(SW_BUILD)
	$(HOSTCC) -DHOST -O2 -Wall -Wextra -o $(SW_BUILD)/$*_host $<
	$(SW_BUILD)/$*_host > $@

$(SW_BUILD)/%.elf: sw/c/%.c $(SW_BUILD)/%_expected.h sw/c/crt0.S sw/c/link.ld tools/elf2hex.py
	$(CROSS)gcc $(RV_CFLAGS) -I$(SW_BUILD) -T sw/c/link.ld sw/c/crt0.S $< -lgcc -o $@
	OBJCOPY=$(CROSS)objcopy python3 tools/elf2hex.py $@ $(SW_BUILD)/$*.imem.hex $(SW_BUILD)/$*.dmem.hex

# spike-run: run a program on Spike alone. Exit code 0 means main returned 0.
spike-run: $(ELF)
	@$(SPIKE) $(SPIKE_ARGS) $(ELF); rc=$$?; \
	if [ $$rc -eq 0 ]; then echo "  Spike: PASS  $(ELF)"; \
	else echo "  Spike: FAIL  $(ELF) (exit code $$rc)"; exit 1; fi

# --- Lint: the core with its default parameters, then the board wrapper ---
lint:
	$(VERILATOR) $(LINT_FLAGS) --top-module riscv_top $(LINT_WAIVERS) $(RTL_SRC)
	$(VERILATOR) $(LINT_FLAGS) --top-module de1soc_top $(LINT_WAIVERS) $(FPGA_RTL)
	@echo "  lint clean"

# --- UVM smoke test (phase 1 tool check) ---
# UVM ends every run with $finish, so the exit code is 0 even after a
# UVM_FATAL. A run passes only if the exit code is 0, the report shows no
# UVM_ERROR or UVM_FATAL, and a coverage file was written.
uvm-smoke: $(SMOKE_BIN)
	@echo "  seed = $(SEED)"
	@cd $(SMOKE_DIR) && rm -f coverage.dat && \
	  ./obj/uvm_smoke +verilator+seed+$(SEED) $(UVM_ARGS) > run.log 2>&1; rc=$$?; \
	  grep -E "UVM_INFO.*\[(RAND|COV)\]|system works" run.log; \
	  if [ -f coverage.dat ]; then $(VERILATOR_COV) --report hier --filter-type covergroup coverage.dat; fi; \
	  if [ $$rc -eq 0 ] && grep -qE "^UVM_ERROR : +0$$" run.log && \
	     grep -qE "^UVM_FATAL : +0$$" run.log && [ -f coverage.dat ]; then \
	    echo "  UVM smoke: PASS  (log: $(SMOKE_DIR)/run.log)"; \
	  else \
	    grep -E "UVM_(ERROR|FATAL)" run.log | head -5; \
	    echo "  UVM smoke: FAIL  (see $(SMOKE_DIR)/run.log)"; exit 1; \
	  fi

$(SMOKE_BIN): verif/smoke/uvm_smoke.sv verif/uvm_lib.vlt | $(UVM_SRC)/uvm_pkg.sv
	mkdir -p $(SMOKE_DIR)
	$(VERILATOR) $(UVM_VFLAGS) verif/smoke/uvm_smoke.sv --top-module uvm_smoke_top \
	  --Mdir $(SMOKE_DIR)/obj -o uvm_smoke > $(SMOKE_DIR)/build.log 2>&1 \
	  || { grep -E "%(Error|Warning)|error:" $(SMOKE_DIR)/build.log | head -20; exit 1; }

$(UVM_SRC)/uvm_pkg.sv:
	@echo "UVM library missing. Run: git submodule update --init"; exit 1

clean:
	rm -rf $(BUILD)

.PRECIOUS: $(SW_BUILD)/%_expected.h

.PHONY: all compile test run waves fpga-sim lint uvm-smoke elf spike-run clean
