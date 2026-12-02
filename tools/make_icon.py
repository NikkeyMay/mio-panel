# -*- coding: utf-8 -*-
"""生成澪的图标（ico + png），不依赖外部素材。"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(r"E:\mio\ui")
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
]


def font(size: int):
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def make(size: int = 256) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 圆底：深青 → 青绿渐变
    for y in range(size):
        t = y / size
        r = int(18 + 20 * t)
        g = int(60 + 120 * t)
        b = int(70 + 90 * t)
        d.line([(0, y), (size, y)], fill=(r, g, b, 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([2, 2, size - 3, size - 3], fill=255)
    img.putalpha(mask)

    # 外圈光边
    d.ellipse([6, 6, size - 7, size - 7], outline=(80, 230, 170, 220), width=max(2, size // 64))

    # 中间的字
    glyph = "澪"
    f = font(int(size * 0.56))
    box = d.textbbox((0, 0), glyph, font=f)
    w, h = box[2] - box[0], box[3] - box[1]
    d.text(((size - w) / 2 - box[0], (size - h) / 2 - box[1]), glyph,
           font=f, fill=(235, 255, 245, 255))
    return img


def main() -> int:
    img = make(256)
    ico = OUT / "icon.ico"
    png = OUT / "icon.png"
    img.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    img.save(png)
    print("生成:", ico, png)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
