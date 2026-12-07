"""Exercise the actual Android sharesheet and external-UID read grant."""
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

def adb(*args):
    return subprocess.check_output(["adb",*args],text=True,timeout=40)
def nodes():
    adb("shell","uiautomator","dump","/sdcard/vox-share.xml")
    return list(ET.fromstring(adb("shell","cat","/sdcard/vox-share.xml")).iter("node"))
def bounds(n):
    return tuple(map(int,re.findall(r"\d+",n.get("bounds",""))))
def visible(n):
    b=bounds(n)
    return len(b)==4 and b[2]-b[0]>10 and b[3]-b[1]>20
def click(n):
    a,b,c,d=bounds(n)
    adb("shell","input","tap",str((a+c)//2),str((b+d)//2))
def capture(name):
    Path("emulator-qa/"+name+".png").write_bytes(subprocess.check_output(["adb","exec-out","screencap","-p"],timeout=30))
    try:adb("pull","/sdcard/vox-share.xml","emulator-qa/"+name+".xml")
    except subprocess.CalledProcessError:pass
def wait(predicate,scroll=False):
    for attempt in range(12):
        try:ns=nodes()
        except (subprocess.CalledProcessError,ET.ParseError):
            time.sleep(.5);continue
        for n in ns:
            text=n.get("text","")
            if "SHARE_RECEIVER_FAIL" in text:raise AssertionError(text)
            if "keeps stopping" in text or "isn't responding" in text:raise AssertionError(text)
        match=next((n for n in ns if visible(n) and predicate(n)),None)
        if match is not None:return match
        if scroll:
            sc=next((n for n in ns if n.get("scrollable")=="true" and visible(n)),None)
            if sc is not None:
                a,b,c,d=bounds(sc);x=(a+c)//2
                lo=b+int((d-b)*.8);hi=b+int((d-b)*.25)
                adb("shell","input","swipe",str(x),str(lo if attempt<6 else hi),str(x),str(hi if attempt<6 else lo),"350")
        time.sleep(.4)
    raise AssertionError("Expected share UI not found")
try:
    share=wait(lambda n:n.get("resource-id")=="org.voxforge.lab:id/studio_share" and n.get("enabled")=="true",scroll=True)
    click(share)
    target=wait(lambda n:n.get("text","").startswith("VoxForge QA receiver") or n.get("content-desc","").startswith("VoxForge QA receiver"),scroll=True)
    capture("share-chooser")
    click(target)
    result=wait(lambda n:"SHARE_RECEIVER_PASS" in n.get("text",""))
    capture("share-receiver")
    print(result.get("text"))
finally:
    capture("share-final")
    adb("shell","input","keyevent","4")
