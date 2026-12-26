"""手柄和键鼠分开保存，未绑定的键位不会触发快捷操作。"""
import ctypes
import json
from pathlib import Path

BUTTONS = {
    'LB':0x0100, 'RB':0x0200, 'LT':0x10000, 'RT':0x20000,
    'View':0x0020, 'Menu':0x0010, 'L3':0x0040, 'R3':0x0080,
    '↑':0x0001, '↓':0x0002, '←':0x0004, '→':0x0008,
    'A':0x1000, 'B':0x2000, 'X':0x4000, 'Y':0x8000,
}
ACTIONS = {'map':'小地图', 'detail':'查看攻略', 'skip':'换一个目标',
           'view':'切换显示', 'mark':'标记当前目标', 'undo':'撤销上次记录',
           'recover':'补记刚才宝箱', 'menu':'菜单 / 回游戏'}
MODES = ('精简','仅箭头','完整面板')
DEFAULT = {key:0x300 | BUTTONS[btn] for key,btn in zip(ACTIONS,('X','↑','Y','↓','A','B'))}
DEFAULT['recover'] = DEFAULT['menu'] = 0
KEYBOARD = dict(map=118, menu=119, mark=120, undo=0x200|120, detail=121, skip=122,
                view=0x100|ord('H'), recover=0)
START_HINT = 'F8 菜单 · F7 地图 · 长按 F9 标记已收'
HOLD = 1.0
MOUSE = {4:'中键',5:'侧键后退',6:'侧键前进'}
KEYS = {**{i:chr(i) for i in (*range(48,58),*range(65,91))},
        **{111+i:f'F{i}' for i in range(1,13)},
        **{96+i:f'Num{i}' for i in range(10)},
        33:'PgUp',34:'PgDn',35:'End',36:'Home',45:'Ins',46:'Del',192:'`'}
MODS = {2:(17,'Ctrl'),1:(18,'Alt'),4:(16,'Shift')}


def key_name(code:int) -> str:
    key = code&255
    if not key:
        return '未绑定'
    names = [name for flag,(_,name) in MODS.items() if (code>>8)&flag]
    return '+'.join(names+[MOUSE.get(key) or KEYS[key]])



def describe(mask:int) -> str:
    return ' + '.join(k for k,v in BUTTONS.items() if mask&v) or '未绑定'


def valid(mask:int) -> bool:
    return (type(mask) is int and mask>0 and not mask & ~sum(BUTTONS.values())
            and 2<=mask.bit_count()<=4 and mask&3!=3 and mask&12!=12)


class XInput:
    def __init__(self):
        self.port = None
        self.buf = ctypes.create_string_buffer(16)
        self.get = None
        try:
            self.get = ctypes.WinDLL('xinput1_4.dll').XInputGetState
            self.get.argtypes = (ctypes.c_uint32,ctypes.c_void_p)
            self.get.restype = ctypes.c_uint32
        except (OSError,AttributeError):
            pass

    def read(self) -> int|None:
        if not self.get:
            return None
        for i in ([self.port] if self.port is not None else range(4)):
            if self.get(i,self.buf)==0:
                self.port = i
                state = self.buf.raw
                mask = int.from_bytes(state[4:6],'little') & 0xf3ff
                if state[6]>=170:
                    mask |= BUTTONS['LT']
                if state[7]>=170:
                    mask |= BUTTONS['RT']
                return mask
        self.port = None
        return None


class Controls:
    def __init__(self,path:Path):
        self.path = path
        self.device = XInput()
        self.enabled = True
        self.mode = '精简'
        self.keys = DEFAULT.copy()
        self.bindings = {kind:dict.fromkeys(ACTIONS,0) for kind in ('键盘','鼠标')}
        self.desktop = True
        self.ocr = 'Windows'
        self.chests = self.region = True
        self.motion_predict = True
        self.guide_done = False
        self.hud_lock = False
        self.hud_scale = 1.0
        self.hud_alpha = 1.0
        self.theme = 'dark'
        self.position: tuple[float,float] | str | None = None
        self.listening = None
        self.edit = self.mask = None
        self.message = ''
        self.reset()
        if path.exists():
            self.load()
        else:
            self.bindings['键盘'].update(KEYBOARD)

    def load(self):
        try:
            data = json.loads(self.path.read_text('utf8'))
            keys = data['keys']
            keys.setdefault('menu',0)
            keys.setdefault('recover',0)
            if (keys.keys()==ACTIONS.keys() and
                    all(m==0 or valid(m) for m in keys.values())):
                self.keys = keys
            if data.get('ocr') in ('ONNX','Windows'):
                self.ocr = data['ocr']
            self.desktop = data.get('desktop') is not False
            self.chests = data.get('chests') is not False
            self.region = data.get('region') is not False
            self.motion_predict = data.get('motion_predict') is not False
            self.guide_done = bool(data.get('guide_done', False))
            self.hud_lock = bool(data.get('hud_lock', False))
            raw_scale = data.get('hud_scale', 1.0)
            if isinstance(raw_scale, (int, float)) and not isinstance(raw_scale, bool):
                self.hud_scale = round(max(0.8, min(1.3, float(raw_scale))), 2)
            raw_alpha = data.get('hud_alpha', 1.0)
            if isinstance(raw_alpha, (int, float)) and not isinstance(raw_alpha, bool):
                self.hud_alpha = round(max(0.55, min(1.0, float(raw_alpha))), 2)
            if data.get('theme') in ('light','dark'):
                self.theme = data['theme']
            pos = data.get('position')
            if pos=='left':
                self.position = pos
            elif isinstance(pos,list) and len(pos)==2 and all(type(v) in (float,int) and 0<=v<=1 for v in pos):
                self.position = tuple(pos)
            for table in self.bindings.values():
                table.update(dict.fromkeys(ACTIONS,0))
            for kind,allowed in (('键盘',KEYS),('鼠标',MOUSE)):
                table = self.bindings[kind]
                for action in ACTIONS:
                    code = data.get('bindings',{}).get(kind,{}).get(action,0)
                    if type(code) is int and 0<code<2048 and code&255 in allowed and code not in table.values():
                        table[action] = code
            if data.get('mode') in MODES:
                self.mode = data['mode']
            self.enabled = data.get('enabled') is not False
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            self.message = '手柄配置无法读取，已使用默认键位'

    def save(self):
        tmp = self.path.with_suffix('.tmp')
        data = dict(keys=self.keys,mode=self.mode,enabled=self.enabled,
                    desktop=self.desktop,ocr=self.ocr,bindings=self.bindings,chests=self.chests,
                    region=self.region,motion_predict=self.motion_predict,guide_done=self.guide_done,
                    hud_lock=self.hud_lock,hud_scale=self.hud_scale,hud_alpha=self.hud_alpha,
                    position=self.position,theme=self.theme)
        try:
            tmp.write_text(json.dumps(data,ensure_ascii=False),'utf8')
            tmp.replace(self.path)
        except OSError:
            self.message = '配置保存失败，本次设置仍可用'
        self.reset()

    def reset(self):
        # 刚接入、切回游戏、松开部分键时，都要先回到空闲状态。
        self.ready = False
        self.action = self.target = None
        self.started = 0.
        self.peak = 0

    def record(self,action:str|None):
        self.listening = None
        self.edit = action
        self.message = ''
        self.reset()
        self.ready = self.mask==0

    def bind_key(self,kind:str,action:str,code:int):
        table = self.bindings[kind]
        other = next((a for a,v in table.items() if code and v==code and a!=action),None)
        if other:
            self.message = '已用于「'+ACTIONS[other]+'」，请换一个键'
            return
        self.record(None)
        table[action] = code
        self.message = ACTIONS[action]+('已更新' if code else '已解除绑定')
        self.save()

    def assign(self,key:str,mask:int):
        if mask and not valid(mask):
            self.message = '请同时按住 2 至 4 个按键，再一起松开'
            return
        conflict = next((k for k,m in self.keys.items() if k!=key and mask and m
                         and (mask&m) in (m,mask)),None)
        if conflict:
            self.message = '与「'+ACTIONS[conflict]+'」冲突，请换一组'
            return
        self.record(None)
        self.keys[key] = mask
        self.message = ACTIONS[key]+('已更新' if mask else '已解除绑定')
        self.save()

    def listen(self,mask:int|None):
        self.mask = mask
        if mask is None:
            self.reset()
        elif not mask:
            if self.edit and self.peak:
                self.assign(self.edit,self.peak)
            self.peak = 0
            self.ready = True
        elif self.edit and self.ready and mask.bit_count()>self.peak.bit_count():
            self.peak = mask
            self.message = ''

    def feed(self,mask:int|None,now:float,first:int|None,last:int|None,recent:int|None=None) -> str|None:
        if not self.enabled or mask is None or self.edit:
            self.reset()
            return None
        if not mask:
            self.reset()
            self.ready = True
            return None
        if not self.ready:
            return None
        if self.action is None:
            action = next((k for k,m in self.keys.items() if m==mask),None)
            if not action:
                if not any(mask&m==mask for m in self.keys.values()):
                    self.reset()
                return None
            self.action = action
            self.target = recent if action=='recover' else last if action=='undo' else first
            self.started = now
        action = self.action
        target = recent if action=='recover' else last if action=='undo' else first
        hold = action in ('mark','undo','recover')
        if mask!=self.keys[action] or (hold and self.target!=target):
            self.reset()
            return None
        if hold and now-self.started<HOLD:
            return None
        self.reset()
        return action
