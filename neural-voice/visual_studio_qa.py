"""Capture the actual Tk application under Xvfb, while its real GUI QA runs.
No replacement mock UI. Never opens a physical microphone.
"""
import argparse,json,os
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from PIL import ImageGrab
import studio

def main():
    p=argparse.ArgumentParser()
    for arg in ("models","source","reference","output","report","screenshots"):p.add_argument("--"+arg,required=True)
    a=p.parse_args()
    folder=Path(a.screenshots);folder.mkdir(parents=True,exist_ok=True)
    original=ttk.Button.invoke
    captured=[]
    def capture_default(root):
        root.update_idletasks();root.update()
        x,y=root.winfo_rootx(),root.winfo_rooty()
        w,h=root.winfo_width(),root.winfo_height()
        assert w>=650 and h>=500
        name="default-live.png"
        image=ImageGrab.grab(bbox=(x,y,x+w,y+h))
        assert image.size==(w,h)
        image.save(folder/name)
        captured.append(name)
    a.capture_default=capture_default
    def invoke(button):
        caption=str(button.cget("text"))
        out=original(button)
        root=button.winfo_toplevel()
        if caption in ("●  Микрофон","▤  Студия записи"):
            root.update_idletasks()
            root.update()
            x,y=root.winfo_rootx(),root.winfo_rooty()
            w,h=root.winfo_width(),root.winfo_height()
            assert w>=650 and h>=500
            name=("live" if "Микрофон" in caption else "studio")+"-"+str(len(captured))+".png"
            image=ImageGrab.grab(bbox=(x,y,x+w,y+h))
            assert image.size==(w,h)
            image.save(folder/name)
            captured.append(name)
        return out
    ttk.Button.invoke=invoke
    try:result=studio.main(a)
    finally:ttk.Button.invoke=original
    assert result==0,Path(a.report).read_text(encoding="utf-8")
    assert any(n.startswith("live-") for n in captured) and any(n.startswith("studio-") for n in captured)
    (folder/"screenshots.json").write_text(json.dumps({"captured":captured,"scope":"Actual Tk app on Xvfb; Windows packaged QA separate; no physical audio I/O"},indent=2))
    print("VISUAL GUI PASS",captured)
if __name__=="__main__":main()
