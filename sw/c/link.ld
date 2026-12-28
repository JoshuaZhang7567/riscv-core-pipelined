/* Memory map for compiled programs (docs/PLAN.md section 5).
 * Instructions and data are separate memories in the CPU, so loads cannot
 * read IMEM: .rodata has to live in DMEM.
 */
OUTPUT_ARCH(riscv)
ENTRY(_start)

MEMORY {
  IMEM (rx) : ORIGIN = 0x80000000, LENGTH = 64K
  DMEM (rw) : ORIGIN = 0x80010000, LENGTH = 64K
}

SECTIONS {
  .text : { *(.text.init) *(.text*) } > IMEM

  /* .tohost comes first: tohost is the first word of data memory.
   * .bss is inside .data so that its zeros end up in the data hex file. */
  .data : {
    *(.tohost)
    *(.rodata*) *(.srodata*)
    *(.data*) *(.sdata*)
    *(.sbss*) *(.bss*) *(COMMON)
    . = ALIGN(4);
  } > DMEM

  _stack_top = ORIGIN(DMEM) + LENGTH(DMEM);
}
