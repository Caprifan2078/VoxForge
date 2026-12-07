"""Standalone Russian control lab. No microphone, speaker or Windows registration."""
import tkinter as tk
from tkinter import ttk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from control_client import Client

PRESETS = {"Глубокий бас": (-50,-30,0,0), "Светлый голос": (40,20,0,0),
           "Робот": (-20,-10,0,1), "Рация": (0,0,0,2), "Призрак": (-30,-40,0,6)}

class Panel:
    def __init__(self, root, folder):
        self.root = root
        self.folder = folder
        self.client = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.closing = False
        root.title("VoxForge — лаборатория APO")
        root.minsize(460, 300)
        frame = ttk.Frame(root, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Проверка управления голосом", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Только синтетический сигнал. Микрофон не используется.\nЭто не режим Discord.", wraplength=430).pack(anchor="w", pady=8)
        self.voice = tk.StringVar(value=next(iter(PRESETS)))
        self.select = ttk.Combobox(frame, textvariable=self.voice, values=list(PRESETS), state="readonly")
        self.select.pack(fill="x")
        self.status = tk.StringVar(value="Не подключено")
        self.buttons = []
        for label, fn in (("Подключить тестовый компонент", self.connect),
                          ("Применить голос и проверить", self.apply),
                          ("Остановить обработку", self.stop)):
            btn = ttk.Button(frame, text=label, command=fn)
            btn.pack(fill="x", pady=3)
            self.buttons.append(btn)
        ttk.Label(frame, textvariable=self.status, wraplength=430).pack(anchor="w", pady=10)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def submit(self, fn):
        if self.busy or self.closing:
            return
        self.busy = True
        for b in self.buttons:
            b.configure(state="disabled")
        job = self.pool.submit(fn)
        def poll():
            if not job.done():
                self.root.after(40, poll)
                return
            self.busy = False
            try:
                self.status.set(job.result())
            except Exception as exc:
                self.status.set("Ошибка: " + str(exc))
            if self.closing:
                self.finish_close()
            else:
                for b in self.buttons:
                    b.configure(state="normal")
        self.root.after(40, poll)

    def connect(self):
        def work():
            if self.client:
                self.client.close()
            self.client = Client(self.folder).open()
            self.client.measure()
            return "Подключено. Обработка выключена."
        self.submit(work)

    def apply(self):
        params = PRESETS[self.voice.get()]
        def work():
            c = self.client
            if not c or c.closed:
                raise RuntimeError("Сначала подключите компонент")
            if c.armed:
                c.set_voice(*params)
            else:
                c.arm(*params)
            energy, _ = c.measure(100)
            if energy <= 0:
                c.close()
                raise RuntimeError("Нет обработанного сигнала")
            return f"Тест пройден · энергия сигнала {energy:.2f}"
        self.submit(work)

    def stop(self):
        def work():
            if not self.client or self.client.closed:
                return "Не подключено"
            self.client.stop()
            self.client.measure()
            return "Обработка остановлена. Тестовый выход — тишина."
        self.submit(work)

    def close(self):
        self.closing = True
        if not self.busy:
            self.finish_close()

    def finish_close(self):
        job = self.pool.submit(lambda: self.client.close() if self.client else None)
        def poll():
            if not job.done():
                self.root.after(40, poll)
                return
            self.pool.shutdown(wait=False)
            self.root.destroy()
        self.root.after(40, poll)

if __name__ == "__main__":
    root = tk.Tk()
    Panel(root, Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent)
    root.mainloop()
