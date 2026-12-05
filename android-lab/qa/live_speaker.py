"""Verify the explicit speaker route on an emulator. This is not a hardware acoustic test."""
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
def adb(*args):return subprocess.check_output(["adb",*args],text=True,timeout=40)
def nodes():
    adb("shell","uiautomator","dump","/sdcard/speaker-qa.xml")
    return list(ET.fromstring(adb("shell","cat","/sdcard/speaker-qa.xml")).iter("node"))
def click(n):
    a,b,c,d=map(int,re.findall(r"\d+",n.get("bounds","")))
    assert c>a and d>b
    adb("shell","input","tap",str((a+c)//2),str((b+d)//2))
def byid(name,ns):
    return next(n for n in ns if n.get("resource-id")=="org.voxforge.lab:id/"+name)
def visible_control(name):
    for _ in range(5):
        ns=nodes()
        found=next((n for n in ns if n.get("resource-id")=="org.voxforge.lab:id/"+name),None)
        if found is not None:return found
        scroll=next((n for n in ns if n.get("scrollable")=="true" and n.get("package")=="org.voxforge.lab"),None)
        if scroll is not None:
            a,b,c,d=map(int,re.findall(r"\d+",scroll.get("bounds","")))
            x=(a+c)//2
            adb("shell","input","swipe",str(x),str(b+(d-b)//5),str(x),str(b+4*(d-b)//5),"350")
        time.sleep(.25)
    adb("pull","/sdcard/speaker-qa.xml","emulator-qa/speaker-failure.xml")
    Path("emulator-qa/speaker-failure.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
    raise AssertionError("Control not reachable: "+name)
click(visible_control("live_route"))
choice=next((n for n in nodes() if "Динамик телефона" in n.get("text","")),None)
if choice is None:
    adb("shell","input","keyevent","4")
    print("SPEAKER ROUTE NOT PRESENT: emulator exposes no built-in speaker")
else:
    click(choice)
    click(next(n for n in nodes() if n.get("text")=="Включить динамик"))
    visible_control("live_volume")
    ns=nodes()
    assert any("макс. 10%" in n.get("text","") for n in ns)
    click(byid("live_start",ns))
    for _ in range(10):
        ns=nodes();status=byid("live_status",ns).get("text","")
        if status=="LIVE · динамик (тихо)":break
        if status.startswith("Ошибка:"):raise AssertionError(status)
        time.sleep(.5)
    else:raise AssertionError("Speaker LIVE did not start: "+status)
    Path("emulator-qa/live-speaker.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
    adb("pull","/sdcard/speaker-qa.xml","emulator-qa/live-speaker.xml")
    click(visible_control("live_mute"))
    ns=nodes();assert byid("live_mute",ns).get("text")=="Вернуть звук"
    click(byid("live_mute",ns))
    ns=nodes();assert byid("live_mute",ns).get("text")=="Без звука"
    click(byid("live_stop",ns))
    for _ in range(10):
        ns=nodes()
        if byid("live_start",ns).get("enabled")=="true" and byid("live_status",ns).get("text")=="Остановлено":break
        time.sleep(.5)
    else:raise AssertionError("Speaker LIVE did not stop")
    print("SPEAKER LIVE route, gain cap UI and stop PASS")
