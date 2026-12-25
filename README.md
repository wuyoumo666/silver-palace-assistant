<div align="center">

# 白银之城 · 寻宝雷达

**不切屏、免手动打勾的《白银之城》桌面灵动岛指路与自动收集记录助手**

[![GitHub Release](https://img.shields.io/github/v/release/wuyoumo666/silver-palace-assistant?style=flat-square&color=d9b775&label=最新版本)](https://github.com/wuyoumo666/silver-palace-assistant/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/wuyoumo666/silver-palace-assistant/total?style=flat-square&color=6cb89c&label=下载量)](https://github.com/wuyoumo666/silver-palace-assistant/releases)
[![Platform](https://img.shields.io/badge/平台-Windows%20x64-4a76a8?style=flat-square)](#三步开始寻宝)
[![License](https://img.shields.io/github/license/wuyoumo666/silver-palace-assistant?style=flat-square&label=开源许可)](LICENSE)
[![Local Only](https://img.shields.io/badge/模式-纯本地画面识别%20·%20不读内存-555555?style=flat-square)](#安全与风险说明)

[三步开始](#三步开始寻宝) · [核心特性](#为什么用寻宝雷达) · [详细功能与按键](#详细功能与按键说明) · [常见问题排查](#常见问题排查) · [开发者指南](#开发者指南)

<br>

<img src="docs/island-gamepad.png" width="480" alt="灵动岛显示金融区精工宝箱方向和约 22 米距离，下方展开关闭故障电网的三个步骤和手柄按键提示">

<sub>游戏内灵动岛实时指路：靠近自动展开实景对照、机关解谜步骤与手柄/键鼠按键提示</sub>

</div>

---

## 为什么用寻宝雷达

| 特性 | 说明 |
| :--- | :--- |
| **开箱与任务自动消点** | 结合小地图与双引擎文字识别（Windows 识别优先，不可用时自动无缝回退内置离线 ONNX），开箱、开锁、邮筒、迷失包裹、互动墙与差事/轶闻完成后自动记录，漏记支持快捷键补记与随时撤销。 |
| **无侵入灵动岛指路** | 自动沿主街规划多站路线，走偏就近重排；靠近目标自动弹出实景参考、地下入口与楼层提示，并在地图中为配对机关与精工箱画连线。 |
| **路过空箱自动跳过** | 扫图遇到以前开过的老空箱，小地图识别未见图标后自动先跳过并给出轻提示；停稳看清后自动标为疑似已开，再次看到图标或交互时自动恢复。 |
| **键鼠与手柄全流程操作** | 原生支持 XInput 手柄组合键，与键鼠快捷键可同时使用；看地图、查攻略、跳目标、标已收、撤销记录全程不用切出游戏。 |
| **预设记忆与防丢备份** | 筛选页内置「寻宝 / 采集 / 任务」一键预设并自动记住选择；导入或批量改写进度前自动滚动留存近 10 份本地备份，支持 Gucia 进度双向导入导出。 |
| **纯本地离线、轻量自检** | 解压即用免安装，不内嵌重型浏览器；支持按区帧差跳过、防后台省电降频与 HDR 过曝补偿，内置一键导出脱敏环境诊断摘要（不含截图与隐私）。 |

---

## 三步开始寻宝

1. **解压运行** — [下载寻宝雷达 v0.2.0 免安装版（Windows x64，70 MB）](https://github.com/wuyoumo666/silver-palace-assistant/releases/download/v0.2.0/SilverPalaceAssistant-v0.2.0-Windows-x64.zip)。将 ZIP 全部解压到普通目录，双击 `寻宝雷达.exe`（保留同目录的 `_internal` 文件夹）。
2. **拖入地图** — 点击助手里的「直接下载 Gucia Library 地图 ZIP」，或[直接下载作者原包](https://github.com/Mercynuonuo/gucia-library-map/archive/refs/heads/main.zip)。下载完成后无需解压，直接把 **地图 ZIP 拖进助手窗口** 即可自动导入。
3. **开启指路** — 启动游戏，阅读风险提示后点击「开启识别」，切回游戏露出左上角小地图即可开始。新用户默认键位：**`F8` 菜单 · `F7` 地图 · 长按 `F9` 标记已收**（老用户沿用原有键位）。

## 安全与风险说明

> [!IMPORTANT]
> **下载安全校验**
> 个人发行包未做商业代码签名，若 Windows Defender 提示「已保护你的电脑」，请先核对来源与文件校验值。可用 7-Zip 的 `CRC SHA → SHA-256` 对照[此版本的校验值](https://github.com/wuyoumo666/silver-palace-assistant/releases/download/v0.2.0/SilverPalaceAssistant-v0.2.0-Windows-x64.zip.sha256.txt)。来源不明或哈希不符请勿运行。

> [!WARNING]
> **账号使用风险**
> 实时识别默认关闭。助手只在本机读取前台游戏的局部画面，**不读写游戏内存、不抓包、不代操作**。游戏官方未明确许可此类工具，使用实时识别仍存在封号风险，请先阅读[公平运营声明](https://silverpalace.leyuansu.com/zh-cn/newsDetail?id=25)。若介意风险，也可只使用离线地图与离线任务簿。

---

## 详细说明与排查

<details id="详细功能与按键说明">
<summary><b>详细功能与按键说明（点击展开）</b></summary>

### 边玩边用：默认快捷键

键鼠和 XInput 手柄可同时使用。下表中的手柄操作均需先按住 **`LB + RB`**，完成后松开整组。在「快捷键设置」里可自由改键；鼠标中键、侧键与补记键默认留空。

| 操作 | 键盘默认 | 手柄（按住 LB + RB 再按） |
| :--- | :--- | :--- |
| 附近地图 | `F7` | `X` |
| 菜单 / 回游戏 | `F8` | 自行绑定整组 |
| 标记当前目标已收 | 长按 `F9` 一秒 | 长按 `A` 一秒 |
| 撤销上次记录 | 长按 `Ctrl + F9` 一秒 | 长按 `B` 一秒 |
| 查看攻略 / 实景 | `F10` | 十字键 `↑` |
| 换一个目标（不记已收） | `F11` | `Y` |
| 切换悬浮显示 | `Alt + H` | 十字键 `↓` |

在菜单内可用方向键移动，`Enter` 或 `A` 确认，`Esc` 或 `B` 返回。部分笔记本电脑需要同时按 `Fn` 触发功能键；若与游戏默认按键冲突，直接在设置中改键即可。

### 核心体验细节

- **目标筛选与一键预设**：进入「筛选目标」可一键切换 **寻宝 / 采集 / 任务** 预设或自由跨组勾选，点「应用筛选」后自动保存，重启软件自动沿用。
- **自动跟随任务攻略**：在「街区任务」勾选「差事」或「轶闻」并开启识别，游戏内追踪任务时，灵动岛会自动展开对应步骤攻略并在 8 秒后收起；按「查看攻略」可随时重看。
- **离线模式**：不开启实时识别时，可在「更多设置」打开「离线地图」手选起点，或进入「离线任务簿」查阅接取条件与步骤。
- **样式与吸附**：在「悬浮窗显示与样式」中可切换深色/浅色主题、灵动岛/仅箭头/完整面板样式，以及分别开关宝箱探查、区域名与常驻方向指引。悬浮栏可自由拖动，拖至小地图左侧自动吸附为竖栏。
- **智能路线与配对连线**：「规划路线」连续串起最多 12 站，走偏靠近其他目标时就近重排；地图视图会自动用虚线连接当前目标与配对的未完成机关/精工箱；进入新地表区域时短暂播报该区剩余宝箱与任务数。
- **空箱路过跳过与停步消点**：路过小地图上已无图标的普通宝箱时，助手会自动将其先延后跳过（当前筛选内的目标会短暂提示 `顺路跳过空位` 或 `未见图标，已先跳过`）；停稳看清空地并通过实景检查后自动标为疑似已开。可在「记录与恢复」一键清空延后或找回任意误消点位。
- **主街指路与攻略内置**：内置主街参考线自动按导入底图校准；覆盖 22 个差事、17 个轶闻、129 步简明指引与 20 条解题提示。

更多细节见 [完整使用说明](outputs/寻宝雷达使用说明.txt)。

</details>

<details id="常见问题排查">
<summary><b>常见问题排查：黑屏、HDR、识别异常、找回误记与一键诊断（点击展开）</b></summary>

- **更新助手或地图包**：从 [Releases 页面](https://github.com/wuyoumo666/silver-palace-assistant/releases) 获取新版，退出旧版后解压至新目录运行。更新地图请点「更多设置 → 更新地图包」，将新版地图 ZIP 拖进窗口，原有进度与快捷键会自动保留。
- **下载或拖放不便**：若自动下载未触发，前往 [Gucia 地图仓库](https://github.com/Mercynuonuo/gucia-library-map) 点击 `Code → Download ZIP`，完成后切回助手点快捷导入，或手动选择 ZIP / 已解压文件夹。
- **连续黑屏或 HDR 过曝发白**：请露出左上角小地图并尝试切换为「无边框全屏」。助手已对过曝小地图做了灰度拉伸补偿，并支持自动检测 Windows HDR 状态；若画面仍严重发白，建议临时关闭 Windows HDR 对照。
- **看不到自动记录或前台卡顿**：游戏语言请设为简体中文。源码最新主线默认采用 **Windows 识别优先、内置离线 ONNX 自动兜底**（v0.2.0 发行包默认内置 ONNX 优先），均可在「更多设置」右下角一键切换并自动保存。若两种引擎都不可用，请确认发行包完整解压。
- **漏记、误记与自动备份**：助手无法追溯账号历史。在「更多设置 → 记录与恢复」核对点位编号，点「找回」即可让误记目标重新出现。导入进度、删除记录或批量变更前，助手会自动在数据目录的 `backups/` 下滚动备份最近 10 份 `progress.json`。
- **开完跑远没记上**：可在「快捷键设置」单独绑定「补记刚才宝箱」。灵动岛提示「可补记」时核对编号，15 秒内长按 1 秒即可补记刚才那只地表宝箱。
- **一键导出脱敏诊断摘要**：遇到漏记或环境异常时，进入「记录与恢复 → 导出诊断摘要」，助手会生成不含截图、路径隐私和识别原文的 `diagnosis_summary.txt` 并自动复制到剪贴板，直接贴进 Issue 即可快速定位原因。

</details>

<details id="开发者指南">
<summary><b>开发者指南：从源码运行、本地测试与内部识别机制（点击展开）</b></summary>

### 从源码运行

1. 在 Windows 安装带 Tk 的 Python 3.14，在项目根目录安装依赖并启动：

   ```powershell
   python -m pip install -r requirements.txt
   python -B -X utf8 outputs/radar.pyw
   ```

2. 也可直接双击 [启动寻宝雷达.cmd](outputs/启动寻宝雷达.cmd)。源码版导入的地图位于 `outputs/library-map/`，对应进度、筛选记忆、自动备份与日志位于 `outputs/library-user/`。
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
python -B -X utf8 work/test_v020.py
python -B -X utf8 work/test_enhancements.py
python -B -X utf8 work/test_deferred.py
python -B -X utf8 work/test_street.py
python -B -X utf8 work/test_recovery.py
```

- 验证真实 Gucia 地图包导入：`python -B -X utf8 work/test_library.py "D:\Downloads\gucia-library-map-main.zip"`
- 对比双引擎四区合成帧延迟与命中：`python -B -X utf8 work/benchmark_ocr.py`
- 本机有完整回放样本时，可运行 `work/test_stability.py`、`work/test_chest_ocr.py`、`work/test_recognition.py` 与 `work/test_frozen_paths.py`。

### 识别机制概览

- **开箱与奖励复核**：优先核对右侧新奖励并合并短时分批到账的文字；珍藏箱按[公开奖励表](https://gachaowl.com/zh/games/silver-palace/guides/chests/)核对晶体 20、盎司 4,000、声望 40；相邻同档、旧奖励或任务/开锁冲突时保守不误消。
- **街头收集与互动墙**：支持邮筒、迷失包裹轨迹归属与墙壁小游戏目标消失复核，以及识别延迟后的补检。
- **小地图空位与路过延后**：扣除了小幅整体亮度偏移（兼容昼夜与光影变化），支持 10～19.5 单位环带避开角色箭头检测空地；路过先延后、停稳看清空地且实景无光柱才标为疑似已开，重新见到图标或交互立即恢复。
- **界面缩放自适应**：自动校准 80%～120% 界面缩放与小地图边框，无需手工配置坐标。

</details>

---

## 致谢、许可与反馈

- 特别感谢 **五号（Hyperlayer）** 制作的 [Gucia Library](https://gucia-library.pages.dev/)（[地图仓库](https://github.com/Mercynuonuo/gucia-library-map)），提供实景对照、萤火虫引路与分区查漏，欢迎给原地图仓库点 Star。
- 资料与攻略另参考 [SilverPalace.life](https://silverpalace.life/zh-hans/map/) 与 [白银之城 Wiki](https://sp.csxylic.com/commissions/31083/)；离线文字模型与推理分别基于 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)、[RapidOCR](https://github.com/RapidAI/RapidOCR) 与 [ONNX Runtime](https://github.com/microsoft/onnxruntime)。
- **版权与分离原则**：本工具由玩家独立制作，与游戏官方及地图作者无隶属关系。本仓库仅包含程序源码（采用 [MIT 许可](LICENSE)），不分发第三方地图包、点位库、实景图或私有游戏截图模板；用户自行导入的数据与第三方组件各自保留原有权利。

如果这个工具帮你在白银之城少跑了冤枉路，欢迎点个右上角 **Star** 支持一下；遇到漏记、定位或适配问题，点「记录与恢复 → 导出诊断摘要」后直接提交 [Issue](https://github.com/wuyoumo666/silver-palace-assistant/issues)。
