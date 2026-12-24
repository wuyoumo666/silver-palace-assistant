# 白银之城 · 寻宝雷达

在游戏里跟着灵动岛找宝箱，用**键鼠或手柄**看路线、查解谜和任务攻略。助手会根据屏幕提示自动记录开箱、开锁和任务完成情况。

<p align="center">
  <img src="docs/island-gamepad.png" width="460" alt="灵动岛显示金融区精工宝箱方向和约 22 米距离，下方展开关闭故障电网的三个步骤和手柄按键提示">
</p>

## 三步开始寻宝

1. **解压运行**　[下载寻宝雷达 v0.2.0 免安装版（Windows x64，70 MB）](https://github.com/wuyoumo666/silver-palace-assistant/releases/download/v0.2.0/SilverPalaceAssistant-v0.2.0-Windows-x64.zip)。把助手 ZIP 全部解压，双击 `寻宝雷达.exe`，保留旁边的 `_internal` 文件夹。
2. **拖入地图**　点助手里的「直接下载 Gucia Library 地图 ZIP」，或[点这里下载作者的原包](https://github.com/Mercynuonuo/gucia-library-map/archive/refs/heads/main.zip)。下载完成后，从「下载」文件夹把 **地图 ZIP 拖进助手窗口**，松开即可导入。地图包不用解压。
3. **开始指路**　打开游戏，阅读风险提示后点「开启识别」，切回游戏露出左上角小地图。新用户默认 **F8 菜单 · F7 地图 · 长按 F9 标记已收**。老用户沿用原来的键位。

> **下载安全**　个人发行包未签名。若 Windows 提示「已保护你的电脑」，先核对来源和校验值。可用 7-Zip 的 CRC SHA → SHA-256 对照[此版本的校验值](https://github.com/wuyoumo666/silver-palace-assistant/releases/download/v0.2.0/SilverPalaceAssistant-v0.2.0-Windows-x64.zip.sha256.txt)。来源不明或数值不符请勿运行。
>
> **账号风险**　实时识别默认关闭。助手只在本机处理前台游戏的局部画面，不读写游戏内存、不代操作。官方未明确许可此用途，存在封号风险。请先阅读[公平运营声明](https://silverpalace.leyuansu.com/zh-cn/newsDetail?id=25)，也可只用离线地图和攻略。

感谢 **五号（Hyperlayer）** 的 [Gucia Library](https://gucia-library.pages.dev/)。原版地图提供实景对照、萤火虫引路和分区查漏，欢迎去[作者仓库点个 Star](https://github.com/Mercynuonuo/gucia-library-map)。地图由玩家自行导入。

本工具由玩家独立制作，与游戏官方和地图作者无隶属关系。助手源码采用 [MIT 许可](LICENSE)，游戏、地图和第三方组件各自保留原有权利。使用前请自行判断风险。

<details>
<summary>详细功能与按键说明</summary>

### 边玩边用

键鼠和 XInput 手柄可同时用。下表的手柄操作都要先按住 **LB + RB**，完成后松开整组。在「快捷键设置」里可以改键，鼠标中键、侧键和补记键默认留空。

| 操作 | 键盘 | 手柄再按 |
| --- | --- | --- |
| 附近地图 | F7 | X |
| 菜单 / 回游戏 | F8 | 自行绑定整组 |
| 标记当前目标已收 | 长按 F9 一秒 | 长按 A 一秒 |
| 撤销上次记录 | 长按 Ctrl + F9 一秒 | 长按 B 一秒 |
| 查看攻略 | F10 | 十字键 ↑ |
| 换一个目标，不记已收 | F11 | Y |
| 切换悬浮显示 | Alt + H | 十字键 ↓ |

在菜单里用方向键移动，Enter 或 A 确认，Esc 或 B 返回。部分笔记本需要同时按 Fn 才能使用功能键。游戏也可能响应相同按键，遇到冲突请改键。

- 点「展开菜单 → 筛选目标 → 街区任务」，勾选「差事」或「轶闻」并应用筛选。开启识别后，在游戏里追踪任务即可。灵动岛会在识别到新任务或新步骤时展开攻略，8 秒后收起。按「查看攻略」可以重看。只识别到任务名时显示步骤列表，不猜进度。
- 关闭实时识别后，可从「更多设置」打开「离线地图」手选起点，或进「离线任务簿」查接取条件和步骤。
- 在「悬浮窗显示与样式」里可切换指引样式与配色，分别开关宝箱探查、区域名和常驻方向指引。实时识别每次启动默认关闭，启用前请阅读[使用说明](outputs/寻宝雷达使用说明.txt)中的账号风险。
- 拖动悬浮栏可以调整位置。拖至小地图左侧会吸附为竖栏，点击减号可最小化到任务栏。
- 「菜单 / 回游戏」可直接绑定鼠标侧键。开启实时识别后，按一次打开菜单，再按一次返回游戏。单绑侧键时，按住 Shift 冲刺也可以切换。若专门为 Shift 加同一按键设置了其他操作，则优先执行该组合。

### 寻宝指引

- 「规划路线」会连续补足最多 12 站。走偏并靠近其他目标时会就近重排，手动指定的首站优先。「距离最近」在两个目标相差约 3 米以内时保留当前目标，减少来回切换。
- 精简模式下，稳定进入另一个地表区域后，悬浮栏会短暂显示该区未确认的普通宝箱、差事和轶闻数量。疑似已开仍计入未确认。开箱、密码和近距离指引优先。
- 靠近目标会弹实景图。收起后若在附近移动约 12 秒仍没明显靠近，会再显示一次详情。地下模式按入口距离显示入口照片和目标楼层。地表高度相对于上个参照点，无法从小地图判断玩家所在楼层。
- 地表宝箱优先核对右侧新奖励。吸引开箱后边走边领奖、定位短暂变弱，或第一行奖励弹出时交互提示还没消失，助手会继续核对后续奖励。只有路过、未捕捉到开箱线索或分不清同档邻箱时，无法快捷补记。
- 地图包提供地表与室内地图、点位、入口、实景图、区域边界、相对高度和部分攻略。内容以导入版本为准。旧版本地额外收录的点位不随仓库发布。
- **主街指路**　首次规划较远的地表路线时，助手用导入的底图校准内置的主街参考线。地图不匹配、目标远离道路或绕行太远时给出直线方向。参考线不保证小巷、楼梯和屋顶能直接通行。
- **任务攻略**　按编号和名称匹配 22 个差事、17 个轶闻，提供 129 步简明指引和 20 条解题提示。任务更名或暂未收录时保留地图包说明。步骤匹配需要能读到任务名和明确的目标文字。

更多操作见[完整使用说明](outputs/寻宝雷达使用说明.txt)。

</details>

<details>
<summary>常见问题排查（黑屏、HDR、识别异常、找回误记）</summary>

**更新助手或地图**　从[版本发布页](https://github.com/wuyoumo666/silver-palace-assistant/releases)获取更新。退出旧版，把新版助手解压到新文件夹。更新地图点「更多设置 → 更新地图包」，把新版地图 ZIP 拖进窗口。导入成功后助手会重开，同一套 Library 存档的进度和按键会保留，请重新开启识别。更新前可在「更多设置」导出进度备份。

**下载或拖放不方便**　若下载没开始，打开[作者主页](https://github.com/Mercynuonuo/gucia-library-map)，点 Code → Download ZIP。下载完成后切回助手，可点检测到的地图包，或手动选择本地 ZIP、已解压的地图文件夹。请勿拖入助手自己的压缩包。自动检测只查系统「下载」目录最近七天、文件名以 `gucia-library-map` 开头的 ZIP，不会自动安装。

**连续黑屏或曝光异常**　先露出左上角小地图，尝试切到无边框全屏。画面仍发白时，可临时关闭 Windows HDR 对照。恢复正常后助手会继续定位。若只是切出游戏，显示「等待游戏」属于正常情况。

**看不到自动记录**　游戏文字请用简体中文。默认用内置离线识别，无需安装语言包。如果游戏卡顿，在「更多设置」点「内置识别优先」切换到 Windows 识别，再点可切回。选择自动保存。任一引擎不可用时会自动试用另一种。如果两种方式都不可用，请完整解压发行包。小地图定位和手动标记仍可用。

**漏记或误记**　助手无法追溯账号历史。在「更多设置 → 记录与恢复」核对编号，点「找回」可让误记的目标重新出现。

- **开完跑远了还没记上**，在「快捷键设置」给「补记刚才宝箱」单独绑键，默认留空。看到「可补记」时核对编号，在识别到线索后的 15 秒内长按 1 秒。补记只针对刚才那只地表宝箱，即使路线已换到下一站也不会标记下一站。未绑键时提示「待核对」。

**查看本地记录**　点「更多设置 → 打开数据文件夹」，再打开 `library-user`。其中 `recognition.log` 记录识别时间、点位编号和判断原因，不保存截图或识别原文。地图在旁边的 `library-map` 里。无需发送整份存档。

</details>

<details>
<summary>开发者指南（从源码运行、本地测试与内部识别机制）</summary>

### 从源码运行

1. 在 Windows 安装带 Tk 的 Python 3.14。进入可写的项目根目录，在 PowerShell 中安装依赖并启动。

   ```powershell
   python -m pip install -r requirements.txt
   python -B -X utf8 outputs/radar.pyw
   ```

2. 也可以双击 [启动寻宝雷达.cmd](outputs/启动寻宝雷达.cmd)。首次导入按上文操作。源码版导入的地图在 `outputs/library-map/`，对应的进度、快捷键和日志在 `outputs/library-user/`。
3. 已有旧版本地资料时默认沿用原地图和存档，诊断日志为 `outputs/recognition.log`。将新版地图包拖到启动脚本，或运行 `python -B -X utf8 outputs/radar.pyw --import-library` 可进入导入流程。「更多设置」中的进度导入与导出可转移已确认的收集项，请勿混用两套 `progress.json`。

### 双引擎与资源

- 开启实时识别后默认按需加载 ONNX Runtime 的 CPU 版，正常运行时不启动 PowerShell。只有选择 Windows 优先或内置引擎失败时才启动系统识别进程。两种路径互为备用，过期结果会被丢弃。四个区域先检测文字行，再识别文字，图像处理只用 Pillow 和 NumPy。模型在本机运行，运行时不下载。
- 源码版要启用内置离线识别，请从 [rapidocr-onnxruntime 1.4.4](https://pypi.org/project/rapidocr-onnxruntime/1.4.4/) 的 wheel 取出下列两个原始模型，放入 `outputs/ocr/`。无需安装 RapidOCR 或 OpenCV。免安装版已内置模型。
- `ch_PP-OCRv4_det_infer.onnx` SHA-256 `d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9`
- `ch_PP-OCRv4_rec_infer.onnx` SHA-256 `48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b`
- 缺少微软雅黑的电脑可将 [思源黑体简体中文子集](https://github.com/adobe-fonts/source-han-sans/tree/release/SubsetOTF/CN) 的 `SourceHanSansCN-Regular.otf` 和许可放入 `outputs/font/`。发行包已含该字体，仅供当前进程加载。

### 本地验证

在项目根目录运行以下测试。第一条无需地图包，第二条只复制代码和识别脚本，用作者原包在临时目录测试全新安装、生成图标、主街绕行、任务步骤与存档兼容，需要 Windows 常用中英文字体。第三条需要已导入的地图和 Windows 简体中文识别。窗口测试需要 Windows 桌面，其他旧版回放脚本另需对应的本机资料。

```powershell
python -B -X utf8 work/test_library.py
python -B -X utf8 work/test_library.py "D:\Downloads\gucia-library-map-main.zip"
python -B -X utf8 work/test_chest_ocr.py
```

本机有回放样本及对应地图时，运行 `python -B -X utf8 work/test_stability.py` 验证弱光、珍藏箱及异常提示。准备好地图后可运行 `python -B -X utf8 work/test_frozen_paths.py` 模拟免安装版的 OCR 脚本与日志路径。

两套引擎均可用且装有微软雅黑时，运行 `python -B -X utf8 work/benchmark_ocr.py` 对比四区合成帧的整行命中、延迟和内存。运行 `python -B -X utf8 work/test_v020.py` 检查按键、地图发现与自动回退。测试分数不能直接换算成游戏内开箱成功率。

### 判断规则与资料来源

- 地表普通箱优先核对右侧新奖励。按键开箱可在 6 秒内确认，支持合并 1.2 秒内分批到账的文字。吸引开箱会先两次确认奖励栏没有旧奖励，再合并 1.25 秒内连续出现的证据。开完可走开，短暂遮挡小地图也会继续核对。
- 珍藏箱按[公开奖励表](https://gachaowl.com/zh/games/silver-palace/guides/chests/)核对晶体 20、盎司 4,000、声望 40。纯文字识别须三项吻合，孤立箱无提示时还要再读到完整一组。未核实实机总行数，暂不以行数作为条件。
- 相邻箱有开箱提示时需匹配唯一档位的完整文字数值，吸引开箱需图像与文字共同复核。相邻同档、旧奖励、任务或开锁冲突时保留目标。附近有保险箱或密码箱时不靠吸引奖励推断。
- 只有在奖励匹配或复核疑似空位时，助手才额外查看前台游戏画面中央的小块区域，画面不写入磁盘。发现疑似箱子光柱会阻止推测隐藏。隔墙或不同楼层都可能看不到箱子，不能据此认定已领。
- 文字识别区会跟随小地图适配 80% 至 120% 的界面缩放。记录可在「更多设置 → 记录与恢复」撤销。
- 源码版的 `outputs/` 内原有 `chest.png`、`prompt.png`、`reward.png` 和 `reward_digits.json` 时，两种地图模式共用这四个模板。开启实时识别和宝箱探查后，助手自动校准小地图和开箱提示（界面缩放 80% 至 120%），无需采集个人模板。相邻宝箱无法区分时，请手动核对。模板不随仓库同步。
- 图像识别可用时，孤立宝箱可分两次核对。两次各至少 5 帧、跨度 0.6 秒，期间走到约 26 米外，且两次都看清空地并通过实景检查，才会标记为「疑似已开」。重新看到图标或明确交互后会恢复显示，本次识别期间不再自动隐藏它。疑似记录不写入已收进度。

地图、实景与攻略参考 [Gucia Library · Hyperlayer](https://gucia-library.pages.dev/)、[Gucia 地图项目](https://github.com/Mercynuonuo/gucia-library-map)、[SilverPalace.life](https://silverpalace.life/zh-hans/map/) 和 [白银之城 Wiki](https://sp.csxylic.com/commissions/31083/)。

- 仓库保留助手自制的主街参考线和简明攻略，不分发第三方地图包、点位库或实景图。用户导入的数据与游戏素材归各自权利人所有，不在本仓库的 MIT 许可范围内。
- 内置模型来自 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) 和 [RapidOCR](https://github.com/RapidAI/RapidOCR)，推理使用 [ONNX Runtime](https://github.com/microsoft/onnxruntime)。第三方许可见发行包内的「许可」目录。

</details>
