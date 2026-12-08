"""Fail-closed native identity check for the experimental VoxForge route."""
import ctypes as C
import os
from pathlib import Path
from virtual_mic_route import lab_name,lab_pair

def native_api(audio, dll=None):
    if os.name!="nt" or getattr(audio,"__version__",None)!="0.5.3":
        raise RuntimeError("Требуется Windows и проверенная версия sounddevice 0.5.3.")
    path=Path(dll) if dll is not None else Path(__file__).resolve().with_name("voxmic_identity_bridge.dll")
    path=path.resolve(strict=True)
    # PyDLL keeps the GIL while the native code borrows PortAudio's device
    # references. Call from the app's audio-control thread only, no refresh.
    lib=C.PyDLL(str(path))
    address=int(audio._ffi.cast("uintptr_t",audio._ffi.addressof(audio._lib,"Pa_GetDeviceInfo")))
    if not address:raise RuntimeError("Не найден загруженный PortAudio.")
    lib.voxmic_portaudio_capability.argtypes=[C.c_void_p]
    lib.voxmic_portaudio_capability.restype=C.c_int
    lib.voxmic_check_portaudio_pair.argtypes=[C.c_void_p,C.c_int,C.c_int,C.c_int]
    lib.voxmic_check_portaudio_pair.restype=C.c_int
    code=lib.voxmic_portaudio_capability(address)
    if code!=0:
        raise RuntimeError(f"PortAudio: native capability error {code}.")
    return lib,address

def check_native(audio,source,output,peer):
    lib,address=native_api(audio)
    return lib.voxmic_check_portaudio_pair(address,source,output,peer)

def require_verified_lab_route(audio,rows,source,output,check=None):
    destinations=[row for row in rows if row[0]==output]
    if len(destinations)!=1:raise ValueError("Аудиовыход изменился.")
    if not lab_name(destinations[0][1]):return
    pair=lab_pair(rows,source)
    if pair is None or pair[0][0]!=output:
        raise ValueError("Неоднозначная пара VoxForge Lab.")
    try:
        result=(check or check_native)(audio,source,output,pair[1][0])
    except Exception as exc:
        raise ValueError("VoxForge Lab: проверка подлинного PnP-устройства недоступна. LIVE не запущен.") from exc
    if type(result) is not int or result!=0:
        raise ValueError("VoxForge Lab: PnP-проверка не пройдена. LIVE не запущен.")
