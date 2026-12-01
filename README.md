# QRVelaCards

**Autonomous QR & Barcode Wallet (`QR`) for Xiaomi Smart Band 9 / 10 (Xiaomi HyperOS / Vela OS)**

[English](README.md) | [简体中文](README_ZH.md) | [Русский](README_RU.md)

---

## Features
- **Hybrid Rendering:** Pre-rendered pixel-perfect starter cards (`cards.txt`) + on-watch dynamic editor.
- **Zero-PNG Vector 1D Barcodes:** User-added `CODE128`, `EAN13`, `EAN8`, `CODE39`, and `INT2OF5` barcodes are rendered as crisp vector rectangles directly on the GPU — **0 bytes** of flash PNG storage and instant saving.
- **Optimized Code128 Start C:** Numeric pairs compression in the Python builder for dense transit/pass codes.
- **Scanner-Ready Optics:** Automatic 100% screen brightness on card view (restores user brightness on exit), 12 px Quiet Zones, and HRI digit grouping (16-digit 4x4, GS1 EAN-13 `1+6+6`, phone/card blocks).
- **Safe Wrapping & Marquee:** Long titles and subtitles wrap cleanly up to 4 lines; ultra-long text uses lightweight character-window scrolling with tap-to-pause (zero GPU surface bloat).
- **On-Watch 3x4 Keyboard:**
  - `123`, `RU` (T9 with `Ё`), `EN` (T9), **`拼音` (Chinese T9 Pinyin — experimental, not yet tested on real hardware)**, and 3 symbol pages covering all 95 printable ASCII characters (full Wi-Fi password support) + `LF` / `CR` / `TAB`.
  - **Smart Shift** (`abc` -> `Abc` -> `ABC`), cursor shift by tapping left/right half of the input box, long-press `<-` to clear all, step-by-step swipe back.
- **Backup & Reordering:** Reorder, edit, hide, delete cards, and export cards as compact QR backup chunks.
- **Multilingual UI:** English, Russian, and Simplified Chinese (`简体中文`, *experimental — UI & Chinese keyboard not yet tested on a real band*).

---

## Compatibility
- **Supported:** **Xiaomi Smart Band 9 / 10 (Chinese CN firmware)** and compatible Xiaomi Vela watches with third-party QuickApp support.
- **Global Firmware Notice:** On Global firmware of Band 9 / 10 / 10 Pro, Xiaomi removed the `THIRDPARTY_APP` Bluetooth service, so third-party `.rpk` sideloading is unavailable on stock Global firmware.

---

## Controls & Gestures
| Screen | Gesture / Action | Result |
| :--- | :--- | :--- |
| **Card Viewer** | Swipe Up / Down or Tap Top / Bottom edge | Switch cards in a loop |
| **Card Viewer** | Single Tap center (when scrolling text) | Pause / Resume scrolling |
| **Card Viewer** | Confident Swipe Left or Triple Tap | Open Card Menu (Move / Edit / Delete / Settings) |
| **Card Viewer** | Swipe Right or System Back | Exit app immediately |
| **Keyboard** | Swipe Left | Cycle layout (`123 -> RU -> EN -> 拼音`) |
| **Keyboard** | Swipe Right / Back | Step back one level (Popup -> Symbols -> Main -> Editor) |
| **Keyboard** | Tap Left / Right half of input box | Move cursor Left / Right |
| **Keyboard** | Long-press `<-` (500 ms) | Clear entire field |

---

## Installation (`.rpk`)
Choose any of the following Android/PC methods (requires your band's pairing key for third-party tools):
1. **Notify for Xiaomi** *(Android, Google Play)*: Go to **Tools / Update firmware -> Third party app (`.rpk`)** and select the `.rpk` file. *(Tip: temporarily disable "Nearby devices" permission for Mi Fitness if Bluetooth conflicts occur).*
2. **Gadgetbridge** *(Android, F-Droid / Open-Source)*: Pair the band with its auth key and use **Install `.rpk` / App Manager**.
3. **Mi Fitness Mod by `@m0tral`** *(Android, `@mi_watch_int` / `@mi_watch_news`)*: Modified official client with built-in `.rpk` installer.
4. **Desktop / Web Toolboxes:** `MB10-Toolbox`, `BandBurg`, or `AstroBox`.
- **iPhone (iOS) Note:** Direct `.rpk` installation from iOS is currently not possible; use an Android phone or PC for sideloading.

> **Important System Limitation (FAQ):** In Xiaomi HyperOS / Vela OS, all third-party `.rpk` apps are strictly placed **at the very end of the app list/grid**. This is a system firmware restriction and cannot be changed.

---

## Building from Source
Requirements: **Python 3.10+** (check *"Add Python to PATH"* on Windows) and **Node.js 18+**.

1. Clone or download the repository:
```bash
git clone https://github.com/YOUR_USERNAME/QRVelaCards.git
cd QRVelaCards
```
2. *(Optional)* Edit `cards.txt` with your starter cards.
3. Build `.rpk`:
   - **Windows (interactive):** `python build_wallet.py` (or `python build_wallet.py --auto` for silent build without pause).
   - **Ubuntu / Debian / macOS:**
```bash
# On Ubuntu/Debian, install pip and Cyrillic/CJK fonts first:
sudo apt update && sudo apt install -y python3-pip fonts-dejavu-core fonts-noto-cjk

python3 build_wallet.py --no-bat
cd MyCardsWalletV2 && npm install && npm run release
```
4. The compiled `.rpk` will appear in `MyCardsWalletV2/dist/*.rpk`.

---

## Disclaimer
This software is provided **"AS IS"**, without warranty of any kind, express or implied. In no event shall the author or contributors be liable for any claim, damages, device malfunction, bootloops, data loss, or unscanned barcodes/missed transit or checkout transactions arising from the use of this software. You install and use this application at your own risk.

*Xiaomi, Xiaomi Smart Band, HyperOS, and Vela are trademarks of Xiaomi Inc. This is an independent community project and is not affiliated with or endorsed by Xiaomi.*

---

## Credits & License
- Licensed under the **MIT License** (see `LICENSE`).
- 1D barcode encoding powered by **JsBarcode** (Copyright © 2016 Johan Lindell, MIT License) and **int2of5** (`Vela-Wallet`, MIT License).
