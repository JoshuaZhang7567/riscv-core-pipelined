# Startup code for compiled C programs.
#   1. Set every register to 0. The register file has no reset value, and
#      compiled code saves registers it never wrote, so they would be X in the
#      CPU but 0 in Spike.
#   2. Set the stack pointer and call main.
#   3. End the program by storing to tohost: 1 if main returned 0, otherwise
#      (code << 1) | 1, which Spike reports as exit code `code`.

    .section .text.init, "ax"
    .globl _start
_start:
    .irp r, 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    li   x\r, 0
    .endr

    la   sp, _stack_top
    call main

    slli a0, a0, 1
    ori  a0, a0, 1
    la   t0, tohost
    sw   a0, 0(t0)
1:  j    1b

    .section .tohost, "aw", @progbits
    .align 2
    .globl tohost
tohost:
    .word 0
    .globl fromhost
fromhost:
    .word 0
