"""Check compact layout on an emulator without starting microphone."""
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
def adb(*args):return subprocess.check_output(["adb",*args],text=True,timeout=40)
try:
    adb("shell","wm","size","720x960")
    adb("shell","wm","density","320")
    adb("shell","am","force-stop","org.voxforge.lab")
    adb("shell","am","start","-W","-n","org.voxforge.lab/.MainActivity")
    adb("shell","uiautomator","dump","/sdcard/compact.xml")
    xml=ET.fromstring(adb("shell","cat","/sdcard/compact.xml"))
    nodes=list(xml.iter("node"))
    assert any(n.get("resource-id")=="org.voxforge.lab:id/main_title" for n in nodes)
    assert any(n.get("scrollable")=="true" and n.get("package")=="org.voxforge.lab" for n in nodes)
    assert any(n.get("resource-id")=="org.voxforge.lab:id/live_start" and n.get("enabled")=="true" for n in nodes)
    Path("emulator-qa/compact.png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
    adb("pull","/sdcard/compact.xml","emulator-qa/compact.xml")
    print("Compact layout main controls and scroll PASS")
finally:
    adb("shell","wm","size","reset")
    adb("shell","wm","density","reset")
    adb("shell","am","force-stop","org.voxforge.lab")
