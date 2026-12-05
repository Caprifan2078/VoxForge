"""VoxForge dark searchable selection dialog, with no system combo popup."""
import tkinter as tk
from tkinter import ttk

def install_theme(root):
    root.option_add("*Dialog.background","#141e2b")
    root.option_add("*Dialog.foreground","#edf5fb")
    root.option_add("*Toplevel.background","#141e2b")
    root.option_add("*Entry.background","#202b3b")
    root.option_add("*Entry.foreground","#edf5fb")
    root.option_add("*Entry.insertBackground","#69e4d7")
    root.option_add("*Scale.background","#141e2b")
    root.option_add("*Scale.foreground","#edf5fb")
    root.option_add("*Scale.troughColor","#26354a")
    root.option_add("*Listbox.background","#202b3b")
    root.option_add("*Listbox.foreground","#edf5fb")
    root.option_add("*Listbox.selectBackground","#147c70")
    root.option_add("*Listbox.selectForeground","#ffffff")
    style=ttk.Style(root)
    style.configure("VoxChoice.TButton",anchor="w",padding=(10,8),background="#202b3b",foreground="#edf5fb")
    style.map("VoxChoice.TButton",background=[("active","#31465c"),("disabled","#1a252f")],foreground=[("disabled","#8090a4")])
    style.configure("TEntry",fieldbackground="#202b3b",foreground="#edf5fb",insertcolor="#69e4d7")

class Choice(ttk.Button):
    """Small combobox-compatible subset used by the Classic UI.
    Values are stable original strings; filtering never changes selection.
    """
    def __init__(self,parent,values=(),state="readonly",title="Выберите вариант",width=None):
        self._values=tuple(values);self._value="";self._state=state;self._title=title
        self._dialog=None
        kw={"style":"VoxChoice.TButton","command":self.open,"text":"Выбрать  ⌄"}
        if width is not None:kw["width"]=width
        super().__init__(parent,**kw)
        self.configure(state=state)
    def get(self):return self._value
    def set(self,value):
        self._value=str(value)
        label=self._value or "Выбрать"
        # Long device names are fully visible in the picker, not allowed
        # to force the main window wider than its minimum layout.
        if len(label)>48:label=label[:45]+"…"
        super().configure(text=label+"  ⌄")
    def current(self,index=None):
        if index is None:
            try:return self._values.index(self._value)
            except ValueError:return -1
        self.set(self._values[index])
    def configure(self,cnf=None,**kw):
        if cnf is None and not kw:return super().configure()
        if isinstance(cnf,dict):kw={**cnf,**kw}
        elif cnf is not None:return super().configure(cnf,**kw)
        if "values" in kw:self._values=tuple(kw.pop("values"))
        if "state" in kw:
            self._state=kw["state"]
            if self._state=="readonly":kw["state"]="normal"
        return super().configure(**kw) if kw else None
    config=configure
    def filtered(self,query):
        terms=query.casefold().split()
        return [i for i,v in enumerate(self._values) if all(t in v.casefold() for t in terms)]
    def select(self,index):
        if self._state=="disabled" or not 0<=index<len(self._values):return
        self.current(index);self.event_generate("<<ComboboxSelected>>")
    def open(self):
        if self._state=="disabled" or self._dialog is not None:return
        parent=self.winfo_toplevel()
        d=tk.Toplevel(parent,background="#141e2b")
        self._dialog=d;d.title(self._title);d.transient(parent)
        d.resizable(True,True);d.geometry("600x420");d.minsize(360,270)
        panel=ttk.Frame(d,padding=16);panel.pack(fill="both",expand=True)
        ttk.Label(panel,text=self._title,font=("Segoe UI",18,"bold")).pack(anchor="w")
        ttk.Label(panel,text="Найдите нужный вариант и подтвердите выбор.",foreground="#a4b7ca").pack(anchor="w",pady=(4,8))
        query=tk.StringVar(master=d);entry=ttk.Entry(panel,textvariable=query);entry.pack(fill="x",pady=(0,8))
        area=ttk.Frame(panel);area.pack(fill="both",expand=True)
        rows=tk.Listbox(area,exportselection=False,background="#202b3b",foreground="#edf5fb",selectbackground="#147c70",selectforeground="#ffffff",font=("Segoe UI",11),borderwidth=0,highlightthickness=0,activestyle="none",width=1)
        vertical=ttk.Scrollbar(area,command=rows.yview);horizontal=ttk.Scrollbar(area,orient="horizontal",command=rows.xview)
        rows.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        area.columnconfigure(0,weight=1);area.rowconfigure(0,weight=1)
        rows.grid(row=0,column=0,sticky="nsew");vertical.grid(row=0,column=1,sticky="ns");horizontal.grid(row=1,column=0,sticky="ew")
        count=tk.StringVar(master=d);ttk.Label(panel,textvariable=count,foreground="#a4b7ca").pack(anchor="w",pady=4)
        indices=[]
        previous_grab=parent.grab_current()
        def dismiss():
            self._dialog=None;self._dismiss=None
            try:d.grab_release()
            except tk.TclError:pass
            d.destroy()
            if previous_grab is not None:
                try:previous_grab.grab_set()
                except tk.TclError:pass
            try:self.focus_set()
            except tk.TclError:pass
        def apply(_=None):
            chosen=rows.curselection()
            if not chosen:return
            index=indices[chosen[0]]
            dismiss();self.select(index)
        actions=ttk.Frame(panel);actions.pack(fill="x")
        ttk.Button(actions,text="Отмена",command=dismiss).pack(side="right")
        ok=ttk.Button(actions,text="Выбрать",style="Live.TButton",command=apply);ok.pack(side="right",padx=8)
        def refresh(*_):
            indices[:]=self.filtered(query.get());rows.delete(0,"end")
            for i in indices:rows.insert("end",("✓  " if self._values[i]==self._value else "    ")+self._values[i])
            count.set(f"Вариантов: {len(indices)}")
            if indices:
                i=indices.index(self.current()) if self.current() in indices else 0
                rows.selection_set(i);rows.see(i)
            ok.configure(state="normal" if indices else "disabled")
        query.trace_add("write",refresh);refresh()
        rows.bind("<Double-Button-1>",apply);rows.bind("<Return>",apply);entry.bind("<Return>",apply)
        self._dismiss=dismiss
        d.bind("<Escape>",lambda _:dismiss());d.protocol("WM_DELETE_WINDOW",dismiss)
        d.update_idletasks()
        x=max(0,parent.winfo_rootx()+(parent.winfo_width()-d.winfo_width())//2)
        y=max(0,parent.winfo_rooty()+(parent.winfo_height()-d.winfo_height())//2)
        d.geometry(f"+{x}+{y}");d.grab_set();entry.focus_set()
