"""Only recover from the known Pixel Launcher ANR; app ANR/crashes remain hard failures."""
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

path, title = sys.argv[1:]
def adb(*args):
    return subprocess.check_output(["adb",*args],text=True,timeout=30)
for attempt in range(5):
    adb("shell","uiautomator","dump",path)
    xml=ET.fromstring(adb("shell","cat",path))
    nodes=list(xml.iter("node"))
    def matches(n):
        if n.get("package")!="org.voxforge.lab":return False
        return n.get("resource-id")=="org.voxforge.lab:id/"+title[3:] if title.startswith("id:") else n.get("text")==title
    if any(matches(n) for n in nodes):
        print("Verified application screen", title)
        break
    if any(n.get("text")=="Pixel Launcher isn't responding" for n in nodes):
        close=next(n for n in nodes if n.get("resource-id")=="android:id/aerr_close")
        a,b,c,d=map(int,re.findall(r"\d+",close.get("bounds")))
        adb("shell","input","tap",str((a+c)//2),str((b+d)//2))
        adb("shell","am","start","-W","-n","org.voxforge.lab/.MainActivity")
    elif any("isn't responding" in n.get("text","") or "keeps stopping" in n.get("text","") for n in nodes):
        raise SystemExit("Unexpected ANR/crash: "+ET.tostring(xml,encoding="unicode"))
    time.sleep(2)
else:
    raise SystemExit("App screen not found: "+ET.tostring(xml,encoding="unicode"))
