# QRVelaCards

**Lightweight Offline QR & Barcode Wallet (`QR`) for Xiaomi Smart Band 9 / 10 / 10 Pro (HyperOS / Vela OS)**

[English](README.md) | [简体中文](README_ZH.md) | [Русский](README_RU.md)

---

## Available Release Editions
Choose the package for your screen and language in [Releases](https://github.com/ddnlv/QRVelaCards/releases). The original Band 9/10 packages keep their filenames.
- **`QRVelaCards-en-zh-*.rpk`** — **English + Simplified Chinese (`简体中文`)**, includes the experimental Chinese T9 Pinyin (`拼音`) keyboard *(not yet tested on real hardware)*.
- **`QRVelaCards-en-ru-*.rpk`** — **English + Russian (`Русский`)**, lightweight build without Chinese UI/dictionary.
- **`QRVelaCards-band10pro-en-zh-*.rpk`** and **`QRVelaCards-band10pro-en-ru-*.rpk`** use the 336 × 480 layout and appear as **QR Pro** on the band. Older releases may only have the two original packages.

---

## Features
- **100% Native & Vector Rendering:** No pre-rendered card PNG bloat — QR codes use the native `<qrcode>` widget and all 1D barcodes (`CODE128`, `EAN13`, `EAN8`, `CODE39`, `INT2OF5`) render via lightweight vector rectangles directly on the GPU (**0 bytes** of flash PNG storage).
- **Scanner-Ready Optics:** Automatic 100% screen brightness on card view (restores user brightness on exit), 12 px Quiet Zones, and HRI digit grouping (16-digit 4x4, GS1 EAN-13 `1+6+6`, phone/card blocks).
- **Safe Wrapping & Marquee:** Long titles and subtitles wrap cleanly up to 4 lines; ultra-long text uses lightweight character-window scrolling with tap-to-pause.
- **On-Watch 3x4 Keyboard:**
  - **EN-ZH build:** `123`, **`拼音` (Chinese T9 Pinyin — experimental, untested on hardware)**, `EN` (T9), and 3 symbol pages (all 95 printable ASCII characters for Wi-Fi passwords + `LF`/`CR`/`TAB`).
  - **EN-RU build:** `123`, `RU` (T9 with `Ё`), `EN` (T9), and the same 3 symbol pages.
  - **Smart Shift** (`abc` -> `Abc` -> `ABC`), cursor shift by tapping left/right half of the input box, long-press `<-` to clear all, step-by-step swipe back.
- **Backup & Reordering:** Reorder, edit, hide, delete cards, and export cards as compact QR backup chunks.

---

## Compatibility
- **Smart Band 10 Pro CN** (Ceramic Edition M2553B1, 336 × 480). An EN-RU demo was installed and opened on the device. It displayed the Demo User QR code. Physical scanning of all formats is still unverified.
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
| **Keyboard** | Swipe Left | Cycle layout (`123 -> 拼音/RU -> EN`) |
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

1. Clone the repository:
```bash
git clone https://github.com/ddnlv/QRVelaCards.git
cd QRVelaCards
```
2. Optionally copy `cards.txt` to `cards.local.txt` and pass `--cards cards.local.txt` to keep personal codes out of Git. The RPK contains the card data in plain text.
3. Build `.rpk` (choose `--variant en-zh` or `--variant en-ru`):
   - **Windows:** `python build_wallet.py --variant en-ru` (or add `--auto` for silent build without pause).
   - **Linux / macOS:**
```bash
python3 build_wallet.py --no-bat --variant en-ru
cd MyCardsWalletV2 && npm install && npm run release
```
4. The compiled `.rpk` will appear in `MyCardsWalletV2/dist/*.rpk`.

### Smart Band 10 Pro

```bash
python build_wallet.py --device band10pro --variant en-ru --demo-cards --auto
node tests/check_release.cjs band10pro
```

Choose `en-zh` for Chinese. The EN-RU Pro build starts in Russian. The `--auto` command also copies the signed RPK to `release_out/`. Omitting `--device` keeps the Band 9/10 profile. See the [Russian testing guide](BAND10PRO_RU.md) for the demo values and barcode checks.

---

## Disclaimer
This software is provided **"AS IS"**, without warranty of any kind, express or implied. In no event shall the author or contributors be liable for any claim, damages, device malfunction, bootloops, data loss, or unscanned barcodes/missed transit or checkout transactions arising from the use of this software. You install and use this application at your own risk.

*Xiaomi, Xiaomi Smart Band, HyperOS, and Vela are trademarks of Xiaomi Inc. This is an independent community project and is not affiliated with or endorsed by Xiaomi.*

---

## Credits & License
- Licensed under the **MIT License** (see `LICENSE`).
- 1D barcode encoding powered by **JsBarcode** (Copyright © 2016 Johan Lindell, MIT License) and **int2of5** (`Vela-Wallet`, MIT License).
