"""Fixed built-in synthetic voice references, never celebrity/person recordings."""
from pathlib import Path
import sys

VOICES=(
    ("bass","Глубокий бас","ru+m1",12,135),
    ("warm","Тёплый мужской","ru+m1",44,148),
    ("bright_m","Светлый мужской","ru+m2",77,165),
    ("narrator","Диктор","ru+m4",65,125),
    ("low_f","Низкий женский","ru+f1",36,145),
    ("soft_f","Мягкий женский","ru+f2",49,140),
    ("bright_f","Светлый женский","ru+f3",61,160),
    ("character","Мультяшный","ru+f4",99,172),
    ("guardian","Игры · Страж","ru+m3",20,120),
    ("villain","Игры · Злодей","ru+m5",29,130),
    ("space","Игры · Космический пилот","ru+m6",57,155),
    ("host","Речь · Ведущий","ru+m2",53,170),
    ("mage","Игры · Волшебница","ru+f2",72,123),
    ("sprite","Комедия · Эльф","ru+f3",91,188),
)

def gallery_root():
    root=Path(sys.executable).parent if getattr(sys,"frozen",False) else Path(__file__).resolve().parent
    return root/"voice-gallery"

def available(root):
    root=Path(root)
    return [(key,label,root/(key+"-reference.wav"),root/(key+"-preview.wav"))
            for key,label,_,_,_ in VOICES
            if (root/(key+"-reference.wav")).is_file() and (root/(key+"-preview.wav")).is_file()]
