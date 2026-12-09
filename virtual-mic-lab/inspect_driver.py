"""Bounded structural gate for an unsigned x64 native PE build.
Not Authenticode validation, INF validation, or proof of kernel safety.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

MAX_BYTES = 16 * 1024 * 1024


def inspect(data):
    if not 64 <= len(data) <= MAX_BYTES or data[:2] != b'MZ':
        raise ValueError('Invalid DOS header or file size')
    def u16(off): return struct.unpack_from('<H', data, off)[0]
    def u32(off): return struct.unpack_from('<I', data, off)[0]
    pe = u32(60)
    if pe < 64 or pe > len(data)-24 or data[pe:pe+4] != b'PE\0\0':
        raise ValueError('Invalid PE signature')
    n = u16(pe+6)
    size = u16(pe+20)
    opt = pe+24
    table = opt+size
    if u16(pe+4) != 0x8664 or not 1 <= n <= 96 or size < 152 or table+n*40 > len(data):
        raise ValueError('Invalid AMD64 headers')
    if u16(opt) != 0x20b or u16(opt+68) != 1 or not u16(pe+22)&2:
        raise ValueError('Expected executable PE32+ native subsystem')
    entry = u32(opt+16)
    image = u32(opt+56)
    headers = u32(opt+60)
    count = u32(opt+108)
    if not entry or not image or not table+n*40 <= headers <= len(data):
        raise ValueError('Invalid entry/image/header size')
    if count < 5 or count > (size-112)//8:
        raise ValueError('Invalid data directory count')
    if u32(opt+144) or u32(opt+148):
        raise ValueError('Unexpected embedded certificate in unsigned lab build')
    executable = []
    for i in range(n):
        sec=table+i*40
        virtual, addr, raw_size, raw = struct.unpack_from('<IIII',data,sec+8)
        flags=u32(sec+36)
        if addr+max(virtual,raw_size)>image or (raw_size and (raw<headers or raw+raw_size>len(data))):
            raise ValueError('Out of bounds section')
        if flags&0x20000000:
            if flags&0x80000000:
                raise ValueError('Writable executable section')
            if raw_size and addr<=entry<addr+min(virtual or raw_size,raw_size):
                executable.append(i)
    if len(executable)!=1:
        raise ValueError('Entry not uniquely in executable file-backed section')
    return {'machine':'AMD64','subsystem':'native','sections':n,'entry_rva':entry,
            'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),
            'embedded_certificate':False,'writable_executable_section':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('sys',type=Path);args=p.parse_args()
    with args.sys.open('rb') as f: data=f.read(MAX_BYTES+1)
    print(json.dumps(inspect(data),indent=2))

if __name__=='__main__':main()
