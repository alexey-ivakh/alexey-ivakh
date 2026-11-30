"""Текстуры экрана смартфона и карта времени появления трещин (PIL, детерминированно)."""
import os, math, random
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = os.path.join(ROOT, 'assets'); os.makedirs(A, exist_ok=True)
F = os.path.join(ROOT, 'fonts')

GW, GH = 0.694, 1.454           # размер стекла (BU)
SW, SH = 1100, int(1100 * GH / GW)
px = SW / GW


def rr_mask(w, h, inset, rad, scale=1):
    m = Image.new('L', (w * scale, h * scale), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([inset * scale, inset * scale, (w - inset) * scale - 1, (h - inset) * scale - 1],
                        radius=rad * scale, fill=255)
    return m.resize((w, h), Image.LANCZOS) if scale > 1 else m


def screen():
    W, H = SW, SH
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u, v = xx / W, yy / H
    # тёплый рассветный градиент: персик → коралл → сиреневый
    top = np.array([0.98, 0.80, 0.62]); mid = np.array([0.95, 0.47, 0.42]); bot = np.array([0.36, 0.25, 0.52])
    t = v[..., None]
    col = np.where(t < 0.5, top + (mid - top) * (t / 0.5), mid + (bot - mid) * ((t - 0.5) / 0.5))
    # мягкие объёмные «волны»
    for k, (cx, cy, r, c) in enumerate([(0.2, 0.62, 0.55, (1.0, 0.72, 0.55)), (0.85, 0.78, 0.5, (0.55, 0.32, 0.62)),
                                        (0.5, 1.05, 0.6, (0.22, 0.16, 0.42))]):
        d = np.sqrt(((u - cx) * 1.0) ** 2 + ((v - cy) * 0.55) ** 2) / r
        a = np.clip(1 - d, 0, 1) ** 2 * 0.55
        col = col * (1 - a[..., None]) + np.array(c) * a[..., None]
    img = Image.fromarray((np.clip(col, 0, 1) * 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    fdate = ImageFont.truetype(os.path.join(F, 'Manrope-700.ttf'), 46)
    fclk = ImageFont.truetype(os.path.join(F, 'Unbounded-700.ttf'), 210)
    def ctext(y, s, f, fill):
        b = d.textbbox((0, 0), s, font=f); d.text(((W - (b[2] - b[0])) / 2 - b[0], y), s, font=f, fill=fill)
    ctext(250, 'понедельник, 30 ноября', fdate, (255, 246, 236))
    ctext(310, '9:41', fclk, (255, 250, 244))
    # нижние элементы экрана блокировки
    for cx in (0.2, 0.8):
        d.ellipse([cx * W - 52, H - 260, cx * W + 52, H - 156], fill=(40, 30, 50))
    d.rounded_rectangle([W / 2 - 150, H - 60, W / 2 + 150, H - 48], radius=6, fill=(250, 245, 240))
    # чёрная рамка дисплея и Dynamic Island
    bezel = int(0.016 * px); rad = int(0.088 * px)
    mask = rr_mask(W, H, bezel, rad, scale=2)
    black = Image.new('RGB', (W, H), (0, 0, 0))
    img = Image.composite(img, black, mask)
    d = ImageDraw.Draw(img)
    iw, ih = int(0.125 * px), int(0.037 * px); top = bezel + int(0.022 * px)
    d.rounded_rectangle([W / 2 - iw / 2, top, W / 2 + iw / 2, top + ih], radius=ih // 2, fill=(0, 0, 0))
    img.save(os.path.join(A, 'screen.png'))


def cracks(seed=7):
    """R-канал: время появления трещины (1..255), 0 — нет трещины."""
    rnd = random.Random(seed)
    W, H = SW * 2, SH * 2
    ix, iy = 0.70 * W, 0.66 * H      # точка удара (нижняя правая часть экрана)
    segs = []                       # (t, x0, y0, x1, y1, width)

    def grow(x, y, ang, t, length, width, depth):
        step = 26
        L = 0
        while L < length:
            ang += rnd.gauss(0, 0.045) + (rnd.choice((-1, 1)) * rnd.uniform(0.25, 0.6) if rnd.random() < 0.07 else 0)
            nx, ny = x + math.cos(ang) * step, y + math.sin(ang) * step
            nt = t + step / (W * 1.25)
            segs.append((t, x, y, nx, ny, width))
            x, y, t = nx, ny, nt
            L += step
            if not (0 <= x < W and 0 <= y < H):
                return
            if depth < 3 and rnd.random() < 0.035:
                grow(x, y, ang + rnd.choice((-1, 1)) * rnd.uniform(0.4, 0.9), t, length * rnd.uniform(0.25, 0.5),
                     max(3, width - 2), depth + 1)

    n = 15
    for i in range(n):
        a = 2 * math.pi * i / n + rnd.uniform(-0.15, 0.15)
        grow(ix, iy, a, 0.01, rnd.uniform(0.6, 1.4) * W, 7, 0)
    # концентрические кольца вокруг точки удара
    for r, tr in ((40, 0.03), (95, 0.07), (170, 0.12), (270, 0.2)):
        pts = []
        k = 40
        for j in range(k + 1):
            a = 2 * math.pi * j / k
            rr = r * rnd.uniform(0.85, 1.15)
            pts.append((ix + math.cos(a) * rr, iy + math.sin(a) * rr))
        for j in range(k):
            if rnd.random() < 0.78:
                segs.append((tr + rnd.uniform(0, 0.03), *pts[j], *pts[j + 1], 5))
    segs.sort(key=lambda s: -s[0])
    tmax = max(s[0] for s in segs)
    img = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(img)
    for t, x0, y0, x1, y1, w in segs:
        val = int(1 + 253 * min(t / tmax, 1.0))
        d.line([x0, y0, x1, y1], fill=val, width=int(w))
    # хранится как RGB для простоты; G = копия
    Image.merge('RGB', (img, img, img)).save(os.path.join(A, 'cracks.png'))
    print('cracks tmax', tmax)


if __name__ == '__main__':
    screen(); cracks()
