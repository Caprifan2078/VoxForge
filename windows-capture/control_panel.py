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
    def __init__(self, root, folder, client_factory=Client):
        self.root = root
        self.folder = folder
        self.client = None
        self.client_factory = client_factory
        self.finishing = False
        self.connected = False
        self.armed = False
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.closing = False
        root.title("VoxForge — лаборатория APO")
        root.minsize(460, 340)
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
        self.sync_buttons()

    def sync_buttons(self):
        enabled = not self.busy and not self.closing
        for button, allowed in zip(self.buttons, (True, self.connected, self.connected and self.armed)):
            button.configure(state="normal" if enabled and allowed else "disabled")
        self.select.configure(state="readonly" if enabled else "disabled")

    def submit(self, fn):
        if self.busy or self.closing:
            return
        self.busy = True
        self.sync_buttons()
        self.status.set("Проверка…")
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
            self.connected = bool(self.client and not self.client.closed)
            self.armed = bool(self.connected and self.client.armed)
            self.sync_buttons()
            if self.closing:
                self.finish_close()
        self.root.after(40, poll)

    def connect(self):
        def work():
            if self.client:
                self.client.close()
            self.client = self.client_factory(self.folder)
            try:
                self.client.open()
                self.client.measure()
            except Exception:
                self.client.close()
                raise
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
        if self.closing:
            return
        self.closing = True
        self.sync_buttons()
        if not self.busy:
            self.finish_close()

    def finish_close(self):
        if self.finishing:
            return
        self.finishing = True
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
