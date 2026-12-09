"""Small local GUI for the experimental OpenVoice voice converter."""
import tkinter as tk
from tkinter import ttk,filedialog
from studio_ui import Choice,Sheet,install_theme,notice,ask_text,ask_integer
from pathlib import Path
import threading
import queue
import json
import os
import sys
import subprocess
import tempfile
from clone_audition import audition,audition_mix,audition_conditioning,audition_methods,dispose_audition
from preview_audio import play_preview,stop_preview,PreviewOwnershipError
from long_render import run_extended
from voice_converter import run, VoiceConverter, read_wav, MIX_METHODS
from install_models import install
from voice_gallery import available, gallery_root, VOICES, resolve_reference, resolve_preview
from reference_pool import REFERENCE_MODES
import voice_bank
from record_audio import microphone_wav
from reference_quality import inspect_reference,trim_reference_edges
from streaming import live_session, STABLE, FAST, RAPID, SHORT, CONTEXT_RAPID, OutputLevel, LiveStrength
from cpu_calibration import calibrate,AutoThreads,live_calibration_key
from audio_devices import list_devices,choices,choose_device,confirm_device,discord_pairs,cable_endpoint,confirm_live_route,discord_sources,discord_diagnostic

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

def default_models():
    if getattr(sys,"frozen",False):
        bundled=Path(sys.executable).parent/"models"
        if (bundled/"ref_encoder.onnx").is_file() and (bundled/"converter.onnx").is_file():
            return bundled
    return Path(os.environ.get("LOCALAPPDATA",Path.home()/".local"/"share"))/"VoxForge"/"OpenVoice"

def main(qa=None):
    root=tk.Tk();root.title("VoxForge • Голоса LIVE");root.minsize(650,500)
    root.configure(background="#111827")
    style=ttk.Style(root);style.theme_use("clam")
    style.configure(".",background="#111827",foreground="#e5edf8",font=("Segoe UI",10))
    style.configure("TLabel",background="#111827",foreground="#e5edf8")
    style.configure("TButton",background="#26354a",foreground="#e5edf8",padding=7)
    style.map("TButton",background=[("active","#344c68"),("disabled","#202b3b")],foreground=[("disabled","#8090a4")])
    style.configure("Nav.TButton",background="#26354a",foreground="#c4d2e3",padding=(12,8),font=("Segoe UI",10,"bold"))
    style.configure("Selected.Nav.TButton",background="#226b63",foreground="#ffffff",padding=(12,8),font=("Segoe UI",10,"bold"))
    style.configure("Live.TButton",background="#16734e",foreground="#ffffff",font=("Segoe UI",12,"bold"),padding=9)
    style.map("Live.TButton",background=[("active","#19875b"),("disabled","#26354a")])
    style.configure("TCombobox",fieldbackground="#202b3b",background="#26354a",foreground="#e5edf8",arrowcolor="#e5edf8")
    style.map("TCombobox",fieldbackground=[("readonly","#202b3b")],foreground=[("readonly","#e5edf8")],selectbackground=[("readonly","#202b3b")],selectforeground=[("readonly","#e5edf8")])
    style.configure("TEntry",fieldbackground="#202b3b",foreground="#e5edf8",insertcolor="#e5edf8")
    style.configure("TCheckbutton",background="#111827",foreground="#e5edf8")
    style.map("TCheckbutton",background=[("active","#202b3b")],foreground=[("disabled","#8090a4")])
    style.configure("TLabelframe",background="#111827",bordercolor="#34445a")
    style.configure("TLabelframe.Label",background="#111827",foreground="#9fb4cb")
    style.configure("TScale",background="#344b5c",troughcolor="#1d293b",bordercolor="#34445a",lightcolor="#344b5c",darkcolor="#344b5c")
    style.configure("TScrollbar",background="#34445a",troughcolor="#111827",bordercolor="#111827",lightcolor="#34445a",darkcolor="#34445a",arrowcolor="#a8b8cb")
    for sty,col in (("TButton","#26354a"),("Nav.TButton","#26354a"),("Selected.Nav.TButton","#226b63"),("Live.TButton","#16734e")):
        style.configure(sty,borderwidth=1,bordercolor="#34445a",lightcolor=col,darkcolor=col,relief="flat",focuscolor="#8bd4c6")
    style.configure("TCombobox",bordercolor="#46586d",lightcolor="#202b3b",darkcolor="#202b3b",padding=3)
    style.configure("TEntry",bordercolor="#46586d",lightcolor="#202b3b",darkcolor="#202b3b",padding=3)
    style.configure("TLabelframe",borderwidth=1,relief="solid",lightcolor="#34445a",darkcolor="#34445a")
    root.option_add("*TCombobox*Listbox.background","#202b3b")
    root.option_add("*TCombobox*Listbox.foreground","#e5edf8")
    root.option_add("*TCombobox*Listbox.selectBackground","#16734e")
    install_theme(root)
    width=max(650,min(850,root.winfo_screenwidth()-80))
    height=max(500,min(760,root.winfo_screenheight()-100))
    root.geometry("650x500" if qa is not None else f"{width}x{height}")
    root.columnconfigure(0,weight=1);root.rowconfigure(0,weight=1)
    footer=ttk.Frame(root,padding=(12,8));footer.grid(row=1,column=0,sticky="ew")
    footer.columnconfigure(0,weight=1)
    body=ttk.Frame(root);body.grid(row=0,column=0,sticky="nsew")
    canvas=tk.Canvas(body,highlightthickness=0,background="#111827")
    scrollbar=ttk.Scrollbar(body,orient="vertical",command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right",fill="y");canvas.pack(side="left",fill="both",expand=True)
    frame=ttk.Frame(canvas,padding=14)
    window=canvas.create_window((0,0),window=frame,anchor="nw")
    frame.bind("<Configure>",lambda _:canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>",lambda e:canvas.itemconfigure(window,width=e.width))
    root.bind_all("<MouseWheel>",lambda e:canvas.yview_scroll(-int(e.delta/120),"units"))
    header=ttk.Frame(frame);header.pack(fill="x")
    ttk.Label(header,text="VoxForge",font=("Segoe UI",22,"bold")).pack(side="left")
    ttk.Button(header,text="← Classic · 50 голосов без ИИ",command=lambda:open_live()).pack(side="right")
    ttk.Label(frame,text="Локальная студия голоса  ·  OpenVoice V2",foreground="#9fb4cb").pack(anchor="w")
    nav=ttk.Frame(frame);nav.pack(fill="x",pady=(8,6))
    voice_panel=ttk.LabelFrame(frame,text="ГОЛОС",padding=10);voice_panel.pack(fill="x",pady=(0,8))
    quick=ttk.LabelFrame(frame,text="МИКРОФОН  ·  LIVE",padding=10);quick.pack(fill="x")
    studio=ttk.LabelFrame(frame,text="СТУДИЯ  ·  ЗАПИСЬ И НАСТРОЙКИ",padding=10)
    live_action=ttk.Frame(quick);live_action.pack(fill="x",pady=(0,4))
    recording=ttk.Frame(studio);recording.pack(fill="x")
    studio_action=ttk.Frame(recording);studio_action.pack(fill="x",pady=(0,5))
    advanced=ttk.Frame(studio)
    vals={};widgets=[]
    def switch_mode(mode):
        if busy:return
        if mode not in ("live","studio"):raise ValueError("Invalid mode")
        quick.pack_forget();studio.pack_forget()
        (quick if mode=="live" else studio).pack(fill="x",pady=(0,8))
        live_tab.configure(style="Selected.Nav.TButton" if mode=="live" else "Nav.TButton")
        studio_tab.configure(style="Selected.Nav.TButton" if mode=="studio" else "Nav.TButton")
        canvas.yview_moveto(0.)
    live_tab=ttk.Button(nav,text="●  Микрофон",style="Selected.Nav.TButton",command=lambda:switch_mode("live"))
    studio_tab=ttk.Button(nav,text="▤  Студия записи",style="Nav.TButton",command=lambda:switch_mode("studio"))
    live_tab.pack(side="left",fill="x",expand=True,padx=(0,4));studio_tab.pack(side="left",fill="x",expand=True)
    widgets.extend((live_tab,studio_tab))
    def field(key,label,kind,parent=recording):
        ttk.Label(parent,text=label).pack(anchor="w",pady=(5,0))
        row=ttk.Frame(parent);row.pack(fill="x")
        v=tk.StringVar();vals[key]=v
        e=ttk.Entry(row,textvariable=v);e.pack(side="left",fill="x",expand=True);widgets.append(e)
        def choose():
            if kind=="dir":p=filedialog.askdirectory()
            elif kind=="save":p=filedialog.asksaveasfilename(defaultextension=".wav",filetypes=[("WAV","*.wav")])
            else:p=filedialog.askopenfilename(filetypes=[("WAV","*.wav")])
            if p:v.set(p)
        b=ttk.Button(row,text="Обзор",command=choose);b.pack(side="right");widgets.append(b)
    field("models","Папка моделей ONNX","dir",advanced)
    vals["models"].set(str(default_models()))
    install_btn=ttk.Button(advanced,text="Установить / проверить модели (≈34 МБ)",command=lambda:install_now());install_btn.pack(anchor="w",pady=4);widgets.append(install_btn)
    cpu_row=ttk.Frame(advanced);cpu_row.pack(fill="x",pady=4)
    ttk.Label(cpu_row,text="Потоки CPU:").pack(side="left")
    default_threads=min(4,os.cpu_count() or 1)
    cpu_choice=Choice(cpu_row,state="readonly",title="Потоки процессора",width=20,values=["Авто CPU"]+[str(n) for n in range(1,min(8,os.cpu_count() or 1)+1)])
    cpu_choice.current(0);cpu_choice.pack(side="left",padx=6);widgets.append(cpu_choice)
    calibrate_btn=ttk.Button(cpu_row,text="Подобрать CPU",command=lambda:calibrate_cpu());calibrate_btn.pack(side="left");widgets.append(calibrate_btn)
    def selected_threads():
        return default_threads if cpu_choice.current()==0 else int(cpu_choice.get())
    field("source","Исходная речь · WAV до 120 с","open")
    rec_source=ttk.Button(recording,text="● Записать свой голос",command=lambda:record_now("source"));rec_source.pack(anchor="w");widgets.append(rec_source)
    field("reference","Свой эталон голоса · только с разрешением","open",advanced)
    rec_ref=ttk.Button(advanced,text="● Записать эталон",command=lambda:record_now("reference"));rec_ref.pack(anchor="w");widgets.append(rec_ref)
    check_ref=ttk.Button(advanced,text="Проверить качество эталона",command=lambda:check_reference());check_ref.pack(anchor="w");widgets.append(check_ref)
    voices=available(gallery_root())
    gallery=voice_panel
    category_row=ttk.Frame(gallery);category_row.pack(fill="x",pady=(0,5))
    category=Choice(category_row,state="readonly",title="Категория голосов",width=15,values=["Все голоса","Мужские","Женские","Игровые"])
    category.current(0);category.pack(side="left",padx=(0,8));widgets.append(category)
    selected_voice_label=tk.StringVar(value="Выберите голос")
    ttk.Label(category_row,textvariable=selected_voice_label,foreground="#a8d7ce",wraplength=310).pack(side="left",fill="x",expand=True)
    row=ttk.Frame(gallery);row.pack(fill="x")
    visible_voices=list(voices)
    voice_choice=Choice(row,state="readonly",title="Выберите голос",values=[v[1] for v in visible_voices]);voice_choice.pack(side="left",fill="x",expand=True)
    widgets.append(voice_choice)
    groups=({"bass","warm","bright_m","narrator","host","guardian","villain","space"},{"low_f","soft_f","bright_f","character","mage","sprite"},{"guardian","villain","space","mage","sprite","character"})
    def filter_voices(_=None):
        chosen=category.current()
        old_ref=vals["reference"].get()
        visible_voices[:]=[v for v in voices if chosen<=0 or v[0] in groups[chosen-1]]
        voice_choice.configure(values=[v[1] for v in visible_voices])
        match=next((i for i,v in enumerate(visible_voices) if str(v[2])==old_ref),None)
        if match is None:voice_choice.set("")
        else:voice_choice.current(match)
    category.bind("<<ComboboxSelected>>",filter_voices)
    def use_voice():
        index=voice_choice.current()
        if 0<=index<len(visible_voices):
            chosen=visible_voices[index]
            vals["reference"].set(str(chosen[2]))
            consent.set(True)  # Built-in synthetic catalog.
            selected_voice_label.set(chosen[1])
            status.set("Выбран голос: "+chosen[1]+". Можно прослушать пример или включить микрофон.")
    def preview_voice():
        index=voice_choice.current()
        if 0<=index<len(visible_voices):
            try:play_file(resolve_preview(visible_voices[index],selected_reference_mode()))
            except (OSError,ValueError) as e:status.set(str(e))
        else:status.set("Сначала выберите голос в списке.")
    def manage_bank():
        if busy:return
        path=voice_bank.bank_path()
        try:rows=voice_bank.load(path)
        except Exception as e:status.set("Банк голосов: "+str(e));return
        dialog=tk.Toplevel(root);dialog.title("Мои голоса");dialog.transient(root);dialog.geometry("690x530");dialog.minsize(570,450);dialog.grab_set()
        panel=ttk.Frame(dialog,padding=14);panel.pack(fill="both",expand=True)
        ttk.Label(panel,text="Мои голоса",font=("Segoe UI",16,"bold")).pack(anchor="w")
        ttk.Label(panel,text="Локальные ссылки на WAV и настройки тембра. Разрешение подтверждается при каждом выборе.",wraplength=560).pack(anchor="w",pady=6)
        search=tk.StringVar()
        search_row=ttk.Frame(panel);search_row.pack(fill="x",pady=(0,6))
        ttk.Label(search_row,text="Поиск:").pack(side="left")
        ttk.Entry(search_row,textvariable=search).pack(side="left",fill="x",expand=True,padx=6)
        count=tk.StringVar();ttk.Label(search_row,textvariable=count).pack(side="right")
        list_area=ttk.Frame(panel);list_area.pack(fill="both",expand=True)
        choices=tk.Listbox(list_area,background="#202b3b",foreground="#e5edf8",selectbackground="#16734e",exportselection=False)
        scroll=ttk.Scrollbar(list_area,orient="vertical",command=choices.yview);choices.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y");choices.pack(side="left",fill="both",expand=True)
        visible=[];importing=False
        note=tk.StringVar()
        ttk.Label(panel,textvariable=note,wraplength=430).pack(anchor="w")
        def filter_rows(*_):
            nonlocal visible
            visible=voice_bank.find(rows,search.get());choices.delete(0,"end")
            for r in visible:choices.insert("end",r["name"]+" · "+str(r["strength"])+"%")
            count.set(f"{len(visible)} / {len(rows)}")
        def refresh():
            nonlocal rows
            rows=voice_bank.load(path);filter_rows()
        search.trace_add("write",filter_rows)
        def current():
            index=choices.curselection()
            if not index:raise ValueError("Выберите профиль")
            return visible[index[0]]
        def store():
            if importing:return
            try:
                ref=vals["reference"].get()
                read_wav(ref)
                if not consent.get():raise ValueError("Сначала подтвердите разрешение на текущий образец.")
                name=ask_text(dialog,"Сохранить голос","Название профиля:")
                if name is None:return
                voice_bank.add(path,name,ref,round(strength.get()));refresh();note.set("Профиль сохранён. WAV не копировался.")
            except Exception as e:note.set(str(e))
        def activate():
            if importing:return
            try:
                p,value=voice_bank.select(current())
                vals["reference"].set(str(p));consent.set(False);set_strength(value)
                status.set("Профиль выбран. Подтвердите разрешение на образец.");stop_audio();dialog.destroy()
            except Exception as e:note.set(str(e))
        def edit_profile():
            if importing:return
            try:
                r=current()
                name=ask_text(dialog,"Редактировать голос","Название:",r["name"])
                if name is None:return
                amount=ask_integer(dialog,"Настройка тембра","Сила 0–100%:",r["strength"],0,100)
                if amount is None:return
                voice_bank.update_profile(path,r["name"],name,amount);refresh();note.set("Настройки сохранены. Образец не изменён.")
            except Exception as e:note.set(str(e))
        def repair():
            if importing:return
            try:
                r=current()
                replacement=filedialog.askopenfilename(parent=dialog,title="Найдите перемещённый оригинальный WAV",filetypes=[("WAV","*.wav")])
                if not replacement:return
                voice_bank.relink(path,r["name"],replacement);refresh();note.set("Путь восстановлен; SHA-256 совпадает.")
            except Exception as e:note.set(str(e))
        def preview_profile():
            if importing:return
            try:
                p,_=voice_bank.select(current())
                quality=inspect_reference(p)
                note.set(f"{quality['seconds']:.1f} с · активный звук {quality['active_seconds']:.1f} с · {quality['rms_dbfs']:.1f} дБFS. Оценка сигнала, не сходства.")
                play_file(p)
            except Exception as e:note.set(str(e))
        def delete():
            if importing:return
            try:
                r=current()
                if notice(dialog,"Удалить профиль",r["name"]+"? Исходный WAV останется.",confirm=True):
                    voice_bank.remove(path,r["name"]);refresh();note.set("Удалена только ссылка.")
            except Exception as e:note.set(str(e))
        def batch_import():
            nonlocal importing
            if importing:return
            files=filedialog.askopenfilenames(parent=dialog,title="Разрешённые голосовые образцы (до 12)",filetypes=[("WAV","*.wav")])
            if not files:return
            if len(files)>12:note.set("Выберите не более 12 WAV за раз.");return
            if not notice(dialog,"Импорт","У вас есть разрешение на использование всех выбранных голосов? WAV останутся в исходных папках.",confirm=True):return
            importing=True;note.set("Проверяем WAV и дубликаты…")
            q=queue.Queue();amount=round(strength.get())
            def work():
                try:q.put((True,voice_bank.add_many(path,list(files),amount)))
                except Exception as e:q.put((False,str(e)))
            def poll_import():
                nonlocal importing
                try:ok,result=q.get_nowait()
                except queue.Empty:dialog.after(100,poll_import);return
                importing=False
                if ok:
                    refresh();note.set(f"Добавлено: {len(result['added'])}; пропущено: {len(result['skipped'])}")
                    if result["skipped"]:
                        notice(dialog,"Пропущенные файлы","\n".join(r["file"]+": "+r["reason"] for r in result["skipped"]))
                else:note.set(str(result))
            threading.Thread(target=work,daemon=False).start();dialog.after(100,poll_import)
        def dismiss():
            if importing:note.set("Идёт проверка файлов.");return
            stop_audio();dialog.destroy()
        dialog.protocol("WM_DELETE_WINDOW",dismiss)
        tools_row=ttk.Frame(panel);tools_row.pack(fill="x",pady=(6,0))
        ttk.Button(tools_row,text="▶ Образец",command=preview_profile).pack(side="left")
        ttk.Button(tools_row,text="Стоп звука",command=stop_audio).pack(side="left",padx=4)
        ttk.Button(tools_row,text="Настройки",command=edit_profile).pack(side="left",padx=4)
        ttk.Button(tools_row,text="Восстановить путь",command=repair).pack(side="left")
        bar=ttk.Frame(panel);bar.pack(fill="x",pady=8)
        ttk.Button(bar,text="+ Импорт WAV",command=batch_import).pack(side="left",padx=(0,4))
        ttk.Button(bar,text="+ Сохранить текущий",command=store).pack(side="left")
        ttk.Button(bar,text="Выбрать",command=activate).pack(side="left",padx=4)
        ttk.Button(bar,text="Удалить",command=delete).pack(side="right")
        refresh()
    use_btn=ttk.Button(row,text="Выбрать",command=use_voice);use_btn.pack(side="left",padx=(4,0));widgets.append(use_btn)
    bank_btn=ttk.Button(row,text="Мои голоса",command=manage_bank);bank_btn.pack(side="left",padx=(4,0));widgets.append(bank_btn)
    preview_btn=ttk.Button(row,text="▶ Пример",command=preview_voice);preview_btn.pack(side="left",padx=(4,0));widgets.append(preview_btn)
    if voices:voice_choice.current(0)
    else:ttk.Label(gallery,text="Галерея не установлена. Можно выбрать собственный WAV.").pack(anchor="w")
    field("output","Сохранить результат · WAV","save")
    strength=tk.DoubleVar(value=45)
    clarity_mode=tk.BooleanVar(value=False)
    live_clarity_mode=tk.BooleanVar(value=False)
    low_latency_mode=tk.BooleanVar(value=False)
    wet_mix=tk.DoubleVar(value=100)
    mix_method=tk.StringVar(value="waveform")
    wet_label=tk.StringVar(value="Смесь записи: 100% нейросеть")
    strength_label=tk.StringVar(value="Сила изменения тембра: 45%")
    live_strength_value=tk.DoubleVar(value=45)
    live_strength_label=tk.StringVar(value="Тембр: 45%")
    ttk.Label(recording,textvariable=strength_label).pack(anchor="w",pady=(6,0))
    scale=ttk.Scale(recording,from_=0,to=100,variable=strength,command=lambda value:set_strength(round(float(value))))
    scale.pack(fill="x");widgets.append(scale)
    strength_row=ttk.Frame(recording);strength_row.pack(fill="x",pady=4)
    def set_strength(value):
        strength.set(value);strength_label.set(f"Сила изменения тембра: {value}%")
        live_strength_value.set(max(1,value));live_strength_label.set(f"Тембр: {max(1,value)}%")
    def conditioned_preset(value):
        # The measured profiles use conditioned inference and no dry waveform.
        # LIVE retains its separate unconditioned inference implementation.
        set_strength(value);clarity_mode.set(True);match_volume.set(True);set_wet(100)
    strength_buttons=[]
    for name,value in (("Мягко · 25%",25),("Баланс · 65%",65),("Тембр · 100%",100)):
        btn=ttk.Button(strength_row,text=name,command=lambda v=value:conditioned_preset(v));btn.pack(side="left",expand=True,fill="x",padx=2)
        widgets.append(btn);strength_buttons.append(btn)
    audition_btn=ttk.Button(studio_action,text="Сравнить 25 / 65 / 100%",command=lambda:begin_audition("clarity"));audition_btn.pack(side="right",fill="x",expand=True,padx=(4,0));widgets.append(audition_btn)
    match_volume=tk.BooleanVar(value=True)
    volume_btn=ttk.Checkbutton(advanced,text="Согласовать громкость результата с исходником",variable=match_volume);volume_btn.pack(anchor="w");widgets.append(volume_btn)
    clarity_btn=ttk.Checkbutton(recording,text="WAV · подготовка уровня речи",variable=clarity_mode);clarity_btn.pack(anchor="w");widgets.append(clarity_btn)
    ttk.Label(recording,text="Русский режим экспериментальный: русский не входит в нативный список OpenVoice V2. 25% — самый мягкий из проверенных вариантов, но WER пока хуже исходника; 100% сильнее меняет тембр и чаще сильнее ухудшает разборчивость. Сравните на слух.",foreground="#9fb4cb",wraplength=500).pack(anchor="w")
    ttk.Label(advanced,textvariable=wet_label).pack(anchor="w",pady=(6,0))
    def set_wet(value):
        n=max(0,min(100,round(float(value))));wet_mix.set(n)
        wet_label.set(f"Смесь записи: {n}% нейросеть · {100-n}% исходник")
    wet_scale=ttk.Scale(advanced,from_=0,to=100,variable=wet_mix,command=set_wet)
    wet_scale.pack(fill="x");widgets.append(wet_scale)
    ttk.Label(advanced,text="Способ смешивания WAV").pack(anchor="w",pady=(5,0))
    mix_method_choice=Choice(advanced,state="readonly",title="Способ смешивания WAV",width=36,
        values=["Обычная форма волны","Спектральная · фаза исходника (эксп.)","Hybrid · детали речи (эксп.)"])
    mix_method_choice.current(0);mix_method_choice.pack(fill="x",pady=2);widgets.append(mix_method_choice)
    def selected_mix_method():
        index=mix_method_choice.current()
        if not 0<=index<len(MIX_METHODS):raise ValueError("Выберите способ смешивания WAV")
        value=MIX_METHODS[index]
        mix_method.set(value)
        return value
    ttk.Label(advanced,text="Спектральный режим сохраняет фазу исходника. Hybrid сильнее сохраняет нейросетевой низ и восстанавливает часть верхних деталей исходной речи. Оба экспериментальные; только WAV.",wraplength=480).pack(anchor="w")
    wet_row=ttk.Frame(advanced);wet_row.pack(fill="x",pady=3)
    def clarity_preset():
        conditioned_preset(25)
    def mixed_preset():
        set_strength(45);clarity_mode.set(True);set_wet(75)
    for label,action in (("Мягко · без сухой смеси",clarity_preset),("Смесь 75% (тест)",mixed_preset),("Только нейросеть",lambda:set_wet(100))):
        b=ttk.Button(wet_row,text=label,command=action);b.pack(side="left",expand=True,fill="x",padx=2);widgets.append(b)
    conditioning_audition_btn=ttk.Button(advanced,text="A/B · обычный / подготовленный голос",command=lambda:begin_audition("conditioning"));conditioning_audition_btn.pack(fill="x",pady=3);widgets.append(conditioning_audition_btn)
    mix_audition_btn=ttk.Button(advanced,text="Сравнить смеси · 50 / 75 / 100%",command=lambda:begin_audition("mix"));mix_audition_btn.pack(fill="x",pady=3);widgets.append(mix_audition_btn)
    methods_audition_btn=ttk.Button(advanced,text="A/B/C · три метода на одном результате ИИ",command=lambda:begin_audition("methods"));methods_audition_btn.pack(fill="x",pady=3);widgets.append(methods_audition_btn)
    ttk.Label(advanced,text="Только WAV-обработка. Подмешивание исходника может ослабить сходство или дать фазовые призвуки.",wraplength=480).pack(anchor="w")
    live_clarity_btn=ttk.Checkbutton(advanced,text="LIVE · подготовка уровня речи (эксперимент)",variable=live_clarity_mode)
    live_clarity_btn.pack(anchor="w");widgets.append(live_clarity_btn)
    low_latency_btn=ttk.Checkbutton(advanced,text="LIVE · меньший буфер (тест, риск остановки)",variable=low_latency_mode)
    low_latency_btn.pack(anchor="w");widgets.append(low_latency_btn)
    ttk.Label(advanced,text="Проверяется перед открытием микрофона; может повлиять на задержку. Смесь WAV на LIVE не действует.",wraplength=480).pack(anchor="w")
    trim_ref=tk.BooleanVar(value=False)
    trim_cb=ttk.Checkbutton(advanced,text="Убрать тишину по краям эталона (эксперимент)",variable=trim_ref);trim_cb.pack(anchor="w");widgets.append(trim_cb)
    ttk.Label(advanced,text="Подготовка голоса-эталона").pack(anchor="w",pady=(5,0))
    reference_choice=Choice(advanced,state="readonly",title="Подготовка эталона",values=["Исходный эталон","Усреднение 3 частей · 15–20 с","Устойчивый · 3–20 с (эксп.)"])
    reference_choice.current(0);reference_choice.pack(fill="x",pady=2);widgets.append(reference_choice)
    ttk.Label(advanced,text="Устойчивый режим использует расширенные образцы готовых голосов или выбранный WAV, отбрасывает тихие/перегруженные фрагменты и сравнивает эмбеддинги. Сходство не гарантируется.",wraplength=480).pack(anchor="w")
    def selected_reference_mode():
        index=reference_choice.current()
        if not 0<=index<len(REFERENCE_MODES):raise ValueError("Выберите подготовку эталона")
        return REFERENCE_MODES[index]
    status=tk.StringVar(value="Выберите готовый голос или свой образец")
    consent=tk.BooleanVar(value=False)
    # A permission confirmation applies to the selected reference, not every future file.
    def reference_changed(*_):
        consent.set(False)
        selected_voice_label.set("Свой образец · подтвердите разрешение" if vals["reference"].get() else "Выберите голос")
        if not any(str(v[2])==vals["reference"].get() for v in voices):
            voice_choice.set("")
            status.set("Для своего эталона подтвердите разрешение в настройках студии.")
    vals["reference"].trace_add("write",reference_changed)
    c=ttk.Checkbutton(advanced,text="Я имею разрешение на использование голоса-образца",variable=consent);c.pack(anchor="w",pady=6);widgets.append(c)
    voice_choice.bind("<<ComboboxSelected>>",lambda _:use_voice())
    if voices:use_voice()
    results=queue.Queue();busy=False
    cached_key=None;cached_model=None;last_output=None;playback_backend=None
    auto_threads=AutoThreads()
    def get_model(path,threads,reference_mode="whole",speech_mode=False):
        nonlocal cached_key,cached_model
        key=(Path(path).resolve(),threads)
        if cached_key!=key or cached_model is None:
            # Release the previous sessions before allocating a new thread pool.
            cached_model=None;cached_key=None
            if cancelled.is_set():raise InterruptedError("Отменено")
            publish_progress({"phase":"model_sessions"})
            cached_model=VoiceConverter(key[0],threads=threads);cached_key=key
            if cancelled.is_set():raise InterruptedError("Отменено")
        if reference_mode not in REFERENCE_MODES:raise ValueError("Invalid reference mode")
        cached_model.reference_mode=reference_mode
        cached_model.speech_mode=speech_mode
        return cached_model
    cancelled=threading.Event()
    live_progress=None
    comparison_step=0;comparison_total=3
    def publish_progress(value):
        nonlocal live_progress
        live_progress=value
    def calibrate_cpu():
        nonlocal busy,live_progress
        if busy:return
        if not voices:status.set("Для калибровки нужна встроенная синтетическая галерея");return
        path=vals["models"].get().strip()
        if not path:status.set("Укажите папку моделей");return
        fixture=voices[0][2]
        candidates=sorted({1,min(2,os.cpu_count() or 1),default_threads})
        if not stop_audio_action():return
        busy=True;cancelled.clear();live_progress=None
        for w in widgets:w.configure(state="disabled")
        listen.configure(state="disabled");stop.configure(state="normal")
        status.set("Калибровка CPU на встроенном образце, без микрофона…")
        def work():
            try:
                ref=read_wav(fixture)
                result=calibrate(lambda n:get_model(path,n),ref,candidates,cancelled.is_set,publish_progress)
                results.put((True,("calibration",result)))
            except Exception as e:results.put((False,str(e)))
        threading.Thread(target=work,daemon=False).start()
    def check_reference():
        nonlocal busy
        if busy:return
        path=vals["reference"].get()
        if not path:status.set("Выберите WAV-эталон");return
        try:path=resolve_reference(voices,path,selected_reference_mode())
        except (OSError,ValueError) as e:status.set(str(e));return
        if not stop_audio_action():return
        busy=True;cancelled.clear()
        for w in widgets:w.configure(state="disabled")
        listen.configure(state="disabled")
        status.set("Проверка локального WAV…")
        def work():
            try:results.put((True,("quality",inspect_reference(path))))
            except Exception as e:results.put((False,str(e)))
        threading.Thread(target=work,daemon=False).start()
    def current_devices():
        import sounddevice as sd
        return list_devices(sd.query_devices(),sd.query_hostapis())
    def record_now(kind):
        nonlocal busy
        if busy:return
        if kind=="reference" and not notice(root,"Разрешение владельца","Это ваш голос или владелец прямо разрешил записать его для преобразования?",confirm=True):return
        if not notice(root,"Микрофон","Записать звук с выбранного микрофона в локальный WAV? Запись начнётся после выбора файла.",confirm=True):
            return
        try:
            device=choose_device(root,"Микрофон",choices(current_devices(),"input"))
            if device is None:return
            seconds=ask_integer(root,"Длительность","Секунд записи (1–20)",8,1,20)
            if seconds is None:return
            dest=filedialog.asksaveasfilename(defaultextension=".wav",filetypes=[("WAV","*.wav")])
            if not dest:return
            if Path(dest).exists():raise ValueError("Выберите новое имя, существующая запись не заменяется")
        except Exception as e:status.set(str(e));return
        if not stop_audio_action():return
        busy=True;cancelled.clear()
        for w in widgets:w.configure(state="disabled")
        listen.configure(state="disabled");stop.configure(state="normal")
        status.set(f"● Запись {seconds} с…")
        def work():
            try:
                microphone_wav(dest,seconds,confirm_device(device,current_devices()),cancelled.is_set)
                results.put((True,("record",kind,dest)))
            except Exception as e:results.put((False,str(e)))
        threading.Thread(target=work,daemon=False).start()
    def install_now():
        nonlocal busy
        if busy:return
        folder=vals["models"].get().strip()
        if not folder:status.set("Укажите папку моделей");return
        if not notice(root,"Модели","Скачать или проверить модели OpenVoice с Hugging Face? Аудиозаписи не отправляются.",confirm=True):return
        busy=True;cancelled.clear()
        for w in widgets:w.configure(state="disabled")
        listen.configure(state="disabled");stop.configure(state="normal")
        status.set("Проверка локальных моделей…")
        def work():
            nonlocal cached_key,cached_model
            try:
                report=install(Path(folder),cancel=cancelled.is_set,progress=publish_progress)
                if not report["offline"]:cached_key=None;cached_model=None
                results.put((True,None))
            except Exception as e:results.put((False,str(e)))
        threading.Thread(target=work,daemon=False).start()
    def begin():
        nonlocal busy
        if busy:return
        if not consent.get() or not all(v.get() for v in vals.values()):status.set("Укажите все файлы и подтвердите разрешение");return
        args={k:v.get() for k,v in vals.items()}
        amount=round(strength.get())/100;level_match=match_volume.get();trim=trim_ref.get();threads=selected_threads();reference_mode=selected_reference_mode();speech_mode=clarity_mode.get();wet=round(wet_mix.get())/100;method=selected_mix_method()
        try:args["reference"]=resolve_reference(voices,args["reference"],reference_mode)
        except (OSError,ValueError) as e:status.set(str(e));return
        if Path(args["output"]).exists() and not notice(root,"Сохранить","Заменить существующий выходной файл?",confirm=True):return
        if not stop_audio_action():return
        busy=True;cancelled.clear()
        for w in widgets:w.configure(state="disabled")
        stop.configure(state="normal");listen.configure(state="disabled")
        status.set("Модель преобразует голос на CPU…")
        def work():
            try:
                path=Path(args["models"]).resolve()
                model=get_model(path,threads,reference_mode,speech_mode)
                stats=run_extended(args["source"],args["reference"],args["output"],path,model=model,cancel=cancelled.is_set,strength=amount,match_volume=level_match,trim_reference=trim,progress=lambda n,total:publish_progress({"phase":"render","done":n,"total":total}),wet_mix=wet,mix_method=method)
                results.put((True,(stats,args["output"])))
            except Exception as e:results.put((False,str(e)))
        threading.Thread(target=work,daemon=False).start()
    def begin_audition(kind="strength"):
        nonlocal busy,comparison_step,comparison_total
        if busy:return
        if not consent.get() or not all(vals[k].get() for k in ("models","source","reference")):
            status.set("Для сравнения выберите исходную речь, образец и подтвердите разрешение.");return
        if kind not in ("strength","mix","clarity","conditioning","methods"):raise ValueError("Unknown comparison")
        args={k:vals[k].get() for k in ("models","source","reference")};args["comparison"]=kind
        threads=selected_threads();reference_mode=selected_reference_mode();trim=trim_ref.get();level=match_volume.get();speech_mode=clarity_mode.get();wet=round(wet_mix.get())/100;amount=round(strength.get())/100;method=selected_mix_method()
        try:args["reference"]=resolve_reference(voices,args["reference"],reference_mode)
        except (OSError,ValueError) as e:status.set(str(e));return
        if kind=="clarity":speech_mode=True;wet=1.;level=True
        if kind in ("conditioning","methods") and amount<=0:status.set("Для A/B выберите тембр выше 0%.");return
        if not stop_audio_action():return
        busy=True;cancelled.clear();comparison_step=1;comparison_total=2 if kind=="conditioning" else 3
        for w in widgets:w.configure(state="disabled")
        listen.configure(state="disabled");stop.configure(state="normal")
        status.set("Сравнение: подготовка локальных вариантов…")
        def progress(n):
            nonlocal comparison_step
            comparison_step=n
        def work():
            temp=None
            try:
                temp=tempfile.TemporaryDirectory(prefix="vox-audition-")
                model=get_model(args["models"],threads,reference_mode,speech_mode)
                if kind=="mix":rows=audition_mix(model,args["source"],args["reference"],temp.name,amount,cancelled.is_set,progress,trim,level,mix_method=method)
                elif kind=="methods":rows=audition_methods(model,args["source"],args["reference"],temp.name,amount,cancelled.is_set,progress,trim,level)
                elif kind=="conditioning":rows=audition_conditioning(model,args["source"],args["reference"],temp.name,amount,cancelled.is_set,progress,trim,level)
                else:rows=audition(model,args["source"],args["reference"],temp.name,cancelled.is_set,progress,trim,level,wet_mix=wet,strengths=(.25,.65,1.) if kind=="clarity" else (.45,.65,1.),mix_method=method)
                if cancelled.is_set():raise InterruptedError("Сравнение отменено")
                results.put((True,("audition",temp,rows,args)))
            except Exception as e:
                if temp is not None:temp.cleanup()
                results.put((False,str(e)))
        threading.Thread(target=work,daemon=False).start()
    def show_audition(temp,rows,args):
        mix_comparison=args.get("comparison")=="mix"
        methods_comparison=args.get("comparison")=="methods"
        method_labels={"waveform":"Обычная","source_phase_spectral":"Спектральная","speech_detail_hybrid":"Hybrid"}
        conditioning_comparison=args.get("comparison")=="conditioning"
        dialog=tk.Toplevel(root)
        try:
            dialog.title("VoxForge • A/B подготовки речи" if conditioning_comparison else "VoxForge • Сравнение методов" if methods_comparison else "VoxForge • Сравнение смеси" if mix_comparison else "VoxForge • Сравнение тембра");dialog.transient(root);dialog.grab_set()
            dialog.geometry("520x390");dialog.minsize(420,330)
            panel=ttk.Frame(dialog,padding=16);panel.pack(fill="both",expand=True)
            ttk.Label(panel,text="Выберите голос на слух",font=("Segoe UI",16,"bold")).pack(anchor="w")
            method_name=method_labels.get(rows[0].get("mix_method"),"Обычная")
            description=(f"Один результат модели, три смеси с исходной речью. Тембр: {rows[0]['strength']}%. Метод: {method_name}. Только для WAV." if mix_comparison else f"Одна фраза, три силы преобразования. Смесь: {rows[0]['wet_mix']*100:.0f}% нейросеть.")
            if methods_comparison:description=f"Одна фраза, один результат модели, три метода при номинальной смеси 75%. Тембр {rows[0]['strength']}%. Только WAV."
            if conditioning_comparison:description=f"Одинаковый тембр {rows[0]['strength']}%, одинаковый seed. Два WAV без подмешивания исходника; отличается только подготовка речи."
            if args.get("comparison")=="clarity":description+=" Подготовка речи включена, исходник не подмешивается."
            ttk.Label(panel,text=description+" Сходство не оценивается автоматически.",wraplength=440).pack(anchor="w",pady=6)
            controls=ttk.Frame(panel);controls.pack(fill="x")
            ttk.Button(controls,text="▶ Исходник",command=lambda:play_file(args["source"])).pack(side="left")
            ttk.Button(controls,text="▶ Эталон",command=lambda:play_file(args["reference"])).pack(side="left",padx=4)
            def dismiss():
                try:dispose_audition(temp,stop_audio,dialog.destroy)
                except Exception as e:
                    status.set("Ошибка закрытия сравнения: "+str(e));return False
                return True
            def apply(row):
                if mix_comparison or methods_comparison:
                    value=round(row["wet_mix"]*100);set_wet(value)
                    mix_method_choice.current(MIX_METHODS.index(row["mix_method"]))
                    selected_mix_method()
                    message=f"Смесь WAV: {value}% (номинально). Метод: {method_labels[mix_method.get()]}. LIVE не изменён."
                elif conditioning_comparison:
                    clarity_mode.set(row["speech_mode"]);set_wet(100);match_volume.set(row["match_volume"])
                    message="Подготовка речи WAV: "+("включена" if row["speech_mode"] else "выключена")+". LIVE не изменён."
                else:
                    value=row["strength"]
                    if args.get("comparison")=="clarity":conditioned_preset(value)
                    else:set_strength(value)
                    message=f"Выбран тембр {value}%. Микрофон выключен."
                if dismiss():status.set(message)
            for row in rows:
                bar=ttk.Frame(panel);bar.pack(fill="x",pady=5)
                percent=round(row["wet_mix"]*100) if mix_comparison else row["strength"]
                label=("Подготовленный" if row["speech_mode"] else "Обычный") if conditioning_comparison else method_labels[row["mix_method"]] if methods_comparison else f"{percent}%"
                ttk.Label(bar,text=f"{label} · {row['seconds']:.1f} с").pack(side="left")
                ttk.Button(bar,text="Применить",command=lambda r=row:apply(r)).pack(side="right")
                ttk.Button(bar,text="▶ Слушать",command=lambda p=row["path"]:play_file(p)).pack(side="right",padx=4)
            bottom=ttk.Frame(panel);bottom.pack(fill="x",pady=6)
            ttk.Button(bottom,text="Стоп звука",command=stop_audio_action).pack(side="left")
            ttk.Button(bottom,text="Закрыть сравнение",command=dismiss).pack(side="right")
            dialog.protocol("WM_DELETE_WINDOW",dismiss);dialog.bind("<Escape>",lambda _:dismiss())
            return dialog
        except Exception:
            dialog.destroy()
            raise

    route=None;discord_input=None
    route_status=tk.StringVar(value="Выход: не настроен")
    def select_live_route(discord=False):
        nonlocal route,discord_input
        if busy:return False
        try:
            devices=current_devices()
            sources=choices(devices,"input")
            if discord:
                sources=discord_sources(devices)
                if not sources:
                    notice(root,"Настройка Discord",discord_diagnostic(devices));return False
            source=choose_device(root,"1 / 2 · Ваш микрофон",sources)
            if source is None:return False
            pairs=discord_pairs(devices,source) if discord else []
            if discord and not pairs:
                notice(root,"Настройка Discord",discord_diagnostic(devices));return False
            candidates=[p[0] for p in pairs] if discord else choices(devices,"output",source)
            destination=choose_device(root,"2 / 2 · Выход (виртуальный кабель)" if discord else "2 / 2 · Выход (CABLE Input или наушники)",candidates)
            if destination is None:return False
            peer=next((p[1] for p in pairs if p[0]==destination),None)
            if not notice(root,"Безопасный выход","Подтвердите: это наушники или виртуальный кабель, не динамики.",confirm=True):return False
            route=(source,destination);discord_input=peer
            route_status.set("Микрофон Discord: "+peer.name if peer else "Выход: "+destination.name)
            if peer:
                notice(root,"Настройка Discord","Настройки → Голос и видео → Устройство ввода: "+peer.name+"\nУстройство вывода: ваши наушники.\nЗатем нажмите «Включить микрофон» в VoxForge.")
            return True
        except Exception as e:status.set(str(e));return False
    def begin_live():
        nonlocal busy,live_progress,route,discord_input,live_strength
        if busy:return
        if not consent.get() or not vals["reference"].get() or not vals["models"].get():
            status.set("Выберите эталон и подтвердите разрешение");return
        if route is None and not select_live_route():return
        try:
            devices=current_devices()
            input_device,output_device=route;peer_device=discord_input
            try:
                confirm_live_route(input_device,output_device,devices,peer_device)
            except RuntimeError:
                route=None;discord_input=None;route_status.set("Выход изменился — настройте заново");raise
            profile=(None,STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID)[profile_choice.current()]
            amount=round(strength.get())/100;live_gain=live_volume.get()/100;level_match=match_volume.get();trim=trim_ref.get();threads=selected_threads();automatic_cpu=cpu_choice.current()==0;reference_mode=selected_reference_mode()
            speech_mode=live_clarity_mode.get()
            low_latency=low_latency_mode.get()
            if amount<=0:raise ValueError("Для нейросетевого LIVE выберите силу выше 0%")
            path=Path(vals["models"].get()).resolve();reference_path=resolve_reference(voices,vals["reference"].get(),reference_mode)
        except Exception as e:status.set(str(e));return
        if not stop_audio_action():return
        busy=True;cancelled.clear()
        for w in widgets:w.configure(state="disabled")
        listen.configure(state="disabled");stop.configure(state="normal")
        live_progress=None
        live_level.set(live_gain);live_scale.configure(state="normal")
        live_strength=LiveStrength(amount);live_strength_value.set(amount*100)
        live_strength_label.set(f"Тембр LIVE: {amount*100:.0f}%")
        live_strength_scale.configure(state="normal")
        status.set(f"LIVE: загрузка модели; быстрый режим проверяет CPU. Выход {live_gain*100:.0f}%.")
        def work():
            try:
                ref=read_wav(reference_path)
                if trim:ref,_=trim_reference_edges(ref)
                chosen_threads=threads
                if automatic_cpu:
                    candidates=sorted({1,min(2,os.cpu_count() or 1),default_threads})
                    # No personal recordings or calibration results written to disk.
                    key=live_calibration_key(path,candidates,ref,reference_mode,speech_mode,amount,level_match)
                    chosen_threads=auto_threads.select(key,lambda:calibrate(
                        lambda n:get_model(path,n,reference_mode,speech_mode),ref,candidates,cancelled.is_set,publish_progress,
                        strength=amount,match_volume=level_match),cancelled.is_set)
                if cancelled.is_set():raise InterruptedError("LIVE cancelled before microphone opened")
                model=get_model(path,chosen_threads,reference_mode,speech_mode)
                devices=current_devices()
                input_id,output_id=confirm_live_route(input_device,output_device,devices,peer_device)
                if cancelled.is_set():raise InterruptedError("LIVE cancelled before microphone opened")
                def recheck_route():
                    confirm_live_route(input_device,output_device,current_devices(),peer_device)
                stats=live_session(model,ref,input_id,output_id,cancelled.is_set,strength=amount,config=profile,gain=live_gain,match_volume=level_match,progress=publish_progress,output_level=live_level,strength_control=live_strength,low_latency=low_latency,pre_open_check=recheck_route)
                stats["cpu_threads"]=chosen_threads
                stats["speech_mode"]=speech_mode
                results.put((True,("live",stats)))
            except Exception as e:results.put((False,str(e)))
        threading.Thread(target=work,daemon=False).start()
    convert_btn=ttk.Button(studio_action,text="Преобразовать голос",command=begin,style="Live.TButton");convert_btn.pack(side="left",fill="x",expand=True);widgets.append(convert_btn)
    live_level=OutputLevel(.25)
    live_volume=tk.DoubleVar(value=25)
    live_volume_label=tk.StringVar(value="Выход: 25% · макс. 50%")
    mix_row=ttk.Frame(quick);mix_row.pack(fill="x",pady=(4,2))
    level_col=ttk.Frame(mix_row);level_col.pack(side="left",fill="x",expand=True,padx=(0,8))
    tone_col=ttk.Frame(mix_row);tone_col.pack(side="left",fill="x",expand=True)
    ttk.Label(level_col,textvariable=live_volume_label).pack(anchor="w")
    def change_live_volume(v):
        gain=float(v)/100
        live_level.set(gain)
        live_volume_label.set(f"Выход: {float(v):.0f}% · макс. 50%")
    live_scale=ttk.Scale(level_col,from_=0,to=50,variable=live_volume,command=change_live_volume);live_scale.pack(fill="x");widgets.append(live_scale)
    live_strength=LiveStrength(.45)
    ttk.Label(tone_col,textvariable=live_strength_label).pack(anchor="w")
    def change_live_strength(v):
        value=max(1,min(100,round(float(v))))
        if not busy:
            set_strength(value);return
        if cancelled.is_set():return
        live_strength.set(value/100)
        # Preserve the last accepted LIVE setting across Stop / Start.
        strength.set(value);strength_label.set(f"Сила изменения тембра: {value}%")
        live_strength_label.set(f"Тембр LIVE: {value}% · плавное изменение")
    live_strength_scale=ttk.Scale(tone_col,from_=1,to=100,variable=live_strength_value,command=change_live_strength)
    live_strength_scale.pack(fill="x");widgets.append(live_strength_scale)
    speed_row=ttk.Frame(quick);speed_row.pack(fill="x",pady=3)
    ttk.Label(speed_row,text="Задержка:").pack(side="left")
    profile_choice=Choice(speed_row,state="readonly",title="Профиль LIVE · обычный буфер",values=["Авто · по скорости ПК","Стабильный · буфер 2,20 с","Быстрый · буфер 1,32 с","Эксперимент · буфер 0,88 с","Тест 600 мс · буфер 0,66 с","Контекст 1,4 с · буфер 0,88 с (тест)"])
    profile_choice.current(0);profile_choice.pack(side="left",fill="x",expand=True,padx=(8,0));widgets.append(profile_choice)
    route_row=ttk.Frame(quick);route_row.pack(fill="x",pady=(0,4),before=live_action)
    ttk.Label(route_row,textvariable=route_status,wraplength=260).pack(side="left",fill="x",expand=True)
    route_btn=ttk.Button(route_row,text="Аудио",command=select_live_route);route_btn.pack(side="right");widgets.append(route_btn)
    discord_btn=ttk.Button(route_row,text="Discord",command=lambda:select_live_route(True));discord_btn.pack(side="right",padx=4);widgets.append(discord_btn)
    live_btn=ttk.Button(live_action,text="● Включить микрофон",style="Live.TButton",command=begin_live);live_btn.pack(fill="x");widgets.append(live_btn)
    ttk.Label(quick,text="Discord: выход VoxForge → CABLE Input; микрофон Discord → CABLE Output. Нужен отдельный установленный аудиокабель.",wraplength=530).pack(anchor="w")
    ttk.Label(quick,text="Нейросетевой LIVE экспериментальный. Не обещает нулевую задержку.",wraplength=530).pack(anchor="w")
    actions=ttk.Frame(recording);actions.pack(fill="x",pady=4)
    advanced_open=False
    def toggle_advanced():
        nonlocal advanced_open
        if busy:return
        advanced_open=not advanced_open
        if advanced_open:advanced.pack(fill="x",pady=(6,0))
        else:advanced.pack_forget()
        settings_btn.configure(text=("− Скрыть настройки" if advanced_open else "+ Модели, CPU и свой эталон"))
    settings_btn=ttk.Button(recording,text="+ Модели, CPU и свой эталон",command=toggle_advanced)
    settings_btn.pack(fill="x",pady=4);widgets.append(settings_btn)
    def request_cancel():
        live_level.set(0);cancelled.set();live_strength_scale.configure(state="disabled");live_scale.configure(state="disabled");status.set("Отмена запрошена; завершается текущий блок записи или вызов ONNX")
    stop=ttk.Button(footer,text="■ Остановить / отменить",command=request_cancel,state="disabled");stop.grid(row=0,column=1,sticky="e",padx=(8,0))
    def play_file(path):
        nonlocal playback_backend
        if not path:return
        try:
            stop_audio()
            playback_backend=play_preview(path)
            status.set("Воспроизведение…")
        except PreviewOwnershipError as e:
            playback_backend=e.backend
            status.set("Не удалось остановить звук. Повторите «Стоп звука»: "+str(e))
        except Exception as e:status.set("Не удалось воспроизвести: "+str(e))
    for title,key in (("Исходник","source"),("Образец","reference")):
        b=ttk.Button(actions,text=title,command=lambda k=key:play_file(vals[k].get()));b.pack(side="left");widgets.append(b)
    listen=ttk.Button(actions,text="Результат",command=lambda:play_file(last_output),state="disabled");listen.pack(side="left")
    def stop_audio_action():
        try:stop_audio()
        except Exception as e:
            status.set("Не удалось остановить звук: "+str(e))
            return False
        return True
    def stop_audio():
        nonlocal playback_backend
        backend=playback_backend
        if backend is not None:
            stop_preview(backend)
            playback_backend=None
    ttk.Button(actions,text="Стоп звука",command=stop_audio_action).pack(side="left")
    status_label=ttk.Label(footer,textvariable=status,wraplength=480);status_label.grid(row=0,column=0,sticky="ew")
    footer.bind("<Configure>",lambda e:status_label.configure(wraplength=max(200,e.width-220)))
    qa_code=1;qa_layout=[];qa_threads=None
    def check_footer():
        # All dimensions use Tk client coordinates, not decorated screen origins.
        # Windows can report a different root origin for a decorated toplevel.
        root.update_idletasks()
        if not stop.winfo_ismapped():raise AssertionError("Stop button not mapped")
        x=stop.winfo_x()+footer.winfo_x();y=stop.winfo_y()+footer.winfo_y()
        w=stop.winfo_width();h=stop.winfo_height()
        record={"client":[root.winfo_width(),root.winfo_height()],"stop":[x,y,w,h],
                "footer":[footer.winfo_x(),footer.winfo_y(),footer.winfo_width(),footer.winfo_height()],
                "scroll":list(canvas.yview()),"screen_delta_y":stop.winfo_rooty()-root.winfo_rooty()}
        qa_layout.append(record)
        if min(x,y)<0 or w<2 or h<2 or x+w>root.winfo_width() or y+h>root.winfo_height():
            raise AssertionError("Stop button outside client viewport: "+str(record))
        if stop.winfo_x()+w>footer.winfo_width() or stop.winfo_y()+h>footer.winfo_height():
            raise AssertionError("Stop clipped by footer: "+str(record))
    def qa_finish(error=None):
        nonlocal qa_code
        if qa is None:return
        report={"status":"FAIL" if error else "PASS","error":str(error) if error else None,
                "gallery_count":len(voices),"window_size":[root.winfo_width(),root.winfo_height()],
                "strength":strength.get(),"wet_mix":round(wet_mix.get())/100,"mix_method":mix_method.get(),"output":str(last_output) if last_output else None,"layout":qa_layout,"cpu_threads":qa_threads}
        Path(qa.report).write_text(json.dumps(report,ensure_ascii=False),encoding="utf-8")
        qa_code=1 if error else 0
        root.destroy()
    def qa_resize(width,height,continuation,attempt=0):
        # A Windows Configure event can update the toplevel before Tk lays
        # out descendants. Let the main loop complete real configure events.
        # Fail after a bounded wait; do not skip the strict containment test.
        if attempt==0:root.geometry(f"{width}x{height}")
        root.update_idletasks()
        if (root.winfo_width(),root.winfo_height())==(width,height) and footer.winfo_width()==width and body.winfo_height()+footer.winfo_height()==height:
            continuation();return
        if attempt>=40:
            qa_finish(f"Layout did not settle: root {root.winfo_width()}x{root.winfo_height()}, footer {footer.winfo_width()}x{footer.winfo_height()}, body {body.winfo_height()}")
            return
        root.after(50,lambda:qa_resize(width,height,continuation,attempt+1))
    def qa_large():
        try:check_footer()
        except Exception as e:qa_finish(e);return
        qa_resize(650,500,qa_start)
    def qa_initial():
        try:check_footer()
        except Exception as e:qa_finish(e);return
        # Stay comfortably inside a standard 1024x768 CI desktop.
        # The prior 850x760 request was clamped by the window manager to 850x749.
        qa_resize(800,620,qa_large)
    def qa_start():
        nonlocal busy,stop_audio,playback_backend
        global play_preview,stop_preview
        try:
            capture=getattr(qa,"capture_default",None)
            if callable(capture):capture(root)
            # Check both scroll ends and long status text, including during work.
            for pos in (0.,1.):
                canvas.yview_moveto(pos);check_footer()
            status.set("Проверка длинного сообщения: "+"Обработка аудио и проверка состояния. "*5)
            check_footer()
            if len(voices)!=len(VOICES):raise AssertionError("Bundled gallery incomplete")
            if root.cget("background")!="#111827" or canvas.cget("background")!="#111827":raise AssertionError("Dark theme not applied")
            canvas.yview_moveto(0.);root.update_idletasks()
            if not live_btn.winfo_ismapped() or live_btn.winfo_rooty()+live_btn.winfo_height()>footer.winfo_rooty():raise AssertionError("LIVE action not visible above footer at minimum size")
            if not route_btn.winfo_ismapped() or route_btn.winfo_rooty()+route_btn.winfo_height()>footer.winfo_rooty():raise AssertionError("Audio routing not visible above footer at minimum size")
            if not consent.get() or vals["reference"].get()!=str(voices[0][2]):raise AssertionError("Default catalog voice not ready")
            if selected_reference_mode()!="whole":raise AssertionError("Default reference mode changed")
            reference_choice.current(2)
            if selected_reference_mode()!="robust":raise AssertionError("Robust reference selection failed")
            if not Path(resolve_reference(voices,vals["reference"].get(),"robust")).name.endswith("-reference-extended.wav") or not resolve_preview(voices[0],"robust").is_file():raise AssertionError("Packaged extended gallery missing")
            reference_choice.current(0)
            if strength.get()!=45:raise AssertionError("Default strength must start at 45%")
            if wet_mix.get()!=100:raise AssertionError("Default wet mix changed")
            if mix_method_choice.current()!=0 or mix_method.get()!="waveform":raise AssertionError("Default WAV mix method changed")
            mix_method_choice.current(1);selected_mix_method()
            if mix_method.get()!="source_phase_spectral":raise AssertionError("Spectral WAV mix selection failed")
            mix_method_choice.current(2);selected_mix_method()
            if mix_method.get()!="speech_detail_hybrid":raise AssertionError("Hybrid WAV mix selection failed")
            mix_method_choice.current(0);selected_mix_method()
            if low_latency_mode.get():raise AssertionError("Reduced startup buffer must be opt-in")
            low_latency_btn.invoke()
            if not low_latency_mode.get():raise AssertionError("Reduced startup buffer not selected")
            low_latency_btn.invoke()
            if low_latency_mode.get():raise AssertionError("Reduced startup buffer not disabled")
            if live_clarity_mode.get():raise AssertionError("LIVE conditioning must be opt-in")
            live_clarity_btn.invoke()
            if not live_clarity_mode.get() or clarity_mode.get():raise AssertionError("LIVE conditioning not independent")
            live_clarity_btn.invoke()
            if live_clarity_mode.get():raise AssertionError("LIVE conditioning not disabled")
            clarity_preset()
            if wet_mix.get()!=100 or strength.get()!=25 or not clarity_mode.get() or not match_volume.get():raise AssertionError("Clarity preset failed")
            mixed_preset()
            if wet_mix.get()!=75 or strength.get()!=45 or not clarity_mode.get():raise AssertionError("Legacy mix preset failed")
            set_wet(100);clarity_mode.set(False)
            # Exercise the actual modal and Apply buttons using fixture paths.
            # Playback itself is not started; no audio device is required.
            def descendants(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from descendants(child)
            for selected in (0,1):
                with tempfile.TemporaryDirectory(prefix="vox-ab-gui-") as folder:
                    class Temp:
                        cleaned=False
                        def cleanup(self):self.cleaned=True
                    temp=Temp()
                    rows=[{"strength":45,"seconds":1.,"wet_mix":1.,
                           "speech_mode":mode,"match_volume":True,
                           "path":Path(folder)/f"{mode}.wav"} for mode in (False,True)]
                    clarity_mode.set(not bool(selected));live_clarity_mode.set(True)
                    match_volume.set(False);set_wet(75);set_strength(45)
                    dialog=show_audition(temp,rows,{"comparison":"conditioning",
                        "source":str(qa.source),"reference":str(qa.reference)})
                    try:
                        root.update_idletasks()
                        apply_buttons=[w for w in descendants(dialog)
                                       if isinstance(w,ttk.Button) and w.cget("text")=="Применить"]
                        if len(apply_buttons)!=2 or root.grab_current()!=dialog:
                            raise AssertionError("A/B comparison modal layout or grab failed")
                        apply_buttons[selected].invoke()
                        if dialog.winfo_exists() or not temp.cleaned:
                            raise AssertionError("A/B apply did not close and clean comparison")
                        if clarity_mode.get()!=bool(selected) or wet_mix.get()!=100 or not match_volume.get():
                            raise AssertionError("A/B WAV settings not applied")
                        if not live_clarity_mode.get() or strength.get()!=45:
                            raise AssertionError("A/B unexpectedly changed LIVE or strength")
                    finally:
                        if dialog.winfo_exists():dialog.destroy()
            clarity_mode.set(False);live_clarity_mode.set(False);match_volume.set(True);set_wet(100)
            change_live_strength("55")
            if strength.get()!=55:raise AssertionError("Idle LIVE strength not applied")
            # Simulate the active-control callback without opening a microphone.
            busy=True
            try:
                cancelled.clear();change_live_strength("72")
                if strength.get()!=72:raise AssertionError("LIVE strength lost after Stop")
            finally:busy=False
            set_strength(45)
            for picker in (category,voice_choice,cpu_choice,profile_choice):
                if not isinstance(picker,Choice):raise AssertionError("Native dropdown remains")
                before=picker.current();picker.open();root.update_idletasks()
                if picker._dialog is None or picker._dialog.cget("background")!="#141e2b":raise AssertionError("Dark popup missing")
                popup=picker._dialog
                popup.geometry("440x360");root.update()
                def buttons(widget):
                    for child in widget.winfo_children():
                        if isinstance(child,ttk.Button):yield child
                        yield from buttons(child)
                for b in buttons(popup):
                    y=b.winfo_rooty()-popup.winfo_rooty()
                    if not b.winfo_ismapped() or y<0 or y+b.winfo_height()>popup.winfo_height():raise AssertionError("Picker action clipped")
                picker._dismiss()
                if picker.current()!=before:raise AssertionError("Cancel changed selection")
                picker.configure(state="disabled");picker.open()
                if picker._dialog is not None:raise AssertionError("Disabled popup opened")
                picker.configure(state="normal")
            if category.filtered("игровые")!=[3]:raise AssertionError("Picker search failed")
            parent_modal=tk.Toplevel(root);parent_modal.transient(root);parent_modal.grab_set()
            try:
                sheet=Sheet(parent_modal,"Проверка","Длинное сообщение\n"*80)
                sheet.actions("Подтвердить",sheet.accept)
                def close_test_sheet():
                    sheet.close()
                root.after(100,close_test_sheet)
                if sheet.show() is not None or root.grab_current()!=parent_modal:
                    raise AssertionError("Modal cancel / nested grab")
                sheet=Sheet(parent_modal,"Проверка","Подтверждение")
                sheet.actions("Подтвердить",sheet.accept)
                root.after(100,lambda:sheet.accept(True))
                if sheet.show() is not True or root.grab_current()!=parent_modal:
                    raise AssertionError("Modal accept / nested grab")
            finally:
                parent_modal.grab_release();parent_modal.destroy()
            category.current(3);filter_voices()
            if not visible_voices or vals["reference"].get()!=str(voices[0][2]):raise AssertionError("Filtering changed active reference")
            voice_choice.current(0);use_btn.invoke()
            if vals["reference"].get()!=str(visible_voices[0][2]):raise AssertionError("Filtered catalog selected wrong reference")
            category.current(0);filter_voices()
            voice_choice.current(3);use_btn.invoke()
            if vals["reference"].get()!=str(voices[3][2]) or not consent.get():raise AssertionError("Gallery selection not ready for LIVE")
            vals["reference"].set("custom-voice.wav")
            if consent.get():raise AssertionError("Custom reference must require consent again")
            studio_tab.invoke();root.update_idletasks()
            if not studio.winfo_ismapped() or quick.winfo_ismapped() or advanced.winfo_ismapped():raise AssertionError("Studio navigation failed")
            if convert_btn.winfo_rooty()+convert_btn.winfo_height()>footer.winfo_rooty():raise AssertionError("Studio action not visible above footer")
            settings_btn.invoke();root.update_idletasks()
            if not advanced.winfo_ismapped():raise AssertionError("Advanced settings not opened")
            settings_btn.invoke();root.update_idletasks()
            if advanced.winfo_ismapped():raise AssertionError("Advanced settings not collapsed")
            live_tab.invoke();root.update_idletasks()
            if not quick.winfo_ismapped() or studio.winfo_ismapped():raise AssertionError("LIVE navigation failed")
            studio_tab.invoke();root.update_idletasks()
            for button,value in zip(strength_buttons,(25,65,100)):
                set_wet(50);clarity_mode.set(False);match_volume.set(False)
                button.invoke()
                if strength.get()!=value or wet_mix.get()!=100 or not clarity_mode.get() or not match_volume.get():
                    raise AssertionError("Conditioned WAV preset failed")
            strength_buttons[0].invoke()
            for k in ("models","source","reference","output"):vals[k].set(str(getattr(qa,k)))
            if Path(qa.output).exists():raise AssertionError("QA needs a fresh output")
            settings_btn.invoke();root.update_idletasks()
            cpu_choice.current(1)
            if selected_threads()!=1:raise AssertionError("CPU choice did not change")
            mix_method_choice.current(2);selected_mix_method();set_wet(75)
            clarity_mode.set(True)
            consent.set(True)
            # Simulate partial playback startup followed by a failed stop.
            # Retain backend ownership and refuse a second playback or LIVE.
            original_play,original_stop_preview=play_preview,stop_preview
            backend_events=[]
            def broken_play(path):
                backend_events.append("play")
                raise PreviewOwnershipError("sounddevice","QA partial start")
            def broken_stop(backend):
                backend_events.append(backend)
                raise RuntimeError("QA retained owner")
            play_preview,stop_preview=broken_play,broken_stop
            try:
                play_file(qa.source)
                if playback_backend!="sounddevice":raise AssertionError("Partial preview lost owner")
                play_file(qa.source)
                if backend_events!=["play","sounddevice"]:raise AssertionError("Overlapping playback attempted")
                if stop_audio_action() or playback_backend!="sounddevice":raise AssertionError("Failed stop released owner")
                stop_preview=lambda backend:backend_events.append("recovered:"+backend)
                if not stop_audio_action() or playback_backend is not None:
                    raise AssertionError("Preview ownership not cleared after recovery")
            finally:
                play_preview,stop_preview=original_play,original_stop_preview
                playback_backend=None
            # Inject a failure at the preview stop boundary, without opening
            # any physical audio device. The real GUI must remain retryable.
            original_stop=stop_audio
            def unavailable_stop():
                raise RuntimeError("QA preview backend stop failed")
            stop_audio=unavailable_stop
            try:
                convert_btn.invoke()
                if busy or convert_btn.instate(("disabled",)) or not stop.instate(("disabled",)):
                    raise AssertionError("Preview stop failure stranded Studio")
                if "QA preview backend stop failed" not in status.get():
                    raise AssertionError("Preview stop failure was not displayed")
                if Path(qa.output).exists() or not results.empty():
                    raise AssertionError("Conversion started after failed preview stop")
                check_reference()
                if busy or convert_btn.instate(("disabled",)):
                    raise AssertionError("Preview stop failure stranded reference inspection")
            finally:
                stop_audio=original_stop
            convert_btn.invoke()
            if not busy or str(stop.cget("state"))!="normal":raise AssertionError("Conversion did not start")
            check_footer()
        except Exception as e:qa_finish(e)
    def poll():
        nonlocal busy,last_output,live_progress,qa_threads,comparison_step
        try:ok,data=results.get_nowait()
        except queue.Empty:
            if busy and comparison_step and not cancelled.is_set():status.set(f"Сравнение голосов: вариант {comparison_step}/{comparison_total}")
            if busy and live_progress and not cancelled.is_set():
                p=live_progress
                if p['phase'] in ('model_verify','model_download'):
                    action="Проверка SHA-256" if p['phase']=='model_verify' else "Загрузка модели"
                    status.set(f"{action}: {p['file']} • {p['done']/1048576:.1f}/{p['total']/1048576:.1f} МБ ({100*p['done']/max(1,p['total']):.0f}%)")
                elif p['phase']=='model_metadata':status.set("Локальный комплект неполный: запрос метаданных…")
                elif p['phase']=='model_ready':status.set("Модели проверены"+(" локально" if p['offline'] else ""))
                elif p['phase']=='model_sessions':status.set("Создание сессий ONNX на CPU…")
                elif p['phase']=='calibration':status.set(f"Калибровка CPU: {p['threads']} потока, микрофон выключен")
                elif p['phase']=='render':status.set(f"Преобразование записи: блок {p['done']}/{p['total']}")
                elif p['phase']=='preflight':status.set('LIVE: подготовка модели / проверка процессора')
                elif not p.get('hops'):status.set(f"LIVE: профиль {p.get('profile_ms','?')} мс, накопление первых аудиоблоков")
                else:
                    phase='LIVE активен' if p['phase']=='playing' else 'LIVE: буферизация'
                    delay=p.get('software_delay_ms')
                    delay_label=f" • буфер аудио ПО ≈ {delay} мс" if delay is not None else ""
                    stages=p.get("stages_ms",{})
                    stage_label=(f" • STFT/ENC/DEC {stages['stft_ms']:.0f}/{stages['encoder_ms']:.0f}/{stages['decoder_ms']:.0f} • модель/прочее {stages['model_ms']:.0f}/{stages['transport_ms']:.0f} мс"
                                 if all(k in stages for k in ("stft_ms","encoder_ms","decoder_ms","model_ms","transport_ms")) else "")
                    p95_label=f" • p95 {p['p95_compute_ms']:.0f} мс" if "p95_compute_ms" in p else ""
                    miss_label=f" • превышения 80%/дедлайн {p.get('misses_margin',0)}/{p.get('misses_hop',0)}"
                    status.set(f"{phase} • обработка {p['compute_ms']:.0f}/{p['budget_ms']} мс{p95_label}{stage_label}{miss_label} • очередь {p['queued_input_ms']} мс{delay_label}")
        else:
            busy=False;live_progress=None;comparison_step=0
            for w in widgets:w.configure(state="normal")
            voice_choice.configure(state="readonly");category.configure(state="readonly");cpu_choice.configure(state="readonly");profile_choice.configure(state="readonly");reference_choice.configure(state="readonly")
            stop.configure(state="disabled");set_strength(round(strength.get()));live_strength_scale.configure(state="normal")
            if ok and data is None:status.set("Модели проверены. Выберите исходник и образец.")
            elif ok and len(data)==4 and data[0]=="audition":
                _,temp,rows,args=data
                if cancelled.is_set():
                    try:temp.cleanup()
                    except OSError as e:status.set("Не удалось удалить временные записи: "+str(e))
                    else:status.set("Сравнение отменено")
                else:
                    try:
                        show_audition(temp,rows,args)
                        status.set(f"Готово вариантов для прослушивания: {len(rows)}.")
                    except Exception as e:
                        try:temp.cleanup()
                        except OSError as cleanup:status.set(f"Ошибка сравнения: {e}; очистка: {cleanup}")
                        else:status.set("Ошибка сравнения: "+str(e))
            elif ok and len(data)==2 and data[0]=="calibration":
                _,m=data
                cpu_choice.set(str(m["threads"]))
                timings="; ".join(f"{p['threads']} пот.: {p['max_ms']:.0f} мс" for p in m["profiles"])
                status.set(f"Выбрано CPU {m['threads']} пот. • {timings}. Замер вычислений, не задержка LIVE.")
            elif ok and len(data)==2 and data[0]=="quality":
                _,m=data
                hints={"very_quiet":"слишком тихо","clipping":"перегрузка","dc_offset":"смещение сигнала","short_active":"мало активного звука","mostly_quiet":"много тишины","stereo_cancellation":"каналы взаимно гасятся"}
                advice=", ".join(hints[k] for k in m["warnings"]) or "грубых дефектов сигнала не обнаружено"
                status.set(f"Эталон: {m['seconds']:.1f} с • активный звук {m['active_seconds']:.1f} с • RMS {m['rms_dbfs']:.1f} дБFS • {advice}. Это не оценка естественности или речи.")
            elif ok and len(data)==2 and data[0]=="live":
                _,stats=data
                stages=stats.get("last_stage_ms",{})
                stage_label=(f" • STFT/ENC/DEC {stages['stft_ms']:.0f}/{stages['encoder_ms']:.0f}/{stages['decoder_ms']:.0f} • модель/прочее {stages['model_ms']:.0f}/{stages['transport_ms']:.0f} мс"
                             if all(k in stages for k in ("stft_ms","encoder_ms","decoder_ms","model_ms","transport_ms")) else "")
                p95=stats.get("p95_compute_ms")
                p95_label=f" • p95 {p95:.0f} мс" if p95 is not None else ""
                status.set(f"LIVE остановлен: {stats['hops']} блоков, max {stats['max_compute_seconds']:.2f} с{p95_label} • превышения 80%/дедлайн {stats.get('misses_margin',0)}/{stats.get('misses_hop',0)}{stage_label}")
            elif ok and len(data)==3 and data[0]=="record":
                _,kind,path=data;vals[kind].set(path);status.set("Запись сохранена: "+Path(path).name)
            elif ok:
                stats,path=data;last_output=Path(path).resolve()
                msg=f"Готово: {stats['seconds']:.2f} с аудио; вычисления {stats['inference_seconds']:.2f} с; CPU {stats['cpu_threads']} пот."
                if stats.get("long_render"):msg+=f"; длинная запись, {stats['blocks']} блоков"
                if "reference_diagnostics" in stats:
                    d=stats["reference_diagnostics"];msg+=f"; эталон {d['inliers']}/{d['windows']} фрагм."
                if "reference_trim" in stats:msg+=f"; убрано тишины {stats['reference_trim']['removed_seconds']:.2f} с"
                status.set(msg)
            else:status.set("Ошибка: "+str(data))
            listen.configure(state="normal" if last_output is not None else "disabled")
            if qa is not None:
                try:
                    if not ok:raise AssertionError(str(data))
                    if last_output is None or not last_output.is_file():raise AssertionError("No converted WAV")
                    if read_wav(last_output).shape!=read_wav(qa.source).shape:raise AssertionError("Output duration mismatch")
                    if str(listen.cget("state"))!="normal" or str(stop.cget("state"))!="disabled":raise AssertionError("Post-render controls wrong")
                    if stats.get("speech_mode") is not True:raise AssertionError("Studio speech conditioning was not applied")
                    if stats.get("mix_method")!="speech_detail_hybrid" or abs(float(stats.get("wet_mix",1.))-.75)>1e-6:raise AssertionError("Hybrid WAV mix did not reach the packaged renderer")
                    qa_threads=stats["cpu_threads"]
                    if qa_threads!=1 or cpu_choice.current()!=1 or cpu_choice.instate(("disabled",)):raise AssertionError("CPU setting not applied")
                    check_footer();qa_finish()
                except Exception as e:qa_finish(e)
                return
        root.after(100,poll)
    def open_live():
        if busy:status.set("Сначала остановите текущую операцию.");return
        if not getattr(sys,"frozen",False):
            status.set("Переключение доступно в полном Windows-комплекте.");return
        try:
            target=sibling_executable(sys.executable,"LIVE")
            if not stop_audio_action():return
            subprocess.Popen([str(target)],cwd=str(target.parent),shell=False)
        except (OSError,ValueError) as e:status.set(str(e));return
        root.destroy()
    def close():
        if busy:
            live_level.set(0);cancelled.set();status.set("Остановка запрошена; после завершения операции закройте окно");return
        if stop_audio_action():root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    if qa is not None:
        root.after(100,lambda:qa_resize(650,500,qa_initial))
        root.after(100000,lambda:qa_finish("GUI test timed out"))
    poll();root.mainloop()
    return qa_code if qa is not None else 0
if __name__=="__main__":
    if "--self-test" in sys.argv or "--gui-test" in sys.argv:
        # Run real model inside the packaged application without opening audio devices.
        import argparse
        parser=argparse.ArgumentParser()
        group=parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--self-test",action="store_true")
        group.add_argument("--gui-test",action="store_true")
        parser.add_argument("--models",required=True)
        parser.add_argument("--source",required=True)
        parser.add_argument("--reference",required=True)
        parser.add_argument("--output",required=True)
        parser.add_argument("--report",required=True)
        parser.add_argument("--strength",type=float,default=1.0)
        args=parser.parse_args()
        if args.gui_test:raise SystemExit(main(args))
        try:
            stats=run(args.source,args.reference,args.output,args.models,strength=args.strength)
            Path(args.report).write_text(json.dumps({"status":"PASS",**stats}),encoding="utf-8")
        except Exception as e:
            Path(args.report).write_text(json.dumps({"status":"FAIL","error":str(e)}),encoding="utf-8")
            raise SystemExit(1)
    else:main()
