#!/usr/bin/env python3
"""
Split an ELF into the two hex files the CPU's separate memories need.

Usage:
    python3 tools/elf2hex.py prog.elf prog.imem.hex prog.dmem.hex

Each file has one 32-bit word per line, in the form $readmemh expects. Word 0
is the start of that memory (0x80000000 for .text, 0x80010000 for .data).
"""

import os
import subprocess
import sys
import tempfile

OBJCOPY = os.environ.get("OBJCOPY", "riscv64-elf-objcopy")


def section_words(elf, section):
    """Contents of one section as a list of little-endian 32-bit words."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "section.bin")
        subprocess.run([OBJCOPY, "-O", "binary", "-j", section, elf, path], check=True)
        with open(path, "rb") as f:
            data = f.read()
    data += b"\0" * (-len(data) % 4)
    return [int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data), 4)]


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    elf, imem_path, dmem_path = sys.argv[1:]
    for section, path in ((".text", imem_path), (".data", dmem_path)):
        words = section_words(elf, section)
        if not words:
            sys.exit(f"{elf}: section {section} is empty")
        with open(path, "w") as f:
            f.writelines(f"{w:08X}\n" for w in words)
        print(f"  {path}: {len(words)} words")


if __name__ == "__main__":
    main()
