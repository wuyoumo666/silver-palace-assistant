# 白银之城 · 寻宝雷达

Windows 桌面助手，可离线查地图、看任务攻略，也能根据游戏小地图估算所在街区和附近目标。支持手柄与键鼠同时操作。

## 本地资源

**这是源码仓库。单独克隆后不能直接启动。** 请从自己的本地备份将下表中的文件放回 `outputs/`。不要把游戏账号、个人截图或邮箱文件放进仓库。

| 用途 | 文件或目录 |
| --- | --- |
| 地图和路线 | `city.png`、`streets_tiles.zip`（保持压缩）、`roads.json`、`districts.json` |
| 目标与任务 | `chests.json`、`explore.json`、`gucia.json`、`quests.json`、`objectives.json` |
| 识别模板 | `chest.png`、`prompt.png`、`reward.png`、`reward_digits.json` |
| 实景图和楼层图 | `atlas/`、`puzzles/` |

## 启动

使用带 Tk 的 Python 3.14。在项目根目录打开 PowerShell，运行以下命令。

```powershell
python -m pip install -r requirements.txt
python -B -X utf8 outputs/radar.pyw
```

如果 Python 3.14 安装在当前用户的默认目录，也可以双击 [启动寻宝雷达.cmd](outputs/启动寻宝雷达.cmd)。任务文字识别依赖 Windows 简体中文 OCR 和 Windows PowerShell。

## 使用

- 点「展开 → 离线地图」查看地图，点「任务攻略」查看接取条件与步骤。
- 「宝箱探查」和「当前区域」可分别关闭。实时识别每次启动默认关闭，启用前请阅读[使用说明](outputs/寻宝雷达使用说明.txt)中的账号风险。
- 拖动悬浮栏可以调整位置。拖至小地图左侧会吸附为竖栏，点击减号可最小化到任务栏。
- 在「快捷键与悬浮」中设置操作。长按「标记当前目标」一秒记录已领，「换一个目标」只会跳过。
- 进度、按键和本地回放截图不随仓库同步。雷达无法读取账号历史，识别结果可在「记录与恢复」核对。

## 本地验证

补齐上述资源后，从项目根目录运行以下独立测试。窗口测试需要 Windows 桌面。部分回放脚本需要未随仓库分发的个人样本。

```powershell
python -B -X utf8 work/test_gamepad.py
python -B -X utf8 work/test_tracking.py
```

## 资料来源

地图、实景与攻略参考 [Gucia Library · Hyperlayer](https://gucia-library.pages.dev/)、[Gucia 地图项目](https://github.com/Mercynuonuo/gucia-library-map)、[SilverPalace.life](https://silverpalace.life/zh-hans/map/) 和 [白银之城 Wiki](https://sp.csxylic.com/commissions/31083/)。本项目为非官方工具，第三方资料的权利归各自权利人。
