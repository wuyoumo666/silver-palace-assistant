"""首启只在用户选择来源后导入。工作线程不操作 Tk。"""
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from urllib.error import URLError
from zipfile import BadZipFile
import tkinter as tk
from tkinter import filedialog
import webbrowser

from library_import import AUTHOR, install
from observations import HAS_TEMPLATES
from theme import BG, TEXT, GOLD, DIM, TILE, INK, WARN_FG


class Cancelled(Exception):
    pass


class Setup:
    def __init__(self, root: tk.Tk, destination: Path):
        self.root, self.dest = root, destination
        self.running = self.success = False
        self.queue = SimpleQueue()
        self.cancel = Event()
        root.title('寻宝雷达  ·  地图资源')
        root.configure(bg=BG, padx=30, pady=24)
        root.resizable(False, False)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<Escape>', lambda _: self.close())
        self.label('GUCIA LIBRARY    /    HYPERLAYER', GOLD, 9)
        self.label('导入白银城地图', TEXT, 18, True).pack_configure(pady=(6, 8))
        self.label('底图、点位和实景图将保存在本机。导入后可离线使用。', TEXT, 10)
        hint = '已加载本机开箱模板，启用识别后自动校准。' if HAS_TEMPLATES else '无模板时用中文识别记开箱，不推测旧箱。'
        self.label(hint + '实时读屏默认关闭。', DIM, 10)
        self.online = self.button('从作者 GitHub 下载并导入', lambda: self.start(None), True)
        self.online.pack(fill='x', pady=(22, 8))
        row = tk.Frame(root, bg=BG)
        row.pack(fill='x')
        self.zip = self.button('选择本地 ZIP', self.choose_zip, parent=row)
        self.folder = self.button('选择已解压文件夹', self.choose_folder, parent=row)
        self.zip.pack(side='left', fill='x', expand=True, padx=(0, 4))
        self.folder.pack(side='right', fill='x', expand=True, padx=(4, 0))
        self.status = self.label('下载约 175 MB，也可选择作者的完整玩家包。', DIM, 10)
        self.status.pack_configure(pady=(18, 8))
        self.status.configure(wraplength=self.online.winfo_reqwidth()+135)
        bottom = tk.Frame(root, bg=BG)
        bottom.pack(fill='x')
        link = self.button('查看作者与授权说明 ↗', lambda: webbrowser.open(AUTHOR), parent=bottom)
        link.configure(bg=BG, fg=GOLD, padx=0)
        link.pack(side='left')
        self.exit = self.button('退出', self.close, parent=bottom)
        self.exit.pack(side='right')

    def label(self, text, color, size, bold=False):
        widget = tk.Label(self.root, text=text, fg=color, bg=BG, justify='left',
                          font=('Microsoft YaHei UI', size, 'bold' if bold else 'normal'))
        widget.pack(anchor='w')
        return widget

    def button(self, title, action, primary=False, parent=None):
        return tk.Button(parent or self.root, text=title, command=action, cursor='hand2',
                         bg=GOLD if primary else TILE, fg=INK if primary else TEXT,
                         activebackground=TEXT, activeforeground=INK, relief='flat', bd=0,
                         padx=14, pady=9, font=('Microsoft YaHei UI', 10, 'bold' if primary else 'normal'))

    def choose_zip(self):
        name = filedialog.askopenfilename(parent=self.root, title='选择 Gucia Library 完整地图包',
                                          filetypes=[('地图压缩包', '*.zip')])
        if name:
            self.start(Path(name))

    def choose_folder(self):
        name = filedialog.askdirectory(parent=self.root, title='选择包含 data.js 和 assets 的文件夹')
        if name:
            self.start(Path(name))

    def close(self):
        if self.running:
            self.cancel.set()
            self.exit.configure(state='disabled')
            self.status.configure(text='正在取消，请稍候…')
        else:
            self.root.destroy()

    def start(self, source: Path | None):
        if self.running:
            return
        self.running = True
        for button in (self.online, self.zip, self.folder):
            button.configure(state='disabled')
        self.exit.configure(text='取消')
        self.status.configure(text='正在准备…', fg=GOLD)
        Thread(target=self.worker, args=(source,), daemon=True).start()
        self.root.after(80, self.poll)

    def report(self, text: str):
        if self.cancel.is_set():
            raise Cancelled
        self.queue.put(('status', text))

    def worker(self, source: Path | None):
        try:
            result = install(source, self.dest, self.report)
        except Cancelled:
            self.queue.put(('cancel', ''))
        except (URLError, TimeoutError):
            self.queue.put(('error', '连接 GitHub 失败。可从作者页下载 ZIP 后选择本地导入。'))
        except BadZipFile:
            self.queue.put(('error', 'ZIP 不完整或已损坏，请重新下载作者的地图包。'))
        except PermissionError:
            self.queue.put(('error', '文件正被使用或目录不可写。请关闭其他助手窗口，检查目录权限。'))
        except Exception as exc:
            self.queue.put(('error', '导入失败，请检查地图包。' + str(exc)[:86]))
        else:
            self.queue.put(('done', result))

    def poll(self):
        while not self.queue.empty():
            action, text = self.queue.get()
            if action == 'status':
                if not self.cancel.is_set():
                    self.status.configure(text=text)
                continue
            self.running = False
            if action == 'cancel':
                self.root.destroy()
            elif action == 'done':
                self.success = True
                self.status.configure(text=text + '\n导入成功，正在启动寻宝雷达。', fg=GOLD)
                self.exit.configure(state='disabled')
                self.root.after(1200, self.root.destroy)
            else:
                self.cancel.clear()
                self.status.configure(text=text, fg=WARN_FG)
                self.exit.configure(text='退出', state='normal')
                for button in (self.online, self.zip, self.folder):
                    button.configure(state='normal')
            return
        self.root.after(80, self.poll)


def prepare(destination: Path, source: Path | None) -> bool:
    root = tk.Tk()
    ui = Setup(root, destination)
    if source:
        root.after(50, ui.start, source)
    root.mainloop()
    return ui.success
