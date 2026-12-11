import os
import re
import time
import secrets
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_PATH = os.path.join(BASE_DIR, "template_king.jpg")
OUTPUT_DIR = os.path.join(BASE_DIR, "static", "posters")

# Pixel positions for the 1447x1087 template — adjust if the artwork changes
CENTER_X   = 723
ROW_Y      = (620, 724, 828)   # 姓名 / 險種 / FYP
MAX_WIDTH  = 880               # 超過就自動縮字，確保險種排在同一行
FONT_SIZE  = 92
MIN_SIZE   = 40

TEXT_COLOR   = (120, 62, 22)   # 配合標題「本日業績王」的咖啡色
STROKE_COLOR = (255, 255, 255)
STROKE_WIDTH = 6

KEEP_SECONDS = 24 * 60 * 60    # 舊海報保留一天


def get_font(size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",     # Render
        "/usr/share/fonts/truetype/noto/NotoSansCJKtc-Bold.otf",   # Render alt
        "/System/Library/Fonts/PingFang.ttc",                       # macOS
        "/System/Library/Fonts/STHeiti Medium.ttc",                 # macOS fallback
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def fit_font(draw, text: str, max_width: int) -> ImageFont.FreeTypeFont:
    """從預設字級往下縮，直到這行塞得進 max_width。"""
    size = FONT_SIZE
    while size > MIN_SIZE:
        font = get_font(size)
        bb = draw.textbbox((0, 0), text, font=font)
        if bb[2] - bb[0] <= max_width:
            return font
        size -= 2
    return get_font(MIN_SIZE)


def draw_centered(draw, text: str, center_y: int):
    font = fit_font(draw, text, MAX_WIDTH)
    bb = draw.textbbox((0, 0), text, font=font)
    x = CENTER_X - (bb[2] - bb[0]) / 2 - bb[0]
    y = center_y - (bb[3] - bb[1]) / 2 - bb[1]
    draw.text(
        (x, y), text, font=font, fill=TEXT_COLOR,
        stroke_width=STROKE_WIDTH, stroke_fill=STROKE_COLOR,
    )


def fmt_amount(raw) -> str:
    """'14280' / '14,280' / '14280元' → '14,280'；小數點保留。"""
    s = str(raw).strip()
    cleaned = re.sub(r"[^\d.]", "", s)
    if not cleaned:
        return s
    try:
        num = float(cleaned)
    except ValueError:
        return s
    if num == int(num):
        return f"{int(num):,}"
    return f"{num:,.2f}"


def _prune_old_posters():
    now = time.time()
    try:
        for fname in os.listdir(OUTPUT_DIR):
            if not fname.startswith("king_"):   # 別碰 .gitkeep 之類的檔案
                continue
            path = os.path.join(OUTPUT_DIR, fname)
            if os.path.isfile(path) and now - os.path.getmtime(path) > KEEP_SECONDS:
                os.remove(path)
    except Exception:
        pass


def generate_king_poster(name: str, products: str, fyp: str):
    """產出本日業績王海報，回傳檔案路徑。"""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    _prune_old_posters()

    img = Image.open(TEMPLATE_PATH).convert("RGB")
    draw = ImageDraw.Draw(img)

    draw_centered(draw, name,                        ROW_Y[0])
    draw_centered(draw, products,                    ROW_Y[1])
    draw_centered(draw, f"FYP：{fmt_amount(fyp)}",   ROW_Y[2])

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"king_{stamp}_{secrets.token_hex(3)}.jpg"
    path = os.path.join(OUTPUT_DIR, filename)
    img.save(path, quality=92, optimize=True)
    return path
