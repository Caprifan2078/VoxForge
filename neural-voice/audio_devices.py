"""Explicit audio device selection with snapshots; no automatic output fallback."""
from dataclasses import dataclass
import re
@dataclass(frozen=True)
class AudioDevice:
    index:int
    name:str
    hostapi:int
    host_name:str
    inputs:int
    outputs:int
    @property
    def label(self):
        return f"{self.name} — {self.host_name} (#{self.index})"

def list_devices(devices,hosts):
    return [AudioDevice(i,str(d["name"]),int(d["hostapi"]),str(hosts[d["hostapi"]]["name"]),
                        int(d["max_input_channels"]),int(d["max_output_channels"]))
            for i,d in enumerate(devices)]

def choices(devices,direction,source=None):
    if direction=="input":return [d for d in devices if d.inputs>0]
    if direction=="output":
        return [d for d in devices if d.outputs>0 and (source is None or
                (d.index!=source.index and d.hostapi==source.hostapi))]
    raise ValueError("Invalid audio direction")

def cable_endpoint(name):
    """Recognize known VB-CABLE endpoint names, including A/B/C/D."""
    m=re.match(r'^\s*(CABLE(?:-[A-D])?)\s+(Input|Output)(?:\s|\(|$)',name,re.I)
    return (m.group(1).upper(),m.group(2).lower()) if m else None

def discord_pairs(devices,source):
    """Do not guess a cable by generic device name or permit a cable feedback loop."""
    if cable_endpoint(source.name):return []
    result=[]
    for destination in devices:
        match=cable_endpoint(destination.name)
        if destination.index==source.index or destination.hostapi!=source.hostapi or destination.outputs<=0 or not match or match[1]!='input':continue
        peers=[d for d in devices if d.hostapi==destination.hostapi and d.inputs>0 and cable_endpoint(d.name)==(match[0],'output')]
        if len(peers)==1 and peers[0].index!=source.index and peers[0].index!=destination.index:
            result.append((destination,peers[0]))
    return result

def confirm_device(snapshot,current):
    if snapshot.index>=len(current) or snapshot.index<0 or current[snapshot.index]!=snapshot:
        raise RuntimeError("Аудиоустройство изменилось. Выберите его заново.")
    return snapshot.index

def choose_device(parent,title,entries):
    """Modal list; explicit selection required. Cancel or close returns None."""
    import tkinter as tk
    from tkinter import ttk,simpledialog
    if not entries:raise RuntimeError("Нет совместимых аудиоустройств")
    class Picker(simpledialog.Dialog):
        def body(self,master):
            ttk.Label(master,text="Выберите устройство из списка").pack(anchor="w",pady=4)
            row=ttk.Frame(master);row.pack(fill="both",expand=True)
            self.listbox=tk.Listbox(row,height=min(12,len(entries)),width=62,exportselection=False,background="#202b3b",foreground="#e5edf8",selectbackground="#16734e",selectforeground="#ffffff")
            bar=ttk.Scrollbar(row,orient="vertical",command=self.listbox.yview)
            self.listbox.configure(yscrollcommand=bar.set)
            bar.pack(side="right",fill="y");self.listbox.pack(side="left",fill="both",expand=True)
            for device in entries:self.listbox.insert("end",device.label)
            self.listbox.bind("<Double-Button-1>",lambda e:self.ok())
            self.listbox.bind("<Return>",lambda e:self.ok())
            return self.listbox
        def validate(self):
            return bool(self.listbox.curselection())
        def apply(self):
            self.result=entries[self.listbox.curselection()[0]]
    return Picker(parent,title=title).result
