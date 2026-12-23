"""首启只在用户选择来源后导入。工作线程不操作 Tk。"""
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from zipfile import BadZipFile
import tkinter as tk
from tkinter import filedialog
import webbrowser

from library_import import AUTHOR, install
from observations import HAS_VISION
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
        self.label('白银之城 · 导入地图', TEXT, 18, True).pack_configure(pady=(0, 14))
        self.label('Gucia Library  ·  五号 / Hyperlayer', GOLD, 12, True)
        self.label('五号制作的免费全收集地图，可以对照实景找宝箱、跟着萤火虫走路线，', TEXT, 10)
        self.label('还能按街区查看漏掉的收集项。喜欢这张地图，欢迎给原项目点个 Star！', TEXT, 10)
        self.online = self.button('前往 Gucia Library 作者仓库下载地图包 ↗', self.open_author, True)
        self.online.pack(fill='x', pady=(18, 8))
        self.label('在作者仓库点 Code → Download ZIP，下载完成后回到这里导入。', TEXT, 10).pack_configure(pady=(0, 12))
        row = tk.Frame(root, bg=BG)
        row.pack(fill='x')
        self.zip = self.button('选择本地 ZIP', self.choose_zip, parent=row)
        self.folder = self.button('选择已解压文件夹', self.choose_folder, parent=row)
        self.zip.pack(side='left', fill='x', expand=True, padx=(0, 4))
        self.folder.pack(side='right', fill='x', expand=True, padx=(4, 0))
        hint = '实时读屏默认关闭。' if HAS_VISION else '自动记开箱需要 Windows 简体中文文字识别。'
        self.status = self.label('导入后可离线使用，更新地图保留进度。' + hint, DIM, 10)
        self.status.pack_configure(pady=(18, 8))
        self.status.configure(wraplength=self.online.winfo_reqwidth()+135)
        bottom = tk.Frame(root, bg=BG)
        bottom.pack(fill='x')
        link = self.button('查看原作者的素材说明 ↗', lambda: self.open_author('#数据素材与第三方组件'), parent=bottom)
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

    def open_author(self, section: str = ''):
        try:
            if webbrowser.open(AUTHOR + section):
                return
        except (OSError, webbrowser.Error):
            pass
        self.status.configure(text='请用浏览器打开 ' + AUTHOR, fg=WARN_FG)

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

    def start(self, source: Path):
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

    def worker(self, source: Path):
        try:
            result = install(source, self.dest, self.report)
        except Cancelled:
            self.queue.put(('cancel', ''))
        except BadZipFile:
            self.queue.put(('error', 'ZIP 不完整或已损坏，请重新下载作者的地图包。'))
        except PermissionError:
            self.queue.put(('error', '文件正被使用或目录不可写。请关闭其他助手窗口，检查目录权限。'))
        except Exception as exc:
            self.queue.put(('error', '导入失败，请检查地图包。' + str(exc)[:86]))
        else:
            self.queue.put(('done', result))

    def poll(self):
        if not self.queue.empty():
            # 导入很快时，一次刷新只显示最新进度。
            action, text = self.queue.get()
            while action == 'status' and not self.queue.empty():
                action, text = self.queue.get()
            if action == 'status':
                if not self.cancel.is_set():
                    self.status.configure(text=text)
                self.root.after(80, self.poll)
                return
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
