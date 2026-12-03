"""Fixed built-in synthetic voice references, never celebrity/person recordings."""
from pathlib import Path
import sys

VOICES=(
    ("bass","Глубокий бас","ru+m3",28,135),
    ("warm","Тёплый мужской","ru+m1",40,148),
    ("bright_m","Светлый мужской","ru+m2",59,165),
    ("narrator","Диктор","ru+m4",43,125),
    ("low_f","Низкий женский","ru+f1",36,145),
    ("soft_f","Мягкий женский","ru+f2",49,140),
    ("bright_f","Светлый женский","ru+f3",67,160),
    ("character","Мультяшный","ru+f4",85,172),
)

def gallery_root():
    root=Path(sys.executable).parent if getattr(sys,"frozen",False) else Path(__file__).resolve().parent
    return root/"voice-gallery"

def available(root):
    root=Path(root)
    return [(key,label,root/(key+"-reference.wav"),root/(key+"-preview.wav"))
            for key,label,_,_,_ in VOICES
            if (root/(key+"-reference.wav")).is_file() and (root/(key+"-preview.wav")).is_file()]
