"""VoxForge desktop lab: explicit local microphone-to-output routing."""
import argparse
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, filedialog
import sounddevice as sd
from native import Engine, FRAME, RATE, default_library
from voice_quality import find_retune
from live import Live, export_clip, start_render_task, monitor_format, quick_audition, LiveShutdownError
from ui import Choice, Sheet, install_theme, device_parts, notice, edit_preset, preset_values
from virtual_mic_route import lab_name, virtual_audio_name
from native_lab_gate import require_verified_lab_route
from features import load_clip, load_presets, save_presets, validate_preset, preset_path, device_catalog, discord_output, discord_diagnostic, confirm_cable_route, live_voice_choice, route_key, resolve_route, route_path, load_route, save_route, monitor_choices, voice_matches, favorites_path, load_favorites, save_favorites, effective_preset, effective_blend, mixer_candidates, compatible_blend, dsp_mode_label, tested_profile_hint, pitch_quality_hint, route_gain_limit, character_variant_pair, check_active_route

PRESETS=(
    ("Оригинал",0,0,0,0,0),("Очистка",1,0,0,1,0),
    ("Глубокий бас",4,-5,-3,0,0),("Светлый голос",4,4,2,0,0),
    ("Мультяшный",4,9,5,0,0),("Робот",4,-2,-1,0,13),
    ("Рация",4,0,0,0,2),("Призрак",4,-3,-4,0,6),
    ("Гелий",4,10,5.5,0,0),("Великан",4,-9,-5,0,0),
    ("Демон",4,-8,-4,0,6),("Инопланетянин",4,7,3,0,13),
    ("Гоблин",4,5,-3,0,0),("Командир по рации",4,-4,-2,0,2),
    ("Киборг",4,-5,2,0,11),("Мрачный рассказчик",4,-3,-2,0,0),
    ("Пещерный хитрец",4,3,-4,0,5),("Древний мудрец",4,-2,-1,0,7),
    ("Космический шлем",4,-3,1,0,10),("Чародей",4,1,-2,0,13),
    ("Низкий мужской",4,-4,-1,0,0),("Высокий женский",4,5,3,0,0),
    ("Детский",4,7,4,0,0),("Телефон",4,1,0,0,2),
    ("Аниме · юный герой",4,6,2,0,0),("Фэнтези · орк",4,-7,-5,0,5),
    ("Космоопера · лорд",4,-6,-2,0,11),("Сатирический оратор",4,-1,-2,0,7),
    ("Дарт Вейдер · стиль",4,-7,-3,0,10),
    ("Йода · стиль",4,2,-3.5,0,12),
    ("Бэтмен · стиль",4,-5,-4,0,12),
    ("Голлум · стиль",4,3,-3,0,5),
    ("Оптимус Прайм · стиль",4,-4,-3,0,11),
    ("Шрек · стиль",4,-2.5,-3.5,0,0),
    ("Губка Боб · стиль",4,8,2.5,0,0),
    ("Миньон · стиль",4,9,4,0,0),
    ("Микки Маус · стиль",4,8,5,0,0),
    ("Наруто · стиль",4,5,1,0,7),
    ("Гоку · стиль",4,2,1,0,7),
    ("Годзё · стиль",4,1,-1,0,7),
    ("Кратос · стиль",4,-8,-5,0,7),
    ("Геральт · стиль",4,-4,-4,0,12),
    ("Палач Рока · стиль",4,-6,-4,0,2),
    ("GLaDOS · стиль",4,4,2,0,11),
    ("Санс · стиль",4,-4,0,0,14),
    ("Трибун · стиль",4,-2,0,0,2),
    ("Дебатёр · стиль",4,1,-2,0,7),
    ("Эхо",4,0,0,0,8),("Малая комната",4,0,0,0,9),
    ("Мягкий бас · F0",8,-3.75,-2.25,0,0),
    # Opt-in alternate DSP voicings. Keep the original presets and their indices.
    ("Йода · проба",4,1,-4,0,12),
    ("Бэтмен · проба",4,-4,-3,0,12),
    ("Губка Боб · проба",4,8,6,0,7),
    ("Миньон · проба",4,12,5,0,4),
    ("GLaDOS · проба",4,3,1,0,11),
    ("Гелий · проба",4,10,2.5,0,0),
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


def mic_controller_executable(executable):
    from pathlib import Path
    root=Path(executable).resolve().parent.parent
    folder=root/"VoxForge-Voice-Mic"
    candidate=folder/"VoxForge-Mic-Control.exe"
    if not candidate.is_file() or candidate.is_symlink() or folder.is_symlink():
        raise FileNotFoundError("Не найден Voice Mic. Распакуйте полный комплект VoxForge в одну папку.")
    if candidate.resolve().parent!=folder.resolve():raise ValueError("Invalid microphone controller path")
    return candidate


class App:
    def __init__(self,root,lib,qa=False):
        self.root=root;self.lib=lib;self.live=None
        self.wav_job=None;self.close_after_wav=False;self.audition_cancel=None
        self.clip_job=None;self.clip_cancel=None;self.closing_clip=False
        root.title("VoxForge • LIVE")
        root.configure(background="#10151e")
        style=ttk.Style(root);style.theme_use("clam")
        style.configure(".",background="#10151e",foreground="#e5edf8",font=("Segoe UI",10))
        style.configure("TLabel",background="#10151e",foreground="#e5edf8")
        style.configure("TButton",background="#26354a",foreground="#e5edf8",padding=5)
        style.map("TButton",background=[("active","#344c68"),("disabled","#202b3b")],foreground=[("disabled","#8090a4")])
        style.configure("Live.TButton",background="#147c70",foreground="#ffffff",font=("Segoe UI",11,"bold"))
        style.map("Live.TButton",background=[("active","#179588"),("disabled","#26354a")])
        style.configure("TCombobox",fieldbackground="#202b3b",background="#26354a",foreground="#e5edf8",arrowcolor="#e5edf8")
        style.map("TCombobox",fieldbackground=[("readonly","#202b3b")],foreground=[("readonly","#e5edf8")],selectbackground=[("readonly","#202b3b")],selectforeground=[("readonly","#e5edf8")])
        style.configure("TCheckbutton",background="#10151e",foreground="#e5edf8")
        style.map("TCheckbutton",background=[("active","#202b3b")])
        style.configure("TLabelframe",background="#10151e",bordercolor="#34445a")
        style.configure("TLabelframe.Label",background="#10151e",foreground="#9fb4cb")
        style.configure("TScale",background="#10151e",troughcolor="#26354a")
        root.option_add("*TCombobox*Listbox.background","#202b3b")
        root.option_add("*TCombobox*Listbox.foreground","#e5edf8")
        install_theme(root)
        root.geometry("940x650");root.minsize(820,610)
        self.device_rows=[];self.active_voice=None;self.qa=qa;self.dsp_profile="fast"
        self.custom=[];self.clip=None;self.blend=None;self.preview_route=None;self.live_gain_limit=100;self.mic_controller_process=None;self.visible_indices=[];self.monitor_id=None
        try:self.custom=[] if qa else load_presets(preset_path())
        except Exception as e:notice(root,"Пресеты","Не удалось прочитать свои пресеты: "+str(e))
        self.presets=list(PRESETS)+self.custom
        self.favorites=set()
        try:
            if not qa:self.favorites=load_favorites(favorites_path())
        except Exception as e:notice(root,"Избранное","Не удалось прочитать избранное: "+str(e))
        self.tune_index=None;self.tune_pitch=tk.DoubleVar(value=0);self.tune_formant=tk.DoubleVar(value=0)
        self.tune_label=tk.StringVar(value="Высота 0 · Тембр 0");self.tune_guard=False
        root.protocol("WM_DELETE_WINDOW",self.quit)
        style.configure("Panel.TFrame",background="#1b2330")
        style.configure("Panel.TLabel",background="#1b2330",foreground="#e5edf8")
        style.configure("Muted.TLabel",background="#1b2330",foreground="#9fb4cb")
        style.configure("Title.TLabel",background="#1b2330",foreground="#e5edf8",font=("Segoe UI",15,"bold"))
        style.configure("Meter.Horizontal.TProgressbar",background="#4de0ca",troughcolor="#334155",bordercolor="#334155")
        frame=ttk.Frame(root,padding=(18,14));frame.pack(fill="both",expand=True)
        header=ttk.Frame(frame);header.pack(fill="x",pady=(0,12))
        ttk.Label(header,text="VoxForge",font=("Segoe UI",24,"bold")).pack(side="left")
        self.neural_btn=ttk.Button(header,text="ИИ-студия →",command=self.open_neural);self.neural_btn.pack(side="right")
        self.wav_test_btn=ttk.Button(header,text="Тест голоса",command=self.voice_test);self.wav_test_btn.pack(side="right",padx=5)
        self.profile_labels={"Быстрый · 50 мс":"fast","F0 · 50 мс":"tracked","Студия · 140 мс":"studio","Баланс · 90 мс":"balanced","Ultra · 20 мс":"ultra"}
        self.profile_choice=Choice(header,values=list(self.profile_labels),title="Профиль DSP · задержка алгоритма",width=20)
        self.profile_choice.current(0);self.profile_choice.pack(side="right",padx=5)
        self.profile_choice.bind("<<ComboboxSelected>>",lambda _:self.change_profile())
        ttk.Label(header,text="ОФЛАЙН",foreground="#9fb4cb").pack(side="right",padx=5)
        body=ttk.Frame(frame);body.pack(fill="both",expand=True)
        body.columnconfigure(0,weight=0,minsize=230);body.columnconfigure(1,weight=1);body.rowconfigure(0,weight=1)
        left=ttk.Frame(body,style="Panel.TFrame",padding=14);left.grid(row=0,column=0,sticky="nsew",padx=(0,12))
        ttk.Label(left,text="Голоса",style="Title.TLabel").pack(anchor="w")
        self.category=Choice(left,state="readonly",title="Категория голосов",values=("Все","Избранное","Classic","Characters","Кино","Мультфильмы","Аниме","Игры","Пародии","Пробные","Мои"),width=20)
        self.category.set("Все");self.category.pack(fill="x",pady=(2,5));self.category.bind("<<ComboboxSelected>>",lambda _:self.change_category())
        self.search=tk.StringVar()
        self.search_entry=ttk.Entry(left,textvariable=self.search,width=22)
        self.search_entry.pack(fill="x",pady=(0,4))
        search_row=ttk.Frame(left,style="Panel.TFrame");search_row.pack(fill="x")
        self.result_count=tk.StringVar(value="Все голоса")
        ttk.Label(search_row,textvariable=self.result_count,style="Muted.TLabel").pack(side="left")
        self.clear_search_btn=ttk.Button(search_row,text="Сброс",command=lambda:self.search.set(""));self.clear_search_btn.pack(side="right")
        self.search.trace_add("write",lambda *_:self.change_category())
        list_row=ttk.Frame(left,style="Panel.TFrame");list_row.pack(fill="both",expand=True)
        self.preset=tk.Listbox(list_row,background="#202e43",foreground="#e5edf8",selectbackground="#147c70",
            selectforeground="#ffffff",highlightthickness=0,borderwidth=0,activestyle="none",exportselection=False,font=("Segoe UI",11),height=8,width=22)
        scroll=ttk.Scrollbar(list_row,orient="vertical",command=self.preset.yview)
        self.preset.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");self.preset.pack(side="left",fill="both",expand=True)
        self.voice_name=tk.StringVar()
        self.preset.bind("<<ListboxSelect>>",lambda _:self.change_voice())
        ttk.Label(left,textvariable=self.voice_name,style="Muted.TLabel",wraplength=205).pack(anchor="w",pady=(9,5))
        actions=ttk.Frame(left,style="Panel.TFrame");actions.pack(fill="x",pady=2)
        self.favorite_btn=ttk.Button(actions,text="☆",width=3,command=self.toggle_favorite);self.favorite_btn.pack(side="left")
        self.add_preset=ttk.Button(actions,text="+ Свой",command=self.create_preset);self.add_preset.pack(side="left",expand=True,fill="x",padx=3)
        self.remove_preset=ttk.Button(actions,text="Удалить",command=self.delete_preset);self.remove_preset.pack(side="right")
        self.mix_btn=ttk.Button(left,text="Микшер · выкл.",command=self.configure_mix);self.mix_btn.pack(fill="x",pady=2)
        self.update_catalog(0)
        right=ttk.Frame(body,style="Panel.TFrame",padding=14);right.grid(row=0,column=1,sticky="nsew")
        ttk.Label(right,text="Микрофон и выход",style="Title.TLabel").pack(anchor="w")
        self.inputs={};self.outputs={}
        ttk.Label(right,text="01  Вход · ваш настоящий микрофон",style="Panel.TLabel").pack(anchor="w",pady=(7,3))
        self.input=Choice(right,state="readonly",title="Микрофон · вход");self.input.pack(fill="x")
        ttk.Label(right,text="02  Выход · наушники или виртуальный кабель",style="Panel.TLabel").pack(anchor="w",pady=(7,3))
        self.output=Choice(right,state="readonly",title="Аудиовыход");self.output.pack(fill="x")
        route=ttk.Frame(right,style="Panel.TFrame");route.pack(fill="x",pady=5)
        self.refresh_btn=ttk.Button(route,text="Обновить",command=self.refresh);self.refresh_btn.pack(side="left")
        self.discord_btn=ttk.Button(route,text="Discord",command=self.setup_discord);self.discord_btn.pack(side="right")
        self.preview_btn=ttk.Button(route,text="Слышать себя",command=self.preview_self);self.preview_btn.pack(side="left",padx=5)
        self.monitor_btn=ttk.Button(route,text="Монитор: выкл.",command=self.configure_monitor);self.monitor_btn.pack(side="left")
        ttk.Label(right,text="Для прослушивания используйте наушники, чтобы избежать свиста.",style="Muted.TLabel").pack(anchor="w")
        self.output.bind("<<ComboboxSelected>>",lambda _:self.reset_monitor())
        self.input.bind("<<ComboboxSelected>>",lambda _:self.reset_monitor())
        self.mic_state=tk.StringVar(value="Микрофон выключен")
        ttk.Label(right,textvariable=self.mic_state,style="Panel.TLabel",font=("Segoe UI",11,"bold")).pack(anchor="w",pady=(8,3))
        self.meter=ttk.Progressbar(right,maximum=100,style="Meter.Horizontal.TProgressbar");self.meter.pack(fill="x")
        self.gain=tk.DoubleVar(value=25);self.gain_label=tk.StringVar(value="Общая громкость · 25%")
        ttk.Label(right,textvariable=self.gain_label,style="Panel.TLabel").pack(anchor="w",pady=(6,0))
        ttk.Scale(right,from_=0,to=100,variable=self.gain,command=self.set_gain).pack(fill="x")
        bar=ttk.Frame(right,style="Panel.TFrame");bar.pack(fill="x",pady=(8,4))
        self.start_btn=ttk.Button(bar,text="Включить микрофон",style="Live.TButton",command=self.start);self.start_btn.pack(side="left",expand=True,fill="x",padx=(0,5))
        self.stop_btn=ttk.Button(bar,text="Остановить",command=self.stop,state="disabled");self.stop_btn.pack(side="left",expand=True,fill="x")
        self.mute_btn=ttk.Button(bar,text="Без звука",command=self.toggle_mute,state="disabled");self.mute_btn.pack(side="left",padx=(5,0))
        tuning=ttk.Frame(right,style="Panel.TFrame");tuning.pack(fill="x",pady=(6,4))
        tune_head=ttk.Frame(tuning,style="Panel.TFrame");tune_head.pack(fill="x")
        ttk.Label(tune_head,textvariable=self.tune_label,style="Panel.TLabel",font=("Segoe UI",10,"bold")).pack(side="left")
        self.tune_reset=ttk.Button(tune_head,text="Сбросить тембр",command=self.reset_tuning);self.tune_reset.pack(side="right")
        tune_sliders=ttk.Frame(tuning,style="Panel.TFrame");tune_sliders.pack(fill="x")
        for label,var,lo,hi in (("Высота",self.tune_pitch,-12,12),("Тембр",self.tune_formant,-6,6)):
            cell=ttk.Frame(tune_sliders,style="Panel.TFrame");cell.pack(side="left",fill="x",expand=True,padx=(0,8))
            ttk.Label(cell,text=label,style="Muted.TLabel").pack(anchor="w")
            scale=ttk.Scale(cell,from_=lo,to=hi,variable=var,command=self.apply_tuning)
            scale.pack(fill="x")
            if label=="Высота":self.pitch_scale=scale
            else:self.formant_scale=scale
        self.sync_tuning(self.selected_index(),force=True)
        self.status=tk.StringVar(value="Выберите вход и выход. Микрофон не открыт.")
        self.status_label=ttk.Label(right,textvariable=self.status,style="Muted.TLabel",wraplength=430);self.status_label.pack(anchor="w",fill="x")
        right.bind("<Configure>",lambda e:self.status_label.configure(wraplength=max(240,e.width-28)))
        board=ttk.Frame(frame,style="Panel.TFrame",padding=(12,8));board.pack(fill="x",pady=(10,0))
        ttk.Label(board,text="Soundboard",style="Panel.TLabel",font=("Segoe UI",11,"bold")).pack(side="left",padx=(0,10))
        self.clip_label=tk.StringVar(value="WAV · до 10 с")
        ttk.Label(board,textvariable=self.clip_label,style="Muted.TLabel",width=20).pack(side="left",fill="x",expand=True)
        self.clip_open_btn=ttk.Button(board,text="Открыть",command=self.open_clip);self.clip_open_btn.pack(side="left",padx=3)
        ttk.Button(board,text="Играть",command=self.play_clip).pack(side="left",padx=3)
        ttk.Button(board,text="Стоп",command=self.stop_clip).pack(side="left",padx=3)
        self.clip_gain=tk.DoubleVar(value=25)
        ttk.Scale(board,from_=0,to=50,variable=self.clip_gain,length=85).pack(side="left",padx=(8,0))
        ttk.Label(frame,text="DSP · 48 кГц · без облака    |    Для Discord требуется виртуальный аудиокабель.",foreground="#9fb4cb").pack(anchor="w",pady=(8,0))
        for slot in range(1,13):root.bind(f"<F{slot}>",lambda event,n=slot:self.quick_voice(n,event))
        if not qa:self.refresh();root.after(250,self.poll)
    def change_profile(self):
        if self.live is not None or self.wav_job is not None:
            self.profile_choice.set(next(k for k,v in self.profile_labels.items() if v==self.dsp_profile));return
        selected=self.profile_labels.get(self.profile_choice.get())
        if selected is None:return
        self.dsp_profile=selected;self.show_voice()
        if self.reconcile_mix():
            self.status.set("Профиль изменён. Второй голос отключён: несовместимый DSP.");return
        self.status.set({"fast":"Быстрый DSP: 50 мс для Classic без шумоподавления.",
                         "tracked":"F0: экспериментальное отслеживание основной частоты.",
                         "studio":"Студия: длинное окно анализа, 140 мс; предпочтительно для WAV, качество проверяется.",
                         "balanced":"Баланс: 90 мс для Classic без очистки; точность низкого тона проверена на синтетической речи.",
                         "ultra":"Ultra (эксперимент): 20 мс DSP, 30 мс с очисткой. Низкие голоса могут звучать хуже; задержка устройств отдельно."}[selected])

    def voice_test(self):
        if self.live is not None or self.wav_job is not None:return
        if not self.preset.curselection():
            self.status.set("Выберите голос.");return
        sheet=Sheet(self.root,"Тест голоса","Без Discord и виртуального кабеля. Выберите способ проверки.")
        actions=[("▶ Встроенная фраза","sample"),("● Записать 3 секунды и прослушать","record"),("Сравнить Быстрый / Баланс","compare"),("Сравнить Ultra / Быстрый","compare_ultra")]
        if find_retune(self.presets[self.selected_index()],PRESETS):
            actions.append(("Свой голос: до / после улучшения","record_retune"))
        if character_variant_pair(self.presets[self.selected_index()],PRESETS):
            actions.extend([("Сравнить исходный / пробный","compare_variant"),("Свой голос: исходный / пробный","record_variant")])
        actions.append(("Сохранить свой WAV","export"))
        for label,value in actions:
            ttk.Button(sheet.body,text=label,command=lambda v=value:sheet.accept(v)).pack(fill="x",pady=4)
        sheet.actions("Закрыть",sheet.close,None)
        mode=sheet.show()
        if mode=="export":self.wav_test()
        elif mode:self.begin_audition(mode)

    def begin_audition(self,mode):
        import threading
        import re
        from pathlib import Path
        if self.live is not None or self.wav_job is not None:return
        try:
            if mode not in ("sample","record","compare","compare_ultra","compare_variant","record_variant","record_retune"):raise ValueError("Неизвестный тест")
            index=self.selected_index();p=self.presets[index]
            pitch,formant,mix,effect,gain=self.voice_settings(index)
            if self.reconcile_mix():raise ValueError("Несовместимый второй голос отключён. Повторите тест.")
            preset=effective_preset((p[0],p[1],pitch,formant,mix,effect),self.dsp_profile)
            blend=effective_blend(self.blend,self.dsp_profile)
            source=None;comparison=None;comparison_kind="profile";record=mode in ("record","record_variant","record_retune")
            if mode in ("compare","compare_ultra"):
                if p[1] not in (4,5) or self.blend is not None:
                    raise ValueError("A/B доступен для обычных изменённых голосов без микшера.")
                base_preset=(p[0],p[1],pitch,formant,mix,effect)
                preset=effective_preset(base_preset,"fast");comparison=effective_preset(base_preset,"balanced")
                if mode=="compare_ultra":preset,comparison=effective_preset(base_preset,"ultra"),preset
            if mode in ("compare_variant","record_variant"):
                pair=character_variant_pair(p,PRESETS)
                if pair is None or self.blend is not None:raise ValueError("A/B вариантов доступен для парных пресетов без микшера.")
                preset,comparison=(effective_preset(v,self.dsp_profile) for v in pair)
                comparison_kind="variant"
            if mode=="record_retune":
                pair=find_retune(p,PRESETS)
                if pair is None or self.blend is not None:raise ValueError("A/B улучшения доступен для штатного голоса без микшера.")
                preset,comparison=(effective_preset(v,self.dsp_profile) for v in pair)
                comparison_kind="retune"
            if mode in ("sample","compare","compare_ultra","compare_variant"):
                base=Path(sys.executable).parent if getattr(sys,"frozen",False) else Path(__file__).parent
                source=base/"test-voice.wav"
                if not source.is_file():
                    chosen=filedialog.askopenfilename(parent=self.root,title="Выберите речь для прослушивания (WAV до 10 с)",filetypes=[("PCM WAV","*.wav")])
                    if not chosen:return
                    source=Path(chosen)
            rows,inputs,outputs=device_catalog(sd.query_devices(),sd.query_hostapis(),tuple(sd.default.device))
            virtual=lambda i:virtual_audio_name(rows[i][1])
            inputs={k:i for k,i in inputs.items() if not virtual(i)}
            outputs={k:i for k,i in outputs.items() if not virtual(i)}
            if not outputs or (record and not inputs):raise ValueError("Не найден физический микрофон или выход. Проверьте устройства Windows.")
            description={"compare":"Быстрый (50 мс) → Баланс (90 мс).","compare_ultra":"Ultra (20 мс) → Быстрый (50 мс).","compare_variant":"Исходный → пробный, штатные параметры выбранного DSP.","record_variant":"Запишите одну фразу (3 с). Затем исходный и пробный эффекты на этой же записи.","record_retune":"Запишите одну фразу (3 с). Затем прежние и новые заводские настройки."}.get(mode)
            if description:
                description+=" Одна фраза, одинаковое усиление, пауза 0,6 с."
            else:description="Запись будет только в памяти. Проверьте выбранные устройства."
            sheet=Sheet(self.root,"Прослушивание без кабеля",description+" Выход ограничен 25%.")
            # A non-default physical device may be the only available choice.
            # Do not silently select arbitrary hardware; show an actionable error.
            error=tk.StringVar(master=sheet.window)
            if record:
                ttk.Label(sheet.body,text="Микрофон").pack(anchor="w")
                mic=Choice(sheet.body,values=list(inputs),title="Микрофон")
                mic.pack(fill="x");mic.set(self.input.get() if self.input.get() in inputs else next((k for k in inputs if k.startswith("Системный · ")), ""))
            ttk.Label(sheet.body,text="Наушники / физический выход").pack(anchor="w")
            out=Choice(sheet.body,values=list(outputs),title="Наушники")
            out.pack(fill="x")
            out.set(self.output.get() if self.output.get() in outputs else next((k for k in outputs if k.startswith("Системный · ")), ""))
            ttk.Label(sheet.body,textvariable=error,foreground="#ff9f9f",wraplength=430).pack(anchor="w",pady=(6,0))
            def accept():
                if record and mic.get() not in inputs:
                    error.set("Выберите физический микрофон.");return
                if out.get() not in outputs:
                    error.set("Выберите наушники или физический аудиовыход.");return
                sheet.accept((inputs[mic.get()] if record else None,outputs[out.get()]))
            sheet.actions("Начать",accept)
            route=sheet.show()
            if route is None:return
            input_id,output_id=route
            def check():
                current,_,_=device_catalog(sd.query_devices(),sd.query_hostapis())
                for i in route:
                    if i is not None and (i>=len(current) or rows[i]!=current[i]):
                        raise RuntimeError("Устройство изменилось. Повторите выбор.")
            event=threading.Event()
            self.wav_job=start_render_task(lambda:quick_audition(self.lib,preset,blend,min(.25,gain),source,input_id,output_id,event.is_set,audio=sd,check=check,comparison=comparison,comparison_kind=comparison_kind))
            self.audition_cancel=event
            for w in (self.wav_test_btn,self.start_btn,self.preview_btn,self.profile_choice):w.configure(state="disabled")
            self.stop_btn.configure(state="normal")
            self.status.set(("Говорите 3 секунды, затем прозвучит результат." if record else "A/B: обработка одной фразы." if comparison is not None else "Подготовка и прослушивание примера.")+" · "+p[0])
            self.root.after(80,self.poll_audition)
        except Exception as exc:self.status.set("Тест голоса: "+str(exc))

    def poll_audition(self):
        if self.wav_job is None:return
        if not self.wav_job.done():
            self.root.after(80,self.poll_audition);return
        job,self.wav_job=self.wav_job,None;self.audition_cancel=None
        for w in (self.wav_test_btn,self.start_btn,self.preview_btn,self.profile_choice):w.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        try:
            report=job.result();peak=report["input_peak"]
            if "comparison_seconds" in report:
                self.status.set(f"A/B завершён · {report['comparison_seconds']:.1f} с. Выберите понравившийся голос или DSP-профиль.")
            else:self.status.set("Тест завершён · "+str(round(report["seconds"],1))+" с"+(f" · пик микрофона {peak/32768*100:.0f}%" if peak is not None else ""))
        except Exception as exc:self.status.set(str(exc))
        if self.close_after_wav:self.quit()

    def wav_test(self):
        if self.wav_job is not None:return
        if self.live is not None:
            self.status.set("Остановите микрофон перед WAV-тестом.");return
        if not self.preset.curselection():
            self.status.set("Выберите голос для WAV-теста.");return
        from pathlib import Path
        index=self.selected_index()
        p=self.presets[index];pitch,formant,mix,effect,gain=self.voice_settings(index)
        if self.reconcile_mix():
            self.status.set("Второй голос отключён: несовместимый DSP. Повторите WAV-тест.");return
        preset=effective_preset((p[0],p[1],pitch,formant,mix,effect),self.dsp_profile)
        source=filedialog.askopenfilename(parent=self.root,title="Исходная речь: PCM16 WAV, 8–96 кГц, до 10 с",filetypes=[("PCM WAV","*.wav")])
        if not source:return
        output=filedialog.asksaveasfilename(parent=self.root,title="Сохранить обработанный голос",defaultextension=".wav",initialfile=Path(source).stem+"-vox.wav",filetypes=[("PCM WAV","*.wav")])
        if not output:return
        try:
            self.wav_job=start_render_task(export_clip,self.lib,source,output,preset,effective_blend(self.blend,self.dsp_profile),gain)
        except Exception as e:
            self.status.set("WAV-тест: "+str(e));return
        for w in (self.wav_test_btn,self.start_btn,self.preview_btn,self.profile_choice):w.configure(state="disabled")
        self.status.set("Обработка WAV · "+p[0]+" · микрофон выключен.")
        self.root.after(80,lambda:self.poll_wav(p[0],output))
    def poll_wav(self,name,output):
        if self.wav_job is None:return
        if not self.wav_job.done():
            self.root.after(80,lambda:self.poll_wav(name,output));return
        job,self.wav_job=self.wav_job,None
        for w in (self.wav_test_btn,self.start_btn,self.preview_btn,self.profile_choice):w.configure(state="normal")
        try:
            n=job.result()
            self.status.set(f"WAV сохранён · {n/RATE:.2f} с · {name}. Микрофон выключен.")
            if not self.close_after_wav:
                notice(self.root,"WAV-тест","Сохранено: "+output)
        except Exception as e:
            self.status.set("WAV-тест: "+str(e))
            if self.close_after_wav:
                notice(self.root,"WAV-тест",str(e))
        if self.close_after_wav:self.quit()
    def open_neural(self):
        if self.wav_job is not None:
            self.status.set("Смена режима недоступна во время записи WAV.");return
        if self.live is not None:
            self.status.set("Сначала остановите микрофон, затем смените режим.");return
        if not getattr(sys,"frozen",False):
            self.status.set("Переключение доступно в полном Windows-комплекте.");return
        try:
            target=sibling_executable(sys.executable,"Neural")
            child=subprocess.Popen([str(target)],cwd=str(target.parent),shell=False)
        except (OSError,ValueError) as e:
            self.status.set(str(e));notice(self.root,"Нейросеть",str(e)+"\nРаспакуйте полный комплект Classic + Neural в одну папку.");return
        # Keep Classic alive until the neural process survives initial startup.
        # This is not a readiness handshake; a later neural failure is still possible.
        self.neural_btn.configure(state="disabled")
        self.status.set("Запуск ИИ-студии…")
        def finish():
            self.neural_btn.configure(state="normal")
            if child.poll() is not None:
                self.status.set("ИИ-студия завершилась при запуске. Classic остаётся открыт.")
                return
            self.status.set("ИИ-студия запущена в отдельном окне.")
        self.root.after(1500,finish)
    def quick_voice(self,slot,event=None):
        # Window-local shortcuts only. Never intercept keys inside a modal dialog,
        # never start the microphone, and never bypass the live mode guard.
        if event is not None and event.widget.winfo_toplevel()!=self.root:return
        if self.root.grab_current() is not None:return
        if type(slot)!=int or not 1<=slot<=12:return
        index=slot+1
        if index>=len(PRESETS):return
        if self.category.get()!="Все" or self.search.get():
            self.category.set("Все");self.search.set("");self.update_catalog(self.active_voice if self.active_voice is not None else index)
        self.preset.selection_clear(0,"end");self.preset.selection_set(self.visible_indices.index(index))
        self.preset.see(self.visible_indices.index(index));self.change_voice()
        return "break"
    def selected_index(self):
        selection=self.preset.curselection()
        if not selection:raise ValueError("Выберите голос")
        return self.visible_indices[int(selection[0])]
    def sync_tuning(self,index,force=False):
        if index is None:return
        p=self.presets[index]
        if force or self.tune_index!=index:
            self.tune_index=index;self.tune_guard=True
            try:self.tune_pitch.set(p[2]);self.tune_formant.set(p[3])
            finally:self.tune_guard=False
        self.tune_label.set(f"Высота {self.tune_pitch.get():+.1f} · Тембр {self.tune_formant.get():+.1f}")
        if hasattr(self,"pitch_scale"):
            for widget in (self.pitch_scale,self.formant_scale,self.tune_reset):
                widget.configure(state="normal" if p[1] not in (0,1) else "disabled")
    def apply_tuning(self,_=None):
        if self.tune_guard or self.tune_index is None:return
        self.tune_label.set(f"Высота {self.tune_pitch.get():+.1f} · Тембр {self.tune_formant.get():+.1f}")
        if self.live is not None and self.active_voice is not None:
            self.live.settings=self.voice_settings(self.active_voice)
        elif self.preset.curselection():self.show_voice()
    def reset_tuning(self):
        if self.tune_index is None:return
        self.sync_tuning(self.tune_index,force=True);self.apply_tuning()
    def voice_settings(self,index):
        _,mode,pitch,formant,mix,effect=self.presets[index]
        if self.tune_index==index and mode not in (0,1):
            pitch=self.tune_pitch.get();formant=self.tune_formant.get()
        return pitch,formant,mix,effect,min(self.gain.get(),25 if self.preview_route is not None else self.live_gain_limit)/100
    def toggle_favorite(self):
        index=self.active_voice if self.live is not None else (self.selected_index() if self.preset.curselection() else None)
        if index is None:return
        key=self.presets[index][0].casefold();values=self.favorites.copy()
        if key in values:values.remove(key)
        else:values.add(key)
        try:
            if not self.qa:save_favorites(favorites_path(),values)
            self.favorites=values;self.update_catalog(index)
        except Exception as e:self.status.set("Не удалось сохранить избранное: "+str(e))
    def show_voice(self):
        if self.live is not None and self.active_voice is not None:index=self.active_voice
        elif self.preset.curselection():index=self.selected_index()
        else:return
        p=self.presets[index]
        self.sync_tuning(index)
        self.favorite_btn.configure(text="★" if p[0].casefold() in self.favorites else "☆")
        label=("LIVE · " if self.live is not None else "")+p[0]+"\n"+dsp_mode_label(effective_preset(p,self.dsp_profile)[1])
        hint=tested_profile_hint(p) if index<len(PRESETS) and (self.tune_pitch.get(),self.tune_formant.get())==(p[2],p[3]) else None
        if hint and self.live is None and hint[0]!=self.dsp_profile:label+="\n"+hint[1]
        pitch_hint=pitch_quality_hint(p,self.dsp_profile)
        if pitch_hint and self.live is None and (self.tune_pitch.get(),self.tune_formant.get())==(p[2],p[3]):label+="\n"+pitch_hint
        if p[0]=="Гелий · проба" and self.live is None:label+="\nПробный тембр · сравните со старым"
        elif p[0].endswith((" · стиль"," · проба")) and self.live is None:label+="\nИмитация эффектами, не клон голоса"
        self.voice_name.set(label)
    def change_voice(self):
        if not self.preset.curselection():return
        index=self.selected_index()
        if self.live is not None:
            current=self.active_voice
            if current is None:return
            if not live_voice_choice(self.presets[current],self.presets[index],self.dsp_profile):
                self.category.set("Все");self.search.set("");self.update_catalog(current)
                self.status.set("Для этого голоса остановите микрофон: требуется другой DSP-режим.")
                return
            self.sync_tuning(index)
            self.live.settings=self.voice_settings(index)
            self.active_voice=index
        self.show_voice()
        if self.reconcile_mix():self.status.set("Второй голос отключён: несовместимый DSP.")
    def change_category(self):
        if self.live is not None and self.active_voice is not None:self.update_catalog(self.active_voice)
        else:self.update_catalog(self.selected_index() if self.preset.curselection() else 0)
    def update_catalog(self,index):
        basic={0,1,2,3,4,5,6,8,20,21,22,23,47,48,49,55}
        category=self.category.get()
        groups={"Кино":range(28,33),"Мультфильмы":range(33,37),"Аниме":range(37,40),"Игры":range(40,45),"Пародии":range(45,47)}
        self.visible_indices=[i for i in range(len(self.presets)) if (category=="Все" or
            (category=="Избранное" and self.presets[i][0].casefold() in self.favorites) or
            (category=="Classic" and i in basic) or
            (category=="Characters" and i<len(PRESETS) and i not in basic) or
            (category=="Мои" and i>=len(PRESETS)) or
            (category=="Пробные" and i<len(PRESETS) and self.presets[i][0].endswith(" · проба")) or i in groups.get(category,())) and voice_matches(self.presets[i][0],self.search.get())]
        self.result_count.set(f"Голоса: {len(self.visible_indices)} / {len(self.presets)}")
        self.preset.delete(0,"end")
        for i in self.visible_indices:
            self.preset.insert("end",("★ " if self.presets[i][0].casefold() in self.favorites else "")+("F"+str(i-1)+"  " if 2<=i<=13 else "  ")+self.presets[i][0])
        if self.visible_indices and (index in self.visible_indices or self.live is None):
            pos=self.visible_indices.index(index) if index in self.visible_indices else 0
            self.preset.selection_set(pos);self.preset.see(pos);self.show_voice()
            if self.reconcile_mix():self.status.set("Второй голос отключён: несовместимый DSP.")
        elif self.live is not None:self.show_voice()
        else:
            self.voice_name.set("Нет голосов в разделе");self.favorite_btn.configure(text="☆");self.tune_index=None
            if hasattr(self,"pitch_scale"):
                for widget in (self.pitch_scale,self.formant_scale,self.tune_reset):widget.configure(state="disabled")
    def reconcile_mix(self):
        # Idle selection can change via search, category, shortcut or profile.
        # Keep a valid blend; do not silently substitute a different voice.
        if self.live is not None or self.blend is None or not self.preset.curselection():return False
        if compatible_blend(self.presets[self.selected_index()],self.blend,self.dsp_profile) is not None:return False
        self.blend=None;self.mix_btn.configure(text="Микшер · выкл.")
        return True

    def configure_mix(self):
        if self.live:
            if self.live.second is None or self.blend is None:return
            session=self.live
            dialog=tk.Toplevel(self.root);dialog.title("Баланс LIVE");dialog.transient(self.root);dialog.grab_set()
            body=ttk.Frame(dialog,padding=18);body.pack(fill="both",expand=True)
            ttk.Label(body,text="Второй голос: "+self.blend[0][0]).pack(anchor="w")
            value=tk.IntVar(value=self.blend[1])
            def apply(v):
                n=int(float(v))
                if self.live is not session or session.second is None:return
                self.blend=(self.blend[0],n);self.live.blend=effective_blend(self.blend,self.dsp_profile)
                self.mix_btn.configure(text="Микшер · "+str(n)+"%")
            tk.Scale(body,from_=0,to=100,orient="horizontal",variable=value,command=apply,length=260).pack(fill="x")
            ttk.Label(body,text="0% — только основной · 100% — второй").pack(anchor="w")
            ttk.Button(body,text="Готово",command=dialog.destroy).pack(fill="x",pady=4)
            return
        if not self.preset.curselection():
            self.status.set("Выберите основной голос для микшера.");return
        choices=mixer_candidates(self.presets,self.presets[self.selected_index()],self.dsp_profile)
        if not choices:
            if self.blend is not None and notice(self.root,"Микшер","Этот движок не поддерживает микшер. Выключить второй голос?",confirm=True):
                self.blend=None;self.mix_btn.configure(text="Микшер · выкл.")
            else:self.status.set("Для микшера нужен совместимый DSP без шумоподавления.")
            return
        dialog=tk.Toplevel(self.root);dialog.title("Микшер Classic");dialog.transient(self.root);dialog.grab_set()
        body=ttk.Frame(dialog,padding=18);body.pack(fill="both",expand=True)
        ttk.Label(body,text="Второй голос • тот же DSP и задержка").pack(anchor="w")
        picker=Choice(body,state="readonly",title="Второй голос",values=[p[0] for p in choices],width=32)
        picker.current(choices.index(self.blend[0]) if self.blend and self.blend[0] in choices else 0);picker.pack(fill="x",pady=8)
        value=tk.IntVar(value=self.blend[1] if self.blend else 35)
        ttk.Label(body,text="Доля второго голоса, %").pack(anchor="w")
        tk.Scale(body,from_=0,to=100,orient="horizontal",variable=value).pack(fill="x")
        def apply():
            self.blend=(choices[picker.current()],value.get());self.mix_btn.configure(text="Микшер · "+str(value.get())+"%");dialog.destroy()
        def clear():
            self.blend=None;self.mix_btn.configure(text="Микшер · выкл.");dialog.destroy()
        ttk.Button(body,text="Применить",command=apply).pack(fill="x",pady=3)
        ttk.Button(body,text="Выключить микшер",command=clear).pack(fill="x")
    def reset_monitor(self):
        self.monitor_id=None;self.monitor_btn.configure(text="Монитор: выкл.")
    def configure_monitor(self):
        if self.live:return
        try:
            i=self.inputs[self.input.get()];o=self.outputs[self.output.get()]
            valid=monitor_choices(self.device_rows,i,o,manual=True)
            choices={label:n for label,n in self.outputs.items() if n in valid}
            dialog=tk.Toplevel(self.root);dialog.title("Мониторинг вместе с Discord");dialog.transient(self.root);dialog.grab_set()
            panel=ttk.Frame(dialog,padding=18);panel.pack(fill="both",expand=True)
            ttk.Label(panel,text="Выберите выход, к которому физически подключены наушники.\nXLR-интерфейс может называться Speakers.\nГромкость мониторинга — 50% от основного сигнала.",justify="left").pack(anchor="w")
            selector=Choice(panel,values=list(choices),state="readonly",title="Наушники для мониторинга",width=42);selector.pack(fill="x",pady=8)
            if not choices:ttk.Label(panel,text="Совместимые выходы не найдены. Проверьте устройства.").pack(anchor="w")
            confirm=tk.BooleanVar(value=False)
            ttk.Checkbutton(panel,text="Наушники надеты, динамики выключены",variable=confirm).pack(anchor="w")
            def apply():
                if not confirm.get() or selector.get() not in choices:return
                self.monitor_id=choices[selector.get()];self.monitor_btn.configure(text="Монитор: вкл.");dialog.destroy()
            def clear():
                self.monitor_id=None;self.monitor_btn.configure(text="Монитор: выкл.");dialog.destroy()
            ttk.Button(panel,text="Включить мониторинг при запуске",command=apply).pack(fill="x",pady=3)
            ttk.Button(panel,text="Выключить мониторинг",command=clear).pack(fill="x")
        except Exception:self.status.set("Выберите микрофон и основной выход.")
    def preview_self(self):
        if self.live or self.wav_job is not None:return
        try:
            if self.input.get() not in self.inputs:raise ValueError("Сначала выберите микрофон")
            source=self.device_rows[self.inputs[self.input.get()]]
            valid=monitor_choices(self.device_rows,source[0],-1,manual=True)
            choices=[label for label,i in self.outputs.items() if i in valid]
            if not choices:raise ValueError("Совместимые физические выходы не найдены.")
            dialog=tk.Toplevel(self.root);dialog.title("Прослушать себя");dialog.transient(self.root);dialog.grab_set()
            panel=ttk.Frame(dialog,padding=18);panel.pack(fill="both",expand=True)
            ttk.Label(panel,text="Выберите физический выход наушников.\nИнтерфейс XLR может называться Speakers.\nDiscord на время теста не получает звук.",justify="left").pack(anchor="w")
            selector=Choice(panel,values=choices,state="readonly",title="Наушники для прослушивания",width=42);selector.pack(fill="x",pady=8)
            confirm=tk.BooleanVar(value=False)
            ttk.Checkbutton(panel,text="Наушники надеты, динамики выключены",variable=confirm).pack(anchor="w")
            def listen():
                if not confirm.get() or selector.get() not in choices:return
                self.preview_route=(self.output.get(),self.gain.get())
                self.output.set(selector.get());self.gain.set(min(25,self.gain.get()));self.set_gain()
                dialog.destroy();self.start()
                if not self.live:self.restore_preview()
            ttk.Button(panel,text="Начать прослушивание в наушниках",command=listen).pack(fill="x")
        except Exception as e:self.status.set(str(e))
    def restore_preview(self):
        if self.preview_route is None:return
        output,gain=self.preview_route;self.preview_route=None
        self.output.set(output);self.gain.set(gain);self.set_gain()
    def refresh(self):
        if self.live or self.wav_job is not None:return
        try:
            self.device_rows,self.inputs,self.outputs=device_catalog(sd.query_devices(),sd.query_hostapis(),tuple(sd.default.device))
            self.input.configure(values=list(self.inputs));self.output.configure(values=list(self.outputs))
            self.input.set("");self.output.set("");self.reset_monitor()
            if not self.qa:
                saved=load_route(route_path())
                restored=resolve_route(self.device_rows,saved)
                if restored is not None:
                    i,o=restored
                    self.input.set(next(k for k,v in self.inputs.items() if v==i))
                    self.output.set(next(k for k,v in self.outputs.items() if v==o))
                    self.status.set("Устройства восстановлены. Микрофон выключен.")
                elif saved is not None:self.status.set("Сохранённые устройства изменились или неоднозначны. Выберите заново.")
        except Exception as e:self.status.set(str(e))
    def setup_discord(self):
        if self.live or self.wav_job is not None:return
        sheet=Sheet(self.root,"Discord","Выберите способ обработки микрофона. Ничего не устанавливается и не включается автоматически.")
        ttk.Button(sheet.body,text="Classic LIVE · виртуальный кабель",command=lambda:sheet.accept("cable")).pack(fill="x",pady=4)
        ttk.Label(sheet.body,text="VoxForge передаёт звук в CABLE Input; Discord получает CABLE Output.",wraplength=430,justify="left").pack(anchor="w")
        ttk.Button(sheet.body,text="Микрофон Windows · без кабеля (Preview)",command=lambda:sheet.accept("mic")).pack(fill="x",pady=(12,4))
        ttk.Label(sheet.body,text="Нужен уже установленный Equalizer APO на входе микрофона. Не запускайте Classic одновременно: возможна двойная обработка.",wraplength=430,justify="left").pack(anchor="w")
        sheet.actions("Закрыть",sheet.close,None)
        choice=sheet.show()
        if choice=="cable":self.setup_discord_cable()
        elif choice=="mic":self.open_mic_controller()

    def open_mic_controller(self):
        if self.live or self.wav_job is not None:return
        try:
            if not getattr(sys,"frozen",False):raise ValueError("Используйте полный Windows-комплект VoxForge.")
            if self.mic_controller_process is not None and self.mic_controller_process.poll() is None:
                self.status.set("Контроллер микрофона уже открыт.");return
            target=mic_controller_executable(sys.executable)
            self.mic_controller_process=subprocess.Popen([str(target)],cwd=str(target.parent),shell=False)
            message="Настройте эффект в Voice Mic и проверьте его прослушиванием. В Discord выберите тот же физический микрофон. Не включайте Classic одновременно. Закрытие Voice Mic не выключает эффект; отключайте его в контроллере. Для работы требуется Equalizer APO."
            self.status.set("Открыт контроллер Voice Mic (Preview). Обработка ещё не подтверждена.")
            notice(self.root,"Микрофон Windows",message)
        except (OSError,ValueError) as e:
            self.status.set(str(e));notice(self.root,"Микрофон Windows",str(e))

    def setup_discord_cable(self):
        if self.live or self.wav_job is not None:return
        try:
            if self.input.get() not in self.inputs:raise ValueError("Сначала выберите ваш микрофон / XLR-интерфейс.")
            current,_,_=device_catalog(sd.query_devices(),sd.query_hostapis())
            if current!=self.device_rows:
                self.reset_monitor()
                raise ValueError("Список устройств изменился. Нажмите «Обновить» и выберите микрофон заново.")
            input_id=self.inputs[self.input.get()]
            pair=discord_output(current,input_id,self.outputs.get(self.output.get()))
            if pair is None:
                self.reset_monitor()
                message=discord_diagnostic(current,input_id)
                self.status.set(message.split("\n",1)[0])
                notice(self.root,"Настройка Discord",message)
                return
            output_id,peer=pair
            require_verified_lab_route(sd,current,input_id,output_id)
            self.output.set(next(k for k,v in self.outputs.items() if v==output_id))
            self.reset_monitor()
            note="VoxForge Lab (эксперимент, драйвер не поставляется): " if lab_name(peer) else ""
            message=note+"В Discord: Настройки → Голос и видео → Устройство ввода: "+peer+".\nУстройство вывода Discord: ваши наушники.\nВ VoxForge нажмите «Включить микрофон». Проверьте голос через тест Discord; при необходимости отключите его шумоподавление и автогромкость."
            self.status.set("Discord: вход "+peer+". Нажмите «Включить микрофон».")
            notice(self.root,"Маршрут Discord выбран",message)
        except Exception as e:self.status.set(str(e))
    def create_preset(self):
        if self.live:return
        base=self.presets[self.selected_index()] if self.preset.curselection() else PRESETS[2]
        p=edit_preset(self.root,base,self.tune_pitch.get() if self.tune_index is not None else base[2],self.tune_formant.get() if self.tune_index is not None else base[3],self.presets)
        if p is None:return
        try:
            values=self.custom+[p]
            save_presets(preset_path(),values);self.custom=values;self.presets=list(PRESETS)+values
            self.category.set("Мои");self.search.set("");self.update_catalog(len(self.presets)-1)
        except Exception as e:notice(self.root,"Пресет",str(e))
    def delete_preset(self):
        if self.live:return
        if not self.preset.curselection():return
        index=self.selected_index()-len(PRESETS)
        if not 0<=index<len(self.custom):return
        if not notice(self.root,"Удалить голос?","Собственный пресет будет удалён с этого устройства.",confirm=True):return
        try:
            removed=self.custom[index]
            values=self.custom[:index]+self.custom[index+1:]
            if not self.qa:save_presets(preset_path(),values)
            self.custom=values;self.presets=list(PRESETS)+values
            if self.blend is not None and self.blend[0]==removed:
                self.blend=None;self.mix_btn.configure(text="Микшер · выкл.")
            self.favorites.discard(removed[0].casefold())
            if not self.qa:
                try:save_favorites(favorites_path(),self.favorites)
                except Exception as e:self.status.set("Голос удалён, но избранное не сохранено: "+str(e))
            self.category.set("Все");self.search.set("");self.update_catalog(0)
        except Exception as e:notice(self.root,"Пресет",str(e))
    def open_clip(self):
        if self.clip_job is not None or self.closing_clip:return
        path=filedialog.askopenfilename(parent=self.root,filetypes=[("PCM WAV","*.wav")])
        if not path:return
        import threading
        self.clip_cancel=threading.Event()
        self.clip_open_btn.configure(state="disabled")
        old_label=self.clip_label.get()
        self.clip_label.set("Подготовка WAV…")
        try:
            cancel=self.clip_cancel.is_set
            self.clip_job=start_render_task(lambda:load_clip(path,cancel=cancel))
        except Exception as exc:
            self.clip_cancel=None;self.clip_open_btn.configure(state="normal");self.clip_label.set(old_label)
            self.status.set("Soundboard: "+str(exc));return
        self.root.after(40,lambda:self.poll_clip(path,old_label))
    def poll_clip(self,path,old_label):
        if self.clip_job is None:return
        if not self.clip_job.done():
            self.root.after(40,lambda:self.poll_clip(path,old_label));return
        job,self.clip_job=self.clip_job,None
        self.clip_cancel=None
        if self.closing_clip:
            self.quit();return
        self.clip_open_btn.configure(state="normal")
        try:
            clip=job.result()
            from pathlib import Path
            self.clip=clip;self.clip_label.set(f"{Path(path).name} • {len(clip)/96000:.2f} с")
        except Exception as exc:
            self.clip_label.set(old_label);self.status.set("Soundboard: "+str(exc))
    def play_clip(self):
        if self.live is not None and self.live.stop_event.is_set():return
        if not self.live or self.clip is None:self.status.set("Запустите LIVE и откройте WAV");return
        if self.live.muted:self.status.set("Сначала верните звук LIVE");return
        self.live.board.play(self.clip,self.clip_gain.get()/100)
    def stop_clip(self):
        if self.live:self.live.board.stop()
    def settings(self):
        return self.voice_settings(self.selected_index())
    def set_gain(self,_=None):
        limit=25 if self.preview_route is not None else self.live_gain_limit
        if self.gain.get()>limit:self.gain.set(limit)
        self.gain_label.set(f"Общая громкость · {self.gain.get():.0f}%"+(" (макс. 25% для прослушивания)" if limit==25 else ""))
        if self.live and self.active_voice is not None:
            self.live.settings=self.voice_settings(self.active_voice)
    def start(self):
        if self.live or self.wav_job is not None:return
        if not self.preset.curselection():self.status.set("Выберите голос перед запуском LIVE.");return
        if self.reconcile_mix():
            self.status.set("Второй голос отключён: несовместимый DSP. Повторите запуск.");return
        try:
            if self.input.get() not in self.inputs:raise ValueError("Выберите микрофон.")
            if self.output.get() not in self.outputs:raise ValueError("Выберите аудиовыход.")
            i=self.inputs[self.input.get()];o=self.outputs[self.output.get()]
            current,_,_=device_catalog(sd.query_devices(),sd.query_hostapis())
            try:confirm_cable_route(self.device_rows,current,i,o)
            except ValueError:
                self.reset_monitor();raise
            a=sd.query_devices(i);b=sd.query_devices(o)
            if a["hostapi"]!=b["hostapi"]:raise ValueError("Выберите устройства одного аудио API")
            if i==o:raise ValueError("Вход и выход должны быть разными устройствами")
            sd.check_input_settings(device=i,channels=1,dtype="int16",samplerate=RATE)
            channels=2 if lab_name(current[o][1]) else 1
            try:sd.check_output_settings(device=o,channels=channels,dtype="int16",samplerate=RATE)
            except sd.PortAudioError:
                if channels==2:raise
                channels=2;sd.check_output_settings(device=o,channels=2,dtype="int16",samplerate=RATE)
            monitor=None;monitor_warning=None
            if self.monitor_id is not None and self.preview_route is None:
                m=self.monitor_id
                if m not in monitor_choices(current,i,o,manual=True) or current[m]!=self.device_rows[m]:
                    self.reset_monitor();raise ValueError("Наушники изменились. Настройте мониторинг заново.")
                monitor,monitor_warning=monitor_format(sd,m)
            # Recheck after capability/monitor probes, before opening capture.
            latest,_,_=device_catalog(sd.query_devices(),sd.query_hostapis())
            try:
                peer=confirm_cable_route(self.device_rows,latest,i,o)
                require_verified_lab_route(sd,latest,i,o)
                if monitor is not None and latest[monitor[0]]!=current[monitor[0]]:
                    raise ValueError("Наушники изменились. Настройте мониторинг заново.")
            except (ValueError,IndexError):
                self.reset_monitor();raise
            guard=None
            if peer:
                def guard():
                    rows,_,_=device_catalog(sd.query_devices(),sd.query_hostapis())
                    check_active_route(latest,rows,i,o,peer,monitor[0] if monitor is not None else None)
                    require_verified_lab_route(sd,rows,i,o)
            self.live_gain_limit=route_gain_limit(peer)
            self.set_gain()
            self.live=Live(self.lib,i,o,channels,self.settings(),effective_preset(self.presets[self.selected_index()],self.dsp_profile)[1],effective_blend(self.blend,self.dsp_profile),monitor,audio=sd,route_guard=guard)
            if monitor_warning:self.live.monitor_error=monitor_warning
            self.active_voice=self.selected_index()
            for w in (self.input,self.output,self.refresh_btn,self.discord_btn,self.start_btn,self.add_preset,self.remove_preset,self.mix_btn,self.preview_btn,self.monitor_btn,self.wav_test_btn,self.profile_choice):w.configure(state="disabled")
            if self.blend is not None:self.mix_btn.configure(state="normal")
            self.stop_btn.configure(state="normal");self.mute_btn.configure(state="normal",text="Без звука");self.mic_state.set("Микрофон включён");self.status.set("Микрофон активен" if peer else "Микрофон активен · наушники рекомендуются");self.show_voice()
            if not self.qa and self.preview_route is None:
                try:save_route(route_path(),{"input":route_key(current[i]),"output":route_key(current[o])})
                except Exception:self.status.set("Микрофон активен. Не удалось сохранить выбор устройств.")
        except LiveShutdownError as e:
            self.live=e.owner
            self.quarantine_live(e)
        except Exception as e:
            # A widget or catalog error after opening the stream must not leave
            # the microphone running behind a failed-start status.
            if self.live is not None:
                try:
                    if not self.stop():return
                except Exception as cleanup:
                    self.status.set(f"Не удалось запустить: {e}; ошибка остановки: {cleanup}")
                    return
            if self.live is None:self.live_gain_limit=100;self.set_gain()
            self.status.set("Не удалось запустить: "+str(e))
    def toggle_mute(self):
        if self.live is None or self.live.stop_event.is_set():return
        self.live.set_muted(not self.live.muted)
        self.mute_btn.configure(text="Вернуть звук" if self.live.muted else "Без звука")
        self.mic_state.set("Микрофон включён · выходы без звука" if self.live.muted else "Микрофон включён")
    def quarantine_live(self,error):
        # Native closure was not confirmed. Retain the owner and refuse
        # all new audio/preview routes until the process is restarted.
        for w in (self.start_btn,self.stop_btn,self.mute_btn,self.refresh_btn,self.discord_btn,
                  self.preview_btn,self.monitor_btn,self.wav_test_btn,self.input,self.output):
            w.configure(state="disabled")
        self.mic_state.set("Остановка не подтверждена")
        self.meter["value"]=0
        self.status.set(str(error)+" • Перезапустите программу; если не закрывается, завершите процесс.")

    def stop(self):
        if getattr(self,'audition_cancel',None) is not None:
            self.audition_cancel.set();self.status.set('Остановка теста…');return False
        live=self.live;previous=self.active_voice
        tuning=(self.tune_pitch.get(),self.tune_formant.get()) if previous is not None and getattr(self,'tune_index',None)==previous else None
        if live:
            try:live.close()
            except LiveShutdownError as e:
                self.quarantine_live(e)
                return False
        self.live=None;self.active_voice=None;self.live_gain_limit=100
        if live:self.status.set("Остановлено")
        if live is not None and previous is not None and previous not in self.visible_indices:
            self.category.set("Все");self.search.set("");self.update_catalog(previous)
        for w in (self.input,self.output):w.configure(state="readonly")
        self.preset.configure(state="normal");self.discord_btn.configure(state="normal");self.meter["value"]=0;self.mic_state.set("Микрофон выключен")
        self.start_btn.configure(state="normal");self.refresh_btn.configure(state="normal");self.stop_btn.configure(state="disabled");self.mute_btn.configure(state="disabled",text="Без звука")
        self.add_preset.configure(state="normal");self.remove_preset.configure(state="normal");self.mix_btn.configure(state="normal");self.category.configure(state="readonly");self.preview_btn.configure(state="normal");self.monitor_btn.configure(state="normal");self.search_entry.configure(state="normal");self.clear_search_btn.configure(state="normal");self.wav_test_btn.configure(state="normal");self.profile_choice.configure(state="normal");self.restore_preview();self.set_gain()
        if previous is not None:
            self.update_catalog(previous)
            if tuning is not None:
                self.tune_guard=True
                try:self.tune_pitch.set(tuning[0]);self.tune_formant.set(tuning[1])
                finally:self.tune_guard=False
                self.apply_tuning()
        return True
    def poll(self):
        try:
            if self.live:
                l=self.live
                if l._close_failure is not None:return
                error,monitor_error=l.health()
                if error:
                    if self.stop():self.status.set(error)
                else:
                    self.meter["value"]=min(100,l.input_peak*100)
                    status=f"DSP {l.engine.delay_ms:.0f} мс • обработка до {l.max_ms:.2f} мс • сбои {l.xruns}"
                    if monitor_error:
                        status+=" • "+monitor_error
                    elif l.monitor_buffer is not None:
                        b=l.monitor_buffer;status+=f" • монитор: сбои {l.monitor_xruns+b.underruns+b.overruns}"
                    if l.muted:status+=" • выходы без звука"
                    self.status.set(status)
        except Exception:
            # A broken UI must not leave the microphone running or silently
            # disable the next health poll. Preserve the original exception.
            if self.live is not None:
                try:self.stop()
                except Exception:pass
            raise
        finally:
            self.root.after(250,self.poll)
    def quit(self):
        if self.clip_job is not None:
            self.closing_clip=True;self.clip_cancel.set()
            # Stop the audition too, if both bounded operations are pending.
            if self.audition_cancel is not None:self.audition_cancel.set()
            try:self.stop()
            finally:self.status.set("Отмена загрузки WAV перед закрытием.")
            return
        if self.wav_job is not None:
            self.close_after_wav=True
            if getattr(self,"audition_cancel",None) is not None:self.audition_cancel.set()
            self.status.set("Завершение операции перед закрытием.");return
        try:
            if not self.stop():return
        except Exception:
            if self.live is None:self.root.destroy()
            raise
        self.root.destroy()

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
                for w in (app.preset,app.input,app.output,app.start_btn,app.stop_btn,app.mute_btn,app.profile_choice,app.meter,app.discord_btn,app.monitor_btn,app.search_entry,app.favorite_btn,app.pitch_scale,app.formant_scale,app.tune_reset,app.wav_test_btn):
                    if not w.winfo_ismapped():raise AssertionError("Unmapped main control")
                    x=w.winfo_rootx()-root.winfo_rootx();y=w.winfo_rooty()-root.winfo_rooty()
                    if min(x,y)<0 or x+w.winfo_width()>root.winfo_width() or y+w.winfo_height()>root.winfo_height():
                        raise AssertionError("Control clipped at "+size+": "+str(w))
                if app.preset.size()!=len(PRESETS):raise AssertionError("Voice catalog incomplete")
                if app.mic_state.get()!="Микрофон выключен" or app.live is not None:raise AssertionError("Mic not off")
            # Exercise ownership failure on real widgets, without a device.
            from types import SimpleNamespace
            from threading import Event
            owner=SimpleNamespace(stop_event=Event())
            owner.stop_event.set()
            failure=LiveShutdownError(owner,"QA close refused")
            def refuse_close():raise failure
            owner.close=refuse_close
            app.live=owner
            if app.stop() or app.live is not owner:
                raise AssertionError("Unconfirmed close lost ownership")
            if str(app.start_btn.cget("state"))!="disabled" or str(app.preview_btn.cget("state"))!="disabled":
                raise AssertionError("Quarantine allowed a new route")
            if app.mic_state.get()!="Остановка не подтверждена":
                raise AssertionError("Quarantine falsely reported microphone off")
            owner.close=lambda:None
            if not app.stop() or app.live is not None:
                raise AssertionError("Confirmed close did not restore UI")
            if preset_values("QA",2,-1,0,10,PRESETS)!=("QA",4,2.,-1.,0.,10):raise AssertionError("Custom preset form")
            try:preset_values(PRESETS[0][0],0,0,0,0,PRESETS)
            except ValueError:pass
            else:raise AssertionError("Duplicate custom preset")
            app.input.configure(values=["Микрофон XLR · WASAPI · #0","Системный · USB Headset · MME · #1"])
            if device_parts("Системный · USB Headset · MME · #1")!=("USB Headset","MME","1",True):raise AssertionError("Device label parsing")
            if app.input.filtered("xlr wasapi")!=[0]:raise AssertionError("Device picker filter")
            app.input.select(0);root.update()
            if app.input.get()!="Микрофон XLR · WASAPI · #0":raise AssertionError("Device picker selection")
            app.input.open();root.update()
            if app.input._dialog is None or not app.input._dialog.winfo_ismapped():raise AssertionError("Device picker popup")
            popup=app.input._dialog;popup.geometry("440x360");root.update()
            def buttons(widget):
                for child in widget.winfo_children():
                    if isinstance(child,ttk.Button):yield child
                    yield from buttons(child)
            for b in buttons(popup):
                y=b.winfo_rooty()-popup.winfo_rooty()
                if not b.winfo_ismapped() or y<0 or y+b.winfo_height()>popup.winfo_height():raise AssertionError("Picker action clipped")
            app.input._dismiss();root.update()
            if app.input._dialog is not None:raise AssertionError("Device picker dismissal")
            app.input.configure(state="disabled");app.input.select(1)
            if app.input.current()!=0:raise AssertionError("Disabled device picker")
            app.input.configure(state="readonly");app.input.set("")
            app.search.set("darth vader")
            if len(app.visible_indices)!=1 or "Вейдер" not in app.voice_name.get():raise AssertionError("Search alias failed")
            app.search.set("not-a-real-voice")
            if app.preset.size()!=0:raise AssertionError("Empty search failed")
            app.quick_voice(1)
            if app.search.get() or app.selected_index()!=2:raise AssertionError("Shortcut after empty search failed")
            app.category.set("Classic");app.change_category()
            if 24 in app.visible_indices or 20 not in app.visible_indices:raise AssertionError("Classic filter")
            app.category.set("Characters");app.change_category()
            if 24 not in app.visible_indices or 20 in app.visible_indices:raise AssertionError("Character filter")
            app.category.set("Все");app.change_category()
            app.preset.selection_clear(0,"end");app.preset.selection_set(3);app.show_voice()
            if app.selected_index()!=3 or PRESETS[3][0] not in app.voice_name.get():raise AssertionError("Voice selection failed")
            for slot in range(1,13):
                app.quick_voice(slot)
                if app.selected_index()!=slot+1 or app.live is not None:raise AssertionError("Shortcut changed wrong voice or started mic")
            app.quick_voice(0)
            if app.selected_index()!=13:raise AssertionError("Invalid shortcut changed selection")
            app.quick_voice(2)
            from types import SimpleNamespace
            app.toggle_favorite()
            if PRESETS[3][0].casefold() not in app.favorites:raise AssertionError("Favorite not saved")
            app.category.set("Избранное");app.change_category()
            if app.visible_indices!=[3]:raise AssertionError("Favorite filter")
            app.toggle_favorite()
            if app.visible_indices:raise AssertionError("Favorite remove")
            app.quick_voice(2)
            app.tune_pitch.set(1.5);app.apply_tuning()
            if app.settings()[0]!=1.5:raise AssertionError("Manual pitch")
            app.reset_tuning()
            if app.settings()[0]!=PRESETS[3][2]:raise AssertionError("Tuning reset")
            app.active_voice=3;app.live=SimpleNamespace(settings=app.settings())
            app.quick_voice(4)
            if app.active_voice!=5 or app.live.settings!=app.settings():raise AssertionError("Live shortcut failed")
            app.quick_voice(2)
            if app.active_voice!=3:raise AssertionError("Live shortcut restore failed")
            app.preset.selection_clear(0,"end");app.preset.selection_set(5);app.change_voice()
            if app.active_voice!=5 or app.live.settings!=app.settings():raise AssertionError("Live compatible voice switch failed")
            app.tune_formant.set(2.5);app.apply_tuning()
            if app.live.settings[1]!=2.5:raise AssertionError("Live tuning failed")
            before=app.live.settings
            app.search.set("darth vader")
            if app.preset.curselection() or app.active_voice!=5 or app.live.settings!=before or PRESETS[5][0] not in app.voice_name.get():raise AssertionError("Search changed active voice")
            app.search.set("nonexistent")
            if app.preset.size()!=0 or app.active_voice!=5:raise AssertionError("Empty live search changed active voice")
            app.search.set("")
            if app.selected_index()!=5 or app.live.settings!=before:raise AssertionError("Live search restore failed")
            app.category.set("Кино");app.change_category()
            if app.active_voice!=5 or app.preset.curselection():raise AssertionError("Category changed active voice")
            app.preset.selection_set(0);app.change_voice()
            if app.active_voice!=28:raise AssertionError("Filtered live switch failed")
            app.category.set("Все");app.change_category()
            app.quick_voice(4);before=app.live.settings
            app.preset.selection_clear(0,"end");app.preset.selection_set(0);app.change_voice()
            if app.active_voice!=5 or app.selected_index()!=5 or app.live.settings!=before:raise AssertionError("Unsafe mode switch not rejected")
            app.tune_pitch.set(1.75);app.apply_tuning()
            app.search.set("darth vader")
            app.live.close=lambda:None
            app.stop()
            if app.selected_index()!=5 or app.tune_pitch.get()!=1.75 or app.search.get():raise AssertionError("Stop lost hidden active voice")
            app.search.set("nonexistent");app.start()
            if app.live is not None or "Выберите голос" not in app.status.get():raise AssertionError("Empty catalog start")
            app.search.set("");app.quick_voice(4)
            for index,profile,expected in ((1,"tracked",8),(2,"studio",2),(3,"balanced",10),(4,"ultra",12),(0,"fast",4)):
                app.profile_choice.current(index);app.change_profile()
                if app.dsp_profile!=profile or effective_preset(app.presets[app.selected_index()],profile)[1]!=expected:raise AssertionError("DSP profile selection")
            app.live=object();app.profile_choice.current(2);app.change_profile()
            if app.dsp_profile!="fast" or app.profile_choice.current()!=0:raise AssertionError("LIVE profile changed")
            app.live=None
            app.blend=(PRESETS[2],35);app.quick_voice(4)
            app.profile_choice.current(3);app.change_profile()
            if app.blend!=(PRESETS[2],35):raise AssertionError("Compatible mix lost")
            app.category.set("Все");app.search.set("Мягкий бас");app.change_category()
            if app.blend is not None:raise AssertionError("Incompatible mix retained")
            if "F0 · DSP 50 мс" not in app.voice_name.get():raise AssertionError("Actual explicit voice mode not displayed")
            app.search.set("");app.quick_voice(4);app.profile_choice.current(0);app.change_profile()
            app.quick_voice(1)
            if "По тесту речи: F0" not in app.voice_name.get():raise AssertionError("Bass hint missing")
            app.tune_pitch.set(-4);app.apply_tuning()
            if "По тесту речи:" in app.voice_name.get():raise AssertionError("Stale hint on manual tuning")
            app.reset_tuning()
            if "По тесту речи: F0" not in app.voice_name.get():raise AssertionError("Hint not restored")
            app.preview_route=("",25);app.gain.set(100);app.set_gain()
            if app.gain.get()!=25 or app.settings()[-1]!=.25:raise AssertionError("Preview gain cap")
            app.preview_route=None
            app.gain.set(0);app.set_gain()
            if "0%" not in app.gain_label.get():raise AssertionError("Master gain UI failed")
            # Exercise the actual modal buttons (not a mocked Sheet).
            app.gain.set(10);app.set_gain()
            selected=[]
            original_audition=app.begin_audition
            original_wav=app.wav_test
            app.begin_audition=lambda mode:selected.append(mode)
            app.wav_test=lambda:selected.append("export")
            def click_sheet(label):
                windows=[w for w in root.winfo_children() if isinstance(w,tk.Toplevel)]
                if not windows:raise AssertionError("Voice test dialog absent")
                dialog=windows[-1]
                for button in buttons(dialog):
                    if button.cget("text")==label:
                        button.invoke();return
                raise AssertionError("Voice test action missing: "+label)
            def choose(label):
                errors=[]
                def click():
                    try:click_sheet(label)
                    except Exception as exc:
                        errors.append(exc)
                        for window in root.winfo_children():
                            if isinstance(window,tk.Toplevel):window.destroy()
                root.after(100,click)
                app.wav_test_btn.invoke()
                if errors:raise errors[0]
            for label in ("▶ Встроенная фраза","● Записать 3 секунды и прослушать","Сравнить Быстрый / Баланс","Сравнить Ultra / Быстрый","Сохранить свой WAV","Закрыть"):
                choose(label)
            if selected!=["sample","record","compare","compare_ultra","export"]:raise AssertionError("Voice test modal dispatch")
            app.category.set("Пробные");app.change_category()
            if len(app.visible_indices)!=6:raise AssertionError("Variant category")
            choose("Сравнить исходный / пробный")
            if selected[-1]!="compare_variant":raise AssertionError("Variant A/B dispatch")
            choose("Свой голос: исходный / пробный")
            if selected[-1]!="record_variant":raise AssertionError("Recorded variant A/B dispatch")
            app.search.set("Гелий");app.change_category()
            if app.visible_indices!=[55]:raise AssertionError("Helium trial filter")
            choose("Сравнить исходный / пробный")
            if selected[-1]!="compare_variant":raise AssertionError("Helium A/B dispatch")
            app.search.set("")
            app.category.set("Все");app.change_category()
            app.begin_audition=original_audition;app.wav_test=original_wav
            # Verify the packaged neural button's dispatch with a controlled
            # process stub, never launch an unrelated executable during CI.
            from unittest.mock import patch
            from pathlib import Path
            app.live=None;app.wav_job=None
            with patch.object(sys,"frozen",True,create=True),patch(__name__+".sibling_executable",return_value=Path(sys.executable)),patch.object(subprocess,"Popen") as launch:
                launch.return_value.poll.return_value=None
                app.neural_btn.invoke()
                if not launch.called or not app.neural_btn.instate(("disabled",)):raise AssertionError("Neural button dispatch")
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
