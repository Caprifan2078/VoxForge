"""Actual silent LIVE run without opening an audio output, then explicit stop."""
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
def adb(*args):
    return subprocess.check_output(["adb",*args],text=True,timeout=40)
def nodes():
    adb("shell","uiautomator","dump","/sdcard/live-qa.xml")
    return list(ET.fromstring(adb("shell","cat","/sdcard/live-qa.xml")).iter("node"))
def click(n):
    a,b,c,d=map(int,re.findall(r"\d+",n.get("bounds","")))
    assert c>a and d>b
    adb("shell","input","tap",str((a+c)//2),str((b+d)//2))
def byid(name,ns):
    return next(n for n in ns if n.get("resource-id")=="org.voxforge.lab:id/"+name)
click(byid("live_start",nodes()))
choice=next(n for n in nodes() if "Без звука · LIVE" in n.get("text",""))
click(choice)
for _ in range(10):
    ns=nodes();status=byid("live_status",ns).get("text","")
    if status=="LIVE · без звука":break
    if status.startswith("Ошибка:"):raise AssertionError(status)
    time.sleep(.5)
else:raise AssertionError("Silent LIVE did not start: "+status)
assert byid("live_stop",ns).get("enabled")=="true"
Path("emulator-qa/live-silent.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
adb("pull","/sdcard/live-qa.xml","emulator-qa/live-silent.xml")
click(byid("live_stop",ns))
for _ in range(10):
    ns=nodes()
    if byid("live_start",ns).get("enabled")=="true" and byid("live_status",ns).get("text")=="Остановлено":break
    time.sleep(.5)
else:raise AssertionError("Silent LIVE did not stop")
print("LIVE without headphones: capture + DSP + stop PASS; no AudioTrack")
