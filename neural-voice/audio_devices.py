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

def discord_sources(devices):
    """Only offer microphones with a recognized complete cable on their API."""
    return [d for d in choices(devices,"input") if discord_pairs(devices,d)]


def discord_diagnostic(devices):
    endpoints=[d for d in devices if cable_endpoint(d.name)]
    if not endpoints:
        return "VB-CABLE не обнаружен. Для Discord нужен установленный виртуальный аудиокабель (vb-audio.com/Cable/). После установки перезапустите VoxForge. Без кабеля можно выбрать наушники через «Аудио»."
    names="\n".join(d.label for d in endpoints[:12])
    return "Обнаружены устройства кабеля, но нет однозначной пары с микрофоном в одном API. Проверьте, что CABLE Input и CABLE Output включены в Windows. Для ручного выбора используйте «Аудио».\n"+names


def confirm_device(snapshot,current):
    if snapshot.index>=len(current) or snapshot.index<0 or current[snapshot.index]!=snapshot:
        raise RuntimeError("Аудиоустройство изменилось. Выберите его заново.")
    return snapshot.index

def confirm_live_route(source,destination,current,peer=None):
    """Validate all snapshots and the current cable pairing before opening LIVE."""
    input_id=confirm_device(source,current)
    output_id=confirm_device(destination,current)
    if source.inputs<=0 or destination not in choices(current,"output",source):
        raise RuntimeError("Аудиомаршрут несовместим. Настройте его заново.")
    if peer is not None:
        confirm_device(peer,current)
        if (destination,peer) not in discord_pairs(current,source):
            raise RuntimeError("Пара виртуального кабеля изменилась. Настройте Discord заново.")
    return input_id,output_id


def filter_devices(entries,query):
    """Stable snapshot IDs; filtering only changes visibility."""
    terms=query.casefold().split()
    return [d for d in entries if all(t in (d.label+f" {d.inputs} in {d.outputs} out").casefold() for t in terms)]

def choose_device(parent,title,entries):
    """Searchable dark modal. No automatic selection, capture or output."""
    import tkinter as tk
    from tkinter import ttk
    entries=tuple(entries)
    if not entries:raise RuntimeError("Нет совместимых аудиоустройств")
    lookup={str(d.index):d for d in entries}
    if len(lookup)!=len(entries):raise ValueError("Duplicate device index")
    previous=parent.grab_current();result=None
    dialog=tk.Toplevel(parent,background="#141e2b")
    dialog.title(title);dialog.transient(parent);dialog.geometry("620x440");dialog.minsize(360,300)
    style=ttk.Style(dialog)
    style.configure("NeuralDevice.Treeview",background="#202b3b",fieldbackground="#202b3b",foreground="#edf5fb",rowheight=34,borderwidth=0,font=("Segoe UI",10))
    style.map("NeuralDevice.Treeview",background=[("selected","#147c70")],foreground=[("selected","#ffffff")])
    style.configure("NeuralDevice.Treeview.Heading",background="#26354a",foreground="#edf5fb",padding=(6,8),font=("Segoe UI",10,"bold"))
    panel=ttk.Frame(dialog,padding=16);panel.pack(fill="both",expand=True)
    ttk.Label(panel,text=title,font=("Segoe UI",18,"bold"),wraplength=550).pack(anchor="w")
    ttk.Label(panel,text="Поиск по названию устройства или аудио API",foreground="#b7c8d8").pack(anchor="w",pady=(4,6))
    query=tk.StringVar(master=dialog);entry=ttk.Entry(panel,textvariable=query);entry.pack(fill="x",pady=(0,8))
    area=ttk.Frame(panel);area.pack(fill="both",expand=True)
    rows=ttk.Treeview(area,style="NeuralDevice.Treeview",columns=("name","api","id"),show="headings",selectmode="browse",height=6)
    for col,label,width,stretch in (("name","Устройство",320,True),("api","Аудио API",120,False),("id","ID",52,False)):
        rows.heading(col,text=label);rows.column(col,width=width,minwidth=width//2,stretch=stretch)
    vertical=ttk.Scrollbar(area,command=rows.yview);horizontal=ttk.Scrollbar(area,orient="horizontal",command=rows.xview)
    rows.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
    area.columnconfigure(0,weight=1);area.rowconfigure(0,weight=1)
    rows.grid(row=0,column=0,sticky="nsew");vertical.grid(row=0,column=1,sticky="ns");horizontal.grid(row=1,column=0,sticky="ew")
    detail=tk.StringVar(master=dialog,value="Выберите устройство.")
    ttk.Label(panel,textvariable=detail,foreground="#b7c8d8",wraplength=550).pack(anchor="w",fill="x",pady=8)
    def close():
        try:dialog.grab_release()
        except tk.TclError:pass
        dialog.destroy()
        if previous is not None:
            try:previous.grab_set()
            except tk.TclError:pass
    def accept(_=None):
        nonlocal result
        selection=rows.selection()
        if selection:
            result=lookup[selection[0]];close()
    actions=ttk.Frame(panel);actions.pack(fill="x")
    ttk.Button(actions,text="Отмена",command=close).pack(side="right")
    ok=ttk.Button(actions,text="Выбрать",style="Live.TButton",command=accept,state="disabled");ok.pack(side="right",padx=8)
    def selected(_=None):
        selection=rows.selection()
        d=lookup[selection[0]] if selection else None
        detail.set(f"{d.name}\n{d.host_name} · #{d.index} · Входы: {d.inputs} · Выходы: {d.outputs}" if d else "Выберите устройство.")
        ok.configure(state="normal" if d else "disabled")
    def refresh(*_):
        selection=rows.selection()
        children=rows.get_children()
        if children:rows.delete(*children)
        visible=filter_devices(entries,query.get())
        for d in visible:rows.insert("","end",iid=str(d.index),values=(d.name,d.host_name,d.index))
        if selection and rows.exists(selection[0]):rows.selection_set(selection[0])
        selected()
        if not visible:detail.set("Нет подходящих устройств.")
    query.trace_add("write",refresh);refresh()
    rows.bind("<<TreeviewSelect>>",selected);rows.bind("<Double-Button-1>",accept);rows.bind("<Return>",accept)
    def focus_list(_):
        children=rows.get_children()
        if children:rows.focus_set();rows.focus(children[0]);rows.selection_set(children[0])
        return "break"
    entry.bind("<Down>",focus_list);entry.bind("<Return>",accept)
    dialog.protocol("WM_DELETE_WINDOW",close);dialog.bind("<Escape>",lambda _:close())
    dialog.update_idletasks();dialog.grab_set();entry.focus_set();parent.wait_window(dialog)
    return result
