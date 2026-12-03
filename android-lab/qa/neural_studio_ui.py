"""End-to-end UI test: click neural processing on the imported sample, verify actual result."""
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

def adb(*args):
    return subprocess.check_output(["adb",*args],text=True,timeout=40)

def nodes():
    adb("shell","uiautomator","dump","/sdcard/neural-studio.xml")
    return list(ET.fromstring(adb("shell","cat","/sdcard/neural-studio.xml")).iter("node"))

def bounds(n):
    return tuple(map(int,re.findall(r"\d+",n.get("bounds",""))))

def visible(n):
    b=bounds(n)
    return len(b)==4 and b[2]-b[0]>10 and b[3]-b[1]>20

def find(name,scroll=True):
    for attempt in range(12):
        ns=nodes()
        assert not any("keeps stopping" in n.get("text","") or "isn't responding" in n.get("text","") for n in ns),"App crash/ANR"
        for n in ns:
            if n.get("resource-id")=="org.voxforge.lab:id/"+name and visible(n):
                return n
        if not scroll: return None
        sc=next(n for n in ns if n.get("scrollable")=="true" and visible(n))
        x1,y1,x2,y2=bounds(sc);x=(x1+x2)//2
        high=y1+int((y2-y1)*.28);low=y1+int((y2-y1)*.76)
        # Walk down, then up: the result may be above the neural controls.
        start,end=(low,high) if attempt<5 else (high,low)
        adb("shell","input","swipe",str(x),str(start),str(x),str(end),"350")
    raise AssertionError("Control not visible: "+name)

def click(n):
    a,b,c,d=bounds(n)
    adb("shell","input","tap",str((a+c)//2),str((b+d)//2))

# The previous sample click starts a background import and ordinary render.
# Poll the actual result with a bounded timeout rather than assuming it is
# visible three seconds later on every screen size.
result=find("studio_result")
for _ in range(10):
    if "Сохранённый результат:" in result.get("text",""): break
    time.sleep(.5)
    result=find("studio_result")
else:
    raise AssertionError("Sample render not ready: "+result.get("text",""))
adb("pull","/sdcard/neural-studio.xml","emulator-qa/sample.xml")
Path("emulator-qa/sample.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
button=find("studio_neural")
assert button.get("enabled")=="true","Neural button disabled after sample import"
click(button)
result=find("studio_result")
for _ in range(10):
    if "Silero" in result.get("text","") and "речь" in result.get("text",""):
        break
    time.sleep(.5)
    result=find("studio_result")
else:
    raise AssertionError("No neural result: "+result.get("text",""))
assert "паузы" in result.get("text",""),"Missing pause statistics"
play=find("studio_play_wet")
assert play.get("enabled")=="true","Processed audio unavailable"
adb("pull","/sdcard/neural-studio.xml","emulator-qa/neural-studio.xml")
Path("emulator-qa/neural-studio.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
print("NEURAL STUDIO UI PASS: "+result.get("text",""))
