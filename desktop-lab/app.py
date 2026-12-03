"""VoxForge desktop lab: explicit local microphone-to-output routing."""
import argparse
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import sounddevice as sd
from native import Engine, FRAME, RATE, default_library
from features import Soundboard, load_clip, load_presets, save_presets, validate_preset, preset_path

PRESETS=(
    ("Оригинал",0,0,0,0,0),("Очистка",1,0,0,1,0),
    ("Глубокий бас",5,-5,-3,.75,0),("Светлый голос",5,4,2,.7,0),
    ("Мультяшный",5,9,5,.5,0),("Робот",5,-2,-1,.6,1),
    ("Рация",5,0,0,.5,2),("Призрак",5,-3,-4,.35,6),
)

class Live:
    def __init__(self,lib,input_id,output_id,channels,settings,mode):
        self.stop_event=threading.Event()
        self.error=None
        self.blocks=0
        self.xruns=0
        self.max_ms=0.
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
    def __init__(self,root,lib):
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
        root.geometry("760x650");root.minsize(620,560)
        self.custom=[];self.clip=None
        try:self.custom=load_presets(preset_path())
        except Exception as e:messagebox.showwarning("Пресеты","Не удалось прочитать свои пресеты: "+str(e))
        self.presets=list(PRESETS)+self.custom
        root.protocol("WM_DELETE_WINDOW",self.quit)
        frame=ttk.Frame(root,padding=20);frame.pack(fill="both",expand=True)
        ttk.Label(frame,text="VOXFORGE / LIVE",font=("Segoe UI",22,"bold")).pack(anchor="w")
        ttk.Label(frame,text="Быстрые эффекты голоса • без нейроклонирования • офлайн").pack(anchor="w",pady=(0,12))
        self.inputs={};self.outputs={}
        ttk.Label(frame,text="Микрофон").pack(anchor="w")
        self.input=ttk.Combobox(frame,state="readonly");self.input.pack(fill="x")
        ttk.Label(frame,text="Выход: виртуальный кабель или наушники").pack(anchor="w",pady=(8,0))
        self.output=ttk.Combobox(frame,state="readonly");self.output.pack(fill="x")
        self.refresh_btn=ttk.Button(frame,text="Обновить устройства",command=self.refresh);self.refresh_btn.pack(anchor="w",pady=6)
        self.safe=tk.BooleanVar(value=False)
        ttk.Checkbutton(frame,text="Подтверждаю: выбран кабель или наушники, не динамики",variable=self.safe).pack(anchor="w")
        self.output.bind("<<ComboboxSelected>>",lambda _:self.safe.set(False))
        ttk.Label(frame,text="Голос").pack(anchor="w",pady=(10,0))
        self.preset=ttk.Combobox(frame,state="readonly",values=[p[0] for p in self.presets]);self.preset.current(0);self.preset.pack(fill="x")
        edit=ttk.Frame(frame);edit.pack(fill="x",pady=4)
        self.add_preset=ttk.Button(edit,text="Создать свой голос",command=self.create_preset);self.add_preset.pack(side="left")
        self.remove_preset=ttk.Button(edit,text="Удалить свой",command=self.delete_preset);self.remove_preset.pack(side="left")
        self.gain=tk.DoubleVar(value=25)
        ttk.Label(frame,text="Громкость выхода (начните с низкой)").pack(anchor="w",pady=(8,0))
        ttk.Scale(frame,from_=0,to=100,variable=self.gain,command=self.set_gain).pack(fill="x")
        bar=ttk.Frame(frame);bar.pack(fill="x",pady=12)
        self.start_btn=ttk.Button(bar,text="● Включить микрофон",style="Live.TButton",command=self.start);self.start_btn.pack(side="left",expand=True,fill="x")
        self.stop_btn=ttk.Button(bar,text="Остановить",command=self.stop,state="disabled");self.stop_btn.pack(side="left",expand=True,fill="x")
        board=ttk.LabelFrame(frame,text="Soundboard • звуки в выбранный выход",padding=8);board.pack(fill="x",pady=5)
        self.clip_label=tk.StringVar(value="WAV 48 кГц PCM16, до 10 секунд")
        ttk.Label(board,textvariable=self.clip_label,wraplength=620).pack(anchor="w")
        row=ttk.Frame(board);row.pack(fill="x")
        ttk.Button(row,text="Открыть звук",command=self.open_clip).pack(side="left")
        ttk.Button(row,text="▶ Воспроизвести LIVE",command=self.play_clip).pack(side="left")
        ttk.Button(row,text="■ Стоп звука",command=self.stop_clip).pack(side="left")
        self.clip_gain=tk.DoubleVar(value=25)
        ttk.Scale(board,from_=0,to=50,variable=self.clip_gain).pack(fill="x")
        self.status=tk.StringVar(value="Выберите устройства")
        ttk.Label(frame,textvariable=self.status,wraplength=580).pack(anchor="w")
        ttk.Label(frame,text="Discord / OBS: выход VoxForge → CABLE Input; микрофон в приложении → CABLE Output. Требуется отдельный установленный драйвер.",wraplength=580).pack(anchor="w",pady=8)
        self.refresh();root.after(250,self.poll)
    def refresh(self):
        if self.live:return
        try:
            devices=sd.query_devices();apis=sd.query_hostapis()
            self.inputs={};self.outputs={}
            for i,d in enumerate(devices):
                name=f"{i}: {d['name']} [{apis[d['hostapi']]['name']}]"
                if d["max_input_channels"]>0:self.inputs[name]=i
                if d["max_output_channels"]>0:self.outputs[name]=i
            self.input.configure(values=list(self.inputs));self.output.configure(values=list(self.outputs))
            self.input.set("");self.output.set("");self.safe.set(False)
        except Exception as e:self.status.set(str(e))
    def create_preset(self):
        if self.live:return
        base=self.presets[self.preset.current()]
        name=simpledialog.askstring("Свой голос","Название",parent=self.root)
        if name is None:return
        pitch=simpledialog.askfloat("Высота","Полутоны −12…12",initialvalue=base[2],minvalue=-12,maxvalue=12,parent=self.root)
        if pitch is None:return
        formant=simpledialog.askfloat("Тембр","Полутоны −6…6",initialvalue=base[3],minvalue=-6,maxvalue=6,parent=self.root)
        if formant is None:return
        mix=simpledialog.askfloat("Очистка","Интенсивность 0…100%",initialvalue=base[4]*100,minvalue=0,maxvalue=100,parent=self.root)
        if mix is None:return
        try:
            p=validate_preset((name,5,pitch,formant,mix/100,base[5]))
            if p[0].casefold() in {v[0].casefold() for v in self.presets}:raise ValueError("Название уже существует")
            values=self.custom+[p]
            save_presets(preset_path(),values);self.custom=values;self.presets=list(PRESETS)+values
            self.preset.configure(values=[v[0] for v in self.presets]);self.preset.current(len(self.presets)-1)
        except Exception as e:messagebox.showerror("Пресет",str(e))
    def delete_preset(self):
        if self.live:return
        index=self.preset.current()-len(PRESETS)
        if not 0<=index<len(self.custom):return
        if not messagebox.askyesno("Пресет","Удалить собственный пресет?"):return
        try:
            values=self.custom[:index]+self.custom[index+1:]
            save_presets(preset_path(),values);self.custom=values;self.presets=list(PRESETS)+values
            self.preset.configure(values=[v[0] for v in self.presets]);self.preset.current(0)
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
        _,_,pitch,formants,mix,effect=self.presets[self.preset.current()]
        return pitch,formants,mix,effect,self.gain.get()/100
    def set_gain(self,_=None):
        if self.live:self.live.settings=self.settings()
    def start(self):
        if self.live:return
        try:
            if not self.safe.get():raise ValueError("Подтвердите безопасный выход")
            i=self.inputs[self.input.get()];o=self.outputs[self.output.get()]
            a=sd.query_devices(i);b=sd.query_devices(o)
            if a["hostapi"]!=b["hostapi"]:raise ValueError("Выберите устройства одного аудио API")
            if i==o:raise ValueError("Вход и выход должны быть разными устройствами")
            sd.check_input_settings(device=i,channels=1,dtype="int16",samplerate=RATE)
            channels=1
            try:sd.check_output_settings(device=o,channels=1,dtype="int16",samplerate=RATE)
            except sd.PortAudioError:
                channels=2;sd.check_output_settings(device=o,channels=2,dtype="int16",samplerate=RATE)
            self.live=Live(self.lib,i,o,channels,self.settings(),self.presets[self.preset.current()][1])
            for w in (self.input,self.output,self.preset,self.refresh_btn,self.start_btn,self.add_preset,self.remove_preset):w.configure(state="disabled")
            self.stop_btn.configure(state="normal");self.status.set("Микрофон включён • голос: "+self.preset.get())
        except Exception as e: self.status.set("Не удалось запустить: "+str(e))
    def stop(self):
        live,self.live=self.live,None
        if live:
            try:live.close()
            except Exception as e:self.status.set("Ошибка остановки: "+str(e))
            else:self.status.set("Остановлено")
        for w in (self.input,self.output,self.preset):w.configure(state="readonly")
        self.start_btn.configure(state="normal");self.refresh_btn.configure(state="normal");self.stop_btn.configure(state="disabled")
        self.add_preset.configure(state="normal");self.remove_preset.configure(state="normal")
    def poll(self):
        if self.live:
            l=self.live
            if l.error or not l.stream.active:
                error=l.error or "Аудиопоток остановлен"
                self.stop();self.status.set(error)
            else:self.status.set(f"LIVE • DSP {l.engine.delay_ms:.0f} мс • max CPU {l.max_ms:.2f} мс • сбои {l.xruns} • кадры {l.blocks}")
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
            root=tk.Tk();root.withdraw();root.update();root.destroy()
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
