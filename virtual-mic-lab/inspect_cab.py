"""Inspect the expected unsigned, single-cabinet attestation file table."""
import argparse
from pathlib import Path
import struct
MAX = 96 * 1024 * 1024
NAMES = {"voxforgevirtualmiclab\\voxforgevirtualmiclab."+ext for ext in ("sys","inf","cat","pdb")}

def inspect(data):
    if not 36 <= len(data) <= MAX or data[:4] != b"MSCF":
        raise ValueError("Invalid cabinet")
    total, offset = struct.unpack_from("<I4xI",data,8)
    folders, count, flags, _, index = struct.unpack_from("<5H",data,26)
    if total != len(data) or not folders or folders>4 or count!=4 or flags!=0 or index!=0:
        raise ValueError("Unexpected cabinet header")
    if not 36+8*folders <= offset < len(data):
        raise ValueError("Invalid file table offset")
    found=set()
    for _ in range(count):
        if offset+17>len(data):
            raise ValueError("Truncated file table")
        size, _, folder, _, _, _ = struct.unpack_from("<IIHHHH",data,offset)
        offset+=16
        end=data.find(b"\0",offset,min(len(data),offset+260))
        if end<0 or not size or size>64*1024*1024 or folder>=folders:
            raise ValueError("Invalid file record")
        name=data[offset:end].decode("ascii").lower()
        if name not in NAMES or name in found:
            raise ValueError("Unexpected or duplicate CAB member")
        found.add(name);offset=end+1
    if found!=NAMES:
        raise ValueError("Missing member")
    return sorted(found)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("cab",type=Path);a=p.parse_args()
    with a.cab.open("rb") as f: data=f.read(MAX+1)
    print("CAB_DIRECTORY_PASS",inspect(data))
