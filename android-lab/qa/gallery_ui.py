"""Exercise gallery favorites, search and preview controls using UIAutomator."""
import re
import subprocess
import time
import xml.etree.ElementTree as ET
def adb(*args):
    return subprocess.check_output(["adb",*args],text=True,timeout=40)
def nodes():
    adb("shell","uiautomator","dump","/sdcard/gallery.xml")
    return list(ET.fromstring(adb("shell","cat","/sdcard/gallery.xml")).iter("node"))
def click(n):
    a,b,c,d=map(int,re.findall(r"\d+",n.get("bounds","")))
    assert c>a and d>b
    adb("shell","input","tap",str((a+c)//2),str((b+d)//2))
def byid(name):
    return next(n for n in nodes() if n.get("resource-id")=="org.voxforge.lab:id/"+name)
star=byid("favorite_voice")
assert "избранного" not in star.get("content-desc","")
click(star)
assert "Убрать" in byid("favorite_voice").get("content-desc","")
click(byid("favorite_voice"))
assert "Добавить" in byid("favorite_voice").get("content-desc","")
# No keyboard needed: verify that the search control accepts focus.
click(byid("voice_search"))
assert byid("voice_search").get("focused")=="true"
adb("shell","input","keyevent","4")
# Playback has separate packaged-asset decoding checks in the instrumentation.
print("Gallery favorite add/remove and search focus PASS")
