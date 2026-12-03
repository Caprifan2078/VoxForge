"""Small local GUI for the experimental OpenVoice voice converter."""
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from pathlib import Path
import threading
import queue
import json
from voice_converter import run, VoiceConverter, RATE

def main():
    root=tk.Tk();root.title("VoxForge • Neural Voice Studio");root.geometry("760x580");root.minsize(630,520)
    frame=ttk.Frame(root,padding=20);frame.pack(fill="both",expand=True)
    ttk.Label(frame,text="NEURAL VOICE STUDIO",font=("Segoe UI",22,"bold")).pack(anchor="w")
    ttk.Label(frame,text="OpenVoice V2 ONNX • локальное изменение тембра • эксперимент").pack(anchor="w")
    vals={};widgets=[]
    def field(key,label,kind):
        ttk.Label(frame,text=label).pack(anchor="w",pady=(12,0))
        row=ttk.Frame(frame);row.pack(fill="x")
        v=tk.StringVar();vals[key]=v
        e=ttk.Entry(row,textvariable=v);e.pack(side="left",fill="x",expand=True);widgets.append(e)
        def choose():
            if kind=="dir":p=filedialog.askdirectory()
            elif kind=="save":p=filedialog.asksaveasfilename(defaultextension=".wav",filetypes=[("WAV","*.wav")])
            else:p=filedialog.askopenfilename(filetypes=[("WAV","*.wav")])
            if p:v.set(p)
        b=ttk.Button(row,text="Обзор",command=choose);b.pack(side="right");widgets.append(b)
    field("models","Папка двух моделей ONNX","dir")
    field("source","Исходная речь (PCM16 WAV, 1–20 с)","open")
    field("reference","Образец собственного голоса или голоса с разрешением владельца","open")
    field("output","Новый WAV-файл","save")
    status=tk.StringVar(value="Выберите файлы")
    consent=tk.BooleanVar(value=False)
    c=ttk.Checkbutton(frame,text="Я имею разрешение на использование голоса-образца",variable=consent);c.pack(anchor="w",pady=8);widgets.append(c)
    results=queue.Queue();busy=False
    cached_path=None;cached_model=None;last_output=None
    cancelled=threading.Event()
    def begin():
        nonlocal busy
        if busy:return
        if not consent.get() or not all(v.get() for v in vals.values()):status.set("Укажите все файлы и подтвердите разрешение");return
        args={k:v.get() for k,v in vals.items()}
        if Path(args["output"]).exists() and not messagebox.askyesno("Сохранить","Заменить существующий выходной файл?"):return
        busy=True;cancelled.clear()
        for w in widgets:w.configure(state="disabled")
        stop.configure(state="normal");listen.configure(state="disabled")
        status.set("Модель преобразует голос на CPU…")
        def work():
            nonlocal cached_path,cached_model
            try:
                path=Path(args["models"]).resolve()
                if cached_path!=path or cached_model is None:
                    new_model=VoiceConverter(path)
                    cached_model=new_model;cached_path=path
                stats=run(args["source"],args["reference"],args["output"],path,model=cached_model,cancel=cancelled.is_set)
                results.put((True,(stats,args["output"])))
            except Exception as e:results.put((False,str(e)))
        threading.Thread(target=work,daemon=False).start()
    b=ttk.Button(frame,text="Преобразовать голос",command=begin);b.pack(fill="x");widgets.append(b)
    actions=ttk.Frame(frame);actions.pack(fill="x",pady=4)
    def request_cancel():
        cancelled.set();status.set("Отмена запрошена; текущий вызов ONNX должен завершиться")
    stop=ttk.Button(actions,text="Отменить обработку",command=request_cancel,state="disabled");stop.pack(side="left")
    def play_result():
        if last_output is None:return
        try:
            import sys
            if sys.platform=="win32":
                import winsound
                winsound.PlaySound(str(last_output),winsound.SND_FILENAME|winsound.SND_ASYNC)
            else:status.set("Откройте сохранённый WAV в системном плеере")
        except Exception as e:status.set("Не удалось воспроизвести: "+str(e))
    listen=ttk.Button(actions,text="Прослушать WAV (Windows)",command=play_result,state="disabled");listen.pack(side="left")
    ttk.Label(frame,textvariable=status,wraplength=680).pack(anchor="w",pady=8)
    def poll():
        nonlocal busy,last_output
        try:ok,data=results.get_nowait()
        except queue.Empty:pass
        else:
            busy=False
            for w in widgets:w.configure(state="normal")
            stop.configure(state="disabled")
            if ok:
                stats,path=data;last_output=Path(path).resolve()
                status.set(f"Готово: {stats['seconds']:.2f} с аудио; вычисления {stats['inference_seconds']:.2f} с")
            else:status.set("Ошибка: "+str(data))
            listen.configure(state="normal" if last_output is not None else "disabled")
        root.after(100,poll)
    def close():
        if busy:status.set("Дождитесь завершения текущего преобразования");return
        root.destroy()
    root.protocol("WM_DELETE_WINDOW",close);poll();root.mainloop()
if __name__=="__main__":main()
