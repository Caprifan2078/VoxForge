"""Thin ctypes bridge to the actual shared C++ VoxForge DSP."""
import ctypes as C
import os
from pathlib import Path
import sys

FRAME=480
RATE=48000
I16=C.c_int16
PTR=C.POINTER(I16)

class Engine:
    def __init__(self, path, mode):
        path=Path(path).resolve(strict=True)
        self.dll_dir=os.add_dll_directory(str(path.parent)) if os.name=="nt" else None
        self.handle=None
        try:
            self.lib=C.CDLL(str(path))
            self.lib.vox_version.restype=C.c_int
            if self.lib.vox_version()!=1: raise RuntimeError("Unsupported DSP ABI")
            self.lib.vox_create.argtypes=[C.c_int]
            self.lib.vox_create.restype=C.c_void_p
            self.lib.vox_destroy.argtypes=[C.c_void_p]
            self.lib.vox_destroy.restype=None
            self.lib.vox_delay.argtypes=[C.c_void_p]
            self.lib.vox_delay.restype=C.c_int
            self.lib.vox_process.argtypes=[C.c_void_p,PTR,PTR,C.c_int,C.c_int,C.c_float,C.c_float,C.c_float,C.c_int,C.c_float]
            self.lib.vox_process.restype=C.c_int
            self.handle=self.lib.vox_create(mode)
            if not self.handle: raise ValueError("Cannot create DSP")
        except BaseException:
            self.close()
            raise
    @property
    def delay_ms(self):
        return self.lib.vox_delay(self.handle)/48
    def process(self,source,dest,channels,pitch=0,formants=0,mix=1,effect=0,gain=.25):
        if not self.handle: raise RuntimeError("DSP closed")
        if channels not in (1,2) or len(source)!=FRAME*2 or len(dest)!=FRAME*channels*2:
            raise ValueError("Unexpected PCM buffer size")
        a=(I16*FRAME).from_buffer_copy(source)
        b=(I16*(FRAME*channels)).from_buffer(dest)
        if not self.lib.vox_process(self.handle,a,b,FRAME,channels,pitch,formants,mix,effect,gain):
            raise RuntimeError("DSP processing failed")
    def close(self):
        if self.handle:
            self.lib.vox_destroy(self.handle)
            self.handle=None
        if self.dll_dir:
            self.dll_dir.close()
            self.dll_dir=None
    def __enter__(self): return self
    def __exit__(self,*args): self.close()

def default_library():
    root=Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent))
    return root/("voxdesktop.dll" if os.name=="nt" else "voxdesktop.so")
