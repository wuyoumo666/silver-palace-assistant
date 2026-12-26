"""首启只在用户选择来源后导入。工作线程不操作 Tk。"""
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from zipfile import BadZipFile, ZipFile
import time
import tkinter as tk
from tkinter import filedialog
import webbrowser
import win32api as api
import win32con as wc
import win32gui as gui

from library_import import AUTHOR, install, Pack, MB
from ui_font import FAMILY
from gamepad import START_HINT
from theme import BG, TEXT, GOLD, DIM, TILE, INK, WARN_FG, GOLD_BG

ZIP_PATH = '/releases/latest'


def downloads_dir() -> Path:
    # 系统下载文件夹可能移到其他盘或 OneDrive。
    import ctypes as ct
    from uuid import UUID
    folder = ct.c_wchar_p()
    key = UUID('374DE290-123F-4565-9164-39C4925E467B').bytes_le
    if ct.windll.shell32.SHGetKnownFolderPath(key,0,None,ct.byref(folder))==0:
        try:
            return Path(folder.value)
        finally:
            ct.windll.ole32.CoTaskMemFree(folder)
    return Path.home()/'Downloads'


def recent_map(folder: Path) -> Path | None:
    cutoff = time.time()-7*86400
    choices = []
    for path in folder.glob('gucia-library*.zip'):
        try:
            st = path.stat()
            if st.st_mtime>=cutoff and 0<st.st_size<=512*MB and path.is_file() and not path.is_symlink():
                choices.append((st.st_mtime,path))
        except OSError:
            continue
    for _,path in sorted(choices,reverse=True):
        try:
            with ZipFile(path) as zipfile:
                pack = Pack(path,zipfile)
                required = ('data.js','indoor-data.js','i18n-data.js','surface-routes.js','assets/map.webp')
                if not all(zipfile.getinfo(pack.prefix+n).file_size>0 for n in required):
                    continue
                markers = pack.data('data','const markersData')
                scenes = pack.data('indoor-data','window.INDOOR')['scenes']
                images = [m['image'] for m in markers if m.get('image')]
                images.extend(p['img'] for scene in scenes for p in scene['floors']+scene['entries'])
                if markers and scenes and all(zipfile.getinfo(pack.prefix+n.removeprefix('./')).file_size for n in images):
                    return path
        except (OSError,ValueError,BadZipFile,KeyError,AttributeError,TypeError,RuntimeError,EOFError):
            continue
    return None


class Cancelled(Exception):
    pass


class Setup:
    def __init__(self, root: tk.Tk | tk.Toplevel, destination: Path, auto_scan: bool = True, before_import=None):
        self.before_import = before_import
        self.updating = isinstance(root,tk.Toplevel)
        self.root, self.dest = root, destination
        self.running = self.success = self.searching = False
        self.candidate = None
        self.queue = SimpleQueue()
        self.cancel = Event()
        root.title('寻宝雷达  ·  地图资源')
        root.configure(bg=BG, padx=30, pady=24)
        root.resizable(False, False)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<Escape>', lambda _: self.close())
        title = '更新地图包' if self.updating else '导入地图'
        self.label('白银之城 · '+title, TEXT, 18, True).pack_configure(pady=(0, 10))
        self.label('独立第三方开源工具  ·  与 Gucia Library 无合作、授权或推荐关系', GOLD, 10, True)
        self.label('本工具仅作本机文件读取，不含地图与实景图；使用外部地图包请自行遵守原作者许可。', DIM, 9)
        self.online = self.button('1    前往 Gucia Library 发布页（去原页下载） ↗',
                                  lambda: self.open_author(ZIP_PATH), True)
        self.online.pack(fill='x', pady=(14, 6))
        self.label('打开网页后点「离线玩家包 / Offline ZIP」，或拉到底部 Assets 下载 Gucia-Library-v*-Web.zip', TEXT, 9, True)
        self.label('提示：只下 Web.zip（不要选 .apk 或 .sha256）。已有地图包可直接进行第 2 步。', DIM, 9)
        self.drop = self.button('2    把地图 ZIP 拖到这里  ·  推荐\n无需解压，松开即导入', self.choose_zip)
        self.drop.configure(font=(FAMILY,12,'bold'),pady=18,fg=GOLD,bg=GOLD_BG,
                            highlightbackground=GOLD,highlightthickness=1)
        self.drop.pack(fill='x',pady=(14,10))
        self.quick = self.button('',lambda: self.start(self.candidate),True)
        self.row = row = tk.Frame(root, bg=BG)
        row.pack(fill='x')
        self.zip = self.button('选择本地 ZIP', self.choose_zip, parent=row)
        self.folder = self.button('选择已解压文件夹', self.choose_folder, parent=row)
        self.zip.pack(side='left', fill='x', expand=True, padx=(0, 4))
        self.folder.pack(side='right', fill='x', expand=True, padx=(4, 0))
        self.status = self.label('更新保留进度，导入后助手将重开。' if self.updating else '也可直接拖入已解压的地图文件夹。', DIM, 10)
        if not (destination.parent/'library-user'/'controls.json').exists():
            self.label(START_HINT, GOLD, 10, True)
        self.status.pack_configure(pady=(18, 8))
        self.status.configure(wraplength=self.drop.winfo_reqwidth()+120)
        bottom = tk.Frame(root, bg=BG)
        bottom.pack(fill='x')
        for text,section in [('作者主页 ↗',''),('素材说明 ↗','#数据素材与第三方组件')]:
            link = self.button(text,lambda s=section:self.open_author(s),parent=bottom)
            link.configure(bg=BG,fg=GOLD,padx=0)
            link.pack(side='left',padx=(0,16))
        self.close_text = '返回' if self.updating else '退出'
        self.exit = self.button(self.close_text, self.close, parent=bottom)
        self.exit.pack(side='right')
        root.update_idletasks()
        try:
            self.enable_drop()
        except gui.error:
            self.drop.configure(text='2    点击选择地图 ZIP')
            self.status.configure(text='当前窗口无法接收拖放，请点击选择地图包。',fg=WARN_FG)
        if auto_scan:
            root.bind('<FocusIn>',self.scan)
            root.after_idle(self.scan)

    def enable_drop(self):
        # 接收顶层窗口的文件投放，子控件上的投放也由同一窗口处理。
        hwnd = gui.GetParent(self.root.winfo_id()) or self.root.winfo_id()

        def window_proc(handle, msg, wp, lp):
            if msg==wc.WM_DROPFILES:
                try:
                    name = api.DragQueryFile(wp,0) if api.DragQueryFile(wp,-1)==1 else None
                finally:
                    api.DragFinish(wp)
                if not self.running and not self.success:
                    self.root.after_idle(self.dropped,name)
                return 0
            return gui.CallWindowProc(previous,handle,msg,wp,lp)

        previous = gui.SetWindowLong(hwnd,wc.GWL_WNDPROC,window_proc)
        gui.DragAcceptFiles(hwnd,True)

    def dropped(self, name: str | None):
        if self.running or self.success:
            return
        if not name:
            self.status.configure(text='一次请只拖入一个地图 ZIP 或文件夹。',fg=WARN_FG)
            return
        path = Path(name)
        if not path.is_dir() and (path.suffix.lower()!='.zip' or not path.is_file()):
            self.status.configure(text='请等下载完成，拖入地图 ZIP 或已解压的地图文件夹。',fg=WARN_FG)
            return
        self.start(path)

    def scan(self, event=None):
        if self.running or self.success or self.searching or (event and event.widget!=self.root):
            return
        self.searching = True
        result = SimpleQueue()
        def find():
            try:
                candidate = recent_map(downloads_dir())
            except Exception:
                candidate = None
            result.put(candidate)
        def finish():
            if result.empty():
                self.root.after(100,finish)
                return
            self.searching = False
            self.candidate = result.get()
            if self.running or self.success:
                return
            if self.candidate:
                self.quick.configure(text='检测到刚下载的地图包，点击导入\n'+self.candidate.name[:55])
                self.quick.pack(before=self.row,fill='x',pady=(0,8))
            else:
                self.quick.pack_forget()
        Thread(target=find,daemon=True).start()
        self.root.after(80,finish)

    def label(self, text, color, size, bold=False):
        widget = tk.Label(self.root, text=text, fg=color, bg=BG, justify='left',
                          font=(FAMILY, size, 'bold' if bold else 'normal'))
        widget.pack(anchor='w')
        return widget

    def button(self, title, action, primary=False, parent=None):
        return tk.Button(parent or self.root, text=title, command=action, cursor='hand2',
                         bg=GOLD if primary else TILE, fg=INK if primary else TEXT,
                         activebackground=TEXT, activeforeground=INK, relief='flat', bd=0,
                         padx=14, pady=9, font=(FAMILY, 10, 'bold' if primary else 'normal'))

    def open_author(self, section: str = ''):
        try:
            if webbrowser.open(AUTHOR + section):
                if section==ZIP_PATH:
                    self.status.configure(text='已打开发布页：点「离线玩家包 / Offline ZIP」或底部 Web.zip 下载；下完切回窗口会自动检测，也可直接拖进来。',fg=GOLD)
                return
        except (OSError, webbrowser.Error):
            pass
        address = AUTHOR + section
        self.status.configure(text='浏览器未打开，请手动访问 '+address, fg=WARN_FG)
        if section==ZIP_PATH:
            self.online.configure(text='复制发布页链接',command=self.copy_download)

    def copy_download(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(AUTHOR+ZIP_PATH)
        self.status.configure(text='发布页链接已复制，请在浏览器打开后下载 Web.zip。',fg=GOLD)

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
        if self.success:
            self.root.destroy()
        elif self.running:
            self.cancel.set()
            self.exit.configure(state='disabled')
            self.status.configure(text='正在取消，请稍候…')
        else:
            self.root.destroy()

    def start(self, source: Path):
        if self.running or self.success or not source:
            return
        if self.before_import:
            self.before_import()
            self.before_import = None
        self.quick.pack_forget()
        self.running = True
        for button in (self.online, self.drop, self.zip, self.folder):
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
            # 一次刷新只显示最新进度。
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
                self.exit.configure(text=self.close_text, state='normal')
                for button in (self.online, self.drop, self.zip, self.folder):
                    button.configure(state='normal')
            return
        self.root.after(80, self.poll)


def prepare(destination: Path, source: Path | None, parent=None, before_import=None) -> bool:
    root = tk.Toplevel(parent) if parent else tk.Tk()
    ui = Setup(root, destination,auto_scan=source is None,before_import=before_import)
    if source:
        root.after(50, ui.start, source)
    if parent:
        root.grab_set()
        parent.wait_window(root)
    else:
        root.mainloop()
    return ui.success
