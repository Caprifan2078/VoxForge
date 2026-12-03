"""Check PT_LOAD alignments in every packaged 64-bit ELF library (no external tools)."""
import struct, sys, zipfile

def check(data):
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("expected little-endian ELF64")
    off = struct.unpack_from("<Q", data, 32)[0]
    size, count = struct.unpack_from("<HH", data, 54)
    if size < 56 or off + size * count > len(data):
        raise ValueError("invalid ELF program headers")
    alignments = []
    for i in range(count):
        fields = struct.unpack_from("<IIQQQQQQ", data, off + i * size)
        if fields[0] == 1: # PT_LOAD
            _, _, offset, vaddr, _, _, _, align = fields
            if align < 16384 or offset % 16384 != vaddr % 16384:
                raise ValueError(f"PT_LOAD alignment={align}, offset={offset}, vaddr={vaddr}")
            alignments.append(align)
    if not alignments:
        raise ValueError("no load segments")
    return alignments

with zipfile.ZipFile(sys.argv[1]) as apk:
    names = [name for name in apk.namelist() if name.endswith(".so") and name.startswith(("lib/arm64-v8a/", "lib/x86_64/"))]
    for abi in ("arm64-v8a", "x86_64"):
        if not any(n.startswith(f"lib/{abi}/") for n in names):
            raise SystemExit(f"missing ABI {abi}")
    for name in names:
        print(name, check(apk.read(name)))
    print("16 KiB ELF load alignment passed")
