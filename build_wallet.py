# -*- coding: utf-8 -*-
"""
Unified Wallet Builder for Xiaomi Smart Band 10 / Band 9 (v2.9.x).
Reads cards.txt (never overwrites it), renders PNGs, generates QuickApp source,
and compiles .rpk.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone

def ensure_dependencies():
    required = {
        "PIL": "pillow",
        "qrcode": "qrcode",
        "barcode": "python-barcode",
        "cryptography": "cryptography",
    }
    missing = []
    for mod, pkg in required.items():
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])

ensure_dependencies()

import barcode
from barcode.charsets import code128 as c128
import qrcode
from PIL import Image, ImageDraw, ImageFont
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = os.path.abspath("MyCardsWalletV2")
SRC = os.path.join(ROOT, "src")
CARDS_FILE = "cards.txt"
APP_PACKAGE = "com.custom.mycardswallet"
ROTATE_90 = getattr(getattr(Image, "Transpose", Image), "ROTATE_90")
RESAMPLE_LANCZOS = getattr(getattr(Image, "Resampling", Image), "LANCZOS")

DEFAULT_CARDS_TXT = """# ==============================================================================
# Demo cards configuration / Демо-карты / 示例卡片配置
# Format: type | title | value | subtitle ("-" to hide) | theme (dark/light)
# Types:  qr (q), code128 (c), ean13 (e), ean8 (8), code39 (3), int2of5 (i)
# ==============================================================================

@app_name = QR

# --- English ---
qr | Demo User | demo.user@example.com | demo.user@example.com | dark
ean13 | Store Card | 4607025392418 | 4607025392418 | light

# --- Русский ---
qr | Полис 16 | 1234567890123456 | 1234567890123456 | light
code128 | Проездной | 9000123456789012345 12345678 | 9000123456789012345 12345678 | light

# --- 简体中文 ---
qr | 会员卡 | 8800123456 | 8800123456 | dark
qr | 门禁卡 | 7A4159F5-6F48-41C0-875D-43921F445CEA | - | light
"""

TYPE_ALIASES = {
    "q": "qr", "qr": "qr",
    "c": "code128", "code128": "code128",
    "e": "ean13", "ean13": "ean13",
    "8": "ean8", "ean8": "ean8",
    "3": "code39", "code39": "code39",
    "i": "int2of5", "int2of5": "int2of5",
}

def decode_escapes(s: str) -> str:
    return (
        s.replace("\\\\", "\x00")
        .replace("\\r", "\r")
        .replace("\\n", "\n")
        .replace("\\t", "\t")
        .replace("\x00", "\\")
    )

def encode_code128_start_c(text: str) -> str:
    n = len(text)
    i = 0
    encoded = []
    charset = None

    def digit_run(pos: int) -> int:
        k = pos
        while k < n and text[k].isdigit():
            k += 1
        return k - pos

    while i < n:
        dlen = digit_run(i)
        if charset is None:
            if dlen >= 4 or (dlen >= 2 and dlen == n - i):
                charset = "C"
                encoded.append(c128.START_CODES["C"])
            else:
                charset = "B"
                encoded.append(c128.START_CODES["B"])
        if charset == "C":
            if dlen >= 2:
                encoded.append(int(text[i:i + 2]))
                i += 2
            else:
                charset = "B"
                encoded.append(c128.C["TO_B"])
        else:
            if (dlen >= 4 and (dlen % 2 == 0 or i + dlen == n)) or dlen >= 6:
                charset = "C"
                encoded.append(c128.B["TO_C"])
            else:
                encoded.append(c128.B[text[i]])
                i += 1

    csum = encoded[0]
    for pos, code_num in enumerate(encoded[1:], start=1):
        csum += pos * code_num
    encoded.append(csum % 103)
    return "".join(c128.CODES[num] for num in encoded) + c128.STOP + "11"

def has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in (text or ""))

def find_linux_cjk_font():
    for root_dir in ("/usr/share/fonts/opentype/noto", "/usr/share/fonts/noto-cjk", "/usr/share/fonts/truetype/noto", "/usr/share/fonts"):
        if not os.path.isdir(root_dir):
            continue
        for rdir, _, files in os.walk(root_dir):
            for fn in files:
                low = fn.lower()
                if "cjk" in low and ("bold" in low or "sc" in low) and low.endswith((".ttc", ".ttf", ".otf")):
                    return os.path.join(rdir, fn)
    return None

def load_bold_font(size: int, text: str = ""):
    cjk_paths = [
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    ]
    latin_paths = [
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    if has_cjk(text):
        for path in cjk_paths:
            if os.path.exists(path):
                return ImageFont.truetype(path, size)
        dyn_cjk = find_linux_cjk_font()
        if dyn_cjk:
            return ImageFont.truetype(dyn_cjk, size)
    for path in latin_paths + cjk_paths:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()

def text_width(text: str, font) -> int:
    b = ImageDraw.Draw(Image.new("RGBA", (10, 10))).textbbox((0, 0), text, font=font)
    return b[2] - b[0]

def get_fixed_title_font(title: str):
    length = len(title.strip())
    if length <= 6:
        sz = 40
    elif length <= 9:
        sz = 34
    elif length <= 13:
        sz = 28
    else:
        sz = 24
    return load_bold_font(sz, title), sz

def draw_baseline_centered(canvas, text, cx, base_y, font, color):
    d = ImageDraw.Draw(canvas)
    d.text((cx, base_y), text, font=font, anchor="ms", fill=color)

def draw_vert_fit(canvas, text, cx, cy, max_len=440, max_sz=28, min_sz=20, color=(0, 0, 0, 255)):
    if not text:
        return True
    chosen = None
    for sz in range(max_sz, min_sz - 1, -2):
        f = load_bold_font(sz, text)
        if text_width(text, f) <= max_len:
            chosen = f
            break
    if chosen is None:
        return False
    b = ImageDraw.Draw(Image.new("RGBA", (10, 10))).textbbox((0, 0), text, font=chosen)
    ti = Image.new("RGBA", (max(1, b[2] - b[0]) + 8, max(1, b[3] - b[1]) + 8), (0, 0, 0, 0))
    ImageDraw.Draw(ti).text((4 - b[0], 4 - b[1]), text, font=chosen, fill=color)
    rot = ti.transpose(ROTATE_90)
    canvas.paste(rot, (int(cx - rot.width // 2), int(cy - rot.height // 2)), rot)
    return True

def wrap_text_to_width(text: str, font, max_w: int, max_lines: int = 3):
    lines = []
    cur = ""
    for ch in text:
        cand = cur + ch
        if text_width(cand, font) <= max_w:
            cur = cand
        else:
            split_at = -1
            for sep in ("@", ".", "-", "_", "/"):
                pos = cur.rfind(sep)
                if pos >= len(cur) // 3:
                    split_at = pos + 1
                    break
            if split_at > 0:
                lines.append(cur[:split_at].strip())
                cur = cur[split_at:] + ch
            else:
                if cur:
                    lines.append(cur)
                cur = ch
    if cur:
        lines.append(cur)
    return lines[:max_lines]

def format_hri_lines(subtitle: str, ctype: str):
    s = (subtitle or "").strip()
    if not s:
        return []
    if "/" in s and "://" not in s:
        return [p.strip() for p in s.split("/") if p.strip()]
    if " " in s or "-" in s or not s.isdigit():
        return [s]
    n = len(s)
    if n == 16:
        return [f"{s[0:4]} {s[4:8]}", f"{s[8:12]} {s[12:16]}"]
    if n == 13 and ctype == "ean13":
        return [f"{s[0]} {s[1:7]} {s[7:13]}"]
    if n == 12:
        return [f"{s[0:4]} {s[4:8]} {s[8:12]}"]
    if n == 11 and s[0] in ("7", "8"):
        return [f"{s[0]} {s[1:4]} {s[4:7]} {s[7:9]} {s[9:11]}"]
    if n == 10:
        return [f"{s[0:3]} {s[3:6]} {s[6:8]} {s[8:10]}"]
    if n == 9:
        return [f"{s[0:3]} {s[3:6]} {s[6:9]}"]
    if n == 8:
        return [f"{s[0:4]} {s[4:8]}"]
    if n == 7:
        return [f"{s[0:3]} {s[3:7]}"]
    if n == 6:
        return [f"{s[0:3]} {s[3:6]}"]
    return [s]

def render_qr_card(card, out_path, theme):
    bg = (0, 0, 0) if theme == "dark" else (255, 255, 255)
    fg = (255, 255, 255) if theme == "dark" else (0, 0, 0)
    canvas = Image.new("RGB", (212, 512), bg)

    ecc = qrcode.constants.ERROR_CORRECT_L if len(card["value"]) > 70 else qrcode.constants.ERROR_CORRECT_M
    qr = qrcode.QRCode(version=None, error_correction=ecc, box_size=1, border=0)
    qr.add_data(card["value"])
    qr.make(fit=True)
    mat = qr.get_matrix()
    box_px = 194 // (len(mat) + 2)
    qimg = Image.new("RGB", (194, 194), bg)
    qd = ImageDraw.Draw(qimg)
    off = (194 - len(mat) * box_px) // 2
    for r, row in enumerate(mat):
        for c, cell in enumerate(row):
            if cell:
                x0, y0 = off + c * box_px, off + r * box_px
                qd.rectangle([x0, y0, x0 + box_px - 1, y0 + box_px - 1], fill=fg)

    subs = format_hri_lines(card["subtitle"], card["type"])
    tf, _ = get_fixed_title_font(card["title"])

    if not subs:
        draw_baseline_centered(canvas, card["title"], 106, 98, tf, fg)
        canvas.paste(qimg, (9, 144))
    elif len(subs) == 1:
        txt = subs[0]
        fitted_font = None
        for sz in (36, 30, 26, 22, 20):
            if sz == 36 and len(txt) >= 9:
                continue
            f_try = load_bold_font(sz, txt)
            if text_width(txt, f_try) <= 194:
                fitted_font = f_try
                break
        if fitted_font is not None:
            draw_baseline_centered(canvas, card["title"], 106, 98, tf, fg)
            canvas.paste(qimg, (9, 134))
            draw_baseline_centered(canvas, txt, 106, 386, fitted_font, fg)
        else:
            sf = load_bold_font(22, txt)
            wlines = wrap_text_to_width(txt, sf, 194, 3)
            if len(wlines) >= 3:
                sf = load_bold_font(20, txt)
                wlines = wrap_text_to_width(txt, sf, 194, 3)
            draw_baseline_centered(canvas, card["title"], 106, 88, tf, fg)
            canvas.paste(qimg, (9, 120))
            for li, wln in enumerate(wlines):
                draw_baseline_centered(canvas, wln, 106, 356 + li * 30, sf, fg)
    else:
        draw_baseline_centered(canvas, card["title"], 106, 98, tf, fg)
        canvas.paste(qimg, (9, 128))
        sf = load_bold_font(34, subs[0])
        draw_baseline_centered(canvas, subs[0], 106, 368, sf, fg)
        draw_baseline_centered(canvas, subs[1], 106, 412, sf, fg)

    canvas.save(out_path, "PNG", optimize=True)
    return f"{len(mat)}x{len(mat)}, {box_px}px/mod"

def render_1d_card(ctype, card, out_path, theme):
    if ctype == "code128" and all(ch in c128.B for ch in card["value"]):
        bits = encode_code128_start_c(card["value"])
    else:
        bits = "".join(barcode.get(ctype, str(card["value"])).build())
    n_mod = len(bits)
    quiet_end = 12
    max_len = 512 - quiet_end * 2
    bar_px = max(1, max_len // n_mod)
    bc_len = n_mod * bar_px + quiet_end * 2

    bg = (255, 255, 255) if theme == "light" else (0, 0, 0)
    fg = (0, 0, 0) if theme == "light" else (255, 255, 255)
    tr = (0, 0, 0, 255) if theme == "light" else (255, 255, 255, 255)

    bi = Image.new("RGB", (bc_len, 132), bg)
    bd = ImageDraw.Draw(bi)
    for i, b in enumerate(bits):
        if b == "1":
            x0 = quiet_end + i * bar_px
            bd.rectangle([x0, 6, x0 + bar_px - 1, 125], fill=fg)

    canvas = Image.new("RGB", (212, 512), bg)
    canvas.paste(bi.transpose(ROTATE_90), (40, (512 - bc_len) // 2))

    sub = (card.get("subtitle") or "").strip()
    if not sub:
        draw_vert_fit(canvas, card["title"], 20, 256, 430, 28, 20, tr)
    else:
        ok_right = draw_vert_fit(canvas, sub, 188, 256, 430, 26, 20, tr)
        if ok_right:
            draw_vert_fit(canvas, card["title"], 20, 256, 430, 28, 20, tr)
        else:
            parts = sub.split(" ", 1)
            left_t = f"{card['title']}  {parts[0]}" if len(parts) > 1 else card["title"]
            right_t = parts[1] if len(parts) > 1 else sub
            draw_vert_fit(canvas, left_t, 20, 256, 430, 24, 20, tr)
            draw_vert_fit(canvas, right_t, 188, 256, 430, 24, 20, tr)

    canvas.save(out_path, "PNG", optimize=True)
    return f"{n_mod} mod, {bar_px}px/bar, height={bc_len}px"

def draw_hyperos_2_icon(out_path: str, size: int = 192):
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    for y in range(s):
        for x in range(s):
            t = (x + y) / float(2 * s - 2)
            r = int(41 * (1 - t) + 0 * t)
            g = int(151 * (1 - t) + 81 * t)
            b = int(255 * (1 - t) + 199 * t)
            dx = x - s / 2.0
            dy = y - s / 2.0
            if dx * dx + dy * dy <= (s * 0.46) ** 2:
                img.putpixel((x, y), (r, g, b, 255))

    d = ImageDraw.Draw(img)
    white = (255, 255, 255, 255)
    u = int(s * 0.22)
    stroke = int(s * 0.04)
    rad = int(s * 0.045)
    tl_x, tl_y = int(s * 0.25), int(s * 0.25)
    tr_x, br_y = int(s * 0.53), int(s * 0.53)

    for (qx, qy) in [(tl_x, tl_y), (tr_x, tl_y), (tl_x, br_y)]:
        d.rounded_rectangle([qx, qy, qx + u, qy + u], radius=rad, outline=white, width=stroke)
        in_p = int(s * 0.065)
        d.rounded_rectangle([qx + in_p, qy + in_p, qx + u - in_p, qy + u - in_p], radius=int(rad * 0.6), fill=white)

    d.rounded_rectangle([tr_x, br_y, tr_x + u, br_y + u], radius=rad, fill=white)
    in_b = int(s * 0.05)
    d.rounded_rectangle([tr_x + in_b, br_y + in_b, tr_x + u - in_b, br_y + u - in_b], radius=int(rad * 0.4), fill=(0, 92, 215, 255))
    img.resize((size, size), RESAMPLE_LANCZOS).save(out_path, "PNG", optimize=True)

def ensure_signing_keys(project_root: str):
    for mode in ("release", "debug"):
        sign_dir = os.path.join(project_root, "sign", mode)
        os.makedirs(sign_dir, exist_ok=True)
        priv_path = os.path.join(sign_dir, "private.pem")
        cert_path = os.path.join(sign_dir, "certificate.pem")
        if os.path.exists(priv_path) and os.path.exists(cert_path):
            continue
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = issuer = x509.Name([
            x509.NameAttribute(NameOID.COUNTRY_NAME, "RU"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "QRVelaCards"),
            x509.NameAttribute(NameOID.COMMON_NAME, APP_PACKAGE),
        ])
        now = datetime.now(timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject).issuer_name(issuer).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=3650))
            .sign(key, hashes.SHA256())
        )
        with open(priv_path, "wb") as f:
            f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        with open(cert_path, "wb") as f:
            f.write(cert.public_bytes(serialization.Encoding.PEM))

PINYIN_T9_JS = """var PY_MAP = {
  '2': '啊阿',
  '22': '八把吧巴爸罢霸擦',
  '224': '白百败拜菜才材财采彩猜',
  '226': '办半班般版板伴包保宝报抱薄饱草操槽',
  '2264': '帮棒绑傍仓藏苍',
  '234': '北被备背倍杯悲费非飞肥废',
  '236': '本奔笨分份粉奋',
  '2364': '蹦泵曾层风封丰峰蜂',
  '24': '比笔必币闭碧毕鼻避此次词刺磁辞',
  '242': '茶查差插',
  '2424': '拆柴',
  '2426': '边变便遍编扁辩表标产超朝潮炒',
  '24264': '长常场厂唱',
  '243': '别车彻',
  '2436': '陈晨沉称',
  '24364': '城成程乘',
  '244': '吃持池尺齿',
  '246': '宾滨',
  '2464': '并病冰兵饼',
  '24664': '充冲重虫',
  '2468': '抽仇臭',
  '248': '出初除处储触',
  '24826': '穿传船串',
  '248264': '窗床创',
  '2484': '吹垂',
  '2486': '春纯',
  '26': '安按案暗岸奥澳凹傲博波播伯驳薄玻',
  '28': '不步部布补捕粗醋促',
  '3': '饿额恶鹅',
  '32': '大打达答搭发法罚乏',
  '324': '带代待袋贷戴',
  '326': '但单担淡蛋弹到道导倒岛饭反范',
  '3264': '当党档挡方房放防访仿',
  '33': '的得德',
  '334': '给飞非',
  '3364': '等灯登',
  '34': '地第低底弟帝递',
  '3426': '店电点典垫吊掉调',
  '343': '跌碟',
  '3464': '定订顶盯',
  '348': '丢',
  '3664': '东动冬懂洞',
  '368': '都斗豆抖否',
  '37': '二而儿耳尔',
  '38': '度读独毒渡肚付服福副复富夫父负附府',
  '3826': '短段断端',
  '384': '对队兑',
  '386': '多朵躲顿盾蹲',
  '42': '哈',
  '424': '改该概盖还海害孩',
  '426': '干感敢赶高告搞糕汉寒汗喊好号毫',
  '4264': '刚钢港岗行航',
  '43': '个各格歌哥合和河何喝盒核',
  '434': '给黑',
  '436': '跟根很恨',
  '4364': '更耕横恒',
  '4664': '公工功共供红宏洪虹',
  '468': '够购构狗后候厚猴',
  '48': '古故固股顾鼓湖护互户呼虎',
  '482': '挂瓜刮花话华画划化',
  '4824': '怪坏怀',
  '4826': '关管馆观官惯换还环欢缓',
  '48264': '光广黄荒皇慌',
  '484': '贵规归鬼柜会回惠汇灰辉毁',
  '486': '滚国过果锅婚混火活或货获',
  '52': '卡咖喀拉啦辣',
  '524': '开来',
  '526': '看刊砍考烤蓝兰栏篮老劳',
  '5264': '康抗浪朗廊',
  '53': '可科客克课刻渴乐了',
  '534': '类累雷泪',
  '5364': '冷',
  '54': '机及记几集级极际既计季寄技基里理力立利历礼李丽粒',
  '542': '家加假价架驾佳甲',
  '5426': '建健见间件简检减交教校角脚叫较连联练脸链料聊',
  '54264': '将讲奖降江两量亮良凉粮',
  '543': '接界节解结借姐街列烈猎',
  '546': '进金近仅今紧禁林临邻淋',
  '5464': '京经精静净境镜零领另令灵',
  '548': '九就久旧酒救六流留刘柳',
  '5664': '空控恐龙笼隆',
  '568': '口扣楼漏',
  '58': '局居具举据句苦库哭裤路录陆旅绿律',
  '582': '跨夸',
  '5824': '快块',
  '5826': '卷捐款宽乱卵',
  '58264': '矿框况',
  '583': '决绝觉',
  '584': '亏',
  '586': '军均菌困昆论轮落罗逻',
  '62': '码马吗妈麻拿那哪纳',
  '624': '买卖迈奶耐',
  '626': '满慢漫毛猫帽南男难脑闹',
  '6264': '忙盲囊',
  '63': '么呢',
  '634': '美每没妹煤内',
  '636': '门们',
  '6364': '梦猛盟能',
  '64': '密米迷秘你泥尼拟',
  '6426': '面免棉描秒妙年念鸟',
  '643': '灭捏',
  '646': '民敏您',
  '6464': '名明命鸣宁凝',
  '648': '牛扭纽',
  '66': '模磨末莫摸',
  '668': '某',
  '68': '目木母幕努女',
  '6826': '暖',
  '686': '诺',
  '724': '排牌拍赛',
  '726': '盘判跑泡燃然染绕三散扫',
  '7264': '旁胖让桑',
  '734': '配赔陪',
  '736': '喷人认任森',
  '7364': '朋碰棚仍',
  '74': '批皮疲匹七期起气汽器企日四死丝司私思',
  '742': '沙杀纱洽',
  '7424': '晒',
  '7426': '片偏篇票千前钱签浅桥巧山闪善少烧',
  '74264': '强抢墙枪上商伤尚',
  '743': '切且社设射舍涉',
  '7436': '身深神审申',
  '74364': '生省声升胜',
  '744': '市时事十是实使史室视试识式',
  '746': '品拼频亲琴秦',
  '7464': '平评瓶凭屏请清轻青情晴',
  '7468': '球求秋手收首受售',
  '748': '普铺区去取趣如入速素诉塑书数树属术输熟',
  '7482': '刷',
  '74824': '衰摔',
  '74826': '券全权泉软算酸',
  '748264': '双爽',
  '7483': '缺确却',
  '7484': '瑞岁随碎虽水税睡',
  '7486': '群润所锁缩顺说',
  '7664': '容融荣松送',
  '768': '肉搜',
  '82': '他她它塔踏',
  '824': '台太态抬',
  '826': '谈探碳套桃逃',
  '8264': '堂糖汤躺',
  '83': '特',
  '8364': '疼腾',
  '84': '体提题替梯',
  '8426': '天田甜条跳挑',
  '843': '铁贴',
  '8464': '停听厅亭',
  '8664': '通同统痛桶',
  '868': '头投透',
  '88': '图土突吐途',
  '8826': '团',
  '884': '推退腿',
  '886': '吞托脱',
  '92': '瓦挖杂',
  '924': '外在再载',
  '926': '万完晚碗玩早造',
  '9264': '网王往忘望脏葬',
  '934': '微为位未维卫围喂',
  '936': '文问温闻稳怎',
  '9364': '增赠',
  '94': '西洗系息希习喜一医以已意易义移自字子资',
  '942': '下夏亚压雅牙',
  '9426': '先线现限显小校消笑效研验严眼演药要站展战占找照招',
  '94264': '想向项像箱香阳样养洋央张长章帐账',
  '943': '写谢鞋协业也夜页叶爷这着者折',
  '9436': '真针镇振',
  '94364': '证正政整争',
  '944': '支之只知值直指纸制质',
  '946': '信新心银音因引印',
  '9464': '行型星形兴姓应影硬营迎',
  '94664': '中重种终钟',
  '9468': '周洲州',
  '948': '修休秀需许续序须主住注助祝猪',
  '94826': '选宣专转传赚',
  '948264': '装壮状',
  '9483': '学雪血月约越阅',
  '9484': '追',
  '9486': '寻迅训准桌着',
  '96': '我握',
  '9664': '用永拥总',
  '968': '游有友又右油优邮走',
  '98': '物五无务屋误与于鱼雨租组足族',
  '9826': '员园元院原远愿钻',
  '984': '最嘴罪',
  '986': '尊作做左座坐运云允'
}

export function lookupPinyinT9(digits) {
  var d = String(digits || '')
  if (!d) return []
  var seen = {}
  var out = []
  var addChars = function(str) {
    if (!str) return
    for (var i = 0; i < str.length; i++) {
      var ch = str[i]
      if (!seen[ch]) {
        seen[ch] = true
        out.push(ch)
        if (out.length >= 24) return
      }
    }
  }
  addChars(PY_MAP[d])
  if (out.length < 18) {
    var keys = Object.keys(PY_MAP).sort(function(a, b) { return a.length - b.length })
    for (var j = 0; j < keys.length; j++) {
      if (keys[j] !== d && keys[j].indexOf(d) === 0) {
        addChars(PY_MAP[keys[j]])
        if (out.length >= 24) break
      }
    }
  }
  return out
}
"""

CANVAS_JS = """export class CanvasLite {
  constructor(width, height) {
    this._width = width
    this._height = height
    this.fillStyle = '#000000'
    this.cur_x = 0
    this.cur_y = 0
    this._reinit()
  }
  _reinit() {
    var len = Math.max(1, this._width * this._height)
    this.data = new Uint8Array(len)
    for (var i = 0; i < len; i++) this.data[i] = 255
  }
  _getPixel(x, y) {
    if (x < 0 || y < 0 || x >= this._width || y >= this._height) return 255
    return this.data[y * this._width + x]
  }
  _putPixel(x, y, v) {
    if (x < 0 || y < 0 || x >= this._width || y >= this._height) return
    this.data[y * this._width + x] = v
  }
  getContext() { return this }
  save() {}
  restore() { this.cur_x = 0; this.cur_y = 0 }
  translate(x, y) { this.cur_x = x; this.cur_y = y }
  clearRect(x, y, w, h) {
    for (var i = this.cur_x + x; i < this.cur_x + x + w; i++) {
      for (var j = this.cur_y + y; j < this.cur_y + y + h; j++) this._putPixel(i, j, 255)
    }
  }
  fillRect(x, y, w, h) {
    var col = (this.fillStyle === '#000000' || this.fillStyle === '#000' || this.fillStyle === 'black') ? 0 : 255
    var x0 = Math.floor(this.cur_x + x), y0 = Math.floor(this.cur_y + y)
    var x1 = Math.floor(x0 + w), y1 = Math.floor(y0 + h)
    for (var j = y0; j < y1; j++) {
      for (var i = x0; i < x1; i++) this._putPixel(i, j, col)
    }
  }
  get width() { return this._width }
  set width(v) { this._width = v; this._reinit() }
  get height() { return this._height }
  set height(v) { this._height = v; this._reinit() }
}
"""

FORMAT_JS = """function softWrapSegment(seg, maxLine) {
  if (seg.length <= maxLine) return seg
  var lines = []
  var cur = ''
  for (var i = 0; i < seg.length; i++) {
    cur += seg[i]
    if (cur.length >= maxLine) {
      var splitAt = -1
      var seps = ['@', '.', '-', '_', '/']
      for (var j = cur.length - 1; j >= Math.floor(maxLine / 3); j--) {
        if (seps.indexOf(cur[j]) !== -1) { splitAt = j + 1; break }
      }
      if (splitAt > 0) {
        lines.push(cur.slice(0, splitAt))
        cur = cur.slice(splitAt)
      } else {
        lines.push(cur)
        cur = ''
      }
    }
  }
  if (cur) lines.push(cur)
  return lines.join('\\n')
}

export function formatHriDisplay(rawText, fmt, autoFormat) {
  var s = String(rawText || '').trim()
  if (!s) return ''
  if (!autoFormat) return s
  if (/^\\d+$/.test(s)) {
    var n = s.length
    if (n === 16) return s.slice(0, 4) + ' ' + s.slice(4, 8) + '\\n' + s.slice(8, 12) + ' ' + s.slice(12, 16)
    if (n === 13 && fmt === 'EAN13') return s[0] + ' ' + s.slice(1, 7) + ' ' + s.slice(7, 13)
    if (n === 12) return s.slice(0, 4) + ' ' + s.slice(4, 8) + ' ' + s.slice(8, 12)
    if (n === 11 && (s[0] === '7' || s[0] === '8')) {
      return s[0] + ' ' + s.slice(1, 4) + ' ' + s.slice(4, 7) + ' ' + s.slice(7, 9) + ' ' + s.slice(9, 11)
    }
    if (n === 10) return s.slice(0, 3) + ' ' + s.slice(3, 6) + ' ' + s.slice(6, 8) + ' ' + s.slice(8, 10)
    if (n === 9)  return s.slice(0, 3) + ' ' + s.slice(3, 6) + ' ' + s.slice(6, 9)
    if (n === 8)  return s.slice(0, 4) + ' ' + s.slice(4, 8)
    if (n === 7)  return s.slice(0, 3) + ' ' + s.slice(3, 7)
    if (n === 6)  return s.slice(0, 3) + ' ' + s.slice(3, 6)
    if (n > 16) {
      var out = ''
      for (var i = 0; i < n; i += 4) {
        if (i > 0) out += (i % 12 === 0) ? '\\n' : ' '
        out += s.slice(i, i + 4)
      }
      return out
    }
    return s
  }
  if (fmt === 'QR' && s.indexOf(' ') === -1 && s.length > 13 && s.length <= 52) {
    return softWrapSegment(s, 13)
  }
  return s
}
"""

BARCODE_GEN_VECTOR_JS = """import { CanvasLite } from './canvas'
import { JsBarcode } from '../third-party/JsBarcode/JsBarcode'
import { drawInt2of5 } from './int2of5'

export function build1DBarRuns(format, value) {
  var bits = []
  if (format === 'INT2OF5') {
    var rawI25 = new CanvasLite(1, 1)
    drawInt2of5(String(value || ''), rawI25)
    for (var m = 0; m < rawI25.height; m++) {
      bits.push(rawI25._getPixel(0, m) === 0 ? 1 : 0)
    }
  } else {
    var raw = new CanvasLite(1, 1)
    JsBarcode(raw, String(value || ''), {
      format: format,
      flat: true,
      height: 1,
      width: 1,
      margin: 0,
      displayValue: false
    })
    for (var idx = raw.width - 1; idx >= 0; idx--) {
      bits.push(raw._getPixel(idx, 0) === 0 ? 1 : 0)
    }
  }

  var nMods = bits.length
  if (nMods <= 0) throw new Error('Empty barcode')

  var quietEnd = 12
  var maxBarsH = 488
  var scale = Math.max(1, Math.floor(maxBarsH / nMods))
  var totalH = nMods * scale + quietEnd * 2

  var bars = []
  var i = 0
  while (i < nMods) {
    if (bits[i] === 1) {
      var start = i
      while (i < nMods && bits[i] === 1) i++
      bars.push({
        id: 'b' + start,
        y: quietEnd + start * scale,
        h: (i - start) * scale
      })
    } else {
      i++
    }
  }
  return { bars: bars, totalH: totalH }
}
"""

STORAGE_JS = """import file from '@system.file'

var WALLET_URI = 'internal://files/wallet_v2.json'
var WALLET_BAK_URI = 'internal://files/wallet_v2.json.bak'

function defaultState() {
  return {
    lang: 'en',
    maxBrightness: true,
    rememberLast: false,
    autoFormat: true,
    lastCardId: '',
    hiddenIds: [],
    orderIds: [],
    userCards: []
  }
}

function parseState(rawText) {
  if (!rawText) return null
  try {
    var p = JSON.parse(rawText)
    if (!p || typeof p !== 'object') return null
    return {
      lang: (p.lang === 'ru' || p.lang === 'zh') ? p.lang : 'en',
      maxBrightness: (p.maxBrightness !== undefined) ? !!p.maxBrightness : true,
      rememberLast: !!p.rememberLast,
      autoFormat: (p.autoFormat !== undefined) ? !!p.autoFormat : true,
      lastCardId: String(p.lastCardId || ''),
      hiddenIds: Array.isArray(p.hiddenIds) ? p.hiddenIds : [],
      orderIds: Array.isArray(p.orderIds) ? p.orderIds : [],
      userCards: Array.isArray(p.userCards) ? p.userCards : []
    }
  } catch (e) {
    return null
  }
}

export function loadUserState(cb) {
  var fallbackRead = function() {
    file.readText({
      uri: WALLET_BAK_URI,
      success: function(resBak) {
        var stBak = parseState(resBak && resBak.text)
        if (stBak) {
          file.writeText({ uri: WALLET_URI, text: resBak.text })
          cb(stBak)
        } else {
          cb(defaultState())
        }
      },
      fail: function() { cb(defaultState()) }
    })
  }
  file.readText({
    uri: WALLET_URI,
    success: function(res) {
      var st = parseState(res && res.text)
      if (st) cb(st)
      else fallbackRead()
    },
    fail: fallbackRead
  })
}

export function saveUserState(state, onOk, onFail) {
  var payload = JSON.stringify({
    lang: (state.lang === 'ru' || state.lang === 'zh') ? state.lang : 'en',
    maxBrightness: state.maxBrightness !== undefined ? !!state.maxBrightness : true,
    rememberLast: !!state.rememberLast,
    autoFormat: state.autoFormat !== undefined ? !!state.autoFormat : true,
    lastCardId: String(state.lastCardId || ''),
    hiddenIds: state.hiddenIds || [],
    orderIds: state.orderIds || [],
    userCards: state.userCards || []
  })
  file.writeText({
    uri: WALLET_BAK_URI,
    text: payload,
    complete: function() {
      file.writeText({
        uri: WALLET_URI,
        text: payload,
        success: function() { if (onOk) onOk() },
        fail: function(d, c) { if (onFail) onFail(d, c) }
      })
    }
  })
}

export function deleteCardPngs(card) {
  if (!card || card.isStarter || card.format === 'QR') return
  try { file.delete({ uri: 'internal://files/' + card.id + '_light.png' }) } catch (e) {}
  try { file.delete({ uri: 'internal://files/' + card.id + '_dark.png' }) } catch (e) {}
}

export function buildAllCards(starterCards, userState) {
  var hiddenMap = {}
  var hidden = userState.hiddenIds || []
  for (var i = 0; i < hidden.length; i++) hiddenMap[hidden[i]] = true

  var byId = {}
  var defaultList = []
  for (var j = 0; j < starterCards.length; j++) {
    var s = starterCards[j]
    if (!hiddenMap[s.id]) {
      byId[s.id] = s
      defaultList.push(s)
    }
  }
  var u = userState.userCards || []
  for (var k = 0; k < u.length; k++) {
    byId[u[k].id] = u[k]
    defaultList.push(u[k])
  }

  var order = userState.orderIds || []
  if (!order.length) return defaultList

  var ordered = []
  var used = {}
  for (var m = 0; m < order.length; m++) {
    var oid = order[m]
    if (byId[oid] && !used[oid]) {
      ordered.push(byId[oid])
      used[oid] = true
    }
  }
  for (var n = 0; n < defaultList.length; n++) {
    if (!used[defaultList[n].id]) ordered.push(defaultList[n])
  }
  return ordered
}

export function buildCompactBackupChunks(cards) {
  var codeMap = { 'QR': 'q', 'CODE128': 'c', 'EAN13': 'e', 'EAN8': '8', 'CODE39': '3', 'INT2OF5': 'i' }
  var lines = []
  for (var i = 0; i < cards.length; i++) {
    var c = cards[i]
    var t = codeMap[c.format] || 'q'
    var title = String(c.title || '').replace(/[|\\r\\n]/g, ' ')
    var val = String(c.value || '').replace(/\\r/g, '\\\\r').replace(/\\n/g, '\\\\n').replace(/\\|/g, '')
    var sub = String(c.subtitle || '').replace(/[|\\r\\n]/g, ' ')
    if (c.noteMode === 'custom') lines.push(t + ' | ' + title + ' | ' + val + ' | ' + (sub || '-'))
    else if (sub && sub !== val) lines.push(t + ' | ' + title + ' | ' + val + ' | ' + sub)
    else lines.push(t + ' | ' + title + ' | ' + val)
  }
  if (lines.length === 0) return []
  var chunks = []
  var cur = ''
  for (var j = 0; j < lines.length; j++) {
    var next = cur ? (cur + '\\n' + lines[j]) : lines[j]
    if (next.length > 180 && cur) { chunks.push(cur); cur = lines[j] }
    else cur = next
  }
  if (cur) chunks.push(cur)
  return chunks
}
"""

I18N_JS = """var DICT = {
  en: {
    emptyTitle: 'No cards',
    emptyHint: 'Add cards in Settings',
    openBtn: 'Settings',
    settingsHdr: 'Settings',
    maxBrightLbl: 'Max bright',
    rememberLbl: 'Remember',
    autoFmtLbl: 'Digit groups',
    langBtn: 'Lang: English',
    addCard: '+ Add card',
    qrBackup: 'QR Backup',
    resetOrder: 'Reset order',
    restoreStarter: 'Restore start',
    cardsListHdr: 'All cards:',
    newCard: 'New card',
    editCard: 'Edit card',
    nameLbl: 'Name',
    typeLbl: 'Code type',
    qrDarkLbl: 'QR Black',
    qrLightLbl: 'QR White',
    codeLbl: 'Code / Value',
    noteLbl: 'Subtitle',
    autoPrefix: 'Auto: ',
    emptyNote: '(none)',
    tapToEnter: 'Tap...',
    saveBtn: 'Save',
    saving: 'Saving...',
    errName: 'Enter name',
    errCode: 'Enter code',
    errAscii: '1D: Latin/digits only',
    errEan13: 'Need 12-13 digits',
    errEan8: 'Need 7-8 digits',
    errI25: 'INT2OF5: digits only',
    errBarcode: 'Invalid barcode value',
    kbName: 'Name',
    kbCode: 'Code',
    kbNote: 'Subtitle',
    kbBack: 'BACK',
    cardPos: 'Card ',
    ofLbl: ' of ',
    upBtn: 'Move up',
    downBtn: 'Move down',
    editBtn: 'Edit card',
    delBtn: 'Delete card',
    hideBtn: 'Hide card',
    confirmBtn: 'Confirm?',
    allSettings: 'All settings',
    onlyNew: 'Custom only',
    allCards: 'All cards',
    tapNext: 'Tap for next',
    noCustom: 'No custom cards',
    tapTopAll: 'Tap top for All'
  },
  ru: {
    emptyTitle: 'Нет карт',
    emptyHint: 'Добавьте карту в Настройках',
    openBtn: 'Настройки',
    settingsHdr: 'Настройки',
    maxBrightLbl: 'Яркость 100%',
    rememberLbl: 'Помнить код',
    autoFmtLbl: 'Блоки цифр',
    langBtn: 'Язык: Русский',
    addCard: '+ Добавить',
    qrBackup: 'Бэкап в QR',
    resetOrder: 'Сброс порядка',
    restoreStarter: 'Вернуть старт',
    cardsListHdr: 'Все карты:',
    newCard: 'Новая карта',
    editCard: 'Изменение',
    nameLbl: 'Название',
    typeLbl: 'Тип кода',
    qrDarkLbl: 'QR Чёрный',
    qrLightLbl: 'QR Белый',
    codeLbl: 'Номер / Код',
    noteLbl: 'Подпись',
    autoPrefix: 'Авто: ',
    emptyNote: '(пусто)',
    tapToEnter: 'Нажмите...',
    saveBtn: 'Сохранить',
    saving: 'Сохраняю...',
    errName: 'Введите название',
    errCode: 'Введите код',
    errAscii: '1D: латиница/цифры',
    errEan13: 'Нужно 12-13 цифр',
    errEan8: 'Нужно 7-8 цифр',
    errI25: 'INT2OF5: только цифры',
    errBarcode: 'Неверный код штрихкода',
    kbName: 'Имя',
    kbCode: 'Код',
    kbNote: 'Подп.',
    kbBack: 'НАЗ',
    cardPos: 'Карта ',
    ofLbl: ' из ',
    upBtn: 'Поднять выше',
    downBtn: 'Опустить ниже',
    editBtn: 'Изменить',
    delBtn: 'Удалить',
    hideBtn: 'Скрыть',
    confirmBtn: 'Точно?',
    allSettings: 'Все настройки',
    onlyNew: 'Только новые',
    allCards: 'Все карты',
    tapNext: 'Тап — след.',
    noCustom: 'Нет ручных карт',
    tapTopAll: 'Нажмите сверху "Все"'
  },
  zh: {
    emptyTitle: '暂无卡片',
    emptyHint: '请在设置中添加卡片',
    openBtn: '设置',
    settingsHdr: '设置',
    maxBrightLbl: '最高亮度',
    rememberLbl: '记住卡片',
    autoFmtLbl: '数字分段',
    langBtn: '语言: 简体中文',
    addCard: '+ 添加卡片',
    qrBackup: '二维码备份',
    resetOrder: '重置排序',
    restoreStarter: '恢复默认',
    cardsListHdr: '所有卡片:',
    newCard: '新建卡片',
    editCard: '编辑卡片',
    nameLbl: '名称',
    typeLbl: '码类型',
    qrDarkLbl: 'QR 黑底',
    qrLightLbl: 'QR 白底',
    codeLbl: '卡号 / 内容',
    noteLbl: '副标题',
    autoPrefix: '自动: ',
    emptyNote: '(无)',
    tapToEnter: '点击输入...',
    saveBtn: '保存',
    saving: '保存中...',
    errName: '请输入名称',
    errCode: '请输入内容',
    errAscii: '1D码仅支持英文/数字',
    errEan13: '需 12-13 位数字',
    errEan8: '需 7-8 位数字',
    errI25: 'INT2OF5 仅支持数字',
    errBarcode: '条码格式无效',
    kbName: '名称',
    kbCode: '卡号',
    kbNote: '副标题',
    kbBack: '返回',
    cardPos: '第 ',
    ofLbl: ' / ',
    upBtn: '上移',
    downBtn: '下移',
    editBtn: '编辑',
    delBtn: '删除',
    hideBtn: '隐藏',
    confirmBtn: '确认?',
    allSettings: '全部设置',
    onlyNew: '仅自定义',
    allCards: '全部卡片',
    tapNext: '点击下一张',
    noCustom: '暂无自定义卡片',
    tapTopAll: '点击顶部切换全部'
  }
}

export function getLang(appDef) {
  var l = appDef && appDef.userState && appDef.userState.lang
  return (l === 'ru' || l === 'zh') ? l : 'en'
}

export function tr(lang, key) {
  var l = (lang === 'ru' || lang === 'zh') ? lang : 'en'
  return DICT[l][key] || DICT.en[key] || key
}
"""

DETAIL_UX = """<template>
  <div class="root"
       ontouchstart="onTouchStart"
       ontouchend="onTouchEnd"
       ontouchcancel="onTouchCancel">
    <stack class="stack">

      <div if="{{totalCards === 0}}" class="empty-slide">
        <text class="empty-title">{{lblEmptyTitle}}</text>
        <text class="empty-hint">{{lblEmptyHint}}</text>
        <div class="empty-btn" onclick="openSettings">
          <text class="empty-btn-txt">{{lblOpen}}</text>
        </div>
      </div>

      <div elif="{{curKind === 'img'}}" class="img-box">
        <image class="full-img" src="{{curSrc}}"></image>
      </div>

      <div elif="{{curKind === 'qr'}}" class="qr-box-wrap" style="background-color: {{curBg}};">
        <text class="{{titleCls}}" style="color: {{curFg}};">{{curTitle}}</text>
        <div class="qr-box">
          <qrcode value="{{curValue}}"
                  style="width: {{curQrPx}}px; height: {{curQrPx}}px; color: {{curFg}}; background-color: {{curBg}};"></qrcode>
        </div>
        <text if="{{curHasSub}}" class="{{subCls}}" style="color: {{curFg}};">{{curSubtitle}}</text>
      </div>

      <div else class="bc-box-wrap">
        <stack class="bc-stack">
          <div class="bc-center">
            <div class="bc-vec-box" style="height: {{curBcH}}px;">
              <div for="{{curBars}}" tid="id" class="bc-bar" style="top: {{$item.y}}px; height: {{$item.h}}px;"></div>
            </div>
          </div>
          <text class="bc-side-left">{{curLeftText}}</text>
          <text if="{{curHasRight}}" class="bc-side-right">{{curRightText}}</text>
        </stack>
      </div>

      <div if="{{totalCards > 1}}" class="peek-top" onclick="prevCardTap"></div>
      <div if="{{totalCards > 1}}" class="peek-bot" onclick="nextCardTap"></div>

      <div if="{{dotsVisible}}" class="dots-col">
        <div for="{{dotList}}" class="{{$item.cls}}"></div>
      </div>

    </stack>
  </div>
</template>

<script>
import router from '@system.router'
import vibrator from '@system.vibrator'
import brightness from '@system.brightness'
import { saveUserState } from '../../utils/storage'
import { formatHriDisplay } from '../../utils/format'
import { build1DBarRuns } from '../../utils/barcode_gen'
import { getLang, tr } from '../../utils/i18n'

function calcQrPx(val) {
  var len = 0
  try { len = unescape(encodeURIComponent(String(val || ''))).length } catch (e) { len = String(val || '').length }
  if (len <= 17) return 189
  if (len <= 32) return 200
  if (len <= 53) return 174
  if (len <= 78) return 198
  return 185
}

export default {
  protected: {
    currentIndex: 0
  },
  private: {
    totalCards: 0,
    curKind: 'img',
    curCardId: '',
    curSrc: '',
    curTitle: '',
    titleCls: 'qr-title-2',
    curValue: '',
    curQrPx: 189,
    curSubtitle: '',
    curHasSub: false,
    subCls: 'qr-sub-2',
    curBg: '#000000',
    curFg: '#ffffff',
    curBcH: 400,
    curBars: [],
    curLeftText: '',
    curRightText: '',
    curHasRight: true,
    lblEmptyTitle: 'No cards',
    lblEmptyHint: '',
    lblOpen: 'Settings',
    dotsVisible: false,
    dotList: [],
    scrollPaused: false,
    _tScrollBuf: '',
    _sScrollBuf: '',
    _lScrollBuf: '',
    _rScrollBuf: '',
    _tOff: 0,
    _sOff: 0,
    _lOff: 0,
    _rOff: 0,
    _hasScroll: false,
    _scrollTimer: null,
    _origBrightness: undefined,
    _initDone: false,
    _touchActive: false,
    _sx: 0,
    _sy: 0,
    _lastActiveAt: 0,
    _screenTimer: null,
    _exitTimer: null,
    _dotsTimer: null,
    _tapCount: 0,
    _lastTapAt: 0,
    _opening: false
  },
  onInit: function() {
    var self = this
    this._lastActiveAt = Date.now()
    this.applyLabels()
    this.renderCurrentCard()
    this.touchPulse()

    this.$app.$def.refreshCards(function(cards) {
      var st = self.$app.$def.userState || {}
      if (!self._initDone) {
        self._initDone = true
        if (st.rememberLast && st.lastCardId && cards.length > 0) {
          for (var i = 0; i < cards.length; i++) {
            if (cards[i].id === st.lastCardId) { self.currentIndex = i; break }
          }
        }
      }
      self.applyLabels()
      self.applyMaxBrightnessIfEnabled()
      self.renderCurrentCard()
      if (cards.length > 0) self.flashDots()
    })
  },
  onShow: function() {
    this._opening = false
    if (this._lastActiveAt && (Date.now() - this._lastActiveAt > 300000)) {
      this.exitApp()
      return
    }
    var self = this
    this.$app.$def.refreshCards(function(cards) {
      self.applyLabels()
      self.applyMaxBrightnessIfEnabled()
      var jumpId = self.$app.$def.jumpToCardId
      if (jumpId) {
        self.$app.$def.jumpToCardId = ''
        for (var i = 0; i < cards.length; i++) {
          if (cards[i].id === jumpId) { self.currentIndex = i; break }
        }
      }
      self.renderCurrentCard()
    })
    this.touchPulse()
  },
  onHide: function() {
    this.stopScrollTimer()
    this.saveRememberedCard()
    this.restoreBrightness()
    this.keepAwake(false)
    if (this._screenTimer) { clearTimeout(this._screenTimer); this._screenTimer = null }
  },
  onDestroy: function() {
    this.stopScrollTimer()
    this.saveRememberedCard()
    this.restoreBrightness()
    this.keepAwake(false)
    if (this._screenTimer) { clearTimeout(this._screenTimer); this._screenTimer = null }
    if (this._exitTimer) { clearTimeout(this._exitTimer); this._exitTimer = null }
    if (this._dotsTimer) { clearTimeout(this._dotsTimer); this._dotsTimer = null }
  },
  applyLabels: function() {
    var l = getLang(this.$app.$def)
    this.lblEmptyTitle = tr(l, 'emptyTitle')
    this.lblEmptyHint = tr(l, 'emptyHint')
    this.lblOpen = tr(l, 'openBtn')
  },
  saveRememberedCard: function() {
    var st = this.$app.$def.userState
    if (st && st.rememberLast && this.curCardId && st.lastCardId !== this.curCardId) {
      st.lastCardId = this.curCardId
      saveUserState(st)
    }
  },
  applyMaxBrightnessIfEnabled: function() {
    var st = this.$app.$def.userState
    if (st && st.maxBrightness === false) return
    var self = this
    try {
      brightness.getValue({
        success: function(d) {
          if (self._origBrightness === undefined && d && typeof d.value === 'number') {
            self._origBrightness = d.value
          }
          brightness.setValue({ value: 255 })
        },
        fail: function() { brightness.setValue({ value: 255 }) }
      })
    } catch (e) {}
  },
  restoreBrightness: function() {
    try {
      if (this._origBrightness !== undefined) {
        brightness.setValue({ value: this._origBrightness })
        this._origBrightness = undefined
      }
    } catch (e) {}
  },
  stopScrollTimer: function() {
    if (this._scrollTimer) { clearInterval(this._scrollTimer); this._scrollTimer = null }
    this._tScrollBuf = ''; this._sScrollBuf = ''; this._lScrollBuf = ''; this._rScrollBuf = ''
    this._tOff = 0; this._sOff = 0; this._lOff = 0; this._rOff = 0
    this._hasScroll = false
    this.scrollPaused = false
  },
  startSafeWindowScroll: function() {
    if (!this._hasScroll) return
    var self = this
    this._scrollTimer = setInterval(function() {
      if (self.scrollPaused) return
      if (self._tScrollBuf) {
        self._tOff = (self._tOff + 1) % self._tScrollBuf.length
        var t2 = self._tScrollBuf + self._tScrollBuf
        self.curTitle = t2.slice(self._tOff, self._tOff + 11)
      }
      if (self._sScrollBuf) {
        self._sOff = (self._sOff + 1) % self._sScrollBuf.length
        var s2 = self._sScrollBuf + self._sScrollBuf
        self.curSubtitle = s2.slice(self._sOff, self._sOff + 14)
      }
      if (self._lScrollBuf) {
        self._lOff = (self._lOff + 1) % self._lScrollBuf.length
        var l2 = self._lScrollBuf + self._lScrollBuf
        self.curLeftText = l2.slice(self._lOff, self._lOff + 28)
      }
      if (self._rScrollBuf) {
        self._rOff = (self._rOff + 1) % self._rScrollBuf.length
        var r2 = self._rScrollBuf + self._rScrollBuf
        self.curRightText = r2.slice(self._rOff, self._rOff + 30)
      }
    }, 260)
  },
  renderCurrentCard: function() {
    this.stopScrollTimer()
    var cards = this.$app.$def.allCards || []
    var st = this.$app.$def.userState || {}
    var autoFmt = (st.autoFormat !== undefined) ? !!st.autoFormat : true
    this.totalCards = cards.length

    if (this.totalCards === 0) {
      this.curCardId = ''
      this.dotsVisible = false
      return
    }

    if (this.currentIndex < 0 || this.currentIndex >= this.totalCards) {
      this.currentIndex = 0
    }

    var c = cards[this.currentIndex]
    var isQr = (c.format === 'QR')
    var theme = isQr ? (c.theme === 'light' ? 'light' : 'dark') : 'light'
    this.curCardId = c.id

    if (c.isStarter) {
      this.curKind = 'img'
      this.curSrc = (isQr && theme === 'light') ? c.lightSrc : (isQr ? c.darkSrc : c.lightSrc)
    } else if (isQr) {
      this.curKind = 'qr'
      var rawTitle = String(c.title || '')
      if (rawTitle.length > 22) {
        this._tScrollBuf = rawTitle + '   '
        this.curTitle = this._tScrollBuf.slice(0, 11)
        this.titleCls = 'qr-title-1'
        this._hasScroll = true
      } else {
        this.curTitle = rawTitle
        this.titleCls = 'qr-title-2'
      }

      this.curValue = String(c.value || '')
      this.curQrPx = calcQrPx(this.curValue)
      var rawSub = String(c.subtitle !== undefined ? c.subtitle : '').trim()
      if (!rawSub) {
        this.curSubtitle = ''
        this.curHasSub = false
      } else if (rawSub.length > 52) {
        var flatSub = rawSub.replace(/[\\r\\n]+/g, ' ')
        this._sScrollBuf = flatSub + '   '
        this.curSubtitle = this._sScrollBuf.slice(0, 14)
        this.subCls = 'qr-sub-1'
        this.curHasSub = true
        this._hasScroll = true
      } else {
        var dispSub = formatHriDisplay(rawSub, 'QR', autoFmt)
        this.curSubtitle = dispSub
        this.curHasSub = (dispSub.length > 0)
        if (dispSub.length <= 10 && dispSub.indexOf('\\n') === -1) this.subCls = 'qr-sub-1'
        else if (dispSub.length <= 22) this.subCls = 'qr-sub-2'
        else if (dispSub.length <= 38) this.subCls = 'qr-sub-3'
        else this.subCls = 'qr-sub-4'
      }
      this.curBg = (theme === 'light') ? '#ffffff' : '#000000'
      this.curFg = (theme === 'light') ? '#000000' : '#ffffff'
    } else {
      this.curKind = 'bc'
      try {
        var res = build1DBarRuns(c.format, c.value)
        this.curBars = res.bars
        this.curBcH = res.totalH
      } catch (e) {
        this.curBars = []
        this.curBcH = 200
      }

      var bcTitle = String(c.title || '')
      if (bcTitle.length > 30) {
        this._lScrollBuf = bcTitle + '   '
        this.curLeftText = this._lScrollBuf.slice(0, 28)
        this._hasScroll = true
      } else {
        this.curLeftText = bcTitle
      }

      var subRaw = String(c.subtitle !== undefined ? c.subtitle : '').trim()
      if (!subRaw) {
        this.curRightText = ''
        this.curHasRight = false
      } else {
        var subDisp = formatHriDisplay(subRaw, c.format, autoFmt).replace(/[\\r\\n]+/g, ' ')
        if (subDisp.length <= 32) {
          this.curRightText = subDisp
        } else {
          this._rScrollBuf = subDisp + '   '
          this.curRightText = this._rScrollBuf.slice(0, 30)
          this._hasScroll = true
        }
        this.curHasRight = true
      }
    }

    this.startSafeWindowScroll()
    this.updateDots()
  },
  prevCardTap: function() { this.stepCard(-1) },
  nextCardTap: function() { this.stepCard(1) },
  updateDots: function() {
    var list = []
    for (var i = 0; i < this.totalCards; i++) {
      list.push({ cls: (i === this.currentIndex) ? 'dot dot-norm' : 'dot dot-off' })
    }
    this.dotList = list
  },
  flashDots: function() {
    if (this.totalCards <= 0) return
    var self = this
    this.updateDots()
    this.dotsVisible = true
    if (this._dotsTimer) clearTimeout(this._dotsTimer)
    this._dotsTimer = setTimeout(function() { self.dotsVisible = false }, 1200)
  },
  keepAwake: function(enable) {
    try { brightness.setKeepScreenOn({ keepScreenOn: enable }) } catch (e) {}
  },
  touchPulse: function() {
    var self = this
    this._lastActiveAt = Date.now()
    this.keepAwake(true)
    if (this._screenTimer) clearTimeout(this._screenTimer)
    this._screenTimer = setTimeout(function() { self.keepAwake(false) }, 40000)
    if (this._exitTimer) clearTimeout(this._exitTimer)
    this._exitTimer = setTimeout(function() { self.exitApp() }, 300000)
  },
  onTouchStart: function(e) {
    this.touchPulse()
    var pt = (e && e.touches && e.touches[0]) || (e && e.changedTouches && e.changedTouches[0])
    if (!pt) return
    this._touchActive = true
    this._sx = pt.clientX
    this._sy = pt.clientY
  },
  onTouchCancel: function() { this._touchActive = false },
  onTouchEnd: function(e) {
    if (!this._touchActive) return
    this._touchActive = false
    var pt = (e && e.changedTouches && e.changedTouches[0]) || (e && e.touches && e.touches[0])
    if (!pt) return

    var dx = pt.clientX - this._sx
    var dy = pt.clientY - this._sy
    var ax = Math.abs(dx)
    var ay = Math.abs(dy)

    if (ax < 24 && ay < 24) {
      this.handleTap()
      return
    }
    if (dx < -55 && ax > ay * 1.4) {
      this.openCardMenu()
      return
    }
    if (dx > 42 && ax > ay * 1.35) {
      this.exitApp()
      return
    }
    if (ay > 42 && ay > ax * 1.35 && this.totalCards > 1) {
      this.stepCard(dy < 0 ? 1 : -1)
    }
  },
  stepCard: function(delta) {
    this._tapCount = 0
    this.currentIndex = (this.currentIndex + delta + this.totalCards) % this.totalCards
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    this.renderCurrentCard()
    this.flashDots()
  },
  openCardMenu: function() {
    if (this._opening || !this.curCardId) return
    this._opening = true
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    router.push({ uri: '/pages/cardmenu', params: { cardId: this.curCardId } })
  },
  openSettings: function() {
    if (this._opening) return
    this._opening = true
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    router.push({ uri: '/pages/manage' })
  },
  handleTap: function() {
    if (this._opening) return
    if (this._hasScroll) {
      this.scrollPaused = !this.scrollPaused
    }
    var now = Date.now()
    if (now - this._lastTapAt < 650) this._tapCount++
    else this._tapCount = 1
    this._lastTapAt = now
    if (this._tapCount >= 3 && this.curCardId) {
      this._tapCount = 0
      this.openCardMenu()
    }
  },
  onBackPress: function() {
    this.exitApp()
    return true
  },
  exitApp: function() {
    this.stopScrollTimer()
    this.saveRememberedCard()
    this.restoreBrightness()
    this.keepAwake(false)
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    try {
      if (this.$app && typeof this.$app.exit === 'function') this.$app.exit()
      else router.back()
    } catch (e) {
      try { router.back() } catch (e2) {}
    }
  }
}
</script>

<style>
.root { width: 212px; height: 100%; background-color: #000000; }
.stack { width: 212px; height: 100%; }
.empty-slide { width: 212px; height: 100%; background-color: #000000; flex-direction: column; justify-content: center; align-items: center; }
.empty-title { color: #ffffff; font-size: 28px; font-weight: bold; margin-bottom: 12px; }
.empty-hint { width: 192px; color: #8e8e93; font-size: 20px; text-align: center; lines: 3; }
.empty-btn { width: 184px; height: 64px; margin-top: 24px; border-radius: 32px; background-color: #0a84ff; justify-content: center; align-items: center; }
.empty-btn-txt { color: #ffffff; font-size: 24px; font-weight: bold; }
.img-box { width: 212px; height: 512px; justify-content: center; align-items: center; }
.full-img { width: 212px; height: 512px; object-fit: contain; }
.qr-box-wrap { width: 212px; height: 512px; flex-direction: column; justify-content: center; align-items: center; padding-bottom: 10px; }
.qr-title-1 { width: 196px; font-size: 26px; font-weight: bold; text-align: center; lines: 1; margin-bottom: 10px; }
.qr-title-2 { width: 196px; font-size: 28px; font-weight: bold; text-align: center; lines: 2; margin-bottom: 10px; }
.qr-box { width: 204px; height: 200px; justify-content: center; align-items: center; }
.qr-sub-1 { width: 198px; font-size: 26px; font-weight: bold; text-align: center; lines: 1; margin-top: 10px; }
.qr-sub-2 { width: 198px; font-size: 24px; font-weight: bold; text-align: center; lines: 2; margin-top: 10px; }
.qr-sub-3 { width: 198px; font-size: 22px; font-weight: bold; text-align: center; lines: 3; margin-top: 8px; }
.qr-sub-4 { width: 198px; font-size: 20px; font-weight: bold; text-align: center; lines: 4; margin-top: 6px; }
.bc-box-wrap { width: 212px; height: 512px; background-color: #ffffff; }
.bc-stack { width: 212px; height: 100%; }
.bc-center { width: 212px; height: 100%; justify-content: center; align-items: center; }
.bc-vec-box { width: 132px; background-color: #ffffff; position: relative; }
.bc-bar { position: absolute; left: 6px; width: 120px; background-color: #000000; }
.bc-side-left {
  position: absolute; left: 6px; top: 472px; width: 432px; height: 32px;
  color: #000000; font-size: 24px; font-weight: bold; text-align: center; lines: 1;
  transform-origin: 0px 0px; transform: rotate(-90deg);
}
.bc-side-right {
  position: absolute; left: 172px; top: 472px; width: 432px; height: 32px;
  color: #000000; font-size: 22px; font-weight: bold; text-align: center; lines: 1;
  transform-origin: 0px 0px; transform: rotate(-90deg);
}
.peek-top { position: absolute; top: 0px; left: 0px; width: 212px; height: 56px; }
.peek-bot { position: absolute; bottom: 0px; left: 0px; width: 212px; height: 56px; }
.dots-col { position: absolute; right: 3px; top: 196px; width: 7px; flex-direction: column; align-items: center; }
.dot { margin-bottom: 6px; border-radius: 3px; }
.dot-off { width: 5px; height: 5px; background-color: rgba(142, 142, 147, 0.55); }
.dot-norm { width: 7px; height: 14px; background-color: #0a84ff; }
</style>
"""

CARDMENU_UX = """<template>
  <div class="page" onswipe="onSwipe" ontouchstart="keepAwakePulse">
    <list class="list">
      <list-item type="hdr" class="hdr-item">
        <text class="hdr-title">{{cardTitle}}</text>
        <text class="hdr-sub">{{posText}} • {{cardFmt}}</text>
      </list-item>

      <list-item type="up" class="action-item" onclick="moveUp">
        <text class="item-txt">▲ {{L.upBtn}}</text>
      </list-item>

      <list-item type="dn" class="action-item" onclick="moveDown">
        <text class="item-txt">▼ {{L.downBtn}}</text>
      </list-item>

      <list-item type="ed" class="action-blue" onclick="editCard">
        <text class="item-txt">{{L.editBtn}}</text>
      </list-item>

      <list-item type="dl" class="{{confirming ? 'action-del2' : 'action-del'}}" onclick="onDeleteTap">
        <text class="item-txt">{{confirming ? L.confirmBtn : (isStarter ? L.hideBtn : L.delBtn)}}</text>
      </list-item>

      <list-item type="sp" class="spacer"></list-item>

      <list-item type="st" class="action-item" onclick="openAllSettings">
        <text class="item-txt">{{L.allSettings}}</text>
      </list-item>

      <list-item type="bp" class="bot-pad"></list-item>
    </list>
  </div>
</template>

<script>
import router from '@system.router'
import vibrator from '@system.vibrator'
import brightness from '@system.brightness'
import { saveUserState, deleteCardPngs } from '../../utils/storage'
import { getLang, tr } from '../../utils/i18n'

export default {
  protected: { cardId: '' },
  private: {
    cardTitle: '', cardFmt: '', posText: '', isStarter: false, confirming: false, L: {},
    _cardObj: null, _confirmTimer: null, _awakeTimer: null
  },
  onInit: function() {
    this.syncLabels()
    this.syncCardInfo()
  },
  onShow: function() {
    this.keepAwakePulse()
    this.syncLabels()
    this.syncCardInfo()
    var self = this
    this.$app.$def.refreshCards(function() { self.syncCardInfo() })
  },
  onHide: function() {
    if (this._awakeTimer) { clearTimeout(this._awakeTimer); this._awakeTimer = null }
    try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
  },
  onDestroy: function() {
    if (this._confirmTimer) { clearTimeout(this._confirmTimer); this._confirmTimer = null }
    if (this._awakeTimer) { clearTimeout(this._awakeTimer); this._awakeTimer = null }
    try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
  },
  syncLabels: function() {
    var l = getLang(this.$app.$def)
    this.L = {
      cardPos: tr(l, 'cardPos'), ofLbl: tr(l, 'ofLbl'),
      upBtn: tr(l, 'upBtn'), downBtn: tr(l, 'downBtn'),
      editBtn: tr(l, 'editBtn'), delBtn: tr(l, 'delBtn'),
      hideBtn: tr(l, 'hideBtn'), confirmBtn: tr(l, 'confirmBtn'),
      allSettings: tr(l, 'allSettings')
    }
  },
  keepAwakePulse: function() {
    try { brightness.setKeepScreenOn({ keepScreenOn: true }) } catch (e) {}
    if (this._awakeTimer) clearTimeout(this._awakeTimer)
    this._awakeTimer = setTimeout(function() {
      try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
    }, 60000)
  },
  syncCardInfo: function() {
    var all = this.$app.$def.allCards || []
    for (var i = 0; i < all.length; i++) {
      if (all[i].id === this.cardId) {
        this._cardObj = all[i]
        this.cardTitle = all[i].title
        this.cardFmt = all[i].format
        this.isStarter = !!all[i].isStarter
        this.posText = this.L.cardPos + (i + 1) + this.L.ofLbl + all.length
        break
      }
    }
  },
  moveUp: function() { this.shiftCard(-1) },
  moveDown: function() { this.shiftCard(1) },
  shiftCard: function(delta) {
    this.keepAwakePulse()
    var all = this.$app.$def.allCards || []
    var idx = -1
    for (var i = 0; i < all.length; i++) { if (all[i].id === this.cardId) { idx = i; break } }
    var target = idx + delta
    if (idx < 0 || target < 0 || target >= all.length) return
    var ids = []
    for (var j = 0; j < all.length; j++) ids.push(all[j].id)
    var tmp = ids[idx]; ids[idx] = ids[target]; ids[target] = tmp
    var self = this, st = this.$app.$def.userState
    st.orderIds = ids
    this.$app.$def.jumpToCardId = this.cardId
    saveUserState(st, function() {
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
      self.$app.$def.refreshCards(function() { self.syncCardInfo() })
    })
  },
  editCard: function() {
    if (!this._cardObj) return
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    router.push({ uri: '/pages/editor', params: { editCardId: this._cardObj.id } })
  },
  onDeleteTap: function() {
    this.keepAwakePulse()
    var self = this
    if (!this.confirming) {
      this.confirming = true
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
      if (this._confirmTimer) clearTimeout(this._confirmTimer)
      this._confirmTimer = setTimeout(function() { self.confirming = false }, 3000)
      return
    }
    if (this._confirmTimer) { clearTimeout(this._confirmTimer); this._confirmTimer = null }
    if (!this._cardObj) return
    var st = this.$app.$def.userState
    if (this._cardObj.isStarter) {
      if (st.hiddenIds.indexOf(this._cardObj.id) === -1) st.hiddenIds.push(this._cardObj.id)
    } else {
      for (var i = 0; i < st.userCards.length; i++) {
        if (st.userCards[i].id === this._cardObj.id) {
          deleteCardPngs(st.userCards[i]); st.userCards.splice(i, 1); break
        }
      }
    }
    saveUserState(st, function() {
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
      self.$app.$def.refreshCards(function() {
        router.push({ uri: '/pages/detail', params: { ___PARAM_LAUNCH_FLAG___: 'clearTask' } })
      })
    })
  },
  openAllSettings: function() {
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    router.push({ uri: '/pages/manage' })
  },
  onSwipe: function(e) { if (e && e.direction === 'right') router.back() }
}
</script>

<style>
.page { width: 212px; height: 100%; background-color: #000000; }
.list { width: 212px; height: 100%; }
.hdr-item { width: 212px; height: 94px; padding-top: 16px; flex-direction: column; justify-content: center; align-items: center; }
.hdr-title { width: 192px; color: #ffffff; font-size: 28px; font-weight: bold; text-align: center; lines: 1; text-overflow: ellipsis; }
.hdr-sub { width: 192px; color: #8e8e93; font-size: 21px; text-align: center; margin-top: 4px; }
.action-item {
  width: 196px; height: 70px; margin-left: 8px; margin-bottom: 10px;
  border-radius: 22px; background-color: #1c1c1e; justify-content: center; align-items: center;
}
.action-blue {
  width: 196px; height: 70px; margin-left: 8px; margin-bottom: 10px;
  border-radius: 22px; background-color: #0a84ff; justify-content: center; align-items: center;
}
.action-del {
  width: 196px; height: 70px; margin-left: 8px; margin-bottom: 10px;
  border-radius: 22px; background-color: #ff453a; justify-content: center; align-items: center;
}
.action-del2 {
  width: 196px; height: 70px; margin-left: 8px; margin-bottom: 10px;
  border-radius: 22px; background-color: #8b1a1a; justify-content: center; align-items: center;
}
.item-txt { width: 184px; color: #ffffff; font-size: 24px; font-weight: bold; text-align: center; lines: 1; }
.spacer { width: 212px; height: 14px; }
.bot-pad { width: 212px; height: 36px; }
</style>
"""

MANAGE_UX = """<template>
  <div class="page" onswipe="onSwipe" ontouchstart="keepAwakePulse">
    <list class="list">
      <list-item type="hdr" class="hdr">
        <text class="hdr-txt">{{L.settingsHdr}}</text>
      </list-item>

      <list-item type="sw1" class="sw-item" onclick="toggleMaxBright">
        <text class="sw-title">{{L.maxBrightLbl}}</text>
        <div class="{{maxBright ? 'sw-on' : 'sw-off'}}">
          <div class="{{maxBright ? 'sw-dot-on' : 'sw-dot-off'}}"></div>
        </div>
      </list-item>

      <list-item type="sw2" class="sw-item" onclick="toggleRemember">
        <text class="sw-title">{{L.rememberLbl}}</text>
        <div class="{{rememberLast ? 'sw-on' : 'sw-off'}}">
          <div class="{{rememberLast ? 'sw-dot-on' : 'sw-dot-off'}}"></div>
        </div>
      </list-item>

      <list-item type="sw3" class="sw-item" onclick="toggleAutoFmt">
        <text class="sw-title">{{L.autoFmtLbl}}</text>
        <div class="{{autoFormat ? 'sw-on' : 'sw-off'}}">
          <div class="{{autoFormat ? 'sw-dot-on' : 'sw-dot-off'}}"></div>
        </div>
      </list-item>

      <list-item type="add" class="setting-blue" onclick="addCard">
        <text class="item-title">{{L.addCard}}</text>
      </list-item>

      <list-item type="bkp" class="setting-item" onclick="openBackup">
        <text class="item-title">{{L.qrBackup}}</text>
      </list-item>

      <list-item type="lng" class="setting-item" onclick="toggleLang">
        <text class="item-title">{{L.langBtn}}</text>
      </list-item>

      <list-item type="rst" class="setting-item" onclick="resetOrder">
        <text class="item-title">{{L.resetOrder}}</text>
      </list-item>

      <list-item type="str" class="setting-item" onclick="restoreStarter">
        <text class="item-title">{{L.restoreStarter}}</text>
      </list-item>

      <list-item type="sep" class="sep">
        <text class="sep-txt">{{L.cardsListHdr}}</text>
      </list-item>

      <list-item type="crd" class="card-item" for="{{cards}}" tid="id" onclick="openCardMenu($item.id)">
        <text class="card-name">{{$idx + 1}}. {{$item.title}}</text>
        <text class="card-fmt">{{$item.format}}</text>
      </list-item>

      <list-item type="ver" class="ver-item">
        <text class="ver-txt">__VERSION_LABEL__</text>
      </list-item>
    </list>
  </div>
</template>

<script>
import router from '@system.router'
import vibrator from '@system.vibrator'
import brightness from '@system.brightness'
import { saveUserState } from '../../utils/storage'
import { getLang, tr } from '../../utils/i18n'

export default {
  private: {
    cards: [], maxBright: true, rememberLast: false, autoFormat: true, L: {}, _awakeTimer: null
  },
  onInit: function() {
    this.cards = this.$app.$def.allCards || []
    this.syncToggles()
    this.refreshLabels()
  },
  onShow: function() {
    this.keepAwakePulse()
    this.cards = this.$app.$def.allCards || []
    this.syncToggles()
    this.refreshLabels()
    var self = this
    this.$app.$def.refreshCards(function(all) {
      self.cards = all
      self.syncToggles()
      self.refreshLabels()
    })
  },
  onHide: function() {
    if (this._awakeTimer) { clearTimeout(this._awakeTimer); this._awakeTimer = null }
    try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
  },
  onDestroy: function() {
    if (this._awakeTimer) { clearTimeout(this._awakeTimer); this._awakeTimer = null }
    try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
  },
  syncToggles: function() {
    var st = this.$app.$def.userState || {}
    this.maxBright = (st.maxBrightness !== undefined) ? !!st.maxBrightness : true
    this.rememberLast = !!st.rememberLast
    this.autoFormat = (st.autoFormat !== undefined) ? !!st.autoFormat : true
  },
  keepAwakePulse: function() {
    try { brightness.setKeepScreenOn({ keepScreenOn: true }) } catch (e) {}
    if (this._awakeTimer) clearTimeout(this._awakeTimer)
    this._awakeTimer = setTimeout(function() {
      try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
    }, 60000)
  },
  refreshLabels: function() {
    var l = getLang(this.$app.$def)
    this.L = {
      settingsHdr: tr(l, 'settingsHdr'), maxBrightLbl: tr(l, 'maxBrightLbl'),
      rememberLbl: tr(l, 'rememberLbl'), autoFmtLbl: tr(l, 'autoFmtLbl'),
      addCard: tr(l, 'addCard'), qrBackup: tr(l, 'qrBackup'), langBtn: tr(l, 'langBtn'),
      resetOrder: tr(l, 'resetOrder'), restoreStarter: tr(l, 'restoreStarter'), cardsListHdr: tr(l, 'cardsListHdr')
    }
  },
  toggleMaxBright: function() {
    this.keepAwakePulse()
    var st = this.$app.$def.userState
    st.maxBrightness = !this.maxBright
    this.maxBright = st.maxBrightness
    saveUserState(st, function() { try { vibrator.vibrate({ mode: 'short' }) } catch (e) {} })
  },
  toggleRemember: function() {
    this.keepAwakePulse()
    var st = this.$app.$def.userState
    st.rememberLast = !this.rememberLast
    this.rememberLast = st.rememberLast
    saveUserState(st, function() { try { vibrator.vibrate({ mode: 'short' }) } catch (e) {} })
  },
  toggleAutoFmt: function() {
    this.keepAwakePulse()
    var st = this.$app.$def.userState
    st.autoFormat = !this.autoFormat
    this.autoFormat = st.autoFormat
    saveUserState(st, function() { try { vibrator.vibrate({ mode: 'short' }) } catch (e) {} })
  },
  addCard: function() { try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}; router.push({ uri: '/pages/editor' }) },
  openBackup: function() { try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}; router.push({ uri: '/pages/backup' }) },
  toggleLang: function() {
    this.keepAwakePulse()
    var self = this, st = this.$app.$def.userState
    if (st.lang === 'en') st.lang = 'ru'
    else if (st.lang === 'ru') st.lang = 'zh'
    else st.lang = 'en'
    saveUserState(st, function() { try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}; self.refreshLabels() })
  },
  resetOrder: function() {
    this.keepAwakePulse()
    var self = this, st = this.$app.$def.userState
    st.orderIds = []
    saveUserState(st, function() {
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
      self.$app.$def.refreshCards(function(all) { self.cards = all })
    })
  },
  restoreStarter: function() {
    this.keepAwakePulse()
    var self = this, st = this.$app.$def.userState
    st.hiddenIds = []
    saveUserState(st, function() {
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
      self.$app.$def.refreshCards(function(all) { self.cards = all })
    })
  },
  openCardMenu: function(cardId) { router.push({ uri: '/pages/cardmenu', params: { cardId: cardId } }) },
  onSwipe: function(e) { if (e && e.direction === 'right') router.back() }
}
</script>

<style>
.page { width: 212px; height: 100%; background-color: #000000; }
.list { width: 212px; height: 100%; }
.hdr { width: 212px; height: 68px; padding-top: 16px; justify-content: center; align-items: center; }
.hdr-txt { color: #ffffff; font-size: 28px; font-weight: bold; }
.sw-item {
  width: 196px; height: 70px; margin-left: 8px; margin-bottom: 8px; padding-left: 12px; padding-right: 10px;
  border-radius: 22px; background-color: #1c1c1e; flex-direction: row; justify-content: space-between; align-items: center;
}
.sw-title { width: 132px; color: #ffffff; font-size: 21px; font-weight: bold; lines: 1; text-overflow: ellipsis; }
.sw-on { width: 40px; height: 26px; border-radius: 13px; background-color: #0a84ff; justify-content: flex-end; align-items: center; padding-right: 3px; }
.sw-off { width: 40px; height: 26px; border-radius: 13px; background-color: #3a3a3c; justify-content: flex-start; align-items: center; padding-left: 3px; }
.sw-dot-on { width: 20px; height: 20px; border-radius: 10px; background-color: #ffffff; }
.sw-dot-off { width: 20px; height: 20px; border-radius: 10px; background-color: #8e8e93; }
.setting-blue {
  width: 196px; height: 70px; margin-left: 8px; margin-bottom: 8px;
  border-radius: 22px; background-color: #0a84ff; justify-content: center; align-items: center;
}
.setting-item {
  width: 196px; height: 70px; margin-left: 8px; margin-bottom: 8px;
  border-radius: 22px; background-color: #1c1c1e; justify-content: center; align-items: center;
}
.item-title { width: 184px; color: #ffffff; font-size: 24px; font-weight: bold; text-align: center; lines: 1; }
.sep { width: 196px; height: 42px; margin-left: 8px; padding-left: 12px; align-items: center; }
.sep-txt { color: #8e8e93; font-size: 20px; text-align: left; }
.card-item {
  width: 196px; height: 76px; margin-left: 8px; margin-bottom: 8px; padding-left: 14px; padding-right: 12px;
  border-radius: 22px; background-color: #1c1c1e; flex-direction: column; justify-content: center; align-items: flex-start;
}
.card-name { width: 170px; color: #ffffff; font-size: 24px; font-weight: bold; lines: 1; text-overflow: ellipsis; }
.card-fmt { color: #8e8e93; font-size: 20px; }
.ver-item { width: 212px; height: 86px; padding-bottom: 24px; justify-content: center; align-items: center; }
.ver-txt { color: #8e8e93; font-size: 22px; font-weight: bold; text-align: center; }
</style>
"""

EDITOR_UX = """<template>
  <div class="page" onswipe="onSwipe" ontouchstart="keepAwakePulse">
    <div class="top-hdr">
      <text class="hdr">{{isEdit ? L.editCard : L.newCard}}</text>
    </div>

    <list class="form-list">
      <list-item type="name" class="row" onclick="editName">
        <text class="lbl">{{L.nameLbl}}</text>
        <text class="val">{{cardTitle || L.tapToEnter}}</text>
      </list-item>

      <list-item type="fmt" class="{{fmtModes[fmtIdx] === 'QR_LIGHT' ? 'row-light' : 'row'}}" onclick="nextFormat">
        <text class="{{fmtModes[fmtIdx] === 'QR_LIGHT' ? 'lbl-dark' : 'lbl'}}">{{L.typeLbl}}</text>
        <text class="{{fmtModes[fmtIdx] === 'QR_LIGHT' ? 'val-dark' : 'val'}}">{{fmtDisplay}}</text>
      </list-item>

      <list-item type="val" class="row" onclick="editValue">
        <text class="lbl">{{L.codeLbl}}</text>
        <text class="val">{{cardValue || L.tapToEnter}}</text>
      </list-item>

      <list-item type="note" class="row" onclick="editNote">
        <text class="lbl">{{L.noteLbl}}</text>
        <text class="val">{{noteDisplay}}</text>
      </list-item>

      <list-item if="{{errMsg}}" type="err" class="err-item">
        <text class="err">{{errMsg}}</text>
      </list-item>
    </list>

    <div class="{{canSave ? 'btn-save-dock dock-on' : 'btn-save-dock dock-off'}}" onclick="save">
      <text class="btn-txt">{{L.saveBtn}}</text>
    </div>
  </div>
</template>

<script>
import router from '@system.router'
import vibrator from '@system.vibrator'
import brightness from '@system.brightness'
import { saveUserState, deleteCardPngs } from '../../utils/storage'
import { build1DBarRuns } from '../../utils/barcode_gen'
import { getLang, tr } from '../../utils/i18n'

export default {
  protected: {
    editCardId: '',
    draftEditId: '',
    draftTitle: '',
    draftFmtIdx: 0,
    draftValue: '',
    draftNote: '',
    draftNoteEdited: 0,
    field: '',
    kbResult: ''
  },
  private: {
    isEdit: false,
    targetId: '',
    cardTitle: '',
    fmtIdx: 0,
    fmtDisplay: '',
    cardValue: '',
    cardNote: '',
    noteEdited: false,
    noteDisplay: '',
    errMsg: '',
    canSave: true,
    busy: false,
    L: {},
    _awakeTimer: null,
    fmtModes: ['QR_DARK', 'QR_LIGHT', 'CODE128', 'EAN13', 'EAN8', 'CODE39', 'INT2OF5']
  },
  onInit: function() {
    this.keepAwakePulse()
    var l = getLang(this.$app.$def)
    this.L = {
      newCard: tr(l, 'newCard'), editCard: tr(l, 'editCard'),
      nameLbl: tr(l, 'nameLbl'), typeLbl: tr(l, 'typeLbl'),
      qrDarkLbl: tr(l, 'qrDarkLbl'), qrLightLbl: tr(l, 'qrLightLbl'),
      codeLbl: tr(l, 'codeLbl'), noteLbl: tr(l, 'noteLbl'),
      autoPrefix: tr(l, 'autoPrefix'), emptyNote: tr(l, 'emptyNote'),
      tapToEnter: tr(l, 'tapToEnter'), saveBtn: tr(l, 'saveBtn')
    }

    if (this.editCardId && !this.draftEditId) {
      var all = this.$app.$def.allCards || []
      for (var i = 0; i < all.length; i++) {
        if (all[i].id === this.editCardId) {
          var c = all[i]
          this.targetId = c.id
          this.isEdit = true
          this.cardTitle = c.title || ''
          this.cardValue = c.value || ''
          if (c.format === 'QR') {
            this.fmtIdx = (c.theme === 'light') ? 1 : 0
          } else {
            var fIdx = this.fmtModes.indexOf(c.format)
            this.fmtIdx = (fIdx >= 0) ? fIdx : 2
          }
          if (c.subtitle && c.subtitle.length > 0) {
            this.noteEdited = true
            this.cardNote = c.subtitle
          } else {
            this.noteEdited = false
            this.cardNote = ''
          }
          break
        }
      }
    } else {
      if (this.draftEditId) { this.targetId = this.draftEditId; this.isEdit = true }
      if (this.draftTitle) this.cardTitle = this.draftTitle
      if (this.draftFmtIdx !== undefined && this.draftFmtIdx !== '') this.fmtIdx = Number(this.draftFmtIdx) || 0
      if (this.draftValue) this.cardValue = this.draftValue
      if (this.draftNote !== undefined) this.cardNote = this.draftNote
      if (Number(this.draftNoteEdited) === 1) this.noteEdited = true

      if (this.field === 'title') this.cardTitle = this.kbResult
      if (this.field === 'value') this.cardValue = this.kbResult
      if (this.field === 'note') {
        this.noteEdited = true
        this.cardNote = this.kbResult
      }
    }

    this.syncFmtDisplay()
    this.syncNoteDisplay()
    this.validateLive()
  },
  onHide: function() {
    if (this._awakeTimer) { clearTimeout(this._awakeTimer); this._awakeTimer = null }
    try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
  },
  onDestroy: function() {
    if (this._awakeTimer) { clearTimeout(this._awakeTimer); this._awakeTimer = null }
    try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
  },
  keepAwakePulse: function() {
    try { brightness.setKeepScreenOn({ keepScreenOn: true }) } catch (e) {}
    if (this._awakeTimer) clearTimeout(this._awakeTimer)
    this._awakeTimer = setTimeout(function() {
      try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
    }, 60000)
  },
  getCurFmt: function() {
    var m = this.fmtModes[this.fmtIdx]
    return (m === 'QR_DARK' || m === 'QR_LIGHT') ? 'QR' : m
  },
  syncFmtDisplay: function() {
    var m = this.fmtModes[this.fmtIdx]
    if (m === 'QR_DARK') this.fmtDisplay = this.L.qrDarkLbl
    else if (m === 'QR_LIGHT') this.fmtDisplay = this.L.qrLightLbl
    else this.fmtDisplay = m
  },
  syncNoteDisplay: function() {
    var fmt = this.getCurFmt()
    if (this.noteEdited) {
      this.noteDisplay = this.cardNote ? this.cardNote : this.L.emptyNote
    } else if (fmt === 'QR') {
      this.noteDisplay = this.L.emptyNote
    } else {
      this.noteDisplay = this.cardValue ? (this.L.autoPrefix + this.cardValue) : this.L.emptyNote
    }
  },
  validateLive: function() {
    var l = getLang(this.$app.$def)
    var fmt = this.getCurFmt()
    var v = String(this.cardValue || '').trim()
    this.errMsg = ''
    this.canSave = true

    if (v.length > 0 && fmt !== 'QR') {
      if (!/^[\\x20-\\x7E]+$/.test(v)) { this.errMsg = tr(l, 'errAscii'); this.canSave = false; return false }
      if (fmt === 'EAN13' && !/^\\d{12,13}$/.test(v)) { this.errMsg = tr(l, 'errEan13'); this.canSave = false; return false }
      if (fmt === 'EAN8' && !/^\\d{7,8}$/.test(v)) { this.errMsg = tr(l, 'errEan8'); this.canSave = false; return false }
      if (fmt === 'INT2OF5' && !/^\\d+$/.test(v)) { this.errMsg = tr(l, 'errI25'); this.canSave = false; return false }
    }
    return true
  },
  nextFormat: function() {
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    this.fmtIdx = (this.fmtIdx + 1) % this.fmtModes.length
    this.syncFmtDisplay()
    this.syncNoteDisplay()
    this.validateLive()
  },
  editName: function() {
    var l = getLang(this.$app.$def)
    this.openKb('title', this.cardTitle, (l === 'zh' ? 'py' : (l === 'ru' ? 'ru' : 'en')), tr(l, 'kbName'))
  },
  editValue: function() {
    var l = getLang(this.$app.$def)
    this.openKb('value', this.cardValue, 'num', tr(l, 'kbCode'))
  },
  editNote: function() {
    var l = getLang(this.$app.$def)
    var prefill = this.noteEdited ? this.cardNote : this.cardValue
    this.openKb('note', prefill, (l === 'zh' ? 'py' : (l === 'ru' ? 'ru' : 'en')), tr(l, 'kbNote'))
  },
  openKb: function(field, val, mode, title) {
    router.replace({
      uri: '/pages/keyboard',
      params: {
        field: field, initVal: val, kbMode: mode, title: title,
        draftEditId: this.targetId, draftTitle: this.cardTitle,
        draftFmtIdx: this.fmtIdx, draftValue: this.cardValue,
        draftNote: this.cardNote, draftNoteEdited: this.noteEdited ? 1 : 0
      }
    })
  },
  save: function() {
    this.keepAwakePulse()
    if (this.busy) return
    var l = getLang(this.$app.$def)
    var t = String(this.cardTitle || '').trim()
    var v = String(this.cardValue || '').trim()
    var mode = this.fmtModes[this.fmtIdx]
    var fmt = this.getCurFmt()

    if (!t) { this.errMsg = tr(l, 'errName'); return }
    if (!v) { this.errMsg = tr(l, 'errCode'); return }
    if (!this.validateLive()) return

    if (fmt !== 'QR') {
      try { build1DBarRuns(fmt, v) } catch (err) {
        this.errMsg = tr(l, 'errBarcode')
        return
      }
    }

    this.busy = true
    this.errMsg = tr(l, 'saving')
    var self = this
    var finalSub = ''
    if (this.noteEdited) finalSub = String(this.cardNote || '').trim()
    else if (fmt !== 'QR') finalSub = v

    var cardId = (this.isEdit && this.targetId && this.targetId.indexOf('u_') === 0) ? this.targetId : ('u_' + Date.now())

    var readyCard = {
      id: cardId,
      isStarter: false,
      title: t,
      subtitle: finalSub,
      noteMode: this.noteEdited ? 'custom' : 'auto',
      format: fmt,
      value: v,
      theme: (mode === 'QR_DARK') ? 'dark' : 'light'
    }

    var st = this.$app.$def.userState
    var all = this.$app.$def.allCards || []
    if (!st.orderIds || !st.orderIds.length) {
      st.orderIds = []
      for (var k = 0; k < all.length; k++) st.orderIds.push(all[k].id)
    }

    if (this.isEdit && this.targetId) {
      if (this.targetId.indexOf('s_') === 0) {
        if (st.hiddenIds.indexOf(this.targetId) === -1) st.hiddenIds.push(this.targetId)
        var oIdx = st.orderIds.indexOf(this.targetId)
        if (oIdx !== -1) st.orderIds[oIdx] = readyCard.id
        else st.orderIds.push(readyCard.id)
        st.userCards.push(readyCard)
      } else {
        var replaced = false
        for (var u = 0; u < st.userCards.length; u++) {
          if (st.userCards[u].id === this.targetId) {
            deleteCardPngs(st.userCards[u])
            st.userCards[u] = readyCard
            replaced = true
            break
          }
        }
        if (!replaced) st.userCards.push(readyCard)
      }
    } else {
      st.userCards.push(readyCard)
      st.orderIds.push(readyCard.id)
    }

    this.$app.$def.jumpToCardId = readyCard.id
    saveUserState(st, function() {
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
      self.$app.$def.refreshCards(function() {
        router.push({ uri: '/pages/detail', params: { ___PARAM_LAUNCH_FLAG___: 'clearTask' } })
      })
    }, function(d, c) {
      self.busy = false
      self.errMsg = 'Error: ' + c
    })
  },
  onSwipe: function(e) { if (e && e.direction === 'right') router.back() }
}
</script>

<style>
.page { width: 212px; height: 100%; background-color: #000000; flex-direction: column; align-items: center; }
.top-hdr { width: 160px; height: 54px; padding-top: 14px; justify-content: center; align-items: center; }
.hdr { color: #ffffff; font-size: 26px; font-weight: bold; text-align: center; lines: 1; }
.form-list { width: 212px; flex: 1; }
.row {
  width: 196px; height: 78px; margin-left: 8px; margin-bottom: 8px; padding-left: 14px; padding-right: 12px;
  border-radius: 22px; background-color: #1c1c1e; flex-direction: column; justify-content: center;
}
.row-light {
  width: 196px; height: 78px; margin-left: 8px; margin-bottom: 8px; padding-left: 14px; padding-right: 12px;
  border-radius: 22px; background-color: #ffffff; flex-direction: column; justify-content: center;
}
.lbl { color: #8e8e93; font-size: 20px; lines: 1; margin-bottom: 2px; }
.val { color: #ffffff; font-size: 24px; font-weight: bold; lines: 1; text-overflow: ellipsis; }
.lbl-dark { color: #636366; font-size: 20px; lines: 1; margin-bottom: 2px; }
.val-dark { color: #000000; font-size: 24px; font-weight: bold; lines: 1; text-overflow: ellipsis; }
.err-item { width: 196px; margin-left: 8px; margin-bottom: 6px; justify-content: center; align-items: center; }
.err { width: 192px; color: #ff453a; font-size: 20px; text-align: center; lines: 2; }
.btn-save-dock {
  width: 212px; height: 78px; border-top-left-radius: 26px; border-top-right-radius: 26px;
  justify-content: center; align-items: center; padding-bottom: 14px;
}
.dock-on { background-color: #0a84ff; }
.dock-off { background-color: #2c2c2e; }
.btn-txt { color: #ffffff; font-size: 26px; font-weight: bold; }
</style>
"""

KEYBOARD_UX = """<template>
  <div class="page">

    <div class="top-zone" onswipe="onTopSwipe">
      <text class="title">{{headerTitle}}</text>
      <div class="display-row">
        <stack class="disp-stack">
          <text class="display">{{displayWindow}}</text>
          <div class="disp-hits">
            <div class="disp-hit" onclick="moveCursor(-1)"></div>
            <div class="disp-hit" onclick="moveCursor(1)"></div>
          </div>
        </stack>
        <div class="bs-btn"
             ontouchstart="onBsStart"
             ontouchend="onBsEnd"
             ontouchcancel="onBsCancel"
             onclick="onBsClick">
          <text class="bs-txt">&lt;-</text>
        </div>
      </div>
    </div>

    <div if="{{subType === 'py'}}" class="kb-wrap" onswipe="onPadSwipe">
      <div class="py-bar">
        <div class="py-cand" onclick="pickPy(0)"><text class="py-txt">{{pyShow[0]}}</text></div>
        <div class="py-cand" onclick="pickPy(1)"><text class="py-txt">{{pyShow[1]}}</text></div>
        <div class="py-cand" onclick="pickPy(2)"><text class="py-txt">{{pyShow[2]}}</text></div>
        <div class="py-next" onclick="nextPyPage"><text class="k-lbl">&gt;</text></div>
      </div>
      <div class="py-row">
        <div class="py-btn" onclick="onPyTap('1')"><text class="k-lbl">1 '</text></div>
        <div class="py-btn" onclick="onPyTap('2')"><text class="k-grp">2\nABC</text></div>
        <div class="py-btn" onclick="onPyTap('3')"><text class="k-grp">3\nDEF</text></div>
      </div>
      <div class="py-row">
        <div class="py-btn" onclick="onPyTap('4')"><text class="k-grp">4\nGHI</text></div>
        <div class="py-btn" onclick="onPyTap('5')"><text class="k-grp">5\nJKL</text></div>
        <div class="py-btn" onclick="onPyTap('6')"><text class="k-grp">6\nMNO</text></div>
      </div>
      <div class="py-row">
        <div class="py-btn" onclick="onPyTap('7')"><text class="k-grp">7\nPQRS</text></div>
        <div class="py-btn" onclick="onPyTap('8')"><text class="k-grp">8\nTUV</text></div>
        <div class="py-btn" onclick="onPyTap('9')"><text class="k-grp">9\nWXYZ</text></div>
      </div>
      <div class="py-row">
        <div class="py-btn" onclick="onPySym"><text class="k-lbl">.,-</text></div>
        <div class="py-btn" onclick="onPySpace"><text class="k-lbl">SPC</text></div>
        <div class="py-btn" onclick="cycleLayoutSwipe"><text class="k-lbl">拼</text></div>
      </div>
    </div>

    <div elif="{{subType === 't9'}}" class="sub-wrap" onswipe="onSubSwipe">
      <div class="sub-row">
        <div class="sub-btn" onclick="pickT9Idx(0)"><text class="k-sub-txt">{{t9[0]}}</text></div>
        <div if="{{t9[1] === 'Е' || t9[1] === 'е'}}"
             class="sub-btn"
             ontouchstart="onStartE" ontouchend="onEndE" ontouchcancel="onCancelE" onclick="onClickE">
          <text class="k-sub-txt">{{eLongFired ? (t9[1] === 'Е' ? 'Ё' : 'ё') : t9[1]}}</text>
          <text class="k-sub-hint">{{t9[1] === 'Е' ? 'Ё' : 'ё'}}</text>
        </div>
        <div else class="sub-btn" onclick="pickT9Idx(1)"><text class="k-sub-txt">{{t9[1]}}</text></div>
      </div>

      <div if="{{t9Len === 4}}" class="sub-row">
        <div class="sub-btn" onclick="pickT9Idx(2)"><text class="k-sub-txt">{{t9[2]}}</text></div>
        <div class="sub-btn" onclick="pickT9Idx(3)"><text class="k-sub-txt">{{t9[3]}}</text></div>
      </div>
      <div else class="sub-row">
        <div class="sub-wide" onclick="pickT9Idx(2)"><text class="k-sub-txt">{{t9[2]}}</text></div>
      </div>

      <div class="sub-back-btn" onclick="backToMain">
        <text class="k-back-muted">{{backLbl}}</text>
      </div>
    </div>

    <div elif="{{subType === 'special'}}" class="sub-wrap" onswipe="onSubSwipe">
      <div class="sub-row">
        <div class="sub-btn" onclick="pickSpecial(0)"><text class="k-sub-txt">{{specialItems[0]}}</text></div>
        <div class="sub-btn" onclick="pickSpecial(1)"><text class="k-sub-txt">{{specialItems[1]}}</text></div>
      </div>
      <div class="sub-row">
        <div class="sub-btn" onclick="pickSpecial(2)"><text class="k-sub-txt">{{specialItems[2]}}</text></div>
        <div class="sub-btn" onclick="pickSpecial(3)"><text class="k-sub-txt">{{specialItems[3]}}</text></div>
      </div>
      <div class="sub-back-btn" onclick="backToSym">
        <text class="k-back-muted">{{backLbl}}</text>
      </div>
    </div>

    <div elif="{{subType === 'sym'}}" class="kb-wrap" onswipe="onPadSwipe">
      <div class="kb-row">
        <div class="kb-btn" onclick="onSymTap(0,0)"><text class="{{symCls[0][0]}}">{{sym[0][0]}}</text></div>
        <div class="kb-btn" onclick="onSymTap(0,1)"><text class="{{symCls[0][1]}}">{{sym[0][1]}}</text></div>
        <div class="kb-btn" onclick="onSymTap(0,2)"><text class="{{symCls[0][2]}}">{{sym[0][2]}}</text></div>
      </div>

      <div class="kb-row">
        <div class="kb-btn" onclick="onSymTap(1,0)"><text class="{{symCls[1][0]}}">{{sym[1][0]}}</text></div>
        <div class="kb-btn" onclick="onSymTap(1,1)"><text class="{{symCls[1][1]}}">{{sym[1][1]}}</text></div>
        <div class="kb-btn" onclick="onSymTap(1,2)"><text class="{{symCls[1][2]}}">{{sym[1][2]}}</text></div>
      </div>

      <div class="kb-row">
        <div if="{{symPage === 2}}"
             class="kb-btn"
             ontouchstart="onStartCur" ontouchend="onEndCur" ontouchcancel="onCancelHold" onclick="onClickCur">
          <text class="k-big">$</text>
          <text class="k-paren-hint">₽ €</text>
        </div>
        <div elif="{{symPage === 3}}"
             class="kb-btn"
             ontouchstart="onStartParenL" ontouchend="onEndParenL" ontouchcancel="onCancelHold" onclick="onClickParenL">
          <text class="k-big">(</text>
          <text class="k-paren-hint">[ &lt; {</text>
        </div>
        <div else class="kb-btn" onclick="onSymTap(2,0)"><text class="{{symCls[2][0]}}">{{sym[2][0]}}</text></div>

        <div if="{{symPage === 2}}"
             class="kb-btn"
             ontouchstart="onStartQuote" ontouchend="onEndQuote" ontouchcancel="onCancelHold" onclick="onClickQuote">
          <text class="k-big">"</text>
          <text class="k-paren-hint">« »</text>
        </div>
        <div elif="{{symPage === 3}}"
             class="kb-btn"
             ontouchstart="onStartParenR" ontouchend="onEndParenR" ontouchcancel="onCancelHold" onclick="onClickParenR">
          <text class="k-big">)</text>
          <text class="k-paren-hint">] &gt; }</text>
        </div>
        <div else class="kb-btn" onclick="onSymTap(2,1)"><text class="{{symCls[2][1]}}">{{sym[2][1]}}</text></div>

        <div if="{{symPage === 3}}"
             class="kb-btn"
             ontouchstart="onStartTilde" ontouchend="onEndTilde" ontouchcancel="onCancelHold" onclick="onClickTilde">
          <text class="k-big">~</text>
          <text class="k-paren-hint">` ^ |</text>
        </div>
        <div else class="kb-btn" onclick="onSymTap(2,2)"><text class="{{symCls[2][2]}}">{{sym[2][2]}}</text></div>
      </div>

      <div class="kb-row">
        <div class="kb-btn-muted" onclick="backToMain"><text class="k-back-muted">{{backLbl}}</text></div>
        <div class="kb-btn" onclick="insertSpace"><text class="k-lbl">SPC</text></div>
        <div class="kb-btn" onclick="nextSymPage"><text class="k-lbl">{{symPage}}/3</text></div>
      </div>
    </div>

    <div else class="kb-wrap" onswipe="onPadSwipe">
      <div class="kb-row">
        <div class="{{bcls[0][0]}}" onclick="onMainTap(0,0)"><text class="{{cls[0][0]}}">{{layout[0][0]}}</text></div>
        <div class="{{bcls[0][1]}}" onclick="onMainTap(0,1)"><text class="{{cls[0][1]}}">{{layout[0][1]}}</text></div>
        <div class="{{bcls[0][2]}}" onclick="onMainTap(0,2)"><text class="{{cls[0][2]}}">{{layout[0][2]}}</text></div>
      </div>
      <div class="kb-row">
        <div class="{{bcls[1][0]}}" onclick="onMainTap(1,0)"><text class="{{cls[1][0]}}">{{layout[1][0]}}</text></div>
        <div class="{{bcls[1][1]}}" onclick="onMainTap(1,1)"><text class="{{cls[1][1]}}">{{layout[1][1]}}</text></div>
        <div class="{{bcls[1][2]}}" onclick="onMainTap(1,2)"><text class="{{cls[1][2]}}">{{layout[1][2]}}</text></div>
      </div>
      <div class="kb-row">
        <div class="{{bcls[2][0]}}" onclick="onMainTap(2,0)"><text class="{{cls[2][0]}}">{{layout[2][0]}}</text></div>
        <div class="{{bcls[2][1]}}" onclick="onMainTap(2,1)"><text class="{{cls[2][1]}}">{{layout[2][1]}}</text></div>
        <div class="{{bcls[2][2]}}" onclick="onMainTap(2,2)"><text class="{{cls[2][2]}}">{{layout[2][2]}}</text></div>
      </div>
      <div class="kb-row">
        <div class="{{bcls[3][0]}}" onclick="onMainTap(3,0)"><text class="{{cls[3][0]}}">{{layout[3][0]}}</text></div>
        <div class="{{bcls[3][1]}}" onclick="onMainTap(3,1)"><text class="{{cls[3][1]}}">{{layout[3][1]}}</text></div>
        <div class="{{bcls[3][2]}}" onclick="onMainTap(3,2)"><text class="{{cls[3][2]}}">{{layout[3][2]}}</text></div>
      </div>
    </div>

  </div>
</template>

<script>
import router from '@system.router'
import vibrator from '@system.vibrator'
import brightness from '@system.brightness'
import { getLang, tr } from '../../utils/i18n'
import { lookupPinyinT9 } from '../../utils/pinyin_t9'

var MAX_VIS_PX = 116

function charPx25(ch) {
  if (ch === '|') return 6
  if ('1ilI.,:;!\\'"` '.indexOf(ch) !== -1) return 9
  if ('ШЩЖМЮФЫЪWMOQ@#%&'.indexOf(ch) !== -1) return 21
  if ((ch >= 'А' && ch <= 'Я') || ch === 'Ё' || (ch >= 'A' && ch <= 'Z')) return 17
  return 14
}

export default {
  protected: {
    field: '', initVal: '', kbMode: 'num', title: 'Code',
    draftEditId: '', draftTitle: '', draftFmtIdx: 0, draftValue: '',
    draftNote: '', draftNoteEdited: 0
  },
  private: {
    text: '', headerTitle: 'Code (0)', cursorPos: 0, viewTokStart: 0, displayWindow: '|',
    mode: 'num', shiftMode: 'off', subType: '', symPage: 1,
    t9: ['', '', '', ''], t9Len: 4, eLongFired: false, pyDigits: '', pyCands: [], pyPage: 0, pyShow: ['', '', ''],
    specialItems: ['(', '[', '{', '<'], backLbl: 'BACK',
    layout: [['','',''],['','',''],['','',''],['','','']],
    cls: [['k-big','k-big','k-big'],['k-big','k-big','k-big'],['k-big','k-big','k-big'],['k-lbl','k-lbl','k-lbl']],
    bcls: [['kb-btn','kb-btn','kb-btn'],['kb-btn','kb-btn','kb-btn'],['kb-btn','kb-btn','kb-btn'],['kb-btn','kb-btn','kb-btn']],
    sym: [['','',''],['','',''],['','','']],
    symCls: [['k-big','k-big','k-big'],['k-big','k-big','k-big'],['k-big','k-big','k-big']],
    _eTimer: null, _eLong: false, _holdTimer: null, _holdLong: false,
    _bsTimer: null, _bsLong: false, _skipClickUntil: 0, _awakeTimer: null, _leaving: false
  },
  onInit: function() {
    this.keepAwakePulse()
    var l = getLang(this.$app.$def)
    this.backLbl = tr(l, 'kbBack')
    this.text = String(this.initVal || '')
    this.cursorPos = this.text.length
    this.mode = this.kbMode || 'num'
    if ((this.field === 'title' || this.field === 'note') && this.text.length === 0) {
      this.shiftMode = 'once'
    } else {
      this.shiftMode = 'off'
    }
    this.refreshDisplay(true)
    this.buildMain()
  },
  onShow: function() { this.keepAwakePulse() },
  onHide: function() {
    this.clearTimers()
    if (this._awakeTimer) { clearTimeout(this._awakeTimer); this._awakeTimer = null }
    try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
  },
  onDestroy: function() {
    this.clearTimers()
    if (this._awakeTimer) { clearTimeout(this._awakeTimer); this._awakeTimer = null }
    try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
  },
  clearTimers: function() {
    if (this._eTimer) { clearTimeout(this._eTimer); this._eTimer = null }
    if (this._holdTimer) { clearTimeout(this._holdTimer); this._holdTimer = null }
    if (this._bsTimer) { clearTimeout(this._bsTimer); this._bsTimer = null }
    this._eLong = false; this.eLongFired = false; this._holdLong = false; this._bsLong = false
  },
  keepAwakePulse: function() {
    try { brightness.setKeepScreenOn({ keepScreenOn: true }) } catch (e) {}
    if (this._awakeTimer) clearTimeout(this._awakeTimer)
    this._awakeTimer = setTimeout(function() {
      try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
    }, 60000)
  },
  tokenizeText: function() {
    var tokens = [], curTokIdx = 0
    for (var i = 0; i <= this.text.length; i++) {
      if (i === this.cursorPos) { curTokIdx = tokens.length; tokens.push({ vis: '|', w: 6 }) }
      if (i === this.text.length) break
      var ch = this.text[i]
      if (ch === '\\r') tokens.push({ vis: '[r]', w: 30 })
      else if (ch === '\\n') tokens.push({ vis: '[n]', w: 30 })
      else if (ch === '\\t') tokens.push({ vis: '[t]', w: 30 })
      else tokens.push({ vis: ch, w: charPx25(ch) })
    }
    return { tokens: tokens, curIdx: curTokIdx }
  },
  refreshDisplay: function(followCursor) {
    this.headerTitle = (this.subType === 'py' && this.pyDigits) ? ('拼: ' + this.pyDigits) : (this.title + ' (' + this.text.length + ')')
    var res = this.tokenizeText(), toks = res.tokens, curIdx = res.curIdx
    if (this.viewTokStart < 0) this.viewTokStart = 0
    if (this.viewTokStart >= toks.length) this.viewTokStart = Math.max(0, toks.length - 1)
    if (followCursor) {
      if (curIdx < this.viewTokStart) this.viewTokStart = curIdx
      else {
        while (this.viewTokStart < curIdx) {
          var wSum = 0
          for (var j = this.viewTokStart; j <= curIdx; j++) wSum += toks[j].w
          if (wSum <= MAX_VIS_PX) break
          this.viewTokStart++
        }
      }
    }
    var out = '', usedW = 0
    for (var k = this.viewTokStart; k < toks.length; k++) {
      if (usedW + toks[k].w > MAX_VIS_PX && out.length > 0) break
      out += toks[k].vis
      usedW += toks[k].w
    }
    this.displayWindow = out || '|'
  },
  moveCursor: function(delta) {
    this.keepAwakePulse()
    var np = this.cursorPos + delta
    if (np < 0) np = 0
    if (np > this.text.length) np = this.text.length
    if (np !== this.cursorPos) {
      this.cursorPos = np
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
      this.refreshDisplay(true)
    }
  },
  insertStr: function(str) {
    this.text = this.text.slice(0, this.cursorPos) + str + this.text.slice(this.cursorPos)
    this.cursorPos += str.length
    this.refreshDisplay(true)
  },
  insertLetter: function(ch) {
    this.insertStr(ch)
    if (this.shiftMode === 'once') {
      this.shiftMode = 'off'
    }
  },
  insertSpace: function() {
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    this.insertStr(' ')
  },
  onBsStart: function() {
    this.keepAwakePulse()
    if (this._bsTimer) clearTimeout(this._bsTimer)
    this._bsLong = false
    var self = this
    this._bsTimer = setTimeout(function() {
      self._bsLong = true
      self._skipClickUntil = Date.now() + 450
      self.text = ''
      self.cursorPos = 0
      self.pyDigits = ''
      self.updatePyCands()
      if (self.field === 'title' || self.field === 'note') self.shiftMode = 'once'
      self.refreshDisplay(true)
      if (self.subType === '') self.buildMain()
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    }, 500)
  },
  onBsCancel: function() {
    if (this._bsTimer) { clearTimeout(this._bsTimer); this._bsTimer = null }
    this._bsLong = false
  },
  onBsEnd: function() {
    if (this._bsTimer) { clearTimeout(this._bsTimer); this._bsTimer = null }
  },
  onBsClick: function() {
    if (this._bsLong || Date.now() < this._skipClickUntil) { this._bsLong = false; return }
    this.keepAwakePulse()
    if (this.subType === 'py' && this.pyDigits.length > 0) {
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
      this.pyDigits = this.pyDigits.slice(0, -1)
      this.updatePyCands()
      this.refreshDisplay(false)
      return
    }
    if (this.cursorPos > 0) {
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
      this.text = this.text.slice(0, this.cursorPos - 1) + this.text.slice(this.cursorPos)
      this.cursorPos--
      this.refreshDisplay(true)
    }
  },
  cycleLayoutSwipe: function() {
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    if (this.subType === 'sym') { this.mode = 'num'; this.buildMain(); return }
    if (this.mode === 'num') this.mode = 'ru'
    else if (this.mode === 'ru') this.mode = 'en'
    else if (this.mode === 'en') this.mode = 'py'
    else this.mode = 'num'
    this.buildMain()
  },
  handleBackStep: function() {
    this.keepAwakePulse()
    if (this.subType === 'py') {
      if (this.pyDigits.length > 0) {
        this.pyDigits = ''
        this.updatePyCands()
        this.refreshDisplay(false)
      } else {
        this.saveAndExit()
      }
    } else if (this.subType === 'special') {
      this.backToSym()
    } else if (this.subType !== '') {
      this.backToMain()
    } else {
      this.saveAndExit()
    }
  },
  onTopSwipe: function(e) {
    if (e && e.direction === 'right') this.handleBackStep()
  },
  onPadSwipe: function(e) {
    if (!e) return
    if (e.direction === 'left') this.cycleLayoutSwipe()
    else if (e.direction === 'right') this.handleBackStep()
  },
  onSubSwipe: function(e) {
    if (e && e.direction === 'right') this.handleBackStep()
  },
  cycleShift: function() {
    if (this.shiftMode === 'off') this.shiftMode = 'once'
    else if (this.shiftMode === 'once') this.shiftMode = 'lock'
    else this.shiftMode = 'off'
    this.buildMain()
  },
  buildMain: function() {
    this.subType = ''
    this.clearTimers()
    var l = getLang(this.$app.$def)
    var nextRu = (l === 'ru') ? 'АБВ' : 'RU'
    var isUp = (this.shiftMode !== 'off')

    if (this.mode === 'py') {
      this.subType = 'py'
      this.clearTimers()
      this.pyDigits = ''
      this.updatePyCands()
      this.refreshDisplay(false)
      return
    }
    if (this.mode === 'num') {
      this.assignMain([['1','2','3'],['4','5','6'],['7','8','9'],['.,-','0',nextRu]], false)
    } else if (this.mode === 'ru') {
      var shiftRu = (this.shiftMode === 'lock') ? 'АБВ' : ((this.shiftMode === 'once') ? 'Абв' : 'абв')
      this.assignMain(isUp
        ? [['АБ\\nВГ','ДЕ\\nЖЗ','ИЙ\\nКЛ'],['МН\\nОП','РС\\nТУ','ФХ\\nЦЧ'],['ШЩ\\nЪЫ','ЬЭ\\nЮЯ','SPC'],['.,-',shiftRu,'EN']]
        : [['аб\\nвг','де\\nжз','ий\\nкл'],['мн\\nоп','рс\\nту','фх\\nцч'],['шщ\\nъы','ьэ\\nюя','SPC'],['.,-',shiftRu,'EN']], true)
    } else {
      var shiftEn = (this.shiftMode === 'lock') ? 'ABC' : ((this.shiftMode === 'once') ? 'Abc' : 'abc')
      this.assignMain(isUp
        ? [['AB\\nC','DE\\nF','GH\\nI'],['JK\\nL','MN\\nO','PQ\\nRS'],['TU\\nV','WX\\nYZ','SPC'],['.,-',shiftEn,'123']]
        : [['ab\\nc','de\\nf','gh\\ni'],['jk\\nl','mn\\no','pq\\nrs'],['tu\\nv','wx\\nyz','SPC'],['.,-',shiftEn,'123']], true)
    }
  },
  assignMain: function(grid, hasShiftBtn) {
    var c = [], bc = []
    for (var r = 0; r < 4; r++) {
      var rc = [], rbc = []
      for (var col = 0; col < 3; col++) {
        var k = grid[r][col]
        if (hasShiftBtn && r === 3 && col === 1) {
          if (this.shiftMode === 'lock') { rbc.push('kb-btn-lock'); rc.push('k-shift-lock') }
          else if (this.shiftMode === 'once') { rbc.push('kb-btn-once'); rc.push('k-shift-once') }
          else { rbc.push('kb-btn'); rc.push('k-lbl') }
        } else {
          rbc.push('kb-btn')
          if (k.indexOf('\\n') !== -1) rc.push('k-grp')
          else if (k.length === 1) rc.push('k-big')
          else rc.push('k-lbl')
        }
      }
      c.push(rc)
      bc.push(rbc)
    }
    this.layout = grid
    this.cls = c
    this.bcls = bc
  },
  showSym: function(page) {
    this.subType = 'sym'
    this.clearTimers()
    this.symPage = page
    var g
    if (page === 1) g = [['.',',','-'],['_','/',':'],['@','!','?']]
    else if (page === 2) g = [['+','=','*'],['#','&','%'],['$','"',"'"]]
    else g = [[';','\\\\','^'],['LF','CR','TAB'],['(',')','~']]

    var sc = []
    for (var r = 0; r < 3; r++) {
      var rowC = []
      for (var c = 0; c < 3; c++) {
        var ch = g[r][c]
        if (ch === '_') rowC.push('k-underscore')
        else if (ch.length === 1) rowC.push('k-big')
        else rowC.push('k-lbl')
      }
      sc.push(rowC)
    }
    this.sym = g
    this.symCls = sc
  },
  updatePyCands: function() {
    this.pyCands = lookupPinyinT9(this.pyDigits)
    this.pyPage = 0
    this.syncPyPage()
  },
  syncPyPage: function() {
    var off = this.pyPage * 3
    this.pyShow = [this.pyCands[off] || '', this.pyCands[off + 1] || '', this.pyCands[off + 2] || '']
  },
  onPyTap: function(d) {
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    if (d === '1') {
      if (this.pyDigits.length > 0) { this.pyDigits = ''; this.updatePyCands(); this.refreshDisplay(false) }
      else this.insertStr("'")
      return
    }
    if (this.pyDigits.length < 6) {
      this.pyDigits += d
      this.updatePyCands()
      this.refreshDisplay(false)
    }
  },
  pickPy: function(slot) {
    var ch = this.pyShow[slot]
    if (!ch) return
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    this.insertStr(ch)
    this.pyDigits = ''
    this.updatePyCands()
    this.refreshDisplay(true)
  },
  nextPyPage: function() {
    if (this.pyCands.length <= 3) return
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    var maxP = Math.ceil(this.pyCands.length / 3)
    this.pyPage = (this.pyPage + 1) % maxP
    this.syncPyPage()
  },
  onPySym: function() {
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    this.showSym(1)
  },
  onPySpace: function() {
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    if (this.pyDigits.length > 0 && this.pyCands.length > 0) {
      this.insertStr(this.pyCands[0])
      this.pyDigits = ''
      this.updatePyCands()
      this.refreshDisplay(true)
    } else {
      this.insertStr(' ')
    }
  },
  onMainTap: function(r, c) {
    if (Date.now() < this._skipClickUntil) return
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    if ((this.mode === 'ru' || this.mode === 'en') && r === 3 && c === 1) {
      this.cycleShift()
      return
    }
    var key = this.layout[r][c]
    if (key === 'SPC') { this.insertStr(' '); return }
    if (key === 'АБВ' || key === 'RU') { this.mode = 'ru'; this.buildMain(); return }
    if (key === 'EN')  { this.mode = 'en'; this.buildMain(); return }
    if (key === '123') { this.mode = 'py'; this.buildMain(); return }
    if (key === '.,-') { this.showSym(1); return }
    if (key.length === 1) { this.insertStr(key); return }

    var chars = key.replace(/\\n/g, '')
    var list = []
    for (var i = 0; i < chars.length; i++) list.push(chars[i])
    while (list.length < 4) list.push('')
    this.t9 = list
    this.t9Len = chars.length
    this.eLongFired = false
    this.subType = 't9'
  },
  onSymTap: function(r, c) {
    if (Date.now() < this._skipClickUntil) return
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    var sk = this.sym[r][c]
    if (sk === 'LF')  { this.insertStr('\\n'); return }
    if (sk === 'CR')  { this.insertStr('\\r'); return }
    if (sk === 'TAB') { this.insertStr('\\t'); return }
    this.insertStr(sk)
  },
  nextSymPage: function() {
    this.keepAwakePulse()
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    this.showSym((this.symPage % 3) + 1)
  },
  pickT9Idx: function(idx) {
    this.keepAwakePulse()
    var ch = this.t9[idx]
    if (!ch) return
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    this.insertLetter(ch)
    this.buildMain()
  },
  onStartE: function() {
    this.keepAwakePulse()
    if (this._eTimer) clearTimeout(this._eTimer)
    this._eLong = false; this.eLongFired = false
    var self = this
    this._eTimer = setTimeout(function() {
      self._eLong = true; self.eLongFired = true
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    }, 350)
  },
  onCancelE: function() {
    if (this._eTimer) { clearTimeout(this._eTimer); this._eTimer = null }
    this._eLong = false; this.eLongFired = false
  },
  onEndE: function() {
    if (this._eTimer) { clearTimeout(this._eTimer); this._eTimer = null }
    if (this._eLong) {
      this._eLong = false
      this._skipClickUntil = Date.now() + 450
      this.insertLetter((this.t9[1] === 'Е') ? 'Ё' : 'ё')
      this.buildMain()
    }
  },
  onClickE: function() {
    if (this.eLongFired || Date.now() < this._skipClickUntil) return
    this.pickT9Idx(1)
  },
  startHoldSpecial: function(items) {
    this.keepAwakePulse()
    if (this._holdTimer) clearTimeout(this._holdTimer)
    this._holdLong = false
    var self = this
    this._holdTimer = setTimeout(function() {
      self._holdLong = true
      self._skipClickUntil = Date.now() + 450
      self.specialItems = items
      self.subType = 'special'
      try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    }, 350)
  },
  onCancelHold: function() {
    if (this._holdTimer) { clearTimeout(this._holdTimer); this._holdTimer = null }
    this._holdLong = false
  },
  onStartParenL: function() { this.startHoldSpecial(['(', '[', '{', '<']) },
  onEndParenL: function() { if (this._holdTimer) { clearTimeout(this._holdTimer); this._holdTimer = null } },
  onClickParenL: function() { if (this._holdLong) { this._holdLong = false; return }; this.insertStr('(') },
  onStartParenR: function() { this.startHoldSpecial([')', ']', '}', '>']) },
  onEndParenR: function() { if (this._holdTimer) { clearTimeout(this._holdTimer); this._holdTimer = null } },
  onClickParenR: function() { if (this._holdLong) { this._holdLong = false; return }; this.insertStr(')') },
  onStartCur: function() { this.startHoldSpecial(['$', '₽', '€', '£']) },
  onEndCur: function() { if (this._holdTimer) { clearTimeout(this._holdTimer); this._holdTimer = null } },
  onClickCur: function() { if (this._holdLong) { this._holdLong = false; return }; this.insertStr('$') },
  onStartQuote: function() { this.startHoldSpecial(['«', '»', '„', '“']) },
  onEndQuote: function() { if (this._holdTimer) { clearTimeout(this._holdTimer); this._holdTimer = null } },
  onClickQuote: function() { if (this._holdLong) { this._holdLong = false; return }; this.insertStr('"') },
  onStartTilde: function() { this.startHoldSpecial(['~', '`', '^', '|']) },
  onEndTilde: function() { if (this._holdTimer) { clearTimeout(this._holdTimer); this._holdTimer = null } },
  onClickTilde: function() { if (this._holdLong) { this._holdLong = false; return }; this.insertStr('~') },
  pickSpecial: function(idx) {
    this.keepAwakePulse()
    var s = this.specialItems[idx]
    if (s) { try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}; this.insertStr(s) }
    this.showSym(this.symPage)
  },
  backToSym: function() { this.keepAwakePulse(); try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}; this.showSym(this.symPage) },
  backToMain: function() { this.keepAwakePulse(); try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}; this.buildMain() },
  saveAndExit: function() {
    if (this._leaving) return
    this._leaving = true
    try { vibrator.vibrate({ mode: 'short' }) } catch (e) {}
    router.replace({
      uri: '/pages/editor',
      params: {
        draftEditId: this.draftEditId, draftTitle: this.draftTitle, draftFmtIdx: this.draftFmtIdx,
        draftValue: this.draftValue, draftNote: this.draftNote, draftNoteEdited: this.draftNoteEdited,
        field: this.field, kbResult: this.text
      }
    })
  },
  onBackPress: function() {
    this.handleBackStep()
    return true
  }
}
</script>

<style>
.page { width: 212px; height: 100%; background-color: #000000; flex-direction: column; align-items: center; }
.top-zone { width: 212px; height: 120px; padding-top: 14px; flex-direction: column; align-items: center; }
.title { width: 150px; height: 24px; margin-bottom: 6px; color: #8e8e93; font-size: 20px; text-align: center; lines: 1; }
.display-row {
  width: 180px; height: 60px; margin-bottom: 12px;
  background-color: #1c1c1e; border-radius: 22px;
  flex-direction: row; justify-content: space-between; align-items: center;
}
.disp-stack { width: 132px; height: 60px; }
.display { width: 132px; height: 60px; padding-left: 12px; padding-right: 4px; color: #ffffff; font-size: 25px; text-align: left; lines: 1; }
.disp-hits { width: 132px; height: 60px; flex-direction: row; }
.disp-hit { width: 66px; height: 60px; }
.bs-btn { width: 48px; height: 60px; border-radius: 20px; background-color: #2c2c2e; justify-content: center; align-items: center; }
.bs-txt { color: #ff453a; font-size: 24px; font-weight: bold; }
.kb-wrap { width: 200px; height: 372px; flex-direction: column; align-items: center; }
.kb-row { width: 200px; height: 90px; margin-bottom: 4px; justify-content: space-between; }
.kb-btn { width: 64px; height: 88px; border-radius: 18px; background-color: #1c1c1e; flex-direction: column; justify-content: center; align-items: center; }
.kb-btn-once { width: 64px; height: 88px; border-radius: 18px; background-color: #1e3a5f; flex-direction: column; justify-content: center; align-items: center; }
.kb-btn-lock { width: 64px; height: 88px; border-radius: 18px; background-color: #0a84ff; flex-direction: column; justify-content: center; align-items: center; }
.kb-btn-muted { width: 64px; height: 88px; border-radius: 18px; background-color: #141416; justify-content: center; align-items: center; }
.k-big { color: #ffffff; font-size: 38px; text-align: center; }
.k-grp { color: #ffffff; font-size: 28px; line-height: 30px; text-align: center; lines: 2; }
.k-lbl { color: #64d2ff; font-size: 21px; text-align: center; }
.k-shift-once { color: #64d2ff; font-size: 22px; font-weight: bold; text-align: center; }
.k-shift-lock { color: #ffffff; font-size: 22px; font-weight: bold; text-align: center; }
.k-back-muted { color: #8e8e93; font-size: 20px; text-align: center; }
.k-underscore { color: #ffffff; font-size: 38px; margin-bottom: 14px; text-align: center; }
.k-paren-hint { color: #64d2ff; font-size: 16px; margin-top: 2px; text-align: center; }
.py-bar { width: 200px; height: 54px; margin-bottom: 6px; justify-content: space-between; align-items: center; }
.py-cand { width: 48px; height: 52px; border-radius: 14px; background-color: #1c1c1e; justify-content: center; align-items: center; }
.py-next { width: 44px; height: 52px; border-radius: 14px; background-color: #2c2c2e; justify-content: center; align-items: center; }
.py-txt { color: #ffffff; font-size: 26px; text-align: center; }
.py-row { width: 200px; height: 76px; margin-bottom: 4px; justify-content: space-between; }
.py-btn { width: 64px; height: 74px; border-radius: 16px; background-color: #1c1c1e; justify-content: center; align-items: center; }
.sub-wrap { width: 200px; height: 372px; flex-direction: column; align-items: center; }
.sub-row { width: 200px; height: 132px; margin-bottom: 6px; justify-content: space-between; }
.sub-btn { width: 97px; height: 128px; border-radius: 20px; background-color: #1c1c1e; flex-direction: column; justify-content: center; align-items: center; }
.sub-wide { width: 200px; height: 128px; border-radius: 20px; background-color: #1c1c1e; justify-content: center; align-items: center; }
.k-sub-txt { color: #ffffff; font-size: 44px; text-align: center; }
.k-sub-hint { color: #64d2ff; font-size: 20px; margin-top: 2px; text-align: center; }
.sub-back-btn { width: 124px; height: 68px; margin-top: 12px; border-radius: 22px; background-color: #141416; justify-content: center; align-items: center; }
</style>
"""

BACKUP_UX = """<template>
  <div class="page" onswipe="onSwipe" ontouchstart="keepAwakePulse">
    <div class="mode-btn" onclick="toggleScope">
      <text class="mode-txt">{{scopeLabel}}</text>
    </div>

    <div if="{{chunks.length > 0}}" class="qr-area" onclick="nextChunk">
      <text class="hdr">{{idx + 1}} / {{chunks.length}}</text>
      <div class="qr-box">
        <qrcode value="{{curChunk}}" style="color: #000000; background-color: #ffffff;" class="qr"></qrcode>
      </div>
      <text class="hint">{{L.tapNext}}</text>
    </div>

    <div else class="empty-area">
      <text class="empty-txt">{{L.noCustom}}</text>
      <text class="hint">{{L.tapTopAll}}</text>
    </div>
  </div>
</template>

<script>
import router from '@system.router'
import brightness from '@system.brightness'
import { buildCompactBackupChunks } from '../../utils/storage'
import { getLang, tr } from '../../utils/i18n'

export default {
  private: {
    onlyUser: true, chunks: [], idx: 0, curChunk: '', scopeLabel: '', L: {}, _awakeTimer: null
  },
  onInit: function() {
    this.keepAwakePulse()
    var l = getLang(this.$app.$def)
    this.L = {
      onlyNew: tr(l, 'onlyNew'), allCards: tr(l, 'allCards'),
      tapNext: tr(l, 'tapNext'), noCustom: tr(l, 'noCustom'), tapTopAll: tr(l, 'tapTopAll')
    }
    this.rebuild()
  },
  onHide: function() {
    if (this._awakeTimer) { clearTimeout(this._awakeTimer); this._awakeTimer = null }
    try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
  },
  onDestroy: function() {
    if (this._awakeTimer) { clearTimeout(this._awakeTimer); this._awakeTimer = null }
    try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
  },
  keepAwakePulse: function() {
    try { brightness.setKeepScreenOn({ keepScreenOn: true }) } catch (e) {}
    if (this._awakeTimer) clearTimeout(this._awakeTimer)
    this._awakeTimer = setTimeout(function() {
      try { brightness.setKeepScreenOn({ keepScreenOn: false }) } catch (e) {}
    }, 60000)
  },
  toggleScope: function() { this.keepAwakePulse(); this.onlyUser = !this.onlyUser; this.rebuild() },
  rebuild: function() {
    var all = this.$app.$def.allCards || []
    var src = []
    for (var i = 0; i < all.length; i++) {
      if (!this.onlyUser || !all[i].isStarter) src.push(all[i])
    }
    this.chunks = buildCompactBackupChunks(src)
    this.idx = 0
    this.curChunk = this.chunks.length > 0 ? this.chunks[0] : ''
    this.scopeLabel = (this.onlyUser ? this.L.onlyNew : this.L.allCards) + ' (' + this.chunks.length + ')'
  },
  nextChunk: function() {
    this.keepAwakePulse()
    if (this.chunks.length <= 1) return
    this.idx = (this.idx + 1) % this.chunks.length
    this.curChunk = this.chunks[this.idx]
  },
  onSwipe: function(e) { if (e && e.direction === 'right') router.back() }
}
</script>

<style>
.page { width: 212px; height: 100%; background-color: #ffffff; flex-direction: column; justify-content: center; align-items: center; }
.mode-btn { width: 184px; height: 50px; margin-bottom: 10px; border-radius: 25px; background-color: #e4e4e7; justify-content: center; align-items: center; }
.mode-txt { color: #000000; font-size: 20px; font-weight: bold; }
.qr-area { width: 212px; flex-direction: column; align-items: center; }
.hdr { color: #000000; font-size: 24px; font-weight: bold; margin-bottom: 6px; }
.qr-box { width: 204px; height: 204px; justify-content: center; align-items: center; }
.qr { width: 200px; height: 200px; }
.hint { color: #52525b; font-size: 20px; margin-top: 10px; text-align: center; }
.empty-area { width: 196px; height: 220px; flex-direction: column; justify-content: center; align-items: center; }
.empty-txt { color: #000000; font-size: 24px; font-weight: bold; text-align: center; }
</style>
"""

PACKAGE_JSON = """{
  "name": "qr-vela-cards",
  "version": "__VERSION_NAME__",
  "description": "Hybrid QR & Vector Barcode Wallet for Xiaomi Smart Band 9 / 10",
  "scripts": {
    "build": "aiot build",
    "release": "aiot release"
  },
  "devDependencies": {
    "aiot-toolkit": "^2.0.5"
  }
}
"""

BUILD_WINDOWS_BAT = """@echo off
chcp 65001 >nul
echo ====================================================
echo   Building RPK for Xiaomi Smart Band (Windows)
echo ====================================================
echo.
where node >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Node.js not found!
    pause
    exit /b 1
)
if not exist "node_modules" (
    echo [*] Installing aiot-toolkit...
    call npm install
    if %errorlevel% neq 0 (
        echo [ERROR] npm install failed.
        pause
        exit /b 1
    )
)
echo [*] Building release .rpk package...
call npm run release
if %errorlevel% neq 0 (
    echo [!] Release build failed, trying debug build...
    call npm run build
)
if exist "dist" (
    echo.
    echo [DONE] .rpk package is located in dist\\
    explorer dist
) else (
    echo [ERROR] dist folder was not created.
)
pause
"""

def write_file(rel, txt):
    p = os.path.join(SRC, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)

def ensure_third_party():
    dst_jsb = os.path.join(SRC, "third-party", "JsBarcode")
    dst_i25 = os.path.join(SRC, "utils", "int2of5.js")
    if os.path.exists(dst_jsb) and os.path.exists(dst_i25):
        return
    if os.path.exists(os.path.join("vendor", "JsBarcode")) and os.path.exists(os.path.join("vendor", "int2of5.js")):
        if os.path.exists(dst_jsb):
            shutil.rmtree(dst_jsb)
        shutil.copytree(os.path.join("vendor", "JsBarcode"), dst_jsb)
        os.makedirs(os.path.dirname(dst_i25), exist_ok=True)
        shutil.copy2(os.path.join("vendor", "int2of5.js"), dst_i25)
        return
    jsbarcode_dir, int2of5_file = None, None
    for rdir, _, files in os.walk("."):
        if "node_modules" in rdir or "MyCardsWalletV2" in rdir:
            continue
        if "JsBarcode.js" in files and os.path.isdir(os.path.join(rdir, "barcodes")):
            jsbarcode_dir = rdir
        if "int2of5.js" in files:
            int2of5_file = os.path.join(rdir, "int2of5.js")
    if not jsbarcode_dir or not int2of5_file:
        raise FileNotFoundError("JsBarcode and int2of5.js not found! Place Vela-Wallet-main or vendor/ nearby.")
    if os.path.exists(dst_jsb):
        shutil.rmtree(dst_jsb)
    shutil.copytree(jsbarcode_dir, dst_jsb)
    os.makedirs(os.path.dirname(dst_i25), exist_ok=True)
    shutil.copy2(int2of5_file, dst_i25)

def main():
    if not os.path.exists(CARDS_FILE):
        with open(CARDS_FILE, "w", encoding="utf-8") as f:
            f.write(DEFAULT_CARDS_TXT)
        print(f"[+] Created {CARDS_FILE}")

    ensure_third_party()
    ensure_signing_keys(ROOT)

    m_path = os.path.join(SRC, "manifest.json")
    prev_code = 31
    prev_name = "2.9.0"
    if os.path.exists(m_path):
        with open(m_path, "r", encoding="utf-8") as f:
            old_m = json.load(f)
            prev_code = int(old_m.get("versionCode", 31))
            prev_name = str(old_m.get("versionName", "2.9.0"))

    new_code = prev_code + 1
    if prev_name.startswith("2.9.") and prev_name.split(".")[-1].isdigit():
        ver_name = f"2.9.{int(prev_name.split('.')[-1]) + 1}"
    else:
        ver_name = "2.9.1"

    app_name = "QR"
    cards = []
    used = set()
    with open(CARDS_FILE, "r", encoding="utf-8-sig") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith("@"):
                if "=" in s:
                    k, v = s[1:].split("=", 1)
                    if k.strip().lower() == "app_name" and v.strip():
                        app_name = v.strip()
                continue
            parts = [p.strip() for p in s.split("|")]
            if len(parts) < 3:
                continue
            ctype = TYPE_ALIASES.get(parts[0].lower())
            if not ctype:
                continue
            title = parts[1]
            val = decode_escapes(parts[2])
            sub = "" if (len(parts) > 3 and parts[3] == "-") else (parts[3] if len(parts) > 3 else parts[2])
            theme = "light" if ctype in ("code128", "ean13", "ean8") else "dark"
            for cand in parts[4:]:
                if cand.lower() in ("dark", "light"):
                    theme = cand.lower()
            cid = "s_" + hashlib.sha1(f"{ctype}:{val}".encode("utf-8")).hexdigest()[:8]
            while cid in used:
                cid += "_x"
            used.add(cid)
            cards.append({"id": cid, "title": title, "subtitle": sub, "type": ctype, "value": val, "theme": theme})

    print(f"[*] Building '{app_name}' v{ver_name} (code={new_code}), cards: {len(cards)}")

    common_dir = os.path.join(SRC, "common")
    os.makedirs(common_dir, exist_ok=True)
    for e in os.listdir(common_dir):
        p = os.path.join(common_dir, e)
        if os.path.isdir(p) and (e in ("icons", "codes") or e.startswith("c")):
            shutil.rmtree(p)
    folder = f"c{new_code}"
    cdir = os.path.join(common_dir, folder)
    os.makedirs(cdir, exist_ok=True)

    starter = []
    for c in cards:
        dp = os.path.join(cdir, f"{c['id']}_dark.png")
        lp = os.path.join(cdir, f"{c['id']}_light.png")
        if c["type"] == "qr":
            info = render_qr_card(c, dp, "dark")
            render_qr_card(c, lp, "light")
        else:
            info = render_1d_card(c["type"], c, dp, "dark")
            render_1d_card(c["type"], c, lp, "light")
        starter.append({
            "id": c["id"], "isStarter": True, "title": c["title"], "subtitle": c["subtitle"],
            "format": c["type"].upper(), "value": c["value"], "theme": c["theme"],
            "darkSrc": f"/common/{folder}/{c['id']}_dark.png",
            "lightSrc": f"/common/{folder}/{c['id']}_light.png",
        })
        print(f"    [+] {c['title']} ({c['theme'].upper()}): {info}")

    draw_hyperos_2_icon(os.path.join(common_dir, "icon.png"), size=192)

    manifest = {
        "package": APP_PACKAGE,
        "name": app_name,
        "versionName": ver_name,
        "versionCode": new_code,
        "minPlatformVersion": 1000,
        "icon": "/common/icon.png",
        "deviceTypeList": ["watch"],
        "features": [
            {"name": "system.router"},
            {"name": "system.vibrator"},
            {"name": "system.brightness"},
            {"name": "system.file"},
        ],
        "config": {"logLevel": "off", "designWidth": 212},
        "router": {
            "entry": "pages/detail",
            "pages": {
                "pages/detail": {"component": "detail"},
                "pages/cardmenu": {"component": "cardmenu"},
                "pages/manage": {"component": "manage"},
                "pages/editor": {"component": "editor"},
                "pages/keyboard": {"component": "keyboard"},
                "pages/backup": {"component": "backup"},
            },
        },
    }
    write_file("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    with open(os.path.join(ROOT, "package.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(PACKAGE_JSON.replace("__VERSION_NAME__", ver_name))
    with open(os.path.join(ROOT, "BUILD_WINDOWS.bat"), "w", encoding="utf-8", newline="\n") as f:
        f.write(BUILD_WINDOWS_BAT)

    APP_UX = """<script>
import { loadUserState, buildAllCards } from './utils/storage'

var STARTER_CARDS = __STARTER_JSON__

export default {
  starterCards: STARTER_CARDS,
  userState: {
    lang: 'en', maxBrightness: true, rememberLast: false, autoFormat: true,
    lastCardId: '', hiddenIds: [], orderIds: [], userCards: []
  },
  allCards: STARTER_CARDS.slice(),
  jumpToCardId: '',
  refreshCards: function(cb) {
    var self = this
    loadUserState(function(st) {
      self.userState = st
      self.allCards = buildAllCards(STARTER_CARDS, st)
      if (cb) cb(self.allCards)
    })
  },
  onCreate: function() {},
  onDestroy: function() {}
}
</script>
"""
    write_file("app.ux", APP_UX.replace("__STARTER_JSON__", json.dumps(starter, ensure_ascii=False, indent=2)))
    write_file(os.path.join("utils", "canvas.js"), CANVAS_JS)
    write_file(os.path.join("utils", "format.js"), FORMAT_JS)
    write_file(os.path.join("utils", "barcode_gen.js"), BARCODE_GEN_VECTOR_JS)
    write_file(os.path.join("utils", "storage.js"), STORAGE_JS)
    write_file(os.path.join("utils", "i18n.js"), I18N_JS)
    write_file(os.path.join("utils", "pinyin_t9.js"), PINYIN_T9_JS)

    write_file(os.path.join("pages", "detail", "detail.ux"), DETAIL_UX)
    write_file(os.path.join("pages", "cardmenu", "cardmenu.ux"), CARDMENU_UX)
    write_file(os.path.join("pages", "manage", "manage.ux"), MANAGE_UX.replace("__VERSION_LABEL__", f"v{ver_name} (build {new_code})"))
    write_file(os.path.join("pages", "editor", "editor.ux"), EDITOR_UX)
    write_file(os.path.join("pages", "keyboard", "keyboard.ux"), KEYBOARD_UX)
    write_file(os.path.join("pages", "backup", "backup.ux"), BACKUP_UX)

    for old in [os.path.join(SRC, "pages", "boot"), os.path.join(SRC, "pages", "invert")]:
        if os.path.exists(old):
            shutil.rmtree(old)
    for old_js in [os.path.join(SRC, "utils", "png.js"), os.path.join(SRC, "utils", "font5x7.js")]:
        if os.path.exists(old_js):
            os.remove(old_js)

    print(f"\n[*] Compiling .rpk (v{ver_name}, code={new_code})...")
    if "--auto" in sys.argv:
        if not os.path.exists(os.path.join(ROOT, "node_modules")):
            subprocess.call("npm install", shell=True, cwd=ROOT)
        rc = subprocess.call("npm run release", shell=True, cwd=ROOT)
        if rc != 0:
            subprocess.call("npm run build", shell=True, cwd=ROOT)
    elif "--no-bat" not in sys.argv and os.name == "nt":
        subprocess.call([os.path.join(ROOT, "BUILD_WINDOWS.bat")], cwd=ROOT)

if __name__ == "__main__":
    main()
