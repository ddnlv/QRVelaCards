# QRVelaCards

**适用于小米手环 9 / 10 (Xiaomi HyperOS / Vela OS) 的离线二维码与条形码卡包 (`QR`)**

[English](README.md) | [简体中文](README_ZH.md) | [Русский](README_RU.md)

---

## 主要功能
- **混合渲染架构：** 电脑端 Python 预生成高清启动卡片 (`cards.txt`) + 手环端实时编辑与添加。
- **零 PNG 矢量一维码：** 手环端新增的 `CODE128`、`EAN13`、`EAN8`、`CODE39`、`INT2OF5` 条形码直接通过轻量化矢量矩形在 GPU 上绘制 —— **占用 0 字节闪存**，保存瞬间完成。
- **Code128 Start C 压缩优化：** 自动对长串数字进行双位压缩，保证在 212x520 窄屏上依然清晰粗壮、易扫描。
- **专为扫码枪优化：** 亮码界面自动切换 **100% 最高亮度**（退出自动恢复原亮度），条码上下保留 12 px 安全留白 (Quiet Zone)，支持数字分段显示（16位 4x4、EAN-13 等）。
- **智能换行与安全滚动：** 长标题和长副标题自动换行（最多 4 行），超长文本启用轻量级字符窗口滚动，单击暂停/继续。
- **手环端 3x4 全能键盘：**
  - 支持 `123` 数字、`拼音`（**实验性九宫格 T9 中文输入 — 尚未在真机上测试**）、`EN` 英文、`RU` 俄文及 3 页符号（覆盖全部 95 个可打印 ASCII 字符，支持输入复杂 Wi-Fi 密码及 `LF`/`CR`/`TAB`）。
  - 支持 **智能大小写 (Smart Shift)**、点击输入框左/右半区移动光标、长按 `<-` 一键清空、逐级右滑返回。
- **管理与备份：** 支持卡片上移/下移、修改、隐藏/删除，以及生成紧凑型二维码备份。
- **多语言界面：** 支持 **简体中文**（*实验性：中文界面及输入法尚未经过真机测试*）、English 和 Русский。

---

## 设备兼容性说明
- **支持设备：** **小米手环 9 / 10（中国大陆国行版固件 CN）** 及支持第三方 `.rpk` 快应用的 Vela 手表。
- **国际版 (Global) 提示：** 小米在 Band 9 / 10 / 10 Pro 的国际版固件中移除了蓝牙接收第三方快应用的服务 (`THIRDPARTY_APP`)，因此未修改的国际版固件无法安装 `.rpk`。

---

## 手势与操作说明
| 界面 | 手势 / 操作 | 功能 |
| :--- | :--- | :--- |
| **亮码页面** | 上滑 / 下滑 或 点击屏幕最顶部 / 最底部 | 循环切换卡片 |
| **亮码页面** | 单击屏幕中间（文本滚动时） | 暂停 / 继续滚动 |
| **亮码页面** | 向左滑动 或 连续点击 3 次 | 打开当前卡片菜单（排序 / 编辑 / 删除 / 设置） |
| **亮码页面** | 向右滑动 或 系统返回手势 | 立即退出应用 |
| **键盘页面** | 向左滑动 | 循环切换输入法 (`123 -> RU -> EN -> 拼音`) |
| **键盘页面** | 向右滑动 / 返回 | 逐级返回上一层（弹窗 -> 符号 -> 主键盘 -> 编辑页） |
| **键盘页面** | 点击输入框左 / 右半侧 | 光标左移 / 右移 |
| **键盘页面** | 长按 `<-` (500 毫秒) | 清空全部内容 |

---

## `.rpk` 安装方法
可通过以下任一工具安装（部分工具需要手环的配对密钥 Auth Key）：
1. **Notify for Xiaomi** *(Android, Google Play)*：进入 **Tools / Update firmware -> Third party app (`.rpk`)** 选择 `.rpk` 文件安装。（*提示：若蓝牙冲突，可临时关闭小米运动健康的“附近设备”权限*）。
2. **Gadgetbridge** *(Android, 开源)*：绑定手环后使用内置的 `.rpk` 安装与管理功能。
3. **Mi Fitness Mod (`@m0tral` 修改版)** *(Android, `@mi_watch_int` / `@mi_watch_news`)*：内置第三方 `.rpk` 安装入口。
4. **电脑 / 网页工具：** `MB10-Toolbox`、`BandBurg` 或 `AstroBox`。
- **iPhone (iOS) 说明：** 目前无法直接从 iOS 安装第三方 `.rpk`，需借助 Android 手机或电脑完成传输。

> **系统限制提示 (FAQ)：** 在小米 HyperOS / Vela OS 中，所有第三方 `.rpk` 应用都会被系统强制固定在**应用列表的最底部**，无法通过设置移动到上方。

---

## 从源码编译
环境要求：**Python 3.10+**（Windows 安装时请勾选 *"Add Python to PATH"*）与 **Node.js 18+**。

1. 克隆或下载仓库：
```bash
git clone https://github.com/YOUR_USERNAME/QRVelaCards.git
cd QRVelaCards
```
2. *（可选）* 在 `cards.txt` 中修改初始卡片。
3. 编译 `.rpk`：
   - **Windows：** 运行 `python build_wallet.py`（或使用 `python build_wallet.py --auto` 自动静默编译）。
   - **Ubuntu / Debian / macOS：**
```bash
# Ubuntu/Debian 请先安装 pip 与中/俄文字体：
sudo apt update && sudo apt install -y python3-pip fonts-dejavu-core fonts-noto-cjk

python3 build_wallet.py --no-bat
cd MyCardsWalletV2 && npm install && npm run release
```
4. 编译好的 `.rpk` 位于 `MyCardsWalletV2/dist/*.rpk`。

---

## 免责声明
本软件按**“现状” (AS IS)** 提供，不附带任何明示或暗示的担保。在任何情况下，作者或贡献者均不对因使用本软件而导致的任何索赔、损害、设备故障、重启/变砖、数据丢失，或收银台/闸机无法扫码等情况承担责任。安装与使用本应用的一切风险由您自行承担。

*Xiaomi、小米手环 (Xiaomi Smart Band)、HyperOS 与 Vela 均为小米公司 (Xiaomi Inc.) 的商标。本项目为社区独立开源项目，与小米官方无任何关联或背书关系。*

---

## 开源协议与致谢
- 本项目基于 **MIT License** 开源。
- 一维条形码生成基于 **JsBarcode** (Copyright © 2016 Johan Lindell, MIT License) 与 **int2of5** (`Vela-Wallet`, MIT License)。
