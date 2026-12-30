<div align="center">

# 白银之城 · 寻宝雷达

**不切屏、免手动打勾的《白银之城》桌面灵动岛指路与自动收集记录助手**

[![GitHub Release](https://img.shields.io/github/v/release/wuyoumo666/silver-palace-assistant?style=flat-square&color=d9b775&label=最新版本)](https://github.com/wuyoumo666/silver-palace-assistant/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/wuyoumo666/silver-palace-assistant/total?style=flat-square&color=6cb89c&label=下载量)](https://github.com/wuyoumo666/silver-palace-assistant/releases)
[![Platform](https://img.shields.io/badge/平台-Windows%20x64-4a76a8?style=flat-square)](#三步开始寻宝)
[![License](https://img.shields.io/github/license/wuyoumo666/silver-palace-assistant?style=flat-square&label=开源许可)](LICENSE)
[![Local Only](https://img.shields.io/badge/模式-纯本地画面识别%20·%20不读内存-555555?style=flat-square)](#安全与风险说明)

[界面演示](#界面与动态演示) · [核心特性](#为什么用寻宝雷达) · [三步开始](#三步开始寻宝) · [详细功能与按键](#详细功能与按键说明) · [常见问题排查](#常见问题排查) · [开发者指南](#开发者指南)

<br>

<img src="docs/04-ingame-island-nav.gif" width="880" alt="游戏内原生 Win32 灵动岛实时指路，跑动与切换目标时方向箭头和距离实时更新">

<sub>游戏内实录 · 原生 Win32 逐像素透明灵动岛实时指路，跑动切换目标时箭头与距离实时更新，不抢游戏焦点（录自旧版侧边停靠位，v0.4.0 起默认已升级为顶部居中悬浮）</sub>

</div>

---

## 界面与动态演示

### 游戏内灵动岛：顶部居中、跨区双进度环与弹簧展开

<div align="center">
  <img src="docs/island-v040-area.png" width="880" alt="v0.4.0 原生 Win32 灵动岛像素渲染效果：顶部居中指路胶囊、自动消点翡翠绿确认与跨区展开双进度环">
  <br>
  <sub>v0.4.0 原生灵动岛核心升级 · 默认顶部居中不挡小地图与 [H] 图鉴，进入新地表城区自动展开 4× 超采样宝箱/任务双进度环</sub>
</div>

<br>

<div align="center">
  <img src="docs/02-dynamic-island.gif" width="820" alt="灵动岛二阶弹簧动画演示：从紧凑胶囊展开地图路线、触发翡翠绿自动消箱提示与仅箭头模式">
  <br>
  <sub>设置页内置「灵动岛实时实验室」演示 · 二阶物理弹簧展开/收起、自动消点翡翠绿确认（+1）与默认顶部居中停靠设置</sub>
</div>

### 毛玻璃一体化桌面端（自动适配深 / 浅色主题）

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/shot-01-radar-dark.png">
    <img src="docs/shot-02-radar-light.png" width="880" alt="新版毛玻璃桌面主界面，集中展示收集进度、可刷新采集物倒计时、自动备份保护与最近自动消点">
  </picture>
  <br>
  <sub>新版单窗口桌面端（使用演示存档）：总览进度、采集物 24h 倒计时、滚动备份与最近自动消点一屏掌握</sub>
</div>

<details>
<summary><b>展开查看 10 秒界面导览动图 + 任务簿 / 筛选分享码 / 多存档 / 可视化改键高清图</b></summary>

<br>

<div align="center">
  <img src="docs/01-overview-theme.gif" width="860" alt="离线桌面端 10 秒导览：依次切换总览、任务簿、筛选与路线、记录与存档，并切换深浅磨砂主题">
  <br>
  <sub>离线界面导览 · 无需开游戏即可查攻略、配路线、切存档与深浅磨砂主题无缝切换</sub>
</div>

<br>

| 离线任务簿（分步攻略） | 筛选预设与零服务器分享码 |
| :---: | :---: |
| <img src="docs/shot-03-quests.png" width="440" alt="离线任务簿展示临河区差事「代理的寻宝冒险」的接取坐标与五步攻略"> | <img src="docs/shot-04-targets-records.png" width="440" alt="筛选与路线页展示寻宝/采集/任务快捷预设、分类勾选与零服务器 SP1 分享码"> |
| <b>本地多账号存档、备份与脱敏诊断</b> | <b>键鼠一键录制与手柄对照</b> |
| <img src="docs/shot-05-records.png" width="440" alt="记录与存档页展示本地多账号存档切换、自动确认记录、清空延后、导出脱敏诊断与 Gucia 进度互通"> | <img src="docs/shot-06-keybindings.png" width="440" alt="快捷键设置页展示键盘与鼠标一键录制，以及对应的手柄组合键对照"> |

</details>

---

## 为什么用寻宝雷达

| 特性 | 说明 |
| :--- | :--- |
| **开箱与任务自动消点** | 结合小地图与双引擎文字识别（Windows 识别优先，不可用时自动无缝回退内置离线 ONNX），开箱、开锁、邮筒、迷失包裹、互动墙、重现街景/解谜与差事/轶闻完成后自动记录，漏记支持快捷键补记与随时撤销。 |
| **无侵入原生灵动岛** | 采用原生 Win32 逐像素透明窗与二阶物理弹簧，默认**顶部居中悬浮**不挡小地图、`[H]` 图鉴与识别区，低耗时零句柄泄漏；跨区自动展开「您已进入 `<区名>`」与**本区宝箱/任务双进度环**并在近点/交互时自动避让；沿主街规划多站路线、走偏就近重排，靠近目标自动弹出实景参考、楼层提示与配对机关连线。 |
| **路过空位自动跳过** | 扫图遇到以前收集过的老空位，小地图未见图标时自动先延后跳过（支持普通宝箱及邮筒、迷失包裹、节庆箱、锁箱、独立解谜 6 类地表固定图标）；普通宝箱停稳看清后自动标为疑似已开，再次看到图标或触发交互时自动恢复。 |
| **毛玻璃单窗口与离线可用** | 零重型依赖的本地一体化桌面端（支持深/浅双磨砂主题），不开游戏也能使用交互大地图、离线任务簿、34+ 分类筛选与零服务器 `SP1-` 路线分享码；也保留 `--classic` 经典悬浮栏入口。 |
| **多存档、倒计时与防丢备份** | 支持本地多账号存档一键切换、可刷新采集物 24 小时独立冷却倒计时（`respawn.json`）；导入或批量改写进度前自动滚动留存近 10 份本地备份，支持 Gucia Library 进度双向导入导出。 |
| **键鼠手柄全流程 + 轻量自检** | 支持可视化键鼠录制（含鼠标侧键/中键与 Shift 冲刺兼容）及 XInput 手柄组合键；支持按区帧差跳过、防后台省电降频与 HDR 过曝补偿，内置一键导出脱敏环境诊断摘要（不含截图与隐私）。 |

---

## 三步开始寻宝

1. **解压运行** — [下载寻宝雷达 v0.4.0 免安装版（Windows x64，66.3 MB）](https://github.com/wuyoumo666/silver-palace-assistant/releases/download/v0.4.0/SilverPalaceAssistant-v0.4.0-Windows-x64.zip)。将 ZIP 全部解压到普通目录，双击 `寻宝雷达.exe`（保留同目录的 `_internal` 文件夹；默认普通权限以便顺畅拖入地图 ZIP，若进游戏后键盘/鼠标侧键无响应，退出后双击同目录的 `以管理员身份启动寻宝雷达.cmd` 即可）。
2. **准备并导入地图包** — 首次启动点击助手里的「前往 Gucia Library 发布页」，打开[原项目发布页](https://github.com/Mercynuonuo/gucia-library-map/releases/latest)后，点击页面开头的 **「离线玩家包 / Offline ZIP」**（或拉到页面底部 **Assets** 下载 **`Gucia-Library-v*-Web.zip`**，注意不要下载 `.apk` 或 `.sha256`）。下载完成后**无需解压**，切回助手点自动弹出的快捷导入，或直接把 **地图 ZIP 拖进助手窗口** 即可。
3. **开启指路** — 启动游戏，阅读风险提示后点击「开启实时识别」，切回游戏露出左上角小地图即可开始。新用户默认键位：**`F8` 菜单 · `F7` 地图 · 长按 `F9` 标记已收**（老用户沿用原有键位）。

## 安全与风险说明

> [!IMPORTANT]
> **下载安全校验**
> 个人发行包未做商业代码签名，若 Windows Defender 提示「已保护你的电脑」，请先核对来源与文件校验值。可用 7-Zip 的 `CRC SHA → SHA-256` 对照[此版本的校验值](https://github.com/wuyoumo666/silver-palace-assistant/releases/download/v0.4.0/SilverPalaceAssistant-v0.4.0-Windows-x64.zip.sha256.txt)（`7c25c6e385a8f96fdab1069c3c0a7c0b34ce718d0a47185f37008bdf7d6e0be8`）。来源不明或哈希不符请勿运行。

> [!WARNING]
> **账号使用风险**
> 实时识别默认关闭。助手只在本机读取前台游戏的局部画面，**不读写游戏内存、不抓包、不代操作**。游戏官方未明确许可此类工具，使用实时识别仍存在封号风险，请先阅读[公平运营声明](https://silverpalace.leyuansu.com/zh-cn/newsDetail?id=25)。若介意风险，也可只使用离线地图与离线任务簿。

---

## 详细说明与排查

<details id="详细功能与按键说明">
<summary><b>详细功能与按键说明（点击展开）</b></summary>

### 边玩边用：默认快捷键

键鼠和 XInput 手柄可同时使用。下表中的手柄操作均需先按住 **`LB + RB`**，完成后松开整组。在「灵动岛与设置 → 快捷键设置」里可一键录制键盘或鼠标中键/侧键；鼠标快捷键与补记键默认留空。

| 操作 | 键盘默认 | 手柄（按住 LB + RB 再按） |
| :--- | :--- | :--- |
| 附近地图 | `F7` | `X` |
| 菜单 / 回游戏 | `F8` | 自行绑定整组 |
| 标记当前目标已收 | 长按 `F9` 一秒 | 长按 `A` 一秒 |
| 撤销上次记录 | 长按 `Ctrl + F9` 一秒 | 长按 `B` 一秒 |
| 查看攻略 / 实景 | `F10` | 十字键 `↑` |
| 换一个目标（不记已收） | `F11` | `Y` |
| 切换悬浮显示 | `Alt + H` | 十字键 `↓` |

<p align="center">
  <img src="docs/island-gamepad.png" width="440" alt="灵动岛展开金融区精工宝箱的机关解谜三步骤与手柄组合键提示">
  <br>
  <sub>展开机关解谜步骤与手柄按键提示示例</sub>
</p>

在经典菜单内可用方向键移动，`Enter` 或 `A` 确认，`Esc` 或 `B` 返回。部分笔记本电脑需要同时按 `Fn` 触发功能键；若与游戏默认按键冲突，直接在设置中改键即可。

### 核心体验细节

- **目标筛选、一键预设与路线分享**：在「筛选与路线」可一键切换 **寻宝 / 采集 / 任务** 预设或自由跨组勾选并自动保存；支持零服务器生成 `SP1-` 压缩短码，复制给好友即可同步同款筛选与路线。
- **自动跟随任务攻略**：勾选「差事」或「轶闻」并开启识别，游戏内追踪任务时，灵动岛会自动展开对应步骤攻略并在 8 秒后收起；按「查看攻略」可随时重看。
- **离线大地图与任务簿**：不开启实时识别时，可直接使用「交互大地图」（支持滚轮缩放、机关配对紫线、任务范围圈与点位实景对照）和「任务簿」查阅接取条件与步骤。
- **采集物倒计时与多账号存档**：可刷新采集物支持 24 小时冷却计时（独立保存于 `respawn.json`，到期自动恢复显示）；「记录与存档」支持新建与一键切换多套本地账号存档，切档前自动备份。
- **样式与吸附**：在「灵动岛与设置」中可切换深色/浅色磨砂主题、灵动岛/仅箭头/完整面板样式，以及分别开关宝箱探查、区域名与常驻方向指引。灵动岛默认顶部居中悬浮（不挡小地图与 `[H]` 图鉴按钮，且收起态不侵入横幅识别区），可自由拖动并支持拖回顶部中间自动归位或小地图左侧竖栏吸附。
- **智能路线、配对连线与跨区双环**：连续串起最多 12 站，走偏靠近其他目标时就近重排；地图视图会自动用虚线连接当前目标与配对的未完成机关/精工箱；稳定进入新地表区域时自动展开约 3.8 秒显示「您已进入 `<区名>`」与本区宝箱/任务双进度环，靠近目标或触发交互时自动避让收起。
- **空位路过跳过与停步消点**：路过小地图上已无图标的普通宝箱及邮筒、迷失包裹、节庆箱、锁箱、独立解谜 6 类地表固定图标时，助手会自动将其先延后跳过（当前筛选内的目标会短暂提示 `顺路跳过空位` 或 `未见图标，已先跳过`）；普通宝箱停稳看清空地并通过实景检查后自动标为疑似已开。可在「记录与存档」一键清空延后或找回任意误消点位。
- **主街指路与攻略内置**：内置主街参考线自动按导入底图校准；覆盖 22 个差事、17 个轶闻、129 步简明指引与 20 条解题提示，并已兼容 Gucia Library `v1.0.2` / `v1.0.3` 地图包格式。

更多细节见 [完整使用说明](outputs/寻宝雷达使用说明.txt)。

</details>

<details id="常见问题排查">
<summary><b>常见问题排查：黑屏、HDR、热键隔离、识别异常、找回误记与一键诊断（点击展开）</b></summary>

- **更新助手或地图包**：从 [Releases 页面](https://github.com/wuyoumo666/silver-palace-assistant/releases) 获取新版，退出旧版后解压至新目录运行。更新地图请点「灵动岛与设置 / 更多设置 → 更新地图包」，将新版地图 ZIP 拖进窗口，原有进度与快捷键会自动保留。
- **找不到地图包在哪里下载**：点开 [Gucia Library 发布页](https://github.com/Mercynuonuo/gucia-library-map/releases/latest) 后，直接点正文顶部的 **「离线玩家包 / Offline ZIP」**，或者往下翻到 **Assets** 折叠区下载 **`Gucia-Library-v*-Web.zip`**（约 196 MB，勿选 `.apk` 安卓包或 `.sha256` 校验文件）。也可在[原项目仓库主页](https://github.com/Mercynuonuo/gucia-library-map)点绿色 `Code → Download ZIP`。下完后切回助手会自动检测「下载」文件夹，或手动点「选择本地 ZIP / 已解压文件夹」导入。
- **游戏内快捷键无响应（管理员权限隔离）**：若游戏以管理员身份运行，普通权限的助手会被 Windows UIPI 拦截热键与鼠标侧键。免安装版和源码版均内置了 `以管理员身份启动寻宝雷达.cmd`（源码版在 [outputs/以管理员身份启动寻宝雷达.cmd](outputs/以管理员身份启动寻宝雷达.cmd)），退出后双击该脚本即可一键提权启动；平时保持普通启动可正常拖拽导入地图 ZIP。
- **连续黑屏或 HDR 过曝发白**：请露出左上角小地图并尝试切换为「无边框全屏」。助手已对过曝小地图做了灰度拉伸补偿，并支持自动检测 Windows HDR 状态；若画面仍严重发白，建议临时关闭 Windows HDR 对照。
- **看不到自动记录或前台卡顿**：游戏语言请设为简体中文。`v0.4.0` 及源码主线默认采用 **Windows 识别优先、内置离线 ONNX 自动兜底**，并支持按场景跳过无关区域提速，可在「灵动岛与设置」一键切换并自动保存。若两种引擎都不可用，请确认发行包完整解压。
- **漏记、误记与自动备份**：助手无法追溯账号历史。在「记录与存档」核对点位编号，点「撤销恢复 / 找回」即可让误记目标重新出现。导入进度、删除记录或批量变更前，助手会自动在数据目录的 `backups/` 下滚动备份最近 10 份 `progress.json`。
- **开完跑远没记上**：可在「快捷键设置」单独绑定「补记刚才宝箱」。灵动岛提示「可补记」时核对编号，15 秒内长按 1 秒即可补记刚才那只地表宝箱。
- **一键导出脱敏诊断摘要**：遇到漏记或环境异常时，进入「记录与存档 → 导出脱敏诊断」，助手会生成不含截图、路径隐私和识别原文的 `diagnosis_summary.txt` 并自动复制到剪贴板，直接贴进 Issue 即可快速定位原因。

</details>

<details id="开发者指南">
<summary><b>开发者指南：从源码运行、本地测试与内部识别机制（点击展开）</b></summary>

### 从源码运行

1. 在 Windows 安装带 Tk 的 Python 3.14，在项目根目录安装依赖并启动：

   ```powershell
   python -m pip install -r requirements.txt
   python -B -X utf8 outputs/radar.pyw
   ```

2. 也可直接双击 [启动寻宝雷达.cmd](outputs/启动寻宝雷达.cmd)（或需要与提权游戏联动热键时双击 [以管理员身份启动寻宝雷达.cmd](outputs/以管理员身份启动寻宝雷达.cmd)）。默认启动新版毛玻璃单窗口（通过本地 `127.0.0.1` + 一次性 Token 驱动系统 Edge `--app=` 独立窗，前端位于 `outputs/ui/index.html`）；传入 `--classic` 可切回经典 Tkinter 悬浮栏。源码版导入的地图位于 `outputs/library-map/`，对应进度、筛选记忆、自动备份与日志位于 `outputs/library-user/`。
3. 运行 `python -B -X utf8 outputs/radar.pyw --import-library` 或将新版地图 ZIP 拖到启动脚本可随时重新导入地图包。

### 双引擎 OCR 与资源准备

- 主线代码默认优先使用 Windows 原生中文 OCR（独立子进程），不可用时自动无缝回退内置离线 ONNX Runtime（CPU 版）；两套引擎共用 **按区域帧差过滤缓存** 与 **禁用 Windows EcoQoS 后台降频**，ONNX 启动自动执行空图 Warm-up，大幅压低前台耗时与无效计算。
- 源码版如需启用内置离线 ONNX 引擎，从 [rapidocr-onnxruntime 1.4.4](https://pypi.org/project/rapidocr-onnxruntime/1.4.4/) 的 wheel 中取出以下两个原始模型放入 `outputs/ocr/`（无需安装 RapidOCR 或 OpenCV；免安装版已内置）：
  - `ch_PP-OCRv4_det_infer.onnx`（SHA-256: `d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9`）
  - `ch_PP-OCRv4_rec_infer.onnx`（SHA-256: `48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b`）
- 缺少微软雅黑的系统可将 [思源黑体简体中文子集](https://github.com/adobe-fonts/source-han-sans/tree/release/SubsetOTF/CN) 的 `SourceHanSansCN-Regular.otf` 及许可放入 `outputs/font/`。

### 本地回归验证

```powershell
python -B -X utf8 work/test_library.py
python -B -X utf8 work/test_island.py
python -B -X utf8 work/test_surface_deferred.py
python -B -X utf8 work/test_field_offsets.py
python -B -X utf8 work/test_field_rewards.py
python -B -X utf8 work/test_recognition_channels.py
python -B -X utf8 work/test_smart_route.py
python -B -X utf8 work/test_roads.py
python -B -X utf8 work/test_batch2.py
python -B -X utf8 work/test_recovery.py
```

- 验证真实 Gucia 地图包导入：`python -B -X utf8 work/test_library.py "D:\Downloads\Gucia-Library-v1.0.3-Web.zip"`
- 对比双引擎四区合成帧延迟与命中：`python -B -X utf8 work/benchmark_ocr.py`
- 本机有完整回放样本时，可运行 `work/test_stability.py`、`work/test_chest_ocr.py`、`work/test_recognition.py` 与 `work/test_frozen_paths.py`。

### 识别机制概览

- **开箱与奖励复核**：优先核对右侧新奖励并合并短时分批到账的文字；珍藏箱按[公开奖励表](https://gachaowl.com/zh/games/silver-palace/guides/chests/)核对晶体 20、盎司 4,000、声望 40；相邻同档、旧奖励或任务/开锁冲突时保守不误消。
- **街头收集、街景与互动墙**：支持邮筒、迷失包裹轨迹归属、重现街景目标消失与奖励复核、五类解谜完成横幅及墙壁小游戏补检。
- **小地图空位与路过延后**：扣除了小幅整体亮度偏移（兼容昼夜与光影变化），支持 10～19.5 单位环带避开角色箭头检测空地；路过先延后、停稳看清空地且实景无光柱才标为疑似已开，重新见到图标或交互立即恢复。
- **异步定位与界面缩放自适应**：实时定位运行在独立工作线程并采用 2D 速度预测防抖（不造假坐标）；自动校准 80%～120% 界面缩放与小地图边框，无需手工配置坐标。

</details>

---

## 致谢、许可与反馈

- 特别感谢 **五号（Hyperlayer）** 制作的 [Gucia Library](https://gucia-library.pages.dev/)（[地图仓库](https://github.com/Mercynuonuo/gucia-library-map)），提供实景对照、萤火虫引路与分区查漏，欢迎给原地图仓库点 Star。
- 资料与攻略另参考 [SilverPalace.life](https://silverpalace.life/zh-hans/map/) 与 [白银之城 Wiki](https://sp.csxylic.com/commissions/31083/)；离线文字模型与推理分别基于 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)、[RapidOCR](https://github.com/RapidAI/RapidOCR) 与 [ONNX Runtime](https://github.com/microsoft/onnxruntime)。
- **版权与无关联声明**：本工具为玩家独立开发的开源项目，**与游戏官方及 Gucia Library（五号 / Hyperlayer）无任何合作、授权或推荐关系**。本仓库仅包含程序源码（采用 [MIT 许可](LICENSE)），不托管、不分发第三方地图包、点位库、实景图或私有游戏截图模板；仅在本机读取用户自备的地图文件，使用相关数据与第三方组件时请自行遵守各自原作者的许可范围。

如果这个工具帮你在白银之城少跑了冤枉路，欢迎点个右上角 **Star** 支持一下；遇到漏记、定位或适配问题，点「记录与存档 → 导出脱敏诊断」后直接提交 [Issue](https://github.com/wuyoumo666/silver-palace-assistant/issues)。
