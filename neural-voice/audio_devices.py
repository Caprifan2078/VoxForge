"""Explicit audio device selection with snapshots; no automatic output fallback."""
from dataclasses import dataclass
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
            self.listbox=tk.Listbox(row,height=min(12,len(entries)),width=62,exportselection=False)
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
