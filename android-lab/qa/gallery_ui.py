"""Exercise gallery favorites, actual keyboard input and restoration of LIVE controls."""
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
def adb(*args):
    return subprocess.check_output(["adb",*args],text=True,timeout=40)
def nodes():
    adb("shell","uiautomator","dump","/sdcard/gallery.xml")
    xml=ET.fromstring(adb("shell","cat","/sdcard/gallery.xml"))
    ns=list(xml.iter("node"))
    assert not any("keeps stopping" in n.get("text","") or "isn't responding" in n.get("text","") for n in ns),"Unexpected crash or ANR"
    return ns
def bounds(n):return tuple(map(int,re.findall(r"\d+",n.get("bounds",""))))
def click(n):
    a,b,c,d=bounds(n)
    assert c>a and d>b
    adb("shell","input","tap",str((a+c)//2),str((b+d)//2))
def byid(name,require_focus=False):
    for _ in range(5):
        for n in nodes():
            if n.get("resource-id")=="org.voxforge.lab:id/"+name and (not require_focus or n.get("focused")=="true"):
                return n
        time.sleep(.25)
    adb("pull","/sdcard/gallery.xml","emulator-qa/gallery-failure.xml")
    Path("emulator-qa/gallery-failure.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
    raise AssertionError("Missing or unfocused control: "+name)
star=byid("favorite_voice")
assert "избранного" not in star.get("content-desc","")
click(star)
assert "Убрать" in byid("favorite_voice").get("content-desc","")
click(byid("favorite_voice"))
assert "Добавить" in byid("favorite_voice").get("content-desc","")
click(byid("voice_search"))
byid("voice_search",True)
adb("shell","input","text","vader")
assert byid("voice_search",True).get("text")=="vader","Search text not entered"
Path("emulator-qa/gallery-keyboard.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
adb("pull","/sdcard/gallery.xml","emulator-qa/gallery-keyboard.xml")
for _ in range(5):adb("shell","input","keyevent","KEYCODE_DEL")
assert byid("voice_search",True).get("text") in ("","Поиск голоса"),"Search not cleared"
adb("shell","input","keyevent","4")
# Return to top of the scroll viewport after keyboard resize.
for _ in range(3):
    ns=nodes()
    scroll=next((n for n in ns if n.get("scrollable")=="true" and n.get("package")=="org.voxforge.lab"),None)
    if scroll is None:break
    a,b,c,d=bounds(scroll);x=(a+c)//2
    adb("shell","input","swipe",str(x),str(b+(d-b)//5),str(x),str(b+4*(d-b)//5),"350")
assert byid("live_start").get("enabled")=="true"
print("Gallery favorite add/remove, keyboard text input and LIVE controls PASS")
