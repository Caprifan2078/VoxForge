"""VoxForge desktop lab: explicit local microphone-to-output routing."""
import argparse
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import sounddevice as sd
from native import Engine, FRAME, RATE, default_library
from features import Soundboard, load_clip, load_presets, save_presets, validate_preset, preset_path, device_catalog, discord_output, live_voice_choice, route_key, resolve_route, route_path, load_route, save_route

PRESETS=(
    ("Оригинал",0,0,0,0,0),("Очистка",1,0,0,1,0),
    ("Глубокий бас",4,-5,-3,0,0),("Светлый голос",4,4,2,0,0),
    ("Мультяшный",4,9,5,0,0),("Робот",4,-2,-1,0,1),
    ("Рация",4,0,0,0,2),("Призрак",4,-3,-4,0,6),
    ("Гелий",4,12,6,0,0),("Великан",4,-9,-5,0,0),
    ("Демон",4,-8,-4,0,6),("Инопланетянин",4,7,3,0,1),
    ("Гоблин",4,5,-4,0,0),("Командир по рации",4,-4,-2,0,2),
    ("Киборг",4,-5,2,0,1),("Мрачный рассказчик",4,-3,-2,0,0),
    ("Пещерный хитрец",4,3,-4,0,5),("Древний мудрец",4,-2,-1,0,7),
    ("Космический шлем",4,-3,1,0,3),("Чародей",4,1,-2,0,4),
)

def sibling_executable(executable, target):
    from pathlib import Path
    if target not in ("LIVE","Neural"):raise ValueError("Invalid mode")
    root=Path(executable).resolve().parent.parent
    folder=root/("VoxForge-"+target)
    candidate=folder/("VoxForge-"+target+".exe")
    if not candidate.is_file() or candidate.is_symlink() or folder.is_symlink():
        raise FileNotFoundError("Нужен полный комплект VoxForge: не найден "+candidate.name)
    if candidate.resolve().parent!=folder.resolve():raise ValueError("Invalid executable path")
    return candidate

class Live:
    def __init__(self,lib,input_id,output_id,channels,settings,mode):
        self.stop_event=threading.Event()
        self.error=None
        self.blocks=0
        self.xruns=0
        self.max_ms=0.
        self.input_peak=0.
        self.engine=Engine(lib,mode)
        self.board=Soundboard()
        self.channels=channels
        self.settings=settings
        self.stream=None
        self.silence=bytes(FRAME*channels*2)
        try:
            self.stream=sd.RawStream(device=(input_id,output_id),channels=(1,channels),
                dtype="int16",samplerate=RATE,blocksize=FRAME,latency="low",callback=self.callback)
            self.stream.start()
        except BaseException:
            self.close()
            raise
    def callback(self,indata,outdata,frames,timing,status):
        if frames!=FRAME:
            outdata[:]=bytes(len(outdata))
            self.error="Unexpected audio block size"
            self.stop_event.set()
            raise sd.CallbackAbort
        outdata[:]=self.silence
        if self.stop_event.is_set(): raise sd.CallbackAbort
        try:
            started=time.perf_counter()
            samples=memoryview(indata).cast('h')
            self.input_peak=max(abs(min(samples)),abs(max(samples)))/32768
            settings=self.settings
            self.engine.process(indata,outdata,self.channels,*settings)
            self.board.mix(outdata,self.channels,master_gain=settings[-1])
            self.max_ms=max(self.max_ms,(time.perf_counter()-started)*1000)
            self.blocks+=1
            if status: self.xruns+=1
        except Exception as e:
            outdata[:]=self.silence
            self.error=str(e)
            self.stop_event.set()
            raise sd.CallbackAbort
    def close(self):
        self.stop_event.set()
        try:
            if self.stream is not None:
                try: self.stream.abort()
                finally: self.stream.close()
        finally:
            self.stream=None
            self.engine.close()

class App:
    def __init__(self,root,lib,qa=False):
        self.root=root;self.lib=lib;self.live=None
        root.title("VoxForge • LIVE")
        root.configure(background="#111827")
        style=ttk.Style(root);style.theme_use("clam")
        style.configure(".",background="#111827",foreground="#e5edf8",font=("Segoe UI",10))
        style.configure("TLabel",background="#111827",foreground="#e5edf8")
        style.configure("TButton",background="#26354a",foreground="#e5edf8",padding=5)
        style.map("TButton",background=[("active","#344c68"),("disabled","#202b3b")],foreground=[("disabled","#8090a4")])
        style.configure("Live.TButton",background="#16734e",foreground="#ffffff",font=("Segoe UI",11,"bold"))
        style.map("Live.TButton",background=[("active","#19875b"),("disabled","#26354a")])
        style.configure("TCombobox",fieldbackground="#202b3b",background="#26354a",foreground="#e5edf8",arrowcolor="#e5edf8")
        style.map("TCombobox",fieldbackground=[("readonly","#202b3b")],foreground=[("readonly","#e5edf8")],selectbackground=[("readonly","#202b3b")],selectforeground=[("readonly","#e5edf8")])
        style.configure("TCheckbutton",background="#111827",foreground="#e5edf8")
        style.map("TCheckbutton",background=[("active","#202b3b")])
        style.configure("TLabelframe",background="#111827",bordercolor="#34445a")
        style.configure("TLabelframe.Label",background="#111827",foreground="#9fb4cb")
        style.configure("TScale",background="#111827",troughcolor="#26354a")
        root.option_add("*TCombobox*Listbox.background","#202b3b")
        root.option_add("*TCombobox*Listbox.foreground","#e5edf8")
        root.geometry("940x650");root.minsize(820,610)
        self.device_rows=[];self.active_voice=None;self.qa=qa
        self.custom=[];self.clip=None
        try:self.custom=[] if qa else load_presets(preset_path())
        except Exception as e:messagebox.showwarning("Пресеты","Не удалось прочитать свои пресеты: "+str(e))
        self.presets=list(PRESETS)+self.custom
        root.protocol("WM_DELETE_WINDOW",self.quit)
        style.configure("Panel.TFrame",background="#1b2638")
        style.configure("Panel.TLabel",background="#1b2638",foreground="#e5edf8")
        style.configure("Muted.TLabel",background="#1b2638",foreground="#9fb4cb")
        style.configure("Title.TLabel",background="#1b2638",foreground="#e5edf8",font=("Segoe UI",15,"bold"))
        style.configure("Meter.Horizontal.TProgressbar",background="#38b88a",troughcolor="#334155",bordercolor="#334155")
        frame=ttk.Frame(root,padding=(18,14));frame.pack(fill="both",expand=True)
        header=ttk.Frame(frame);header.pack(fill="x",pady=(0,12))
        ttk.Label(header,text="VoxForge",font=("Segoe UI",24,"bold")).pack(side="left")
        ttk.Button(header,text="AI Studio →",command=self.open_neural).pack(side="right")
        ttk.Label(header,text="CLASSIC · ОФЛАЙН",foreground="#9fb4cb").pack(side="right",padx=10)
        body=ttk.Frame(frame);body.pack(fill="both",expand=True)
        body.columnconfigure(0,weight=0,minsize=230);body.columnconfigure(1,weight=1);body.rowconfigure(0,weight=1)
        left=ttk.Frame(body,style="Panel.TFrame",padding=14);left.grid(row=0,column=0,sticky="nsew",padx=(0,12))
        ttk.Label(left,text="Голоса",style="Title.TLabel").pack(anchor="w")
        ttk.Label(left,text="Обычные эффекты · F1–F12",style="Muted.TLabel").pack(anchor="w",pady=(1,8))
        list_row=ttk.Frame(left,style="Panel.TFrame");list_row.pack(fill="both",expand=True)
        self.preset=tk.Listbox(list_row,background="#202e43",foreground="#e5edf8",selectbackground="#16734e",
            selectforeground="#ffffff",highlightthickness=0,borderwidth=0,activestyle="none",exportselection=False,font=("Segoe UI",11),height=8,width=22)
        scroll=ttk.Scrollbar(list_row,orient="vertical",command=self.preset.yview)
        self.preset.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");self.preset.pack(side="left",fill="both",expand=True)
        self.voice_name=tk.StringVar()
        self.preset.bind("<<ListboxSelect>>",lambda _:self.change_voice())
        ttk.Label(left,textvariable=self.voice_name,style="Muted.TLabel",wraplength=205).pack(anchor="w",pady=(9,5))
        self.add_preset=ttk.Button(left,text="+ Свой эффект",command=self.create_preset);self.add_preset.pack(fill="x",pady=2)
        self.remove_preset=ttk.Button(left,text="Удалить свой",command=self.delete_preset);self.remove_preset.pack(fill="x",pady=2)
        self.update_catalog(0)
        right=ttk.Frame(body,style="Panel.TFrame",padding=14);right.grid(row=0,column=1,sticky="nsew")
        ttk.Label(right,text="Микрофон и выход",style="Title.TLabel").pack(anchor="w")
        self.inputs={};self.outputs={}
        ttk.Label(right,text="01  Вход · ваш настоящий микрофон",style="Panel.TLabel").pack(anchor="w",pady=(7,3))
        self.input=ttk.Combobox(right,state="readonly");self.input.pack(fill="x")
        ttk.Label(right,text="02  Выход · наушники или виртуальный кабель",style="Panel.TLabel").pack(anchor="w",pady=(7,3))
        self.output=ttk.Combobox(right,state="readonly");self.output.pack(fill="x")
        route=ttk.Frame(right,style="Panel.TFrame");route.pack(fill="x",pady=5)
        self.refresh_btn=ttk.Button(route,text="Обновить",command=self.refresh);self.refresh_btn.pack(side="left")
        self.discord_btn=ttk.Button(route,text="Настроить Discord",command=self.setup_discord);self.discord_btn.pack(side="right")
        self.safe=tk.BooleanVar(value=False)
        self.safe_cb=ttk.Checkbutton(right,text="Выход безопасен: наушники / кабель",variable=self.safe);self.safe_cb.pack(anchor="w")
        self.output.bind("<<ComboboxSelected>>",lambda _:self.safe.set(False))
        self.input.bind("<<ComboboxSelected>>",lambda _:self.safe.set(False))
        self.mic_state=tk.StringVar(value="Микрофон выключен")
        ttk.Label(right,textvariable=self.mic_state,style="Panel.TLabel",font=("Segoe UI",11,"bold")).pack(anchor="w",pady=(8,3))
        self.meter=ttk.Progressbar(right,maximum=100,style="Meter.Horizontal.TProgressbar");self.meter.pack(fill="x")
        self.gain=tk.DoubleVar(value=25);self.gain_label=tk.StringVar(value="Общая громкость · 25%")
        ttk.Label(right,textvariable=self.gain_label,style="Panel.TLabel").pack(anchor="w",pady=(6,0))
        ttk.Scale(right,from_=0,to=100,variable=self.gain,command=self.set_gain).pack(fill="x")
        bar=ttk.Frame(right,style="Panel.TFrame");bar.pack(fill="x",pady=(8,4))
        self.start_btn=ttk.Button(bar,text="Включить микрофон",style="Live.TButton",command=self.start);self.start_btn.pack(side="left",expand=True,fill="x",padx=(0,5))
        self.stop_btn=ttk.Button(bar,text="Остановить",command=self.stop,state="disabled");self.stop_btn.pack(side="left",expand=True,fill="x")
        self.status=tk.StringVar(value="Выберите вход и выход. Микрофон не открыт.")
        self.status_label=ttk.Label(right,textvariable=self.status,style="Muted.TLabel",wraplength=430);self.status_label.pack(anchor="w",fill="x")
        right.bind("<Configure>",lambda e:self.status_label.configure(wraplength=max(240,e.width-28)))
        board=ttk.Frame(frame,style="Panel.TFrame",padding=(12,8));board.pack(fill="x",pady=(10,0))
        ttk.Label(board,text="Soundboard",style="Panel.TLabel",font=("Segoe UI",11,"bold")).pack(side="left",padx=(0,10))
        self.clip_label=tk.StringVar(value="WAV · до 10 с")
        ttk.Label(board,textvariable=self.clip_label,style="Muted.TLabel",width=20).pack(side="left",fill="x",expand=True)
        ttk.Button(board,text="Открыть",command=self.open_clip).pack(side="left",padx=3)
        ttk.Button(board,text="Играть",command=self.play_clip).pack(side="left",padx=3)
        ttk.Button(board,text="Стоп",command=self.stop_clip).pack(side="left",padx=3)
        self.clip_gain=tk.DoubleVar(value=25)
        ttk.Scale(board,from_=0,to=50,variable=self.clip_gain,length=85).pack(side="left",padx=(8,0))
        ttk.Label(frame,text="DSP · 48 кГц · без облака    |    Для Discord требуется виртуальный аудиокабель.",foreground="#9fb4cb").pack(anchor="w",pady=(8,0))
        for slot in range(1,13):root.bind(f"<F{slot}>",lambda event,n=slot:self.quick_voice(n,event))
        if not qa:self.refresh();root.after(250,self.poll)
    def open_neural(self):
        if self.live is not None:
            self.status.set("Сначала остановите микрофон, затем смените режим.");return
        if not getattr(sys,"frozen",False):
            self.status.set("Переключение доступно в полном Windows-комплекте.");return
        try:
            target=sibling_executable(sys.executable,"Neural")
            subprocess.Popen([str(target)],cwd=str(target.parent),shell=False)
        except (OSError,ValueError) as e:
            self.status.set(str(e));return
        self.quit()
    def quick_voice(self,slot,event=None):
        # Window-local shortcuts only. Never intercept keys inside a modal dialog,
        # never start the microphone, and never bypass the live mode guard.
        if event is not None and event.widget.winfo_toplevel()!=self.root:return
        if self.root.grab_current() is not None:return
        index=slot+1
        if type(slot)!=int or not 1<=slot<=12 or index>=len(PRESETS):return
        self.preset.selection_clear(0,"end");self.preset.selection_set(index)
        self.preset.see(index);self.change_voice()
        return "break"
    def selected_index(self):
        selection=self.preset.curselection()
        if not selection:raise ValueError("Выберите голос")
        return int(selection[0])
    def show_voice(self):
        if not self.preset.curselection():return
        index=self.selected_index()
        p=self.presets[index]
        self.voice_name.set(p[0]+"\n"+("Собственный DSP-эффект" if index>=len(PRESETS) else "Встроенный голосовой эффект"))
    def change_voice(self):
        if not self.preset.curselection():return
        index=self.selected_index()
        if self.live is not None:
            current=self.active_voice
            if current is None:return
            if not live_voice_choice(self.presets[current],self.presets[index]):
                self.preset.selection_clear(0,"end");self.preset.selection_set(current)
                self.preset.see(current);self.show_voice()
                self.status.set("Для этого голоса остановите микрофон: требуется другой DSP-режим.")
                return
            self.live.settings=self.settings()
            self.active_voice=index
        self.show_voice()
    def update_catalog(self,index):
        self.preset.delete(0,"end")
        for i,p in enumerate(self.presets):self.preset.insert("end",("F"+str(i-1)+"  " if 2<=i<=13 else "  ")+p[0])
        self.preset.selection_set(index);self.preset.see(index);self.show_voice()
    def refresh(self):
        if self.live:return
        try:
            self.device_rows,self.inputs,self.outputs=device_catalog(sd.query_devices(),sd.query_hostapis(),tuple(sd.default.device))
            self.input.configure(values=list(self.inputs));self.output.configure(values=list(self.outputs))
            self.input.set("");self.output.set("");self.safe.set(False)
            if not self.qa:
                saved=load_route(route_path())
                restored=resolve_route(self.device_rows,saved)
                if restored is not None:
                    i,o=restored
                    self.input.set(next(k for k,v in self.inputs.items() if v==i))
                    self.output.set(next(k for k,v in self.outputs.items() if v==o))
                    self.status.set("Устройства восстановлены. Подтвердите безопасный выход; микрофон выключен.")
                elif saved is not None:self.status.set("Сохранённые устройства изменились или неоднозначны. Выберите заново.")
        except Exception as e:self.status.set(str(e))
    def setup_discord(self):
        if self.live:return
        try:
            if self.input.get() not in self.inputs:raise ValueError("Сначала выберите ваш микрофон / XLR-интерфейс.")
            pair=discord_output(self.device_rows,self.inputs[self.input.get()],self.outputs.get(self.output.get()))
            if pair is None:raise ValueError("Не найдена единственная пара VB-CABLE на том же аудио API. Если кабелей несколько, сначала выберите нужный CABLE Input в поле «Выход». Если кабеля нет — установите драйвер или выберите Loopback вашего интерфейса вручную.")
            output_id,peer=pair
            self.output.set(next(k for k,v in self.outputs.items() if v==output_id))
            self.safe.set(False)
            self.status.set("Discord → Голос и видео → Вход: "+peer+". Выход Discord: ваши наушники. Подтвердите безопасный выход.")
        except Exception as e:self.status.set(str(e))
    def create_preset(self):
        if self.live:return
        base=self.presets[self.selected_index()]
        name=simpledialog.askstring("Свой голос","Название",parent=self.root)
        if name is None:return
        pitch=simpledialog.askfloat("Высота","Полутоны −12…12",initialvalue=base[2],minvalue=-12,maxvalue=12,parent=self.root)
        if pitch is None:return
        formant=simpledialog.askfloat("Тембр","Полутоны −6…6",initialvalue=base[3],minvalue=-6,maxvalue=6,parent=self.root)
        if formant is None:return
        mix=simpledialog.askfloat("Очистка","Шумоподавление RNNoise: 0 = выключено, 100 = максимум",initialvalue=base[4]*100,minvalue=0,maxvalue=100,parent=self.root)
        if mix is None:return
        try:
            p=validate_preset((name,5 if mix>0 else 4,pitch,formant,mix/100,base[5]))
            if p[0].casefold() in {v[0].casefold() for v in self.presets}:raise ValueError("Название уже существует")
            values=self.custom+[p]
            save_presets(preset_path(),values);self.custom=values;self.presets=list(PRESETS)+values
            self.update_catalog(len(self.presets)-1)
        except Exception as e:messagebox.showerror("Пресет",str(e))
    def delete_preset(self):
        if self.live:return
        index=self.selected_index()-len(PRESETS)
        if not 0<=index<len(self.custom):return
        if not messagebox.askyesno("Пресет","Удалить собственный пресет?"):return
        try:
            values=self.custom[:index]+self.custom[index+1:]
            save_presets(preset_path(),values);self.custom=values;self.presets=list(PRESETS)+values
            self.update_catalog(0)
        except Exception as e:messagebox.showerror("Пресет",str(e))
    def open_clip(self):
        path=filedialog.askopenfilename(filetypes=[("PCM WAV","*.wav")])
        if not path:return
        try:
            clip=load_clip(path)
            from pathlib import Path
            self.clip=clip;self.clip_label.set(f"{Path(path).name} • {len(clip)/96000:.2f} с")
        except Exception as e:messagebox.showerror("Soundboard",str(e))
    def play_clip(self):
        if not self.live or self.clip is None:self.status.set("Запустите LIVE и откройте WAV");return
        self.live.board.play(self.clip,self.clip_gain.get()/100)
    def stop_clip(self):
        if self.live:self.live.board.stop()
    def settings(self):
        _,_,pitch,formants,mix,effect=self.presets[self.selected_index()]
        return pitch,formants,mix,effect,self.gain.get()/100
    def set_gain(self,_=None):
        self.gain_label.set(f"Общая громкость · {self.gain.get():.0f}%")
        if self.live and self.active_voice is not None:
            _,_,pitch,formants,mix,effect=self.presets[self.active_voice]
            self.live.settings=(pitch,formants,mix,effect,self.gain.get()/100)
    def start(self):
        if self.live:return
        try:
            if not self.safe.get():raise ValueError("Подтвердите безопасный выход")
            i=self.inputs[self.input.get()];o=self.outputs[self.output.get()]
            current,_,_=device_catalog(sd.query_devices(),sd.query_hostapis())
            if i>=len(current) or o>=len(current) or current[i]!=self.device_rows[i] or current[o]!=self.device_rows[o]:
                self.safe.set(False);raise ValueError("Устройство изменилось. Нажмите Обновить и выберите заново")
            a=sd.query_devices(i);b=sd.query_devices(o)
            if a["hostapi"]!=b["hostapi"]:raise ValueError("Выберите устройства одного аудио API")
            if i==o:raise ValueError("Вход и выход должны быть разными устройствами")
            sd.check_input_settings(device=i,channels=1,dtype="int16",samplerate=RATE)
            channels=1
            try:sd.check_output_settings(device=o,channels=1,dtype="int16",samplerate=RATE)
            except sd.PortAudioError:
                channels=2;sd.check_output_settings(device=o,channels=2,dtype="int16",samplerate=RATE)
            self.live=Live(self.lib,i,o,channels,self.settings(),self.presets[self.selected_index()][1])
            self.active_voice=self.selected_index()
            for w in (self.input,self.output,self.refresh_btn,self.discord_btn,self.safe_cb,self.start_btn,self.add_preset,self.remove_preset):w.configure(state="disabled")
            self.stop_btn.configure(state="normal");self.mic_state.set("Микрофон включён");self.status.set("Микрофон активен")
            if not self.qa:
                try:save_route(route_path(),{"input":route_key(current[i]),"output":route_key(current[o])})
                except Exception:self.status.set("Микрофон активен. Не удалось сохранить выбор устройств.")
        except Exception as e: self.status.set("Не удалось запустить: "+str(e))
    def stop(self):
        live,self.live=self.live,None
        self.active_voice=None
        if live:
            try:live.close()
            except Exception as e:self.status.set("Ошибка остановки: "+str(e))
            else:self.status.set("Остановлено")
        for w in (self.input,self.output):w.configure(state="readonly")
        self.preset.configure(state="normal");self.discord_btn.configure(state="normal");self.safe_cb.configure(state="normal");self.meter["value"]=0;self.mic_state.set("Микрофон выключен")
        self.start_btn.configure(state="normal");self.refresh_btn.configure(state="normal");self.stop_btn.configure(state="disabled")
        self.add_preset.configure(state="normal");self.remove_preset.configure(state="normal")
    def poll(self):
        if self.live:
            l=self.live
            if l.error or not l.stream.active:
                error=l.error or "Аудиопоток остановлен"
                self.stop();self.status.set(error)
            else:
                self.meter["value"]=min(100,l.input_peak*100)
                self.status.set(f"DSP {l.engine.delay_ms:.0f} мс • обработка до {l.max_ms:.2f} мс • сбои {l.xruns}")
        self.root.after(250,self.poll)
    def quit(self):
        self.stop();self.root.destroy()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--library",default=str(default_library()))
    parser.add_argument("--self-test",action="store_true",help="Check bundled runtime without microphone access")
    parser.add_argument("--report",help="Write self-test result to a file")
    args=parser.parse_args()
    if args.self_test:
        # Exercise bundled DLL, PortAudio and Tcl/Tk, without opening a stream.
        try:
            with Engine(args.library,0) as engine:
                data=bytearray(FRAME*2)
                engine.process(bytes(FRAME*2),data,1,gain=1)
                if any(data):raise RuntimeError("Silent input changed")
            sd.query_hostapis()
            root=tk.Tk();app=App(root,args.library,qa=True)
            for size in ("820x610","940x650"):
                root.geometry(size);root.update()
                for w in (app.preset,app.input,app.output,app.start_btn,app.stop_btn,app.meter,app.discord_btn):
                    if not w.winfo_ismapped():raise AssertionError("Unmapped main control")
                    x=w.winfo_rootx()-root.winfo_rootx();y=w.winfo_rooty()-root.winfo_rooty()
                    if min(x,y)<0 or x+w.winfo_width()>root.winfo_width() or y+w.winfo_height()>root.winfo_height():
                        raise AssertionError("Control clipped at "+size+": "+str(w))
                if app.preset.size()!=len(PRESETS):raise AssertionError("Voice catalog incomplete")
                if app.mic_state.get()!="Микрофон выключен" or app.live is not None:raise AssertionError("Mic not off")
            app.preset.selection_clear(0,"end");app.preset.selection_set(3);app.show_voice()
            if app.selected_index()!=3 or PRESETS[3][0] not in app.voice_name.get():raise AssertionError("Voice selection failed")
            for slot in range(1,13):
                app.quick_voice(slot)
                if app.selected_index()!=slot+1 or app.live is not None:raise AssertionError("Shortcut changed wrong voice or started mic")
            app.quick_voice(0)
            if app.selected_index()!=13:raise AssertionError("Invalid shortcut changed selection")
            app.quick_voice(2)
            from types import SimpleNamespace
            app.active_voice=3;app.live=SimpleNamespace(settings=app.settings())
            app.quick_voice(4)
            if app.active_voice!=5 or app.live.settings!=app.settings():raise AssertionError("Live shortcut failed")
            app.quick_voice(2)
            if app.active_voice!=3:raise AssertionError("Live shortcut restore failed")
            app.preset.selection_clear(0,"end");app.preset.selection_set(5);app.change_voice()
            if app.active_voice!=5 or app.live.settings!=app.settings():raise AssertionError("Live compatible voice switch failed")
            before=app.live.settings
            app.preset.selection_clear(0,"end");app.preset.selection_set(0);app.change_voice()
            if app.active_voice!=5 or app.selected_index()!=5 or app.live.settings!=before:raise AssertionError("Unsafe mode switch not rejected")
            app.live=None;app.active_voice=None
            app.gain.set(0);app.set_gain()
            if "0%" not in app.gain_label.get():raise AssertionError("Master gain UI failed")
            root.destroy()
            report="VOXFORGE_DESKTOP_SELFTEST_PASS"
            code=0
        except Exception as e:
            report="VOXFORGE_DESKTOP_SELFTEST_FAIL: "+str(e)
            code=1
        if args.report:
            from pathlib import Path
            Path(args.report).write_text(report,encoding="utf-8")
        if not args.report: print(report)
        raise SystemExit(code)
    root=tk.Tk();App(root,args.library);root.mainloop()

if __name__=="__main__":main()
