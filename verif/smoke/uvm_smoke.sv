// uvm_smoke: phase 1 tool check (docs/PLAN.md section 10).
// Proves that the simulator can run UVM with a constrained randomize(), a
// covergroup with a cross, and $system (the driver will use it to run Spike).
// It does not touch the CPU.
//
// Run: make uvm-smoke SEED=<n>

`include "uvm_macros.svh"

package uvm_smoke_pkg;
    import uvm_pkg::*;

    // A made-up item with the kinds of constraints the real generator needs
    class smoke_item extends uvm_object;
        rand bit [6:0] opcode;
        rand bit [4:0] rd;
        rand int       imm;

        // A uniform choice from a list. Use dist, not a bare `inside`:
        // with Verilator 5.054 + z3, `inside {a, b, c}` alone came out
        // about 39% / 39% / 22%, while this dist gives about 1/3 each.
        constraint c_op  { opcode dist {7'h13 := 1, 7'h33 := 1, 7'h03 := 1}; }
        constraint c_rd  { rd != 0; }
        // Favour the extreme 12-bit immediates
        constraint c_imm { imm inside {[-2048:2047]};
                           imm dist {0 := 1, -1 := 1, -2048 := 1, 2047 := 1,
                                     [-2047:2046] :/ 4}; }

        `uvm_object_utils(smoke_item)

        function new(string name = "smoke_item");
            super.new(name);
        endfunction
    endclass

    class smoke_test extends uvm_test;
        `uvm_component_utils(smoke_test)

        localparam int N_ITEMS = 1000;

        covergroup cg with function sample(bit [6:0] op, int imm);
            cp_op: coverpoint op {
                bins op_imm = {7'h13};
                bins op_reg = {7'h33};
                bins load   = {7'h03};
            }
            cp_imm: coverpoint imm {
                bins zero = {0};
                bins neg1 = {-1};
                bins min  = {-2048};
                bins max  = {2047};
                bins mid  = {[-2047:-2], [1:2046]};
            }
            x_op_imm: cross cp_op, cp_imm;
        endgroup

        function new(string name, uvm_component parent);
            super.new(name, parent);
            cg = new();
        endfunction

        task run_phase(uvm_phase phase);
            smoke_item item = smoke_item::type_id::create("item");
            int        bad  = 0;
            int        rc;

            phase.raise_objection(this);

            // Randomize, check every constraint independently, sample coverage
            repeat (N_ITEMS) begin
                if (item.randomize() == 0)
                    `uvm_fatal("RAND", "randomize() failed (is z3 installed?)")
                if (!(item.opcode inside {7'h13, 7'h33, 7'h03}) || item.rd == 0 ||
                    item.imm < -2048 || item.imm > 2047)
                    bad++;
                cg.sample(item.opcode, item.imm);
            end
            if (bad != 0)
                `uvm_error("RAND", $sformatf("%0d of %0d items broke a constraint", bad, N_ITEMS))
            else
                `uvm_info("RAND", $sformatf("%0d items randomized, all constraints held", N_ITEMS), UVM_NONE)

            // In this simulator version, get_coverage() works only on the
            // whole covergroup; per-bin hit counts are in coverage.dat.
            `uvm_info("COV", $sformatf("covergroup coverage = %0.1f%%", cg.get_coverage()), UVM_NONE)

            rc = $system("echo '$system works'");
            if (rc != 0)
                `uvm_error("SYS", $sformatf("$system returned %0d", rc))

            phase.drop_objection(this);
        endtask
    endclass
endpackage

module uvm_smoke_top;
    import uvm_pkg::*;
    import uvm_smoke_pkg::*;

    initial run_test("smoke_test");
endmodule
