"""Neural Studio dark modal controls; same visual language as Classic."""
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
    style.configure("VoxDevices.Treeview",background="#202b3b",fieldbackground="#202b3b",foreground="#edf5fb",rowheight=34,borderwidth=0,font=("Segoe UI",10))
    style.map("VoxDevices.Treeview",background=[("selected","#147c70")],foreground=[("selected","#ffffff")])
    style.configure("VoxDevices.Treeview.Heading",background="#26354a",foreground="#edf5fb",padding=(6,8),font=("Segoe UI",10,"bold"))

def device_parts(label):
    import re
    match=re.fullmatch(r"(.*) · (.+) · #(\d+)",label)
    if not match:return None
    name,api,index=match.groups()
    default=name.startswith("Системный · ")
    if default:name=name[len("Системный · "):]
    return name,api,index,default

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
        d.resizable(True,True);d.geometry("600x460");d.minsize(440,360)
        panel=ttk.Frame(d,padding=16);panel.pack(fill="both",expand=True)
        panel.columnconfigure(0,weight=1);panel.rowconfigure(3,weight=1)
        ttk.Label(panel,text=self._title,font=("Segoe UI",18,"bold")).grid(row=0,column=0,sticky="w")
        ttk.Label(panel,text="Найдите нужный вариант и подтвердите выбор.",foreground="#a4b7ca").grid(row=1,column=0,sticky="w",pady=(4,8))
        query=tk.StringVar(master=d);entry=ttk.Entry(panel,textvariable=query);entry.grid(row=2,column=0,sticky="ew",pady=(0,8))
        area=ttk.Frame(panel);area.grid(row=3,column=0,sticky="nsew")
        devices=bool(self._values) and all(device_parts(v) is not None for v in self._values)
        if devices:
            rows=ttk.Treeview(area,style="VoxDevices.Treeview",columns=("name","api","id"),show="headings",selectmode="browse",height=6)
            for column,label,width,stretch in (("name","Устройство",320,True),("api","Аудио API",120,False),("id","ID",52,False)):
                rows.heading(column,text=label);rows.column(column,width=width,minwidth=width//2,stretch=stretch)
        else:
            rows=tk.Listbox(area,exportselection=False,background="#202b3b",foreground="#edf5fb",selectbackground="#147c70",selectforeground="#ffffff",font=("Segoe UI",11),borderwidth=0,highlightthickness=0,activestyle="none",width=1,height=4)
        vertical=ttk.Scrollbar(area,command=rows.yview);horizontal=ttk.Scrollbar(area,orient="horizontal",command=rows.xview)
        rows.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        area.columnconfigure(0,weight=1);area.rowconfigure(0,weight=1)
        rows.grid(row=0,column=0,sticky="nsew");vertical.grid(row=0,column=1,sticky="ns");
        if devices:horizontal.grid(row=1,column=0,sticky="ew")
        count=tk.StringVar(master=d);ttk.Label(panel,textvariable=count,foreground="#a4b7ca").grid(row=4,column=0,sticky="w",pady=4)
        indices=[]
        detail=tk.StringVar(master=d)
        detail_label=ttk.Label(panel,textvariable=detail,foreground="#b7c8d8",wraplength=530)
        detail_label.grid(row=5,column=0,sticky="ew",pady=(0,8))
        panel.bind("<Configure>",lambda event:detail_label.configure(wraplength=max(200,event.width-8)))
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
            index=selected_index()
            if index is None:return
            dismiss();self.select(index)
        actions=ttk.Frame(panel);actions.grid(row=6,column=0,sticky="ew")
        ttk.Button(actions,text="Отмена",command=dismiss).pack(side="right")
        ok=ttk.Button(actions,text="Выбрать",style="Live.TButton",command=apply);ok.pack(side="right",padx=8)
        def selected_index():
            if devices:
                chosen=rows.selection()
                return int(chosen[0]) if chosen else None
            chosen=rows.curselection()
            return indices[chosen[0]] if chosen else None
        def show_detail(_=None):
            index=selected_index()
            if index is None:detail.set("Нет подходящих вариантов.");return
            value=self._values[index];parts=device_parts(value)
            if parts:
                name,api,id,default=parts
                detail.set(name+"\n"+api+" · #"+id+(" · системное устройство" if default else ""))
            else:detail.set(value)
        def refresh(*_):
            indices[:]=self.filtered(query.get())
            if devices:
                rows.delete(*rows.get_children())
                for i in indices:
                    name,api,id,default=device_parts(self._values[i])
                    prefix=("✓ " if self._values[i]==self._value else "")+("★ " if default else "")
                    rows.insert("","end",iid=str(i),values=(prefix+name,api,id))
            else:
                rows.delete(0,"end")
                for i in indices:rows.insert("end",("✓  " if self._values[i]==self._value else "    ")+self._values[i])
            count.set(f"Вариантов: {len(indices)}")
            if indices:
                i=indices.index(self.current()) if self.current() in indices else 0
                item=str(indices[i]) if devices else i
                rows.selection_set(item);rows.see(item)
            ok.configure(state="normal" if indices else "disabled")
            show_detail()
        rows.bind("<<TreeviewSelect>>" if devices else "<<ListboxSelect>>",show_detail)
        query.trace_add("write",refresh);refresh()
        rows.bind("<Double-Button-1>",apply);rows.bind("<Return>",apply);entry.bind("<Return>",apply)
        self._dismiss=dismiss
        d.bind("<Escape>",lambda _:dismiss());d.protocol("WM_DELETE_WINDOW",dismiss)
        d.update_idletasks()
        x=max(0,min(parent.winfo_rootx()+(parent.winfo_width()-d.winfo_width())//2,d.winfo_screenwidth()-d.winfo_width()-20))
        y=max(0,min(parent.winfo_rooty()+(parent.winfo_height()-d.winfo_height())//2,d.winfo_screenheight()-d.winfo_height()-60))
        d.geometry(f"+{x}+{y}");d.grab_set();entry.focus_set()

class Sheet:
    """Common in-app modal; OS file and permission dialogs remain native."""
    def __init__(self,parent,title,subtitle=""):
        self.parent=parent;self.result=None;self.previous=parent.grab_current()
        self.window=tk.Toplevel(parent,background="#141e2b")
        self.window.title(title);self.window.transient(parent);self.window.resizable(True,True)
        self.panel=ttk.Frame(self.window,padding=20);self.panel.pack(fill="both",expand=True)
        ttk.Label(self.panel,text=title,font=("Segoe UI",18,"bold")).pack(anchor="w")
        if subtitle:
            if len(subtitle)>600 or subtitle.count("\n")>5:
                area=ttk.Frame(self.panel);area.pack(fill="both",expand=True,pady=(6,12))
                message=tk.Text(area,width=50,height=9,wrap="word",background="#202b3b",foreground="#edf5fb",borderwidth=0,highlightthickness=0,padx=8,pady=8,font=("Segoe UI",10))
                scroll=ttk.Scrollbar(area,command=message.yview);message.configure(yscrollcommand=scroll.set)
                scroll.pack(side="right",fill="y");message.pack(side="left",fill="both",expand=True)
                message.insert("1.0",subtitle);message.configure(state="disabled")
            else:ttk.Label(self.panel,text=subtitle,foreground="#b7c8d8",wraplength=430,justify="left").pack(anchor="w",fill="x",pady=(6,12))
        self.body=ttk.Frame(self.panel);self.body.pack(fill="both",expand=True)
        self.window.protocol("WM_DELETE_WINDOW",self.close);self.window.bind("<Escape>",lambda _:self.close())
    def actions(self,label,apply,cancel="Отмена"):
        row=ttk.Frame(self.panel);row.pack(fill="x",pady=(14,0))
        if cancel:ttk.Button(row,text=cancel,command=self.close).pack(side="right")
        ttk.Button(row,text=label,style="Live.TButton",command=apply).pack(side="right",padx=(0,6))
    def close(self):
        try:self.window.grab_release()
        except tk.TclError:pass
        self.window.destroy()
        if self.previous is not None:
            try:self.previous.grab_set()
            except tk.TclError:pass
    def accept(self,value=True):
        self.result=value;self.close()
    def show(self,focus=None):
        d=self.window;d.update_idletasks()
        w=min(max(420,d.winfo_reqwidth()),max(300,d.winfo_screenwidth()-60));h=min(d.winfo_reqheight(),max(240,d.winfo_screenheight()-100))
        x=max(0,min(self.parent.winfo_rootx()+(self.parent.winfo_width()-w)//2,d.winfo_screenwidth()-w-20))
        y=max(0,min(self.parent.winfo_rooty()+(self.parent.winfo_height()-h)//2,d.winfo_screenheight()-h-60))
        d.geometry(f"{w}x{h}+{x}+{y}");d.grab_set()
        (focus or d).focus_set();self.parent.wait_window(d)
        return self.result

def notice(parent,title,message,confirm=False):
    sheet=Sheet(parent,title,message)
    sheet.actions("Подтвердить" if confirm else "Закрыть",sheet.accept,"Отмена" if confirm else None)
    return bool(sheet.show())


def ask_text(parent,title,prompt,initialvalue=""):
    sheet=Sheet(parent,title,prompt)
    value=tk.StringVar(master=sheet.window,value=initialvalue)
    entry=ttk.Entry(sheet.body,textvariable=value,width=40)
    entry.pack(fill="x")
    def apply(_=None):
        text=value.get().strip()
        if text:sheet.accept(text)
    sheet.actions("Сохранить",apply)
    entry.bind("<Return>",apply);entry.select_range(0,"end")
    return sheet.show(entry)

def ask_integer(parent,title,prompt,initialvalue,minvalue,maxvalue):
    if not minvalue<=initialvalue<=maxvalue:raise ValueError("Invalid default")
    sheet=Sheet(parent,title,prompt)
    value=tk.IntVar(master=sheet.window,value=initialvalue)
    label=tk.StringVar(master=sheet.window,value=str(initialvalue))
    ttk.Label(sheet.body,textvariable=label,font=("Segoe UI",22,"bold")).pack(anchor="center")
    def changed(v):label.set(str(int(float(v))))
    slider=tk.Scale(sheet.body,from_=minvalue,to=maxvalue,orient="horizontal",resolution=1,
                    variable=value,command=changed,showvalue=False,length=320)
    slider.pack(fill="x")
    sheet.actions("Подтвердить",lambda:sheet.accept(value.get()))
    return sheet.show(slider)
