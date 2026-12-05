"""Single source of truth for packaged Android preview IDs and settings."""
import pathlib
import re
CATALOG=pathlib.Path(__file__).resolve().parents[1]/"app/src/main/java/org/voxforge/lab/VoiceCatalog.java"
def voices():
    text=CATALOG.read_text(encoding="utf-8")
    rows=[(m[0],int(m[1]),float(m[2].rstrip("f")),float(m[3].rstrip("f")),int(m[4]),int(m[5]))
          for m in re.findall(r'new Voice\("([a-z]+)","[^"]+","[^"]+",(\d+),(-?\d+(?:\.\d+)?f?),(-?\d+(?:\.\d+)?f?),(\d+),(\d+)\)',text)]
    if not rows or len(rows)!=text.count("new Voice(") or len({v[0] for v in rows})!=len(rows):
        raise ValueError("Unparsed or duplicate voice catalog entry")
    return rows
