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
def failure(message):
    adb("pull","/sdcard/live-qa.xml","emulator-qa/live-start-failure.xml")
    Path("emulator-qa/live-start-failure.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
    raise AssertionError(message)
click(byid("live_start",nodes()))
choice=next((n for n in nodes() if "Без звука · LIVE" in n.get("text","")),None)
if choice is None:failure("Silent route unavailable")
click(choice)
status="Waiting for main activity"
for _ in range(12):
    ns=nodes()
    current=next((n for n in ns if n.get("resource-id")=="org.voxforge.lab:id/live_status"),None)
    if current is None:
        time.sleep(.5);continue
    status=current.get("text","")
    if status=="LIVE · без звука":break
    if status.startswith("Ошибка:"):raise AssertionError(status)
    time.sleep(.5)
else:failure("Silent LIVE did not start: "+status)
assert byid("live_stop",ns).get("enabled")=="true"
assert any("Микрофон ·" in n.get("text","") for n in ns)
assert any("После DSP ·" in n.get("text","") and "без звука" in n.get("text","") for n in ns)
Path("emulator-qa/live-silent.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
adb("pull","/sdcard/live-qa.xml","emulator-qa/live-silent.xml")
click(byid("live_stop",ns))
for _ in range(10):
    ns=nodes()
    if byid("live_start",ns).get("enabled")=="true" and byid("live_status",ns).get("text")=="Остановлено":break
    time.sleep(.5)
else:raise AssertionError("Silent LIVE did not stop")
print("LIVE without headphones: capture + DSP + stop PASS; no AudioTrack")

# A second session must stop when the app leaves foreground and never resume itself.
click(byid("live_start",nodes()))
for _ in range(10):
    ns=nodes()
    if byid("live_status",ns).get("text")=="LIVE · без звука":break
    time.sleep(.5)
else:raise AssertionError("Silent LIVE restart failed")
adb("shell","input","keyevent","KEYCODE_HOME")
time.sleep(1)
adb("shell","am","start","-W","-n","org.voxforge.lab/.MainActivity")
for _ in range(10):
    ns=nodes()
    if byid("live_start",ns).get("enabled")=="true" and byid("live_stop",ns).get("enabled")=="false":
        status=next((n for n in ns if n.get("resource-id")=="org.voxforge.lab:id/live_status"),None)
        if status is not None and status.get("text") in ("Остановлено","Готов к запуску"):break
    time.sleep(.5)
else:
    adb("pull","/sdcard/live-qa.xml","emulator-qa/live-background-failure.xml")
    Path("emulator-qa/live-background-failure.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
    raise AssertionError("Microphone session survived background or transport status not visible")
assert "LIVE ·" not in byid("live_status",ns).get("text","")
print("LIVE restart and background stop PASS")
